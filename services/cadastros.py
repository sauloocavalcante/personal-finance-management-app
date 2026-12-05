"""Regras dos cadastros básicos: pessoas, contas, cartões, categorias e regras.

As telas trabalham com listas de dicionários (uma por linha da tabela).
"""

from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db.models import (
    Base,
    Cartao,
    Categoria,
    Conta,
    Fatura,
    Lancamento,
    Pessoa,
    RegraEstabelecimento,
    Reserva,
)

CAMPOS = {
    Pessoa: ("nome", "sou_eu"),
    Conta: ("nome", "ativa"),
    Cartao: ("nome", "dia_fechamento", "dia_vencimento", "ativo"),
    Categoria: ("nome", "orcamento_mensal"),
    RegraEstabelecimento: ("padrao_texto", "nome_amigavel", "categoria_id"),
    Reserva: ("nome", "valor", "ativa"),
}
OPCIONAIS = {"orcamento_mensal", "categoria_id"}
BOOLEANOS = {"sou_eu", "ativa", "ativo"}


class ErroCadastro(ValueError):
    """Erro com mensagem pronta para mostrar ao usuário."""


def listar(sessao: Session, modelo: type[Base]) -> list[dict]:
    registros = sessao.scalars(select(modelo).order_by(modelo.id))
    return [{c: getattr(r, c) for c in ("id", *CAMPOS[modelo])} for r in registros]


def _limpar(modelo: type[Base], linha: dict) -> dict:
    dados = {}
    for campo in CAMPOS[modelo]:
        valor = linha.get(campo)
        if isinstance(valor, str):
            valor = valor.strip() or None
        if campo in BOOLEANOS:
            valor = bool(valor)
        elif valor is None and campo not in OPCIONAIS:
            raise ErroCadastro(f"Preencha o campo '{campo.replace('_', ' ')}'.")
        if campo.startswith("dia_"):
            if valor != int(valor) or not 1 <= valor <= 31:
                raise ErroCadastro("Os dias do cartão devem ser números inteiros de 1 a 31.")
            valor = int(valor)
        if modelo is Reserva and campo == "valor" and valor <= 0:
            raise ErroCadastro("O valor da reserva precisa ser maior que zero.")
        dados[campo] = valor
    return dados


def salvar(sessao: Session, modelo: type[Base], linhas: list[dict]) -> None:
    """Deixa a tabela igual à lista recebida.

    Linha sem id é criada, com id é atualizada e id ausente é excluído.
    Tudo em uma transação: se uma linha falhar, nada é gravado.
    """
    if modelo is Pessoa and sum(bool(linha.get("sou_eu")) for linha in linhas) != 1:
        raise ErroCadastro("Marque exatamente uma pessoa como 'sou eu'.")

    try:
        limpas = [(linha.get("id"), _limpar(modelo, linha)) for linha in linhas]
        existentes = {r.id: r for r in sessao.scalars(select(modelo))}
        mantidos = {id_ for id_, _ in limpas if id_ is not None}

        for id_, registro in existentes.items():
            if id_ not in mantidos:
                if modelo is Cartao:  # faturas vazias não contam como "em uso"
                    sessao.execute(
                        delete(Fatura).where(
                            Fatura.cartao_id == id_,
                            ~exists().where(Lancamento.fatura_id == Fatura.id),
                        )
                    )
                sessao.delete(registro)
        if modelo is Pessoa:  # evita dois "sou eu" no meio da troca
            for registro in existentes.values():
                registro.sou_eu = False
        sessao.flush()

        for id_, dados in limpas:
            if id_ is None:
                sessao.add(modelo(**dados))
            else:
                for campo, valor in dados.items():
                    setattr(existentes[id_], campo, valor)
        sessao.commit()
    except IntegrityError as erro:
        sessao.rollback()
        if "FOREIGN KEY" in str(erro.orig):
            raise ErroCadastro(
                "Não dá para excluir um item que já está em uso. Desative-o, se houver a opção."
            ) from erro
        if "UNIQUE" in str(erro.orig):
            raise ErroCadastro("Já existe um item com esse nome ou padrão.") from erro
        raise
    except ErroCadastro:
        sessao.rollback()
        raise


def criar_dados_iniciais(sessao: Session) -> None:
    """Preenche um banco vazio com você e seus dois cartões."""
    if not sessao.scalar(select(func.count()).select_from(Pessoa)):
        sessao.add(Pessoa(nome="Eu", sou_eu=True))
    if not sessao.scalar(select(func.count()).select_from(Cartao)):
        sessao.add_all(
            [
                Cartao(nome="Nubank", dia_fechamento=24, dia_vencimento=1),
                Cartao(nome="Mercado Pago", dia_fechamento=18, dia_vencimento=23),
            ]
        )
    sessao.commit()
