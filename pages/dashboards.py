"""Dashboards gerais: filtros e análises de gastos por consumo ou vencimento."""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from db.models import Cartao, Categoria, Pessoa
from pages.comum import NOMES_METODOS
from services import cadastros, relatorios
from services.faturas import somar_meses
from services.formatacao import formatar_reais

AZUL, LARANJA = "#257de0", "#f47230"
NOMES_VISOES = {"consumo": "Data de consumo", "vencimento": "Vencimento"}

fabrica = st.session_state["fabrica"]
hoje = date.today()


def mes_texto(mes: date) -> str:
    return f"{mes:%m/%Y}"


def barras(rotulos: list[str], series: list[tuple], horizontal=False, empilhar=False):
    figura = go.Figure()
    for nome, centavos, cor in series:
        valores = [c / 100 for c in centavos]
        figura.add_bar(
            name=nome, x=valores if horizontal else rotulos,
            y=rotulos if horizontal else valores,
            orientation="h" if horizontal else "v",
            marker={"color": cor, "cornerradius": 4},
            customdata=[formatar_reais(c) for c in centavos],
            hovertemplate="%{customdata}<extra>" + nome + "</extra>",
        )
    figura.update_layout(
        barmode="stack" if empilhar else "group", bargap=0.35,
        separators=",.", showlegend=len(series) > 1,
        legend={"orientation": "h", "y": 1.12, "traceorder": "normal"},
        margin={"l": 0, "r": 0, "t": 30, "b": 0},
        height=max(260, 30 * len(rotulos) + 80) if horizontal else 320,
    )
    eixo_valor = {"tickprefix": "R$ ", "tickformat": ",.0f"}
    if horizontal:
        figura.update_xaxes(**eixo_valor)
        figura.update_yaxes(autorange="reversed", type="category")
    else:
        figura.update_yaxes(**eixo_valor)
        figura.update_xaxes(type="category")
    st.plotly_chart(figura, width="stretch")


def tabela(dados: dict):
    st.dataframe(pd.DataFrame(dados), hide_index=True, width="stretch")


st.title("Dashboards")
st.caption("Análise de gastos com filtros por mês, vencimento, pessoa, cartão, método e categoria.")

with fabrica() as sessao:
    lista_pessoas = cadastros.listar(sessao, Pessoa)
    cartoes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Cartao)}
    categorias = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
eu = next(p["id"] for p in lista_pessoas if p["sou_eu"])
pessoas = {p["id"]: p["nome"] for p in lista_pessoas}
pessoas[eu] = f"{pessoas[eu]} (meu gasto)"

c1, c2, c3 = st.columns(3)
meses = [somar_meses(hoje.replace(day=1), n) for n in range(12, -25, -1)]
mes = c1.selectbox("Mês", meses, index=12, format_func=mes_texto, key="mes")
visao = c2.selectbox(
    "Ver por", relatorios.VISOES, index=1,
    format_func=NOMES_VISOES.get, key="visao_dashboard"
)
opcoes_pessoa = [eu, None, *[p for p in pessoas if p != eu]]
pessoa_id = c3.selectbox(
    "Pessoa", opcoes_pessoa, format_func=lambda i: pessoas.get(i, "Todos"), key="pessoa"
)
c4, c5, c6 = st.columns(3)
cartao_id = c4.selectbox(
    "Cartão", [None, *cartoes, relatorios.SEM_CARTAO],
    format_func=lambda i: "Todos" if i is None else cartoes.get(i, "Fora do cartão"),
    key="cartao",
)
metodo = c5.selectbox(
    "Método", [None, *NOMES_METODOS],
    format_func=lambda m: NOMES_METODOS.get(m, "Todos"), key="metodo_filtro",
)
categoria_id = c6.selectbox(
    "Categoria", [None, *categorias, 0],
    format_func=lambda i: "Todas" if i is None else categorias.get(i, relatorios.SEM_CATEGORIA),
    key="categoria",
)

filtros = relatorios.Filtros(pessoa_id, cartao_id, metodo, categoria_id)
with fabrica() as sessao:
    dados = relatorios.painel(sessao, filtros, mes, visao, hoje)

um, dois = st.columns(2)
um.metric(f"Total em {mes_texto(mes)}", formatar_reais(dados["total"]))
dois.metric("Mês anterior", formatar_reais(dados["total_anterior"]))

st.subheader("Gasto total por mês")
evolucao = dados["evolucao"]
barras([mes_texto(e["mes"]) for e in evolucao],
       [("Total", [e["valor"] for e in evolucao], AZUL)])

st.subheader("Por categoria")
itens = dados["categorias"]
if itens:
    barras([i["categoria"] for i in itens],
           [("No mês", [i["valor"] for i in itens], AZUL)], horizontal=True)
    tabela({
        "Categoria": [i["categoria"] for i in itens],
        "No mês": [formatar_reais(i["valor"]) for i in itens],
        "Mês anterior": [formatar_reais(i["anterior"]) for i in itens],
        "Variação": [
            ("+" if i["variacao"] > 0 else "") + formatar_reais(i["variacao"])
            for i in itens
        ],
    })
else:
    st.caption("Sem gastos neste mês e no anterior.")

st.subheader("10 maiores estabelecimentos")
itens = dados["estabelecimentos"]
if itens:
    barras([i["nome"] for i in itens],
           [("Total", [i["valor"] for i in itens], AZUL)], horizontal=True)
else:
    st.caption("Sem gastos neste mês.")

esquerda, direita = st.columns(2)
with esquerda:
    st.subheader("Por pessoa")
    st.caption("Mostra todas, independentemente do filtro de pessoa.")
    itens = dados["pessoas"]
    if itens:
        barras([i["pessoa"] for i in itens],
               [("Total", [i["valor"] for i in itens], AZUL)], horizontal=True)
    else:
        st.caption("Sem gastos neste mês.")
with direita:
    st.subheader("Por método")
    st.caption("Segue todos os filtros.")
    itens = dados["metodos"]
    if itens:
        barras([NOMES_METODOS[i["metodo"]] for i in itens],
               [("Total", [i["valor"] for i in itens], AZUL)], horizontal=True)
    else:
        st.caption("Sem gastos neste mês.")

st.subheader("Orçamento x realizado")
st.caption("Compara com o seu gasto. Os filtros de pessoa, cartão e método não se aplicam.")
itens = dados["orcamento"]
if itens:
    barras([i["categoria"] for i in itens], [
        ("Orçamento", [i["orcamento"] for i in itens], LARANJA),
        ("Realizado", [i["realizado"] for i in itens], AZUL),
    ], horizontal=True)
    tabela({
        "Categoria": [i["categoria"] for i in itens],
        "Orçamento": [formatar_reais(i["orcamento"]) for i in itens],
        "Realizado": [formatar_reais(i["realizado"]) for i in itens],
        "Situação": [
            f"Sobram {formatar_reais(i['restante'])}" if i["restante"] >= 0
            else f"⚠️ Estourou {formatar_reais(-i['restante'])}" for i in itens
        ],
    })
else:
    st.caption("Defina orçamentos nas categorias, em Configurações.")
