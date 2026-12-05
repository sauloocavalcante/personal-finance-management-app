"""Contas fixas: cadastro e criação do lançamento de cada mês.

No crédito, o "dia" é o dia da cobrança no cartão. Nos demais, o do vencimento.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import METODOS, Compra, Lancamento, Rateio, Recorrencia
from services.faturas import data_no_mes, somar_meses
from services.gastos import ErroGasto, criar_compra

# Mês atual + 2: cobre o vencimento mais distante de uma fatura aberta.
MESES_A_FRENTE = 2


def sugerir_inicio(dia: int, hoje: date) -> date:
    """Mês do próximo vencimento."""
    mes = hoje.replace(day=1)
    return mes if data_no_mes(mes, dia) >= hoje else somar_meses(mes, 1)


def listar(sessao: Session) -> list[dict]:
    campos = (
        "id", "descricao", "valor", "dia_vencimento", "metodo",
        "categoria_id", "pessoa_id", "cartao_id", "inicio", "ativa",
    )
    consulta = select(Recorrencia).order_by(Recorrencia.descricao)
    return [{c: getattr(r, c) for c in campos} for r in sessao.scalars(consulta)]


def gerar(sessao: Session, hoje: date) -> int:
    """Lança os meses que faltam até o horizonte. Pode rodar várias vezes."""
    horizonte = somar_meses(hoje.replace(day=1), MESES_A_FRENTE)
    criadas = 0
    for conta in sessao.scalars(select(Recorrencia).where(Recorrencia.ativa)).all():
        mes = conta.inicio
        if conta.gerada_ate:
            mes = max(mes, somar_meses(conta.gerada_ate, 1))
        while mes <= horizonte:
            data = data_no_mes(mes, conta.dia_vencimento)
            conta.gerada_ate = mes  # gravado no mesmo commit da compra
            criar_compra(
                sessao,
                metodo=conta.metodo,
                data_compra=data,
                nome=conta.descricao,
                cartao_id=conta.cartao_id,
                valor_total=conta.valor,
                rateio={conta.pessoa_id: conta.valor},
                categoria_id=conta.categoria_id,
                recorrencia_id=conta.id,
                pago=False,  # conta fixa só é paga quando você marcar
                hoje=hoje,
            )
            criadas += 1
            mes = somar_meses(mes, 1)
    return criadas


def _futuras(sessao: Session, recorrencia_id: int, hoje: date) -> list[tuple]:
    """Cobranças que ainda não aconteceram e não foram pagas."""
    consulta = (
        select(Compra, Lancamento)
        .join(Lancamento, Lancamento.compra_id == Compra.id)
        .where(
            Compra.recorrencia_id == recorrencia_id,
            Compra.data_compra > hoje,
            Lancamento.pago_em.is_(None),
        )
    )
    return list(sessao.execute(consulta).all())


def salvar(
    sessao: Session,
    *,
    id: int | None = None,
    descricao: str,
    valor: int,
    dia_vencimento: int,
    metodo: str,
    pessoa_id: int,
    categoria_id: int | None = None,
    cartao_id: int | None = None,
    inicio: date | None = None,
    ativa: bool = True,
    hoje: date,
) -> None:
    """Cria ou edita uma conta fixa e já lança os meses que faltam.

    Ao editar, os lançamentos futuros recebem nome, categoria, pessoa e valor
    novos (o valor que você ajustou à mão em um mês é mantido). Dia, método e
    cartão valem só para os próximos meses ainda não lançados. Ao desativar, os
    lançamentos futuros não pagos são apagados.
    """
    if not descricao.strip():
        raise ErroGasto("Informe a descrição.")
    if valor <= 0:
        raise ErroGasto("O valor precisa ser maior que zero.")
    if not 1 <= dia_vencimento <= 31:
        raise ErroGasto("O dia precisa estar entre 1 e 31.")
    if metodo not in METODOS:
        raise ErroGasto("Método de pagamento inválido.")
    if (metodo == "credito") != (cartao_id is not None):
        raise ErroGasto("Informe o cartão somente para contas no crédito.")

    if id is None:
        conta = Recorrencia(inicio=(inicio or sugerir_inicio(dia_vencimento, hoje)).replace(day=1))
        valor_antigo = pessoa_antiga = None
    else:
        conta = sessao.get_one(Recorrencia, id)
        valor_antigo, pessoa_antiga = conta.valor, conta.pessoa_id

    conta.descricao = descricao.strip()
    conta.valor = valor
    conta.dia_vencimento = dia_vencimento
    conta.metodo = metodo
    conta.pessoa_id = pessoa_id
    conta.categoria_id = categoria_id
    conta.cartao_id = cartao_id
    conta.ativa = ativa
    sessao.add(conta)
    sessao.flush()

    futuras = _futuras(sessao, conta.id, hoje) if id is not None else []
    if not ativa and futuras:
        primeiro = min(compra.data_compra for compra, _ in futuras)
        conta.gerada_ate = somar_meses(primeiro.replace(day=1), -1)  # permite reativar
        for compra, _ in futuras:
            sessao.delete(compra)
    else:
        for compra, lancamento in futuras:
            compra.nome = conta.descricao
            compra.categoria_id = categoria_id
            if (valor, pessoa_id) == (valor_antigo, pessoa_antiga):
                continue
            novo = valor if lancamento.valor == valor_antigo else lancamento.valor
            lancamento.valor = compra.valor_total = novo
            sessao.query(Rateio).filter(Rateio.lancamento_id == lancamento.id).delete()
            sessao.add(Rateio(lancamento_id=lancamento.id, pessoa_id=pessoa_id, valor=novo))
    sessao.commit()
    gerar(sessao, hoje)
