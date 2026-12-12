"""Buy log: one item listed on several sites shows as one item with a line per site.

Grouping is display only. These tests prove existing rows are never rewritten or merged: viewing,
sorting and opening the "+ site" form send nothing, and adding another site creates ONE new row
while every existing row stays exactly as it was.
"""
import json

import pytest

UNIT = {"id": "u1", "bought": "2026-12-09", "facility": "Test Storage", "paid": "100"}
SALES = [
    {"id": "b1", "unit": "u1", "item": "Cast Iron Bunny - Hooks", "where": "eBay", "link": "https://www.ebay.com/itm/1", "ask": "9.97", "price": "", "status": "listed", "listed": "2026-12-11", "date": "", "notes": ""},
    {"id": "b2", "unit": "u1", "item": "cast iron bunny -  hooks ", "where": "Facebook", "link": "", "ask": "15", "price": "", "status": "listed", "listed": "2026-12-11", "date": "", "notes": ""},
    {"id": "l1", "unit": "u1", "item": "Libbys Box", "where": "eBay", "link": "", "ask": "29.89", "price": "25", "status": "sold", "listed": "2026-12-11", "date": "2026-12-12", "notes": ""},
    {"id": "l2", "unit": "u1", "item": "Libbys Box", "where": "Facebook", "link": "", "ask": "30", "price": "", "status": "listed", "listed": "2026-12-11", "date": "", "notes": ""},
    {"id": "x1", "unit": "u1", "item": "Wood crate", "where": "eBay", "link": "", "ask": "20", "price": "", "status": "listed", "listed": "2026-12-10", "date": "", "notes": ""},
    {"id": "x2", "unit": "u1", "item": "Wood crate", "where": "eBay", "link": "", "ask": "22", "price": "", "status": "listed", "listed": "2026-12-10", "date": "", "notes": ""},
]
ROWS = "[data-u='u1'] table tr:not(:first-child)"


@pytest.fixture
def page(log_page):
    return log_page([UNIT], SALES, "Libbys Box")


def saved_sales(pg):
    return json.loads(pg.evaluate("localStorage.getItem('ll_log')"))["sales"]


def rows(pg):
    """[(title cell text, where cell text, status cell text)] in display order."""
    return pg.eval_on_selector_all(ROWS, "trs => trs.map(tr => [0, 1, 4].map(i => tr.children[i].innerText.trim()))")


def test_cross_listed_items_group_without_changing_rows(page):
    r = rows(page)
    titles = [t.split("\n")[0] for t, _, _ in r]
    # the bunny title shows once, with its second site on a line underneath
    assert titles.count("Cast Iron Bunny - Hooks") + titles.count("cast iron bunny -  hooks") == 1
    i = next(n for n, t in enumerate(titles) if t.lower().startswith("cast iron bunny"))
    assert "listed on 2 sites" in r[i][0] and titles[i + 1] == ""  # second site: no title, no arrow
    # Libbys Box sold on eBay, so the Facebook line says to take it down (and is NOT changed to sold)
    down = [x for x in r if "TAKE DOWN" in x[2]]
    assert len(down) == 1 and down[0][1].startswith("Facebook") and "SOLD ON EBAY" in down[0][2]
    assert "1 to take down" in page.locator("[data-u='u1'] h3.ih").inner_text()
    # two identical titles on the SAME site are two items, not one
    assert titles.count("Wood crate") == 2

    # sorting keeps each item's sites together
    for label in ["Asking", "Asking", "Item for sale", "Date listed", "Net sold"]:
        page.locator("[data-u='u1'] th button.sorth", has_text=label).click()
        subs = page.eval_on_selector_all(ROWS, "trs => trs.map(tr => tr.classList.contains('gsub'))")
        t = [x[0].split("\n")[0] for x in rows(page)]
        for n, sub in enumerate(subs):  # every site line sits right under its item's titled line
            if sub:
                assert t[n] == "" and t[n - 1].lower().startswith(("cast iron bunny", "libbys box"))

    # opening "+ site" and cancelling writes nothing
    page.locator("[data-alsolist='b1']").click()
    assert page.locator("[data-iform='u1'] [name=item]").input_value() == "Cast Iron Bunny - Hooks"
    page.locator("[data-iform='u1'] [data-icancel]").click()

    assert page.posts == []
    assert saved_sales(page) == SALES


def test_adding_another_site_adds_one_new_row_and_keeps_the_rest(page):
    page.locator("[data-alsolist='b1']").click()
    form = page.locator("[data-iform='u1']")
    form.locator("[name=where]").select_option("OfferUp")
    form.locator("[name=ask]").fill("12")
    form.locator("button[type=submit]").click()

    assert len(page.posts) == 1
    body = json.loads(page.posts[0])
    assert body["action"] == "logsave" and body["sheet"] == "Sales"
    new = body["row"]
    assert new["id"] not in {s["id"] for s in SALES}
    assert new["item"] == "Cast Iron Bunny - Hooks" and new["where"] == "OfferUp" and new["status"] == "listed"

    after = saved_sales(page)
    assert after[:len(SALES)] == SALES and len(after) == len(SALES) + 1  # every old row untouched
    assert "listed on 3 sites" in page.locator(ROWS, has_text="Cast Iron Bunny").inner_text()
