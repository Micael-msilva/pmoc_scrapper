"""Signal detection pipeline for one establishment at a time."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment, OfficialMention, Review, Signal
from app.signals.detectors import (
    detect_ausencia_pmoc,
    detect_cnae_educacao,
    detect_cnae_hospedagem,
    detect_cnae_saude,
    detect_evidencia_pmoc_encontrada,
    detect_estabelecimento_grande,
    detect_notificacao_visa_30d,
    detect_notificacao_visa_historica,
    detect_regiao_turistica,
    detect_review_climatizacao,
)

logger = structlog.get_logger()


async def run_signal_detection(session: AsyncSession, establishment_id: UUID) -> list[Signal]:
    """Load the establishment context, run detectors, and persist new signals."""

    establishment = await _load_establishment(session, establishment_id)
    reviews = await _load_reviews(session, establishment_id)
    mentions = await _load_mentions(session, establishment_id)
    detectors = [
        detect_cnae_saude,
        detect_cnae_hospedagem,
        detect_cnae_educacao,
        detect_review_climatizacao,
        detect_notificacao_visa_30d,
        detect_notificacao_visa_historica,
        detect_ausencia_pmoc,
        detect_regiao_turistica,
        detect_estabelecimento_grande,
        detect_evidencia_pmoc_encontrada,
    ]
    signals = [signal for detector in detectors if (signal := detector(establishment, reviews, mentions)) is not None]
    fresh_signals = await _remove_today_duplicates(session, establishment_id, signals)
    for signal in fresh_signals:
        session.add(signal)
    await session.commit()
    logger.info("signals_generated", establishment_id=str(establishment_id), total=len(fresh_signals))
    return fresh_signals


async def _load_establishment(session: AsyncSession, establishment_id: UUID) -> Establishment:
    result = await session.execute(select(Establishment).where(Establishment.id == establishment_id))
    establishment = result.scalars().first()
    if establishment is None:
        raise ValueError(f"Establishment not found: {establishment_id}")
    return establishment


async def _load_reviews(session: AsyncSession, establishment_id: UUID) -> list[Review]:
    result = await session.execute(select(Review).where(Review.establishment_id == establishment_id))
    return list(result.scalars().all())


async def _load_mentions(session: AsyncSession, establishment_id: UUID) -> list[OfficialMention]:
    result = await session.execute(select(OfficialMention).where(OfficialMention.establishment_id == establishment_id))
    return list(result.scalars().all())


async def _remove_today_duplicates(session: AsyncSession, establishment_id: UUID, signals: list[Signal]) -> list[Signal]:
    start_of_day = datetime.combine(date.today(), time.min, tzinfo=timezone.utc)
    result = await session.execute(
        select(Signal.tipo).where(
            Signal.establishment_id == establishment_id,
            Signal.created_at >= start_of_day,
        )
    )
    existing_types = set(result.scalars().all())
    return [signal for signal in signals if signal.tipo not in existing_types]
