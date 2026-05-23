"""Collector for PDF editions of the Foz do Iguaçu official gazette."""

from __future__ import annotations

import io
import re
from datetime import date, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.collectors.base import BaseCollector, collector_retry, with_collector_logging

try:  # pragma: no cover - import is environment-dependent
    from pypdf import PdfReader
except ImportError:  # pragma: no cover - handled gracefully at runtime
    PdfReader = None


class DiarioOficialCollector(BaseCollector):
    """Collect mentions from PDF editions published in the last 30 days."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(job_name="collect_diario_oficial")
        self._client = client
        self._index_url = "https://www.pmfi.pr.gov.br/diariooficial"

    @with_collector_logging
    @collector_retry
    async def collect(self) -> list[dict[str, Any]]:
        """Collect and parse recent PDFs from the gazette index."""

        html = await self._fetch_index_html()
        pdf_links = self._recent_pdf_links(html)
        mentions: list[dict[str, Any]] = []
        for pdf_url, publication_date in pdf_links:
            try:
                pdf_bytes = await self._fetch_pdf_bytes(pdf_url)
                text = self._extract_pdf_text(pdf_bytes)
                mentions.extend(self._extract_mentions(text, pdf_url, publication_date))
            except Exception as error:
                self._log_pdf_warning(pdf_url, error)
        return mentions

    async def _fetch_index_html(self) -> str:
        try:
            return await self._fetch_text(self._index_url)
        except Exception as error:
            self._log_index_warning(error)
            return ""

    async def _fetch_pdf_bytes(self, url: str) -> bytes:
        return await self._fetch_bytes(url)

    async def _fetch_text(self, url: str) -> str:
        if self._client is None:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url)
        else:
            response = await self._client.get(url)
        response.raise_for_status()
        return response.text

    async def _fetch_bytes(self, url: str) -> bytes:
        if self._client is None:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url)
        else:
            response = await self._client.get(url)
        response.raise_for_status()
        return response.content

    def _recent_pdf_links(self, html: str) -> list[tuple[str, date]]:
        soup = BeautifulSoup(html, "html.parser")
        items: list[tuple[str, date]] = []
        cutoff = date.today() - timedelta(days=30)
        for link in soup.select("a[href$='.pdf']"):
            publication_date = self._parse_date(link.get("data-date")) or date.today()
            if publication_date >= cutoff:
                items.append((self._absolute_url(str(link["href"])), publication_date))
        return items

    def _extract_pdf_text(self, pdf_bytes: bytes) -> str:
        if PdfReader is None:
            return ""
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)

    def _extract_mentions(self, text: str, pdf_url: str, publication_date: date) -> list[dict[str, Any]]:
        mentions: list[dict[str, Any]] = []
        for match in re.finditer(r"(Vigilância Sanitária|notificação|auto de infração|embargo)", text, flags=re.IGNORECASE):
            snippet = self._window(text, match.start(), match.end())
            mentions.append(self._build_mention(snippet, pdf_url, publication_date))
        return mentions

    def _build_mention(self, snippet: str, pdf_url: str, publication_date: date) -> dict[str, Any]:
        return {
            "nome_estabelecimento": self._guess_name(snippet),
            "tipo": self._guess_type(snippet),
            "texto": snippet,
            "data_publicacao": publication_date,
            "url_referencia": pdf_url,
            "fonte": "diario_oficial_pr",
            "raw_data": {"snippet": snippet},
        }

    def _guess_name(self, snippet: str) -> str | None:
        match = re.search(r"([A-ZÁÉÍÓÚÃÕÇ][\wÁÉÍÓÚÃÕÇ\-\.]+(?:\s+[A-ZÁÉÍÓÚÃÕÇ][\wÁÉÍÓÚÃÕÇ\-\.]+){0,4})", snippet)
        return match.group(1) if match else None

    def _guess_type(self, snippet: str) -> str:
        lowered = snippet.lower()
        if "embargo" in lowered:
            return "embargo"
        if "auto de infração" in lowered:
            return "autuacao"
        return "notificacao"

    def _window(self, text: str, start: int, end: int) -> str:
        left = max(0, start - 100)
        right = min(len(text), end + 100)
        return text[left:right].strip()

    def _parse_date(self, value: str | None) -> date | None:
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None

    def _absolute_url(self, href: str) -> str:
        if href.startswith("http"):
            return href
        return f"https://www.pmfi.pr.gov.br{href if href.startswith('/') else '/' + href}"

    def _log_pdf_warning(self, pdf_url: str, error: Exception) -> None:
        from app.collectors.base import logger

        logger.warning("diario_pdf_unavailable", url=pdf_url, error=str(error))

    def _log_index_warning(self, error: Exception) -> None:
        from app.collectors.base import logger

        logger.warning("diario_index_unavailable", error=str(error))
