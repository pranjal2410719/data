from contextlib import asynccontextmanager

import httpx
from fastapi import Body, FastAPI, HTTPException

from app.config import get_settings
from app.models import DeliveryRequest, DeliveryResult, ScrapeSnapshot, ScrapeStats
from app.scraper import ScraperService
from app.services import DeliveryService, ScrapeManager
from app.storage import JsonStorage

settings = get_settings()
storage = JsonStorage(settings.storage_path)
scraper = ScraperService(
    settings.sources_path,
    settings.request_timeout_seconds,
    target_urls=settings.target_urls,
    target_names=settings.target_names,
    target_profiles=settings.target_profiles,
    target_limit=settings.target_limit,
    target_max_pages=settings.target_max_pages,
)
manager = ScrapeManager(scraper, storage, settings.refresh_interval_seconds)
delivery_service = DeliveryService(settings.delivery_timeout_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await manager.start()
    yield
    await manager.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/data", response_model=ScrapeSnapshot)
async def get_data() -> ScrapeSnapshot:
    return manager.snapshot


@app.get("/stats", response_model=ScrapeStats)
async def get_stats() -> ScrapeStats:
    return manager.stats


@app.post("/refresh", response_model=ScrapeSnapshot)
async def refresh() -> ScrapeSnapshot:
    return await manager.refresh_once()


@app.post("/deliver", response_model=DeliveryResult)
async def deliver(request: DeliveryRequest | None = Body(default=None)) -> DeliveryResult:
    if not manager.snapshot.records:
        raise HTTPException(status_code=409, detail="No scraped data available. Refresh first.")
    target_url = str(request.target_url) if request and request.target_url else settings.delivery_url
    if not target_url:
        raise HTTPException(status_code=400, detail="No target URL provided. Set SCRAPER_DELIVERY_URL or pass target_url.")
    try:
        return await delivery_service.deliver(target_url, manager.snapshot)
    except httpx.ConnectError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not connect to delivery target: {target_url}",
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Delivery target returned HTTP {exc.response.status_code}: {target_url}",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Delivery failed for target: {target_url}",
        ) from exc
