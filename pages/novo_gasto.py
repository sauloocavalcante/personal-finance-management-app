"""Lançamento manual. Só interface."""

from datetime import date

import streamlit as st

from db.models import METODOS, Cartao, Categoria, Pessoa
from services import cadastros, gastos
from services.formatacao import formatar_data, formatar_reais, para_centavos
from pages.comum import NOMES_METODOS

fabrica = st.session_state["fabrica"]
hoje = date.today()

st.title("Novo gasto")
if aviso := st.session_state.pop("aviso_gasto", None):
    st.success(aviso)

with fabrica() as sessao:
    cartoes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Cartao) if c["ativo"]}
    categorias = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
    pessoas = cadastros.listar(sessao, Pessoa)
outras = {p["id"]: p["nome"] for p in pessoas if not p["sou_eu"]}

# A versão muda depois de salvar, para os campos voltarem em branco.
v = st.session_state.get("versao_gasto", 0)

metodo = st.radio(
    "Forma de pagamento", METODOS, format_func=NOMES_METODOS.get, horizontal=True, key="metodo"
)

esquerda, direita = st.columns(2)
nome = esquerda.text_input("Nome", key=f"nome_{v}")
descricao = esquerda.text_input("Descrição (opcional)", key=f"descricao_{v}")
categoria_id = direita.selectbox(
    "Categoria",
    [None, *categorias],
    format_func=lambda i: categorias.get(i, "Sem categoria"),
    key=f"categoria_{v}",
)
data_compra = esquerda.date_input("Data da compra", hoje, format="DD/MM/YYYY", key=f"data_{v}")

cartao_id = vencimento = None
if metodo == "credito":
    cartao_id = direita.selectbox("Cartão", list(cartoes), format_func=cartoes.get, key="cartao")
elif metodo in ("boleto", "pix"):
    rotulo = "Vencimento" if metodo == "boleto" else "Data do Pix (futura = agendado)"
    vencimento = direita.date_input(rotulo, data_compra, format="DD/MM/YYYY", key=f"venc_{v}")

num_parcelas = parcela_inicial = 1
andamento = False
if metodo in ("credito", "boleto", "pix"):
    num_parcelas = esquerda.number_input("Parcelas", 1, 120, 1, key=f"parcelas_{v}")
    if num_parcelas > 1:
        andamento = st.checkbox("Compra já em andamento", key=f"andamento_{v}")
        if andamento:
            parcela_inicial = st.number_input(
                "Próxima parcela a pagar", 2, num_parcelas, 2, key=f"inicial_{v}"
            )
            if metodo != "credito":
                st.caption("O vencimento acima é o da próxima parcela a pagar.")

texto_valor = direita.text_input(
    "Valor da parcela (R$)" if andamento else "Valor total (R$)",
    placeholder="1.234,56 (negativo = estorno)",
    key=f"valor_{v}",
)

divididos = st.multiselect(
    "Dividir com", list(outras), format_func=outras.get, placeholder="Ninguém",
    key=f"dividir_{v}"
)
textos_partes = {
    p: st.text_input(f"Parte de {outras[p]} (R$)", key=f"parte_{p}_{v}") for p in divididos
}
if divididos:
    total_de = "das parcelas que faltam" if andamento else "da compra"
    st.caption(f"Informe a parte de cada um no valor {total_de}. O que sobrar é seu.")

if st.button("Salvar gasto", type="primary", key="salvar_gasto"):
    try:
        valor = para_centavos(texto_valor)
        with fabrica() as sessao:
            gastos.criar_compra(
                sessao,
                metodo=metodo,
                data_compra=data_compra,
                nome=nome,
                descricao=descricao,
                cartao_id=cartao_id,
                vencimento=vencimento,
                valor_total=None if andamento else valor,
                valor_parcela=valor if andamento else None,
                num_parcelas=int(num_parcelas),
                parcela_inicial=int(parcela_inicial),
                partes_de_outros={p: para_centavos(t) for p, t in textos_partes.items()},
                categoria_id=categoria_id,
            )
    except ValueError as erro:
        st.error(str(erro))
    else:
        st.session_state["aviso_gasto"] = f"Gasto “{nome.strip()}” salvo."
        st.session_state["versao_gasto"] = v + 1
        st.rerun()

st.divider()
st.subheader("Últimos lançamentos")
with fabrica() as sessao:
    ultimas = gastos.ultimas_compras(sessao)
if not ultimas:
    st.caption("Nada lançado ainda.")
else:
    rotulos = {
        c["id"]: f"{formatar_data(c['data'])} · {c['nome']} · {formatar_reais(c['valor'])}"
        f" · {NOMES_METODOS[c['metodo']]}" + (f" · {c['parcelas']}x" if c["parcelas"] > 1 else "")
        + (f" · {c['descricao']}" if c.get("descricao") else "")
        for c in ultimas
    }
    for rotulo in rotulos.values():
        st.text(rotulo)
    with st.expander("Excluir um lançamento"):
        alvo = st.selectbox("Lançamento", list(rotulos), format_func=rotulos.get, key="excluir_id")
        confirmado = st.checkbox("Confirmo a exclusão (apaga todas as parcelas)", key=f"ok_{alvo}")
        if st.button("Excluir", disabled=not confirmado, key="excluir"):
            with fabrica() as sessao:
                gastos.excluir_compra(sessao, alvo)
            st.rerun()
