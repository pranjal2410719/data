from pathlib import Path

from app.models import ScrapeSnapshot
from app.storage import JsonStorage


def test_storage_round_trip(tmp_path: Path) -> None:
    storage = JsonStorage(tmp_path / "scraped.json")
    snapshot = ScrapeSnapshot()
    storage.save(snapshot)

    loaded = storage.load()

    assert loaded.status == snapshot.status
    assert loaded.records == snapshot.records
