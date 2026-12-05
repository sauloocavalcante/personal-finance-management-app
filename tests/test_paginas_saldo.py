"""Telas de Início, Saldos e Pessoas (sem navegador)."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from datetime import date
from streamlit.testing.v1 import AppTest
from db.models import Conta, Pessoa
from db.session import criar_engine, criar_fabrica, migrar
from services import cadastros, gastos

engine = criar_engine()
migrar(engine)
with criar_fabrica(engine)() as s:
    cadastros.criar_dados_iniciais(s)
    s.add_all([Pessoa(nome="Ana"), Conta(nome="Banco")])
    s.commit()
    gastos.criar_compra(s, metodo="boleto", data_compra=date.today(), nome="Luz",
                        valor_total=10000, partes_de_outros={2: 3000})

def ok(app):
    assert not app.exception and not app.error, (app.exception, app.error)

app = AppTest.from_file("app.py", default_timeout=30).run(); ok(app)
assert app.metric[0].value == "-R$ 70,00", app.metric[0].value
assert app.warning  # sem saldo registrado

app.switch_page("pages/saldos.py").run(); ok(app)
app.text_input(key="valor_saldo_0").input("500,00")
app.button(key="registrar_saldo").click().run(); ok(app)
assert app.metric[0].value == "R$ 500,00"
app.button(key="salvar_reserva").click().run(); ok(app)

app.switch_page("pages/pessoas.py").run(); ok(app)
app.text_input(key="valor_2_0").input("10,00")
app.button(key="reembolsar").click().run(); ok(app)
app.button(key="excluir_1").click().run(); ok(app)
app.text_input(key="valor_2_1").input("10,00")
app.button(key="reembolsar").click().run(); ok(app)

app.switch_page("pages/inicio.py").run(); ok(app)
valores = [m.value for m in app.metric]
assert valores == ["R$ 420,00", "R$ 400,00", "R$ 500,00"], valores
"""


def test_saldo_reembolso_e_inicio(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente, capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
