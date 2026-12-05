"""Registros de saldo. Cada registro é uma linha nova; nada é sobrescrito."""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Conta, Lancamento, Reembolso, Recebimento, SaldoRegistro


def registrar(
    sessao: Session,
    conta_id: int,
    valor: int,
    data_hora: datetime | None = None,
    observacao: str | None = None,
) -> None:
    sessao.add(
        SaldoRegistro(
            conta_id=conta_id,
            valor=valor,
            data_hora=data_hora or datetime.now(),
            observacao=(observacao or "").strip() or None,
        )
    )
    sessao.commit()


def _registros(sessao: Session) -> list[tuple[SaldoRegistro, str]]:
    """Registros das contas ativas, do mais antigo para o mais novo."""
    consulta = (
        select(SaldoRegistro, Conta.nome)
        .join(Conta, SaldoRegistro.conta_id == Conta.id)
        .where(Conta.ativa)
        .order_by(SaldoRegistro.data_hora, SaldoRegistro.id)
    )
    return list(sessao.execute(consulta).all())


def saldos_atuais(sessao: Session, hoje: date) -> list[dict]:
    """O registro mais recente de cada conta ativa e há quantos dias foi feito."""
    ultimo = {registro.conta_id: registro for registro, _ in _registros(sessao)}
    resultado = []
    for conta in sessao.scalars(select(Conta).where(Conta.ativa).order_by(Conta.nome)):
        registro = ultimo.get(conta.id)
        resultado.append(
            {
                "conta_id": conta.id,
                "conta": conta.nome,
                "valor": registro.valor if registro else None,
                "data_hora": registro.data_hora if registro else None,
                "dias": (hoje - registro.data_hora.date()).days if registro else None,
            }
        )
    return resultado


def saldo_atual(sessao: Session, hoje: date) -> int:
    return sum(s["valor"] or 0 for s in saldos_atuais(sessao, hoje))


def historico(sessao: Session) -> list[dict]:
    return [
        {
            "data_hora": r.data_hora,
            "conta": nome,
            "valor": r.valor,
            "observacao": r.observacao,
        }
        for r, nome in reversed(_registros(sessao))
    ]


def evolucao(sessao: Session) -> list[dict]:
    """Saldo total ao fim de cada dia em que houve algum registro."""
    ultimo: dict[int, int] = {}
    por_dia: dict[date, int] = {}
    for registro, _ in _registros(sessao):
        ultimo[registro.conta_id] = registro.valor
        por_dia[registro.data_hora.date()] = sum(ultimo.values())
    return [{"data": d, "total": v} for d, v in por_dia.items()]


def pagamentos_sem_saldo_novo(sessao: Session) -> bool:
    """Há pagamento ou reembolso com data posterior ao último registro de saldo?"""
    registros = _registros(sessao)
    if not registros:
        return False
    ultimo_dia = registros[-1][0].data_hora.date()
    pago = sessao.scalar(select(Lancamento.id).where(Lancamento.pago_em > ultimo_dia).limit(1))
    recebido = sessao.scalar(select(Reembolso.id).where(Reembolso.data > ultimo_dia).limit(1))
    receita = sessao.scalar(select(Recebimento.id).where(Recebimento.data > ultimo_dia).limit(1))
    return bool(pago or recebido or receita)
