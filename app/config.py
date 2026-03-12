from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Realtime Multi Scraper"
    refresh_interval_seconds: int = Field(default=300, ge=30)
    request_timeout_seconds: float = Field(default=20.0, gt=0)
    storage_path: Path = Path("data/scraped_data.json")
    sources_path: Path = Path("data/sources.json")
    delivery_timeout_seconds: float = Field(default=20.0, gt=0)
    delivery_url: str | None = None
    target_urls: str = ""
    target_names: str = ""
    target_profiles: str = ""
    target_limit: int = Field(default=20, ge=1, le=500)
    target_max_pages: int = Field(default=3, ge=1, le=500)

    model_config = SettingsConfigDict(
        env_prefix="SCRAPER_",
        env_file=".env",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
