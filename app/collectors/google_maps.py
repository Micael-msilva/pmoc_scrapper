"""Google Maps collector implemented with Playwright."""

from __future__ import annotations

import asyncio
import random
import re
from typing import Any

from playwright.async_api import async_playwright

from app.collectors.base import BaseCollector, collector_retry, logger, with_collector_logging
from app.collectors.tor_proxy import get_current_tor_ip, is_blocked, is_tor_available, renew_tor_circuit, tor_proxy_config


class GoogleMapsCollector(BaseCollector):
    """Collect establishment data and reviews from Google Maps."""

    USER_AGENTS = [
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    ]

    # Aria-label prefixes used on info buttons — Google uses localised strings,
    # so we match by prefix rather than exact value.
    _ADDRESS_ARIA   = "Endereço:"
    _PHONE_ARIA     = "Telefone:"
    _WEBSITE_ARIA   = "Site:"
    _CATEGORY_ARIA  = "Categoria:"

    def __init__(self, city: str = "Foz do Iguaçu") -> None:
        super().__init__(job_name="collect_google_maps")
        self.city = city
        self.categories = ["hotéis", "clínicas", "academias", "escolas", "laboratórios", "hospitais"]

    @with_collector_logging
    @collector_retry
    async def collect(self) -> list[dict[str, Any]]:
        logger.info("google_maps_collect_started", city=self.city, categories=len(self.categories))
        async with async_playwright() as playwright:
            browser = await self._launch_browser(playwright)
            context_kwargs = {
                "user_agent": random.choice(self.USER_AGENTS),
                "locale": "pt-BR",
                "timezone_id": "America/Sao_Paulo",
            }
            try:
                context = await browser.new_context(**context_kwargs)
            except TypeError as exc:
                if "locale" not in str(exc) and "timezone_id" not in str(exc):
                    raise
                context = await browser.new_context(user_agent=context_kwargs["user_agent"])
            page = await context.new_page()
            records: list[dict[str, Any]] = []
            for category in self.categories:
                logger.info("google_maps_category_started", category=category)
                try:
                    records.extend(await self._collect_category(page, category))
                except Exception as exc:  # noqa: BLE001
                    logger.error("google_maps_category_error", category=category, error=str(exc))
                await asyncio.sleep(random.uniform(3, 7))
            await browser.close()
        logger.info("google_maps_collect_finished", total_records=len(records))
        return records

    # ------------------------------------------------------------------
    # Browser helpers
    # ------------------------------------------------------------------

    async def _launch_browser(self, playwright: Any) -> Any:
        launch_kwargs: dict[str, Any] = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        }
        if is_tor_available():
            launch_kwargs["proxy"] = tor_proxy_config()
            exit_ip = await get_current_tor_ip()
            logger.info("tor_proxy_active", exit_ip=exit_ip)
        else:
            logger.warning("tor_unavailable_direct_connection")
        try:
            return await playwright.chromium.launch(**launch_kwargs)
        except TypeError as exc:
            if "args" not in str(exc):
                raise
            return await playwright.chromium.launch(headless=True)

    async def _wait_load(self, page: Any, *, stage: str, extra_ms: int = 0) -> None:
        """Best-effort networkidle wait; never raises."""
        try:
            await page.wait_for_load_state("networkidle", timeout=30_000)
        except Exception:  # noqa: BLE001
            logger.debug("google_maps_wait_timeout", stage=stage)
        if extra_ms:
            await asyncio.sleep(extra_ms / 1000)

    # ------------------------------------------------------------------
    # Category-level collection (search results → individual places)
    # ------------------------------------------------------------------

    async def _collect_category(self, page: Any, category: str) -> list[dict[str, Any]]:
        query = f"{category} {self.city}"
        await page.goto(f"https://www.google.com/maps/search/{query.replace(' ', '+')}")
        await self._wait_load(page, stage="search_results")

        if is_tor_available():
            renewed = await renew_tor_circuit()
            if renewed:
                exit_ip = await get_current_tor_ip()
                logger.info("tor_circuit_rotated", category=category, exit_ip=exit_ip)

        # Dismiss cookie / consent dialog if present
        await self._dismiss_consent(page)

        page_content = await page.content()
        if is_blocked(page_content):
            logger.warning("google_maps_blocked", category=category)
            if is_tor_available() and await renew_tor_circuit():
                await page.goto(f"https://www.google.com/maps/search/{query.replace(' ', '+')}")
                await self._wait_load(page, stage="search_results_retry")
                page_content = await page.content()
                if is_blocked(page_content):
                    logger.error("google_maps_blocked_after_retry", category=category)
                    return []
            else:
                return []

        links = await self._scroll_and_collect_links(page)
        logger.info("google_maps_links_found", category=category, count=len(links))

        records: list[dict[str, Any]] = []
        for idx, link in enumerate(links, 1):
            logger.info("google_maps_place_started", category=category, index=idx, total=len(links))
            try:
                record = await asyncio.wait_for(
                    self._collect_place(page, link, category), timeout=90
                )
                if record:
                    records.append(record)
            except Exception as exc:  # noqa: BLE001
                logger.warning("google_maps_place_error", link=link, error=str(exc))
            await asyncio.sleep(random.uniform(1.5, 4))

        return records

    async def _dismiss_consent(self, page: Any) -> None:
        """Click through Google's consent/cookie wall if it appears."""
        try:
            btn = page.locator('button:has-text("Aceitar tudo"), button:has-text("Accept all")')
            if await btn.count():
                await btn.first.click()
                await asyncio.sleep(1)
        except Exception:  # noqa: BLE001
            pass

    async def _scroll_and_collect_links(self, page: Any, max_links: int = 20) -> list[str]:
        """
        Scroll the left-hand results panel until we have enough links or
        reach the end.  Google Maps loads results lazily inside a scrollable
        <div role="feed"> — we must scroll THAT element, not the window.
        """
        seen: set[str] = set()
        links: list[str] = []

        # The results feed — try two known selectors
        feed = page.locator('div[role="feed"]').first
        if not await feed.count():
            feed = page.locator('div.m6QErb[aria-label]').first

        for _ in range(15):  # up to 15 scroll iterations
            # Collect all place links currently in the DOM
            elements = await page.locator('a[href*="/maps/place/"]').all()
            for el in elements:
                href = await el.get_attribute("href")
                if href and href not in seen:
                    seen.add(href)
                    links.append(href)
            if len(links) >= max_links:
                break

            # Scroll the feed panel downward
            try:
                await feed.evaluate("el => el.scrollBy(0, 800)")
            except Exception:  # noqa: BLE001
                await page.keyboard.press("End")
            await asyncio.sleep(random.uniform(1.2, 2.5))

            # Detect "fim dos resultados" sentinel
            end_marker = page.locator('span:has-text("Você chegou ao fim da lista")')
            if await end_marker.count():
                break

        return links[:max_links]

    # ------------------------------------------------------------------
    # Place-level collection
    # ------------------------------------------------------------------

    async def _collect_place(self, page: Any, link: str, category: str) -> dict[str, Any]:
        await page.goto(link)
        await self._wait_load(page, stage="place_detail", extra_ms=1500)

        nome        = await self._get_name(page)
        endereco    = await self._get_info_button(page, self._ADDRESS_ARIA)
        telefone    = await self._get_info_button(page, self._PHONE_ARIA)
        site        = await self._get_info_button(page, self._WEBSITE_ARIA)
        nota        = await self._get_rating(page)
        total_rev   = await self._get_review_count(page)
        reviews     = await self._collect_reviews(page)
        place_id    = self._extract_place_id(link)

        record = {
            "nome":            nome,
            "endereco":        endereco,
            "telefone":        telefone,
            "site":            site,
            "nota":            nota,
            "total_reviews":   total_rev,
            "link":            link,
            "google_place_id": place_id,
            "categoria":       category,
            "cidade":          self.city,
            "reviews":         reviews,
        }
        record["raw_data"] = {k: v for k, v in record.items() if k != "reviews"}
        return record

    # ------------------------------------------------------------------
    # Field extractors
    # ------------------------------------------------------------------

    async def _get_name(self, page: Any) -> str | None:
        """
        The place name is in the first <h1> inside the detail panel.
        Google sometimes uses aria-label on the same element.
        """
        for selector in ['h1.DUwDvf', 'h1[class*="fontHeadlineLarge"]', 'h1']:
            loc = page.locator(selector).first
            if await loc.count():
                text = await loc.text_content()
                if text:
                    return text.strip()
        return None

    async def _get_rating(self, page: Any) -> str | None:
        """
        Rating appears as a standalone large text (e.g. "4,2").
        The class name changes but it's always a single float-like string
        inside a span next to the star icons.
        """
        # Primary: aria-label on the review button contains "X estrelas"
        for selector in [
            'span[aria-label*="estrelas"]',
            'span[aria-label*="stars"]',
            'div[aria-label*="estrelas"]',
        ]:
            loc = page.locator(selector).first
            if await loc.count():
                label = await loc.get_attribute("aria-label")
                if label:
                    match = re.search(r"(\d[.,]\d)", label)
                    if match:
                        return match.group(1)

        # Fallback: find a span that looks like "4,2" or "4.2" near stars
        spans = await page.locator("span").all()
        for span in spans[:60]:
            text = (await span.text_content() or "").strip()
            if re.fullmatch(r"\d[.,]\d", text):
                return text

        return None

    async def _get_review_count(self, page: Any) -> str | None:
        """
        Review count text like "1.234 avaliações" or "(1.234)".
        """
        for selector in [
            'button[aria-label*="avaliações"]',
            'span[aria-label*="avaliações"]',
            'button[aria-label*="reviews"]',
        ]:
            loc = page.locator(selector).first
            if await loc.count():
                label = await loc.get_attribute("aria-label")
                if label:
                    return label.strip()

        # Fallback: button whose text_content matches "(NNN)" pattern
        buttons = await page.locator("button").all()
        for btn in buttons[:30]:
            text = (await btn.text_content() or "").strip()
            if re.search(r"\d[\d.]+\s*(avalia[çc]", text, re.IGNORECASE):
                return text

        return None

    async def _get_info_button(self, page: Any, aria_prefix: str) -> str | None:
        """
        Info items (address, phone, website) are rendered as <button> elements
        whose aria-label starts with a descriptive prefix like "Endereço:".
        We return just the value part (after the colon).
        """
        # Try aria-label prefix match
        loc = page.locator(f'button[aria-label^="{aria_prefix}"]').first
        if await loc.count():
            label = await loc.get_attribute("aria-label") or ""
            value = label[len(aria_prefix):].strip()
            if value:
                return value

        # Fallback: data-item-id (less reliable but kept as safety net)
        data_id_map = {
            self._ADDRESS_ARIA:  'button[data-item-id="address"]',
            self._PHONE_ARIA:    'button[data-item-id*="phone"]',
            self._WEBSITE_ARIA:  'button[data-item-id*="authority"]',
        }
        fallback = data_id_map.get(aria_prefix)
        if fallback:
            loc2 = page.locator(fallback).first
            if await loc2.count():
                text = await loc2.text_content()
                if text:
                    return text.strip()

        return None

    # ------------------------------------------------------------------
    # Reviews
    # ------------------------------------------------------------------

    async def _collect_reviews(self, page: Any, max_reviews: int = 20) -> list[dict[str, Any]]:
        """
        Expand and collect up to `max_reviews` recent reviews.

        Google Maps renders reviews inside <div data-review-id="..."> elements.
        The star rating is in an aria-label like "X estrelas" on an inner span.
        """
        # Click the "Avaliações" tab to make sure reviews are visible
        await self._open_reviews_tab(page)

        reviews: list[dict[str, Any]] = []
        blocks = await page.locator('div[data-review-id]').all()

        for block in blocks[:max_reviews]:
            # Expand "mais" link if present (truncated review text)
            try:
                more_btn = block.locator('button[aria-label*="mais"], button.w8nwRe')
                if await more_btn.count():
                    await more_btn.first.click()
                    await asyncio.sleep(0.3)
            except Exception:  # noqa: BLE001
                pass

            autor  = await block.get_attribute("aria-label")
            texto  = await self._get_review_text(block)
            nota   = await self._get_review_rating(block)
            data   = await self._get_review_date(block)

            reviews.append({
                "autor": autor,
                "texto": texto,
                "nota":  nota,
                "data":  data,
            })

        return reviews

    async def _open_reviews_tab(self, page: Any) -> None:
        try:
            tab = page.locator('button[role="tab"]:has-text("Avaliações")')
            if await tab.count():
                await tab.first.click()
                await asyncio.sleep(1.5)
        except Exception:  # noqa: BLE001
            pass

    async def _get_review_text(self, block: Any) -> str | None:
        """Return the full visible text of a review block."""
        for selector in [
            'span.wiI7pd',              # common class for review body
            'span[class*="review"]',
            'div[class*="MyEned"]',
        ]:
            loc = block.locator(selector).first
            if await loc.count():
                text = await loc.text_content()
                if text:
                    return text.strip()

        # Last resort: all text in the block minus boilerplate
        full = (await block.inner_text() or "").strip()
        return full or None

    async def _get_review_rating(self, block: Any) -> str | None:
        """Extract star rating from a review block's aria-label."""
        for selector in [
            'span[aria-label*="estrelas"]',
            'span[aria-label*="stars"]',
            'div[aria-label*="estrelas"]',
        ]:
            loc = block.locator(selector).first
            if await loc.count():
                label = await loc.get_attribute("aria-label") or ""
                match = re.search(r"(\d)", label)
                if match:
                    return match.group(1)
        return None

    async def _get_review_date(self, block: Any) -> str | None:
        for selector in ['span.rsqaWe', 'span[class*="date"]', 'span.dehysf']:
            loc = block.locator(selector).first
            if await loc.count():
                text = await loc.text_content()
                if text:
                    return text.strip()
        return None

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _extract_place_id(self, link: str) -> str | None:
        """
        Extract the canonical Google place ID from the URL.
        Format: 0x<hex>:0x<hex>  (appears in the URL after /maps/place/…/@…/…/data=…)
        """
        # Preferred: the 0x…:0x… hex pair that IS the place ID
        match = re.search(r"(0x[0-9a-f]+:0x[0-9a-f]+)", link, re.IGNORECASE)
        if match:
            return match.group(1)

        # Fallback: ChIJ… base64-style IDs used in newer URLs
        match = re.search(r"place_id=(ChIJ[^&]+)", link)
        if match:
            return match.group(1)

        match = re.search(r"!1s(ChIJ[^/?&]+)", link)
        if match:
            return match.group(1)

        # Last resort: path segment after /place/
        match = re.search(r"/maps/place/([^/?@]+)", link)
        if match:
            candidate = match.group(1)
            nested = re.search(r"!1s(ChIJ[^/?&]+)", candidate)
            if nested:
                return nested.group(1)
            return candidate

        return None