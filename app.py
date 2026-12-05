"""Entrada do sistema: prepara o banco e monta a navegação."""

from datetime import date

import streamlit as st

from db.session import CAMINHO_BANCO, criar_engine, criar_fabrica, migrar
from services.backup import fazer_backup
from services.cadastros import criar_dados_iniciais
from services.recorrencias import gerar


@st.cache_resource
def preparar_banco():
    """Roda uma vez por execução do servidor."""
    fazer_backup(CAMINHO_BANCO)
    engine = criar_engine()
    migrar(engine)
    fabrica = criar_fabrica(engine)
    with fabrica() as sessao:
        criar_dados_iniciais(sessao)
    return fabrica


st.set_page_config(page_title="Finanças", page_icon="💰", layout="wide")
st.session_state["fabrica"] = preparar_banco()
with st.session_state["fabrica"]() as sessao:
    gerar(sessao, date.today())

if CAMINHO_BANCO.name != "financas.db":
    st.sidebar.warning(f"Banco: {CAMINHO_BANCO.name}")

st.navigation(
    [
        st.Page("pages/inicio.py", title="Início", icon="🏠", default=True),
        st.Page("pages/novo_gasto.py", title="Novo gasto", icon="➕"),
        st.Page("pages/faturas.py", title="Faturas", icon="💳"),
        st.Page("pages/contas.py", title="Pix, boletos e fixas", icon="🧾"),
        st.Page("pages/saldos.py", title="Saldos e reservas", icon="🏦"),
        st.Page("pages/pessoas.py", title="Pessoas", icon="👥"),
        st.Page("pages/receitas.py", title="Receitas", icon="💰"),
        st.Page("pages/dashboards.py", title="Dashboards", icon="📊"),
        st.Page("pages/balanco_pessoal.py", title="Balanço pessoal", icon="💹"),
        st.Page("pages/importar.py", title="Importar", icon="📥"),
        st.Page("pages/configuracoes.py", title="Configurações", icon="⚙️"),
    ]
).run()
