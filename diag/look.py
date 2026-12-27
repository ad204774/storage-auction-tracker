import re, urllib.request
from playwright.sync_api import sync_playwright
from tracker.__main__ import USER_AGENT
from tracker.sources import storagetreasures as st, bid13

def show(page, label):
    html = page.content()
    print(f"\n=== {label}: url={page.url} title={page.title()!r} html={len(html)} parsed={len(st.parse(html))}")
    print("tiles", page.locator("a.auction-tile").count(), "visible", page.locator("a.auction-tile:visible").count())
    print("hrefs", page.eval_on_selector_all("a.auction-tile", "e=>e.slice(0,4).map(x=>x.getAttribute('href'))"))
    print("text:", re.sub(r"\s+", " ", page.inner_text("body"))[:1200])

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_context(user_agent=USER_AGENT).new_page()
    page.on("response", lambda r: print("resp", r.status, r.request.method, r.url[:200]) if r.request.resource_type in ("document", "xhr", "fetch") and "storagetreasures" in r.url else None)
    r = page.goto(st.BASE + "/robots.txt"); print("robots", r.status, page.inner_text("body")[:1500])
    r = page.goto(f"{st.BASE}/auctions/wa", wait_until="domcontentloaded"); print("status", r.status, {k: v for k, v in r.headers.items() if k in ("server", "cf-mitigated", "x-amzn-waf-action", "retry-after")})
    try:
        page.wait_for_selector("a.auction-tile", timeout=60000)
    except Exception as e:
        print("no tile:", str(e)[:200])
    show(page, "first tile seen")
    page.wait_for_timeout(8000); show(page, "after 8s")
    print("TILE HTML", page.evaluate("()=>{const t=document.querySelector('a.auction-tile');return t?t.outerHTML.slice(0,3500):null}"))
    print("links", page.eval_on_selector_all("a[href*='/auctions/']", "e=>[...new Set(e.map(x=>x.getAttribute('href')))].slice(0,15)"))
    print("selects", page.eval_on_selector_all("select", "e=>e.map(x=>x.outerHTML.slice(0,300))"))
    print("pagination", page.eval_on_selector_all("[id*=pagination]", "e=>e.map(x=>x.outerHTML.slice(0,300))"))
    st.dismiss_cookie_banner(page)
    s = page.locator("select:has(option[value='100'])").last
    if s.count():
        s.select_option("100"); page.wait_for_timeout(3000); show(page, "3s after per-page 100")
        page.wait_for_timeout(15000); show(page, "18s after per-page 100")
    page.goto(bid13.notices_url("washington"), wait_until="domcontentloaded"); page.wait_for_timeout(5000)
    print("\n=== BID13", page.url, page.title(), len(bid13.parse(page.content())), re.sub(r"\s+", " ", page.inner_text("body"))[:800])
    b.close()
