import asyncio
from contextlib import suppress
from datetime import datetime, timezone

import httpx

from app.models import CampaignItem, DeliveryResult, ScrapeSnapshot, ScrapeStats, ScrapedRecord, SourceStats
from app.scraper import ScraperService
from app.storage import JsonStorage


class ScrapeManager:
    def __init__(
        self,
        scraper: ScraperService,
        storage: JsonStorage,
        refresh_interval_seconds: int,
    ) -> None:
        self.scraper = scraper
        self.storage = storage
        self.refresh_interval_seconds = refresh_interval_seconds
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._snapshot = self.storage.load()

    @property
    def snapshot(self) -> ScrapeSnapshot:
        return self._snapshot

    @property
    def stats(self) -> ScrapeStats:
        return self._build_stats(self._snapshot)

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if self._task is None:
            return

        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def refresh_once(self) -> ScrapeSnapshot:
        async with self._lock:
            self._snapshot = ScrapeSnapshot(
                generated_at=self._snapshot.generated_at,
                status="running",
                records=self._snapshot.records,
            )
            result = await self.scraper.scrape_all()
            merged = self._merge_snapshots(self.storage.load(), result)
            self._snapshot = merged
            self.storage.save(merged)
            return merged

    async def _run_loop(self) -> None:
        while True:
            await self.refresh_once()
            await asyncio.sleep(self.refresh_interval_seconds)

    def _merge_snapshots(self, existing: ScrapeSnapshot, incoming: ScrapeSnapshot) -> ScrapeSnapshot:
        existing_by_source = {str(record.source_url): record for record in existing.records}
        merged_records: list[ScrapedRecord] = []

        for incoming_record in incoming.records:
            merged_records.append(
                self._merge_record(
                    existing_by_source.get(str(incoming_record.source_url)),
                    incoming_record,
                )
            )

        return ScrapeSnapshot(
            generated_at=datetime.now(timezone.utc),
            status=incoming.status,
            records=merged_records,
        )

    def _merge_record(self, existing: ScrapedRecord | None, incoming: ScrapedRecord) -> ScrapedRecord:
        if existing is None:
            return incoming

        merged_items: list[CampaignItem] = []
        seen_keys: set[str] = set()

        for item in incoming.items + existing.items:
            key = self._item_key(item)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            merged_items.append(item)

        return ScrapedRecord(
            name=incoming.name,
            source_url=incoming.source_url,
            scraped_at=incoming.scraped_at,
            items=merged_items,
            error=incoming.error,
        )

    def _item_key(self, item: CampaignItem) -> str:
        return item.urls.resolved_url or item.urls.direct_url or item.text.title or item.raw.get("text", "")

    def _build_stats(self, snapshot: ScrapeSnapshot) -> ScrapeStats:
        sources: list[SourceStats] = []
        successful_sources = 0
        failed_sources = 0
        partial_sources = 0
        empty_sources = 0
        total_cached_campaigns = 0
        failed_source_names: list[str] = []

        for record in snapshot.records:
            campaign_count = len(record.items)
            total_cached_campaigns += campaign_count
            has_error = bool(record.error)

            if has_error:
                failed_sources += 1
                failed_source_names.append(record.name)
            elif campaign_count == 0:
                empty_sources += 1
            else:
                successful_sources += 1

            if has_error and campaign_count > 0:
                partial_sources += 1

            sources.append(
                SourceStats(
                    name=record.name,
                    source_url=record.source_url,
                    campaign_count=campaign_count,
                    has_error=has_error,
                    error=record.error,
                    last_scraped_at=record.scraped_at,
                )
            )

        return ScrapeStats(
            generated_at=snapshot.generated_at,
            snapshot_status=snapshot.status,
            is_processing=snapshot.status == "running",
            total_sources=len(snapshot.records),
            successful_sources=successful_sources,
            failed_sources=failed_sources,
            partial_sources=partial_sources,
            empty_sources=empty_sources,
            total_cached_campaigns=total_cached_campaigns,
            failed_source_names=failed_source_names,
            sources=sources,
        )


class DeliveryService:
    def __init__(self, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds

    async def deliver(self, target_url: str, snapshot: ScrapeSnapshot) -> DeliveryResult:
        payload = snapshot.model_dump(mode="json")
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(target_url, json=payload)
            response.raise_for_status()
            return DeliveryResult(
                target_url=target_url,
                status_code=response.status_code,
                response_excerpt=response.text[:200],
            )
