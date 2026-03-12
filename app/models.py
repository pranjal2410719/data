from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl


class SiteSource(BaseModel):
    name: str
    url: HttpUrl
    profile: str = "generic_campaigns"
    limit: int = Field(default=10, ge=1, le=500)
    max_pages: int = Field(default=1, ge=1, le=500)


class SourceLoadResult(BaseModel):
    sources: list[SiteSource]


class CampaignTextData(BaseModel):
    title: str = ""
    description: str = ""


class CampaignUrlData(BaseModel):
    listing_url: HttpUrl
    direct_url: str = ""
    resolved_url: str = ""
    related_urls: list[str] = Field(default_factory=list)


class CampaignImageData(BaseModel):
    thumbnail_url: str = ""
    image_urls: list[str] = Field(default_factory=list)


class CampaignItem(BaseModel):
    text: CampaignTextData
    urls: CampaignUrlData
    images: CampaignImageData
    raw: dict[str, Any] = Field(default_factory=dict)


class ScrapedRecord(BaseModel):
    name: str
    source_url: HttpUrl
    scraped_at: datetime
    items: list[CampaignItem]
    error: str | None = None


class ScrapeSnapshot(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Literal["idle", "running", "success", "partial_success", "failed"] = "idle"
    records: list[ScrapedRecord] = Field(default_factory=list)


class SourceStats(BaseModel):
    name: str
    source_url: HttpUrl
    campaign_count: int
    has_error: bool
    error: str | None = None
    last_scraped_at: datetime


class ScrapeStats(BaseModel):
    generated_at: datetime
    snapshot_status: Literal["idle", "running", "success", "partial_success", "failed"]
    is_processing: bool
    total_sources: int
    successful_sources: int
    failed_sources: int
    partial_sources: int
    empty_sources: int
    total_cached_campaigns: int
    failed_source_names: list[str] = Field(default_factory=list)
    sources: list[SourceStats] = Field(default_factory=list)


class DeliveryRequest(BaseModel):
    target_url: HttpUrl | None = None


class DeliveryResult(BaseModel):
    target_url: str
    delivered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status_code: int
    response_excerpt: str
