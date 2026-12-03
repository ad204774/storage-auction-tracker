"""A second set of eyes on auction photos.

Each new listing near home gets its photos looked at once by Claude, which flags
anything that might be worth a closer look: items from our watch list in
config.toml, plus anything else unusual or valuable it notices.

How it runs (cheaply):
  * Results are saved in data/scans.json, so a listing's photos are only ever
    looked at once, no matter how many times the hourly job runs.
  * Requests go through the Message Batches API (half price). One run sends a
    batch, the next run (about an hour later) collects the answers.
  * A monthly spending cap in config.toml stops new scans once it's reached.
  * Nothing happens until the ANTHROPIC_API_KEY secret is set, and any error
    here is printed and skipped so the rest of the tracker keeps working.
"""
from __future__ import annotations

import base64
import io
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Auction

# Price per million tokens (input, output) at standard rates. Batches cost half.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
DEFAULT_MODEL = "claude-opus-5-5"
MAX_ATTEMPTS = 3

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["look", "maybe", "skip"]},
        "headline": {"type": "string"},
        "finds": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item": {"type": "string"},
                    "why": {"type": "string"},
                    "photo": {"type": "integer"},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["item", "why", "photo", "confidence"],
                "additionalProperties": False,
            },
        },
        "photo_quality": {"type": "string", "enum": ["good", "partial", "poor"]},
        "concerns": {"type": "string"},
    },
    "required": ["verdict", "headline", "finds", "photo_quality", "concerns"],
    "additionalProperties": False,
}

SYSTEM = """You are a sharp-eyed second opinion for two friends who buy storage units at online auctions and resell the contents (eBay, Facebook Marketplace, local pickup). They scroll dozens of listings a day and can't study every photo. Your job is to look carefully at one listing's photos and tell them whether anything is worth a closer look before they bid.

What usually matters for resale:
{watch}

Also flag anything else you notice that could be worth real money, even if it isn't on that list. They specifically want help spotting things they wouldn't know to look for: brand names on boxes, sealed or new-in-box items, branded totes or cases, specialty equipment, art, vintage pieces, signs of a collector, a business's inventory, gun safes, quality furniture, musical gear, and so on.

Be honest and specific:
- Name what you actually see and which photo it's in (photos are numbered from 1 in the order given). Read any visible text: brands, model names, box labels.
- Most units are household goods, bags and boxes with nothing special visible. Saying "skip" for those is the right answer and saves them time. Don't inflate.
- A box with an electronics brand on it is a lead, not proof: people reuse boxes. Say so when it applies.
- Photos are often dark, blurry, or only show the front of the unit. Say what you can't see.
- Note red flags that cut value: obvious trash, mold or water damage, mostly mattresses or clothes bags, pest signs.

verdict: "look" = at least one specific thing that could plausibly make this unit worth bidding on; "maybe" = some promising signs but nothing clear; "skip" = nothing notable visible.
headline: one plain sentence (under 90 characters) a busy person can read at a glance, e.g. "Sealed boxes: looks like a KitchenAid mixer and a Ninja air fryer". For "skip", say briefly what's there.
finds: the specific items worth a look (empty for "skip"), most promising first, at most 5.
concerns: short note on red flags or what the photos don't show; empty string if none."""


def _watch_text(cfg: dict) -> str:
    items = cfg.get("vision", {}).get("watch_for") or []
    if not items:
        items = ["new-in-box electronics", "power tools and tool chests", "collectibles", "quality furniture"]
    return "\n".join(f"- {w}" for w in items)


def _price(model: str) -> tuple[float, float]:
    return PRICES.get(model, PRICES[DEFAULT_MODEL])


def _cost(model: str, usage) -> float:
    """Dollar cost of one batched request (half the standard rate)."""
    pin, pout = _price(model)
    tin = (getattr(usage, "input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    tout = getattr(usage, "output_tokens", 0) or 0
    return (tin * pin + tout * pout) / 1e6 / 2


def load(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            pass
    return {"scans": {}, "pending": None, "spend": {}}


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True))


def photos_of(a: Auction, limit: int) -> list[str]:
    return [p for p in (a.photos or []) if p.startswith("http")][:limit]


def _image_block(url: str, user_agent: str, max_px: int) -> dict:
    """Download and shrink a photo (fewer tokens = cheaper). Falls back to letting the API fetch the URL."""
    try:
        from PIL import Image

        req = urllib.request.Request(url, headers={"User-Agent": user_agent})
        raw = urllib.request.urlopen(req, timeout=20).read()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((max_px, max_px))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        data = base64.standard_b64encode(buf.getvalue()).decode()
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}
    except Exception as e:
        print(f"vision: couldn't download {url} ({type(e).__name__}); sending the link instead")
        return {"type": "image", "source": {"type": "url", "url": url}}


def build_request(a: Auction, cfg: dict, user_agent: str) -> dict:
    vc = cfg.get("vision", {})
    model = vc.get("model", DEFAULT_MODEL)
    pics = photos_of(a, int(vc.get("max_photos", 12)))
    content: list[dict] = []
    for i, url in enumerate(pics, 1):
        content.append({"type": "text", "text": f"Photo {i}:"})
        content.append(_image_block(url, user_agent, int(vc.get("max_image_px", 1100))))
    content.append({"type": "text", "text": (
        f"Listing: {a.facility}, {a.city}. Unit size: {a.unit_size or 'unknown'}. "
        f"Seller's description: {a.contents or '(none)'}. Current bid: "
        f"{'$' + format(a.current_bid, ',.0f') if a.current_bid is not None else 'unknown'}.\n"
        "Is anything in these photos worth a closer look?"
    )})
    return {
        "model": model,
        "max_tokens": 8000,
        "system": SYSTEM.format(watch=_watch_text(cfg)),
        "output_config": {"effort": vc.get("effort", "low"), "format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": content}],
    }


def candidates(auctions: list[Auction], state: dict, cfg: dict, now: datetime) -> list[Auction]:
    vc = cfg.get("vision", {})
    radius = float(vc.get("radius_miles", cfg.get("radius_miles", 50)))
    scans = state.get("scans", {})
    out = []
    for a in auctions:
        prev = scans.get(a.key)
        if prev and (prev.get("verdict") or prev.get("attempts", 0) >= MAX_ATTEMPTS):
            continue
        if a.distance_mi is None or a.distance_mi > radius:
            continue
        if not photos_of(a, 1):
            continue
        if not a.ends_at or a.ends_at - now < timedelta(hours=2):
            continue  # too late to matter
        out.append(a)
    out.sort(key=lambda a: a.ends_at)  # ending soonest first
    return out


def _parse(msg) -> dict:
    if msg.stop_reason == "refusal":
        return {"verdict": "skip", "headline": "", "finds": [], "photo_quality": "poor",
                "concerns": "", "note": "declined"}
    text = next((b.text for b in msg.content if b.type == "text"), "")
    return json.loads(text)


def collect(client, state: dict, now: datetime) -> int:
    """Pick up answers from the batch sent on an earlier run. Returns how many arrived."""
    pend = state.get("pending")
    if not pend:
        return 0
    batch = client.messages.batches.retrieve(pend["batch_id"])
    if batch.processing_status != "ended":
        print(f"vision: batch still working ({batch.request_counts.processing} left)")
        return 0
    month = now.strftime("%Y-%m")
    got = 0
    for r in client.messages.batches.results(pend["batch_id"]):
        key = pend["ids"].get(r.custom_id, r.custom_id)
        rec = state["scans"].setdefault(key, {})
        if r.result.type == "succeeded":
            msg = r.result.message
            state["spend"][month] = round(state["spend"].get(month, 0) + _cost(pend["model"], msg.usage), 4)
            try:
                rec.update(_parse(msg))
            except (json.JSONDecodeError, StopIteration) as e:
                rec["attempts"] = rec.get("attempts", 0) + 1
                print(f"vision: {key}: unreadable answer ({type(e).__name__})")
                continue
            rec.update(at=now.isoformat(timespec="minutes"), model=pend["model"], n_photos=pend["n_photos"].get(key))
            got += 1
        else:
            rec["attempts"] = rec.get("attempts", 0) + 1
            print(f"vision: {key}: {r.result.type}")
    state["pending"] = None
    return got


def submit(client, auctions: list[Auction], state: dict, cfg: dict, now: datetime, user_agent: str) -> int:
    """Send a batch of not-yet-scanned listings. Returns how many were sent."""
    vc = cfg.get("vision", {})
    model = vc.get("model", DEFAULT_MODEL)
    budget = float(vc.get("monthly_budget", 40))
    spent = state["spend"].get(now.strftime("%Y-%m"), 0)
    if spent >= budget:
        print(f"vision: monthly budget reached (${spent:.2f} of ${budget:.0f}); no new scans until next month")
        return 0
    todo = candidates(auctions, state, cfg, now)
    # Rough guard so one batch can't blow far past the budget: ~$0.03 per listing on Opus with batch pricing.
    per = 0.03 * _price(model)[0] / _price(DEFAULT_MODEL)[0]
    room = max(1, int((budget - spent) / per)) if per else len(todo)
    todo = todo[: min(int(vc.get("per_run", 60)), room)]
    if not todo:
        return 0
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    requests, ids, n_photos = [], {}, {}
    for i, a in enumerate(todo):
        cid = f"a{i}"  # custom_id must be short and simple; map back to the auction key
        ids[cid] = a.key
        n_photos[a.key] = len(photos_of(a, int(vc.get("max_photos", 12))))
        requests.append(Request(custom_id=cid, params=MessageCreateParamsNonStreaming(**build_request(a, cfg, user_agent))))
    batch = client.messages.batches.create(requests=requests)
    state["pending"] = {"batch_id": batch.id, "ids": ids, "n_photos": n_photos, "model": model,
                        "sent": now.isoformat(timespec="minutes")}
    print(f"vision: sent {len(todo)} listings for a photo check (batch {batch.id})")
    return len(todo)


def run(auctions: list[Auction], cfg: dict, path: Path, user_agent: str, now: datetime | None = None) -> dict:
    """Collect earlier answers, send new listings, and return {auction key: scan}."""
    now = now or datetime.now(timezone.utc)
    state = load(path)
    vc = cfg.get("vision", {})
    if not vc.get("enabled", True):
        return state["scans"]
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("vision: photo check is off (add the ANTHROPIC_API_KEY secret to turn it on)")
        return state["scans"]
    try:
        import anthropic

        client = anthropic.Anthropic()
        got = collect(client, state, now)
        if got:
            print(f"vision: {got} photo checks came back")
        if not state.get("pending"):
            submit(client, auctions, state, cfg, now, user_agent)
    except Exception as e:  # never break the tracker over this
        print(f"vision: skipped this run ({type(e).__name__}: {str(e)[:200]})")
    # Forget scans of auctions that ended over 60 days ago (keeps the file small).
    live = {a.key for a in auctions}
    cutoff = (now - timedelta(days=60)).isoformat()
    state["scans"] = {k: v for k, v in state["scans"].items() if k in live or (v.get("at") or "") > cutoff}
    save(path, state)
    return state["scans"]


def for_site(scan: dict | None) -> dict | None:
    """The compact form the website reads."""
    if not scan or not scan.get("verdict"):
        return None
    return {
        "v": scan["verdict"],
        "h": scan.get("headline", ""),
        "f": [[f.get("item", ""), f.get("why", ""), f.get("photo", 0), f.get("confidence", "")] for f in scan.get("finds", [])],
        "q": scan.get("photo_quality", ""),
        "c": scan.get("concerns", ""),
    }
