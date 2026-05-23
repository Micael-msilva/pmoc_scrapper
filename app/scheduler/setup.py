"""APScheduler setup for the PMOC engine."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import get_settings
from app.scheduler.jobs import run_pipeline_job


def configure_scheduler() -> AsyncIOScheduler:
    """Configure the async scheduler for continuous 24/7 pipeline execution."""

    settings = get_settings()
    scheduler = AsyncIOScheduler(timezone=ZoneInfo("America/Sao_Paulo"))
    scheduler.add_job(
        run_pipeline_job,
        IntervalTrigger(minutes=settings.PIPELINE_INTERVAL_MINUTES),
        id="run_pipeline_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    return scheduler
