"""Scheduler jobs for the PMOC engine pipeline."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from uuid import UUID

import structlog
from sqlalchemy import select

from app.collectors.pipeline import run_collection
from app.config import get_settings
from app.db import get_session
from app.db.models import Establishment, Signal
from app.exporters.pipeline import run_export
from app.scoring.pipeline import run_scoring
from app.signals.pipeline import run_signal_detection

logger = structlog.get_logger()


async def run_pipeline_job() -> dict[str, int]:
    """Run collection, signal detection, scoring, and export in sequence."""

    stats = _empty_stats()
    async with get_session() as session:
        processed_ids = await _run_collection_stage(session, stats)
        await _run_signal_stage(session, processed_ids, stats)
        await _run_scoring_stage(session, processed_ids, stats)
        await _run_export_stage(session, stats)
    logger.info("pipeline_summary", **stats)
    return stats


async def collect_google_maps_job() -> dict[str, int | list[str]]:
    """Standalone job for the Google Maps collection stage."""

    async with get_session() as session:
        return await run_collection(session)


async def run_visa_collection_job() -> dict[str, int]:
    """Placeholder job for the future VISA collection stage."""

    logger.info("visa_collection_placeholder")
    return {"total_collected": 0, "total_new": 0, "total_updated": 0, "errors": 0}


async def run_normalization_job() -> dict[str, int]:
    """Placeholder normalization job; normalization currently happens during collection."""

    logger.info("normalization_placeholder")
    return {"total_collected": 0, "total_new": 0, "total_updated": 0, "errors": 0}


async def run_scoring_job() -> dict[str, int]:
    """Score every establishment that already has signals."""

    async with get_session() as session:
        establishment_ids = await _establishment_ids_with_signals(session)
        return await _score_establishments(session, establishment_ids)


async def export_leads_job() -> str:
    """Export ranked leads to TXT or CSV."""

    async with get_session() as session:
        result_path = await run_export(session)
        return str(result_path)


async def _run_collection_stage(session, stats: dict[str, int]) -> list[UUID]:
    try:
        collection_stats = await run_collection(session)
    except Exception as error:
        stats["errors"] += 1
        logger.error("collection_stage_failed", error=str(error))
        return []
    stats["total_collected"] += int(collection_stats["total_collected"])
    stats["total_new"] += int(collection_stats["total_new"])
    stats["total_updated"] += int(collection_stats["total_updated"])
    return [UUID(establishment_id) for establishment_id in collection_stats["establishment_ids"]]


async def _run_signal_stage(session, establishment_ids: list[UUID], stats: dict[str, int]) -> None:
    for establishment_id in establishment_ids:
        try:
            signals = await run_signal_detection(session, establishment_id)
        except Exception as error:
            stats["errors"] += 1
            logger.error("signal_stage_failed", establishment_id=str(establishment_id), error=str(error))
            continue
        stats["total_signals"] += len(signals)


async def _run_scoring_stage(session, establishment_ids: list[UUID], stats: dict[str, int]) -> None:
    for establishment_id in establishment_ids:
        try:
            signals = await _load_signals(session, establishment_id)
            if signals:
                await run_scoring(session, establishment_id)
                stats["total_scores"] += 1
        except Exception as error:
            stats["errors"] += 1
            logger.error("scoring_stage_failed", establishment_id=str(establishment_id), error=str(error))


async def _run_export_stage(session, stats: dict[str, int]) -> None:
    try:
        await run_export(session)
    except Exception as error:
        stats["errors"] += 1
        logger.error("export_stage_failed", error=str(error))
        return
    stats["total_exports"] += 1


async def _establishment_ids_with_signals(session) -> list[UUID]:
    result = await session.execute(select(Signal.establishment_id).distinct())
    return [UUID(str(value)) for value in result.scalars().all()]


async def _load_signals(session, establishment_id: UUID) -> list[Signal]:
    result = await session.execute(select(Signal).where(Signal.establishment_id == establishment_id))
    return list(result.scalars().all())


def _empty_stats() -> dict[str, int]:
    return {"total_collected": 0, "total_new": 0, "total_updated": 0, "total_signals": 0, "total_scores": 0, "total_exports": 0, "errors": 0}
