"""Build the interactive website in docs/: index.html + auctions.json + places.json.

The page is static (works on GitHub Pages). All sorting, searching, filtering and
radius math happens in the browser on the JSON data written here.
"""
from __future__ import annotations

import dataclasses
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .geo import places, zip_latlon
from .sold import multipliers
from . import pricing
from .models import Auction
from .vision import for_site


def _row(a: Auction, new_keys: set[str], scans: dict | None = None) -> dict:
    """new_keys: auctions to badge as NEW (first seen in the last 24 hours)."""
    img = a.image_url
    large = img.replace("/thumb.jpg", "/large.jpg") if img else None
    return {
        "id": a.key,
        "src": a.source,
        "url": a.url,
        "fac": a.facility,
        "city": a.city,
        "zip": a.zip_code,
        "addr": a.address,
        "size": a.unit_size,
        "txt": a.contents,
        "bid": a.current_bid,
        "end": a.ends_at.isoformat() if a.ends_at else None,
        "img": img,
        "big": large,
        "pics": [p for p in a.photos if p.startswith("http")] if len([p for p in a.photos if p.startswith("http")]) > 1 else [],
        "lat": a.lat,
        "lon": a.lon,
        "tags": a.tags,
        "new": a.key in new_keys,
        "seen": a.first_seen,
        "ai": for_site((scans or {}).get(a.key)),
    }


def build(out_dir: Path, auctions: list[Auction], new: list[Auction], cfg: dict,
          errors: list[str], now: datetime | None = None, watched: list[dict] | None = None,
          sold: dict | None = None, scans: dict | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    out_dir.mkdir(parents=True, exist_ok=True)
    new_keys = {a.key for a in new}
    home = zip_latlon(cfg["home_zip"])
    data = {
        "updated": now.isoformat(timespec="minutes"),
        "home": {"name": cfg.get("home_name", cfg["home_zip"]), "lat": home[0], "lon": home[1]},
        "radius": cfg["radius_miles"],
        "max_radius": cfg.get("site_max_radius", 150),
        "keywords": cfg.get("keywords", []),
        "notes_url": cfg.get("notes_url", ""),
        "errors": errors,
        "watched": watched or [],
        "est": multipliers(sold or {}),
        "costs": {"premium": 0.15, "tax": 0.1035, "keep": 0.75, **cfg.get("costs", {})},
        "auctions": [_row(a, new_keys, scans) for a in auctions if a.lat is not None],
    }
    (out_dir / "auctions.json").write_text(json.dumps(data, separators=(",", ":")))
    fields = {f.name for f in dataclasses.fields(Auction)}
    sold_rows = []
    for rec in (sold or {}).values():
        if rec.get("lat") is None or not (rec.get("final") is not None or rec.get("canceled")):
            continue
        r = _row(Auction.from_dict({k: v for k, v in rec.items() if k in fields}), set(), scans)
        r.update(b24=rec.get("bid24"), b8=rec.get("bid8"), b3=rec.get("bid3"), b1=rec.get("bid1"))
        r.update(sold=rec.get("final"), nbids=rec.get("nbids"), canceled=bool(rec.get("canceled")), done=True, new=False)
        sold_rows.append(r)
    (out_dir / "sold.json").write_text(json.dumps({"updated": now.isoformat(timespec="minutes"), "auctions": sold_rows},
                                                  separators=(",", ":")))
    (out_dir / "places.json").write_text(json.dumps(places("WA"), separators=(",", ":")))
    (out_dir / "index.html").write_text(PAGE)
    (out_dir / "pricing.html").write_text(pricing.build(sold or {}, cfg["radius_miles"], cfg.get("home_name", cfg["home_zip"]), now))
    (out_dir / ".nojekyll").write_text("")
    for f in (Path(__file__).parent / "assets").iterdir():
        shutil.copy(f, out_dir / f.name)


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Chimp Lockers</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<meta name="theme-color" content="#1F3A2E">
<style>
/* ===== THEME: change the site's colors here ===== */
:root{--bg:#f5f1e8;--card:#fffdf8;--ink:#1f2a24;--muted:#6b6a5e;--line:#e4dccb;--brand:#1F3A2E;--brand-ink:#f5f1e8;--accent:#2d6a4f;--accent-ink:#fff;--amber:#D4943A;--new:#2d6a4f;--tag:#f3e6cf;--tag-ink:#7a5420;--warn:#fff3cd;--warn-ink:#6b4e00;--closing:rgba(220,53,69,.12)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#111714;--card:#18201c;--ink:#e9e4d8;--muted:#a3a08f;--line:#2c3630;--brand:#14261d;--brand-ink:#f0e8d6;--accent:#6fbf8f;--accent-ink:#0f1a14;--amber:#e0a552;--new:#3f9f6a;--tag:#3a2f1c;--tag-ink:#f0c88a;--warn:#3a2f10;--warn-ink:#f5d67a;--closing:rgba(248,81,73,.16)}}
/* ================================================= */
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif}
.topbar{background:var(--brand);color:var(--brand-ink)}
header{padding:12px 16px;max-width:1300px;margin:0 auto;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header img{width:44px;height:44px;border-radius:10px;flex:none}
.cheat{margin-left:auto;margin-right:0;color:var(--brand-ink);text-decoration:none;border:1px solid rgba(255,255,255,.3);border-radius:7px;padding:6px 10px;font-size:14px;white-space:nowrap}
.cheat:hover{border-color:var(--amber);color:var(--amber)}
h1{font:700 24px/1.1 Georgia,"Times New Roman",serif;letter-spacing:.5px;margin:0}
.tagline{font-size:11px;letter-spacing:2.5px;text-transform:uppercase;color:var(--amber)}
.sub{color:var(--muted);font-size:13px}
#sub{margin:10px 2px 0}
main{max-width:1300px;margin:0 auto;padding:8px 16px 40px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;margin-bottom:12px}
.row{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end}
label{font-size:12px;color:var(--muted);display:flex;flex-direction:column;gap:3px}
input,select,button{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:7px;padding:7px 9px}
input[type=checkbox]{padding:0}
#q{flex:1 1 320px;min-width:0}
#q input{width:100%}
.chk{flex-direction:row;align-items:center;gap:6px;font-size:14px;color:var(--ink)}
button{cursor:pointer}
button.primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chip{border:1px solid var(--line);background:var(--bg);border-radius:999px;padding:3px 10px;font-size:13px;cursor:pointer;user-select:none}
.chip.on{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.help{font-size:12px;color:var(--muted);margin-top:6px}
.summary{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin:4px 2px 8px;color:var(--muted);font-size:13px}
.warn{background:var(--warn);color:var(--warn-ink);border-radius:8px;padding:8px 12px;margin-bottom:12px;font-size:13px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th{position:sticky;top:0;background:var(--card);text-align:left;font-size:12px;color:var(--muted);font-weight:600;padding:9px 8px;border-bottom:1px solid var(--line);cursor:pointer;white-space:nowrap;user-select:none}
th.nosort{cursor:default}
th .arr{opacity:.35}
th.sorted .arr{opacity:1;color:var(--accent)}
td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
tr:last-child td{border-bottom:0}
tr.closing td{background:var(--closing)}
tr.closing .when .meta{color:#c0392b;font-weight:700}
.fresh{display:flex;align-items:center;gap:8px}
#refresh{padding:5px 10px;font-size:13px}
#refresh.spin{opacity:.6;pointer-events:none}
td.num{text-align:right;white-space:nowrap}
td.when{white-space:nowrap}
.thumb{width:84px;height:64px;object-fit:cover;border-radius:6px;display:block;cursor:zoom-in;background:var(--line)}
.nophoto{width:84px;height:64px;border-radius:6px;display:flex;align-items:center;justify-content:center;font-size:11px;color:var(--muted);background:var(--bg);border:1px dashed var(--line);text-align:center}
td.fac{max-width:240px}
.fac a{color:var(--accent);font-weight:600;font-size:14px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-decoration:underline;text-decoration-color:color-mix(in srgb,var(--accent) 35%,transparent);text-underline-offset:3px}
.fac a:hover,.when a:hover{text-decoration-color:currentColor}
.fac a::after,.when a::after{content:" ↗";font-size:11px;opacity:.7}
.when a{color:inherit;text-decoration:underline;text-decoration-color:color-mix(in srgb,currentColor 30%,transparent);text-underline-offset:3px}
.meta{color:var(--muted);font-size:12px}
.badge{display:inline-block;border-radius:4px;padding:0 5px;font-size:11px;font-weight:700;margin-right:4px;vertical-align:1px}
.badge.new{background:var(--new);color:#fff}
.badge.tag{background:var(--tag);color:var(--tag-ink);font-weight:600}
.badge.aib{background:var(--amber);color:#1f1a10}
.badge.aib.over{background:none;color:var(--muted);border:1px solid var(--line)}
.ai .pc{margin-top:3px;font-size:12.5px}
.ai .pc b.ok{color:var(--accent)}
.ai .pc b.no{color:#c0392b}
.ai{margin:6px 0 2px;border-left:4px solid var(--amber);background:color-mix(in srgb,var(--amber) 12%,transparent);border-radius:0 6px 6px 0;padding:5px 9px;font-size:13px}
.ai.maybe{border-left-color:color-mix(in srgb,var(--amber) 55%,var(--line));background:color-mix(in srgb,var(--amber) 6%,transparent)}
.ai ul{margin:3px 0 0;padding-left:18px}
.ai li{margin:1px 0}
.ai .why{color:var(--muted)}
.ai .c{color:var(--muted);font-style:italic;margin-top:2px}
.ai.skip{border:0;background:none;padding:0;margin:4px 0 0;font-size:12px;color:var(--muted)}
.phl{background:none;border:0;padding:0;color:var(--accent);text-decoration:underline;font-size:12px;cursor:pointer;white-space:nowrap}
.star{background:none;border:0;padding:0 2px;font-size:22px;line-height:1;color:var(--muted);cursor:pointer;vertical-align:-3px}
.star.on{color:#FFC800;text-shadow:0 0 1px #8a6a00,0 0 6px rgba(255,200,0,.6)}
.star:hover{color:#FFC800}
.ph .star{display:block;margin:4px auto 0}
.note{margin-top:8px;background:#fff8d6;color:#2b2410;border:2px solid #FFC800;border-left-width:6px;border-radius:6px;padding:6px 10px;font-size:13px;white-space:pre-wrap;cursor:text}
.note::before{content:"📝 MY NOTES";display:block;font-size:10px;font-weight:800;letter-spacing:.08em;color:#8a6a00;margin-bottom:2px}
.note .who{color:#8a6a00;font-size:11px;display:block;margin-top:3px}
.est{color:var(--accent);font-weight:600;white-space:nowrap;cursor:help}
.send{background:none;border:0;padding:0;margin:4px 0 0 10px;color:var(--accent);font-size:12px;cursor:pointer}
.addnote{background:none;border:0;padding:0;margin-top:4px;color:var(--accent);font-size:12px;cursor:pointer}
.noteedit textarea{width:100%;min-height:60px;font:inherit;font-size:13px;margin-top:6px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:6px}
.noteedit .btns{display:flex;gap:6px;margin-top:4px}
.noteedit button{padding:4px 10px;font-size:12px}
tr.ended td{opacity:.6}
tr.skipped td{opacity:.45}
.skip{display:block;margin:10px 0 0 auto;white-space:nowrap;background:none;border:1px solid var(--line);border-radius:5px;color:var(--muted);font-size:11px;padding:1px 6px;cursor:pointer}
.skip:hover{color:#d1242f;border-color:#d1242f}
.skip.on{background:#d1242f;color:#fff;border-color:#d1242f}
#toast{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:#222;color:#fff;border-radius:8px;padding:8px 14px;font-size:14px;display:none;z-index:20}
#toast button{background:none;border:0;color:#FFC800;font-weight:700;margin-left:10px;cursor:pointer}
#teambar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:13px;color:var(--muted)}
#teambar input{padding:4px 8px;font-size:13px;width:110px}
.soon{color:#d1242f;font-weight:600}
mark{background:#ffe08a;color:#000;border-radius:2px}
.more{text-align:center;margin:14px}
#lb{position:fixed;inset:0;background:rgba(0,0,0,.85);display:none;align-items:center;justify-content:center;flex-direction:column;z-index:10;padding:16px}
#lb.open{display:flex}
#lb .zoom{max-width:100%;max-height:78vh;border-radius:8px;overflow:hidden;cursor:zoom-in;touch-action:none}
#lb .zoom.on{cursor:grab}#lb .zoom.drag{cursor:grabbing}
#lb img{display:block;max-width:100%;max-height:78vh;transform-origin:0 0;user-select:none;-webkit-user-drag:none}
#lb .zhint{color:#aaa;font-size:12px;margin-top:2px}
#lb .cap{color:#fff;margin-top:10px;text-align:center;max-width:800px}
#lb a{color:#9cc2ff}
#lb .x{position:absolute;top:10px;right:14px;color:#fff;font-size:30px;background:none;border:0}
#lb .nav{position:absolute;top:40%;background:rgba(0,0,0,.5);color:#fff;border:0;border-radius:50%;width:52px;height:52px;font-size:30px;line-height:1;cursor:pointer}
#lb .nav:hover{background:rgba(0,0,0,.8)}
#lb .prev{left:12px}#lb .next{right:12px}
#lb .num{color:#ddd;font-size:13px;margin-top:6px}
.pics{position:absolute;margin:-22px 0 0 4px;background:rgba(0,0,0,.65);color:#fff;font-size:11px;border-radius:4px;padding:0 4px;pointer-events:none}
@media (max-width:760px){
  table,thead,tbody,tr,td{display:block}
  thead{display:none}
  table{border:0;background:none}
  tr{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px;display:grid;grid-template-columns:96px 1fr;gap:0 10px;padding:10px}
  td{border:0;padding:2px 0}
  td.ph{grid-row:span 5}
  td.num,td.when{text-align:left}
  td[data-l]::before{content:attr(data-l)": ";color:var(--muted);font-size:12px}
  #sortm{display:flex}
}
#sortm{display:none}
#ftoggle{display:none;margin-top:10px;width:100%}
td.sz{white-space:nowrap}
@media (max-width:760px){#ftoggle{display:block}#filters{display:none}#filters.open{display:block}}
</style>
</head>
<body>
<div class="topbar"><header>
  <img src="favicon.svg" alt="">
  <div><h1>CHIMP LOCKERS</h1><div class="tagline">Storage Auction Finder</div></div>
  <a class="cheat" href="pricing.html" title="What units really sell for">$ Pricing cheat sheet</a>
  <a class="cheat" style="margin-left:0" href="log.html" title="What we paid and what it made">📒 Buy log</a>
</header></div>
<main>
  <div class="sub" id="sub">Loading…</div>
  <div id="warn"></div>
  <div class="panel">
    <div class="row">
      <label id="q">Search
        <input id="search" type="search" placeholder='e.g.  tools compressor   "flat screen"   -clothes   bike OR kayak' autocomplete="off">
      </label>
      <label>Near
        <input id="center" list="places" placeholder="City or ZIP" style="width:190px">
        <datalist id="places"></datalist>
      </label>
      <label>Within
        <select id="radius"></select>
      </label>
    </div>
    <button id="ftoggle" type="button">Filters ▾</button>
    <div id="filters">
    <div class="help">Search matches all words. Use "quotes" for an exact phrase, -word to exclude, and OR between alternatives. It looks at contents, facility, city and size.</div>
    <div class="row" style="margin-top:10px">
      <label>Show
        <select id="mode"><option value="">Open auctions</option><option value="done">Completed (final prices)</option></select>
      </label>
      <label>Ends within
        <select id="ends"><option value="">Any time</option><option value="6">6 hours</option><option value="24">24 hours</option><option value="48">48 hours</option><option value="168">7 days</option></select>
      </label>
      <label>Unit size
        <select id="size"><option value="">Any size</option><option value="s">Small (up to 5×10)</option><option value="m">Medium (to 10×15)</option><option value="l">Large (10×20 and up)</option></select>
      </label>
      <label>Max bid ($)
        <input id="maxbid" type="number" min="0" step="10" placeholder="No limit" style="width:110px">
      </label>
      <label>Site
        <select id="src"><option value="">All sites</option><option value="storagetreasures">StorageTreasures</option><option value="bid13">Bid13</option></select>
      </label>
      <label class="chk"><input type="checkbox" id="newonly"> New (last 24 hrs)</label>
      <label class="chk"><input type="checkbox" id="photoonly"> Has photo</label>
      <label class="chk" title="Listings where the photo check spotted something worth a closer look"><input type="checkbox" id="aionly"> 👀 Worth a look</label>
      <label class="chk"><input type="checkbox" id="watchonly"> <span style="color:#FFC800">★</span> Watching</label>
      <label class="chk"><input type="checkbox" id="showskip"> Show skipped</label>
      <button id="reset">Reset</button>
    </div>
    <div class="chips" id="chips"></div>
    </div>
  </div>

  <div class="summary">
    <span id="count"></span>
    <span id="teambar"></span>
    <span class="fresh"><span id="asof"></span> <button id="refresh" type="button" title="Load the latest bids">↻ Refresh bids</button></span>
    <label class="chk" id="sortm">Sort
      <select id="sortsel">
        <option value="end:1">Ending soonest</option><option value="dist:1">Closest</option>
        <option value="bid:1">Lowest bid</option><option value="bid:-1">Highest bid</option>
        <option value="sqft:-1">Largest unit</option><option value="new:-1">Newest first</option><option value="watch:-1">Watching first</option><option value="ai:-1">👀 Worth a look first</option>
      </select>
    </label>
  </div>

  <table>
    <thead><tr>
      <th class="nosort">Photo</th>
      <th data-k="end">Ends <span class="arr">▲</span></th>
      <th data-k="dist">Distance <span class="arr">▲</span></th>
      <th data-k="fac">Facility <span class="arr">▲</span></th>
      <th data-k="sqft">Size <span class="arr">▲</span></th>
      <th data-k="txt">Contents <span class="arr">▲</span></th>
      <th data-k="bid">Bid <span class="arr">▲</span></th>
    </tr></thead>
    <tbody id="rows"></tbody>
  </table>
  <div class="more"><button id="more" class="primary" hidden>Show more</button></div>
  <p class="sub">Distances are straight-line, from the facility's ZIP (Bid13) or city center (StorageTreasures). Always confirm details on the auction page before bidding.</p>
</main>

<div id="toast"></div>
<div id="lb" role="dialog" aria-modal="true">
  <button class="x" aria-label="Close">×</button>
  <button class="nav prev" aria-label="Previous photo">‹</button>
  <div class="zoom"><img alt="" draggable="false"></div>
  <button class="nav next" aria-label="Next photo">›</button>
  <div class="num"></div>
  <div class="zhint">Scroll or pinch to zoom · drag to look around · double-click to reset</div>
  <div class="cap"></div>
</div>

<script>
(() => {
const $ = id => document.getElementById(id);
const SITE = {storagetreasures: "StorageTreasures", bid13: "Bid13"};
const PAGE = 100;
let D, PLACES = [], center = null, sortKey = "end", sortDir = 1, shown = PAGE, tags = new Set();

function miles(a, b, c, d) {
  const r = 3958.8, t = Math.PI / 180;
  const x = Math.sin((c - a) * t / 2) ** 2 + Math.cos(a * t) * Math.cos(c * t) * Math.sin((d - b) * t / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(x));
}
function sqft(s) {
  const m = /(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)/i.exec(s || "");
  return m ? +m[1] * +m[2] : null;
}
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

// Search: words are ANDed, "phrases" exact, -word excludes, a OR b alternatives.
function parseQuery(q) {
  const toks = [];
  const re = /(-?)"([^"]+)"|(\S+)/g; let m;
  while ((m = re.exec(q))) toks.push(m[3] !== undefined ? {neg: m[3].startsWith("-") && m[3].length > 1, t: m[3].replace(/^-/, "")} : {neg: !!m[1], t: m[2]});
  const groups = []; // each group is OR of terms; all groups must match
  for (let i = 0; i < toks.length; i++) {
    const tk = toks[i];
    if (tk.t.toUpperCase() === "OR" && !tk.neg) continue;
    if (i > 0 && toks[i - 1].t.toUpperCase() === "OR" && groups.length && !tk.neg) groups[groups.length - 1].terms.push(tk.t.toLowerCase());
    else groups.push({neg: tk.neg, terms: [tk.t.toLowerCase()]});
  }
  return groups;
}
function matches(groups, text) {
  return groups.every(g => { const hit = g.terms.some(t => text.includes(t)); return g.neg ? !hit : hit; });
}
// Text a search looks through. Includes the listing number and link, so pasting
// "7088841" or the whole StorageTreasures URL finds that auction.
function hay(a, note) {
  return [a.txt, a.fac, a.city, a.size, note, a.id, a.url].join(" ").toLowerCase();
}
function highlight(s, groups) {
  let out = esc(s);
  const terms = groups.filter(g => !g.neg).flatMap(g => g.terms).filter(t => t.length > 1);
  for (const t of terms) out = out.replace(new RegExp("(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi"), "<mark>$1</mark>");
  return out;
}

// Stars and notes. Saved in this browser; also shared through a Google Sheet when notes_url is set.
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
};
const NOTES = {
  data: LS.get("ll_notes", {}),
  status: "",
  get(id) { return this.data[id] || {}; },
  team() { return D.notes_url && LS.get("ll_team", "") ? {key: LS.get("ll_team", ""), name: LS.get("ll_name", "")} : null; },
  async load() {
    const t = this.team(); if (!t) return;
    try {
      const r = await fetch(D.notes_url + "?key=" + encodeURIComponent(t.key), {cache: "no-store"}).then(r => r.json());
      if (r.ok) { this.data = r.notes || {}; for (const n of Object.values(this.data)) n.skip = !!(n.snap && n.snap.skip); LS.set("ll_notes", this.data); this.status = ""; }
      else this.status = "That team code didn't work.";
    } catch (e) { this.status = "Couldn't reach the shared notes; showing this device's copy."; }
  },
  save(a, patch) {
    const t = this.team();
    const cur = {...this.get(a.id), ...patch, by: t ? t.name : "", at: new Date().toISOString()};
    cur.snap = {skip: !!cur.skip, fac: a.fac, city: a.city, url: a.url, end: a.end, img: a.img, big: a.big, txt: a.txt, size: a.size, bid: a.bid, src: a.src, lat: a.lat, lon: a.lon};
    if (!cur.star && !cur.note && !cur.skip) delete this.data[a.id]; else this.data[a.id] = cur;
    LS.set("ll_notes", this.data);
    if (t) fetch(D.notes_url, {method: "POST", headers: {"Content-Type": "text/plain;charset=utf-8"},
      body: JSON.stringify({key: t.key, id: a.id, star: !!cur.star, note: cur.note || "", by: cur.by, snap: cur.snap})})
      .catch(() => { this.status = "Saved on this device, but couldn't reach the shared notes."; teambar(); });
  },
};
function partner() {
  const t = NOTES.team();
  return t ? ({Gimp: "Chucky", Chucky: "Gimp"}[t.name] || "") : "";
}
function ago(iso) {
  const m = Math.round((Date.now() - Date.parse(iso)) / 6e4);
  return m < 1 ? "just now" : m < 60 ? m + " min ago" : m < 1440 ? Math.round(m / 60) + " hr ago" : Math.round(m / 1440) + " days ago";
}
function teambar() {
  const el = $("teambar");
  if (!D.notes_url) { el.innerHTML = `<span title="Stars and notes are saved in this browser">★ and notes saved on this device</span>`; return; }
  const t = NOTES.team();
  if (!t) {
    el.innerHTML = `Share stars &amp; notes: <input id="tcode" placeholder="Team code" autocomplete="off"> <select id="tname"><option value="">I am…</option><option>Chucky</option><option>Gimp</option></select> <button id="tjoin">Join</button>`;
  } else {
    el.innerHTML = `<span>★ Shared notes as <b>${esc(t.name || "?")}</b></span> <button id="tleave" class="addnote">change</button>`;
  }
  if (NOTES.status) el.innerHTML += ` <span class="soon">${esc(NOTES.status)}</span>`;
}

function fmtEnd(iso) {
  if (!iso) return "?";
  const d = new Date(iso);
  return d.toLocaleString("en-US", {weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Los_Angeles"});
}
function left(iso) {
  const h = (new Date(iso) - Date.now()) / 36e5;
  if (h < 0) return "ended";
  if (h < 1) return Math.round(h * 60) + " min left";
  if (h < 48) return Math.round(h) + " hr left";
  return Math.round(h / 24) + " days left";
}

function readState() {
  const p = new URLSearchParams(location.hash.slice(1));
  $("search").value = p.get("q") || "";
  $("radius").value = p.get("r") || D.radius;
  $("ends").value = p.get("e") || "";
  $("size").value = p.get("s") || "";
  $("maxbid").value = p.get("b") || "";
  $("src").value = p.get("src") || "";
  $("newonly").checked = p.get("new") === "1";
  $("photoonly").checked = p.get("ph") === "1";
  $("aionly").checked = p.get("ai") === "1";
  $("watchonly").checked = p.get("w") === "1";
  $("mode").value = p.get("m") || "";
  if (p.get("m") === "done" && !p.get("sort")) { sortKey = "end"; sortDir = -1; }
  $("showskip").checked = p.get("sk") === "1";
  tags = new Set((p.get("t") || "").split(",").filter(Boolean));
  if (p.get("sort")) { const [k, d] = p.get("sort").split(":"); sortKey = k; sortDir = +d || 1; }
  const c = p.get("c");
  const pl = c && PLACES.find(x => x.n === c);
  center = pl || {n: D.home.name, lat: D.home.lat, lon: D.home.lon};
  $("center").value = center.n;
}
function writeState() {
  const p = new URLSearchParams();
  const set = (k, v) => { if (v) p.set(k, v); };
  set("q", $("search").value.trim());
  if (center && center.n !== D.home.name) p.set("c", center.n);
  if (+$("radius").value !== D.radius) p.set("r", $("radius").value);
  set("e", $("ends").value); set("s", $("size").value); set("b", $("maxbid").value); set("src", $("src").value);
  if ($("newonly").checked) p.set("new", "1");
  if ($("photoonly").checked) p.set("ph", "1");
  if ($("aionly").checked) p.set("ai", "1");
  if ($("watchonly").checked) p.set("w", "1");
  if ($("mode").value) p.set("m", $("mode").value);
  if ($("showskip").checked) p.set("sk", "1");
  if (tags.size) p.set("t", [...tags].join(","));
  if (!(sortKey === "end" && sortDir === ($("mode").value === "done" ? -1 : 1))) p.set("sort", sortKey + ":" + sortDir);
  history.replaceState(null, "", p.toString() ? "#" + p : location.pathname);
}

function render(force) {
  if (!force && document.querySelector(".noteedit")) return;  // don't wipe a note being typed
  const now = Date.now();
  const watchonly = $("watchonly").checked, showskip = $("showskip").checked;
  let nSkipped = 0;
  const groups = parseQuery($("search").value.trim());
  const r = +$("radius").value, ends = +$("ends").value, size = $("size").value;
  const maxbid = $("maxbid").value === "" ? null : +$("maxbid").value;
  const src = $("src").value, newonly = $("newonly").checked, photo = $("photoonly").checked, aionly = $("aionly").checked;

  let list = [];
  const liveIds = new Set();
  const done = $("mode").value === "done";
  if (done && !SOLD) { loadSold(); $("rows").innerHTML = '<tr><td colspan="7" style="padding:24px;text-align:center;color:var(--muted)">Loading completed auctions…</td></tr>'; return; }
  const source = done ? SOLD.auctions : watchonly && SOLD ? D.auctions.concat(SOLD.auctions) : D.auctions;
  for (const a of source) {
    liveIds.add(a.id);
    if (!done && !a.done && a.end && new Date(a.end) <= now && !(watchonly && NOTES.get(a.id).star)) continue;
    if (!done && a.done && !(watchonly && NOTES.get(a.id).star)) continue;
    a.dist = miles(center.lat, center.lon, a.lat, a.lon);
    if (NOTES.get(a.id).skip && !showskip) { if (a.dist <= r) nSkipped++; continue; }
    if (watchonly) { if (NOTES.get(a.id).star && (!groups.length || matches(groups, hay(a, NOTES.get(a.id).note)))) list.push(a); continue; }
    if (a.dist > r) continue;
    if (src && a.src !== src) continue;
    if (newonly && !a.new) continue;
    if (photo && !a.img) continue;
    if (aionly && !(a.ai && a.ai.v !== "skip" && !(priceCheck(a, now) || {}).over)) continue;
    if (maxbid !== null && ((done ? a.sold : a.bid) ?? 0) > maxbid) continue;
    if (ends && !done && (!a.end || new Date(a.end) - now > ends * 36e5)) continue;
    if (ends && done && (!a.end || now - new Date(a.end) > ends * 36e5)) continue;
    a.sqft = sqft(a.size);
    if (size === "s" && !(a.sqft && a.sqft <= 50)) continue;
    if (size === "m" && !(a.sqft && a.sqft > 50 && a.sqft <= 150)) continue;
    if (size === "l" && !(a.sqft && a.sqft > 150)) continue;
    if (tags.size && ![...tags].some(t => a.tags.includes(t))) continue;
    if (groups.length && !matches(groups, hay(a, NOTES.get(a.id).note))) continue;
    list.push(a);
  }
  if (watchonly) {
    for (const [id, n] of Object.entries(NOTES.data)) {
      if (!n.star || liveIds.has(id) || !n.snap || (n.skip && !showskip)) continue;
      const a = {...n.snap, id, tags: [], new: false, ended: true};
      a.dist = miles(center.lat, center.lon, a.lat, a.lon);
      if (!groups.length || matches(groups, hay(a, n.note))) list.push(a);
    }
  }
  render.byId = new Map(list.map(a => [a.id, a]));
  const val = a => sortKey === "end" ? (a.end ? Date.parse(a.end) : Infinity)
    : sortKey === "new" ? (a.new ? 1 : 0)
    : sortKey === "watch" ? (NOTES.get(a.id).star ? 1 : 0)
    : sortKey === "ai" ? ({look: 2, maybe: 1}[a.ai && a.ai.v] || 0) - ((priceCheck(a, now) || {}).over ? 1.5 : 0)
    : sortKey === "bid" && a.done ? (a.sold ?? (sortDir > 0 ? Infinity : -Infinity))
    : sortKey === "fac" || sortKey === "txt" ? String(a[sortKey] || "").toLowerCase()
    : (a[sortKey] ?? (sortDir > 0 ? Infinity : -Infinity));
  list.sort((x, y) => { const a = val(x), b = val(y); return (a < b ? -1 : a > b ? 1 : 0) * sortDir || x.dist - y.dist; });

  document.querySelector('th[data-k="end"]').firstChild.textContent = done ? "Ended " : "Ends ";
  document.querySelector('th[data-k="bid"]').firstChild.textContent = done ? "Final " : "Bid ";
  document.querySelectorAll("th[data-k]").forEach(th => {
    const on = th.dataset.k === sortKey;
    th.classList.toggle("sorted", on);
    th.querySelector(".arr").textContent = on && sortDir < 0 ? "▼" : "▲";
  });
  $("sortsel").value = sortKey + ":" + sortDir;

  const nNew = list.filter(a => a.new).length;
  $("count").textContent = done ? `${list.length.toLocaleString()} completed auctions within ${r} mi of ${center.n} (last ${SOLD_DAYS} days)` + (list.length ? ` · median final price $${median(list.map(a => a.sold).filter(x => x != null)).toLocaleString()}` + multStats(list) : "")
    : watchonly ? `${list.length.toLocaleString()} watched auction${list.length === 1 ? "" : "s"} (any distance)`
    : `${list.length.toLocaleString()} auctions within ${r} mi of ${center.n}` + (nNew ? ` · ${nNew} new in the last 24 hrs` : "") + (nSkipped ? ` · ${nSkipped} skipped (hidden)` : "");
  if (done) $("count").insertAdjacentHTML("beforeend", ' · <a href="pricing.html" style="color:var(--accent);font-weight:600">What will it sell for? Pricing cheat sheet →</a>');
  const html = list.slice(0, shown).map(a => {
    const soon = a.end && new Date(a.end) - now < 6 * 36e5;
    const badges = (a.new ? '<span class="badge new">NEW</span>' : "") + (a.ai && a.ai.v === "look" ? ((priceCheck(a, now) || {}).over ? '<span class="badge aib over" title="The photos show real items, but the expected price is above our max bid">👀 PRICEY</span>' : '<span class="badge aib">👀 WORTH A LOOK</span>') : "") + a.tags.map(t => `<span class="badge tag">${esc(t)}</span>`).join("");
    const photoCell = a.img
      ? `<img class="thumb" loading="lazy" src="${esc(a.img)}" data-big="${esc(a.big || a.img)}" data-i="${esc(a.id)}" alt="Unit photo">${(a.pics || []).length > 1 ? `<div class="pics">📷 ${a.pics.length}</div>` : ""}`
      : `<a class="nophoto" href="${esc(a.url)}" target="_blank" rel="noopener">See listing</a>`;
    const ended = !done && (a.ended || a.done || (a.end && new Date(a.end) <= now));
    const closing = !done && !ended && a.end && new Date(a.end) - now < 36e5;
    const n = NOTES.get(a.id);
    const star = `<button class="star${n.star ? " on" : ""}" data-star="${esc(a.id)}" title="${n.star ? "Stop watching" : "Watch this auction"}" aria-label="Watch">${n.star ? "★" : "☆"}</button>`;
    const note = n.note
      ? `<div class="note" data-note="${esc(a.id)}" title="Click to edit">${highlight(n.note, groups)}<span class="who">${n.by ? esc(n.by) + " · " : ""}${n.at ? ago(n.at) : ""}</span></div>`
      : `<button class="addnote" data-note="${esc(a.id)}">📝 Add note</button>`;
    const mate = partner();
    const send = `<button class="send" data-send="${esc(a.id)}" title="${mate ? `Email this auction (and your note) to ${esc(mate)}` : "Share this auction and your note (phone: share menu; computer: copies it to paste anywhere)"}">📤 ${mate ? "Send to " + esc(mate) : "Send"}</button>`;
    const skip = `<button class="skip${n.skip ? " on" : ""}" data-skip="${esc(a.id)}" title="${n.skip ? "Bring this auction back" : "Nothing here for us: hide it"}">${n.skip ? "Skipped" : "✕ Skip"}</button>`;
    return `<tr class="${closing ? "closing" : ""}${ended ? " ended" : ""}${n.skip ? " skipped" : ""}">
      <td class="ph">${photoCell}${star}</td>
      <td class="when" data-l="Ends"><a class="${soon ? "soon" : ""}" href="${esc(a.url)}" target="_blank" rel="noopener" title="Open this auction">${esc(fmtEnd(a.end))}</a><div class="meta">${a.end ? left(a.end) : ""}</div></td>
      <td class="num" data-l="Distance">${isFinite(a.dist) ? a.dist.toFixed(0) + " mi" : ""}</td>
      <td class="fac"><a href="${esc(a.url)}" target="_blank" rel="noopener" title="${esc(a.fac)}: open this auction">${esc(a.fac)}</a><div class="meta">${esc(a.city)} · ${SITE[a.src] || esc(a.src)}</div></td>
      <td class="sz" data-l="Size">${esc(a.size || "")}</td>
      <td>${ended ? '<span class="badge" style="background:var(--muted);color:#fff">ENDED</span>' : ""}${badges}${highlight(a.txt || "", groups)}${aiBox(a)}<div class="notecell">${note}${n.note ? "" : send}</div>${n.note ? `<div>${send.replace('class="send"', 'class="send" style="margin-left:0"')}</div>` : ""}</td>
      <td class="num" data-l="${a.done ? "Final" : "Bid"}">${a.done ? (a.canceled ? '<span class="meta">canceled</span>' : `<b>$${(a.sold ?? 0).toLocaleString()}</b><div class="meta">final${a.nbids != null ? " · " + a.nbids + " bids" : ""}</div>${jump(a)}`) : (a.bid != null ? "$" + a.bid.toLocaleString() + estimate(a, now) : "")}${skip}</td>
    </tr>`;
  }).join("");
  $("rows").innerHTML = html || '<tr><td colspan="7" style="padding:24px;text-align:center;color:var(--muted)">No auctions match. Try widening the radius or clearing filters.</td></tr>';
  $("more").hidden = list.length <= shown;
  $("more").textContent = `Show more (${(list.length - shown).toLocaleString()} left)`;
  render.list = list;
  writeState();
}

let lbPics = [], lbAt = 0, lbThumb = "";
function showPic() {
  const lb = $("lb"), im = lb.querySelector("img"), n = lbPics.length;
  lbAt = (lbAt + n) % n;
  im.onerror = function () { this.onerror = null; if (lbAt === 0) this.src = lbThumb; };
  im.src = lbPics[lbAt];
  zoomReset();
  lb.querySelectorAll(".nav").forEach(b => b.hidden = n < 2);
  lb.querySelector(".num").textContent = n > 1 ? `Photo ${lbAt + 1} of ${n}` : "";
}

// Zoom in the photo viewer: mouse wheel / roller ball zooms toward the pointer, drag pans,
// double-click (or double-tap) toggles 1x/2.5x, two-finger pinch zooms on phones.
let zs = 1, zx = 0, zy = 0;
function zoomApply() {
  const box = $("lb").querySelector(".zoom"), im = box.querySelector("img");
  const w = im.offsetWidth, h = im.offsetHeight;
  zs = Math.min(8, Math.max(1, zs));
  zx = Math.min(0, Math.max(w - w * zs, zx));  // keep the photo filling its frame
  zy = Math.min(0, Math.max(h - h * zs, zy));
  if (zs === 1) zx = zy = 0;
  im.style.transform = `translate(${zx}px,${zy}px) scale(${zs})`;
  box.classList.toggle("on", zs > 1);
}
function zoomReset() { zs = 1; zx = zy = 0; zoomApply(); }
function zoomAt(f, cx, cy) {  // cx, cy: point in the frame that stays put
  const ns = Math.min(8, Math.max(1, zs * f)), k = ns / zs;
  zx = cx - (cx - zx) * k; zy = cy - (cy - zy) * k; zs = ns; zoomApply();
}
function zoomSetup() {
  const box = $("lb").querySelector(".zoom");
  const rel = (x, y) => { const r = box.getBoundingClientRect(); return [x - r.left, y - r.top]; };
  box.addEventListener("wheel", e => {
    e.preventDefault();
    const d = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;
    zoomAt(Math.exp(-d * 0.0015), ...rel(e.clientX, e.clientY));
  }, {passive: false});
  box.addEventListener("dblclick", e => { if (zs > 1) zoomReset(); else zoomAt(2.5, ...rel(e.clientX, e.clientY)); });
  const pts = new Map(); let pinch = null, tap = 0;
  box.addEventListener("pointerdown", e => {
    pts.set(e.pointerId, [e.clientX, e.clientY]); box.setPointerCapture(e.pointerId);
    if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = Math.hypot(a[0] - b[0], a[1] - b[1]); }
    if (e.pointerType === "touch" && pts.size === 1) {  // double-tap
      const now = Date.now();
      if (now - tap < 300) { if (zs > 1) zoomReset(); else zoomAt(2.5, ...rel(e.clientX, e.clientY)); tap = 0; } else tap = now;
    }
    if (zs > 1) box.classList.add("drag");
  });
  box.addEventListener("pointermove", e => {
    const was = pts.get(e.pointerId); if (!was) return;
    const now = [e.clientX, e.clientY]; pts.set(e.pointerId, now);
    if (pts.size === 2) {
      const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (pinch) zoomAt(d / pinch, ...rel((a[0] + b[0]) / 2, (a[1] + b[1]) / 2));
      pinch = d;
    } else if (zs > 1) { zx += now[0] - was[0]; zy += now[1] - was[1]; zoomApply(); }
  });
  const up = e => { pts.delete(e.pointerId); if (pts.size < 2) pinch = null; if (!pts.size) box.classList.remove("drag"); };
  box.addEventListener("pointerup", up); box.addEventListener("pointercancel", up);
  addEventListener("resize", zoomReset);
}

function toast(msg, undo) {
  const t = $("toast");
  t.innerHTML = esc(msg) + (undo ? '<button>Undo</button>' : "");
  if (undo) t.querySelector("button").onclick = () => { t.style.display = "none"; undo(); };
  t.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.style.display = "none"; }, 6000);
}

let SOLD = null, SOLD_DAYS = 60, soldLoading = false;
function loadSold() {
  if (soldLoading) return; soldLoading = true;
  fetch("sold.json?t=" + Date.now(), {cache: "no-store"}).then(r => r.json())
    .then(d => { SOLD = d; render(true); })
    .catch(() => { SOLD = {auctions: []}; render(true); })
    .finally(() => { soldLoading = false; });
}
function aiBox(a) {
  const s = a.ai; if (!s) return "";
  const pics = (a.pics && a.pics.length) ? a.pics : (a.img ? [a.big || a.img] : []);
  const ph = n => n >= 1 && n <= pics.length ? ` <button class="phl" data-ph="${esc(a.id)}" data-n="${n - 1}" title="Open this photo">photo ${n}</button>` : "";
  const tip = "Photo check by AI: a second set of eyes, not an appraisal. Always look at the photos yourself.";
  if (s.v === "skip") return `<div class="ai skip" title="${tip}">🤖 Photo check: nothing stood out${s.h ? " · " + esc(s.h) : ""}</div>`;
  const conf = c => c === "low" ? " (unsure)" : "";
  const finds = s.f.length ? "<ul>" + s.f.map(f => `<li>${esc(f[0])}${conf(f[3])}${ph(f[2])}${f[1] ? ` <span class="why">· ${esc(f[1])}</span>` : ""}</li>`).join("") + "</ul>" : "";
  const qual = s.q === "poor" ? "Photos are poor, so there may be more (or less) than it looks. " : s.q === "partial" ? "Photos only show part of the unit. " : "";
  const pc = priceCheck(a, new Date());
  const money = x => "$" + Math.round(x).toLocaleString();
  const pcLine = !s.r ? "" : `<div class="pc" title="Resale is the photo check's rough guess for what's visible, sold piece by piece. All-in = expected final price + ${Math.round(D.costs.premium * 100)}% buyer's premium + ${+(D.costs.tax * 100).toFixed(2)}% tax. Max bid leaves room for your time, hauling and junk.">💵 Resale ≈ ${money(s.r[0])}–${money(s.r[1])}`
    + (pc ? ` · likely final ≈ ${money(pc.fin)} (${money(pc.allin)} with fees) · <b class="${pc.over ? "no" : "ok"}">max bid ≈ ${money(pc.max)}${pc.over ? " (price is past it)" : ""}</b>` : ` · max bid ≈ ${money(maxBid(s.r))}`) + "</div>";
  return `<div class="ai ${s.v === "look" ? "look" : "maybe"}" title="${tip}"><b>${s.v === "look" ? "👀 Worth a look:" : "🤔 Maybe:"}</b> ${esc(s.h)}${finds}${pcLine}${qual || s.c ? `<div class="c">${esc(qual + (s.c || ""))}</div>` : ""}</div>`;
}
function fees() { const c = D.costs || {premium: 0.15, tax: 0.1035, keep: 0.75}; return (1 + c.premium) * (1 + c.tax); }
function maxBid(r) {   // the hammer price where all-in cost = keep x the middle of the resale guess
  return Math.floor(((r[0] + r[1]) / 2) * ((D.costs || {}).keep ?? 0.75) / fees() / 10) * 10;
}
function expectedFinal(a, now) {
  if (!a.bid || !a.end) return a.bid || null;
  const left = (new Date(a.end) - now) / 36e5;
  if (left <= 0 || !(D.est || []).length) return a.bid;
  const pts = [...new Set(D.est.map(e => e.h))].sort((x, y) => y - x);
  const h = pts.find(p => p <= left) ?? pts[pts.length - 1];
  const e = D.est.find(e => e.h === h && a.bid >= e.lo && (e.hi == null || a.bid < e.hi));
  return e ? a.bid * e.med : a.bid;
}
function priceCheck(a, now) {   // null when there's no resale guess or no bid to compare
  const r = a.ai && a.ai.r; if (!r || a.done) return null;
  let fin = expectedFinal(a, now); if (fin == null) return null;
  fin = Math.round(fin / 5) * 5;   // same rounding as "est. final"
  const max = maxBid(r);
  return {max, fin, allin: fin * fees(), over: fin > max};
}
function estimate(a, now) {
  if (!a.bid || !a.end || !(D.est || []).length) return "";
  const left = (new Date(a.end) - now) / 36e5;
  if (left <= 0) return "";
  const pts = [...new Set(D.est.map(e => e.h))].sort((x, y) => y - x);   // 24, 8, 3, 1
  const h = pts.find(p => p <= left) ?? pts[pts.length - 1];
  const e = D.est.find(e => e.h === h && a.bid >= e.lo && (e.hi == null || a.bid < e.hi));
  if (!e) return "";
  const r = x => "$" + (Math.round(a.bid * x / 5) * 5).toLocaleString();
  return `<div class="meta est" title="Based on ${e.n} finished auctions with a similar bid about ${h} hr before close. Typical range ${r(e.p25)}–${r(e.p75)}.">est. final ≈ ${r(e.med)}</div>`;
}
function jump(a) {
  const row = (label, b) => b != null ? `<div class="meta" title="Highest bid we saw ${label} before closing">${label} before: $${b.toLocaleString()}${b > 0 && a.sold ? ` <b>(${(a.sold / b).toFixed(1)}×)</b>` : ""}</div>` : "";
  return row("24 hr", a.b24) + row("8 hr", a.b8);
}
function multStats(list) {
  const m = k => { const xs = list.filter(a => a[k] > 0 && a.sold).map(a => a.sold / a[k]); return xs.length ? (xs.sort((x, y) => x - y)[xs.length >> 1]).toFixed(1) + "× the " + (k === "b24" ? "24-hr" : "8-hr") + " bid (" + xs.length + ")" : ""; };
  const parts = [m("b24"), m("b8")].filter(Boolean);
  return parts.length ? " · finals typically " + parts.join(", ") : "";
}
function median(xs) {
  if (!xs.length) return 0;
  xs = xs.slice().sort((a, b) => a - b);
  const m = xs.length >> 1;
  return Math.round(xs.length % 2 ? xs[m] : (xs[m - 1] + xs[m]) / 2);
}

function rerender() { shown = PAGE; render(); }

function asOf() {
  const mins = Math.round((Date.now() - Date.parse(D.updated)) / 6e4);
  $("asof").textContent = "Bids as of " + (mins < 1 ? "just now" : mins < 60 ? mins + " min ago" : Math.round(mins / 60) + " hr ago");
}
async function refreshData(manual) {
  const btn = $("refresh");
  if (manual) { btn.classList.add("spin"); btn.textContent = "↻ Checking…"; }
  try {
    const d = await fetch("auctions.json?t=" + Date.now(), {cache: "no-store"}).then(r => r.json());
    const changed = d.updated !== D.updated;
    D = d; await NOTES.load(); teambar(); render(); asOf();
    if (manual) btn.textContent = changed ? "✓ Updated" : "✓ Already latest";
  } catch (e) {
    if (manual) btn.textContent = "Couldn't refresh";
  }
  if (manual) setTimeout(() => { btn.classList.remove("spin"); btn.textContent = "↻ Refresh bids"; }, 2000);
}

function setup() {
  const radii = [5, 10, 15, 25, 35, 50, 75, 100, 150].filter(x => x <= D.max_radius);
  $("radius").innerHTML = radii.map(x => `<option value="${x}">${x} miles</option>`).join("");
  $("places").innerHTML = PLACES.filter(p => /, WA$/.test(p.n)).map(p => `<option value="${esc(p.n)}">`).join("");
  $("chips").innerHTML = D.keywords.map(k => `<span class="chip" data-t="${esc(k)}">${esc(k)}</span>`).join("");
  readState();
  document.querySelectorAll(".chip").forEach(c => c.classList.toggle("on", tags.has(c.dataset.t)));

  const upd = new Date(D.updated).toLocaleString("en-US", {weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Los_Angeles"});
  $("sub").textContent = `Updated ${upd}. Updates every hour, 6 AM–10 PM. Sources: StorageTreasures and Bid13.`;
  const w = (D.watched || []).filter(x => x.count > 0);
  if (w.length) $("warn").innerHTML += `<div class="warn" style="background:var(--tag);color:var(--tag-ink)"><b>Also worth a look:</b> ${w.map(x => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}: ${x.count} in WA</a>`).join(" · ")} (not in the list below yet)</div>`;
  if (D.errors.length) $("warn").innerHTML += `<div class="warn"><b>Heads up:</b> some sites didn't load on the last update, so the list may be incomplete. (${D.errors.map(esc).join("; ")})</div>`;

  let t;
  $("search").addEventListener("input", () => { clearTimeout(t); t = setTimeout(rerender, 200); });
  $("mode").addEventListener("change", () => {
    const d = $("mode").value === "done";
    if (d) { sortKey = "end"; sortDir = -1; } else { sortKey = "end"; sortDir = 1; }
    $("ends").options[0].textContent = "Any time";
    [...$("ends").options].slice(1).forEach(o => o.textContent = (d ? "Last " : "") + o.textContent.replace(/^Last /, ""));
    rerender();
  });
  ["radius", "ends", "size", "src", "newonly", "photoonly", "aionly", "watchonly", "showskip"].forEach(id => $(id).addEventListener("change", rerender));
  $("maxbid").addEventListener("input", () => { clearTimeout(t); t = setTimeout(rerender, 300); });
  $("center").addEventListener("change", () => {
    const v = $("center").value.trim().toLowerCase();
    const pl = PLACES.find(p => p.n.toLowerCase() === v)
      || PLACES.find(p => p.n.toLowerCase().startsWith(v))
      || PLACES.find(p => p.n.toLowerCase().includes(v));
    if (pl) { center = pl; $("center").value = pl.n; rerender(); }
    else $("center").value = center.n;
  });
  $("chips").addEventListener("click", e => {
    const c = e.target.closest(".chip"); if (!c) return;
    tags.has(c.dataset.t) ? tags.delete(c.dataset.t) : tags.add(c.dataset.t);
    c.classList.toggle("on"); rerender();
  });
  document.querySelectorAll("th[data-k]").forEach(th => th.addEventListener("click", () => {
    const k = th.dataset.k;
    if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = (k === "bid" || k === "sqft") ? -1 : 1; if (k === "end" || k === "dist" || k === "fac" || k === "txt") sortDir = 1; }
    rerender();
  }));
  $("sortsel").addEventListener("change", () => { const [k, d] = $("sortsel").value.split(":"); sortKey = k; sortDir = +d; rerender(); });
  $("more").addEventListener("click", () => { shown += PAGE; render(); });
  $("reset").addEventListener("click", () => { history.replaceState(null, "", location.pathname); sortKey = "end"; sortDir = 1; readState(); document.querySelectorAll(".chip").forEach(c => c.classList.remove("on")); rerender(); });

  $("ftoggle").addEventListener("click", () => { const f = $("filters"); f.classList.toggle("open"); $("ftoggle").textContent = f.classList.contains("open") ? "Hide filters ▴" : "Filters ▾"; });

  // Photo viewer
  const lb = $("lb");
  $("rows").addEventListener("click", e => {
    const pl = e.target.closest("[data-ph]");
    const img = pl ? null : e.target.closest("img.thumb"); if (!img && !pl) return;
    const id = pl ? pl.dataset.ph : img.dataset.i;
    const a = (render.byId && render.byId.get(id)) || D.auctions.find(x => x.id === id);
    if (!a) return;
    lbPics = (a.pics && a.pics.length) ? a.pics : [a.big || a.img];
    lbThumb = a.img || ""; lbAt = pl ? +pl.dataset.n : 0; showPic();
    lb.querySelector(".cap").innerHTML = `<b>${esc(a.fac)}</b>, ${esc(a.city)} · ${esc(a.size || "")}<br>${esc(a.txt || "")}<br><a href="${esc(a.url)}" target="_blank" rel="noopener">Open the listing on ${SITE[a.src] || a.src} →</a>`;
    lb.classList.add("open");
  });
  // Stars and notes
  $("rows").addEventListener("click", e => {
    const s = e.target.closest("[data-star]");
    if (s) { const a = render.byId.get(s.dataset.star); NOTES.save(a, {star: !NOTES.get(a.id).star}); render(true); return; }
    const sk = e.target.closest("[data-skip]");
    if (sk) {
      const a = render.byId.get(sk.dataset.skip), on = !NOTES.get(a.id).skip;
      NOTES.save(a, {skip: on}); render(true);
      if (on && !$("showskip").checked) toast(`Skipped ${a.fac}. `, () => { NOTES.save(a, {skip: false}); render(true); });
      return;
    }
    const nb = e.target.closest("[data-note]");
    if (nb && !document.querySelector(".noteedit")) {
      const id = nb.dataset.note, cell = nb.closest(".notecell");
      cell.innerHTML = `<div class="noteedit"><textarea placeholder="What you saw, what it's worth, max bid…">${esc(NOTES.get(id).note || "")}</textarea><div class="btns"><button class="primary" data-save="${esc(id)}">Save</button><button data-cancel>Cancel</button></div></div>`;
      cell.querySelector("textarea").focus();
      return;
    }
    const sd = e.target.closest("[data-send]");
    if (sd) {
      const a = render.byId.get(sd.dataset.send), n = NOTES.get(a.id);
      const text = `${a.fac}, ${a.city} · ${a.size || ""} · bid $${a.bid ?? "?"} · ends ${fmtEnd(a.end)}\n${a.txt || ""}` + (n.note ? `\n\nMy note: ${n.note}` : "");
      const t = NOTES.team(), mate = partner();
      if (t && mate) {
        sd.textContent = "Sending…";
        fetch(D.notes_url, {method: "POST", headers: {"Content-Type": "text/plain;charset=utf-8"},
          body: JSON.stringify({key: t.key, action: "send", id: a.id, by: t.name, star: !!n.star, note: n.note || "", snap: {...(n.snap || {}), fac: a.fac, city: a.city, size: a.size, bid: a.bid, txt: a.txt, url: a.url, end: a.end}})})
          .then(r => r.json()).then(r => {
            if (!r.ok) throw 0;
            sd.textContent = "📤 Send to " + mate;
            // Only say "emailed" when the script says it emailed. An older script, or one with no
            // email address for the partner, answers without sent: true, so copy it instead.
            if (r.sent === true) { sd.textContent = "✓ Sent to " + mate; toast(`Emailed ${a.fac} to ${mate}.`, null); }
            else share(r.sent === false ? `No email went out: the shared notes script doesn't have ${mate}'s email address yet. `
                                         : "No email went out: the shared notes script needs updating. ");
          })
          .catch(() => { sd.textContent = "📤 Send to " + mate; share("Couldn't reach the email service. "); });
        return;
      }
      share(D.notes_url ? "Tip: join the team at the top of the page and Send will email your partner. " : "");
      return;
      function share(why) {
        const phone = matchMedia("(pointer: coarse)").matches;
        if (phone && navigator.share) { if (why) toast(why, null); navigator.share({title: "Storage auction: " + a.fac, text, url: a.url}).catch(() => {}); }
        else navigator.clipboard.writeText(text + "\n\n" + a.url)
          .then(() => toast(why + "Copied it instead: paste into a text, email or chat.", null))
          .catch(() => { location.href = "mailto:?subject=" + encodeURIComponent("Storage auction: " + a.fac) + "&body=" + encodeURIComponent(text + "\n\n" + a.url); });
      }
    }
    const sv = e.target.closest("[data-save]");
    if (sv) { const a = render.byId.get(sv.dataset.save); NOTES.save(a, {note: sv.closest(".noteedit").querySelector("textarea").value.trim()}); render(true); return; }
    if (e.target.closest("[data-cancel]")) render(true);
  });
  $("teambar").addEventListener("click", async e => {
    if (e.target.id === "tjoin") {
      const code = $("tcode").value.trim(), name = $("tname").value.trim();
      if (!code || !name) return;
      LS.set("ll_team", code); LS.set("ll_name", name);
      const mine = NOTES.data;
      await NOTES.load();
      if (NOTES.status) LS.set("ll_team", "");
      else for (const [id, x] of Object.entries(mine)) {  // bring notes made before joining
        if (NOTES.data[id] || !x.snap) continue;
        NOTES.save({id, ...x.snap}, {star: x.star, note: x.note});
      }
      teambar(); render(true);
    } else if (e.target.id === "tleave") { LS.set("ll_team", ""); NOTES.status = ""; teambar(); }
  });

  const close = () => lb.classList.remove("open");
  zoomSetup();
  lb.addEventListener("click", e => {
    if (e.target.classList.contains("prev")) { lbAt--; showPic(); return; }
    if (e.target.classList.contains("next")) { lbAt++; showPic(); return; }
    if (e.target === lb || e.target.classList.contains("x")) close();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") close();
    if (!lb.classList.contains("open")) return;
    if (e.key === "ArrowLeft") { lbAt--; showPic(); }
    if (e.key === "ArrowRight") { lbAt++; showPic(); }
    if (e.key === "+" || e.key === "=") { const im = lb.querySelector(".zoom img"); zoomAt(1.4, im.offsetWidth / 2, im.offsetHeight / 2); }
    if (e.key === "-") { const im = lb.querySelector(".zoom img"); zoomAt(1 / 1.4, im.offsetWidth / 2, im.offsetHeight / 2); }
    if (e.key === "0") zoomReset();
  });
  let tx = null;  // swipe on phones
  lb.addEventListener("touchstart", e => { tx = (e.touches.length === 1 && zs === 1) ? e.touches[0].clientX : null; }, {passive: true});
  lb.addEventListener("touchend", e => {
    if (tx === null || zs > 1) return;
    const dx = e.changedTouches[0].clientX - tx; tx = null;
    if (Math.abs(dx) > 40) { lbAt += dx < 0 ? 1 : -1; showPic(); }
  });

  $("refresh").addEventListener("click", () => refreshData(true));
  setInterval(() => refreshData(false), 10 * 60 * 1000);  // quietly pick up the hourly update
  setInterval(() => { asOf(); render(); }, 60 * 1000);  // countdowns + red rows update every minute
  asOf();
  teambar();
  render();
  NOTES.load().then(() => { teambar(); render(); });
}

Promise.all([
  fetch("auctions.json", {cache: "no-cache"}).then(r => r.json()),
  fetch("places.json").then(r => r.json()).catch(() => []),
]).then(([d, p]) => { D = d; PLACES = p; setup(); })
  .catch(e => { $("sub").textContent = "Couldn't load auction data: " + e; });
})();
</script>
</body>
</html>
"""
