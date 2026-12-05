"""Importação do CSV do Nubank com prévia editável. Só interface."""

import hashlib
from datetime import date

import pandas as pd
import streamlit as st

from db.models import Cartao, Categoria, Pessoa
from services import cadastros, faturas, importacao
from services.formatacao import formatar_data, formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()
ACOES = {"criar": "Criar", "vincular": "Vincular", "ignorar": "Ignorar"}

st.title("Importar fatura do Nubank")
if aviso := st.session_state.pop("aviso_importacao", None):
    st.success(aviso)
st.caption(
    "CSV com as colunas date, title e amount. "
    "O Mercado Pago, por enquanto, é lançado à mão em Novo gasto."
)

with fabrica() as sessao:
    cartoes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Cartao) if c["ativo"]}
    categorias = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
    outras = {
        p["id"]: p["nome"] for p in cadastros.listar(sessao, Pessoa) if not p["sou_eu"]
    }
if not cartoes:
    st.info("Cadastre um cartão em Configurações.")
    st.stop()

esquerda, direita = st.columns(2)
cartao_id = esquerda.selectbox(
    "Cartão",
    list(cartoes),
    index=next((i for i, n in enumerate(cartoes.values()) if "nubank" in n.lower()), 0),
    format_func=cartoes.get,
    key="cartao_importacao",
)
meses = [faturas.somar_meses(hoje.replace(day=1), n) for n in range(1, -13, -1)]
mes = direita.selectbox(
    "Este arquivo é da fatura com vencimento em",
    meses,
    index=None,
    placeholder="Escolha o mês",
    format_func=lambda m: f"{m:%m/%Y}",
    key="mes_importacao",
)

v = st.session_state.get("versao_importacao", 0)
arquivo = st.file_uploader("Arquivo CSV", type="csv", key=f"arquivo_{v}")
if not arquivo or not mes:
    st.stop()
conteudo = arquivo.getvalue()

try:
    with fabrica() as sessao:
        linhas = importacao.previa(sessao, cartao_id, mes, conteudo)
except ValueError as erro:
    st.error(str(erro))
    st.stop()

revisar = [x for x in linhas if x["tipo"] not in ("pagamento", "saldo_anterior", "ja_importada")]
puladas = len(linhas) - len(revisar)
if puladas:
    st.caption(f"{puladas} linha(s) fora da prévia: já importadas, pagamento ou saldo da fatura anterior.")
if not revisar:
    st.info("Nada novo neste arquivo.")
    st.stop()


def id_por_nome(mapa: dict, nome):
    return next((i for i, n in mapa.items() if n == nome), None)


tabela = pd.DataFrame(
    {
        "Situação": [x["situacao"] for x in revisar],
        "Ação": [ACOES[x["acao"]] for x in revisar],
        "Data": [formatar_data(x["data"]) for x in revisar],
        "Nome na fatura": [x["titulo"] for x in revisar],
        "Valor": [formatar_reais(x["valor"]) for x in revisar],
        "Descrição": [""] * len(revisar),
        "Nome": [x["nome"] for x in revisar],
        "Categoria": pd.Series([categorias.get(x["categoria_id"]) for x in revisar], dtype=object),
        "Pessoa": pd.Series([None] * len(revisar), dtype=object),
        "Parte dela (R$)": pd.Series([None] * len(revisar), dtype=object),
        "Salvar regra": [False] * len(revisar),
    }
)
marca = hashlib.md5(conteudo).hexdigest()[:8]
editado = st.data_editor(
    tabela,
    hide_index=True,
    width="stretch",
    disabled=["Situação", "Data", "Nome na fatura", "Valor"],
    column_config={
        "Ação": st.column_config.SelectboxColumn(options=list(ACOES.values()), required=True),
        "Categoria": st.column_config.SelectboxColumn(options=list(categorias.values())),
        "Pessoa": st.column_config.SelectboxColumn(options=list(outras.values())),
        "Parte dela (R$)": st.column_config.TextColumn(),
    },
    key=f"previa_{marca}_{cartao_id}_{mes}_{v}",
)
st.caption(
    "Pessoa em branco: é tudo seu. Pessoa sem parte: o valor inteiro é dela. "
    "A descrição é uma anotação sua para lembrar o que foi comprado. "
    "Ao vincular, o nome, a categoria e a divisão que você já tinha são mantidos. "
    "“Salvar regra” aplica nome e categoria às próximas importações."
)

ja_paga = st.checkbox("Esta fatura já foi paga", key=f"ja_paga_{v}")
paga_em = None
if ja_paga:
    paga_em = st.date_input("Data do pagamento", hoje, format="DD/MM/YYYY", key=f"paga_em_{v}")

if st.button("Importar", type="primary", key="importar"):
    try:
        decisoes = {}
        for item, (_, linha) in zip(revisar, editado.iterrows()):
            texto = lambda coluna: "" if pd.isna(linha[coluna]) else str(linha[coluna]).strip()
            parte = texto("Parte dela (R$)")
            decisoes[item["indice"]] = {
                "acao": id_por_nome(ACOES, linha["Ação"]),
                "nome": texto("Nome"),
                "descricao": texto("Descrição"),
                "categoria_id": id_por_nome(categorias, texto("Categoria")),
                "pessoa_id": id_por_nome(outras, texto("Pessoa")),
                "parte": para_centavos(parte) if parte else None,
                "salvar_regra": bool(linha["Salvar regra"]),
            }
        with fabrica() as sessao:
            contagem = importacao.importar(
                sessao,
                cartao_id=cartao_id,
                mes=mes,
                arquivo=arquivo.name,
                conteudo=conteudo,
                decisoes=decisoes,
                paga_em=paga_em,
                hoje=hoje,
            )
    except ValueError as erro:
        st.error(str(erro))
    else:
        st.session_state["versao_importacao"] = v + 1
        st.session_state["aviso_importacao"] = (
            f"Importação concluída: {contagem['criadas']} criada(s), "
            f"{contagem['vinculadas']} vinculada(s), {contagem['ignoradas']} ignorada(s)."
        )
        st.rerun()
