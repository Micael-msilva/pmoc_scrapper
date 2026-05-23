"""Normalization pipeline for raw establishment data."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment
from app.normalizers.dedup import EstablishmentDeduplicator
from app.normalizers.text import normalize_cnpj, normalize_name, normalize_phone

logger = structlog.get_logger()


def _clean_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    return text_value or None


def _build_payload(raw_data: dict[str, Any]) -> dict[str, Any]:
    cnpj_value = _clean_optional_text(raw_data.get("cnpj"))
    phone_value = _clean_optional_text(raw_data.get("telefone") or raw_data.get("phone"))
    return {
        "nome": str(raw_data.get("nome", "")).strip(),
        "nome_normalizado": normalize_name(str(raw_data.get("nome", ""))),
        "cnpj": normalize_cnpj(cnpj_value) if cnpj_value else None,
        "cnae_principal": _clean_optional_text(raw_data.get("cnae_principal")),
        "categoria": _clean_optional_text(raw_data.get("categoria")),
        "telefone": normalize_phone(phone_value) if phone_value else None,
        "site": _clean_optional_text(raw_data.get("site")),
        "logradouro": _clean_optional_text(raw_data.get("logradouro")),
        "bairro": _clean_optional_text(raw_data.get("bairro")),
        "cidade": _clean_optional_text(raw_data.get("cidade")) or "Foz do Iguaçu",
        "estado": (_clean_optional_text(raw_data.get("estado")) or "PR").upper(),
        "cep": _clean_optional_text(raw_data.get("cep")),
        "latitude": raw_data.get("latitude"),
        "longitude": raw_data.get("longitude"),
        "google_place_id": _clean_optional_text(raw_data.get("google_place_id")),
        "fonte_origem": _clean_optional_text(raw_data.get("fonte_origem")),
    }


async def normalize_establishment(session: AsyncSession, raw_data: dict[str, Any]) -> Establishment:
    """Normalize and upsert an establishment record."""

    payload = _build_payload(raw_data)
    deduplicator = EstablishmentDeduplicator()
    existing = await deduplicator.find_duplicate(
        session,
        nome=payload["nome"],
        cnpj=payload["cnpj"],
        google_place_id=payload["google_place_id"],
    )
    if existing is not None:
        _update_existing(existing, payload)
        existing.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(existing)
        logger.info("establishment_upserted", status="updated", establishment_id=str(existing.id))
        return existing

    establishment = Establishment(**payload)
    session.add(establishment)
    await session.commit()
    await session.refresh(establishment)
    logger.info("establishment_upserted", status="created", establishment_id=str(establishment.id))
    return establishment


def _update_existing(existing: Establishment, payload: dict[str, Any]) -> None:
    fields_to_update = [
        "nome",
        "nome_normalizado",
        "cnpj",
        "cnae_principal",
        "categoria",
        "telefone",
        "site",
        "logradouro",
        "bairro",
        "cidade",
        "estado",
        "cep",
        "latitude",
        "longitude",
        "google_place_id",
        "fonte_origem",
    ]
    for field_name in fields_to_update:
        new_value = payload.get(field_name)
        if new_value is not None:
            setattr(existing, field_name, new_value)
