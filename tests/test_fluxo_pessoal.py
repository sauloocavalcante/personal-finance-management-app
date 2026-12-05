from datetime import date

from db.models import Categoria, Pessoa
from services import cadastros, gastos, relatorios
from services.faturas import marcar_paga


def setup(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add(Categoria(nome="Mercado"))
    sessao.commit()


def test_fluxo_pessoal_nao_duplica_fatura_e_usa_data_pagamento(sessao):
    setup(sessao)
    cartao = 1
    compra = gastos.criar_compra(
        sessao, metodo="credito", cartao_id=cartao,
        data_compra=date(2026, 11, 10), nome="Mercado",
        valor_total=30000, categoria_id=1, hoje=date(2026, 11, 28),
    )
    lancamento = sessao.query(gastos.Lancamento).filter_by(compra_id=compra.id).one()
    fatura_id = lancamento.fatura_id
    # Compra no crédito só entra no fluxo quando a fatura é efetivamente paga.
    assert relatorios.despesas_pagas(sessao, date(2026, 12, 1)) == []
    marcar_paga(sessao, fatura_id, date(2027, 1, 5), hoje=date(2027, 1, 5))
    linhas = relatorios.despesas_pagas(sessao, date(2027, 1, 1))
    assert len(linhas) == 1
    assert linhas[0]["valor"] == 30000
    assert linhas[0]["data"] == date(2027, 1, 5)
    # A mesma compra não é contabilizada no mês do consumo nem no vencimento,
    # mas somente uma vez na data efetiva em que a fatura foi paga.
    assert relatorios.despesas_pagas(sessao, date(2026, 11, 1)) == []
    assert relatorios.despesas_pagas(sessao, date(2026, 12, 1)) == []


def test_fluxo_pessoal_considera_somente_parte_do_usuario(sessao):
    setup(sessao)
    mae = Pessoa(nome="Mãe")
    sessao.add(mae)
    sessao.commit()
    gastos.criar_compra(
        sessao, metodo="debito", data_compra=date(2026, 12, 10),
        nome="Farmácia", valor_total=10000, categoria_id=1,
        partes_de_outros={mae.id: 4000}, hoje=date(2026, 12, 10),
    )
    linhas = relatorios.despesas_pagas(sessao, date(2026, 12, 1))
    assert len(linhas) == 1
    assert linhas[0]["valor"] == 6000
