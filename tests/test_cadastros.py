from datetime import date

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from db.models import Base, Cartao, Compra, Conta, Pessoa
from services import cadastros
from services.cadastros import ErroCadastro


def test_migracao_igual_aos_modelos(sessao):
    contexto = MigrationContext.configure(sessao.connection())
    assert compare_metadata(contexto, Base.metadata) == []


def test_dados_iniciais_nao_duplicam(sessao):
    cadastros.criar_dados_iniciais(sessao)
    cadastros.criar_dados_iniciais(sessao)
    assert [p["nome"] for p in cadastros.listar(sessao, Pessoa)] == ["Eu"]
    cartoes = cadastros.listar(sessao, Cartao)
    assert [(c["dia_fechamento"], c["dia_vencimento"]) for c in cartoes] == [(24, 1), (18, 23)]


def test_cria_atualiza_e_exclui(sessao):
    cadastros.salvar(sessao, Conta, [{"nome": "Banco"}, {"nome": "Carteira"}])
    banco = cadastros.listar(sessao, Conta)[0]
    cadastros.salvar(sessao, Conta, [{**banco, "nome": "Caixinha", "ativa": True}])
    assert [c["nome"] for c in cadastros.listar(sessao, Conta)] == ["Caixinha"]


def test_erro_nao_grava_nada(sessao):
    with pytest.raises(ErroCadastro):
        cadastros.salvar(sessao, Conta, [{"nome": "Banco"}, {"nome": "Banco"}])
    assert cadastros.listar(sessao, Conta) == []


def test_exige_exatamente_um_sou_eu(sessao):
    with pytest.raises(ErroCadastro):
        cadastros.salvar(sessao, Pessoa, [{"nome": "A", "sou_eu": False}])


def test_troca_quem_sou_eu(sessao):
    cadastros.salvar(sessao, Pessoa, [{"nome": "A", "sou_eu": True}, {"nome": "B"}])
    a, b = cadastros.listar(sessao, Pessoa)
    cadastros.salvar(sessao, Pessoa, [{**a, "sou_eu": False}, {**b, "sou_eu": True}])
    assert [p["sou_eu"] for p in cadastros.listar(sessao, Pessoa)] == [False, True]


def test_nao_exclui_cartao_em_uso(sessao):
    cadastros.criar_dados_iniciais(sessao)
    cartao = cadastros.listar(sessao, Cartao)[0]
    sessao.add(
        Compra(
            data_compra=date(2026, 11, 23), descricao_original="x", nome="x",
            metodo="credito", cartao_id=cartao["id"], valor_total=100,
        )
    )
    sessao.commit()
    with pytest.raises(ErroCadastro, match="em uso"):
        cadastros.salvar(sessao, Cartao, [])
    assert len(cadastros.listar(sessao, Cartao)) == 2


def test_recusa_dia_invalido(sessao):
    with pytest.raises(ErroCadastro):
        cadastros.salvar(sessao, Cartao, [{"nome": "X", "dia_fechamento": 32, "dia_vencimento": 1}])
