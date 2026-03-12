# Realtime Multi Scraper Backend

Python backend project for scraping campaign data from multiple websites, persisting the latest results to JSON, and delivering the JSON payload to another URL.

## Features

- FastAPI backend with `/data`, `/refresh`, `/deliver`, and `/health` endpoints
- `.env` driven target website tracking for up to 5 campaign sources
- Background refresh loop for near-realtime updates
- JSON persistence to `data/scraped_data.json`
- Webhook-style delivery of the current JSON snapshot to any target URL
- Structured campaign output with `text`, `urls`, and `images`
- Image filtering to ignore obvious raw assets such as icons and SVG logos

## Project Structure

```text
app/
  config.py
  main.py
  models.py
  profiles.py
  scraper.py
  services.py
  storage.py
data/
  scraped_data.json
  sources.json
tests/
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
uvicorn app.main:app --reload
```

## Configuration

Environment variables use the `SCRAPER_` prefix and load automatically from `.env`.

Copy the example and edit it:

```bash
cp .env.example .env
```

Main variables:

- `SCRAPER_TARGET_URLS`: comma-separated list of up to 5 target pages
- `SCRAPER_TARGET_NAMES`: names matched by position with `SCRAPER_TARGET_URLS`
- `SCRAPER_TARGET_PROFILES`: parser profile names matched by position
- `SCRAPER_TARGET_LIMIT`: max campaigns to keep per target
- `SCRAPER_TARGET_MAX_PAGES`: number of `+More Campaigns` pages to follow per target
- `SCRAPER_DELIVERY_URL`: optional default delivery URL for `POST /deliver`

Demo `.env` values already point to:

- `https://www.mygov.in/campaigns/`

Supported parser profiles:

- `mygov_campaigns`
- `generic_campaigns`

If `.env` does not define targets, the app falls back to `data/sources.json`.

## Output Shape

Each scraped campaign item is normalized into three sections:

```json
{
  "text": {
    "title": "Campaign title",
    "description": "Campaign description"
  },
  "urls": {
    "listing_url": "https://www.mygov.in/campaigns/",
    "direct_url": "https://mygov.in/campaigns/example/?target=webview&type=campaign&nid=0",
    "resolved_url": "https://mygov.in/campaigns/example/?target=webview&type=campaign&nid=0",
    "related_urls": ["https://mygov.in/campaigns/example/?target=webview&type=campaign&nid=0"]
  },
  "images": {
    "thumbnail_url": "https://static.mygov.in/static/s3fs-public/styles/do-list/public/example.jpg",
    "image_urls": ["https://static.mygov.in/static/s3fs-public/styles/do-list/public/example.jpg"]
  }
}
```

The scraper filters out obvious raw assets such as `.svg`, sprite, icon, and favicon image URLs.

## Pagination And Append Behavior

For MyGov, the scraper follows the `+More Campaigns` link automatically. Each refresh:

- fetches the configured page plus additional pages up to `SCRAPER_TARGET_MAX_PAGES`
- deduplicates campaigns by URL or title
- appends newly found campaign data into the existing saved JSON instead of replacing previous campaigns

## API

- `GET /health`: basic health status
- `GET /data`: returns the latest saved scrape snapshot
- `GET /stats`: returns cache, processing, success/failure, and per-source campaign stats
- `POST /refresh`: triggers an immediate scrape across all configured sites
- `POST /deliver`: posts the latest snapshot JSON to a target URL, or uses `SCRAPER_DELIVERY_URL`

Example delivery request:

```bash
curl -X POST http://127.0.0.1:8000/deliver \
  -H "Content-Type: application/json" \
  -d '{"target_url":"https://your-receiver.example/webhook"}'
```

## Notes

- The included sources are examples. Replace them with the websites you actually need.
- Some websites block scraping or require custom headers, login, or JavaScript rendering. This starter uses standard HTTP requests plus HTML parsing only.
