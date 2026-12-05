"""Preenche as telas de lançamento de verdade (sem navegador)."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from streamlit.testing.v1 import AppTest
from sqlalchemy import select
from db.models import Compra, Lancamento, Pessoa, Rateio
from db.session import criar_engine, criar_fabrica, migrar
from services import cadastros

engine = criar_engine()
migrar(engine)
fabrica = criar_fabrica(engine)
with fabrica() as s:
    cadastros.criar_dados_iniciais(s)
    s.add(Pessoa(nome="Ana"))
    s.commit()

def ok(app):
    assert not app.exception and not app.error, (app.exception, app.error)

def consultar(modelo):
    with fabrica() as s:
        return s.scalars(select(modelo).order_by(modelo.id)).all()

app = AppTest.from_file("app.py", default_timeout=30).run()
app.switch_page("pages/novo_gasto.py").run(); ok(app)

# crédito em 3x, dividido
app.text_input(key="nome_0").input("Mercado")
app.text_input(key="valor_0").input("100,00")
app.number_input(key="parcelas_0").set_value(3)
app.multiselect(key="dividir_0").select(2)
app.run()
app.text_input(key="parte_2_0").input("40,00")
app.button(key="salvar_gasto").click().run(); ok(app)
assert [l.valor for l in consultar(Lancamento)] == [3334]
assert sum(r.valor for r in consultar(Rateio) if r.pessoa_id == 2) == 1334
assert app.text_input(key="nome_1").value == ""

# boleto
app.radio(key="metodo").set_value("boleto").run()
app.text_input(key="nome_1").input("Luz")
app.text_input(key="valor_1").input("89,99")
app.button(key="salvar_gasto").click().run(); ok(app)

# valor inválido mostra erro
app.text_input(key="nome_2").input("Y")
app.text_input(key="valor_2").input("abc")
app.button(key="salvar_gasto").click().run()
assert app.error and len(consultar(Compra)) == 2

app.switch_page("pages/contas.py").run(); ok(app)
boleto = consultar(Lancamento)[-1]
app.button(key=f"pagar_{boleto.id}").click().run(); ok(app)
assert consultar(Lancamento)[-1].pago_em
app.button(key=f"desfazer_{boleto.id}").click().run(); ok(app)
assert not consultar(Lancamento)[-1].pago_em

# conta fixa nova
app.text_input(key="d_None_0").input("Internet")
app.text_input(key="v_None_0").input("99,90")
app.button(key="salvar_fixa").click().run(); ok(app)
assert len([c for c in consultar(Compra) if c.recorrencia_id]) >= 2
"""


def test_lancar_pagar_e_criar_conta_fixa(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente, capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
