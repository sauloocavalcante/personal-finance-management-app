"""Abre a tela de Faturas com dados e usa os botões."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from datetime import date, timedelta
from streamlit.testing.v1 import AppTest
from db.session import criar_engine, criar_fabrica, migrar
from services import cadastros, gastos

engine = criar_engine()
migrar(engine)
with criar_fabrica(engine)() as s:
    cadastros.criar_dados_iniciais(s)
    # compra antiga: a fatura dela já fechou
    gastos.criar_compra_credito(s, cartao_id=1, data_compra=date.today() - timedelta(days=70),
                                nome="Loja", valor_total=9000, num_parcelas=6)

app = AppTest.from_file("app.py", default_timeout=30).run()
app.switch_page("pages/faturas.py").run()
assert not app.exception, app.exception
assert len(app.metric) == 4

mes = app.selectbox(key="mes_1")
mes.select_index(0).run()
assert app.metric[0].value == "R$ 15,00", app.metric[0].value
app.button(key="pagar").click().run()
assert not app.exception and not app.error, (app.exception, app.error)
assert app.metric[3].value == "Paga", app.metric[3].value
app.button(key="desfazer").click().run()
assert not app.exception and app.metric[3].value != "Paga"
app.button(key="mover").click().run()
assert not app.exception and not app.error, (app.exception, app.error)
assert app.metric[0].value == "R$ 0,00", app.metric[0].value
"""


def test_tela_de_faturas(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente, capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
