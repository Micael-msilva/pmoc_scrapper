"""Deduplication helpers for establishments."""

from __future__ import annotations

from typing import Protocol

import structlog
from rapidfuzz import fuzz
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment
from app.normalizers.text import normalize_cnpj, normalize_name

logger = structlog.get_logger()

_MATCH_STOPWORDS = {
    "clinica",
    "clinicas",
    "servico",
    "servicos",
    "medico",
    "medicos",
}


class _HasExecute(Protocol):
    async def execute(self, statement): ...


class EstablishmentDeduplicator:
    """Find existing establishments by exact or fuzzy match."""

    similarity_threshold = 85

    async def find_duplicate(
        self,
        session: AsyncSession,
        nome: str,
        cnpj: str | None,
        google_place_id: str | None,
    ) -> Establishment | None:
        """Find an existing establishment using exact identifiers first."""

        exact_match = await self._find_exact_match(session, cnpj, google_place_id)
        if exact_match is not None:
            return exact_match
        if cnpj or google_place_id:
            return None
        return await self._find_fuzzy_match(session, nome)

    async def _find_exact_match(
        self,
        session: AsyncSession,
        cnpj: str | None,
        google_place_id: str | None,
    ) -> Establishment | None:
        filters = []
        if cnpj:
            filters.append(Establishment.cnpj == normalize_cnpj(cnpj))
        if google_place_id:
            filters.append(Establishment.google_place_id == google_place_id)
        if not filters:
            return None
        statement = select(Establishment).where(or_(*filters)).limit(1)
        result = await session.execute(statement)
        return result.scalars().first()

    async def _find_fuzzy_match(self, session: AsyncSession, nome: str) -> Establishment | None:
        normalized_name = normalize_name(nome)
        result = await session.execute(select(Establishment))
        candidates = result.scalars().all()
        best_match: Establishment | None = None
        best_score = 0
        for candidate in candidates:
            score = self._similarity_score(normalized_name, candidate.nome_normalizado)
            if score > best_score:
                best_score = score
                best_match = candidate
        if best_match is not None and best_score >= self.similarity_threshold:
            logger.info(
                "establishment_duplicate_match",
                match_type="fuzzy",
                match_score=best_score,
                establishment_id=str(best_match.id),
                candidate_name=best_match.nome,
            )
            return best_match
        return None

    def _similarity_score(self, left: str, right: str) -> int:
        """Compute the best similarity score across raw and reduced tokens."""

        raw_score = fuzz.token_set_ratio(left, right)
        reduced_score = fuzz.token_set_ratio(self._comparison_key(left), self._comparison_key(right))
        return max(raw_score, reduced_score)

    def _comparison_key(self, value: str) -> str:
        """Remove generic business descriptors before fuzzy comparison."""

        tokens = [token for token in value.split() if token not in _MATCH_STOPWORDS]
        return " ".join(tokens) if tokens else value
