import json
from pathlib import Path

from app.models import ScrapeSnapshot


class JsonStorage:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> ScrapeSnapshot:
        if not self.path.exists():
            return ScrapeSnapshot()

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        raw = self._upgrade_legacy_snapshot(raw)
        return ScrapeSnapshot.model_validate(raw)

    def save(self, snapshot: ScrapeSnapshot) -> None:
        self.path.write_text(
            snapshot.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def _upgrade_legacy_snapshot(self, raw: dict) -> dict:
        records = raw.get("records")
        if not isinstance(records, list):
            return raw

        for record in records:
            items = record.get("items")
            if not isinstance(items, list):
                continue
            record["items"] = [self._upgrade_legacy_item(item, record.get("source_url", "")) for item in items]
        return raw

    def _upgrade_legacy_item(self, item: object, source_url: str) -> dict:
        if not isinstance(item, dict):
            return self._empty_item(source_url, raw_text=str(item))

        if {"text", "urls", "images"}.issubset(item.keys()):
            return item

        title = str(item.get("title", "")).strip()
        description_parts: list[str] = []
        for key, value in item.items():
            if key == "title":
                continue
            if value is None:
                continue
            description_parts.append(f"{key}: {value}")

        return {
            "text": {
                "title": title,
                "description": " | ".join(description_parts),
            },
            "urls": {
                "listing_url": source_url or "https://example.com/",
                "direct_url": "",
                "resolved_url": "",
                "related_urls": [],
            },
            "images": {
                "thumbnail_url": "",
                "image_urls": [],
            },
            "raw": item,
        }

    def _empty_item(self, source_url: str, raw_text: str) -> dict:
        return {
            "text": {
                "title": "",
                "description": raw_text,
            },
            "urls": {
                "listing_url": source_url or "https://example.com/",
                "direct_url": "",
                "resolved_url": "",
                "related_urls": [],
            },
            "images": {
                "thumbnail_url": "",
                "image_urls": [],
            },
            "raw": {
                "text": raw_text,
            },
        }
