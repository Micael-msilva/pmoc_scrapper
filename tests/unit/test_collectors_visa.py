from __future__ import annotations

from datetime import date

import pytest

from app.collectors.diario_oficial import DiarioOficialCollector
from app.collectors.visa_foz import VisaFozCollector


class FakeResponse:
    def __init__(self, text: str = "", content: bytes = b"", status_code: int = 200) -> None:
        self.text = text
        self.content = content
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeClient:
    def __init__(self, payloads: dict[str, FakeResponse]) -> None:
        self.payloads = payloads

    async def get(self, url: str) -> FakeResponse:
        if url not in self.payloads:
            raise RuntimeError("not found")
        return self.payloads[url]


@pytest.mark.asyncio
async def test_visa_foz_parses_html_and_uses_playwright_when_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    static_html = """
    <html>
      <body>
        <article class="notice" data-name="Clínica Alfa" data-tipo="notificacao" data-date="2026-05-10">
          Notificação sanitária por irregularidade
          <a href="/doc/1">link</a>
        </article>
      </body>
    </html>
    """
    dynamic_html = """
    <html>
      <body>
        <div data-mention="1" data-name="Hotel Beta" data-type="autuacao" data-date="2026-05-11">
          Auto de infração sanitária
          <a href="/doc/2">link</a>
        </div>
      </body>
    </html>
    """
    client = FakeClient(
        {
            "https://www.example.org/sinesp-pr": FakeResponse(text=static_html),
            "https://www.pmfi.pr.gov.br": FakeResponse(text="__USE_PLAYWRIGHT__"),
            "https://www.pmfi.pr.gov.br/diariooficial": FakeResponse(text=dynamic_html),
        }
    )
    collector = VisaFozCollector(client=client)

    class FakePage:
        async def goto(self, url):
            return None

        async def wait_for_load_state(self, state):
            return None

        async def content(self):
            return dynamic_html

    class FakeBrowser:
        async def new_page(self):
            return FakePage()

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

    monkeypatch.setattr("app.collectors.visa_foz.async_playwright", lambda: FakePlaywright())

    mentions = await collector.collect()

    assert len(mentions) == 3
    assert mentions[0]["nome_estabelecimento"] == "Clínica Alfa"
    assert mentions[0]["tipo"] == "notificacao"
    assert mentions[0]["data_publicacao"] == date(2026, 5, 10)
    assert any(mention["nome_estabelecimento"] == "Hotel Beta" for mention in mentions)
    assert any(mention["tipo"] == "autuacao" for mention in mentions)


@pytest.mark.asyncio
async def test_visa_foz_returns_empty_list_when_sources_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailingClient:
        async def get(self, url: str):
            raise RuntimeError("unavailable")

    collector = VisaFozCollector(client=FailingClient())

    class FakePlaywright:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        class chromium:
            @staticmethod
            async def launch(headless=True):
                raise RuntimeError("unavailable")

    monkeypatch.setattr("app.collectors.visa_foz.async_playwright", lambda: FakePlaywright())

    mentions = await collector.collect()

    assert mentions == []


@pytest.mark.asyncio
async def test_diario_oficial_parses_pdf_and_handles_unavailable_source(monkeypatch: pytest.MonkeyPatch) -> None:
    index_html = """
    <html><body>
      <a href="/diario/2026-05-10.pdf" data-date="2026-05-10">Edição PDF</a>
    </body></html>
    """
    pdf_text = """
    A Vigilância Sanitária notificou o Hotel Iguassu Grand por irregularidades.
    """

    class FakePdfPage:
        def extract_text(self):
            return pdf_text

    class FakePdfReader:
        def __init__(self, _buffer):
            self.pages = [FakePdfPage()]

    client = FakeClient(
        {
            "https://www.pmfi.pr.gov.br/diariooficial": FakeResponse(text=index_html),
            "https://www.pmfi.pr.gov.br/diario/2026-05-10.pdf": FakeResponse(content=b"pdf-bytes"),
        }
    )
    collector = DiarioOficialCollector(client=client)

    monkeypatch.setattr("app.collectors.diario_oficial.PdfReader", FakePdfReader)

    mentions = await collector.collect()

    assert len(mentions) == 1
    assert mentions[0]["fonte"] == "diario_oficial_pr"
    assert mentions[0]["tipo"] == "notificacao"
    assert "Hotel Iguassu Grand" in mentions[0]["texto"]


@pytest.mark.asyncio
async def test_diario_oficial_returns_empty_list_when_source_unavailable() -> None:
    class FailingClient:
        async def get(self, url: str):
            raise RuntimeError("unavailable")

    collector = DiarioOficialCollector(client=FailingClient())

    mentions = await collector.collect()

    assert mentions == []
