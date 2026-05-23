"""Database models for establishments, signals, scores, and exports."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    DATE,
    JSON,
    NUMERIC,
    TEXT,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampUUIDMixin


class Establishment(Base, TimestampUUIDMixin):
    """Normalized establishment record used across the pipeline."""

    __tablename__ = "establishments"

    nome: Mapped[str] = mapped_column(TEXT, nullable=False)
    nome_normalizado: Mapped[str] = mapped_column(TEXT, nullable=False)
    cnpj: Mapped[str | None] = mapped_column(String(18), unique=True)
    cnae_principal: Mapped[str | None] = mapped_column(String(10))
    categoria: Mapped[str | None] = mapped_column(TEXT)
    telefone: Mapped[str | None] = mapped_column(TEXT)
    site: Mapped[str | None] = mapped_column(TEXT)
    logradouro: Mapped[str | None] = mapped_column(TEXT)
    bairro: Mapped[str | None] = mapped_column(TEXT)
    cidade: Mapped[str] = mapped_column(TEXT, nullable=False)
    estado: Mapped[str] = mapped_column(CHAR(2), nullable=False, server_default=text("'PR'"))
    cep: Mapped[str | None] = mapped_column(String(9))
    latitude: Mapped[Decimal | None] = mapped_column(NUMERIC(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(NUMERIC(10, 7))
    google_place_id: Mapped[str | None] = mapped_column(TEXT, unique=True)
    fonte_origem: Mapped[str | None] = mapped_column(TEXT)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    reviews: Mapped[list[Review]] = relationship(back_populates="establishment", cascade="all, delete-orphan")
    official_mentions: Mapped[list[OfficialMention]] = relationship(back_populates="establishment", cascade="all, delete-orphan")
    signals: Mapped[list[Signal]] = relationship(back_populates="establishment", cascade="all, delete-orphan")
    scores: Mapped[list[Score]] = relationship(back_populates="establishment", cascade="all, delete-orphan")
    lead_exports: Mapped[list[LeadExport]] = relationship(back_populates="establishment", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_establishments_cnpj", "cnpj"),
        Index("idx_establishments_cidade", "cidade"),
    )


class Review(Base, TimestampUUIDMixin):
    """Public review content collected from external sources."""

    __tablename__ = "reviews"

    establishment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
    )
    fonte: Mapped[str] = mapped_column(TEXT, nullable=False)
    nota: Mapped[Decimal | None] = mapped_column(NUMERIC(3, 1))
    texto: Mapped[str | None] = mapped_column(TEXT)
    autor: Mapped[str | None] = mapped_column(TEXT)
    data_review: Mapped[date | None] = mapped_column(DATE)
    raw_data: Mapped[dict | None] = mapped_column(JSON)

    establishment: Mapped[Establishment] = relationship(back_populates="reviews")

    __table_args__ = (
        Index("idx_reviews_establishment", "establishment_id"),
        Index("idx_reviews_texto_fts", func.to_tsvector("portuguese", texto), postgresql_using="gin"),
    )


class OfficialMention(Base, TimestampUUIDMixin):
    """Mentions from official or regulatory sources."""

    __tablename__ = "official_mentions"

    establishment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
    )
    fonte: Mapped[str] = mapped_column(TEXT, nullable=False)
    tipo: Mapped[str] = mapped_column(TEXT, nullable=False)
    texto: Mapped[str | None] = mapped_column(TEXT)
    url_referencia: Mapped[str | None] = mapped_column(TEXT)
    data_publicacao: Mapped[date | None] = mapped_column(DATE)
    raw_data: Mapped[dict | None] = mapped_column(JSON)

    establishment: Mapped[Establishment] = relationship(back_populates="official_mentions")


class Signal(Base, TimestampUUIDMixin):
    """Detected evidence used to compute the lead score."""

    __tablename__ = "signals"

    establishment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
    )
    tipo: Mapped[str] = mapped_column(TEXT, nullable=False)
    descricao: Mapped[str | None] = mapped_column(TEXT)
    valor: Mapped[str | None] = mapped_column(TEXT)
    peso: Mapped[int] = mapped_column(Integer, nullable=False)
    fonte: Mapped[str] = mapped_column(TEXT, nullable=False)
    confianca: Mapped[Decimal | None] = mapped_column(NUMERIC(4, 3))

    establishment: Mapped[Establishment] = relationship(back_populates="signals")

    __table_args__ = (Index("idx_signals_establishment", "establishment_id"),)


class Score(Base, TimestampUUIDMixin):
    """Immutable historical score for a given establishment."""

    __tablename__ = "scores"

    establishment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    nivel_risco: Mapped[str] = mapped_column(TEXT, nullable=False)
    score_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False)
    explicacao: Mapped[str] = mapped_column(TEXT, nullable=False)
    versao_regras: Mapped[str] = mapped_column(TEXT, nullable=False)

    establishment: Mapped[Establishment] = relationship(back_populates="scores")
    lead_exports: Mapped[list[LeadExport]] = relationship(back_populates="score", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_scores_establishment_created", "establishment_id", text("created_at DESC")),
    )


class LeadExport(Base):
    """Record of exported leads and their delivery status."""

    __tablename__ = "lead_exports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    establishment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("establishments.id", ondelete="CASCADE"),
        nullable=False,
    )
    score_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scores.id", ondelete="CASCADE"),
        nullable=False,
    )
    canal: Mapped[str] = mapped_column(TEXT, nullable=False)
    status: Mapped[str] = mapped_column(TEXT, nullable=False)
    exported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    establishment: Mapped[Establishment] = relationship(back_populates="lead_exports")
    score: Mapped[Score] = relationship(back_populates="lead_exports")
