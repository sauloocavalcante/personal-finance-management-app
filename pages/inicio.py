"""Quanto posso gastar. Só interface: as contas vêm prontas do serviço."""

from datetime import date

import pandas as pd
import streamlit as st

from services import disponivel, saldo
from services.formatacao import formatar_data, formatar_reais

fabrica = st.session_state["fabrica"]
hoje = date.today()

with fabrica() as sessao:
    dados = disponivel.calcular(sessao, hoje)
    desatualizado = saldo.pagamentos_sem_saldo_novo(sessao)
totais = dados["totais"]


def tabela(linhas: list[tuple], colunas: list[str]):
    st.dataframe(pd.DataFrame(linhas, columns=colunas), hide_index=True, width="stretch")


st.title("Início")
if not any(s["valor"] is not None for s in dados["saldos"]):
    st.warning("Nenhum saldo registrado: o disponível abaixo considera saldo zero.")
    st.page_link("pages/saldos.py", label="Registrar saldo", icon="🏦")
if desatualizado:
    st.warning("Há pagamento ou reembolso posterior ao último saldo. Registre o saldo novo.")
    st.page_link("pages/saldos.py", label="Atualizar saldo", icon="🏦")

um, dois, tres = st.columns(3)
um.metric("Posso gastar (esperado)", formatar_reais(dados["esperado"]))
dois.metric("Garantido", formatar_reais(dados["garantido"]))
tres.metric("Saldo atual", formatar_reais(totais["saldo"]))
st.caption(
    "Esperado conta com o que te devem; garantido, não. "
    f"Contas fora do cartão até {formatar_data(dados['limite'])}."
)

st.subheader("A conta aberta")
linhas = []
for s in dados["saldos"]:
    texto = "sem registro" if s["dias"] is None else f"atualizado há {s['dias']} dia(s)"
    linhas.append(("Saldo", f"{s['conta']} ({texto})", formatar_reais(s["valor"] or 0)))
for c in dados["contas"]:
    descricao = f"{c['descricao']} · vence {formatar_data(c['vencimento'])}"
    linhas.append(("(-) A pagar", descricao, formatar_reais(c["valor"])))
for r in dados["reservas"]:
    linhas.append(("(-) Reserva", r["nome"], formatar_reais(r["valor"])))
for p in dados["pessoas"]:
    tipo = "(+) A receber" if p["saldo"] > 0 else "(-) Pago adiantado"
    linhas.append((tipo, p["pessoa"], formatar_reais(abs(p["saldo"]))))
linhas.append(("= Esperado", "", formatar_reais(dados["esperado"])))
linhas.append(("= Garantido", "", formatar_reais(dados["garantido"])))
tabela(linhas, ["Tipo", "Descrição", "Valor"])

st.subheader("Faturas e próximos vencimentos")
if dados["contas"]:
    tabela(
        [
            (
                c["descricao"],
                formatar_data(c["fechamento"]) if c["fechamento"] else "",
                formatar_data(c["vencimento"]),
                c["situacao"].capitalize(),
                formatar_reais(c["valor"]),
            )
            for c in dados["contas"]
        ],
        ["Conta", "Fechamento", "Vencimento", "Situação", "Valor"],
    )
else:
    st.caption("Nada a pagar no período.")

st.subheader("Quem me deve")
devedores = [p for p in dados["pessoas"] if p["saldo"] > 0]
if devedores:
    tabela([(p["pessoa"], formatar_reais(p["saldo"])) for p in devedores], ["Pessoa", "Valor"])
else:
    st.caption("Ninguém te deve nada.")
