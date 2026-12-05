"""Faturas por cartão e mês. Só interface."""

from datetime import date

import pandas as pd
import streamlit as st

from db.models import Cartao, Categoria, Pessoa
from services import cadastros, faturas, gastos
from services.formatacao import formatar_data, formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()


def mes_texto(mes: date) -> str:
    return f"{mes:%m/%Y}"


def executar(acao, *argumentos):
    try:
        with fabrica() as sessao:
            acao(sessao, *argumentos)
    except ValueError as erro:
        st.error(str(erro))
    else:
        st.rerun()


st.title("Faturas")

with fabrica() as sessao:
    cartoes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Cartao)}
if not cartoes:
    st.info("Cadastre um cartão em Configurações.")
    st.stop()

coluna_cartao, coluna_mes = st.columns(2)
cartao_id = coluna_cartao.selectbox("Cartão", list(cartoes), format_func=cartoes.get)

with fabrica() as sessao:
    atual = faturas.abrir_fatura_atual(sessao, cartao_id, hoje)
    meses = {f["id"]: f["mes"] for f in faturas.listar_faturas(sessao, cartao_id)}
fatura_id = coluna_mes.selectbox(
    "Mês do vencimento",
    list(meses),
    index=list(meses).index(atual),
    format_func=lambda i: mes_texto(meses[i]),
    key=f"mes_{cartao_id}",
)

with fabrica() as sessao:
    dados = faturas.resumo(sessao, fatura_id, hoje)

total, fecha, vence, estado = st.columns(4)
total.metric("Total", formatar_reais(dados["total"]))
fecha.metric("Fechamento", formatar_data(dados["data_fechamento"]))
vence.metric("Vencimento", formatar_data(dados["data_vencimento"]))
estado.metric("Situação", dados["situacao"].capitalize())

if dados["por_pessoa"]:
    st.subheader("Por pessoa")
    st.dataframe(
        pd.DataFrame(
            [(p, formatar_reais(v)) for p, v in dados["por_pessoa"].items()],
            columns=["Pessoa", "Valor"],
        ),
        hide_index=True,
    )

st.subheader("Lançamentos")
itens = dados["lancamentos"]
if itens:
    st.dataframe(
        pd.DataFrame(
            {
                "Data da compra": [formatar_data(i["data_compra"]) for i in itens],
                "Nome": [i["nome"] for i in itens],
                "Descrição": [i["descricao"] or "" for i in itens],
                "Parcela": [i["parcela"] for i in itens],
                "Valor": [formatar_reais(i["valor"]) for i in itens],
                "Divisão": [
                    ", ".join(f"{p}: {formatar_reais(v)}" for p, v in i["rateio"].items())
                    for i in itens
                ],
            }
        ),
        hide_index=True,
        width="stretch",
    )
else:
    st.info("Nenhum lançamento nesta fatura.")

st.subheader("Pagamento")
if dados["paga_em"]:
    st.success(f"Paga em {formatar_data(dados['paga_em'])}.")
    st.caption("O saldo não muda sozinho.")
    st.page_link("pages/saldos.py", label="Registrar novo saldo", icon="🏦")
    if st.button("Desfazer pagamento", key="desfazer"):
        executar(faturas.desfazer_pagamento, fatura_id)
elif hoje >= dados["data_fechamento"]:
    pago_em = st.date_input(
        "Data do pagamento", hoje, format="DD/MM/YYYY", key=f"pago_{fatura_id}"
    )
    if st.button("Marcar como paga", type="primary", key="pagar"):
        executar(faturas.marcar_paga, fatura_id, pago_em)
else:
    st.caption("Disponível depois que a fatura fechar.")

with st.expander("Editar datas desta fatura"):
    with st.form(f"datas_{fatura_id}"):
        fechamento = st.date_input("Fechamento", dados["data_fechamento"], format="DD/MM/YYYY")
        vencimento = st.date_input("Vencimento", dados["data_vencimento"], format="DD/MM/YYYY")
        if st.form_submit_button("Salvar datas"):
            executar(faturas.alterar_datas, fatura_id, fechamento, vencimento)

if itens:
    with st.expander("Mover um lançamento para outra fatura"):
        rotulos = {
            i["id"]: f"{i['nome']} {i['parcela']} ({formatar_reais(i['valor'])})" for i in itens
        }
        escolhido = st.selectbox(
            "Lançamento", list(rotulos), format_func=rotulos.get, key=f"item_{fatura_id}"
        )
        destinos = [faturas.somar_meses(dados["mes"], n) for n in (-2, -1, 1, 2)]
        destino = st.selectbox(
            "Nova fatura", destinos, index=2, format_func=mes_texto, key=f"destino_{fatura_id}"
        )
        if st.button("Mover", key="mover"):
            executar(faturas.mover_lancamento, escolhido, destino)

if itens:
    with st.expander("Editar nome, categoria ou divisão de um lançamento"):
        with fabrica() as sessao:
            categorias = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
            outras = {
                p["id"]: p["nome"]
                for p in cadastros.listar(sessao, Pessoa)
                if not p["sou_eu"]
            }
        por_id = {i["id"]: i for i in itens}
        alvo = st.selectbox(
            "Lançamento", list(por_id), format_func=rotulos.get, key=f"editar_{fatura_id}"
        )
        item = por_id[alvo]
        nome = st.text_input("Nome", item["nome"], key=f"nome_{alvo}")
        descricao = st.text_input("Descrição", item["descricao"] or "", key=f"descricao_{alvo}")
        opcoes = [None, *categorias]
        categoria_id = st.selectbox(
            "Categoria",
            opcoes,
            index=opcoes.index(item["categoria_id"]),
            format_func=lambda i: categorias.get(i, "Sem categoria"),
            key=f"categoria_{alvo}",
        )
        divididos = st.multiselect(
            "Dividir com",
            list(outras),
            default=[p for p in item["partes"] if p in outras],
            format_func=outras.get,
            placeholder="Ninguém",
            key=f"dividir_{alvo}",
        )
        textos = {
            p: st.text_input(
                f"Parte de {outras[p]} (R$)",
                formatar_reais(item["partes"][p]) if p in item["partes"] else "",
                key=f"parte_{alvo}_{p}",
            )
            for p in divididos
        }
        st.caption("O que sobrar é seu. A divisão vale só para este lançamento.")
        if st.button("Salvar alterações", key="salvar_edicao"):
            try:
                partes = {p: para_centavos(t) for p, t in textos.items()}
            except ValueError as erro:
                st.error(str(erro))
            else:
                executar(
                    lambda s: gastos.editar_lancamento(
                        s, alvo, nome=nome, categoria_id=categoria_id, partes_de_outros=partes,
                        descricao=descricao,
                    )
                )
