"""A receber e reembolsos. Só interface."""

from datetime import date

import pandas as pd
import streamlit as st

from db.models import Conta
from services import cadastros, pessoas
from services.formatacao import formatar_data, formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()

st.title("Pessoas")
if aviso := st.session_state.pop("aviso_pessoa", None):
    st.success(aviso)
    st.page_link("pages/saldos.py", label="Registrar novo saldo", icon="🏦")

with fabrica() as sessao:
    resumo = {p["pessoa_id"]: p for p in pessoas.a_receber(sessao, hoje)}
    contas = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Conta) if c["ativa"]}
if not resumo:
    st.info("Cadastre outras pessoas em Configurações.")
    st.stop()

st.dataframe(
    pd.DataFrame(
        {
            "Pessoa": [p["pessoa"] for p in resumo.values()],
            "Cobrado": [formatar_reais(p["cobrado"]) for p in resumo.values()],
            "Reembolsado": [formatar_reais(p["reembolsado"]) for p in resumo.values()],
            "Falta receber": [formatar_reais(p["saldo"]) for p in resumo.values()],
        }
    ),
    hide_index=True,
    width="stretch",
)
st.caption("Valor negativo: a pessoa pagou adiantado.")

pessoa_id = st.selectbox(
    "Ver pessoa", list(resumo), format_func=lambda i: resumo[i]["pessoa"], key="pessoa"
)

st.subheader("Registrar reembolso")
v = st.session_state.get("versao_reembolso", 0)
chave = f"{pessoa_id}_{v}"
texto = st.text_input("Valor recebido (R$)", key=f"valor_{chave}")
data = st.date_input("Data", hoje, format="DD/MM/YYYY", key=f"data_{chave}")
conta_id = st.selectbox(
    "Entrou em qual conta",
    [None, *contas],
    format_func=lambda i: contas.get(i, "Não informar"),
    key=f"conta_{chave}",
)
observacao = st.text_input("Observação", key=f"obs_{chave}")
if st.button("Registrar reembolso", type="primary", key="reembolsar"):
    try:
        with fabrica() as sessao:
            pessoas.registrar_reembolso(
                sessao,
                pessoa_id=pessoa_id,
                data=data,
                valor=para_centavos(texto),
                conta_id=conta_id,
                observacao=observacao,
            )
    except ValueError as erro:
        st.error(str(erro))
    else:
        st.session_state["versao_reembolso"] = v + 1
        st.session_state["aviso_pessoa"] = (
            "Reembolso registrado. O saldo não muda sozinho: registre o saldo novo."
        )
        st.rerun()

with fabrica() as sessao:
    cobrancas = pessoas.extrato(sessao, pessoa_id, hoje)
    reembolsos = pessoas.listar_reembolsos(sessao, pessoa_id)

st.subheader("Cobranças")
if cobrancas:
    st.dataframe(
        pd.DataFrame(
            {
                "Vencimento": [formatar_data(c["vencimento"]) for c in cobrancas],
                "Nome": [c["nome"] for c in cobrancas],
                "Parcela": [c["parcela"] for c in cobrancas],
                "Parte da pessoa": [formatar_reais(c["valor"]) for c in cobrancas],
            }
        ),
        hide_index=True,
        width="stretch",
    )
else:
    st.caption("Nada cobrado.")

st.subheader("Reembolsos")
if not reembolsos:
    st.caption("Nenhum ainda.")
for r in reembolsos:
    linha, botao = st.columns([5, 1])
    nota = f" · {r['observacao']}" if r["observacao"] else ""
    linha.text(f"{formatar_data(r['data'])} · {formatar_reais(r['valor'])}{nota}")
    if botao.button("Excluir", key=f"excluir_{r['id']}"):
        with fabrica() as sessao:
            pessoas.excluir_reembolso(sessao, r["id"])
        st.rerun()
