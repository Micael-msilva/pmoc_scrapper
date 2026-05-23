"""Ranking queries for the latest score per establishment."""

from __future__ import annotations

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment, Score

_LEVEL_ORDER = {"baixo": 0, "moderado": 1, "alto": 2, "critico": 3}


async def get_ranked_leads(
    session: AsyncSession,
    cidade: str,
    nivel_minimo: str = "alto",
    limit: int = 100,
) -> list[dict[str, object]]:
    """Return the most recent scores ranked by severity and score."""

    threshold = _LEVEL_ORDER[nivel_minimo]
    latest_scores = _latest_scores_cte()
    level_rank = case(_LEVEL_ORDER, value=Score.nivel_risco, else_=0)
    statement = (
        select(Establishment, Score)
        .join(latest_scores, latest_scores.c.establishment_id == Establishment.id)
        .join(Score, Score.id == latest_scores.c.score_id)
        .where(and_(Establishment.cidade == cidade, level_rank >= threshold))
        .order_by(Score.score.desc(), Score.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(statement)
    rows = result.all()
    return [_row_to_dict(establishment, score) for establishment, score in rows]


def _latest_scores_cte():
    ranked = (
        select(
            Score.id.label("score_id"),
            Score.establishment_id.label("establishment_id"),
            func.row_number()
            .over(partition_by=Score.establishment_id, order_by=Score.created_at.desc())
            .label("row_number"),
        )
        .cte("ranked_scores")
    )
    return select(ranked.c.score_id, ranked.c.establishment_id).where(ranked.c.row_number == 1).cte("latest_scores")


def _row_to_dict(establishment: Establishment, score: Score) -> dict[str, object]:
    return {
        "id": str(establishment.id),
        "nome": establishment.nome,
        "cnpj": establishment.cnpj,
        "telefone": establishment.telefone,
        "categoria": establishment.categoria,
        "logradouro": establishment.logradouro,
        "bairro": establishment.bairro,
        "cidade": establishment.cidade,
        "estado": establishment.estado,
        "score": score.score,
        "nivel_risco": score.nivel_risco,
        "motivos": score.score_breakdown,
        "versao_regras": score.versao_regras,
        "explicacao": score.explicacao,
        "score_id": str(score.id),
        "created_at": score.created_at,
    }
