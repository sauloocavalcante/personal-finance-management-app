"""Balanço pessoal baseado em dinheiro efetivamente recebido e pago."""

from datetime import date

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import select

from db.models import Pessoa
from services import receitas, relatorios
from services.faturas import somar_meses
from services.formatacao import formatar_data, formatar_reais

fabrica = st.session_state["fabrica"]
hoje = date.today()
st.title("Balanço pessoal")
st.caption(
    "Fluxo de caixa: receitas na data em que foram recebidas e despesas na data em que "
    "foram pagas. Faturas são contabilizadas uma única vez, na data do pagamento."
)

meses = [somar_meses(hoje.replace(day=1), n) for n in range(11, -13, -1)]
mes = st.selectbox("Mês de referência", meses, index=11,
                   format_func=lambda m: m.strftime("%m/%Y"), key="balanco_mes")

with fabrica() as sessao:
    eu = sessao.scalar(select(Pessoa).where(Pessoa.sou_eu.is_(True)))
    if eu is None:
        st.error("Cadastre quem é você em Configurações.")
        st.stop()
    despesas = relatorios.despesas_pagas(sessao, mes)
    todas_despesas = relatorios.despesas_pagas(sessao)
    recebidos = receitas.recebimentos(sessao, mes)
    todos_recebimentos = receitas.recebimentos(sessao)

total_receitas = sum(r["valor"] for r in recebidos)
total_despesas = sum(r["valor"] for r in despesas)
saldo_mes = total_receitas - total_despesas

c1, c2, c3 = st.columns(3)
c1.metric("Receitas recebidas", formatar_reais(total_receitas), delta="Dinheiro que entrou")
c2.metric("Despesas pagas", formatar_reais(total_despesas), delta="Somente sua parte",
          delta_color="inverse")
c3.metric("Balanço do mês", formatar_reais(saldo_mes),
          delta="Positivo" if saldo_mes >= 0 else "Negativo",
          delta_color="normal" if saldo_mes >= 0 else "inverse")

meses_hist = [somar_meses(mes, n) for n in range(-11, 1)]
receita_por_mes = {}
for r in todos_recebimentos:
    chave = r["data"].replace(day=1)
    receita_por_mes[chave] = receita_por_mes.get(chave, 0) + r["valor"]
despesa_por_mes = {}
for r in todas_despesas:
    chave = r["data"].replace(day=1)
    despesa_por_mes[chave] = despesa_por_mes.get(chave, 0) + r["valor"]
serie = pd.DataFrame({
    "Mês": [m.strftime("%m/%Y") for m in meses_hist],
    "Receitas": [receita_por_mes.get(m, 0) / 100 for m in meses_hist],
    "Despesas pagas": [despesa_por_mes.get(m, 0) / 100 for m in meses_hist],
})
st.subheader("Receitas x despesas pagas")
fig = go.Figure()
fig.add_bar(x=serie["Mês"], y=serie["Receitas"], name="Receitas",
            marker_color="#16a34a")
fig.add_bar(x=serie["Mês"], y=serie["Despesas pagas"], name="Despesas pagas",
            marker_color="#e87935")
fig.update_layout(barmode="group", height=330,
                  margin={"l": 0, "r": 0, "t": 25, "b": 0},
                  legend={"orientation": "h", "y": 1.12},
                  separators=",.", yaxis={"tickprefix": "R$ ", "tickformat": ",.0f"})
st.plotly_chart(fig, width="stretch")

esq, dir = st.columns(2)
with esq:
    st.subheader("Receitas por origem")
    if recebidos:
        por_origem = {}
        for r in recebidos:
            por_origem[r["descricao"]] = por_origem.get(r["descricao"], 0) + r["valor"]
        origem = sorted(por_origem.items(), key=lambda x: x[1], reverse=True)
        graf = px.pie(names=[x[0] for x in origem],
                      values=[x[1] / 100 for x in origem], hole=0.48,
                      color_discrete_sequence=px.colors.qualitative.Safe)
        graf.update_traces(textposition="inside", textinfo="percent+label")
        graf.update_layout(height=350, margin={"l": 0, "r": 0, "t": 10, "b": 10})
        st.plotly_chart(graf, width="stretch")
    else:
        st.caption("Nenhuma receita recebida neste mês.")
with dir:
    st.subheader("Despesas pagas por categoria")
    if despesas:
        categorias = {}
        for r in despesas:
            categorias[r["categoria"]] = categorias.get(r["categoria"], 0) + r["valor"]
        ordem = sorted(categorias.items(), key=lambda x: x[1], reverse=True)
        nomes = [x[0] for x in ordem]
        valores = [x[1] for x in ordem]
        a, b = st.columns(2)
        with a:
            pizza = px.pie(names=nomes, values=[v / 100 for v in valores],
                           hole=0.48, color_discrete_sequence=px.colors.qualitative.Safe)
            pizza.update_traces(textposition="inside", textinfo="percent+label")
            pizza.update_layout(height=350, margin={"l": 0, "r": 0, "t": 10, "b": 10})
            ev_pizza = st.plotly_chart(pizza, width="stretch", on_select="rerun",
                                       selection_mode="points", key="balanco_pizza")
        with b:
            barras = px.bar(x=[v / 100 for v in valores], y=nomes, orientation="h",
                            labels={"x": "Valor (R$)", "y": "Categoria"},
                            color=[v / 100 for v in valores],
                            color_continuous_scale="Oranges")
            barras.update_layout(height=350, showlegend=False, coloraxis_showscale=False,
                                 margin={"l": 0, "r": 0, "t": 10, "b": 10},
                                 yaxis={"autorange": "reversed"})
            barras.update_xaxes(tickprefix="R$ ", tickformat=",.0f")
            ev_barras = st.plotly_chart(barras, width="stretch", on_select="rerun",
                                        selection_mode="points", key="balanco_barras")
        categoria_escolhida = None
        for evento in (ev_pizza, ev_barras):
            pontos = evento.selection.get("points", []) if evento else []
            if pontos:
                idx = pontos[0].get("point_index")
                if idx is not None and 0 <= idx < len(nomes):
                    categoria_escolhida = nomes[idx]
                    break
        filtradas = [r for r in despesas if not categoria_escolhida or
                     r["categoria"] == categoria_escolhida]
        st.markdown("#### " + (f"Lançamentos: {categoria_escolhida}"
                               if categoria_escolhida else "Lançamentos pagos no mês"))
        st.caption("Clique em uma fatia ou barra para filtrar os lançamentos.")
        st.dataframe(pd.DataFrame([{
            "Pagamento": formatar_data(r["data"]), "Descrição": r["nome"],
            "Categoria": r["categoria"], "Minha parte": formatar_reais(r["valor"]),
            "Forma": r["metodo"].capitalize(),
        } for r in filtradas]), hide_index=True, width="stretch")
    else:
        st.caption("Nenhuma despesa paga neste mês.")

st.divider()
a, b = st.columns(2)
with a:
    st.subheader("Recebimentos confirmados")
    if recebidos:
        st.dataframe(pd.DataFrame([{
            "Data": formatar_data(r["data"]), "Origem": r["descricao"],
            "Valor": formatar_reais(r["valor"]),
        } for r in recebidos]), hide_index=True, width="stretch")
    else:
        st.caption("Nenhuma receita recebida neste mês.")
with b:
    st.subheader("Composição das despesas pagas")
    if despesas:
        st.dataframe(pd.DataFrame([{
            "Data do pagamento": formatar_data(r["data"]), "Despesa": r["nome"],
            "Categoria": r["categoria"], "Sua parte": formatar_reais(r["valor"]),
        } for r in despesas]), hide_index=True, width="stretch")
    else:
        st.caption("Nenhum pagamento registrado neste mês.")
