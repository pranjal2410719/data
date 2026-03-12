import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.models import (
    CampaignImageData,
    CampaignItem,
    CampaignTextData,
    CampaignUrlData,
    ScrapeSnapshot,
    ScrapedRecord,
    SiteSource,
)
from app.profiles import SOURCE_PROFILES


class ScraperService:
    DEFAULT_HEADERS = {
        "user-agent": (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "accept-language": "en-US,en;q=0.9",
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    def __init__(
        self,
        sources_path: Path,
        timeout_seconds: float,
        target_urls: str = "",
        target_names: str = "",
        target_profiles: str = "",
        target_limit: int = 20,
        target_max_pages: int = 3,
    ) -> None:
        self.sources_path = sources_path
        self.timeout_seconds = timeout_seconds
        self.target_urls = target_urls
        self.target_names = target_names
        self.target_profiles = target_profiles
        self.target_limit = target_limit
        self.target_max_pages = target_max_pages

    def load_sources(self) -> list[SiteSource]:
        if self.target_urls.strip():
            return self._load_sources_from_env()

        raw = json.loads(self.sources_path.read_text(encoding="utf-8"))
        return [SiteSource.model_validate(item) for item in raw["sources"]]

    async def scrape_all(self) -> ScrapeSnapshot:
        sources = self.load_sources()
        records: list[ScrapedRecord] = []

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            follow_redirects=True,
            headers=self.DEFAULT_HEADERS,
        ) as client:
            for source in sources:
                records.append(await self._scrape_source(client, source))

        errors = sum(1 for record in records if record.error)
        if not records:
            status = "failed"
        elif errors == 0:
            status = "success"
        elif errors == len(records):
            status = "failed"
        else:
            status = "partial_success"

        return ScrapeSnapshot(
            generated_at=datetime.now(timezone.utc),
            status=status,
            records=records,
        )

    async def _scrape_source(
        self,
        client: httpx.AsyncClient,
        source: SiteSource,
    ) -> ScrapedRecord:
        try:
            profile = SOURCE_PROFILES.get(source.profile, SOURCE_PROFILES["generic_campaigns"])
            items = []
            seen_keys: set[str] = set()
            pages_loaded = 0

            response = await client.get(str(source.url))
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")

            items, seen_keys = await self._collect_items_from_soup(
                client,
                soup,
                source,
                profile,
                items,
                seen_keys,
            )
            pages_loaded += 1

            if profile.pagination_mode == "drupal_views_ajax":
                items = await self._collect_items_via_ajax(
                    client,
                    response.text,
                    source,
                    profile,
                    items,
                    seen_keys,
                    pages_loaded,
                )
            else:
                next_page_url = self._extract_next_page_url(
                    soup,
                    str(source.url),
                    profile.next_page_selectors,
                )
                while next_page_url and pages_loaded < source.max_pages and len(items) < source.limit:
                    try:
                        response = await client.get(next_page_url)
                        response.raise_for_status()
                    except Exception:
                        if items:
                            break
                        raise

                    soup = BeautifulSoup(response.text, "html.parser")
                    items, seen_keys = await self._collect_items_from_soup(
                        client,
                        soup,
                        source,
                        profile,
                        items,
                        seen_keys,
                    )
                    pages_loaded += 1
                    next_page_url = self._extract_next_page_url(
                        soup,
                        next_page_url,
                        profile.next_page_selectors,
                    )
            return ScrapedRecord(
                name=source.name,
                source_url=source.url,
                scraped_at=datetime.now(timezone.utc),
                items=items,
            )
        except Exception as exc:
            return ScrapedRecord(
                name=source.name,
                source_url=source.url,
                scraped_at=datetime.now(timezone.utc),
                items=[],
                error=str(exc),
            )

    def _load_sources_from_env(self) -> list[SiteSource]:
        urls = self._split_csv(self.target_urls)
        names = self._split_csv(self.target_names)
        profiles = self._split_csv(self.target_profiles)
        sources: list[SiteSource] = []

        for index, url in enumerate(urls[:5]):
            name = names[index] if index < len(names) and names[index] else f"Target {index + 1}"
            profile = profiles[index] if index < len(profiles) and profiles[index] else "generic_campaigns"
            sources.append(
                SiteSource(
                    name=name,
                    url=url,
                    profile=profile,
                    limit=self.target_limit,
                    max_pages=self.target_max_pages,
                )
            )
        return sources

    def _split_csv(self, value: str) -> list[str]:
        return [item.strip() for item in value.replace("\n", ",").split(",") if item.strip()]

    async def _collect_items_from_soup(
        self,
        client: httpx.AsyncClient,
        soup: BeautifulSoup,
        source: SiteSource,
        profile,
        items: list[CampaignItem],
        seen_keys: set[str],
    ) -> tuple[list[CampaignItem], set[str]]:
        elements = soup.select(profile.item_selector)
        for element in elements:
            if len(items) >= source.limit:
                break

            item = await self._extract_item(client, element, source, profile)
            key = self._item_key(item)
            if key in seen_keys:
                continue
            if item.text.title or item.text.description or item.urls.direct_url:
                items.append(item)
                seen_keys.add(key)
        return items, seen_keys

    async def _extract_item(self, client, element, source: SiteSource, profile) -> CampaignItem:
        title = self._extract_text_by_selectors(element, profile.title_selectors)
        description = self._extract_text_by_selectors(element, profile.description_selectors)
        direct_url = self._extract_primary_url(element, source, profile.primary_url_selectors)
        related_urls = self._extract_related_urls(element, source)
        image_urls = self._extract_images(element, source, profile.image_selectors, profile.denied_image_patterns)
        resolved_url = ""

        if direct_url and profile.resolve_campaign_url:
            resolved_url = await self._resolve_url(client, direct_url)

        return CampaignItem(
            text=CampaignTextData(
                title=title,
                description=description,
            ),
            urls=CampaignUrlData(
                listing_url=source.url,
                direct_url=direct_url,
                resolved_url=resolved_url,
                related_urls=related_urls,
            ),
            images=CampaignImageData(
                thumbnail_url=image_urls[0] if image_urls else "",
                image_urls=image_urls,
            ),
            raw={
                "text": element.get_text(" ", strip=True),
            },
        )

    def _extract_text_by_selectors(self, element, selectors: list[str]) -> str:
        for selector in selectors:
            selected = element.select_one(selector)
            if selected is None:
                continue
            value = (
                selected.get("title")
                or selected.get("alt")
                or selected.get_text(" ", strip=True)
            )
            if value:
                return value.strip()
        return ""

    def _extract_primary_url(self, element, source: SiteSource, selectors: list[str]) -> str:
        for selector in selectors:
            selected = element.select_one(selector)
            if selected is None:
                continue
            href = selected.get("href")
            if href and not href.startswith("javascript:"):
                return urljoin(str(source.url), href)
        return ""

    def _extract_related_urls(self, element, source: SiteSource) -> list[str]:
        urls: list[str] = []
        for link in element.select("a[href]"):
            href = link.get("href", "").strip()
            if not href or href.startswith("javascript:"):
                continue
            absolute_url = urljoin(str(source.url), href)
            if absolute_url not in urls:
                urls.append(absolute_url)
        return urls

    def _extract_images(
        self,
        element,
        source: SiteSource,
        selectors: list[str],
        denied_patterns: list[str],
    ) -> list[str]:
        image_urls: list[str] = []
        for selector in selectors:
            for image in element.select(selector):
                candidate = (
                    image.get("src")
                    or image.get("data-src")
                    or image.get("data-original")
                    or ""
                ).strip()
                if not candidate:
                    continue
                absolute_url = urljoin(str(source.url), candidate)
                lowered = absolute_url.lower()
                if any(pattern in lowered for pattern in denied_patterns):
                    continue
                if absolute_url not in image_urls:
                    image_urls.append(absolute_url)
        return image_urls

    async def _resolve_url(self, client: httpx.AsyncClient, url: str) -> str:
        try:
            response = await client.get(url)
            response.raise_for_status()
            return str(response.url)
        except Exception:
            return url

    def _extract_next_page_url(
        self,
        soup: BeautifulSoup,
        current_url: str,
        selectors: list[str],
    ) -> str | None:
        for selector in selectors:
            selected = soup.select_one(selector)
            if selected is None:
                continue
            href = selected.get("href")
            if href and not href.startswith("javascript:"):
                next_url = urljoin(current_url, href)
                if next_url != current_url:
                    return next_url
        return None

    def _item_key(self, item: CampaignItem) -> str:
        return item.urls.resolved_url or item.urls.direct_url or item.text.title or item.raw.get("text", "")

    async def _collect_items_via_ajax(
        self,
        client: httpx.AsyncClient,
        initial_html: str,
        source: SiteSource,
        profile,
        items: list[CampaignItem],
        seen_keys: set[str],
        pages_loaded: int,
    ) -> list[CampaignItem]:
        ajax_config = self._extract_mygov_ajax_config(initial_html)
        if ajax_config is None:
            return items

        next_page = 1
        while pages_loaded < source.max_pages and len(items) < source.limit:
            try:
                payload = {
                    "view_name": ajax_config["view_name"],
                    "view_display_id": ajax_config["view_display_id"],
                    "view_dom_id": ajax_config["view_dom_id"],
                    "pager_element": ajax_config["pager_element"],
                    "page": str(next_page),
                }
                response = await client.get(
                    ajax_config["ajax_url"],
                    params=payload,
                    headers={"x-requested-with": "XMLHttpRequest", "referer": str(source.url)},
                )
                response.raise_for_status()
                html_fragment = self._extract_ajax_html_fragment(response.text)
                if not html_fragment:
                    break
            except Exception:
                break

            soup = BeautifulSoup(html_fragment, "html.parser")
            before_count = len(items)
            items, seen_keys = await self._collect_items_from_soup(
                client,
                soup,
                source,
                profile,
                items,
                seen_keys,
            )
            pages_loaded += 1
            if len(items) == before_count:
                break
            next_page += 1
        return items

    def _extract_mygov_ajax_config(self, html: str) -> dict[str, str] | None:
        view_name = self._search_pattern(html, r'"view_name":"([^"]+)"')
        view_display_id = self._search_pattern(html, r'"view_display_id":"([^"]+)"')
        view_dom_id = self._search_pattern(html, r'"view_dom_id":"([^"]+)"')
        pager_element = self._search_pattern(html, r'"pager_element":(\d+)')
        ajax_path = self._search_pattern(html, r'"ajax_path":"([^"]+)"')
        if not all([view_name, view_display_id, view_dom_id, pager_element, ajax_path]):
            return None

        ajax_url = urljoin("https://www.mygov.in", ajax_path.replace("\\/", "/"))
        return {
            "view_name": view_name,
            "view_display_id": view_display_id,
            "view_dom_id": view_dom_id,
            "pager_element": pager_element,
            "ajax_url": ajax_url,
        }

    def _extract_ajax_html_fragment(self, payload: str) -> str:
        try:
            commands = json.loads(payload)
        except json.JSONDecodeError:
            return ""

        for command in commands:
            if command.get("command") == "viewsLoadMoreAppend":
                return command.get("data", "")
        return ""

    def _search_pattern(self, text: str, pattern: str) -> str:
        match = re.search(pattern, text)
        return match.group(1) if match else ""
