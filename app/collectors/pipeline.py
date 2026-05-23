"""Collection pipeline for Google Maps and BrasilAPI enrichment."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.dev import ConsoleRenderer
from structlog.processors import TimeStamper, add_log_level

from app.collectors.brasil_api import BrasilAPICollector
from app.collectors.google_maps import GoogleMapsCollector
from app.config import get_settings
from app.db.session import get_session
from app.db.models import Establishment, Review
from app.normalizers.dedup import EstablishmentDeduplicator
from app.normalizers.pipeline import normalize_establishment

logger = structlog.get_logger()


async def run_collection(session: AsyncSession) -> dict[str, int | list[str]]:
    """Collect, enrich and persist establishment data."""

    settings = get_settings()
    target_new = settings.COLLECTION_TARGET_NEW
    max_rounds = settings.COLLECTION_MAX_ROUNDS
    gm_collector = GoogleMapsCollector()
    brasil_api = BrasilAPICollector()
    deduplicator = EstablishmentDeduplicator()
    stats: dict[str, int | list[str]] = {
        "total_collected": 0,
        "total_new": 0,
        "total_updated": 0,
        "errors": 0,
        "establishment_ids": [],
    }

    for round_number in range(1, max_rounds + 1):
        if stats["total_new"] >= target_new:
            break

        raw_records = await gm_collector.collect()
        stats["total_collected"] += len(raw_records)
        logger.info(
            "collection_round_finished",
            round=round_number,
            total_records=len(raw_records),
            total_new=stats["total_new"],
            target_new=target_new,
        )

        for raw_record in raw_records:
            if stats["total_new"] >= target_new:
                logger.info("collection_target_reached", total_new=stats["total_new"], target_new=target_new)
                break
            try:
                await _process_record(session, raw_record, brasil_api, deduplicator, stats)
            except Exception as error:
                stats["errors"] += 1
                logger.error("collection_record_failed", error=str(error), nome=raw_record.get("nome"))

    if stats["total_new"] < target_new:
        logger.warning(
            "collection_target_not_reached",
            total_new=stats["total_new"],
            target_new=target_new,
            max_rounds=max_rounds,
        )

    return stats


async def _process_record(
    session: AsyncSession,
    raw_record: dict[str, Any],
    brasil_api: BrasilAPICollector,
    deduplicator: EstablishmentDeduplicator,
    stats: dict[str, int],
) -> None:
    """Enrich, normalize and persist a single Google Maps record."""

    merged_record = await _merge_brasil_api_data(raw_record, brasil_api)
    existing = await deduplicator.find_duplicate(
        session,
        nome=str(merged_record.get("nome", "")),
        cnpj=merged_record.get("cnpj"),
        google_place_id=merged_record.get("google_place_id"),
    )
    establishment = await normalize_establishment(session, merged_record)
    await _persist_reviews(session, establishment, raw_record.get("reviews", []))
    establishment_ids = stats["establishment_ids"]
    establishment_ids.append(str(establishment.id))
    key = "total_new" if existing is None else "total_updated"
    stats[key] += 1


async def _merge_brasil_api_data(raw_record: dict[str, Any], brasil_api: BrasilAPICollector) -> dict[str, Any]:
    """Merge Google Maps data with BrasilAPI enrichment when a CNPJ is available."""

    cnpj = raw_record.get("cnpj")
    if not cnpj:
        return raw_record
    enriched = await brasil_api.fetch_cnpj(str(cnpj))
    return {**raw_record, **{key: value for key, value in enriched.items() if value is not None}}


async def _persist_reviews(session: AsyncSession, establishment: Establishment, reviews: list[dict[str, Any]]) -> None:
    """Persist collected reviews for an establishment."""

    for review in reviews:
        session.add(
            Review(
                establishment_id=establishment.id,
                fonte="google_maps",
                nota=review.get("nota"),
                texto=review.get("texto"),
                autor=review.get("autor"),
                raw_data=review,
            )
        )
    await session.commit()


async def main() -> None:
    """Run the collection pipeline and print its summary statistics."""

    stats = await _run_collection_cli()
    print(f"total_collected: {stats['total_collected']}")
    print(f"total_new: {stats['total_new']}")
    print(f"total_updated: {stats['total_updated']}")
    print(f"errors: {stats['errors']}")


async def _run_collection_cli() -> dict[str, int | list[str]]:
    async with get_session() as session:
        return await run_collection(session)


if __name__ == "__main__":
    structlog.configure(
        processors=[add_log_level, TimeStamper(fmt="iso"), ConsoleRenderer(colors=True)],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )
    asyncio.run(main())
