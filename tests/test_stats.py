from datetime import datetime, timezone

from app.models import (
    CampaignImageData,
    CampaignItem,
    CampaignTextData,
    CampaignUrlData,
    ScrapeSnapshot,
    ScrapedRecord,
)
from app.scraper import ScraperService
from app.services import ScrapeManager
from app.storage import JsonStorage


def test_stats_summarize_cached_processing_and_failed_sources(tmp_path) -> None:
    storage = JsonStorage(tmp_path / "scraped.json")
    scraper = ScraperService(tmp_path / "sources.json", timeout_seconds=5)
    manager = ScrapeManager(scraper, storage, refresh_interval_seconds=300)

    now = datetime.now(timezone.utc)
    manager._snapshot = ScrapeSnapshot(
        generated_at=now,
        status="running",
        records=[
            ScrapedRecord(
                name="Working Source",
                source_url="https://example.com/source-1",
                scraped_at=now,
                items=[
                    CampaignItem(
                        text=CampaignTextData(title="Campaign One", description="Desc"),
                        urls=CampaignUrlData(listing_url="https://example.com/source-1"),
                        images=CampaignImageData(),
                    )
                ],
            ),
            ScrapedRecord(
                name="Failed Source",
                source_url="https://example.com/source-2",
                scraped_at=now,
                items=[],
                error="403 Forbidden",
            ),
        ],
    )

    stats = manager.stats

    assert stats.snapshot_status == "running"
    assert stats.is_processing is True
    assert stats.total_sources == 2
    assert stats.successful_sources == 1
    assert stats.failed_sources == 1
    assert stats.total_cached_campaigns == 1
    assert stats.failed_source_names == ["Failed Source"]
