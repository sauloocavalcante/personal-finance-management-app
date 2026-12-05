from datetime import date

import pytest
from sqlalchemy import select

from db.models import Cartao, Fatura, Importacao, Lancamento, Pessoa, Rateio
from services import cadastros, faturas, gastos
from services.faturas import ErroFatura
from services.gastos import ErroGasto


@pytest.fixture
def banco(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add(Pessoa(nome="Ana"))
    sessao.commit()
    return sessao


def cartao(sessao, nome="Nubank"):
    return sessao.scalars(select(Cartao).where(Cartao.nome == nome)).one()


def pessoa(sessao, nome):
    return sessao.scalars(select(Pessoa.id).where(Pessoa.nome == nome)).one()


def comprar(sessao, data=date(2026, 11, 10), nome="Nubank", **campos):
    campos.setdefault("valor_total", 1000)
    return gastos.criar_compra_credito(
        sessao, cartao_id=cartao(sessao, nome).id, data_compra=data, nome="Loja", **campos
    )


def parcelas(sessao, compra):
    consulta = (
        select(Lancamento)
        .where(Lancamento.compra_id == compra.id)
        .order_by(Lancamento.parcela_numero)
    )
    return list(sessao.scalars(consulta))


def vencimentos(sessao, compra):
    return [p.data_vencimento for p in parcelas(sessao, compra)]


def fatura(sessao, mes, nome="Nubank"):
    return faturas.obter_fatura(sessao, cartao(sessao, nome).id, mes)


# --- casos obrigatórios ---
@pytest.mark.parametrize(
    "nome, compra_em, vence_em",
    [
        ("Nubank", date(2026, 11, 23), date(2026, 12, 1)),
        ("Nubank", date(2026, 11, 24), date(2027, 1, 1)),
        ("Mercado Pago", date(2026, 11, 17), date(2026, 11, 23)),
        ("Mercado Pago", date(2026, 11, 18), date(2026, 12, 23)),
    ],
)
def test_vencimento_conforme_o_fechamento(banco, nome, compra_em, vence_em):
    assert vencimentos(banco, comprar(banco, compra_em, nome)) == [vence_em]


def test_dia_que_nao_existe_no_mes(banco):
    c = Cartao(nome="X", dia_fechamento=31, dia_vencimento=10)
    assert faturas.datas_padrao(c, date(2027, 3, 1)) == (date(2027, 2, 28), date(2027, 3, 10))


# --- parcelas ---
@pytest.mark.parametrize(
    "total, esperado",
    [(10000, [3334, 3333, 3333]), (-10000, [-3334, -3333, -3333]), (300, [100, 100, 100])],
)
def test_sobra_vai_na_primeira(total, esperado):
    assert gastos.dividir_parcelas(total, 3) == esperado


def test_uma_parcela_por_fatura(banco):
    compra = comprar(banco, valor_total=10000, num_parcelas=3)
    assert vencimentos(banco, compra) == [date(2026, 12, 1)]


def test_compra_em_andamento(banco):
    compra = comprar(
        banco, date(2026, 5, 10), valor_total=None, valor_parcela=5000,
        num_parcelas=10, parcela_inicial=7,
    )
    itens = parcelas(banco, compra)
    assert [p.parcela_numero for p in itens] == [7]
    assert compra.valor_total == 5000
    # 10/05 cai na fatura de 06/2026; a 7ª parcela, seis meses depois.
    assert itens[0].data_vencimento == date(2026, 12, 1)


def test_compra_em_andamento_registra_so_a_parcela_e_rateia_o_restante(banco):
    ana = pessoa(banco, "Ana")
    compra = comprar(
        banco, valor_total=None, valor_parcela=5000, num_parcelas=10,
        parcela_inicial=7, partes_de_outros={ana: 8000},
    )
    itens = parcelas(banco, compra)
    assert [i.parcela_numero for i in itens] == [7]
    assert compra.valor_total == 5000
    rateios = {r.pessoa_id: r.valor for r in banco.scalars(select(Rateio))}
    assert rateios == {ana: 2000, pessoa(banco, "Eu"): 3000}


def test_estorno_e_negativo(banco):
    compra = comprar(banco, valor_total=-500)
    assert parcelas(banco, compra)[0].valor == -500


# --- rateio ---
def test_padrao_e_tudo_meu(banco):
    compra = comprar(banco, valor_total=2059)
    rateio = banco.scalars(select(Rateio)).one()
    assert (rateio.pessoa_id, rateio.valor) == (pessoa(banco, "Eu"), compra.valor_total)


@pytest.mark.parametrize("total", [2059, 100, 9999, -2059])
@pytest.mark.parametrize("quantidade", [1, 3, 7, 12])
def test_rateio_fecha_por_parcela_e_por_pessoa(total, quantidade):
    sinal = 1 if total > 0 else -1
    rateio = {1: total - sinal * 40, 2: sinal * 33, 3: sinal * 7}
    valores = gastos.dividir_parcelas(total, quantidade)
    partes = gastos.dividir_rateio(valores, rateio)
    assert [sum(p.values()) for p in partes] == valores
    assert {k: sum(p.get(k, 0) for p in partes) for k in rateio} == rateio
    assert all(v * sinal > 0 for p in partes for v in p.values())


def test_rateio_com_soma_errada(banco):
    with pytest.raises(ErroGasto):
        comprar(banco, valor_total=2059, rateio={pessoa(banco, "Ana"): 1500})


def test_trocar_rateio(banco):
    compra = comprar(banco, valor_total=2059)
    item = parcelas(banco, compra)[0]
    gastos.definir_rateio(
        banco, item.id, {pessoa(banco, "Ana"): 1500, pessoa(banco, "Eu"): 559}
    )
    dados = faturas.resumo(banco, item.fatura_id, date(2026, 11, 10))
    assert dados["por_pessoa"] == {"Ana": 1500, "Eu": 559}
    assert dados["total"] == 2059
    with pytest.raises(ErroGasto):
        gastos.definir_rateio(banco, item.id, {pessoa(banco, "Eu"): 1})


# --- datas editadas ---
def test_adiar_fechamento_traz_compra_manual(banco):
    compra = comprar(banco, date(2026, 11, 24), valor_total=900, num_parcelas=3)
    dezembro = faturas.garantir_fatura(banco, cartao(banco), date(2026, 12, 1))
    faturas.alterar_datas(banco, dezembro.id, date(2026, 11, 26), date(2026, 12, 1))
    assert vencimentos(banco, compra) == [date(2026, 12, 1)]


def test_antecipar_fechamento_empurra_compra_manual(banco):
    compra = comprar(banco, date(2026, 11, 22))
    faturas.alterar_datas(
        banco, fatura(banco, date(2026, 12, 1)).id, date(2026, 11, 21), date(2026, 12, 1)
    )
    assert vencimentos(banco, compra) == [date(2027, 1, 1)]


def test_importada_movida_e_paga_nao_se_movem(banco):
    importacao = Importacao(
        arquivo="x.csv", cartao_id=cartao(banco).id, data_hora=date(2026, 11, 22)
    )
    banco.add(importacao)
    banco.flush()
    importada = comprar(banco, date(2026, 11, 22))
    importada.importacao_id = importacao.id
    movida = comprar(banco, date(2026, 11, 22))
    faturas.mover_lancamento(banco, parcelas(banco, movida)[0].id, date(2026, 12, 1))
    paga = comprar(banco, date(2026, 11, 22))
    parcelas(banco, paga)[0].pago_em = date(2026, 11, 22)
    banco.commit()

    faturas.alterar_datas(
        banco, fatura(banco, date(2026, 12, 1)).id, date(2026, 11, 21), date(2026, 12, 1)
    )
    for compra in (importada, movida, paga):
        assert vencimentos(banco, compra) == [date(2026, 12, 1)]


def test_novo_vencimento_atualiza_lancamentos(banco):
    compra = comprar(banco)
    faturas.alterar_datas(
        banco, fatura(banco, date(2026, 12, 1)).id, date(2026, 11, 24), date(2026, 12, 3)
    )
    assert vencimentos(banco, compra) == [date(2026, 12, 3)]


@pytest.mark.parametrize(
    "fechamento, vencimento",
    [
        (date(2026, 11, 24), date(2027, 1, 1)),  # vencimento mudou de mês
        (date(2026, 10, 20), date(2026, 12, 1)),  # antes da fatura anterior
        (date(2026, 12, 2), date(2026, 12, 1)),  # depois do vencimento
    ],
)
def test_datas_invalidas(banco, fechamento, vencimento):
    comprar(banco)
    with pytest.raises(ErroFatura):
        faturas.alterar_datas(banco, banco.scalars(select(Fatura.id)).one(), fechamento, vencimento)


# --- pagamento e movimentação ---
def test_pagar_e_desfazer(banco):
    compra = comprar(banco)
    alvo = fatura(banco, date(2026, 12, 1))
    with pytest.raises(ErroFatura):
        faturas.marcar_paga(banco, alvo.id, date(2026, 11, 20), hoje=date(2026, 11, 20))
    faturas.marcar_paga(banco, alvo.id, date(2026, 12, 1), hoje=date(2026, 12, 1))
    assert parcelas(banco, compra)[0].pago_em == date(2026, 12, 1)
    # lançamento retroativo em fatura paga já entra pago
    assert parcelas(banco, comprar(banco))[0].pago_em == date(2026, 12, 1)
    faturas.desfazer_pagamento(banco, alvo.id)
    assert parcelas(banco, compra)[0].pago_em is None


def test_mover_lancamento(banco):
    item = parcelas(banco, comprar(banco))[0]
    faturas.mover_lancamento(banco, item.id, date(2027, 1, 1))
    assert (item.data_vencimento, item.fatura_manual) == (date(2027, 1, 1), True)


@pytest.mark.parametrize(
    "mes, esperado",
    [(date(2026, 11, 1), "vencida"), (date(2026, 12, 1), "fechada"),
     (date(2027, 1, 1), "aberta"), (date(2027, 2, 1), "futura")],
)
def test_situacao(banco, mes, esperado):
    alvo = faturas.garantir_fatura(banco, cartao(banco), mes)
    # em 28/11: a de dezembro fechou dia 24 e a aberta é a de janeiro
    assert faturas.situacao(banco, alvo, date(2026, 11, 28)) == esperado


def test_cartao_so_com_fatura_vazia_pode_ser_excluido(banco):
    faturas.abrir_fatura_atual(banco, cartao(banco).id, date(2026, 11, 28))
    restantes = [c for c in cadastros.listar(banco, Cartao) if c["nome"] != "Nubank"]
    cadastros.salvar(banco, Cartao, restantes)
    assert [c["nome"] for c in cadastros.listar(banco, Cartao)] == ["Mercado Pago"]
