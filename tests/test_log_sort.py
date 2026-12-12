"""Buy log: clicking the item column headers only re-orders the table on screen.

Andrew lost buy-log data once (Dec 11), so this test proves that sorting never edits, saves or
sends anything: it loads log.html with a fake shared Sheet, clicks every sortable header (and the
Sort dropdown), and checks that no POST goes to the Sheet and the saved log is byte-for-byte the same.
"""
import json

import pytest

UNIT = {"id": "u1", "bought": "2026-12-09", "facility": "Test Storage", "paid": "100"}
SALES = [
    {"id": "s1", "unit": "u1", "item": "Bravo ladder", "where": "Facebook", "ask": "75", "price": "70", "status": "sold", "listed": "2026-12-01", "date": "2026-12-03"},
    {"id": "s2", "unit": "u1", "item": "Alpha drill", "where": "eBay", "ask": "40", "price": "", "status": "listed", "listed": "2026-12-05"},
    {"id": "s3", "unit": "u1", "item": "Charlie lamp", "where": "OfferUp", "ask": "", "price": "", "status": "listed", "listed": "2026-12-10"},
    {"id": "s4", "unit": "u1", "item": "Delta saw", "where": "Facebook", "ask": "120", "price": "110", "status": "sold", "listed": "2026-12-02", "date": "2026-12-08"},
]


@pytest.fixture
def page(log_page):
    return log_page([UNIT], SALES, "Bravo ladder")


def names(pg):
    return pg.eval_on_selector_all("[data-u='u1'] table tr td:first-child", "tds => tds.map(t => t.firstChild.textContent.trim())")


def saved(pg):
    return pg.evaluate("localStorage.getItem('ll_log')")


def click(pg, label):
    pg.locator("[data-u='u1'] th button.sorth", has_text=label).click()


def test_header_sorting_never_saves_or_sends(page):
    before = saved(page)
    assert json.loads(before)["sales"] == SALES

    click(page, "Item for sale")
    assert names(page) == ["Alpha drill", "Bravo ladder", "Charlie lamp", "Delta saw"]
    assert "▲" in page.locator("[data-u='u1'] th button.sorth.on").inner_text()
    click(page, "Item for sale")
    assert names(page) == ["Delta saw", "Charlie lamp", "Bravo ladder", "Alpha drill"]
    assert "▼" in page.locator("[data-u='u1'] th button.sorth.on").inner_text()

    click(page, "Asking")  # high to low, blank asking price last
    assert names(page) == ["Delta saw", "Bravo ladder", "Alpha drill", "Charlie lamp"]
    click(page, "Asking")  # low to high, blank still last
    assert names(page) == ["Alpha drill", "Bravo ladder", "Delta saw", "Charlie lamp"]

    click(page, "Net sold")  # sold items by net, unsold at the bottom
    assert names(page)[:2] == ["Delta saw", "Bravo ladder"]
    click(page, "Net sold")
    assert names(page)[:2] == ["Bravo ladder", "Delta saw"]

    click(page, "Date listed")  # newest listed first
    assert names(page) == ["Charlie lamp", "Alpha drill", "Delta saw", "Bravo ladder"]
    assert "Dec 10" in page.locator("[data-u='u1'] table tr:nth-child(2) td:nth-child(3)").inner_text()
    click(page, "Date listed")
    assert names(page) == ["Bravo ladder", "Delta saw", "Alpha drill", "Charlie lamp"]

    click(page, "Where")
    click(page, "Where")
    click(page, "days")
    click(page, "days")
    # the Sort dropdown follows the headers, and still works by itself
    assert page.locator("[data-u='u1'] select[data-f=sort]").input_value() == "days_lo"
    page.locator("[data-u='u1'] select[data-f=sort]").select_option("new")
    assert names(page)[0] == "Charlie lamp"  # newest date (listed Dec 10)

    # nothing was written: no POST to the Sheet, saved log identical, every item still there
    assert page.posts == []
    assert saved(page) == before
    assert len(names(page)) == len(SALES)
