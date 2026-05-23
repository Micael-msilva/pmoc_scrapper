"""Shared collector primitives and retry helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

import structlog
from tenacity import retry, stop_after_attempt, wait_exponential

logger = structlog.get_logger()
ReturnType = TypeVar("ReturnType")

collector_retry = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=8),
    reraise=True,
)


class BaseCollector(ABC):
    """Base class for collectors that perform external I/O."""

    def __init__(self, job_name: str) -> None:
        self.job_name = job_name

    @abstractmethod
    async def collect(self) -> list[dict[str, Any]]:
        """Collect raw records from the external source."""

    def _log_start(self) -> None:
        logger.info("collector_started", job_name=self.job_name)

    def _log_end(self, total: int) -> None:
        logger.info("collector_finished", job_name=self.job_name, total=total)

    def _log_error(self, error: Exception) -> None:
        logger.error("collector_failed", job_name=self.job_name, error=str(error))


def with_collector_logging(method: Callable[..., ReturnType]) -> Callable[..., ReturnType]:
    """Wrap an async collector method with lifecycle logging."""

    @wraps(method)
    async def wrapper(self: BaseCollector, *args: Any, **kwargs: Any) -> ReturnType:
        self._log_start()
        try:
            result = await method(self, *args, **kwargs)
        except Exception as error:
            self._log_error(error)
            raise
        total = len(result) if isinstance(result, list) else 0
        self._log_end(total)
        return result

    return wrapper
