"""Cadastros básicos. Só interface: validação e gravação ficam no serviço."""

from datetime import date

import streamlit as st

from db.models import Cartao, Categoria, Conta, Pessoa, RegraEstabelecimento
from db.session import CAMINHO_BANCO
from pages.comum import editor, reais_para_banco, reais_para_tela
from services import backup, cadastros, exportacao

fabrica = st.session_state["fabrica"]


st.title("Configurações")
st.caption("Edite direto na tabela. Para excluir, selecione a linha e use a lixeira.")
abas = st.tabs(["Pessoas", "Contas", "Cartões", "Categorias", "Regras", "Dados"])

with abas[0]:
    editor(
        Pessoa,
        {
            "nome": st.column_config.TextColumn("Nome", required=True),
            "sou_eu": st.column_config.CheckboxColumn("Sou eu", default=False),
        },
    )

with abas[1]:
    st.caption("Banco, carteira ou caixinha onde seu dinheiro está.")
    editor(
        Conta,
        {
            "nome": st.column_config.TextColumn("Nome", required=True),
            "ativa": st.column_config.CheckboxColumn("Ativa", default=True),
        },
    )

with abas[2]:
    st.caption("Estes dias são o padrão. Cada fatura poderá ter as datas ajustadas.")
    dia = dict(min_value=1, max_value=31, step=1, required=True)
    editor(
        Cartao,
        {
            "nome": st.column_config.TextColumn("Nome", required=True),
            "dia_fechamento": st.column_config.NumberColumn("Dia do fechamento", **dia),
            "dia_vencimento": st.column_config.NumberColumn("Dia do vencimento", **dia),
            "ativo": st.column_config.CheckboxColumn("Ativo", default=True),
        },
    )


with abas[3]:
    editor(
        Categoria,
        {
            "nome": st.column_config.TextColumn("Nome", required=True),
            "orcamento_mensal": st.column_config.TextColumn("Orçamento mensal (opcional)"),
        },
        antes_de_mostrar=reais_para_tela("orcamento_mensal"),
        antes_de_salvar=reais_para_banco("orcamento_mensal"),
    )

with abas[4]:
    st.caption("Quando a descrição contiver o texto, o nome e a categoria serão sugeridos.")
    with fabrica() as sessao:
        nomes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
    ids = {nome: id_ for id_, nome in nomes.items()}
    editor(
        RegraEstabelecimento,
        {
            "padrao_texto": st.column_config.TextColumn("Texto na descrição", required=True),
            "nome_amigavel": st.column_config.TextColumn("Nome amigável", required=True),
            "categoria_id": st.column_config.SelectboxColumn("Categoria", options=list(ids)),
        },
        antes_de_mostrar=lambda d: {**d, "categoria_id": nomes.get(d["categoria_id"])},
        antes_de_salvar=lambda d: {**d, "categoria_id": ids.get(d.get("categoria_id"))},
    )

with abas[5]:
    st.subheader("Backup")
    st.caption("Feito ao iniciar o app; ficam os 10 mais recentes em data/backups.")
    if st.button("Fazer backup agora", key="backup"):
        criado = backup.fazer_backup(CAMINHO_BANCO)
        st.success(f"Backup criado: {criado.name}")
    for arquivo in backup.listar(CAMINHO_BANCO):
        st.text(arquivo.name)

    st.subheader("Exportar CSV")
    st.caption("O arquivo contém todos os seus dados. Não o envie para o GitHub.")

    def gerar_zip():
        with fabrica() as sessao:
            return exportacao.exportar_zip(sessao)

    st.download_button(
        "Baixar CSVs (.zip)",
        gerar_zip,  # só é gerado quando você clica
        file_name=f"financas_{date.today():%Y-%m-%d}.zip",
        mime="application/zip",
        key="exportar",
    )
