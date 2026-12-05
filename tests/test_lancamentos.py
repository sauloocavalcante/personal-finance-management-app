from datetime import date

import pytest
from sqlalchemy import select

from db.models import Compra, Lancamento, Pessoa, Rateio
from services import cadastros, gastos, recorrencias
from services.gastos import ErroGasto

HOJE = date(2026, 12, 4)


@pytest.fixture
def banco(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add(Pessoa(nome="Mãe"))
    sessao.commit()
    return sessao


def pessoa(sessao, nome="Eu"):
    return sessao.scalars(select(Pessoa.id).where(Pessoa.nome == nome)).one()


def lancamentos(sessao):
    return list(sessao.scalars(select(Lancamento).order_by(Lancamento.data_vencimento)))


def comprar(sessao, metodo, **campos):
    campos.setdefault("data_compra", HOJE)
    campos.setdefault("valor_total", 1000)
    return gastos.criar_compra(sessao, metodo=metodo, nome="X", hoje=HOJE, **campos)


@pytest.mark.parametrize(
    "metodo, vencimento, pago",
    [
        ("debito", None, True),
        ("dinheiro", None, True),
        ("pix", None, True),
        ("pix", date(2026, 12, 10), False),
        ("boleto", None, False),
    ],
)
def test_o_que_nasce_pago(banco, metodo, vencimento, pago):
    comprar(banco, metodo, vencimento=vencimento)
    assert (lancamentos(banco)[0].pago_em is not None) == pago


def test_boleto_parcelado(banco):
    comprar(banco, "boleto", vencimento=date(2027, 1, 31), valor_total=1000, num_parcelas=3)
    itens = lancamentos(banco)
    assert [i.data_vencimento for i in itens] == [date(2027, 1, 31)]
    assert [i.valor for i in itens] == [334]


def test_parte_dos_outros_e_o_resto_e_meu(banco):
    mae = pessoa(banco, "Mãe")
    comprar(banco, "debito", valor_total=2059, partes_de_outros={mae: 1500})
    assert {r.pessoa_id: r.valor for r in banco.scalars(select(Rateio))} == {
        mae: 1500, pessoa(banco): 559,
    }
    with pytest.raises(ErroGasto):
        comprar(banco, "debito", valor_total=100, partes_de_outros={mae: 200})


def test_cartao_so_no_credito(banco):
    with pytest.raises(ErroGasto):
        comprar(banco, "pix", cartao_id=1)
    with pytest.raises(ErroGasto):
        comprar(banco, "credito")


def test_pagar_e_desfazer(banco):
    comprar(banco, "boleto")
    item = gastos.pendentes(banco)[0]
    gastos.marcar_pago(banco, item["id"], HOJE)
    assert gastos.pendentes(banco) == []
    gastos.desfazer_pago(banco, item["id"])
    assert len(gastos.pendentes(banco)) == 1


def test_credito_nao_se_paga_avulso(banco):
    comprar(banco, "credito", cartao_id=1)
    assert gastos.pendentes(banco) == []
    with pytest.raises(ErroGasto):
        gastos.marcar_pago(banco, lancamentos(banco)[0].id, HOJE)


def test_excluir_apaga_parcelas_e_rateios(banco):
    compra = comprar(banco, "boleto", num_parcelas=3)
    gastos.excluir_compra(banco, compra.id)
    assert lancamentos(banco) == [] and banco.scalars(select(Rateio)).all() == []


# --- contas fixas ---
def fixa(sessao, **campos):
    dados = dict(
        descricao="Internet", valor=8999, dia_vencimento=10, metodo="boleto",
        pessoa_id=pessoa(sessao), hoje=HOJE,
    )
    recorrencias.salvar(sessao, **{**dados, **campos})


def datas(sessao):
    return [i.data_vencimento for i in lancamentos(sessao)]


@pytest.mark.parametrize("dia, mes", [(10, date(2026, 12, 1)), (1, date(2027, 1, 1))])
def test_sugestao_de_inicio(dia, mes):
    assert recorrencias.sugerir_inicio(dia, HOJE) == mes


def test_gera_tres_meses_sem_duplicar(banco):
    fixa(banco)
    esperado = [date(2026, 12, 10), date(2027, 1, 10), date(2027, 2, 10)]
    assert datas(banco) == esperado
    assert recorrencias.gerar(banco, HOJE) == 0
    recorrencias.gerar(banco, date(2027, 1, 2))
    assert datas(banco) == esperado + [date(2027, 3, 10)]
    assert all(i.pago_em is None for i in lancamentos(banco))


def test_mes_excluido_nao_volta(banco):
    fixa(banco)
    gastos.excluir_compra(banco, lancamentos(banco)[1].compra_id)
    recorrencias.gerar(banco, HOJE)
    assert datas(banco) == [date(2026, 12, 10), date(2027, 2, 10)]


def test_desativar_apaga_futuras_e_reativar_recria(banco):
    fixa(banco, inicio=date(2026, 11, 1))
    conta = recorrencias.listar(banco)[0]["id"]
    fixa(banco, id=conta, ativa=False)
    assert datas(banco) == [date(2026, 11, 10)]  # a vencida continua devida
    fixa(banco, id=conta, ativa=True)
    assert len(datas(banco)) == 4


def test_novo_valor_preserva_ajuste_do_mes(banco):
    fixa(banco)
    gastos.alterar_valor(banco, lancamentos(banco)[0].id, 9500)
    fixa(banco, id=recorrencias.listar(banco)[0]["id"], valor=10000)
    assert [i.valor for i in lancamentos(banco)] == [9500, 10000, 10000]
    assert sorted(r.valor for r in banco.scalars(select(Rateio))) == [9500, 10000, 10000]


def test_ajuste_mantem_proporcao_do_rateio(banco):
    mae = pessoa(banco, "Mãe")
    compra = comprar(banco, "boleto", partes_de_outros={mae: 500})
    gastos.alterar_valor(banco, lancamentos(banco)[0].id, 1501)
    assert sum(r.valor for r in banco.scalars(select(Rateio))) == 1501
    assert banco.get(Compra, compra.id).valor_total == 1501


def test_assinatura_no_cartao_cai_na_fatura(banco):
    fixa(banco, metodo="credito", cartao_id=1, dia_vencimento=24)
    # dia 24 é o do fechamento: a cobrança vai para a fatura seguinte
    assert datas(banco) == [date(2027, 2, 1), date(2027, 3, 1), date(2027, 4, 1)]
    assert all(i.fatura_id for i in lancamentos(banco))


def test_marcar_dinheiro_reservado_depois(banco):
    compra = comprar(banco, "boleto", num_parcelas=3)
    gastos.editar_lancamento(
        banco, lancamentos(banco)[0].id, nome="X", categoria_id=None,
        partes_de_outros={}, dinheiro_reservado=True,
    )
    assert banco.get(Compra, compra.id).dinheiro_reservado



def test_descricao_opcional_e_salva_na_compra(banco):
    compra = comprar(banco, "debito", descricao="Água de coco")
    assert compra.descricao == "Água de coco"
    assert gastos.ultimas_compras(banco)[0]["descricao"] == "Água de coco"
