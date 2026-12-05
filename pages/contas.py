"""Pix, boletos e contas fixas. Só interface."""

from datetime import date

import streamlit as st

from db.models import METODOS, Cartao, Categoria, Pessoa
from pages.comum import NOMES_METODOS
from services import cadastros, gastos, recorrencias
from services.faturas import somar_meses
from services.formatacao import formatar_data, formatar_reais, para_centavos

fabrica = st.session_state["fabrica"]
hoje = date.today()


def executar(acao, *argumentos, aviso=None, limpar=None, **nomeados):
    try:
        with fabrica() as sessao:
            acao(sessao, *argumentos, **nomeados)
    except ValueError as erro:
        st.error(str(erro))
    else:
        if limpar:  # troca as chaves do formulário, que volta em branco
            st.session_state[limpar] = st.session_state.get(limpar, 0) + 1
        st.session_state["aviso_contas"] = aviso
        st.rerun()


def descrever(item):
    parcela = "" if item["parcela"] == "1/1" else f" {item['parcela']}"
    return (
        f"{formatar_data(item['vencimento'])} · {item['nome']}{parcela} · "
        f"{formatar_reais(item['valor'])} · {NOMES_METODOS[item['metodo']]}"
    )


st.title("Pix, boletos e contas fixas")
if aviso := st.session_state.pop("aviso_contas", None):
    st.success(aviso)
    if "saldo" in aviso:
        st.page_link("pages/saldos.py", label="Registrar novo saldo", icon="🏦")

aba_pendentes, aba_pagos, aba_fixas = st.tabs(["A pagar", "Pagos recentes", "Contas fixas"])

with aba_pendentes:
    with fabrica() as sessao:
        itens = gastos.pendentes(sessao)
    if not itens:
        st.info("Nada pendente fora do cartão.")
    data_pagamento = st.date_input("Data do pagamento", hoje, format="DD/MM/YYYY", key="pago_em")
    for item in itens:
        texto, botao = st.columns([5, 1])
        atraso = " · :red[vencida]" if item["vencimento"] < hoje else ""
        texto.markdown(descrever(item).replace("$", "\\$") + atraso)
        if botao.button("Paguei", key=f"pagar_{item['id']}"):
            executar(
                gastos.marcar_pago, item["id"], data_pagamento,
                aviso="Marcado como pago. O saldo não muda sozinho: registre o novo saldo.",
            )

with aba_pagos:
    with fabrica() as sessao:
        pagos = gastos.pagos_recentes(sessao)
    if not pagos:
        st.caption("Nenhum pagamento ainda.")
    for item in pagos:
        texto, botao = st.columns([5, 1])
        texto.text(f"{descrever(item)} · pago em {formatar_data(item['pago_em'])}")
        if botao.button("Desfazer", key=f"desfazer_{item['id']}"):
            executar(gastos.desfazer_pago, item["id"])

with aba_fixas:
    with fabrica() as sessao:
        contas = {c["id"]: c for c in recorrencias.listar(sessao)}
        cartoes = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Cartao)}
        categorias = {c["id"]: c["nome"] for c in cadastros.listar(sessao, Categoria)}
        lista_pessoas = cadastros.listar(sessao, Pessoa)
        em_aberto = gastos.contas_fixas_em_aberto(sessao)
    pessoas = {p["id"]: p["nome"] for p in sorted(lista_pessoas, key=lambda p: not p["sou_eu"])}

    for c in contas.values():
        situacao = "" if c["ativa"] else " (desativada)"
        st.text(
            f"{c['descricao']} · {formatar_reais(c['valor'])} · dia {c['dia_vencimento']} · "
            f"{NOMES_METODOS[c['metodo']]} · {pessoas[c['pessoa_id']]}{situacao}"
        )

    st.subheader("Cadastrar ou editar")
    escolhida = st.selectbox(
        "Conta",
        [None, *contas],
        format_func=lambda i: "Nova conta fixa" if i is None else contas[i]["descricao"],
        key="conta_fixa",
    )
    atual = contas.get(escolhida, {})
    s = f"{escolhida}_{st.session_state.get('versao_fixa', 0)}"  # sufixo das chaves

    def indice(opcoes, valor):
        return opcoes.index(valor) if valor in opcoes else 0

    esquerda, direita = st.columns(2)
    descricao = esquerda.text_input("Descrição", atual.get("descricao", ""), key=f"d_{s}")
    valor = direita.text_input(
        "Valor (R$)", formatar_reais(atual["valor"]) if atual else "", key=f"v_{s}"
    )
    dia = esquerda.number_input(
        "Dia do vencimento (no crédito: dia da cobrança)",
        1, 31, atual.get("dia_vencimento", 10), key=f"dia_{s}",
    )
    metodo = direita.selectbox(
        "Forma de pagamento",
        list(METODOS),
        index=indice(list(METODOS), atual.get("metodo", "boleto")),
        format_func=NOMES_METODOS.get,
        key=f"m_{s}",
    )
    cartao_id = None
    if metodo == "credito":
        cartao_id = direita.selectbox(
            "Cartão",
            list(cartoes),
            index=indice(list(cartoes), atual.get("cartao_id")),
            format_func=cartoes.get,
            key=f"c_{s}",
        )
    pessoa_id = esquerda.selectbox(
        "De quem é",
        list(pessoas),
        index=indice(list(pessoas), atual.get("pessoa_id")),
        format_func=pessoas.get,
        key=f"p_{s}",
    )
    opcoes_categoria = [None, *categorias]
    categoria_id = direita.selectbox(
        "Categoria",
        opcoes_categoria,
        index=indice(opcoes_categoria, atual.get("categoria_id")),
        format_func=lambda i: categorias.get(i, "Sem categoria"),
        key=f"cat_{s}",
    )
    inicio, ativa = None, True
    if atual:
        ativa = st.checkbox("Ativa", atual["ativa"], key=f"a_{s}")
    else:
        sugerido = recorrencias.sugerir_inicio(dia, hoje)
        meses = [somar_meses(hoje.replace(day=1), n) for n in range(-2, 4)]
        inicio = esquerda.selectbox(
            "A partir de",
            meses,
            index=meses.index(sugerido),
            format_func=lambda m: f"{m:%m/%Y}",
            key=f"i_{s}_{dia}",
        )

    if st.button("Salvar conta fixa", type="primary", key="salvar_fixa"):
        try:
            centavos = para_centavos(valor)
        except ValueError as erro:
            st.error(str(erro))
        else:
            executar(
                recorrencias.salvar,
                limpar="versao_fixa",
                id=escolhida, descricao=descricao, valor=centavos, dia_vencimento=int(dia),
                metodo=metodo, pessoa_id=pessoa_id, categoria_id=categoria_id,
                cartao_id=cartao_id, inicio=inicio, ativa=ativa, hoje=hoje,
                aviso="Conta fixa salva.",
            )

    if em_aberto:
        st.subheader("Ajustar o valor de um mês")
        rotulos = {i["id"]: descrever(i) for i in em_aberto}
        alvo = st.selectbox("Lançamento", list(rotulos), format_func=rotulos.get, key="ajuste_id")
        novo = st.text_input("Valor deste mês (R$)", key=f"ajuste_valor_{alvo}")
        if st.button("Ajustar valor", key="ajustar"):
            try:
                centavos = para_centavos(novo)
            except ValueError as erro:
                st.error(str(erro))
            else:
                executar(gastos.alterar_valor, alvo, centavos, aviso="Valor ajustado.")
