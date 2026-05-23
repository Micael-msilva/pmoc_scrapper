"""Initial database schema."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the PMOC Intelligence Engine schema."""

    op.create_table(
        "establishments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.Column("nome_normalizado", sa.Text(), nullable=False),
        sa.Column("cnpj", sa.String(length=18), nullable=True),
        sa.Column("cnae_principal", sa.String(length=10), nullable=True),
        sa.Column("categoria", sa.Text(), nullable=True),
        sa.Column("telefone", sa.Text(), nullable=True),
        sa.Column("site", sa.Text(), nullable=True),
        sa.Column("logradouro", sa.Text(), nullable=True),
        sa.Column("bairro", sa.Text(), nullable=True),
        sa.Column("cidade", sa.Text(), nullable=False),
        sa.Column("estado", sa.CHAR(length=2), server_default=sa.text("'PR'"), nullable=False),
        sa.Column("cep", sa.String(length=9), nullable=True),
        sa.Column("latitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("longitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("google_place_id", sa.Text(), nullable=True),
        sa.Column("fonte_origem", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cnpj"),
        sa.UniqueConstraint("google_place_id"),
    )
    op.create_index("idx_establishments_cnpj", "establishments", ["cnpj"])
    op.create_index("idx_establishments_cidade", "establishments", ["cidade"])

    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("establishment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fonte", sa.Text(), nullable=False),
        sa.Column("nota", sa.Numeric(3, 1), nullable=True),
        sa.Column("texto", sa.Text(), nullable=True),
        sa.Column("autor", sa.Text(), nullable=True),
        sa.Column("data_review", sa.Date(), nullable=True),
        sa.Column("raw_data", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_reviews_establishment", "reviews", ["establishment_id"])
    op.execute(
        "CREATE INDEX idx_reviews_texto_fts ON reviews USING gin (to_tsvector('portuguese', texto))"
    )

    op.create_table(
        "official_mentions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("establishment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fonte", sa.Text(), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=True),
        sa.Column("url_referencia", sa.Text(), nullable=True),
        sa.Column("data_publicacao", sa.Date(), nullable=True),
        sa.Column("raw_data", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("establishment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("valor", sa.Text(), nullable=True),
        sa.Column("peso", sa.Integer(), nullable=False),
        sa.Column("fonte", sa.Text(), nullable=False),
        sa.Column("confianca", sa.Numeric(4, 3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_signals_establishment", "signals", ["establishment_id"])

    op.create_table(
        "scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("establishment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("nivel_risco", sa.Text(), nullable=False),
        sa.Column("score_breakdown", sa.JSON(), nullable=False),
        sa.Column("explicacao", sa.Text(), nullable=False),
        sa.Column("versao_regras", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_scores_score_range"),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        "CREATE INDEX idx_scores_establishment_created ON scores (establishment_id, created_at DESC)"
    )

    op.create_table(
        "lead_exports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("establishment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("score_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("canal", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("exported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["establishment_id"], ["establishments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["score_id"], ["scores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Drop the PMOC Intelligence Engine schema."""

    op.drop_table("lead_exports")
    op.drop_index("idx_scores_establishment_created", table_name="scores")
    op.drop_table("scores")
    op.drop_index("idx_signals_establishment", table_name="signals")
    op.drop_table("signals")
    op.drop_table("official_mentions")
    op.drop_index("idx_reviews_texto_fts", table_name="reviews")
    op.drop_index("idx_reviews_establishment", table_name="reviews")
    op.drop_table("reviews")
    op.drop_index("idx_establishments_cidade", table_name="establishments")
    op.drop_index("idx_establishments_cnpj", table_name="establishments")
    op.drop_table("establishments")
