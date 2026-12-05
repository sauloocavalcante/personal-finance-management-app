"""Ciclo dos cartões: em que fatura cada compra cai, datas, pagamento e resumo.

"mes" é sempre o mes_referencia: o dia 1 do mês do vencimento.
"""

import calendar
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Cartao, Compra, Fatura, Lancamento, Pessoa, Rateio


class ErroFatura(ValueError):
    """Erro com mensagem pronta para mostrar ao usuário."""


def somar_meses(mes: date, quantidade: int) -> date:
    ano, indice = divmod(mes.year * 12 + mes.month - 1 + quantidade, 12)
    return date(ano, indice + 1, 1)


def data_no_mes(mes: date, dia: int) -> date:
    """Dia 31 em um mês de 30 dias vira dia 30."""
    return date(mes.year, mes.month, min(dia, calendar.monthrange(mes.year, mes.month)[1]))


def datas_padrao(cartao: Cartao, mes: date) -> tuple[date, date]:
    """(fechamento, vencimento) pelos dias cadastrados no cartão."""
    vencimento = data_no_mes(mes, cartao.dia_vencimento)
    # Se o dia de fechar vem antes do de vencer, os dois caem no mesmo mês.
    mesmo_mes = cartao.dia_fechamento < cartao.dia_vencimento
    mes_fechamento = mes if mesmo_mes else somar_meses(mes, -1)
    return data_no_mes(mes_fechamento, cartao.dia_fechamento), vencimento


def obter_fatura(sessao: Session, cartao_id: int, mes: date) -> Fatura | None:
    return sessao.scalar(
        select(Fatura).where(Fatura.cartao_id == cartao_id, Fatura.mes_referencia == mes)
    )


def datas_da_fatura(sessao: Session, cartao: Cartao, mes: date) -> tuple[date, date]:
    """As datas gravadas (que você pode ter editado) ou, se não houver, o padrão."""
    fatura = obter_fatura(sessao, cartao.id, mes)
    if fatura:
        return fatura.data_fechamento, fatura.data_vencimento
    return datas_padrao(cartao, mes)


def mes_da_compra(sessao: Session, cartao: Cartao, data: date) -> date:
    """Primeira fatura que fecha DEPOIS da compra (no dia do fechamento já é a próxima)."""
    mes = somar_meses(data.replace(day=1), -1)
    while datas_da_fatura(sessao, cartao, mes)[0] <= data:
        mes = somar_meses(mes, 1)
    return mes


def garantir_fatura(sessao: Session, cartao: Cartao, mes: date) -> Fatura:
    """Busca a fatura do mês ou cria com as datas padrão (sem commit)."""
    fatura = obter_fatura(sessao, cartao.id, mes)
    if not fatura:
        fechamento, vencimento = datas_padrao(cartao, mes)
        fatura = Fatura(
            cartao_id=cartao.id,
            mes_referencia=mes,
            data_fechamento=fechamento,
            data_vencimento=vencimento,
        )
        sessao.add(fatura)
        sessao.flush()
    return fatura


def abrir_fatura_atual(sessao: Session, cartao_id: int, hoje: date) -> int:
    """Garante que a fatura aberta hoje exista e devolve o id dela."""
    cartao = sessao.get_one(Cartao, cartao_id)
    fatura = garantir_fatura(sessao, cartao, mes_da_compra(sessao, cartao, hoje))
    sessao.commit()
    return fatura.id


def situacao(sessao: Session, fatura: Fatura, hoje: date) -> str:
    if fatura.paga_em:
        return "paga"
    if fatura.data_vencimento < hoje:
        return "vencida"
    if fatura.data_fechamento <= hoje:
        return "fechada"
    cartao = sessao.get_one(Cartao, fatura.cartao_id)
    return "aberta" if fatura.mes_referencia == mes_da_compra(sessao, cartao, hoje) else "futura"


def listar_faturas(sessao: Session, cartao_id: int) -> list[dict]:
    consulta = (
        select(Fatura).where(Fatura.cartao_id == cartao_id).order_by(Fatura.mes_referencia)
    )
    return [{"id": f.id, "mes": f.mes_referencia} for f in sessao.scalars(consulta)]


def _lancamentos(sessao: Session, fatura_id: int) -> list[Lancamento]:
    consulta = select(Lancamento).where(Lancamento.fatura_id == fatura_id)
    return list(sessao.scalars(consulta))


def marcar_paga(sessao: Session, fatura_id: int, data: date, hoje: date | None = None) -> None:
    """Marca a fatura e os lançamentos como pagos. Não mexe no saldo."""
    fatura = sessao.get_one(Fatura, fatura_id)
    # Pagar antes de fechar faria as próximas compras nascerem pagas.
    if (hoje or date.today()) < fatura.data_fechamento:
        raise ErroFatura("A fatura ainda não fechou.")
    fatura.paga_em = data
    for lancamento in _lancamentos(sessao, fatura_id):
        lancamento.pago_em = data
    sessao.commit()


def desfazer_pagamento(sessao: Session, fatura_id: int) -> None:
    sessao.get_one(Fatura, fatura_id).paga_em = None
    for lancamento in _lancamentos(sessao, fatura_id):
        lancamento.pago_em = None
    sessao.commit()


def _colocar(lancamento: Lancamento, fatura: Fatura) -> None:
    lancamento.fatura_id = fatura.id
    lancamento.data_vencimento = fatura.data_vencimento
    lancamento.pago_em = fatura.paga_em


def mover_lancamento(sessao: Session, lancamento_id: int, mes: date) -> None:
    """Move um lançamento para outra fatura do mesmo cartão."""
    lancamento = sessao.get_one(Lancamento, lancamento_id)
    compra = sessao.get_one(Compra, lancamento.compra_id)
    cartao = sessao.get_one(Cartao, compra.cartao_id)
    _colocar(lancamento, garantir_fatura(sessao, cartao, mes))
    lancamento.fatura_manual = True
    sessao.commit()


def _reposicionar(sessao: Session, cartao: Cartao, meses: list[date]) -> None:
    """Depois de mudar um fechamento, recoloca as compras manuais das faturas vizinhas.

    Só vale para compras lançadas desde a 1ª parcela. Importadas, pagas e
    movidas à mão ficam onde estão.
    """
    consulta = (
        select(Lancamento, Compra, Fatura)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .join(Fatura, Lancamento.fatura_id == Fatura.id)
        .where(
            Fatura.cartao_id == cartao.id,
            Fatura.mes_referencia.in_(meses),
            Lancamento.parcela_numero == 1,
            Lancamento.pago_em.is_(None),
            Lancamento.fatura_manual.is_(False),
            Compra.importacao_id.is_(None),
        )
    )
    for primeiro, compra, fatura in sessao.execute(consulta).all():
        novo = mes_da_compra(sessao, cartao, compra.data_compra)
        atual = fatura.mes_referencia
        deslocamento = (novo.year - atual.year) * 12 + novo.month - atual.month
        destino = obter_fatura(sessao, cartao.id, novo)
        if not deslocamento or (destino and destino.paga_em):
            continue
        parcelas = sessao.execute(
            select(Lancamento, Fatura.mes_referencia)
            .join(Fatura, Lancamento.fatura_id == Fatura.id)
            .where(
                Lancamento.compra_id == compra.id,
                Lancamento.pago_em.is_(None),
                Lancamento.fatura_manual.is_(False),
            )
        ).all()
        for lancamento, mes in parcelas:
            _colocar(lancamento, garantir_fatura(sessao, cartao, somar_meses(mes, deslocamento)))


def alterar_datas(sessao: Session, fatura_id: int, fechamento: date, vencimento: date) -> None:
    fatura = sessao.get_one(Fatura, fatura_id)
    cartao = sessao.get_one(Cartao, fatura.cartao_id)
    mes = fatura.mes_referencia

    if vencimento.replace(day=1) != mes:
        raise ErroFatura(f"O vencimento precisa continuar em {mes:%m/%Y}.")
    anterior = datas_da_fatura(sessao, cartao, somar_meses(mes, -1))[0]
    proximo = datas_da_fatura(sessao, cartao, somar_meses(mes, 1))[0]
    if not anterior + timedelta(days=1) < fechamento < proximo:
        raise ErroFatura("O fechamento precisa ficar entre o da fatura anterior e o da próxima.")
    if fechamento >= vencimento:
        raise ErroFatura("O fechamento precisa ser antes do vencimento.")

    fatura.data_fechamento = fechamento
    fatura.data_vencimento = vencimento
    for lancamento in _lancamentos(sessao, fatura_id):
        lancamento.data_vencimento = vencimento
    sessao.flush()
    _reposicionar(sessao, cartao, [mes, somar_meses(mes, 1)])
    sessao.commit()


def resumo(sessao: Session, fatura_id: int, hoje: date) -> dict:
    """Tudo o que a tela de faturas mostra."""
    fatura = sessao.get_one(Fatura, fatura_id)
    consulta = (
        select(Lancamento, Compra)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .where(Lancamento.fatura_id == fatura_id)
        .order_by(Compra.data_compra, Lancamento.id)
    )
    nomes = {p.id: p.nome for p in sessao.scalars(select(Pessoa))}
    divisao: dict[int, dict[str, int]] = {}
    partes: dict[int, dict[int, int]] = {}
    por_pessoa: dict[str, int] = {}
    for rateio in sessao.scalars(
        select(Rateio).join(Lancamento).where(Lancamento.fatura_id == fatura_id)
    ):
        nome = nomes[rateio.pessoa_id]
        divisao.setdefault(rateio.lancamento_id, {})[nome] = rateio.valor
        partes.setdefault(rateio.lancamento_id, {})[rateio.pessoa_id] = rateio.valor
        por_pessoa[nome] = por_pessoa.get(nome, 0) + rateio.valor

    itens = [
        {
            "id": lancamento.id,
            "data_compra": compra.data_compra,
            "nome": compra.nome,
            "descricao": compra.descricao,
            "parcela": f"{lancamento.parcela_numero}/{compra.num_parcelas}",
            "valor": lancamento.valor,
            "rateio": divisao.get(lancamento.id, {}),
            "partes": partes.get(lancamento.id, {}),
            "categoria_id": compra.categoria_id,
            "num_parcelas": compra.num_parcelas,
            "dinheiro_reservado": compra.dinheiro_reservado,
        }
        for lancamento, compra in sessao.execute(consulta)
    ]
    return {
        "mes": fatura.mes_referencia,
        "data_fechamento": fatura.data_fechamento,
        "data_vencimento": fatura.data_vencimento,
        "paga_em": fatura.paga_em,
        "situacao": situacao(sessao, fatura, hoje),
        "total": sum(item["valor"] for item in itens),
        "por_pessoa": por_pessoa,
        "lancamentos": itens,
    }
