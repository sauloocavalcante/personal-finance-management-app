from datetime import date, datetime

import pytest
from sqlalchemy import select

from db.models import Conta, Pessoa, Reserva
from services import cadastros, disponivel, faturas, gastos, pessoas, recorrencias, saldo

HOJE = date(2026, 11, 28)  # Nubank 12/2026 fechada; abertas: Nubank 01/2027 e MP 12/2026
NUBANK = 1


@pytest.fixture
def banco(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add_all([Pessoa(nome="Mãe"), Conta(nome="Banco")])
    sessao.commit()
    return sessao


def pessoa(sessao, nome="Mãe"):
    return sessao.scalars(select(Pessoa.id).where(Pessoa.nome == nome)).one()


def registrar(sessao, valor, quando=datetime(2026, 11, 28, 9), conta_id=1):
    saldo.registrar(sessao, conta_id, valor, quando)


def comprar(sessao, **campos):
    dados = dict(metodo="credito", cartao_id=NUBANK, data_compra=date(2026, 11, 10), nome="X")
    return gastos.criar_compra(sessao, hoje=HOJE, **{**dados, **campos})


# --- caso obrigatório ---
def test_caso_do_enunciado(banco):
    registrar(banco, 170144)
    comprar(banco, valor_total=105502, partes_de_outros={pessoa(banco): 38206})
    recorrencias.salvar(
        banco, descricao="Internet", valor=8999, dia_vencimento=10, metodo="boleto",
        pessoa_id=pessoa(banco, "Eu"), inicio=date(2026, 12, 1), hoje=HOJE,
    )
    comprar(
        banco, nome="Parcelado", valor_total=47967, num_parcelas=3, dinheiro_reservado=True,
        mes_primeira=date(2027, 2, 1),
    )
    resultado = disponivel.calcular(banco, HOJE)
    assert resultado["totais"] == {
        "saldo": 170144, "contas": 105502 + 8999, "reservas": 0,
        "a_receber": 38206,
    }
    assert resultado["esperado"] == 93849
    assert resultado["garantido"] == 55643


# --- saldo ---
def test_saldo_usa_o_ultimo_de_cada_conta_ativa(banco):
    banco.add_all([Conta(nome="Carteira"), Conta(nome="Velha", ativa=False)])
    banco.commit()
    registrar(banco, 100, datetime(2026, 11, 1))
    registrar(banco, 250, datetime(2026, 11, 20))
    registrar(banco, 50, datetime(2026, 11, 25), conta_id=2)
    registrar(banco, 999, datetime(2026, 11, 25), conta_id=3)
    assert saldo.saldo_atual(banco, HOJE) == 300
    assert {s["conta"]: s["dias"] for s in saldo.saldos_atuais(banco, HOJE)} == {
        "Banco": 8, "Carteira": 3,
    }
    assert [e["total"] for e in saldo.evolucao(banco)] == [100, 250, 300]
    assert len(saldo.historico(banco)) == 3


def test_pagar_nao_muda_saldo_e_pede_registro(banco):
    registrar(banco, 1000, datetime(2026, 11, 27))
    comprar(banco, metodo="boleto", cartao_id=None, valor_total=300)
    assert not saldo.pagamentos_sem_saldo_novo(banco)
    gastos.marcar_pago(banco, gastos.pendentes(banco)[0]["id"], HOJE)
    assert saldo.saldo_atual(banco, HOJE) == 1000
    assert saldo.pagamentos_sem_saldo_novo(banco)


# --- período ---
def test_conta_depois_do_limite_fica_de_fora(banco):
    # maior vencimento das faturas do período: 01/01/2027
    for dia in (date(2027, 1, 1), date(2027, 1, 2)):
        comprar(banco, metodo="boleto", cartao_id=None, valor_total=100, vencimento=dia)
    assert disponivel.calcular(banco, HOJE)["totais"]["contas"] == 100


@pytest.mark.parametrize("reservado", [True, False])
def test_parcela_futura_nao_e_reservada_automaticamente(banco, reservado):
    comprar(banco, valor_total=4000, num_parcelas=4, dinheiro_reservado=reservado)
    totais = disponivel.calcular(banco, HOJE)["totais"]
    # Somente a parcela 1 é registrada; não há projeção nem reserva das demais.
    assert totais["contas"] == 1000
    assert "reserva_automatica" not in totais


def test_reserva_ativa_desconta(banco):
    banco.add_all([Reserva(nome="Viagem", valor=500), Reserva(nome="Antiga", valor=9, ativa=False)])
    banco.commit()
    registrar(banco, 2000)
    assert disponivel.calcular(banco, HOJE)["esperado"] == 1500


def test_fatura_paga_sai_das_contas_mas_a_divida_continua(banco):
    mae = pessoa(banco)
    comprar(banco, valor_total=1000, partes_de_outros={mae: 1000})
    fatura = faturas.obter_fatura(banco, NUBANK, date(2026, 12, 1))
    faturas.marcar_paga(banco, fatura.id, HOJE, hoje=HOJE)
    resultado = disponivel.calcular(banco, HOJE)
    assert resultado["totais"]["contas"] == 0
    assert resultado["totais"]["a_receber"] == 1000


# --- a receber ---
def test_parcela_futura_nao_e_cobrada_e_reembolso_abate(banco):
    mae = pessoa(banco)
    comprar(banco, valor_total=4000, num_parcelas=4, partes_de_outros={mae: 4000})
    assert pessoas.a_receber(banco, HOJE)[0]["saldo"] == 1000
    pessoas.registrar_reembolso(banco, pessoa_id=mae, data=HOJE, valor=2500)
    assert pessoas.a_receber(banco, HOJE)[0]["saldo"] == -1500
    resultado = disponivel.calcular(banco, HOJE)
    assert resultado["garantido"] == resultado["esperado"]  # dívida minha conta nos dois
    pessoas.excluir_reembolso(banco, pessoas.listar_reembolsos(banco, mae)[0]["id"])
    assert pessoas.a_receber(banco, HOJE)[0]["saldo"] == 1000


def test_reembolso_invalido(banco):
    with pytest.raises(ValueError):
        pessoas.registrar_reembolso(banco, pessoa_id=pessoa(banco, "Eu"), data=HOJE, valor=1)
    with pytest.raises(ValueError):
        pessoas.registrar_reembolso(banco, pessoa_id=pessoa(banco), data=HOJE, valor=0)


def test_reserva_precisa_ser_positiva(banco):
    with pytest.raises(cadastros.ErroCadastro):
        cadastros.salvar(banco, Reserva, [{"nome": "X", "valor": 0}])
