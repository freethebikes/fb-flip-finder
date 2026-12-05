"""Playwright scraping of Facebook Marketplace search + item pages.

Listings are pulled from three places, most-structured first:
  1. JSON embedded in the page (<script type="application/json">)
  2. GraphQL responses fired while scrolling
  3. DOM fallback: <a href="/marketplace/item/<id>"> cards
"""
from __future__ import annotations

import asyncio
import json
import random
import re
from urllib.parse import urlencode

FB = "https://www.facebook.com"
ITEM_RE = re.compile(r"/marketplace/item/(\d+)")
PRICE_RE = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)")


# ---------------------------------------------------------------- helpers
def build_url(cfg: dict, s: dict) -> str:
    if s.get("url"):
        return s["url"]
    params = {"sortBy": "creation_time_descend", "exact": "false"}
    if cfg.get("days_since_listed"):
        params["daysSinceListed"] = cfg["days_since_listed"]
    if cfg.get("radius_km"):
        params["radius"] = cfg["radius_km"]
    if "min_price" in s:
        params["minPrice"] = s["min_price"]
    if "max_price" in s:
        params["maxPrice"] = s["max_price"]
    loc = cfg["location"]
    if s.get("path"):
        return f"{FB}/marketplace/{loc}/{s['path']}?{urlencode(params)}"
    params["query"] = s["query"]
    return f"{FB}/marketplace/{loc}/search?{urlencode(params)}"


def walk(obj, pred):
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            if pred(o):
                yield o
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def is_listing(d: dict) -> bool:
    return "marketplace_listing_title" in d and bool(d.get("id"))


def parse_price(amount, formatted: str | None):
    f = (formatted or "").strip()
    if f.lower().startswith("free"):
        return 0.0
    if amount not in (None, ""):
        try:
            return float(amount)
        except (TypeError, ValueError):
            pass
    m = PRICE_RE.search(f)
    return float(m.group(1).replace(",", "")) if m else None


def normalize(n: dict) -> dict:
    lp = n.get("listing_price") or {}
    rg = ((n.get("location") or {}).get("reverse_geocode")) or {}
    city = rg.get("city") or ((rg.get("city_page") or {}).get("display_name"))
    photo = (((n.get("primary_listing_photo") or {}).get("image")) or {}).get("uri")
    subs = [s.get("subtitle") for s in (n.get("custom_sub_titles_with_rendering_flags") or [])
            if isinstance(s, dict) and s.get("subtitle")]
    return {
        "id": str(n["id"]),
        "title": n.get("marketplace_listing_title") or n.get("custom_title") or "",
        "price": parse_price(lp.get("amount"), lp.get("formatted_amount")),
        "price_text": lp.get("formatted_amount") or "",
        "strikethrough": ((n.get("strikethrough_price") or {}).get("formatted_amount")),
        "location": ", ".join(x for x in (city, rg.get("state")) if x),
        "photo": photo,
        "subtitle": " · ".join(subs),
        "sold": bool(n.get("is_sold") or n.get("is_pending") or n.get("is_hidden")),
        "url": f"{FB}/marketplace/item/{n['id']}/",
    }


def parse_json_blob(text: str):
    """FB responses may be prefixed with for(;;); and/or be newline-delimited JSON."""
    out = []
    for line in text.splitlines() or [text]:
        line = line.strip()
        if line.startswith("for (;;);"):
            line = line[9:]
        if not line or line[0] not in "{[":
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def merge(dst: dict, item: dict):
    cur = dst.get(item["id"])
    if not cur:
        dst[item["id"]] = item
    else:  # fill blanks from the richer source
        for k, v in item.items():
            if v not in (None, "", False) and cur.get(k) in (None, "", False):
                cur[k] = v


# ---------------------------------------------------------------- page ops
async def human_pause(lo=1.2, hi=3.0):
    await asyncio.sleep(random.uniform(lo, hi))


async def dismiss_login_wall(page):
    for sel in ('div[role="dialog"] [aria-label="Close"]', '[aria-label="Close"]'):
        try:
            loc = page.locator(sel).first
            if await loc.count():
                await loc.click(timeout=1500)
                return
        except Exception:
            pass
    try:
        await page.keyboard.press("Escape")
    except Exception:
        pass


def session_problem(url: str) -> str | None:
    if "/checkpoint" in url:
        return "Facebook checkpoint (security check) — log in on your phone/PC to clear it, then refresh the session secret."
    if "/login" in url:
        return "Redirected to login — session cookie expired or missing."
    return None


async def embedded_json(page) -> list:
    try:
        blobs = await page.eval_on_selector_all(
            'script[type="application/json"]', "els => els.map(e => e.textContent)")
    except Exception:
        return []
    out = []
    for b in blobs:
        if b and "marketplace" in b:
            try:
                out.append(json.loads(b))
            except json.JSONDecodeError:
                pass
    return out


async def dom_cards(page) -> list[dict]:
    try:
        cards = await page.eval_on_selector_all(
            'a[href*="/marketplace/item/"]',
            """els => els.map(a => ({href: a.getAttribute('href'),
                                     text: a.innerText || '',
                                     img: (a.querySelector('img')||{}).src || null}))""")
    except Exception:
        return []
    out = []
    for c in cards:
        m = ITEM_RE.search(c["href"] or "")
        if not m:
            continue
        lines = [x.strip() for x in c["text"].split("\n") if x.strip()]
        price_line = next((x for x in lines if x.startswith("$") or x.lower().startswith("free")), "")
        rest = [x for x in lines if x != price_line]
        out.append({
            "id": m.group(1),
            "title": rest[0] if rest else "",
            "price": parse_price(None, price_line),
            "price_text": price_line,
            "location": rest[1] if len(rest) > 1 else "",
            "photo": c["img"],
            "subtitle": " · ".join(rest[2:]),
            "sold": False,
            "url": f"{FB}/marketplace/item/{m.group(1)}/",
        })
    return out


async def scrape_search(page, url: str, max_scrolls: int) -> tuple[dict, str | None]:
    found: dict[str, dict] = {}
    pending: list[asyncio.Task] = []

    async def on_resp(resp):
        if "/api/graphql" not in resp.url:
            return
        try:
            txt = await resp.text()
        except Exception:
            return
        if "marketplace_listing_title" not in txt:
            return
        for blob in parse_json_blob(txt):
            for n in walk(blob, is_listing):
                merge(found, normalize(n))

    handler = lambda r: pending.append(asyncio.ensure_future(on_resp(r)))
    page.on("response", handler)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        problem = session_problem(page.url)
        if problem:
            return found, problem
        await human_pause(2.5, 4.5)
        await dismiss_login_wall(page)

        for blob in await embedded_json(page):
            for n in walk(blob, is_listing):
                merge(found, normalize(n))

        for _ in range(max_scrolls):
            await page.mouse.wheel(0, random.randint(1800, 3000))
            await human_pause(1.8, 3.5)
            await dismiss_login_wall(page)

        for card in await dom_cards(page):
            merge(found, card)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        page.remove_listener("response", handler)
    return found, None


async def fetch_details(page, listing: dict) -> dict:
    """Open an item page, return {'description', 'sold', ...extra}."""
    out: dict = {}
    try:
        await page.goto(listing["url"], wait_until="domcontentloaded", timeout=45000)
        await human_pause(2.0, 3.5)
        await dismiss_login_wall(page)
        for blob in await embedded_json(page):
            for d in walk(blob, lambda d: isinstance(d.get("redacted_description"), dict)):
                txt = d["redacted_description"].get("text")
                if txt:
                    out["description"] = txt
            for n in walk(blob, is_listing):
                if str(n.get("id")) == listing["id"]:
                    norm = normalize(n)
                    out["sold"] = norm["sold"]
                    if norm["location"]:
                        out["location"] = norm["location"]
        if "description" not in out:  # crude fallback: visible text of the main pane
            try:
                txt = await page.locator('div[role="main"]').first.inner_text(timeout=3000)
                out["description"] = txt[:2500]
            except Exception:
                pass
    except Exception as e:
        out["detail_error"] = str(e)[:200]
    return out
