"""A second set of eyes on auction photos (no API key, no cost).

Once a day, the morning GitHub run picks new listings near home that haven't
been checked yet, downloads their photos, and saves them as numbered "photo
sheets" (4 photos per image) on a separate branch called `photo-queue`.

A daily scheduled Claude task (on Andrew's Claude plan) then looks at those
sheets, decides what's worth a closer look, and saves its findings with:

    python -m tracker.vision record findings.json

which merges them into data/scans.json. The hourly site build reads that file
and shows the 👀 badge, the reason and the photo links.

Each listing is checked once; data/scans.json remembers what's been done.
See extras/photo-check-guide.md for what the daily check looks for.
"""
from __future__ import annotations

import io
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .models import Auction

ROOT = Path(__file__).resolve().parent.parent
SCANS = ROOT / "data" / "scans.json"            # written only by the daily check
QUEUE_STATE = ROOT / "data" / "photo_queue.json"  # written only by the GitHub run (keeps the two from clashing)
PACIFIC = ZoneInfo("America/Los_Angeles")
PER_SHEET = 4          # photos per sheet, in a 2 x 2 grid
TILE = (780, 585)      # each photo's box on the sheet, in pixels

VERDICTS = {"look", "maybe", "skip"}
QUALITY = {"good", "partial", "poor"}
CONFIDENCE = {"high", "medium", "low"}


# ---------- remembering what's been checked ----------

def load(path: Path = SCANS) -> dict:
    if path.exists():
        try:
            state = json.loads(path.read_text())
            state.setdefault("scans", {})
            return state
        except json.JSONDecodeError:
            pass
    return {"scans": {}}


def save(state: dict, path: Path = SCANS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True))


def prune(state: dict, now: datetime) -> None:
    """Forget checks made over 60 days ago (those auctions are long over)."""
    cutoff = (now - timedelta(days=60)).isoformat()
    state["scans"] = {k: v for k, v in state["scans"].items() if (v.get("at") or "") > cutoff}


def load_queue_state(path: Path = QUEUE_STATE) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


# ---------- morning: build the photo queue ----------

def photos_of(a: Auction, limit: int) -> list[str]:
    return [p for p in (a.photos or []) if p.startswith("http")][:limit]


def candidates(auctions: list[Auction], state: dict, cfg: dict, now: datetime) -> list[Auction]:
    vc = cfg.get("vision", {})
    radius = float(vc.get("radius_miles", cfg.get("radius_miles", 50)))
    out = []
    for a in auctions:
        if a.key in state["scans"]:
            continue
        if a.distance_mi is None or a.distance_mi > radius:
            continue
        if not photos_of(a, 1):
            continue
        if not a.ends_at or a.ends_at - now < timedelta(hours=float(vc.get("min_hours_left", 3))):
            continue  # too late to matter (the check runs about 1.5 hours after the morning build)
        out.append(a)
    out.sort(key=lambda a: a.ends_at)  # ending soonest first
    return out[: int(vc.get("per_day", 90))]


def requested(auctions: list[Auction], wanted: list[str]) -> list[Auction]:
    """Listings matching ids ("7022230", "storagetreasures:7022230") or listing URLs."""
    ids = {w.strip().rstrip("/").rsplit("/", 1)[-1].split(":")[-1] for w in wanted if w.strip()}
    return [a for a in auctions if a.source_id in ids and photos_of(a, 1)]


def should_build(qstate: dict, now: datetime, force: bool = False) -> bool:
    """Build once a day, on the first run of the morning (before 9 AM Pacific)."""
    local = now.astimezone(PACIFIC)
    if force:
        return True
    return local.hour < 9 and qstate.get("built") != local.date().isoformat()


def safe_name(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", key)


def _download(url: str, user_agent: str):
    from PIL import Image

    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    raw = urllib.request.urlopen(req, timeout=20).read()
    return Image.open(io.BytesIO(raw)).convert("RGB")


def make_sheets(images: list, first_number: int = 1) -> list:
    """Numbered 2 x 2 photo sheets. images may contain None for photos that failed to download."""
    from PIL import Image, ImageDraw, ImageFont

    try:
        font = ImageFont.load_default(size=56)
    except TypeError:  # very old Pillow
        font = ImageFont.load_default()
    sheets = []
    for start in range(0, len(images), PER_SHEET):
        chunk = images[start:start + PER_SHEET]
        cols = 2 if len(chunk) > 1 else 1
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (TILE[0] * cols, TILE[1] * rows), (30, 30, 30))
        draw = ImageDraw.Draw(sheet)
        for i, im in enumerate(chunk):
            x, y = (i % cols) * TILE[0], (i // cols) * TILE[1]
            n = first_number + start + i
            if im is not None:
                im = im.copy()
                im.thumbnail((TILE[0] - 8, TILE[1] - 8))
                sheet.paste(im, (x + (TILE[0] - im.width) // 2, y + (TILE[1] - im.height) // 2))
            else:
                draw.text((x + 200, y + TILE[1] // 2), "photo didn't load", fill=(200, 200, 200), font=font)
            draw.rectangle([x + 4, y + 4, x + 84, y + 74], fill=(212, 148, 58))
            draw.text((x + 18, y + 8), str(n), fill=(20, 20, 20), font=font)
        sheets.append(sheet)
    return sheets


def build_queue(auctions: list[Auction], state: dict, cfg: dict, out_dir: Path, user_agent: str,
                now: datetime | None = None, download=_download, only: list[str] | None = None) -> int:
    """Write photo sheets + queue.json for listings not yet checked. Returns how many listings.

    only: listing ids or URLs to queue no matter what (an on-demand look at specific listings)."""
    now = now or datetime.now(timezone.utc)
    vc = cfg.get("vision", {})
    out_dir.mkdir(parents=True, exist_ok=True)
    items = []
    picked = requested(auctions, only) if only else candidates(auctions, state, cfg, now)
    for a in picked:
        urls = photos_of(a, int(vc.get("max_photos", 12)))
        images = []
        for u in urls:
            try:
                images.append(download(u, user_agent))
            except Exception as e:
                print(f"photo queue: couldn't load {u} ({type(e).__name__})")
                images.append(None)
        if not any(images):
            continue
        files = []
        for i, sheet in enumerate(make_sheets(images), 1):
            name = f"{safe_name(a.key)}-{i}.jpg"
            sheet.save(out_dir / name, "JPEG", quality=80)
            files.append(name)
        items.append({
            "key": a.key, "url": a.url, "facility": a.facility, "city": a.city, "size": a.unit_size,
            "contents": a.contents, "bid": a.current_bid, "ends": a.ends_at.isoformat() if a.ends_at else None,
            "photos": len(urls), "sheets": files,
        })
    (out_dir / "queue.json").write_text(json.dumps({"built": now.isoformat(timespec="minutes"), "listings": items}, indent=1))
    print(f"photo queue: {len(items)} listings ready for the daily photo check")
    return len(items)


# ---------- daily check: save findings ----------

def validate(r: dict) -> dict:
    """Check one finding's shape and return a clean copy (raises ValueError if it's wrong)."""
    if r.get("verdict") not in VERDICTS:
        raise ValueError(f"verdict must be one of {sorted(VERDICTS)}")
    finds = []
    for f in r.get("finds") or []:
        conf = f.get("confidence", "medium")
        if conf not in CONFIDENCE:
            raise ValueError(f"confidence must be one of {sorted(CONFIDENCE)}")
        finds.append({"item": str(f.get("item", ""))[:120], "why": str(f.get("why", ""))[:160],
                      "photo": int(f.get("photo") or 0), "confidence": conf})
    q = r.get("photo_quality", "good")
    if q not in QUALITY:
        raise ValueError(f"photo_quality must be one of {sorted(QUALITY)}")
    out = {"verdict": r["verdict"], "headline": str(r.get("headline", ""))[:140], "finds": finds[:5],
           "photo_quality": q, "concerns": str(r.get("concerns", ""))[:240]}
    resale = r.get("resale")
    if resale:  # [low, high] used resale in dollars for everything visible
        lo, hi = sorted(int(round(float(x))) for x in resale)
        if lo < 0:
            raise ValueError("resale can't be negative")
        out["resale"] = [lo, hi]
    return out


def record(findings: dict, state: dict, now: datetime | None = None, by: str = "daily photo check") -> list[str]:
    """Merge {auction key: finding}. Returns error messages for any it couldn't use."""
    now = now or datetime.now(timezone.utc)
    errors = []
    for key, r in findings.items():
        try:
            clean = validate(r)
        except (ValueError, TypeError, AttributeError) as e:
            errors.append(f"{key}: {e}")
            continue
        clean.update(at=now.isoformat(timespec="minutes"), by=by)
        state["scans"][key] = clean
    return errors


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
        "r": scan.get("resale"),
    }


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "record":
        findings = json.loads(Path(argv[1]).read_text())
        state = load()
        errors = record(findings, state)
        prune(state, datetime.now(timezone.utc))
        save(state)
        print(f"saved {len(findings) - len(errors)} findings to {SCANS.relative_to(ROOT)}")
        for e in errors:
            print("problem:", e)
        return 1 if errors else 0
    if len(argv) == 1 and argv[0] == "todo":
        q = ROOT / "queue" / "queue.json"
        state = load()
        items = json.loads(q.read_text())["listings"] if q.exists() else []
        left = [i["key"] for i in items if i["key"] not in state["scans"]]
        print(f"{len(left)} of {len(items)} queued listings still to check")
        return 0
    print("usage: python -m tracker.vision record findings.json   |   python -m tracker.vision todo")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
