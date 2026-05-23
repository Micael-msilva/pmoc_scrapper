"""BrasilAPI collector for CNPJ enrichment."""

from __future__ import annotations

from typing import Any

import httpx

from app.collectors.base import BaseCollector, collector_retry, with_collector_logging
from app.normalizers.text import normalize_cnpj


class BrasilAPICollector(BaseCollector):
    """Fetch CNPJ data from BrasilAPI with in-memory caching."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(job_name="collect_brasil_api")
        self._client = client or httpx.AsyncClient(timeout=20.0)
        self._cache: dict[str, dict[str, Any]] = {}

    @with_collector_logging
    @collector_retry
    async def collect(self) -> list[dict[str, Any]]:
        """Collect nothing by default; use :meth:`fetch_cnpj` for lookups."""

        return []

    @collector_retry
    async def fetch_cnpj(self, cnpj: str) -> dict[str, Any]:
        """Fetch and normalize BrasilAPI data for a single CNPJ."""

        normalized_cnpj = normalize_cnpj(cnpj)
        if normalized_cnpj in self._cache:
            return self._cache[normalized_cnpj]
        response = await self._client.get(f"https://brasilapi.com.br/api/cnpj/v1/{normalized_cnpj}")
        response.raise_for_status()
        payload = response.json()
        record = self._parse_payload(payload)
        self._cache[normalized_cnpj] = record
        return record

    def _parse_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Map BrasilAPI payload fields into the project schema."""

        address = {
            "logradouro": payload.get("logradouro"),
            "bairro": payload.get("bairro"),
            "cidade": payload.get("municipio"),
            "estado": payload.get("uf"),
            "cep": payload.get("cep"),
        }
        return {
            "razao_social": payload.get("razao_social"),
            "nome": payload.get("razao_social"),
            "cnae_principal": self._extract_cnae(payload),
            "situacao_cadastral": payload.get("descricao_situacao_cadastral"),
            **address,
            "raw_data": payload,
        }

    def _extract_cnae(self, payload: dict[str, Any]) -> str | None:
        """Extract the primary CNAE code from the payload."""

        cnae = payload.get("cnae_fiscal")
        return str(cnae).strip() if cnae else None
