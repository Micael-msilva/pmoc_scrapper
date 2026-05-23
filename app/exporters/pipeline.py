"""Lead export pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from unidecode import unidecode

from app.config import get_settings
from app.db.models import LeadExport
from app.exporters.csv import CsvExporter
from app.exporters.txt import TxtExporter
from app.scoring.ranking import get_ranked_leads

logger = structlog.get_logger()


async def run_export(session: AsyncSession, formato: str = "txt") -> Path:
    """Export ranked leads and record the export event in the database."""

    settings = get_settings()
    min_risk_level = getattr(settings, "EXPORT_MIN_RISK_LEVEL", "alto")
    leads = await _select_leads_for_export(session, settings.TARGET_CITY, min_risk_level)
    output_path = _build_output_path(settings.TARGET_CITY, formato)
    exporter = _build_exporter(formato)
    result_path = exporter.export(leads, output_path)
    await _record_exports(session, leads, formato)
    logger.info("leads_exported", total=len(leads), path=str(result_path))
    return result_path


async def _select_leads_for_export(session: AsyncSession, cidade: str, configured_min_level: str) -> list[dict[str, object]]:
    """Load leads using the configured minimum level and progressively relax if needed."""

    fallback_order = ["critico", "alto", "moderado", "baixo"]
    start_index = fallback_order.index(configured_min_level)
    for level in fallback_order[start_index:]:
        leads = await get_ranked_leads(session, cidade=cidade, nivel_minimo=level)
        if leads:
            if level != configured_min_level:
                logger.warning(
                    "export_min_risk_relaxed",
                    cidade=cidade,
                    configured_min_level=configured_min_level,
                    selected_min_level=level,
                    total=len(leads),
                )
            return leads
    logger.warning("export_no_leads_found", cidade=cidade, configured_min_level=configured_min_level)
    return []


def _build_output_path(cidade: str, formato: str) -> Path:
    safe_city = unidecode(cidade).lower().replace(" ", "_")
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M")
    suffix = "txt" if formato == "txt" else "csv"
    output_dir = _resolve_output_dir(Path("outputs"))
    return output_dir / f"leads_{safe_city}_{timestamp}.{suffix}"


def _resolve_output_dir(preferred_dir: Path) -> Path:
    """Return a writable output directory, falling back to the system temp dir."""

    if _is_writable_directory(preferred_dir):
        return preferred_dir
    fallback_dir = Path(tempfile.gettempdir()) / "pmoc-outputs"
    if _is_writable_directory(fallback_dir):
        logger.warning("outputs_dir_not_writable", preferred=str(preferred_dir), fallback=str(fallback_dir))
        return fallback_dir
    raise PermissionError(f"No writable output directory available: {preferred_dir} and {fallback_dir}")


def _is_writable_directory(directory: Path) -> bool:
    """Best-effort check to ensure the directory exists and accepts writes."""

    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".pmoc_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _build_exporter(formato: str) -> TxtExporter | CsvExporter:
    if formato == "csv":
        return CsvExporter()
    return TxtExporter()


async def _record_exports(session: AsyncSession, leads: list[dict[str, Any]], formato: str) -> None:
    for lead in leads:
        session.add(
            LeadExport(
                establishment_id=UUID(str(lead["id"])),
                score_id=UUID(str(lead["score_id"])),
                canal=formato,
                status="exportado",
            )
        )
    await session.commit()
