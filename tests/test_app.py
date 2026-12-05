"""Abre o app de verdade (sem navegador) contra um banco temporário."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

ROTEIRO = """
from streamlit.testing.v1 import AppTest
app = AppTest.from_file("app.py", default_timeout=30).run()
assert not app.exception, app.exception
app.switch_page("pages/configuracoes.py").run()
assert not app.exception, app.exception
assert len(app.tabs) == 6
app.button(key="backup").click().run()
assert not app.exception and app.success
for chave in ("pessoa", "conta", "cartao", "categoria", "regra_estabelecimento"):
    app.button(key=f"salvar_{chave}").click().run()
    assert not app.exception and not app.error, (chave, app.exception, app.error)
"""


def test_paginas_abrem_e_salvam(tmp_path):
    ambiente = {**os.environ, "FINANCAS_DB": str(tmp_path / "app.db")}
    resultado = subprocess.run(
        [sys.executable, "-c", ROTEIRO], cwd=RAIZ, env=ambiente, capture_output=True, text=True
    )
    assert resultado.returncode == 0, resultado.stderr
