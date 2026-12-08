# Daily photo check: how to do it

This is the playbook for the daily scheduled Claude task. It looks at the photos
of new storage-auction listings near Fall City, WA and flags anything worth a
closer look for Andrew ("Gimp") and Chad ("Chucky"), who buy units and resell the
contents (eBay, Facebook Marketplace, local pickup).

## Steps

1. Get the latest code and the day's photos:
   ```bash
   git checkout main && git pull -q
   git fetch -q origin photo-queue && rm -rf queue && git worktree prune && git worktree add -f queue FETCH_HEAD
   python -m tracker.vision todo
   ```
   `queue/queue.json` lists the listings (facility, city, size, seller's description,
   bid, end time) and their photo sheets. Each sheet holds up to 4 photos with an
   amber number in the corner. Numbers continue across a listing's sheets (sheet 2
   starts at photo 5). Skip any listing already in `data/scans.json`.
2. For each listing, open every one of its sheets (Read the image files) and decide.
3. Every 10 listings, and at the end, save what you have so far:
   ```bash
   python -m tracker.vision record /tmp/findings.json
   ```
   `findings.json` maps each listing's `key` to a finding (format below). Saving
   again with the same keys just overwrites them, so it's safe to re-save the
   whole file each time.
4. Commit and push only `data/scans.json` to main:
   ```bash
   git add data/scans.json && git commit -qm "Photo check $(date +%Y-%m-%d)"
   git pull -q --rebase && git push -q
   ```
   The site picks it up on its next hourly update.
5. Finish with a short summary: how many listings you checked, how many "look" and
   "maybe", and the best one or two finds (facility, city, what you saw).

The queue can hold up to 90 listings. Keep going until `todo` says 0 left; saving every
10 means a cut-off run loses little, and leftovers come back in tomorrow's queue.

If `photo-queue` is missing, or `queue.json` was built before today, say so in the
summary and stop. The morning GitHub run probably didn't happen.

## What to look for

The list in `config.toml` under `[vision] watch_for` is what they care about most.
Also flag anything else you notice that could be worth real money, even if it isn't
on that list. They specifically want help spotting things they wouldn't know to
look for: brand names on boxes, sealed or new-in-box items, branded totes or cases,
specialty equipment, art, vintage pieces, signs of a collector, a business's
inventory, gun safes, quality furniture, musical gear, and so on.

Be honest and specific:
- Name what you actually see and which photo it's in. Read any visible text: brands,
  model names, box labels.
- Most units are household goods, bags and boxes with nothing special visible.
  "skip" is the right answer for those and saves them time. Don't inflate.
- TVs and computers are cheap to resell. List them in `finds` if you see them, but they
  don't make a unit `look` on their own. A unit whose only notable items are TVs or
  computers is `skip` or at most `maybe` (unless it's clearly a large lot or high-end gear).
- A box with an electronics brand on it is a lead, not proof: people reuse boxes.
  Say so when it applies.
- Photos are often dark, blurry, or only show the front of the unit. Say what you
  can't see.
- Note red flags that cut value: obvious trash, mold or water damage, mostly
  mattresses or clothes bags, pest signs.

## Finding format

```json
{
  "storagetreasures:7020434": {
    "verdict": "look",
    "headline": "Sealed boxes: looks like a KitchenAid mixer and a Ninja air fryer",
    "finds": [
      {"item": "KitchenAid stand mixer box, looks unopened", "why": "tape intact", "photo": 3, "confidence": "medium"}
    ],
    "photo_quality": "partial",
    "concerns": "Back half of the unit isn't visible.",
    "resale": [150, 400]
  }
}
```

- `verdict`: `look` = at least one specific thing that could plausibly make the unit
  worth bidding on; `maybe` = promising signs but nothing clear; `skip` = nothing
  notable visible.
- `headline`: one plain sentence under 90 characters a busy person can read at a
  glance. For `skip`, say briefly what's there ("Mattress, clothes bags, totes").
- `finds`: specific items worth a look, most promising first, at most 5 (empty for
  `skip`). `photo` is the photo number; `confidence` is `high`, `medium` or `low`.
- `photo_quality`: `good`, `partial` or `poor`.
- `concerns`: short note on red flags or what the photos don't show; `""` if none.
- `resale`: for `look` and `maybe`, your rough `[low, high]` in dollars for what everything
  visible would bring used, sold piece by piece on Marketplace/eBay (not retail, not a
  guess about unseen boxes). Leave it out for `skip`. Be realistic: a used Craftsman table
  saw is $100-200, not its new price. Don't factor the current bid into the verdict; the
  site compares your resale guess with the expected final price plus buyer's premium and
  tax every hour, shows a max bid, and marks a unit "PRICEY" when the price passes it.
