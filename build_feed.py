#!/usr/bin/env python3
"""
Builds a static ChatGPT (OpenAI) product feed for ArtPaperWonders.

Source: the Shopify Liquid template collection.chatgpt-feed.liquid
        (/collections/chatgpt-engraving?view=chatgpt-feed).
Output: public/chatgpt-engraving.csv, published to GitHub Pages as a static file.

What the script fixes on every run:
  - fetches all pages (?page=1,2,...), so more than 250 products are supported
  - listing_has_variations: empty -> "false" for products without variants
  - title: shortened to 150 characters (cut at a word, the variant part is kept)
  - product_category: free-form type -> path with " > "
If anything goes wrong (site unavailable, too few rows), the script exits with
an error and the old feed on GitHub Pages stays in place.
"""

import csv
import io
import os
import re
import sys
import time
import urllib.request

SOURCE_URL = os.environ.get(
    "SOURCE_URL",
    "https://artpaperwonders.us/collections/chatgpt-engraving?view=chatgpt-feed",
)
OUT_FILE = os.environ.get("OUT_FILE", "public/chatgpt-engraving.csv")
MIN_ROWS = int(os.environ.get("MIN_ROWS", "1000"))  # safety net against a broken feed
MAX_PAGES = 20
TITLE_MAX = 150

HEADER = [
    "item_id", "group_id", "listing_has_variations", "variant_dict", "title",
    "description", "url", "brand", "seller_name", "seller_url", "image_url",
    "additional_image_urls", "availability", "price", "sale_price", "mpn",
    "product_category", "condition",
]

# Order matters: the first match wins. Matching is on the lowercased Shopify product type.
CATEGORY_RULES = [
    (r"power ?bank", "Electronics > Electronics Accessories > Power > Power Banks"),
    (r"mouse ?pad", "Electronics > Electronics Accessories > Computer Accessories > Mouse Pads"),
    (r"water bottle", "Home & Garden > Kitchen & Dining > Food & Beverage Carriers > Water Bottles"),
    (r"tumbler|drinkware", "Home & Garden > Kitchen & Dining > Tableware > Drinkware > Tumblers"),
    (r"\bmugs?\b", "Home & Garden > Kitchen & Dining > Tableware > Drinkware > Mugs"),
    (r"flask", "Home & Garden > Kitchen & Dining > Food & Beverage Carriers > Flasks"),
    (r"can (holder|cooler)", "Home & Garden > Kitchen & Dining > Food & Beverage Carriers > Can & Bottle Sleeves"),
    (r"wine glass|flute|brandy", "Home & Garden > Kitchen & Dining > Tableware > Drinkware > Stemware"),
    (r"whiske?y|wiskey|beer|pilsner|can glass|dessert", "Home & Garden > Kitchen & Dining > Tableware > Drinkware > Drinking Glasses"),
    (r"coaster", "Home & Garden > Kitchen & Dining > Barware > Coasters"),
    (r"bottle opener", "Home & Garden > Kitchen & Dining > Barware > Bottle Openers"),
    (r"wine box", "Home & Garden > Kitchen & Dining > Barware > Wine Gift Boxes"),
    (r"cutting board", "Home & Garden > Kitchen & Dining > Kitchen Tools & Utensils > Cutting Boards"),
    (r"bbq|grill", "Home & Garden > Kitchen & Dining > Outdoor Cooking > Grill Tools"),
    (r"award|plaque", "Home & Garden > Decor > Awards & Plaques"),
    (r"ornament", "Home & Garden > Decor > Seasonal & Holiday Decorations > Holiday Ornaments"),
    (r"photo frame|picture frame", "Home & Garden > Decor > Picture Frames"),
    (r"clock", "Home & Garden > Decor > Clocks"),
    (r"lighter", "Home & Garden > Smoking Accessories > Lighters"),
    (r"jewel", "Apparel & Accessories > Jewelry Accessories > Jewelry Boxes"),
    (r"keychain|key chain", "Apparel & Accessories > Handbag & Wallet Accessories > Keychains"),
    (r"golf", "Sporting Goods > Outdoor Recreation > Golf > Golf Accessories > Golf Bag Tags"),
    (r"luggage", "Luggage & Bags > Luggage Accessories > Luggage Tags"),
    (r"\bpens?\b", "Office Supplies > Office Instruments > Writing Instruments > Pens"),
    (r"journal|notebook", "Office Supplies > General Office Supplies > Paper Products > Notebooks & Journals"),
    (r"portfolio|padfolio", "Office Supplies > Filing & Organization > Portfolios & Padfolios"),
    (r"clipboard", "Office Supplies > Filing & Organization > Clipboards"),
    (r"name badge|badge", "Office Supplies > General Office Supplies > Name Badges"),
    (r"desk wedge|name plate", "Office Supplies > Office & Desk Accessories > Desk Name Plates"),
    (r"gift", "Arts & Entertainment > Party & Celebration > Gift Giving > Gift Sets"),
]
FALLBACK_CATEGORY = "Arts & Entertainment > Party & Celebration > Gift Giving"


def fetch(url, attempts=4):
    last_err = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (ArtPaperWonders feed builder; GitHub Actions)",
                "Accept": "text/csv,text/plain,*/*",
            })
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # network error, 429, 5xx
            last_err = e
            wait = 30 * (i + 1)
            print(f"  attempt {i + 1} failed: {e}; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"could not download {url}: {last_err}")


def map_category(ptype, unmapped):
    t = (ptype or "").strip().lower()
    for pattern, path in CATEGORY_RULES:
        if re.search(pattern, t):
            return path
    unmapped.add(ptype)
    return FALLBACK_CATEGORY


def cut_words(text, limit):
    if len(text) <= limit:
        return text
    cut = text[:limit + 1].rsplit(" ", 1)[0] if " " in text[:limit + 1] else text[:limit]
    return cut[:limit].rstrip(" ,;:-–—&|/")


def shorten_title(title):
    if len(title) <= TITLE_MAX:
        return title
    sep = " — "
    if sep in title:
        base, variant = title.rsplit(sep, 1)
        room = TITLE_MAX - len(variant) - len(sep)
        if room >= 40:
            return cut_words(base, room) + sep + variant
    return cut_words(title, TITLE_MAX)


def main():
    rows, seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        sep = "&" if "?" in SOURCE_URL else "?"
        url = SOURCE_URL if page == 1 else f"{SOURCE_URL}{sep}page={page}"
        print(f"Downloading page {page} ...")
        text = fetch(url)
        reader = csv.reader(io.StringIO(text))
        header = next(reader, None)
        if header != HEADER:
            raise RuntimeError(f"unexpected header on page {page}: {header!r:.200}")
        page_rows = [r for r in reader if any(c.strip() for c in r)]
        if not page_rows:
            break
        new = 0
        for r in page_rows:
            if len(r) != len(HEADER):
                raise RuntimeError(f"row with {len(r)} columns instead of {len(HEADER)}: {r[:2]}")
            if r[0] in seen:
                continue
            seen.add(r[0])
            rows.append(r)
            new += 1
        print(f"  rows: {len(page_rows)}, new: {new}")
        if new == 0 or len(page_rows) < 50:  # last page or Shopify ignored ?page=
            break

    if len(rows) < MIN_ROWS:
        raise RuntimeError(f"only {len(rows)} rows (minimum {MIN_ROWS}); feed NOT updated")

    col = {name: i for i, name in enumerate(HEADER)}
    unmapped, shortened = set(), 0
    for r in rows:
        if not r[col["listing_has_variations"]].strip():
            r[col["listing_has_variations"]] = "false"
        t = r[col["title"]]
        new_t = shorten_title(t)
        if new_t != t:
            shortened += 1
            r[col["title"]] = new_t
        r[col["product_category"]] = map_category(r[col["product_category"]], unmapped)

    os.makedirs(os.path.dirname(OUT_FILE) or ".", exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(rows)

    print(f"Done: {len(rows)} rows -> {OUT_FILE}; titles shortened: {shortened}")
    if unmapped:
        print("WARNING: product types without a category rule (got the fallback category): "
              + ", ".join(sorted(unmapped)))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
