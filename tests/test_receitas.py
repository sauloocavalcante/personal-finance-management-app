from datetime import date

from db.models import Pessoa
from services import cadastros, receitas


def test_receitas_previstas_e_recebimentos_confirmados(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add(Pessoa(nome="Silvino"))
    sessao.commit()
    silvino = sessao.query(Pessoa).filter_by(nome="Silvino").one()
    receitas.salvar(sessao, descricao="Mesada Silvino", valor=15000,
        dia_previsto=25, inicio=date(2026, 12, 1), pessoa_id=silvino.id)
    previsao = receitas.previsoes(sessao, date(2026, 12, 1))
    assert len(previsao) == 1 and previsao[0]["valor"] == 15000
    assert receitas.resumo(sessao, date(2026, 12, 1))["recebido"] == 0
    receitas.registrar_recebimento(sessao, data=date(2026, 12, 25), valor=15000,
        receita_id=1, conta_id=None)
    assert receitas.resumo(sessao, date(2026, 12, 1))["recebido"] == 15000


def test_receita_com_periodo_limitado_e_sem_pessoa(sessao):
    cadastros.criar_dados_iniciais(sessao)
    receitas.salvar(sessao, descricao="Bolsa", valor=80000, dia_previsto=5,
        inicio=date(2026, 12, 1), fim=date(2027, 2, 1), pessoa_id=None)
    assert len(receitas.previsoes(sessao, date(2026, 12, 1))) == 1
    assert len(receitas.previsoes(sessao, date(2027, 1, 1))) == 1
    assert len(receitas.previsoes(sessao, date(2027, 2, 1))) == 1
    assert receitas.previsoes(sessao, date(2027, 3, 1)) == []


def test_recebimento_posterior_ao_saldo_sinaliza_atualizacao(sessao):
    from datetime import datetime
    from db.models import Conta
    from services import saldo

    cadastros.criar_dados_iniciais(sessao)
    conta = Conta(nome="Carteira", ativa=True)
    sessao.add(conta)
    sessao.commit()
    saldo.registrar(sessao, conta.id, 10000, datetime(2026, 12, 1, 10, 0))
    receitas.registrar_recebimento(sessao, data=date(2026, 12, 2), valor=5000,
                                   conta_id=conta.id)
    assert saldo.pagamentos_sem_saldo_novo(sessao)
