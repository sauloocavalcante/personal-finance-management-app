"""Cadastro de fontes de receita e registro de recebimentos efetivos."""
from calendar import monthrange
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Pessoa, Receita, Recebimento


def _data_no_mes(mes: date, dia: int) -> date:
    return mes.replace(day=min(dia, monthrange(mes.year, mes.month)[1]))


def listar(sessao: Session) -> list[dict]:
    consulta = select(Receita).order_by(Receita.ativa.desc(), Receita.descricao)
    return [
        {"id": r.id, "descricao": r.descricao, "valor": r.valor,
         "dia_previsto": r.dia_previsto, "inicio": r.inicio, "fim": r.fim,
         "pessoa_id": r.pessoa_id, "recorrente": r.recorrente, "ativa": r.ativa}
        for r in sessao.scalars(consulta)
    ]


def salvar(sessao: Session, *, descricao: str, valor: int, dia_previsto: int,
           inicio: date, fim: date | None = None, pessoa_id: int | None = None,
           recorrente: bool = True, ativa: bool = True, receita_id: int | None = None) -> int:
    descricao = descricao.strip()
    if not descricao or valor <= 0 or not 1 <= dia_previsto <= 31:
        raise ValueError("Informe descrição, valor positivo e dia entre 1 e 31.")
    inicio = inicio.replace(day=1)
    fim = fim.replace(day=1) if fim else None
    if fim and fim < inicio:
        raise ValueError("O fim não pode ser anterior ao início.")
    if pessoa_id is not None and sessao.get(Pessoa, pessoa_id) is None:
        raise ValueError("Pessoa não encontrada.")
    r = sessao.get(Receita, receita_id) if receita_id else Receita()
    if r is None:
        raise ValueError("Receita não encontrada.")
    for campo, valor_campo in {
        "descricao": descricao, "valor": valor, "dia_previsto": dia_previsto,
        "inicio": inicio, "fim": fim, "pessoa_id": pessoa_id,
        "recorrente": recorrente, "ativa": ativa,
    }.items():
        setattr(r, campo, valor_campo)
    sessao.add(r)
    sessao.commit()
    return r.id


def registrar_recebimento(sessao: Session, *, data: date, valor: int,
                           receita_id: int | None = None, pessoa_id: int | None = None,
                           conta_id: int | None = None, observacao: str | None = None) -> None:
    if valor <= 0:
        raise ValueError("O valor recebido precisa ser maior que zero.")
    receita = sessao.get(Receita, receita_id) if receita_id else None
    if receita_id and receita is None:
        raise ValueError("Receita não encontrada.")
    if pessoa_id is None and receita:
        pessoa_id = receita.pessoa_id
    sessao.add(Recebimento(receita_id=receita_id, pessoa_id=pessoa_id, conta_id=conta_id,
                           data=data, valor=valor, observacao=(observacao or "").strip() or None))
    sessao.commit()


def recebimentos(sessao: Session, mes: date | None = None) -> list[dict]:
    consulta = select(Recebimento, Receita.descricao, Pessoa.nome).outerjoin(
        Receita, Recebimento.receita_id == Receita.id
    ).outerjoin(Pessoa, Recebimento.pessoa_id == Pessoa.id)
    if mes:
        inicio = mes.replace(day=1)
        fim = _data_no_mes(inicio, monthrange(inicio.year, inicio.month)[1])
        consulta = consulta.where(Recebimento.data >= inicio, Recebimento.data <= fim)
    consulta = consulta.order_by(Recebimento.data.desc(), Recebimento.id.desc())
    return [{"id": r.id, "data": r.data, "valor": r.valor,
             "descricao": desc or r.observacao or "Outra receita", "pessoa": pessoa or "Sem vínculo",
             "observacao": r.observacao} for r, desc, pessoa in sessao.execute(consulta)]


def previsoes(sessao: Session, mes: date) -> list[dict]:
    inicio_mes = mes.replace(day=1)
    resultado = []
    for r in sessao.scalars(select(Receita).where(Receita.ativa)):
        if inicio_mes < r.inicio or (r.fim and inicio_mes > r.fim):
            continue
        if not r.recorrente and inicio_mes != r.inicio:
            continue
        resultado.append({"descricao": r.descricao, "valor": r.valor,
                          "data": _data_no_mes(inicio_mes, r.dia_previsto),
                          "pessoa_id": r.pessoa_id})
    return sorted(resultado, key=lambda x: (x["data"], x["descricao"]))


def resumo(sessao: Session, mes: date) -> dict:
    recebidos = recebimentos(sessao, mes)
    previsto = previsoes(sessao, mes)
    return {"recebido": sum(r["valor"] for r in recebidos),
            "previsto": sum(r["valor"] for r in previsto),
            "recebimentos": recebidos, "previsoes": previsto}
