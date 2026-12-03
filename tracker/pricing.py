"""Pricing cheat sheet: docs/pricing.html, rebuilt from the completed auctions every run.

Answers "if a unit is at $X with N hours left, what will it really sell for?" plus how
city, unit size, day, time of day, bid count and listed contents line up with final prices.
Everything is plain medians and middle-half ranges so it reads like a cheat sheet.
"""
from __future__ import annotations

import html
import re
import statistics
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
HOURS = (24, 8, 3, 1)
BANDS = ((0, 50, "Under $50"), (50, 90, "$50 – $80"), (90, 125, "$90 – $120 (about $100)"),
         (125, 200, "$130 – $190"), (200, 400, "$200 – $390"), (400, None, "$400 and up"))
SIZES = ((25, "5×5 or smaller"), (50, "5×10"), (100, "10×10"), (150, "10×15"), (200, "10×20"), (10**9, "Bigger than 10×20"))
KEYWORDS = ("tool", "compressor", "generator", "fishing", "bike", "camping", "electronic", "toy", "appliance",
            "furniture", "tv", "cloth", "mattress", "couch", "totes", "boxes")


def _money(x: float) -> str:
    return f"${x:,.0f}"


def _q(xs: list[float]) -> tuple[int, float, float, float]:
    xs = sorted(xs)
    n = len(xs)
    return n, xs[n // 4], statistics.median(xs), xs[(3 * n) // 4]


def _sqft(size: str | None) -> int | None:
    m = re.match(r"\s*(\d+)\s*[xX×]\s*(\d+)", size or "")
    return int(m[1]) * int(m[2]) if m else None


def _ends(r: dict) -> datetime:
    return datetime.fromisoformat(r["ends_at"]).astimezone(PT)


def _cell(xs: list[float], min_n: int) -> str:
    if len(xs) < min_n:
        return '<td class="na">not enough yet</td>'
    n, lo, med, hi = _q(xs)
    return f'<td><b>{_money(med)}</b><div class="rng">usually {_money(lo)}–{_money(hi)}</div><div class="n">{n} units</div></td>'


def _group_table(rows: list[dict], key, label: str, min_n: int, order=None) -> str:
    g: dict = defaultdict(list)
    for r in rows:
        k = key(r)
        if k is not None:
            g[k].append(r["final"])
    items = [(k, v) for k, v in g.items() if len(v) >= min_n]
    if order:
        items.sort(key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
    else:
        items.sort(key=lambda kv: -statistics.median(kv[1]))
    if not items:
        return '<p class="muted">Not enough finished auctions yet.</p>'
    top = max(statistics.median(v) for _, v in items) or 1
    out = [f'<table><tr><th>{html.escape(label)}</th><th class="r">Typical final</th><th class="r">Usual range</th><th class="r">Units</th></tr>']
    for k, v in items:
        n, lo, med, hi = _q(v)
        w = max(2, round(100 * med / top))
        out.append(f'<tr><td>{html.escape(str(k))}</td><td class="r"><span class="bar" style="width:{w}px"></span> <b>{_money(med)}</b></td>'
                   f'<td class="r">{_money(lo)}–{_money(hi)}</td><td class="r muted">{n}</td></tr>')
    out.append("</table>")
    return "".join(out)


def _bidcount(n):
    if n is None:
        return None
    return "1 bid (no competition)" if n <= 1 else "2–5 bids" if n <= 5 else "6–10 bids" if n <= 10 else "11–20 bids" if n <= 20 else "21+ bids (bidding war)"


def _sizeband(r):
    s = _sqft(r.get("unit_size"))
    if s is None:
        return None
    return next(label for cap, label in SIZES if s <= cap)


def build(sold: dict, radius: float, home_name: str, now: datetime) -> str:
    rows = [r for r in sold.values() if r.get("final") and r.get("ends_at")
            and (r.get("distance_mi") is None or r["distance_mi"] <= radius)]
    if len(rows) < 30:
        body = '<p>Not enough finished auctions yet. Check back in a few days.</p>'
        return PAGE.replace("{{BODY}}", body).replace("{{UPDATED}}", now.astimezone(PT).strftime("%b %-d, %-I:%M %p"))
    ends = sorted(_ends(r) for r in rows)
    days = max(1, (ends[-1] - ends[0]).days)
    finals = [r["final"] for r in rows]
    n_all, p25, med_all, p75 = _q(finals)
    one_bid = sum(1 for r in rows if (r.get("nbids") or 0) == 1) / len(rows)
    under25 = sum(1 for f in finals if f <= 25) / len(rows)

    # --- The main grid: bid band x hours left
    grid = ['<table class="grid"><tr><th>If the bid is…</th>' + "".join(f'<th>{h} hr{"s" if h > 1 else ""} left</th>' for h in HOURS) + "</tr>"]
    for lo, hi, label in BANDS:
        grid.append(f"<tr><th>{label}</th>")
        for h in HOURS:
            xs = [r["final"] for r in rows if r.get(f"bid{h}") is not None and r[f"bid{h}"] >= lo and (hi is None or r[f"bid{h}"] < hi)]
            grid.append(_cell(xs, 12))
        grid.append("</tr>")
    grid.append("</table>")

    # --- The "$100 closing today" check (bid $80-$120 about 8 hours out)
    hund = [r["final"] for r in rows if r.get("bid8") and 80 <= r["bid8"] <= 120]
    if len(hund) >= 12:
        n, lo, med, hi = _q(hund)
        p350 = sum(1 for f in hund if f >= 350) / n
        p200 = sum(1 for f in hund if f >= 200) / n
        under150 = sum(1 for f in hund if f < 150) / n
        myth = (f"<p>We looked at the <b>{n}</b> units sitting at $80–$120 about 8 hours before closing. "
                f"Half finished at <b>{_money(med)} or less</b>, and the middle half landed between {_money(lo)} and {_money(hi)}.</p>"
                f"<ul><li><b>{p350:.0%}</b> reached $350 or more (about 1 in {max(1, round(1 / p350)) if p350 else '∞'})</li>"
                f"<li><b>{p200:.0%}</b> reached $200 or more</li>"
                f"<li><b>{under150:.0%}</b> finished under $150</li></ul>"
                f"<p class=\"take\">So $350–$400 is what the <b>hot</b> ones do, not the typical one. "
                f"Plan on roughly <b>{_money(med)}</b>, and treat anything with real competition (lots of bidders, good photos, tools) as a $300+ unit.</p>")
    else:
        myth = '<p class="muted">Not enough units at that price yet.</p>'

    # --- Last hour
    moved = [r for r in rows if r.get("bid1") is not None]
    big = [(r["final"] - r["bid1"]) / r["final"] for r in moved if r["final"] >= 100]
    last_hr = ""
    if len(moved) >= 30 and len(big) >= 12:
        share_moved = sum(1 for r in moved if r["final"] > r["bid1"]) / len(moved)
        last_hr = (f"<p><b>{share_moved:.0%}</b> of auctions get at least one new bid in the final hour. "
                   f"For units that end at $100 or more, the typical one adds <b>{statistics.median(big):.0%}</b> of its final price in that last hour. "
                   f"The price you see at lunch is not the price.</p>")

    sec = []
    sec.append(("The quick rule", f'<p class="muted">Find the current bid on the left and how long is left across the top. '
               f'The big number is the typical final price (half sold for more, half for less). "Usually" is the middle half of sales.</p>{"".join(grid)}{_example(rows)}'))
    sec.append(('Gut check: does a $100 unit closing today go for $350–$400?', myth))
    if last_hr:
        sec.append(("Most of the action is in the last hour", last_hr))
    sec.append(("By city", '<p class="muted">Eastside units (Bellevue, Kirkland) go for far more. South Sound and Kitsap are cheaper. Cities with fewer than 15 sales are left out.</p>'
                + _group_table(rows, lambda r: r.get("city"), "City", 15)))
    sec.append(("By unit size", '<p class="muted">Size barely predicts price. What is inside (and how good the photos are) matters more.</p>'
                + _group_table(rows, _sizeband, "Unit size", 10, [s[1] for s in SIZES])))
    sec.append(("By number of bids", '<p class="muted">You only see this once it is over, but it shows what competition does. '
                f'<b>{one_bid:.0%}</b> of units sold on a single bid, usually the $10 opener: nobody else showed up.</p>'
                + _group_table(rows, lambda r: _bidcount(r.get("nbids")), "Bids", 10,
                               ["1 bid (no competition)", "2–5 bids", "6–10 bids", "11–20 bids", "21+ bids (bidding war)"])))
    sec.append(("By what the listing mentions", '<p class="muted">Words in the facility\'s contents list. A unit can count under several words. '
                'Tools and outdoor gear pull the highest prices; furniture, clothes and mattresses the lowest.</p>' + _keyword_table(rows)))
    caveat_day = "" if days >= 42 else f" Only {days} days of data so far (including Thanksgiving week), so treat days of the week as a hint, not a rule."
    sec.append(("By day of the week", f'<p class="muted">Day the auction closes (Pacific time).{caveat_day}</p>'
                + _group_table(rows, lambda r: _ends(r).strftime("%A"), "Day", 10,
                               ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])))
    sec.append(("By closing time", '<p class="muted">Hour the auction closes (Pacific time).</p>'
                + _group_table(rows, lambda r: _hour(_ends(r).hour), "Closes", 10, list(HOUR_ORDER))))

    stats = (f'<div class="stats"><div><b>{n_all:,}</b><span>finished auctions within {radius:g} mi of {html.escape(home_name)}</span></div>'
             f'<div><b>{_money(med_all)}</b><span>typical final price (most {_money(p25)}–{_money(p75)})</span></div>'
             f'<div><b>{under25:.0%}</b><span>sold for $25 or less</span></div>'
             f'<div><b>{days}</b><span>days of history ({ends[0].strftime("%b %-d")} – {ends[-1].strftime("%b %-d")})</span></div></div>')
    notes = ('<p class="muted small">How this works: the tracker checks every auction hourly from 6 AM to 10 PM and records the high bid about 24, 8, 3 and 1 hours '
             'before it closes, then reads the final price off the auction page afterward. Almost all of these are StorageTreasures sales. '
             'Prices are the winning bid only; buyer fees, tax and cleanup deposits are extra. This page rebuilds itself every hour as new auctions finish.</p>')
    body = stats + "".join(f'<section><h2>{t}</h2>{b}</section>' for t, b in sec) + notes
    return PAGE.replace("{{BODY}}", body).replace("{{UPDATED}}", now.astimezone(PT).strftime("%b %-d, %-I:%M %p"))


def _example(rows: list[dict]) -> str:
    """A worked example using the $50-$80 row, 3 hours left, with live numbers."""
    xs = [r["final"] for r in rows if r.get("bid3") is not None and 50 <= r["bid3"] < 90]
    if len(xs) < 12:
        return ""
    n, lo, med, hi = _q(xs)
    shaky = ("That's plenty of sales, so this one is solid." if n >= 30 else
             "That's under 30 sales, so treat it as a rough guide.")
    return (f'<div class="example"><h3>How to read it: an example</h3>'
            f'<p>A unit is at <b>$60</b> with <b>3 hours left</b>. Go to the <b>$50 – $80</b> row and the <b>3 hrs left</b> column.</p><ul>'
            f'<li><b>{_money(med)}</b> (the big green number) is the typical final price. Half of these units sold for more, half for less.</li>'
            f'<li><b>Usually {_money(lo)}–{_money(hi)}</b> is the middle half of sales. About 1 in 4 finished below {_money(lo)}, '
            f'and about 1 in 4 went above {_money(hi)}.</li>'
            f'<li><b>{n} units</b> is how many past sales this is based on. {shaky} Cells with fewer than about 30 units are shaky.</li></ul>'
            f'<p class="take"><b>How to use it:</b> budget around {_money(med)}. Treat {_money(hi)} (the top of the range) as your walk-away price, '
            f'unless the photos show something worth more.</p></div>')


HOUR_ORDER = ("Morning (before noon)", "Midday (noon–3 PM)", "Afternoon (3–6 PM)", "7 PM", "8 PM", "9 PM or later")


def _hour(h: int) -> str:
    return (HOUR_ORDER[0] if h < 12 else HOUR_ORDER[1] if h < 15 else HOUR_ORDER[2] if h < 19
            else HOUR_ORDER[3] if h == 19 else HOUR_ORDER[4] if h == 20 else HOUR_ORDER[5])


def _keyword_table(rows: list[dict]) -> str:
    fake = []
    for r in rows:
        txt = (r.get("contents") or "").lower()
        for k in KEYWORDS:
            if re.search(r"\b" + re.escape(k), txt):
                fake.append({"final": r["final"], "kw": "“" + k + "”"})
    return _group_table(fake, lambda r: r["kw"], "Mentions", 10)


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pricing Cheat Sheet · Line &amp; Locker</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#1F3A2E">
<style>
:root{--bg:#f5f1e8;--card:#fffdf8;--ink:#1f2a24;--muted:#6b6a5e;--line:#e4dccb;--brand:#1F3A2E;--brand-ink:#f5f1e8;--accent:#2d6a4f;--amber:#D4943A;--take:#eef5ef}
@media (prefers-color-scheme:dark){:root{--bg:#111714;--card:#18201c;--ink:#e9e4d8;--muted:#a3a08f;--line:#2c3630;--brand:#14261d;--brand-ink:#f0e8d6;--accent:#6fbf8f;--amber:#e0a552;--take:#1d2b23}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif}
.topbar{background:var(--brand);color:var(--brand-ink)}
header{padding:12px 16px;max-width:1000px;margin:0 auto;display:flex;align-items:center;gap:12px}
header img{width:44px;height:44px;border-radius:10px}
header a{color:inherit;text-decoration:none}
h1{font:700 24px/1.1 Georgia,"Times New Roman",serif;letter-spacing:.5px;margin:0}
.tagline{font-size:11px;letter-spacing:2.5px;text-transform:uppercase;color:var(--amber)}
.back{margin-left:auto;font-size:14px;color:var(--brand-ink);border:1px solid rgba(255,255,255,.3);border-radius:7px;padding:6px 10px}
main{max-width:1000px;margin:0 auto;padding:12px 16px 40px}
.muted{color:var(--muted)} .small{font-size:12px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:14px 0;overflow-x:auto}
h2{font:700 19px/1.2 Georgia,serif;margin:0 0 6px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-top:8px}
.stats div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}
.stats b{display:block;font-size:24px;color:var(--accent)} .stats span{font-size:13px;color:var(--muted)}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600}
tr:last-child td,tr:last-child th{border-bottom:0}
.r{text-align:right;white-space:nowrap}
.grid td{text-align:center;min-width:110px} .grid th{white-space:nowrap} .grid tr>th:first-child{color:var(--ink);font-size:14px}
.grid b{font-size:17px;color:var(--accent)}
.rng{font-size:12px;color:var(--muted)} .n{font-size:11px;color:var(--muted);opacity:.8}
.na{color:var(--muted);font-size:12px}
.bar{display:inline-block;height:9px;border-radius:5px;background:var(--amber);vertical-align:middle;opacity:.8}
.take{background:var(--take);border-left:4px solid var(--accent);padding:10px 12px;border-radius:6px}
ul{margin:6px 0 10px;padding-left:20px}
.example{margin-top:14px;border-top:1px solid var(--line);padding-top:12px}
h3{font:700 16px/1.2 Georgia,serif;margin:0 0 6px}
</style>
</head>
<body>
<div class="topbar"><header>
  <a href="./"><img src="favicon.svg" alt=""></a>
  <div><h1>PRICING CHEAT SHEET</h1><div class="tagline">What units really sell for · updated {{UPDATED}}</div></div>
  <a class="back" href="./">← Auctions</a>
  <a class="back" style="margin-left:0" href="log.html">📒 Buy log</a>
</header></div>
<main>
{{BODY}}
</main>
</body>
</html>
"""
