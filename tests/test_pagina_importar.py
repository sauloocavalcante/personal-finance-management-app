"""Tela de importação e edição de lançamento.

O AppTest não envia arquivos, então o file_uploader é trocado por um falso.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from datetime import date
import streamlit as st
from streamlit.testing.v1 import AppTest
from sqlalchemy import select
from db.models import Compra, Pessoa, Rateio
from db.session import criar_engine, criar_fabrica, migrar
from services import cadastros, faturas

engine = criar_engine()
migrar(engine)
fabrica = criar_fabrica(engine)
with fabrica() as s:
    cadastros.criar_dados_iniciais(s)
    s.add(Pessoa(nome="Ana"))
    s.commit()

class Falso:
    name = "fatura.csv"
    def getvalue(self):
        linhas = f"date,title,amount\\n{date.today():%Y-%m-%d},Padaria,12.50\\n"
        return linhas.encode()

st.file_uploader = lambda *a, **k: Falso()

def ok(app):
    assert not app.exception and not app.error, (app.exception, app.error)

app = AppTest.from_file("app.py", default_timeout=30).run()
app.switch_page("pages/importar.py").run(); ok(app)
with fabrica() as s:
    aberta = faturas.abrir_fatura_atual(s, 1, date.today())
    mes = next(f["mes"] for f in faturas.listar_faturas(s, 1) if f["id"] == aberta)
app.selectbox(key="mes_importacao").set_value(mes).run(); ok(app)
app.button(key="importar").click().run(); ok(app)
assert "1 criada" in app.success[0].value, app.success[0].value
with fabrica() as s:
    assert [c.nome for c in s.scalars(select(Compra))] == ["Padaria"]

app.switch_page("pages/faturas.py").run(); ok(app)
app.multiselect[0].select(2)
app.run()
app.text_input[-1].input("5,00")
app.button(key="salvar_edicao").click().run(); ok(app)
with fabrica() as s:
    assert sorted(r.valor for r in s.scalars(select(Rateio))) == [500, 750]
"""


def test_importar_e_editar(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente, capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
