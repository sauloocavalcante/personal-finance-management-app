"""Quanto posso gastar, com a conta aberta linha por linha.

disponivel = saldo
           - não pagos do período (valor total, de todas as pessoas)
           - reservas ativas
           + a receber
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Cartao, Reserva
from services.faturas import situacao
from services.pessoas import a_receber
from services.periodo import calcular_periodo, itens
from services.saldo import saldos_atuais


def _contas_do_periodo(sessao: Session, hoje: date, nao_pagos: list) -> list[dict]:
    """Uma linha por fatura e uma por conta fora do cartão."""
    cartoes = {c.id: c.nome for c in sessao.scalars(select(Cartao))}
    faturas: dict[int, dict] = {}
    avulsas = []
    for item in nao_pagos:
        fatura = item.fatura
        if not fatura:
            vencimento = item.lancamento.data_vencimento
            parcela = f"{item.lancamento.parcela_numero}/{item.compra.num_parcelas}"
            avulsas.append(
                {
                    "descricao": item.compra.nome
                    + (f" {parcela}" if item.compra.num_parcelas > 1 else ""),
                    "fechamento": None,
                    "vencimento": vencimento,
                    "situacao": "vencida" if vencimento < hoje else "a pagar",
                    "valor": item.lancamento.valor,
                }
            )
            continue
        linha = faturas.setdefault(
            fatura.id,
            {
                "descricao": f"Fatura {cartoes[fatura.cartao_id]} "
                f"{fatura.mes_referencia:%m/%Y}",
                "fechamento": fatura.data_fechamento,
                "vencimento": fatura.data_vencimento,
                "situacao": situacao(sessao, fatura, hoje),
                "valor": 0,
            },
        )
        linha["valor"] += item.lancamento.valor
    return sorted([*faturas.values(), *avulsas], key=lambda c: c["vencimento"])


def calcular(sessao: Session, hoje: date) -> dict:
    periodo = calcular_periodo(sessao, hoje)
    abertos = [i for i in itens(sessao) if not i.lancamento.pago_em]

    saldos = saldos_atuais(sessao, hoje)
    contas = _contas_do_periodo(sessao, hoje, [i for i in abertos if periodo.contem(i)])
    reservas = [
        {"nome": r.nome, "valor": r.valor}
        for r in sessao.scalars(select(Reserva).where(Reserva.ativa).order_by(Reserva.nome))
    ]
    pessoas = [p for p in a_receber(sessao, hoje) if p["saldo"]]

    totais = {
        "saldo": sum(s["valor"] or 0 for s in saldos),
        "contas": sum(c["valor"] for c in contas),
        "reservas": sum(r["valor"] for r in reservas),
        "a_receber": sum(p["saldo"] for p in pessoas),
    }
    esperado = (
        totais["saldo"]
        - totais["contas"]
        - totais["reservas"]
        + totais["a_receber"]
    )
    # Garantido ignora o que me devem, mas não o que eu devo (saldo negativo).
    garantido = esperado - sum(p["saldo"] for p in pessoas if p["saldo"] > 0)
    return {
        "limite": periodo.limite,
        "saldos": saldos,
        "contas": contas,
        "reservas": reservas,
        "pessoas": pessoas,
        "totais": totais,
        "esperado": esperado,
        "garantido": garantido,
    }
