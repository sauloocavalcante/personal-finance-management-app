"""Cadastro de fontes e confirmação de recebimentos efetivos."""
from datetime import date

import pandas as pd
import streamlit as st

from db.models import Conta, Pessoa
from pages.comum import reais_para_banco, reais_para_tela
from services import cadastros, receitas
from services.formatacao import formatar_data, formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()
st.title("Receitas")
st.caption("Cadastre apenas as origens para facilitar o registro. Nenhuma receita futura é projetada ou lançada automaticamente; o dinheiro só entra no balanço quando você registrar o recebimento.")

with fabrica() as sessao:
    fontes = receitas.listar(sessao)
    pessoas = cadastros.listar(sessao, Pessoa)
    contas = [c for c in cadastros.listar(sessao, Conta) if c["ativa"]]

st.subheader("Fontes de receita")
with st.expander("Adicionar ou editar fonte", expanded=not fontes):
    opcoes = {None: "Nova receita", **{r["id"]: r["descricao"] for r in fontes}}
    receita_id = st.selectbox("Fonte", list(opcoes), format_func=opcoes.get)
    atual = next((r for r in fontes if r["id"] == receita_id), {})
    with st.form("form_receita"):
        descricao = st.text_input("Descrição", value=atual.get("descricao", ""))
        valor_txt = st.text_input("Valor habitual de referência (R$)", value=formatar_reais(atual["valor"]).replace("R$ ", "") if atual else "")
        c1, c2, c3 = st.columns(3)
        dia = c1.number_input("Dia habitual (referência)", 1, 31, int(atual.get("dia_previsto", 25)))
        inicio = c2.date_input("Início", value=atual.get("inicio", hoje.replace(day=1)), format="DD/MM/YYYY")
        fim = c3.date_input("Fim (opcional)", value=atual.get("fim"), format="DD/MM/YYYY")
        pessoa_opts = [None, *[p["id"] for p in pessoas]]
        pessoa_id = st.selectbox("Origem (opcional)", pessoa_opts,
            index=pessoa_opts.index(atual.get("pessoa_id")) if atual.get("pessoa_id") in pessoa_opts else 0,
            format_func=lambda i: "Sem pessoa vinculada" if i is None else next(p["nome"] for p in pessoas if p["id"] == i))
        c4, c5 = st.columns(2)
        recorrente = c4.checkbox("Repete mensalmente", value=atual.get("recorrente", True))
        ativa = c5.checkbox("Ativa", value=atual.get("ativa", True))
        salvar = st.form_submit_button("Salvar fonte", type="primary")
    if salvar:
        try:
            valor = para_centavos(valor_txt)
            with fabrica() as sessao:
                receitas.salvar(sessao, receita_id=receita_id, descricao=descricao, valor=valor,
                    dia_previsto=int(dia), inicio=inicio, fim=fim, pessoa_id=pessoa_id,
                    recorrente=recorrente, ativa=ativa)
        except ValueError as erro:
            st.error(str(erro))
        else:
            st.success("Fonte salva.")
            st.rerun()

if fontes:
    st.dataframe(pd.DataFrame([{
        "Fonte": r["descricao"], "Valor de referência": formatar_reais(r["valor"]), "Início": formatar_data(r["inicio"]),
        "Fim": formatar_data(r["fim"]) if r["fim"] else "Sem término",
        "Origem": next((p["nome"] for p in pessoas if p["id"] == r["pessoa_id"]), "Não vinculada"),
        "Situação": "Ativa" if r["ativa"] else "Inativa",
    } for r in fontes]), hide_index=True, width="stretch")

st.divider()
st.subheader("Confirmar recebimento")
fontes_ativas = [r for r in fontes if r["ativa"]]
fonte_opts = [None, *[r["id"] for r in fontes_ativas]]
fonte_id = st.selectbox("Origem do dinheiro", fonte_opts,
    format_func=lambda i: "Outra receita (sem cadastro)" if i is None else next(r["descricao"] for r in fontes_ativas if r["id"] == i))
fonte = next((r for r in fontes_ativas if r["id"] == fonte_id), None)
with st.form("form_recebimento"):
    c1, c2 = st.columns(2)
    valor_recebido = c1.text_input("Valor recebido (R$)", value=formatar_reais(fonte["valor"]).replace("R$ ", "") if fonte else "")
    data_recebida = c2.date_input("Data do recebimento", value=hoje, format="DD/MM/YYYY")
    conta_opts = [None, *[c["id"] for c in contas]]
    conta_id = st.selectbox("Conta onde entrou", conta_opts, format_func=lambda i: "Não informar" if i is None else next(c["nome"] for c in contas if c["id"] == i))
    observacao = st.text_input("Observação (opcional)")
    confirmar = st.form_submit_button("Registrar dinheiro recebido", type="primary")
if confirmar:
    try:
        with fabrica() as sessao:
            receitas.registrar_recebimento(sessao, data=data_recebida,
                valor=para_centavos(valor_recebido), receita_id=fonte_id,
                pessoa_id=fonte["pessoa_id"] if fonte else None,
                conta_id=conta_id, observacao=observacao)
    except ValueError as erro:
        st.error(str(erro))
    else:
        st.success("Recebimento registrado. Para atualizar o saldo bancário, registre o saldo atual da conta em Saldos.")
        st.rerun()

with fabrica() as sessao:
    historico = receitas.recebimentos(sessao)
st.subheader("Histórico de recebimentos")
if historico:
    st.dataframe(pd.DataFrame([{"Data": formatar_data(r["data"]), "Origem": r["descricao"],
        "Pessoa": r["pessoa"], "Valor": formatar_reais(r["valor"]), "Observação": r["observacao"] or ""}
        for r in historico]), hide_index=True, width="stretch")
else:
    st.info("Nenhum recebimento registrado ainda.")
