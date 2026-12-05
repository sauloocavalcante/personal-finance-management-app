"""Registro de saldo, evolução e reservas. Só interface."""

from datetime import date, datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from db.models import Reserva
from pages.comum import editor, reais_para_banco, reais_para_tela
from services import saldo
from services.formatacao import formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()

st.title("Saldos e reservas")
if aviso := st.session_state.pop("aviso_saldo", None):
    st.success(aviso)

aba_saldo, aba_reservas = st.tabs(["Saldo", "Reservas"])

with aba_saldo:
    with fabrica() as sessao:
        atuais = saldo.saldos_atuais(sessao, hoje)
        total = saldo.saldo_atual(sessao, hoje)
        evolucao = saldo.evolucao(sessao)
        historico = saldo.historico(sessao)

    if not atuais:
        st.info("Cadastre uma conta (banco, carteira, caixinha) em Configurações.")
    else:
        st.metric("Saldo atual", formatar_reais(total))
        for s in atuais:
            idade = "sem registro" if s["dias"] is None else f"há {s['dias']} dia(s)"
            valor = "—" if s["valor"] is None else formatar_reais(s["valor"])
            st.text(f"{s['conta']}: {valor} · {idade}")

        st.subheader("Registrar saldo")
        v = st.session_state.get("versao_saldo", 0)
        nomes = {s["conta_id"]: s["conta"] for s in atuais}
        conta_id = st.selectbox("Conta", list(nomes), format_func=nomes.get, key="conta_saldo")
        texto = st.text_input("Saldo agora (R$)", key=f"valor_saldo_{v}")
        observacao = st.text_input("Observação", key=f"obs_saldo_{v}")
        if st.button("Registrar", type="primary", key="registrar_saldo"):
            try:
                centavos = para_centavos(texto)
            except ValueError as erro:
                st.error(str(erro))
            else:
                with fabrica() as sessao:
                    saldo.registrar(sessao, conta_id, centavos, datetime.now(), observacao)
                st.session_state["versao_saldo"] = v + 1
                st.session_state["aviso_saldo"] = "Saldo registrado."
                st.rerun()

    if evolucao:
        st.subheader("Evolução do saldo total")
        grafico = px.line(
            x=[e["data"] for e in evolucao],
            y=[e["total"] / 100 for e in evolucao],  # reais só para desenhar o eixo
            markers=True,
            labels={"x": "Data", "y": "Saldo (R$)"},
        )
        grafico.update_layout(separators=",.")
        grafico.update_yaxes(tickformat=",.2f")
        grafico.update_xaxes(tickformat="%d/%m/%Y")
        st.plotly_chart(grafico, width="stretch")

    if historico:
        with st.expander("Histórico de registros"):
            st.dataframe(
                pd.DataFrame(
                    {
                        "Quando": [f"{h['data_hora']:%d/%m/%Y %H:%M}" for h in historico],
                        "Conta": [h["conta"] for h in historico],
                        "Saldo": [formatar_reais(h["valor"]) for h in historico],
                        "Observação": [h["observacao"] or "" for h in historico],
                    }
                ),
                hide_index=True,
                width="stretch",
            )

with aba_reservas:
    st.caption(
        "Dinheiro que está no saldo mas não é para gastar. "
        "Desative a reserva quando não valer mais."
    )
    editor(
        Reserva,
        {
            "nome": st.column_config.TextColumn("Nome", required=True),
            "valor": st.column_config.TextColumn("Valor (R$)", required=True),
            "ativa": st.column_config.CheckboxColumn("Ativa", default=True),
        },
        antes_de_mostrar=reais_para_tela("valor"),
        antes_de_salvar=reais_para_banco("valor"),
    )
