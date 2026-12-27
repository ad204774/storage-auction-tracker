"""StorageTreasures.com, the largest online storage auction site.

We load the public state listing page in a headless browser (robots.txt allows
everything except /account/), show 100 auctions per page, and read the auction
tiles from the rendered page. Location is city-level, so distance is measured
from the city's center.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from ..models import Auction

BASE = "https://www.storagetreasures.com"


def _money(s: str | None) -> float | None:
    if not s:
        return None
    m = re.search(r"[\d,]+(?:\.\d+)?", s)
    return float(m.group(0).replace(",", "")) if m else None


def parse(html: str, now: datetime | None = None) -> list[Auction]:
    now = now or datetime.now(timezone.utc)
    soup = BeautifulSoup(html, "html.parser")
    out: list[Auction] = []
    for tile in soup.select("a.auction-tile"):
        href = tile.get("href", "")
        m = re.search(r"/auctions/([a-z]{2})/[^/]+/(\d+)", href)
        if not m:
            continue
        auction_id = m.group(2)

        city_state = tile.select_one(".city-state")
        city, state = "", m.group(1).upper()
        if city_state:
            cs = city_state.get_text(" ", strip=True)
            if "," in cs:
                city, state = [p.strip() for p in cs.rsplit(",", 1)]

        size = tile.select_one(".unit-size")
        contents = tile.select_one(".unit-contains .text")
        bid = tile.select_one(".tile-amount")
        facility = tile.select_one(".facility-name")

        ends_at = None
        cols = tile.select(".countdown-timer-col")
        if len(cols) == 4:
            try:
                d, h, mi, s = (int(c.select_one("h2").get_text(strip=True)) for c in cols)
                ends_at = now + timedelta(days=d, hours=h, minutes=mi, seconds=s)
                ends_at = ends_at.replace(second=0, microsecond=0)
            except (AttributeError, ValueError):
                pass

        image = None
        img = tile.select_one(".auction-img")
        if img and img.get("style"):
            im = re.search(r'url\(["\']?(.*?)["\']?\)', img["style"])
            image = im.group(1) if im else None

        out.append(
            Auction(
                source="storagetreasures",
                source_id=auction_id,
                url=BASE + href if href.startswith("/") else href,
                facility=facility.get_text(" ", strip=True) if facility else "Unknown facility",
                city=city,
                state=state,
                unit_size=size.get_text(" ", strip=True).replace("Approx. Size:", "").strip() if size else None,
                contents=contents.get_text(" ", strip=True) if contents else None,
                current_bid=_money(bid.get_text() if bid else None),
                ends_at=ends_at,
                image_url=image,
            )
        )
    return out


def dismiss_cookie_banner(page) -> None:
    """Decline optional cookies on the OneTrust banner, then remove any leftover overlay."""
    for sel in ("#onetrust-reject-all-handler", "button.ot-pc-refuse-all-handler"):
        btn = page.locator(sel)
        try:
            if btn.count() and btn.first.is_visible():
                btn.first.click(timeout=5_000)
                page.wait_for_timeout(1_000)
                break
        except Exception:
            pass
    page.evaluate("document.getElementById('onetrust-consent-sdk')?.remove()")


def parse_photos(html: str) -> list[str]:
    """All gallery photos on one auction's page (largest size), in order."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for img in soup.select(".image-gallery-thumbnail-image, .image-gallery-container img"):
        src = img.get("src") or ""
        if "/data/auctions/images/" in src:
            src = re.sub(r"/(thumb|large)\.jpg$", "/giant.jpg", src)
            if src not in out:
                out.append(src)
    return out


def fetch_photos(page, url: str) -> list[str]:
    page.goto(url, wait_until="domcontentloaded", timeout=45_000)
    try:
        page.wait_for_selector(".image-gallery-thumbnail-image, .image-gallery-container img", timeout=15_000)
    except Exception:
        return []
    return parse_photos(page.content())


def _hrefs(page) -> list[str]:
    return page.eval_on_selector_all("a.auction-tile", "els => els.map(e => e.getAttribute('href'))")


def wait_for_tiles(page, more_than: int = 0, still_ms: int = 3_000, timeout_ms: int = 60_000) -> None:
    """Wait until the list has finished loading.

    The site empties the list while it loads and sometimes loads it twice, taking anywhere from
    2 to 15+ seconds, so wait for more than `more_than` tiles that then stay the same for `still_ms`.
    """
    step, waited, still, last = 500, 0, 0, None
    while waited < timeout_ms:
        now = _hrefs(page)
        still = still + step if len(now) > more_than and now == last else 0
        if still >= still_ms:
            return
        last = now
        page.wait_for_timeout(step)
        waited += step
    raise TimeoutError(f"the auction list didn't finish loading in {timeout_ms // 1000}s ({len(last or [])} tiles showing)")


def total_shown(html: str) -> int | None:
    """The site's own count ("Total Auctions: 423"), to check that we got them all."""
    m = re.search(r"Total Auctions:\s*([\d,]+)", BeautifulSoup(html, "html.parser").get_text(" "))
    return int(m.group(1).replace(",", "")) if m else None


def fetch(page, state: str = "wa", max_pages: int = 30, delay_ms: int = 3_000) -> list[Auction]:
    """`page` is a Playwright page. Walks every result page for the state."""
    page.goto(f"{BASE}/auctions/{state}", wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_selector("a.auction-tile", timeout=60_000)

    dismiss_cookie_banner(page)
    wait_for_tiles(page)
    total = total_shown(page.content())

    # Show 100 per page so the whole state takes ~15 page loads instead of ~100.
    per_page = page.locator("select:has(option[value='100'])").last
    if per_page.count():
        before = len(_hrefs(page))
        per_page.select_option("100", timeout=10_000)
        page.wait_for_timeout(delay_ms)
        # The old, shorter list can linger for a moment, so wait for a longer one if there is more to show.
        wait_for_tiles(page, more_than=before if total and total > before and before < 100 else 0)

    def go(button_id: str) -> bool:
        """Click prev/next; return False if it's disabled (no more pages)."""
        btn = page.locator(button_id)
        if not btn.count() or "disabled" in (btn.get_attribute("class") or ""):
            return False
        first = page.locator("a.auction-tile").first.get_attribute("href")
        # Click from inside the page so a lingering overlay can't swallow the click.
        btn.evaluate("el => (el.querySelector('.page-link') || el).click()")
        # Tiles briefly disappear while loading; wait until a different first tile shows.
        page.wait_for_function(
            "h => { const a = document.querySelector('a.auction-tile'); return a && a.getAttribute('href') !== h; }",
            arg=first,
            timeout=60_000,
        )
        page.wait_for_timeout(delay_ms)
        wait_for_tiles(page)
        return True

    # The site remembers the last page viewed; make sure we start from page 1.
    for _ in range(max_pages):
        if not go("#pagination-page-prev"):
            break

    seen: dict[str, Auction] = {}
    pages = 0
    try:
        for _ in range(max_pages):
            for a in parse(page.content()):
                seen.setdefault(a.source_id, a)
            pages += 1
            if not go("#pagination-page-next"):
                break
    except Exception as e:
        if not seen:
            raise
        # Keep what we already collected, but make the problem visible in the digest.
        raise PartialResults(list(seen.values()), f"stopped after page {pages}: {e}") from e
    if not seen:
        # Say what was on the page, so the log shows why nothing could be read.
        hrefs = _hrefs(page)
        raise RuntimeError(f"no listings readable: {len(hrefs)} tiles, links {hrefs[:3]}, page {page.title()!r} at {page.url}")
    # Listings close and open while we page through, so allow a small gap.
    if total and len(seen) < total * 0.9:
        raise PartialResults(list(seen.values()), f"got {len(seen)} of {total} listings")
    return list(seen.values())


class PartialResults(Exception):
    def __init__(self, auctions: list[Auction], message: str):
        super().__init__(message)
        self.auctions = auctions
