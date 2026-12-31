"""Run the tracker: python -m tracker [--no-email] [--config config.toml]"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import re
import os
import sys
import tomllib
import traceback
from pathlib import Path

from . import digest, site, sold as sold_mod, vision
from .pipeline import Store, dedupe, filter_nearby, tag_keywords
from .sources import bid13, storagetreasures, watch

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 storage-auction-tracker (personal use, once daily)"
)


def _add_photos(page, collected, cfg) -> None:
    if page is None:
        return
    import time
    store = Store(ROOT / "data" / "seen.json")
    for a in collected:
        prev = store.seen.get(a.key)
        if prev and prev.get("photos"):
            a.photos = prev["photos"]
    todo = [a for a in collected if a.source == "storagetreasures" and not a.photos and a.ends_at]
    todo.sort(key=lambda a: a.ends_at)
    limit = int(cfg.get("photo_pages_per_run", 60))
    got = 0
    for a in todo[:limit]:
        try:
            a.photos = storagetreasures.fetch_photos(page, a.url) or ([a.image_url.replace("/thumb.jpg", "/giant.jpg")] if a.image_url else ["none"])
            got += 1
        except Exception as e:
            print(f"photos: {a.url}: {type(e).__name__}")
        time.sleep(2)
    print(f"photos: fetched {got} auction pages, {max(0, len(todo) - limit)} still to do")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.toml"))
    ap.add_argument("--no-email", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "docs"), help="folder for the website")
    args = ap.parse_args(argv)

    cfg = tomllib.loads(Path(args.config).read_text())
    sources = cfg.get("sources", {})

    from playwright.sync_api import sync_playwright

    collected, errors = [], []
    with sync_playwright() as p:
        exe = os.getenv("CHROMIUM_PATH")  # optional: use an already-installed Chromium
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        page = browser.new_context(user_agent=USER_AGENT).new_page()
        jobs = [
            ("bid13", bid13.fetch),
            ("storagetreasures", storagetreasures.fetch),
        ]
        for name, fn in jobs:
            sc = sources.get(name, {})
            if not sc.get("enabled", True):
                continue
            try:
                got = fn(page, state=sc.get("state"))
                print(f"{name}: {len(got)} auctions statewide")
                collected += got
            except storagetreasures.PartialResults as e:
                print(f"{name}: partial, {len(e.auctions)} auctions ({e})")
                collected += e.auctions
                errors.append(f"{name}: only partly loaded ({str(e)[:200]})")
            except Exception as e:  # keep going if one site breaks
                traceback.print_exc()
                errors.append(f"{name}: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
        watched = watch.check(page)
        photo_page = page
        if not sources.get("storagetreasures", {}).get("enabled", True):
            photo_page = None
        # Photos need one visit per auction page, so do a limited batch each run (closest-ending first)
        # and remember them in data/seen.json.
        _add_photos(photo_page, collected, cfg)
        # Completed auctions: read the final price off each recently ended auction's page.
        try:
            sold = sold_mod.update(page, Store(ROOT / "data" / "seen.json").seen, ROOT / "data" / "sold.json",
                                   limit=int(cfg.get("sold_pages_per_run", 40)))
        except Exception:
            traceback.print_exc()
            sold = {}
        browser.close()

    # An hourly run that finds nothing on the main source means the scrape failed, not that Washington has
    # no auctions. Keep the last good list (marked as old) and leave the photo queue for the next run.
    stale = sources.get("storagetreasures", {}).get("enabled", True) and not any(
        a.source == "storagetreasures" for a in collected)
    if stale:
        print("No StorageTreasures listings this run; keeping the last good list.")
        site.mark_stale(Path(args.out), errors)
        return 1 if errors and not site.has_auctions(Path(args.out)) else 0

    auctions = dedupe(collected)
    # The website lets you pick any center and radius, so keep everything within site_max_radius.
    max_r = max(cfg.get("site_max_radius", 150), cfg["radius_miles"])
    wide, unknown = filter_nearby(auctions, cfg["home_zip"], max_r)
    if unknown:
        print(f"Could not locate {len(unknown)} auctions: " + ", ".join(sorted({f'{a.city}, {a.state}' for a in unknown})))
    for a in wide:
        a.tags = tag_keywords(a, cfg.get("keywords", []))

    store = Store(ROOT / "data" / "seen.json")
    new_wide = store.update(wide)
    store.save()
    # Photo check: once each morning, save photo sheets of new nearby listings for the daily
    # Claude check (the workflow pushes queue/ to the photo-queue branch). Findings live in data/scans.json.
    scans = vision.load()["scans"]
    qstate, now_utc = vision.load_queue_state(), datetime.now(timezone.utc)
    if cfg.get("vision", {}).get("enabled", True) and vision.should_build(qstate, now_utc, os.getenv("PHOTO_QUEUE") == "yes"):
        try:
            n = vision.build_queue(wide, {"scans": scans}, cfg, ROOT / "queue", USER_AGENT)
            vision.QUEUE_STATE.write_text(json.dumps({"built": now_utc.astimezone(vision.PACIFIC).date().isoformat(), "listings": n}))
        except Exception:
            traceback.print_exc()
    # On request (Actions input photo_ids): photo sheets of specific listings, on the photo-request branch.
    wanted = [w for w in re.split(r"[\s,]+", os.getenv("PHOTO_IDS", "")) if w]
    if wanted:
        try:
            vision.build_queue(wide, {"scans": scans}, cfg, ROOT / "request", USER_AGENT, only=wanted)
        except Exception:
            traceback.print_exc()
    (ROOT / "data" / "latest.json").write_text(json.dumps([a.to_dict() for a in wide], indent=1))

    # Badge as NEW anything first seen in the last 24 hours (but not the very first run's backfill).
    now = datetime.now(timezone.utc)
    started = min((v["first_seen"] for v in store.seen.values() if v.get("first_seen")), default=None)
    def recent(a):
        if not a.first_seen:
            return False
        seen = datetime.fromisoformat(a.first_seen)
        return now - seen < timedelta(hours=24) and (not started or seen - datetime.fromisoformat(started) > timedelta(hours=1))
    site.build(Path(args.out), wide, [a for a in wide if recent(a)], cfg, errors, watched=watched, sold=sold, scans=scans)

    # The email sticks to the default home + radius.
    nearby = [a for a in wide if a.distance_mi <= cfg["radius_miles"]]
    new = [a for a in new_wide if a.distance_mi <= cfg["radius_miles"]]
    print(f"{len(wide)} within {max_r} mi; {len(nearby)} within {cfg['radius_miles']} mi, {len(new)} new. Site: {args.out}")

    # Hourly runs only refresh the site; the email goes out once, on the morning run.
    if not args.no_email and os.getenv("DIGEST_SEND", "true") == "true":
        subject = f"Storage auctions: {len(new)} new near {cfg['home_zip']}"
        email_html = digest.render(nearby, new, cfg, errors, for_email=True)
        if digest.send_email(email_html, subject):
            print("Email sent.")
        else:
            print("Email not configured (set SMTP_USER, SMTP_PASSWORD, DIGEST_TO).")

    # Fail the run only if every source failed.
    return 1 if errors and not collected else 0


if __name__ == "__main__":
    sys.exit(main())
