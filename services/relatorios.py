"""Agregações dos dashboards, com pandas. Valores em centavos.

Duas formas de dizer de que mês é um gasto:
- "vencimento": o que preciso pagar no mês;
- "consumo": quando gastei. Compra parcelada conta no mês da fatura (ou do
  vencimento) de cada parcela.
Pagamento de fatura não é compra, então nunca entra aqui.
"""

from dataclasses import dataclass
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Cartao, Categoria, Compra, Fatura, Lancamento, Pessoa, Rateio
from services.faturas import data_no_mes, datas_da_fatura, mes_da_compra, somar_meses

VISOES = ("consumo", "vencimento")
SEM_CATEGORIA = "Sem categoria"
SEM_CARTAO = 0
_COLUNAS = [
    "mes_vencimento", "mes_consumo", "data_compra", "nome", "categoria_id", "categoria",
    "metodo", "cartao_id", "pessoa_id", "pessoa", "valor", "pago",
]


@dataclass
class Filtros:
    """None = todos. categoria_id 0 = sem categoria."""

    pessoa_id: int | None = None
    cartao_id: int | None = None
    metodo: str | None = None
    categoria_id: int | None = None


def base(sessao: Session) -> pd.DataFrame:
    """Uma linha por parte do rateio de cada lançamento."""
    consulta = (
        select(Rateio, Lancamento, Compra, Fatura.mes_referencia, Categoria.nome, Pessoa.nome)
        .join(Lancamento, Rateio.lancamento_id == Lancamento.id)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .outerjoin(Fatura, Lancamento.fatura_id == Fatura.id)
        .outerjoin(Categoria, Compra.categoria_id == Categoria.id)
        .join(Pessoa, Rateio.pessoa_id == Pessoa.id)
    )
    linhas = []
    for rateio, lanc, compra, mes_fatura, categoria, pessoa in sessao.execute(consulta):
        vencimento = lanc.data_vencimento.replace(day=1)
        if compra.num_parcelas > 1:
            consumo = mes_fatura or vencimento
        else:
            consumo = compra.data_compra.replace(day=1)
        linhas.append(
            (
                vencimento, consumo, compra.data_compra, compra.nome, compra.categoria_id or 0,
                categoria or SEM_CATEGORIA, compra.metodo, compra.cartao_id or SEM_CARTAO,
                rateio.pessoa_id, pessoa, rateio.valor, lanc.pago_em is not None,
            )
        )
    return pd.DataFrame(linhas, columns=_COLUNAS)


def filtrar(df: pd.DataFrame, filtros: Filtros) -> pd.DataFrame:
    for coluna, valor in vars(filtros).items():
        if valor is not None:
            df = df[df[coluna] == valor]
    return df


def _do_mes(df: pd.DataFrame, mes: date, visao: str) -> pd.DataFrame:
    return df[df[f"mes_{visao}"] == mes]


def _somar(df: pd.DataFrame, coluna: str) -> list[dict]:
    """Soma por grupo, do maior para o menor."""
    if df.empty:
        return []
    somas = df.groupby(coluna)["valor"].sum().sort_values(ascending=False)
    return [{coluna: nome, "valor": int(v)} for nome, v in somas.items()]


def evolucao(df: pd.DataFrame, mes: date, visao: str, quantidade: int = 12) -> list[dict]:
    """Total dos últimos meses até o escolhido, com zero onde não houve gasto."""
    meses = [somar_meses(mes, n) for n in range(1 - quantidade, 1)]
    somas = df.groupby(f"mes_{visao}")["valor"].sum() if not df.empty else {}
    return [{"mes": m, "valor": int(somas.get(m, 0))} for m in meses]


def por_categoria(df: pd.DataFrame, mes: date, visao: str) -> list[dict]:
    atual = {x["categoria"]: x["valor"] for x in _somar(_do_mes(df, mes, visao), "categoria")}
    anterior = {
        x["categoria"]: x["valor"]
        for x in _somar(_do_mes(df, somar_meses(mes, -1), visao), "categoria")
    }
    linhas = [
        {
            "categoria": c,
            "valor": atual.get(c, 0),
            "anterior": anterior.get(c, 0),
            "variacao": atual.get(c, 0) - anterior.get(c, 0),
        }
        for c in atual.keys() | anterior.keys()
    ]
    return sorted(linhas, key=lambda x: (-x["valor"], x["categoria"]))


def orcamento(sessao: Session, df: pd.DataFrame, mes: date, visao: str, filtros: Filtros):
    """Orçamento x MEU gasto. Ignora pessoa, cartão e método: o orçamento é do todo."""
    eu = sessao.scalars(select(Pessoa.id).where(Pessoa.sou_eu)).one()
    meu = _do_mes(filtrar(df, Filtros(pessoa_id=eu)), mes, visao)
    consulta = select(Categoria).where(Categoria.orcamento_mensal.is_not(None))
    if filtros.categoria_id is not None:
        consulta = consulta.where(Categoria.id == filtros.categoria_id)
    resultado = []
    for categoria in sessao.scalars(consulta.order_by(Categoria.nome)):
        realizado = int(meu.loc[meu["categoria_id"] == categoria.id, "valor"].sum())
        resultado.append(
            {
                "categoria": categoria.nome,
                "orcamento": categoria.orcamento_mensal,
                "realizado": realizado,
                "restante": categoria.orcamento_mensal - realizado,
            }
        )
    return resultado


def painel(sessao: Session, filtros: Filtros, mes: date, visao: str, hoje: date) -> dict:
    """Tudo o que a tela de dashboards mostra."""
    if visao not in VISOES:
        raise ValueError("Visão inválida.")
    tudo = base(sessao)
    filtrado = filtrar(tudo, filtros)
    do_mes = _do_mes(filtrado, mes, visao)
    # No gráfico por pessoa o filtro de pessoa não se aplica.
    todas_pessoas = filtrar(tudo, Filtros(**{**vars(filtros), "pessoa_id": None}))
    return {
        "total": int(do_mes["valor"].sum()),
        "total_anterior": int(_do_mes(filtrado, somar_meses(mes, -1), visao)["valor"].sum()),
        "evolucao": evolucao(filtrado, mes, visao),
        "categorias": por_categoria(filtrado, mes, visao),
        "estabelecimentos": _somar(do_mes, "nome")[:10],
        "pessoas": _somar(_do_mes(todas_pessoas, mes, visao), "pessoa"),
        "metodos": _somar(do_mes, "metodo"),
        "orcamento": orcamento(sessao, tudo, mes, visao, filtros),
    }


def despesas_pagas(sessao: Session, mes: date | None = None) -> list[dict]:
    """Despesas pessoais efetivamente pagas, sem duplicar pagamento de fatura.

    Compras fora do cartão usam Lancamento.pago_em. Compras no crédito usam
    Fatura.paga_em; cada parcela é exibida uma única vez com seu rateio.
    """
    consulta = (
        select(Rateio, Lancamento, Compra, Fatura, Categoria.nome)
        .join(Lancamento, Rateio.lancamento_id == Lancamento.id)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .outerjoin(Fatura, Lancamento.fatura_id == Fatura.id)
        .outerjoin(Categoria, Compra.categoria_id == Categoria.id)
        .join(Pessoa, Rateio.pessoa_id == Pessoa.id)
        .where(Pessoa.sou_eu.is_(True))
    )
    inicio = mes.replace(day=1) if mes else None
    fim = somar_meses(inicio, 1) if inicio else None
    resultado = []
    for rateio, lanc, compra, fatura, categoria in sessao.execute(consulta):
        # No crédito, a fonte de verdade é a data de pagamento da fatura.
        # Fora do cartão, é a data em que o lançamento foi marcado como pago.
        data_pagamento = (
            fatura.paga_em if fatura else None
        ) if lanc.fatura_id is not None else lanc.pago_em
        if data_pagamento is None:
            continue
        if inicio and not (inicio <= data_pagamento < fim):
            continue
        resultado.append({
            "data": data_pagamento,
            "nome": compra.nome,
            "categoria": categoria or SEM_CATEGORIA,
            "valor": int(rateio.valor),
            "metodo": compra.metodo,
            "fatura_id": lanc.fatura_id,
        })
    return sorted(resultado, key=lambda x: (x["data"], x["nome"]))
