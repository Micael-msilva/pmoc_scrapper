"""Application entrypoint for the PMOC Intelligence Engine."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from pathlib import Path

import structlog
from alembic import command
from alembic.config import Config
from structlog.dev import ConsoleRenderer
from structlog.processors import JSONRenderer, TimeStamper, add_log_level, format_exc_info, StackInfoRenderer

from app.config import get_settings
from app.scheduler.setup import configure_scheduler


def _configure_logging() -> None:
    level = getattr(logging, get_settings().LOG_LEVEL.upper(), logging.INFO)
    logging.basicConfig(level=level, format="%(message)s")
    processors = [structlog.contextvars.merge_contextvars, add_log_level, StackInfoRenderer(), format_exc_info, TimeStamper(fmt="iso")]
    renderer = ConsoleRenderer(colors=True) if os.getenv("APP_ENV", "production").lower() == "dev" else JSONRenderer()
    structlog.configure(
        processors=processors + [renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )


def _run_migrations() -> None:
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", get_settings().DATABASE_URL)
    command.upgrade(config, "head")


async def _serve() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)
    scheduler = configure_scheduler()
    scheduler.start()
    try:
        await stop_event.wait()
    finally:
        scheduler.shutdown(wait=False)


def main() -> None:
    """Run migrations, start the scheduler, and block until shutdown."""

    _configure_logging()
    _run_migrations()
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
