from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest

from app.db.models import Establishment
from app.normalizers.dedup import EstablishmentDeduplicator
from app.normalizers.pipeline import normalize_establishment
from app.normalizers.text import normalize_cnpj, normalize_name, normalize_phone


def test_normalize_name_removes_legal_suffixes_and_punctuation() -> None:
    assert normalize_name("CLINICA SÃO LUCAS LTDA") == "clinica sao lucas"
    assert normalize_name(" São Lucas Serviços Médicos ") == "sao lucas servicos medicos"


def test_normalize_name_handles_special_characters() -> None:
    assert normalize_name("Clínica: São Lucas! / Unidade 2") == "clinica sao lucas unidade 2"


def test_normalize_cnpj_accepts_formatted_and_unformatted_values() -> None:
    assert normalize_cnpj("12.345.678/0001-90") == "12345678000190"
    assert normalize_cnpj("12345678000190") == "12345678000190"


def test_normalize_cnpj_rejects_invalid_length() -> None:
    with pytest.raises(ValueError):
        normalize_cnpj("123")


def test_normalize_phone_formats_landline_and_mobile_numbers() -> None:
    assert normalize_phone("(45) 3521-0000") == "(45) 3521-0000"
    assert normalize_phone("45999990000") == "(45) 99999-0000"


@pytest.mark.asyncio
async def test_find_duplicate_returns_exact_cnpj_match() -> None:
    establishment = Establishment(
        nome="Clinica Sao Lucas",
        nome_normalizado="clinica sao lucas",
        cnpj="12345678000190",
        cidade="Foz do Iguaçu",
    )
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[_fake_result([establishment])])
    deduplicator = EstablishmentDeduplicator()

    duplicate = await deduplicator.find_duplicate(session, "Outra", "12.345.678/0001-90", None)

    assert duplicate is establishment


@pytest.mark.asyncio
async def test_find_duplicate_uses_fuzzy_match_for_similar_names() -> None:
    establishment = Establishment(
        nome="Clínica São Lucas",
        nome_normalizado="clinica sao lucas",
        cidade="Foz do Iguaçu",
    )
    session = AsyncMock()
    session.execute = AsyncMock(return_value=_fake_result([establishment]))
    deduplicator = EstablishmentDeduplicator()

    duplicate = await deduplicator.find_duplicate(session, "Clínica São Lucas", None, None)

    assert duplicate is establishment


@pytest.mark.asyncio
async def test_find_duplicate_does_not_fuzzy_match_when_cnpj_differs() -> None:
    establishment = Establishment(
        nome="São Lucas Serviços Médicos",
        nome_normalizado="sao lucas servicos medicos",
        cnpj="22222222000122",
        cidade="Foz do Iguaçu",
    )
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[_fake_result([]), _fake_result([establishment])])
    deduplicator = EstablishmentDeduplicator()

    duplicate = await deduplicator.find_duplicate(session, "Clinica Sao Lucas", "11.111.111/1111-11", None)

    assert duplicate is None
    assert session.execute.await_count == 1


@pytest.mark.asyncio
async def test_normalize_establishment_creates_new_record_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    session = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.add = Mock()

    async def fake_find_duplicate(*args, **kwargs):
        return None

    monkeypatch.setattr(EstablishmentDeduplicator, "find_duplicate", fake_find_duplicate)

    raw_data = {"nome": "Clinica Sao Lucas", "cidade": "Foz do Iguaçu"}
    created = await normalize_establishment(session, raw_data)

    assert created.nome_normalizado == "clinica sao lucas"
    session.add.assert_called_once()
    session.commit.assert_called()


def _fake_result(items: list[Establishment]) -> object:
    class _ScalarResult:
        def __init__(self, values: list[Establishment]) -> None:
            self._values = values

        def first(self) -> Establishment | None:
            return self._values[0] if self._values else None

        def all(self) -> list[Establishment]:
            return self._values

    class _Result:
        def __init__(self, values: list[Establishment]) -> None:
            self._values = values

        def scalars(self) -> _ScalarResult:
            return _ScalarResult(self._values)

    return _Result(items)
