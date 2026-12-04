import json
from datetime import datetime, timedelta, timezone

from PIL import Image

from tracker import vision
from tracker.models import Auction

NOW = datetime(2026, 12, 3, 14, 30, tzinfo=timezone.utc)  # 6:30 AM Pacific
CFG = {"radius_miles": 50, "vision": {"per_day": 45, "max_photos": 12}}


def auction(i, dist=10.0, photos=2, hours=48):
    return Auction(source="storagetreasures", source_id=str(i), url=f"https://x/{i}", facility="Fac", city="Kent",
                   state="WA", contents="boxes", current_bid=25, ends_at=NOW + timedelta(hours=hours),
                   distance_mi=dist, photos=[f"https://img/{i}/{n}.jpg" for n in range(photos)])


def test_candidates_filter_and_order():
    state = {"scans": {"storagetreasures:3": {"verdict": "skip"}}}
    got = vision.candidates([
        auction(1, hours=72), auction(2, hours=24), auction(3),          # 3 already checked
        auction(4, dist=80), auction(5, photos=0), auction(6, hours=2),  # too far, no photos, ending now
    ], state, CFG, NOW)
    assert [a.source_id for a in got] == ["2", "1"]


def test_builds_once_each_morning():
    assert vision.should_build({}, NOW)
    assert not vision.should_build({"built": "2026-12-03"}, NOW)
    assert not vision.should_build({}, NOW + timedelta(hours=4))       # 10:30 AM: wait for tomorrow
    assert vision.should_build({"built": "2026-12-03"}, NOW, force=True)


def test_build_queue_makes_numbered_sheets(tmp_path):
    def fake_download(url, ua):
        if url.endswith("/1.jpg"):
            raise OSError("404")
        return Image.new("RGB", (1600, 1200), "gray")

    n = vision.build_queue([auction(1, photos=6), auction(2, photos=0)], {"scans": {}}, CFG, tmp_path, "ua",
                           now=NOW, download=fake_download)
    assert n == 1
    q = json.loads((tmp_path / "queue.json").read_text())
    item = q["listings"][0]
    assert item["key"] == "storagetreasures:1" and item["photos"] == 6
    assert item["sheets"] == ["storagetreasures-1-1.jpg", "storagetreasures-1-2.jpg"]   # 4 + 2 photos
    assert Image.open(tmp_path / item["sheets"][0]).size == (1560, 1170)
    assert Image.open(tmp_path / item["sheets"][1]).size == (1560, 585)


def test_record_validates_and_merges():
    state = {"scans": {}}
    errors = vision.record({
        "storagetreasures:1": {"verdict": "look", "headline": "Sealed DeWalt boxes", "photo_quality": "good",
                               "concerns": "", "finds": [{"item": "DeWalt drill set", "why": "sealed", "photo": 2,
                                                          "confidence": "medium"}]},
        "storagetreasures:2": {"verdict": "great!"},
    }, state, NOW)
    assert len(errors) == 1 and "storagetreasures:2" in errors[0]
    rec = state["scans"]["storagetreasures:1"]
    assert rec["at"].startswith("2026-12-03")
    site = vision.for_site(rec)
    assert site["v"] == "look" and site["f"][0][:3] == ["DeWalt drill set", "sealed", 2]
    assert vision.for_site(None) is None


def test_prune_forgets_old_checks():
    state = {"scans": {"old": {"verdict": "skip", "at": "2026-09-01T00:00"},
                       "new": {"verdict": "skip", "at": "2026-12-01T00:00"}}}
    vision.prune(state, NOW)
    assert list(state["scans"]) == ["new"]


def test_resale_is_optional_and_sorted():
    state = {"scans": {}}
    assert vision.record({"a": {"verdict": "look", "resale": [400, 150.4]}, "b": {"verdict": "skip"},
                          "c": {"verdict": "maybe", "resale": [-5, 10]}}, state, NOW) == ["c: resale can't be negative"]
    assert state["scans"]["a"]["resale"] == [150, 400]
    assert vision.for_site(state["scans"]["a"])["r"] == [150, 400]
    assert "resale" not in state["scans"]["b"] and vision.for_site(state["scans"]["b"])["r"] is None


def test_requested_listings_ignore_filters(tmp_path):
    items = [auction(1, dist=80, hours=1), auction(2), auction(3, photos=0)]
    got = vision.requested(items, ["https://www.storagetreasures.com/auctions/wa/auburn/1", "storagetreasures:3", ""])
    assert [a.source_id for a in got] == ["1"]          # far away and ending soon, but asked for; 3 has no photos
    n = vision.build_queue(items, {"scans": {}}, CFG, tmp_path, "ua", now=NOW,
                           download=lambda u, ua: Image.new("RGB", (800, 600)), only=["2"])
    assert n == 1 and json.loads((tmp_path / "queue.json").read_text())["listings"][0]["key"] == "storagetreasures:2"
