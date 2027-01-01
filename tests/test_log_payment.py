"""Buy log: how a sold item was paid (Venmo / Cash / Other) is saved and sent to the shared Sheet."""
import json

UNIT = {"id": "u1", "bought": "2026-12-09", "facility": "Test Storage", "paid": "100"}
SALES = [
    {"id": "s1", "unit": "u1", "item": "Bravo ladder", "where": "Facebook", "ask": "75", "price": "70", "status": "sold", "listed": "2026-12-01", "date": "2026-12-03", "notes": "dent"},
    {"id": "s2", "unit": "u1", "item": "Golf clubs", "where": "OfferUp", "ask": "90", "price": "", "status": "listed", "listed": "2026-12-05"},
    {"id": "s3", "unit": "u1", "item": "Lamp", "where": "eBay", "ask": "20", "price": "15", "status": "sold", "listed": "2026-12-01", "date": "2026-12-04"},
]


def rows(pg):
    return [json.loads(p)["row"] for p in pg.posts]


def saved(pg, id):
    return next(s for s in json.loads(pg.evaluate("localStorage.getItem('ll_log')"))["sales"] if s["id"] == id)


def test_one_tap_on_a_sold_row(log_page):
    pg = log_page([UNIT], SALES, "Bravo ladder")
    assert pg.locator("table .pay").count() == 1  # only sold rows ask, and not eBay ones
    pg.fill("[data-iform] [name=item]", "half typed")
    pg.locator("table .pay input[value=Cash]").click()
    assert rows(pg) == [{**SALES[0], "payment": "Cash"}]  # every other field goes along unchanged
    assert saved(pg, "s1")["payment"] == "Cash"
    assert pg.locator("table .pay").count() == 0
    assert "Cash" in pg.locator("tr.soldrow", has_text="Bravo").inner_text()
    assert pg.input_value("[data-iform] [name=item]") == "half typed"


def test_marking_sold_and_changing_it(log_page):
    pg = log_page([UNIT], SALES, "Bravo ladder")
    pg.click("[data-sold=s2]")
    form = pg.locator("[data-iform]")
    assert not form.locator(".pay").is_visible()
    form.locator("[name=price]").fill("80")
    form.locator(".pay input[value=Cash]").click()
    form.locator(".pay input[value=Venmo]").click()  # one at a time
    assert form.locator(".pay input:checked").count() == 1
    form.locator("button[type=submit]").click()
    assert (rows(pg)[-1]["payment"], rows(pg)[-1]["status"]) == ("Venmo", "sold")

    pg.click("[data-editsale=s2]")  # editing something else keeps it
    assert form.locator(".pay input:checked").input_value() == "Venmo"
    form.locator("button[type=submit]").click()
    assert rows(pg)[-1]["payment"] == "Venmo"

    pg.click("[data-editsale=s2]")  # back to listed: no payment
    form.locator("[name=price]").fill("")
    form.locator("button[type=submit]").click()
    assert (rows(pg)[-1]["payment"], rows(pg)[-1]["status"]) == ("", "listed")
