import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from tracker import vision
from tracker.models import Auction

NOW = datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)
CFG = {"radius_miles": 50, "vision": {"model": "claude-opus-5-5", "monthly_budget": 40, "watch_for": ["tools"]}}


def auction(i, dist=10.0, photos=2, hours=48):
    return Auction(source="storagetreasures", source_id=str(i), url=f"https://x/{i}", facility="Fac", city="Kent",
                   state="WA", contents="boxes", current_bid=25, ends_at=NOW + timedelta(hours=hours),
                   distance_mi=dist, photos=[f"https://img/{i}/{n}.jpg" for n in range(photos)])


class FakeBatches:
    def __init__(self):
        self.sent = None
        self.status = "in_progress"
        self.answers = {}

    def create(self, requests):
        self.sent = requests
        return NS(id="batch_1")

    def retrieve(self, batch_id):
        return NS(processing_status=self.status, request_counts=NS(processing=1))

    def results(self, batch_id):
        for cid, ans in self.answers.items():
            if ans == "error":
                yield NS(custom_id=cid, result=NS(type="errored"))
                continue
            msg = NS(stop_reason="end_turn", content=[NS(type="text", text=json.dumps(ans))],
                     usage=NS(input_tokens=9000, output_tokens=600, cache_creation_input_tokens=0, cache_read_input_tokens=0))
            yield NS(custom_id=cid, result=NS(type="succeeded", message=msg))


def fake_client():
    return NS(messages=NS(batches=FakeBatches()))


def no_download(monkeypatch):
    monkeypatch.setattr(vision, "_image_block", lambda url, ua, px: {"type": "image", "source": {"type": "url", "url": url}})


def test_candidates_filter_and_order():
    state = {"scans": {"storagetreasures:3": {"verdict": "skip"}}, "pending": None, "spend": {}}
    got = vision.candidates([
        auction(1, hours=72), auction(2, hours=24), auction(3),          # 3 already scanned
        auction(4, dist=80), auction(5, photos=0), auction(6, hours=1),  # too far, no photos, ending now
    ], state, CFG, NOW)
    assert [a.source_id for a in got] == ["2", "1"]


def test_request_has_numbered_photos_and_schema(monkeypatch):
    no_download(monkeypatch)
    req = vision.build_request(auction(1, photos=3), CFG, "ua")
    content = req["messages"][0]["content"]
    assert [c["text"] for c in content if c["type"] == "text"][:3] == ["Photo 1:", "Photo 2:", "Photo 3:"]
    assert sum(c["type"] == "image" for c in content) == 3
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "- tools" in req["system"]


def test_submit_then_collect(monkeypatch):
    no_download(monkeypatch)
    client = fake_client()
    state = {"scans": {}, "pending": None, "spend": {}}
    assert vision.submit(client, [auction(1), auction(2)], state, CFG, NOW, "ua") == 2
    assert state["pending"]["ids"] == {"a0": "storagetreasures:1", "a1": "storagetreasures:2"}

    assert vision.collect(client, state, NOW) == 0  # batch not done yet
    assert state["pending"]

    client.messages.batches.status = "ended"
    client.messages.batches.answers = {
        "a0": {"verdict": "look", "headline": "Sealed DeWalt boxes", "photo_quality": "good", "concerns": "",
               "finds": [{"item": "DeWalt drill set", "why": "sealed box", "photo": 2, "confidence": "medium"}]},
        "a1": "error",
    }
    assert vision.collect(client, state, NOW) == 1
    assert state["pending"] is None
    assert state["scans"]["storagetreasures:1"]["verdict"] == "look"
    assert state["scans"]["storagetreasures:2"]["attempts"] == 1   # will be retried next run
    assert 0 < state["spend"]["2026-12"] < 0.05
    site = vision.for_site(state["scans"]["storagetreasures:1"])
    assert site["v"] == "look" and site["f"][0][:3] == ["DeWalt drill set", "sealed box", 2]
    assert vision.for_site(state["scans"]["storagetreasures:2"]) is None


def test_budget_stops_new_scans(monkeypatch):
    no_download(monkeypatch)
    client = fake_client()
    state = {"scans": {}, "pending": None, "spend": {"2026-12": 40.0}}
    assert vision.submit(client, [auction(1)], state, CFG, NOW, "ua") == 0
    assert client.messages.batches.sent is None


def test_no_key_means_no_calls(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    path = tmp_path / "scans.json"
    path.write_text(json.dumps({"scans": {"storagetreasures:1": {"verdict": "maybe"}}, "pending": None, "spend": {}}))
    assert vision.run([auction(1)], CFG, path, "ua", NOW) == {"storagetreasures:1": {"verdict": "maybe"}}
