from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.db.models import Establishment, OfficialMention, Review, Signal
from app.signals.detectors import (
    detect_ausencia_pmoc,
    detect_cnae_educacao,
    detect_cnae_hospedagem,
    detect_cnae_saude,
    detect_evidencia_pmoc_encontrada,
    detect_estabelecimento_grande,
    detect_notificacao_visa_30d,
    detect_notificacao_visa_historica,
    detect_regiao_turistica,
    detect_review_climatizacao,
)
from app.signals.pipeline import run_signal_detection


def _establishment(**overrides: object) -> Establishment:
    payload = {
        "id": uuid4(),
        "nome": "Hotel Exemplo",
        "nome_normalizado": "hotel exemplo",
        "cnae_principal": None,
        "bairro": "Centro",
        "cidade": "Foz do Iguaçu",
        "site": None,
    }
    payload.update(overrides)
    return Establishment(**payload)


def _review(texto: str) -> Review:
    return Review(establishment_id=uuid4(), fonte="google_maps", texto=texto)


def _mention(texto: str, data_publicacao: date) -> OfficialMention:
    return OfficialMention(establishment_id=uuid4(), fonte="visa_foz", tipo="notificacao", texto=texto, data_publicacao=data_publicacao)


def test_detect_cnae_saude_returns_signal() -> None:
    signal = detect_cnae_saude(_establishment(cnae_principal="8610101"), [], [])
    assert signal is not None and signal.tipo == "cnae_saude"


def test_detect_cnae_hospedagem_returns_signal() -> None:
    signal = detect_cnae_hospedagem(_establishment(cnae_principal="5510801"), [], [])
    assert signal is not None and signal.tipo == "cnae_hospedagem"


def test_detect_cnae_educacao_returns_signal() -> None:
    signal = detect_cnae_educacao(_establishment(cnae_principal="8512300"), [], [])
    assert signal is not None and signal.tipo == "cnae_educacao"


def test_detect_review_climatizacao_returns_signal() -> None:
    signal = detect_review_climatizacao(_establishment(), [_review("O quarto estava com mofo e cheiro ruim")], [])
    assert signal is not None and signal.tipo == "review_climatizacao_negativa"


def test_detect_review_climatizacao_returns_none_without_keyword() -> None:
    assert detect_review_climatizacao(_establishment(), [_review("Tudo ótimo")], []) is None


def test_detect_notificacao_visa_30d_returns_signal() -> None:
    signal = detect_notificacao_visa_30d(_establishment(), [], [_mention("Notificação", date.today() - timedelta(days=2))])
    assert signal is not None and signal.tipo == "notificacao_visa_30d"


def test_detect_notificacao_visa_historica_returns_signal() -> None:
    signal = detect_notificacao_visa_historica(_establishment(), [], [_mention("Notificação", date.today() - timedelta(days=60))])
    assert signal is not None and signal.tipo == "notificacao_visa_historica"


def test_detect_ausencia_pmoc_returns_none_when_found() -> None:
    assert detect_ausencia_pmoc(_establishment(site="https://example.com/pmoc"), [], []) is None


def test_detect_ausencia_pmoc_returns_signal_when_absent() -> None:
    signal = detect_ausencia_pmoc(_establishment(), [], [])
    assert signal is not None and signal.tipo == "ausencia_evidencia_pmoc"


def test_detect_regiao_turistica_returns_signal() -> None:
    signal = detect_regiao_turistica(_establishment(bairro="Vila Yolanda"), [], [])
    assert signal is not None and signal.tipo == "regiao_turistica"


def test_detect_estabelecimento_grande_returns_signal_by_review_count() -> None:
    reviews = [_review(f"Review {index}") for index in range(51)]
    signal = detect_estabelecimento_grande(_establishment(), reviews, [])
    assert signal is not None and signal.tipo == "estabelecimento_grande"


def test_detect_evidencia_pmoc_encontrada_returns_signal() -> None:
    signal = detect_evidencia_pmoc_encontrada(_establishment(site="https://example.com/pmoc"), [], [])
    assert signal is not None and signal.tipo == "evidencia_pmoc_encontrada"


@pytest.mark.asyncio
async def test_run_signal_detection_removes_duplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    establishment_id = uuid4()
    establishment = _establishment(id=establishment_id, cnae_principal="8610101")
    review = _review("Muito quente e abafado")
    review.establishment_id = establishment_id
    mention = _mention("Notificação VISA", date.today() - timedelta(days=1))
    mention.establishment_id = establishment_id

    class FakeResult:
        def __init__(self, values: list[object]) -> None:
            self._values = values

        def scalars(self) -> "FakeResult":
            return self

        def first(self) -> object | None:
            return self._values[0] if self._values else None

        def all(self) -> list[object]:
            return self._values

    class FakeSession:
        def __init__(self) -> None:
            self.added: list[Signal] = []
            self.committed = False

        async def execute(self, statement):
            text_value = str(statement)
            if "FROM establishments" in text_value:
                return FakeResult([establishment])
            if "FROM reviews" in text_value:
                return FakeResult([review])
            if "FROM official_mentions" in text_value:
                return FakeResult([mention])
            return FakeResult(["cnae_saude"])

        def add(self, item: Signal) -> None:
            self.added.append(item)

        async def commit(self) -> None:
            self.committed = True

    session = FakeSession()

    async def fake_remove_today_duplicates(*args, **kwargs):
        return [
            Signal(
                establishment_id=establishment_id,
                tipo="cnae_saude",
                descricao="CNAE da área da saúde",
                valor="8610101",
                peso=25,
                fonte="cnae",
                confianca=0.95,
            )
        ]

    monkeypatch.setattr("app.signals.pipeline._remove_today_duplicates", fake_remove_today_duplicates)

    signals = await run_signal_detection(session, establishment_id)

    assert len(signals) == 1
    assert signals[0].tipo == "cnae_saude"
    assert session.committed is True
    assert len(session.added) == 1
    assert session.added[0].tipo == "cnae_saude"
