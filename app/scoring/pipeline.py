"""Scoring pipeline for a single establishment."""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment, Score, Signal
from app.scoring.engine import ScoringEngine

logger = structlog.get_logger()


async def run_scoring(session: AsyncSession, establishment_id: UUID) -> Score:
    """Create a new immutable score row for the given establishment."""

    establishment = await _load_establishment(session, establishment_id)
    signals = await _load_signals(session, establishment_id)
    engine = ScoringEngine()
    score_value, risk_level, breakdown = engine.calculate(signals)
    explanation = engine.build_explicacao(establishment, signals, score_value, risk_level)
    score = Score(
        establishment_id=establishment_id,
        score=score_value,
        nivel_risco=risk_level,
        score_breakdown=breakdown,
        explicacao=explanation,
        versao_regras=engine.rules_version,
    )
    session.add(score)
    await session.commit()
    await session.refresh(score)
    logger.info(
        "score_calculated",
        establishment_id=str(establishment_id),
        nome=establishment.nome,
        score=score_value,
        nivel=risk_level,
        signals_count=len(signals),
    )
    return score


async def _load_establishment(session: AsyncSession, establishment_id: UUID) -> Establishment:
    result = await session.execute(select(Establishment).where(Establishment.id == establishment_id))
    establishment = result.scalars().first()
    if establishment is None:
        raise ValueError(f"Establishment not found: {establishment_id}")
    return establishment


async def _load_signals(session: AsyncSession, establishment_id: UUID) -> list[Signal]:
    result = await session.execute(select(Signal).where(Signal.establishment_id == establishment_id))
    return list(result.scalars().all())
