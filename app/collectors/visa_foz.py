"""Vigilância Sanitária collectors for Foz do Iguaçu."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import httpx
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from app.collectors.base import BaseCollector, collector_retry, with_collector_logging


class VisaFozCollector(BaseCollector):
    """Collect official mentions from VISA-related public sources."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(job_name="run_visa_collection")
        self._client = client
        self._sources = (
            ("sinesp_pr", "https://www.example.org/sinesp-pr"),
            ("pmfi", "https://www.pmfi.pr.gov.br"),
            ("diario_oficial", "https://www.pmfi.pr.gov.br/diariooficial"),
        )

    @with_collector_logging
    @collector_retry
    async def collect(self) -> list[dict[str, Any]]:
        """Collect mentions from all configured sources without failing on partial outages."""

        mentions: list[dict[str, Any]] = []
        for source_name, url in self._sources:
            mentions.extend(await self._collect_source(source_name, url))
        return mentions

    async def _collect_source(self, source_name: str, url: str) -> list[dict[str, Any]]:
        try:
            html = await self._fetch_html(url, source_name == "pmfi")
            return self._parse_mentions(html, source_name, url)
        except Exception as error:
            self._log_source_warning(source_name, error)
            return []

    async def _fetch_html(self, url: str, dynamic: bool) -> str:
        if self._client is None:
            async with httpx.AsyncClient(timeout=30.0) as client:
                return await self._fetch_html_with_client(client, url, dynamic)
        return await self._fetch_html_with_client(self._client, url, dynamic)

    async def _fetch_html_with_client(self, client: httpx.AsyncClient, url: str, dynamic: bool) -> str:
        response = await client.get(url)
        response.raise_for_status()
        html = response.text
        if dynamic and self._needs_playwright(html):
            return await self._render_dynamic_html(url)
        return html

    async def _render_dynamic_html(self, url: str) -> str:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto(url)
            await page.wait_for_load_state("networkidle")
            html = await page.content()
            await browser.close()
            return html

    def _needs_playwright(self, html: str) -> bool:
        return "__USE_PLAYWRIGHT__" in html or "data-dynamic-page" in html

    def _parse_mentions(self, html: str, source_name: str, url: str) -> list[dict[str, Any]]:
        soup = BeautifulSoup(html, "html.parser")
        items = soup.select("[data-mention], article.notice, li.notice, .notice-item")
        mentions: list[dict[str, Any]] = []
        for item in items:
            parsed = self._parse_item(item, source_name, url)
            if parsed is not None:
                mentions.append(parsed)
        return mentions

    def _parse_item(self, item: Any, source_name: str, url: str) -> dict[str, Any] | None:
        raw_text = item.get_text(" ", strip=True)
        if not raw_text:
            return None
        return {
            "nome_estabelecimento": self._extract_value(item, ["data-name", "data-establishment"]),
            "tipo": self._extract_value(item, ["data-tipo", "data-type"]) or self._guess_type(raw_text),
            "texto": raw_text,
            "data_publicacao": self._parse_date(self._extract_value(item, ["data-date", "data-publicacao"])),
            "url_referencia": self._extract_value(item, ["data-url", "href"]) or url,
            "fonte": source_name,
            "raw_data": {"text": raw_text},
        }

    def _extract_value(self, item: Any, keys: list[str]) -> str | None:
        for key in keys:
            value = item.get(key)
            if value:
                return str(value)
        link = item.find("a", href=True)
        return str(link["href"]) if link else None

    def _guess_type(self, text: str) -> str:
        lowered = text.lower()
        if "embargo" in lowered:
            return "embargo"
        if "auto de infração" in lowered:
            return "autuacao"
        return "notificacao"

    def _parse_date(self, value: str | None) -> date | None:
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None

    def _log_source_warning(self, source_name: str, error: Exception) -> None:
        from app.collectors.base import logger

        logger.warning("visa_source_unavailable", source=source_name, error=str(error))
