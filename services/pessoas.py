"""Quanto cada pessoa me deve e os reembolsos que ela fez."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Pessoa, Rateio, Reembolso
from services.periodo import calcular_periodo, itens


def _cobrancas(sessao: Session, hoje: date) -> list[dict]:
    """Partes de outras pessoas que já contam: no período ou já pagas."""
    periodo = calcular_periodo(sessao, hoje)
    contam = {
        item.lancamento.id: item
        for item in itens(sessao)
        if item.lancamento.pago_em or periodo.contem(item)
    }
    consulta = select(Rateio).join(Pessoa).where(Pessoa.sou_eu.is_(False))
    resultado = []
    for rateio in sessao.scalars(consulta):
        item = contam.get(rateio.lancamento_id)
        if item:
            resultado.append(
                {
                    "pessoa_id": rateio.pessoa_id,
                    "vencimento": item.lancamento.data_vencimento,
                    "nome": item.compra.nome,
                    "parcela": f"{item.lancamento.parcela_numero}/{item.compra.num_parcelas}",
                    "valor": rateio.valor,
                }
            )
    return sorted(resultado, key=lambda c: c["vencimento"], reverse=True)


def a_receber(sessao: Session, hoje: date) -> list[dict]:
    """Saldo de cada pessoa. Negativo: ela pagou adiantado."""
    cobrado: dict[int, int] = {}
    for c in _cobrancas(sessao, hoje):
        cobrado[c["pessoa_id"]] = cobrado.get(c["pessoa_id"], 0) + c["valor"]
    devolvido: dict[int, int] = {}
    for r in sessao.scalars(select(Reembolso)):
        devolvido[r.pessoa_id] = devolvido.get(r.pessoa_id, 0) + r.valor
    consulta = select(Pessoa).where(Pessoa.sou_eu.is_(False)).order_by(Pessoa.nome)
    return [
        {
            "pessoa_id": p.id,
            "pessoa": p.nome,
            "cobrado": cobrado.get(p.id, 0),
            "reembolsado": devolvido.get(p.id, 0),
            "saldo": cobrado.get(p.id, 0) - devolvido.get(p.id, 0),
        }
        for p in sessao.scalars(consulta)
    ]


def extrato(sessao: Session, pessoa_id: int, hoje: date) -> list[dict]:
    return [c for c in _cobrancas(sessao, hoje) if c["pessoa_id"] == pessoa_id]


def registrar_reembolso(
    sessao: Session,
    *,
    pessoa_id: int,
    data: date,
    valor: int,
    conta_id: int | None = None,
    observacao: str | None = None,
) -> None:
    """Abate do "a receber". Não altera o saldo: registre um novo saldo depois."""
    if sessao.get_one(Pessoa, pessoa_id).sou_eu:
        raise ValueError("Reembolso é de outra pessoa.")
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    sessao.add(
        Reembolso(
            pessoa_id=pessoa_id,
            data=data,
            valor=valor,
            conta_id=conta_id,
            observacao=(observacao or "").strip() or None,
        )
    )
    sessao.commit()


def listar_reembolsos(sessao: Session, pessoa_id: int) -> list[dict]:
    consulta = (
        select(Reembolso)
        .where(Reembolso.pessoa_id == pessoa_id)
        .order_by(Reembolso.data.desc(), Reembolso.id.desc())
    )
    return [
        {"id": r.id, "data": r.data, "valor": r.valor, "observacao": r.observacao}
        for r in sessao.scalars(consulta)
    ]


def excluir_reembolso(sessao: Session, reembolso_id: int) -> None:
    sessao.delete(sessao.get_one(Reembolso, reembolso_id))
    sessao.commit()
