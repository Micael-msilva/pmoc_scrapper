from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Establishment, Score, Signal
from app.scoring.engine import ScoringEngine
from app.scoring.pipeline import run_scoring


def _signal(tipo: str, peso: int) -> Signal:
    return Signal(
        establishment_id=uuid4(),
        tipo=tipo,
        descricao=tipo,
        valor=tipo,
        peso=peso,
        fonte="test",
        confianca=1.0,
    )


def _establishment() -> Establishment:
    return Establishment(
        id=uuid4(),
        nome="Hotel Exemplo",
        nome_normalizado="hotel exemplo",
        cidade="Foz do Iguaçu",
    )


def test_calculate_returns_zero_without_signals() -> None:
    engine = ScoringEngine()
    score, level, breakdown = engine.calculate([])
    assert score == 0
    assert level == "baixo"
    assert breakdown == {}


def test_calculate_caps_at_hundred() -> None:
    engine = ScoringEngine()
    score, level, breakdown = engine.calculate([
        _signal("cnae_hospedagem", 20),
        _signal("notificacao_visa_30d", 40),
        _signal("ausencia_evidencia_pmoc", 30),
        _signal("regiao_turistica", 10),
        _signal("estabelecimento_grande", 10),
    ])
    assert score == 100
    assert level == "critico"
    assert breakdown["notificacao_visa_30d"] == 40


def test_calculate_floors_at_zero() -> None:
    engine = ScoringEngine()
    score, level, _ = engine.calculate([_signal("a", -20), _signal("b", -10)])
    assert score == 0
    assert level == "baixo"


@pytest.mark.parametrize(
    ("score_value", "expected_level"),
    [(30, "baixo"), (31, "moderado"), (60, "moderado"), (61, "alto"), (80, "alto"), (81, "critico")],
)
def test_level_boundaries(score_value: int, expected_level: str) -> None:
    engine = ScoringEngine()
    assert engine._risk_level(score_value) == expected_level


def test_build_explicacao_includes_all_human_fields(
    test_establishment: Establishment,
    test_signals: list[Signal],
) -> None:
    engine = ScoringEngine()
    explanation = engine.build_explicacao(test_establishment, test_signals, 100, "critico")
    assert test_establishment.nome in explanation
    assert test_establishment.cidade in explanation
    assert "Score: 100 (critico)" in explanation
    assert engine.rules_version in explanation
    for signal in test_signals:
        assert signal.descricao in explanation
        assert f"(+{signal.peso})" in explanation


@pytest.mark.asyncio
async def test_run_scoring_creates_new_score_each_execution(
    db_session: AsyncSession,
    test_establishment: Establishment,
    test_signals: list[Signal],
) -> None:
    test_establishment_id = test_establishment.id
    db_session.add(test_establishment)
    for signal in test_signals:
        db_session.add(
            Signal(
                establishment_id=test_establishment_id,
                tipo=signal.tipo,
                descricao=signal.descricao,
                valor=signal.valor,
                peso=signal.peso,
                fonte=signal.fonte,
                confianca=signal.confianca,
            )
        )
    await db_session.commit()

    first = await run_scoring(db_session, test_establishment_id)
    second = await run_scoring(db_session, test_establishment_id)

    assert first.id != second.id
    assert first.score == 100
    assert second.score == 100

    result = await db_session.execute(
        select(Score).where(Score.establishment_id == test_establishment_id)
    )
    scores = result.scalars().all()
    assert len(scores) == 2
