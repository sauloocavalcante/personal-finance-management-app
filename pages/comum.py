"""Pedaços de interface usados por mais de uma tela."""

import pandas as pd
import streamlit as st

from services import cadastros
from services.formatacao import formatar_reais, para_centavos

NOMES_METODOS = {
    "credito": "Crédito",
    "debito": "Débito",
    "pix": "Pix",
    "boleto": "Boleto",
    "dinheiro": "Dinheiro",
}


def reais_para_tela(campo: str):
    """Mostra um campo em centavos como R$ no editor."""
    def converter(linha):
        valor = linha[campo]
        return {**linha, campo: None if valor is None else formatar_reais(valor)}

    return converter


def reais_para_banco(campo: str):
    def converter(linha):
        texto = (linha.get(campo) or "").strip()
        return {**linha, campo: para_centavos(texto) if texto else None}

    return converter


def _para_linhas(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> lista de dicts, trocando NaN por None e ignorando linhas vazias."""
    linhas = []
    for registro in df.to_dict("records"):
        linha = {k: (None if pd.isna(v) else v) for k, v in registro.items()}
        if any(v not in (None, "", False) for k, v in linha.items() if k not in ("ativa", "ativo")):
            linha["id"] = int(linha["id"]) if linha.get("id") is not None else None
            linhas.append(linha)
    return linhas


def editor(modelo, colunas: dict, antes_de_mostrar=None, antes_de_salvar=None):
    """Tabela editável de um cadastro, com botão Salvar."""
    fabrica = st.session_state["fabrica"]
    nome = modelo.__tablename__
    with fabrica() as sessao:
        dados = cadastros.listar(sessao, modelo)
    if antes_de_mostrar:
        dados = [antes_de_mostrar(d) for d in dados]

    # A chave muda depois de salvar, para o editor recarregar do banco.
    versao = st.session_state.get(f"versao_{nome}", 0)
    editado = st.data_editor(
        pd.DataFrame(dados, columns=["id", *cadastros.CAMPOS[modelo]]),
        column_config={"id": None, **colunas},
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        key=f"editor_{nome}_{versao}",
    )

    if st.button("Salvar", key=f"salvar_{nome}", type="primary"):
        try:
            linhas = _para_linhas(editado)
            if antes_de_salvar:
                linhas = [antes_de_salvar(linha) for linha in linhas]
            with fabrica() as sessao:
                cadastros.salvar(sessao, modelo, linhas)
        except ValueError as erro:
            st.error(str(erro))
        else:
            st.session_state[f"versao_{nome}"] = versao + 1
            st.toast("Salvo.")
            st.rerun()
