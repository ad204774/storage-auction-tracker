"""When a scrape finds nothing, the site keeps the last good list and says it is old."""
import json
from datetime import datetime, timezone

from tracker import site


def test_mark_stale_keeps_list_and_time(tmp_path):
    f = tmp_path / "auctions.json"
    f.write_text(json.dumps({"updated": "2026-12-24T02:46+00:00", "errors": [], "auctions": [{"id": "1"}]}))
    site.mark_stale(tmp_path, ["storagetreasures: broke"], datetime(2026, 12, 24, 14, 45, tzinfo=timezone.utc))
    d = json.loads(f.read_text())
    assert d["auctions"] == [{"id": "1"}] and d["updated"] == "2026-12-24T02:46+00:00"
    assert d["stale"] == "2026-12-24T14:45+00:00" and d["errors"] == ["storagetreasures: broke"]
    assert site.has_auctions(tmp_path)


def test_page_has_stale_banner():
    assert 'id="stale"' in site.PAGE and "D.stale" in site.PAGE
