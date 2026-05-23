from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.collectors.brasil_api import BrasilAPICollector
from app.collectors.google_maps import GoogleMapsCollector


def test_extract_place_id_from_google_maps_url() -> None:
    collector = GoogleMapsCollector()
    assert collector._extract_place_id("https://www.google.com/maps/place/abc123!1sChIJ-test") == "ChIJ-test"


@pytest.mark.asyncio
async def test_google_maps_collect_parses_records(monkeypatch: pytest.MonkeyPatch) -> None:
    collector = GoogleMapsCollector()

    async def fake_collect_category(self, page, category):
        return [
            {
                "nome": "Hotel Exemplo",
                "endereco": "Rua A, 10",
                "telefone": "(45) 99999-0000",
                "nota": "4,6",
                "total_reviews": "120",
                "link": "https://www.google.com/maps/place/abc123!1sPLACEID123",
                "google_place_id": "PLACEID123",
                "categoria": category,
                "cidade": self.city,
                "reviews": [{"texto": "Bom hotel", "nota": "5", "autor": "Ana"}],
                "raw_data": {"source": "google_maps"},
            }
        ]

    monkeypatch.setattr(GoogleMapsCollector, "_collect_category", fake_collect_category)

    class FakeContext:
        async def new_page(self):
            return object()

    class FakeBrowser:
        async def new_context(self, user_agent=None):
            return FakeContext()

        async def close(self):
            return None

    class FakeChromium:
        async def launch(self, headless=True):
            return FakeBrowser()

    class FakePlaywright:
        chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

    monkeypatch.setattr("app.collectors.google_maps.async_playwright", lambda: FakePlaywright())
    monkeypatch.setattr("app.collectors.google_maps.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("app.collectors.google_maps.random.choice", lambda choices: choices[0])
    monkeypatch.setattr("app.collectors.google_maps.random.uniform", lambda start, end: 2.0)

    records = await collector.collect()

    assert len(records) == len(collector.categories)
    assert records[0]["google_place_id"] == "PLACEID123"
    assert records[0]["reviews"][0]["texto"] == "Bom hotel"


@pytest.mark.asyncio
async def test_brasil_api_fetch_cnpj_uses_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    response = SimpleNamespace(
        raise_for_status=Mock(),
        json=Mock(return_value={
            "razao_social": "Hospital Exemplo LTDA",
            "cnae_fiscal": "8610101",
            "descricao_situacao_cadastral": "ATIVA",
            "logradouro": "Av. Brasil",
            "bairro": "Centro",
            "municipio": "Foz do Iguaçu",
            "uf": "PR",
            "cep": "85851-000",
        }),
    )
    client = SimpleNamespace(get=AsyncMock(return_value=response))
    collector = BrasilAPICollector(client=client)

    first = await collector.fetch_cnpj("12.345.678/0001-90")
    second = await collector.fetch_cnpj("12345678000190")

    assert first["cnae_principal"] == "8610101"
    assert second == first
    assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_brasil_api_retry_on_initial_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    success_response = SimpleNamespace(
        raise_for_status=Mock(),
        json=Mock(return_value={"razao_social": "Clinica Exemplo", "cnae_fiscal": "8621"}),
    )
    failing_then_success = AsyncMock(side_effect=[RuntimeError("boom"), success_response])
    client = SimpleNamespace(get=failing_then_success)
    collector = BrasilAPICollector(client=client)

    monkeypatch.setattr("tenacity.nap.sleep", lambda *_args, **_kwargs: None)

    result = await collector.fetch_cnpj("12.345.678/0001-90")

    assert result["razao_social"] == "Clinica Exemplo"
    assert client.get.await_count == 2
