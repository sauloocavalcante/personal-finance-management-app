"""Abre os dashboards gerais e o balanço pessoal com dados de teste."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from datetime import date
from streamlit.testing.v1 import AppTest
from db.models import Categoria
from db.session import criar_engine, criar_fabrica, migrar
from services import cadastros, gastos, receitas

engine = criar_engine()
migrar(engine)
fabrica = criar_fabrica(engine)
with fabrica() as s:
    cadastros.criar_dados_iniciais(s)

def ok(app):
    assert not app.exception and not app.error, (app.exception, app.error)

app = AppTest.from_file("app.py", default_timeout=30).run()
app.switch_page("pages/dashboards.py").run(); ok(app)
assert app.metric[0].value == "R$ 0,00"

with fabrica() as s:
    s.add(Categoria(nome="Mercado", orcamento_mensal=1000))
    s.commit()
    gastos.criar_compra(s, metodo="debito", data_compra=date.today(), nome="Padaria",
                        valor_total=1250, categoria_id=1)
app.run(); ok(app)
assert app.metric[0].value == "R$ 12,50", app.metric[0].value

app.switch_page("pages/balanco_pessoal.py").run(); ok(app)
assert app.metric[0].value == "R$ 0,00"
with fabrica() as s:
    receitas.registrar_recebimento(s, data=date.today(), valor=50000,
                                   observacao="Receita teste")
app.run(); ok(app)
assert app.metric[0].value == "R$ 500,00"
"""

def test_dashboards(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente,
        capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
