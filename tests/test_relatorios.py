from datetime import date

import pytest

from db.models import Categoria, Pessoa
from services import cadastros, gastos, recorrencias, relatorios
from services.relatorios import Filtros

NOV, DEZ, JAN = date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)
HOJE = date(2026, 11, 28)
EU, MAE, MERCADO = 1, 2, 1


@pytest.fixture
def banco(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add_all([Pessoa(nome="Mãe"), Categoria(nome="Mercado", orcamento_mensal=5000)])
    sessao.commit()
    return sessao


def comprar(sessao, **campos):
    dados = dict(metodo="debito", data_compra=date(2026, 11, 10), nome="Loja", valor_total=1000)
    return gastos.criar_compra(sessao, hoje=HOJE, **{**dados, **campos})


def painel(sessao, mes=NOV, visao="consumo", **filtros):
    return relatorios.painel(sessao, Filtros(**filtros), mes, visao, HOJE)


def test_banco_vazio(banco):
    dados = painel(banco)
    assert dados["total"] == 0
    assert dados["categorias"] == dados["estabelecimentos"] == []
    assert "comprometido" not in dados


def test_duas_visoes_de_mes(banco):
    comprar(banco, metodo="credito", cartao_id=1)  # compra em nov, vence em dez
    assert painel(banco, NOV, "consumo")["total"] == 1000
    assert painel(banco, NOV, "vencimento")["total"] == 0
    assert painel(banco, DEZ, "vencimento")["total"] == 1000


def test_parcela_conta_no_mes_da_fatura(banco):
    comprar(banco, metodo="credito", cartao_id=1, valor_total=3000, num_parcelas=3)
    assert painel(banco, NOV)["total"] == 0
    assert [painel(banco, m)["total"] for m in (DEZ, JAN)] == [1000, 0]


def test_meu_gasto_e_estorno(banco):
    comprar(banco, partes_de_outros={MAE: 400})
    comprar(banco, valor_total=-100)
    assert painel(banco, pessoa_id=EU)["total"] == 500
    dados = painel(banco, pessoa_id=MAE)
    assert dados["total"] == 400
    # o gráfico por pessoa ignora o filtro de pessoa
    assert dados["pessoas"] == [{"pessoa": "Eu", "valor": 500}, {"pessoa": "Mãe", "valor": 400}]


def test_filtros(banco):
    comprar(banco, categoria_id=MERCADO)
    comprar(banco, metodo="credito", cartao_id=1, valor_total=300)
    assert painel(banco, categoria_id=MERCADO)["total"] == 1000
    assert painel(banco, categoria_id=0)["total"] == 300
    assert painel(banco, cartao_id=1)["total"] == 300
    assert painel(banco, cartao_id=relatorios.SEM_CARTAO)["total"] == 1000
    assert painel(banco, metodo="debito")["total"] == 1000


def test_variacao_top_e_evolucao(banco):
    comprar(banco, data_compra=date(2026, 10, 5), categoria_id=MERCADO, valor_total=700)
    comprar(banco, categoria_id=MERCADO)
    for i in range(12):
        comprar(banco, nome=f"L{i:02d}", valor_total=100 + i)
    dados = painel(banco)
    mercado = next(c for c in dados["categorias"] if c["categoria"] == "Mercado")
    assert (mercado["valor"], mercado["anterior"], mercado["variacao"]) == (1000, 700, 300)
    assert len(dados["estabelecimentos"]) == 10
    assert dados["estabelecimentos"][0] == {"nome": "Loja", "valor": 1000}
    assert len(dados["evolucao"]) == 12
    assert [e["valor"] for e in dados["evolucao"][-3:]] == [0, 700, dados["total"]]


def test_orcamento_considera_so_o_meu(banco):
    comprar(banco, categoria_id=MERCADO, valor_total=9000, partes_de_outros={MAE: 3000})
    item = painel(banco, pessoa_id=MAE, metodo="pix")["orcamento"][0]
    assert (item["orcamento"], item["realizado"], item["restante"]) == (5000, 6000, -1000)
