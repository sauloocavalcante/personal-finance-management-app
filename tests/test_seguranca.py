"""Backup, exportação, dados de demonstração e regras de arquitetura."""

import io
import sqlite3
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

import seed_demo
from db.models import Compra, Lancamento, Rateio
from db.session import criar_engine, criar_fabrica
from services import backup, cadastros, disponivel, exportacao, gastos

RAIZ = Path(__file__).resolve().parent.parent


def test_backup_mantem_dez_e_nao_apaga_outros(tmp_path):
    banco = tmp_path / "financas.db"
    assert backup.fazer_backup(banco) is None  # ainda não existe
    with sqlite3.connect(banco) as conexao:
        conexao.execute("create table t (x)")
        conexao.execute("insert into t values (42)")
    (tmp_path / "backups").mkdir()
    manual = tmp_path / "backups" / "antes_da_etapa2.db"
    outro = tmp_path / "backups" / "demo_20200101_000000_000000.db"
    manual.write_text("x")
    outro.write_text("x")

    inicio = datetime(2026, 12, 1)
    for i in range(13):
        ultimo = backup.fazer_backup(banco, inicio + timedelta(minutes=i))
    copias = backup.listar(banco)
    assert len(copias) == 10 and copias[0] == ultimo
    assert manual.exists() and outro.exists()
    with sqlite3.connect(ultimo) as conexao:
        assert conexao.execute("select x from t").fetchone() == (42,)


def test_exportacao(sessao):
    cadastros.criar_dados_iniciais(sessao)
    gastos.criar_compra(
        sessao, metodo="debito", data_compra=date(2026, 11, 10),
        nome="=cmd", valor_total=-123456,
    )
    with zipfile.ZipFile(io.BytesIO(exportacao.exportar_zip(sessao))) as pacote:
        linhas = pacote.read("gastos.csv").decode("utf-8-sig").splitlines()
        bruto = pacote.read("tabelas/compra.csv").decode()
        assert "tabelas/rateio.csv" in pacote.namelist()
    assert linhas[1].startswith("10/11/2026;10/11/2026;10/11/2026;'=cmd;")
    assert linhas[1].endswith(";-1234,56")
    assert "-123456" in bruto and "2026-11-10" in bruto


@pytest.mark.parametrize("hoje", [date(2026, 12, 5), date(2027, 3, 1), date(2027, 1, 31)])
def test_dados_de_demonstracao_sao_coerentes(tmp_path, hoje):
    caminho = seed_demo.criar_demo(tmp_path / "demo.db", hoje)
    engine = criar_engine(caminho)
    with criar_fabrica(engine)() as sessao:
        assert sessao.scalars(select(Compra)).first()
        for lancamento in sessao.scalars(select(Lancamento)):
            partes = sessao.scalars(
                select(Rateio.valor).where(Rateio.lancamento_id == lancamento.id)
            )
            assert sum(partes) == lancamento.valor
        resultado = disponivel.calcular(sessao, hoje)
        assert resultado["totais"]["saldo"] == 570000
        assert "reserva_automatica" not in resultado["totais"]
        assert resultado["totais"]["a_receber"] > 0
    engine.dispose()


def test_demonstracao_recusa_o_banco_real(tmp_path):
    with pytest.raises(SystemExit):
        seed_demo.criar_demo(tmp_path / "financas.db")


def test_servicos_nao_dependem_do_streamlit():
    for arquivo in (RAIZ / "services").glob("*.py"):
        assert "streamlit" not in arquivo.read_text(), arquivo.name


def test_streamlit_so_local():
    config = (RAIZ / ".streamlit" / "config.toml").read_text()
    assert 'address = "localhost"' in config and "gatherUsageStats = false" in config
