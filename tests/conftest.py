"""Shared helper: open the buy log page in a headless browser against a fake shared Google Sheet."""
import os
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parent.parent / "tracker" / "assets" / "log.html"
SITE, SCRIPT = "https://site.test/", "https://script.test/exec"


@pytest.fixture
def log_page():
    """log_page(units, sales) -> a Playwright page with the log loaded; page.posts lists every POST body sent."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(executable_path=os.environ.get("PW_CHROMIUM") or None)
        except Exception as e:  # no browser installed on this machine
            pytest.skip(f"chromium not available: {e}")

        def open_log(units, sales, wait_for):
            pg = browser.new_page()
            pg.posts = []

            def handle(route, request):
                url = request.url
                if request.method == "POST":
                    pg.posts.append(request.post_data)
                    return route.fulfill(json={"ok": True})
                if url.startswith(SITE + "log.html"):
                    return route.fulfill(body=PAGE.read_text(), content_type="text/html")
                if url.startswith(SITE + "auctions.json"):
                    return route.fulfill(json={"notes_url": SCRIPT})
                if url.startswith(SCRIPT):
                    return route.fulfill(json={"ok": True, "v": 2, "units": units, "sales": sales})
                return route.fulfill(status=404, body="")

            pg.route("**/*", handle)
            pg.add_init_script("localStorage.setItem('ll_team', JSON.stringify('code')); localStorage.setItem('ll_name', JSON.stringify('Gimp'));")
            pg.goto(SITE + "log.html")
            pg.wait_for_selector(f"text={wait_for}")
            return pg

        yield open_log
        browser.close()
