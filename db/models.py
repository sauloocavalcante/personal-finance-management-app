"""Tabelas do banco.

Convenções:
- todo valor em dinheiro é um inteiro em CENTAVOS (nunca float);
- datas são gravadas em ISO (o SQLAlchemy já faz isso no SQLite).
"""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    MetaData,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

METODOS = ("credito", "debito", "pix", "boleto", "dinheiro")
_LISTA_METODOS = ", ".join(f"'{m}'" for m in METODOS)


class Base(DeclarativeBase):
    # Nomes previsíveis para as restrições: o Alembic precisa deles no SQLite.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Pessoa(Base):
    __tablename__ = "pessoa"
    # Só pode existir uma pessoa marcada como "sou eu".
    __table_args__ = (
        Index("uq_pessoa_sou_eu", "sou_eu", unique=True, sqlite_where=text("sou_eu = 1")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(unique=True)
    sou_eu: Mapped[bool] = mapped_column(default=False)


class Conta(Base):
    __tablename__ = "conta"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(unique=True)
    ativa: Mapped[bool] = mapped_column(default=True)


class SaldoRegistro(Base):
    __tablename__ = "saldo_registro"

    id: Mapped[int] = mapped_column(primary_key=True)
    conta_id: Mapped[int] = mapped_column(ForeignKey("conta.id"), index=True)
    data_hora: Mapped[datetime]
    valor: Mapped[int]
    observacao: Mapped[str | None]


class Cartao(Base):
    __tablename__ = "cartao"
    __table_args__ = (
        CheckConstraint("dia_fechamento BETWEEN 1 AND 31", name="dia_fechamento"),
        CheckConstraint("dia_vencimento BETWEEN 1 AND 31", name="dia_vencimento"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(unique=True)
    dia_fechamento: Mapped[int]
    dia_vencimento: Mapped[int]
    ativo: Mapped[bool] = mapped_column(default=True)


class Fatura(Base):
    __tablename__ = "fatura"
    __table_args__ = (UniqueConstraint("cartao_id", "mes_referencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cartao_id: Mapped[int] = mapped_column(ForeignKey("cartao.id"))
    mes_referencia: Mapped[date]  # dia 1 do mês do vencimento
    data_fechamento: Mapped[date]
    data_vencimento: Mapped[date]
    paga_em: Mapped[date | None]


class Categoria(Base):
    __tablename__ = "categoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(unique=True)
    orcamento_mensal: Mapped[int | None]


class RegraEstabelecimento(Base):
    __tablename__ = "regra_estabelecimento"

    id: Mapped[int] = mapped_column(primary_key=True)
    padrao_texto: Mapped[str] = mapped_column(unique=True)
    nome_amigavel: Mapped[str]
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categoria.id"))


class Recorrencia(Base):
    __tablename__ = "recorrencia"
    __table_args__ = (
        CheckConstraint("dia_vencimento BETWEEN 1 AND 31", name="dia_vencimento"),
        CheckConstraint(f"metodo IN ({_LISTA_METODOS})", name="metodo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    descricao: Mapped[str]
    valor: Mapped[int]
    dia_vencimento: Mapped[int]
    metodo: Mapped[str]
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categoria.id"))
    pessoa_id: Mapped[int] = mapped_column(ForeignKey("pessoa.id"))
    ativa: Mapped[bool] = mapped_column(default=True)
    cartao_id: Mapped[int | None] = mapped_column(ForeignKey("cartao.id"))  # só no crédito
    inicio: Mapped[date] = mapped_column(server_default="2000-01-01")  # 1º mês (dia 1)
    # Último mês já lançado: um mês excluído por você não é recriado.
    gerada_ate: Mapped[date | None]


class Importacao(Base):
    __tablename__ = "importacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    arquivo: Mapped[str]
    cartao_id: Mapped[int] = mapped_column(ForeignKey("cartao.id"))
    data_hora: Mapped[datetime]


class Compra(Base):
    __tablename__ = "compra"
    __table_args__ = (
        CheckConstraint(f"metodo IN ({_LISTA_METODOS})", name="metodo"),
        CheckConstraint("num_parcelas >= 1", name="num_parcelas"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    data_compra: Mapped[date] = mapped_column(index=True)
    descricao_original: Mapped[str]
    descricao: Mapped[str | None] = mapped_column(default=None)
    nome: Mapped[str]
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categoria.id"))
    metodo: Mapped[str]
    cartao_id: Mapped[int | None] = mapped_column(ForeignKey("cartao.id"))
    valor_total: Mapped[int]  # negativo = estorno
    num_parcelas: Mapped[int] = mapped_column(default=1)
    dinheiro_reservado: Mapped[bool] = mapped_column(default=False)
    recorrencia_id: Mapped[int | None] = mapped_column(ForeignKey("recorrencia.id"))
    importacao_id: Mapped[int | None] = mapped_column(ForeignKey("importacao.id"))


class Lancamento(Base):
    __tablename__ = "lancamento"
    __table_args__ = (
        UniqueConstraint("compra_id", "parcela_numero"),
        CheckConstraint("parcela_numero >= 1", name="parcela_numero"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    compra_id: Mapped[int] = mapped_column(ForeignKey("compra.id", ondelete="CASCADE"))
    parcela_numero: Mapped[int] = mapped_column(default=1)
    valor: Mapped[int]
    fatura_id: Mapped[int | None] = mapped_column(ForeignKey("fatura.id"), index=True)
    data_vencimento: Mapped[date] = mapped_column(index=True)
    pago_em: Mapped[date | None]
    # True quando você escolheu a fatura: mudanças de data não o movem.
    fatura_manual: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Linha do CSV que originou (ou confirmou) o lançamento: evita duplicar.
    chave_importacao: Mapped[str | None] = mapped_column(index=True)


class Rateio(Base):
    __tablename__ = "rateio"
    __table_args__ = (UniqueConstraint("lancamento_id", "pessoa_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lancamento_id: Mapped[int] = mapped_column(ForeignKey("lancamento.id", ondelete="CASCADE"))
    pessoa_id: Mapped[int] = mapped_column(ForeignKey("pessoa.id"), index=True)
    valor: Mapped[int]


class Reembolso(Base):
    __tablename__ = "reembolso"

    id: Mapped[int] = mapped_column(primary_key=True)
    pessoa_id: Mapped[int] = mapped_column(ForeignKey("pessoa.id"), index=True)
    data: Mapped[date]
    valor: Mapped[int]
    conta_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    observacao: Mapped[str | None]


class Receita(Base):
    __tablename__ = "receita"

    id: Mapped[int] = mapped_column(primary_key=True)
    descricao: Mapped[str]
    valor: Mapped[int]
    dia_previsto: Mapped[int]
    inicio: Mapped[date]
    fim: Mapped[date | None]
    pessoa_id: Mapped[int | None] = mapped_column(ForeignKey("pessoa.id"))
    recorrente: Mapped[bool] = mapped_column(default=True, server_default=text("1"))
    ativa: Mapped[bool] = mapped_column(default=True, server_default=text("1"))


class Recebimento(Base):
    __tablename__ = "recebimento"

    id: Mapped[int] = mapped_column(primary_key=True)
    receita_id: Mapped[int | None] = mapped_column(ForeignKey("receita.id"))
    pessoa_id: Mapped[int | None] = mapped_column(ForeignKey("pessoa.id"))
    conta_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    data: Mapped[date] = mapped_column(index=True)
    valor: Mapped[int]
    observacao: Mapped[str | None]


class Reserva(Base):
    __tablename__ = "reserva"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str]
    valor: Mapped[int]
    ativa: Mapped[bool] = mapped_column(default=True)
    criada_em: Mapped[datetime] = mapped_column(default=datetime.now)
