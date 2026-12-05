"""receitas recorrentes e recebimentos confirmados

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "receita",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("descricao", sa.String(), nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column("dia_previsto", sa.Integer(), nullable=False),
        sa.Column("inicio", sa.Date(), nullable=False),
        sa.Column("fim", sa.Date(), nullable=True),
        sa.Column("pessoa_id", sa.Integer(), sa.ForeignKey("pessoa.id"), nullable=True),
        sa.Column("recorrente", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("ativa", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("valor > 0", name="ck_receita_valor_positivo"),
        sa.CheckConstraint("dia_previsto BETWEEN 1 AND 31", name="ck_receita_dia_previsto"),
    )
    op.create_table(
        "recebimento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("receita_id", sa.Integer(), sa.ForeignKey("receita.id"), nullable=True),
        sa.Column("pessoa_id", sa.Integer(), sa.ForeignKey("pessoa.id"), nullable=True),
        sa.Column("conta_id", sa.Integer(), sa.ForeignKey("conta.id"), nullable=True),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column("observacao", sa.String(), nullable=True),
        sa.CheckConstraint("valor > 0", name="ck_recebimento_valor_positivo"),
    )
    op.create_index("ix_recebimento_data", "recebimento", ["data"])


def downgrade() -> None:
    op.drop_index("ix_recebimento_data", table_name="recebimento")
    op.drop_table("recebimento")
    op.drop_table("receita")
