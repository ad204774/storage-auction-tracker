import time
from collections import Counter
from playwright.sync_api import sync_playwright
from tracker.__main__ import USER_AGENT
from tracker.sources import storagetreasures as st
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_context(user_agent=USER_AGENT).new_page()
    t = time.time()
    try:
        got = st.fetch(page, state="wa")
    except st.PartialResults as e:
        got = e.auctions; print("PARTIAL", e)
    print(f"{len(got)} auctions in {time.time()-t:.0f}s; site says {st.total_shown(page.content())}")
    print("no end time:", sum(a.ends_at is None for a in got), "no bid:", sum(a.current_bid is None for a in got), Counter(a.city for a in got).most_common(8))
    b.close()
