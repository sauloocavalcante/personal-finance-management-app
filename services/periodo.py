"""O "período": o que já está comprometido agora.

Faturas vencidas, fechadas e a aberta de cada cartão, mais as contas fora do
cartão que vencem até o maior vencimento dessas faturas.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Cartao, Compra, Fatura, Lancamento
from services.faturas import datas_da_fatura, mes_da_compra


@dataclass
class Item:
    lancamento: Lancamento
    compra: Compra
    fatura: Fatura | None


@dataclass
class Periodo:
    limite: date
    mes_aberto: dict[int, date]  # cartao_id -> mês da fatura aberta

    def contem(self, item: Item) -> bool:
        if item.fatura:
            return item.fatura.mes_referencia <= self.mes_aberto[item.fatura.cartao_id]
        return item.lancamento.data_vencimento <= self.limite


def calcular_periodo(sessao: Session, hoje: date) -> Periodo:
    mes_aberto = {}
    vencimentos = []
    for cartao in sessao.scalars(select(Cartao)):
        mes = mes_da_compra(sessao, cartao, hoje)
        mes_aberto[cartao.id] = mes
        if cartao.ativo:
            vencimentos.append(datas_da_fatura(sessao, cartao, mes)[1])
    return Periodo(max(vencimentos, default=hoje), mes_aberto)


def itens(sessao: Session) -> list[Item]:
    """Todos os lançamentos com a compra e a fatura de cada um."""
    consulta = (
        select(Lancamento, Compra, Fatura)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .outerjoin(Fatura, Lancamento.fatura_id == Fatura.id)
        .order_by(Lancamento.data_vencimento, Lancamento.id)
    )
    return [Item(*linha) for linha in sessao.execute(consulta)]
