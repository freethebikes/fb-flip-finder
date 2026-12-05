"""Entry point: python -m fbm_watch [--report-only]"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import llm, scoring
from .report import write_report

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "listings.json"
REPORT = ROOT / "docs" / "index.html"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"listings": {}}


def save_state(state: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))


def storage_state_file() -> str | None:
    b64 = os.environ.get("FB_STORAGE_STATE_B64", "").strip()
    if b64:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "wb") as f:
            f.write(base64.b64decode(b64))
        return path
    local = ROOT / "fb_session.json"
    return str(local) if local.exists() else None


def rescore(l: dict, cfg: dict):
    s = scoring.score_listing(l, cfg)
    l.update(score=s["score"], est_value=s["est_value"], category=s["category"], reasons=s["reasons"])
    l["final_score"] = int(l["llm"]["flip_score"]) if isinstance(l.get("llm"), dict) and "flip_score" in l["llm"] else l["score"]


async def crawl(cfg: dict, state: dict, alerts: list[str]) -> dict:
    from playwright.async_api import async_playwright
    from . import scraper

    known = state["listings"]
    for l in known.values():
        l["is_new"] = False
    run_ts = now_iso()
    found: dict[str, dict] = {}
    stats = {"searches": 0, "seen": 0, "new": 0, "details": 0, "llm": 0}

    async with async_playwright() as p:
        proxy = {"server": os.environ["FBM_PROXY"]} if os.environ.get("FBM_PROXY") else None
        browser = await p.chromium.launch(headless=True, proxy=proxy)
        ctx = await browser.new_context(
            storage_state=storage_state_file(), user_agent=UA, locale="en-US",
            timezone_id="America/Los_Angeles", viewport={"width": 1366, "height": 900})
        page = await ctx.new_page()

        searches = list(cfg["searches"])
        random.shuffle(searches)  # don't hit them in the same order every time
        for s in searches:
            label = s.get("name") or s.get("query") or s.get("path") or "custom"
            url = scraper.build_url(cfg, s)
            try:
                res, problem = await scraper.scrape_search(page, url, cfg.get("max_scrolls", 3))
            except Exception as e:
                print(f"[search] {label}: {e}")
                continue
            if problem:
                alerts.append(problem)
                print(f"[session] {problem}")
                break
            stats["searches"] += 1
            print(f"[search] {label}: {len(res)} listings")
            for item in res.values():
                item.setdefault("search", label)
                scraper.merge(found, item)
            await scraper.human_pause(4, 9)

        # merge into state
        for lid, item in found.items():
            if item.get("sold"):
                known.pop(lid, None)
                continue
            stats["seen"] += 1
            if lid in known:
                old = known[lid]
                if item.get("price") is not None and old.get("price") is not None and item["price"] < old["price"]:
                    item["prev_price"] = old["price"]
                for k, v in item.items():
                    if v not in (None, ""):
                        old[k] = v
                old["last_seen"] = run_ts
                old["is_new"] = False
            else:
                item.update(first_seen=run_ts, last_seen=run_ts, is_new=True)
                known[lid] = item
                stats["new"] += 1
            rescore(known[lid], cfg)

        # read descriptions for the most promising listings that lack one
        cands = sorted((l for l in known.values() if l.get("description") is None and not l.get("detail_done")),
                       key=lambda l: -l["score"])[: cfg.get("detail_fetch_limit", 25)]
        for l in cands:
            d = await scraper.fetch_details(page, l)
            l["detail_done"] = True
            if d.get("sold"):
                known.pop(l["id"], None)
                continue
            l.update({k: v for k, v in d.items() if v not in (None, "")})
            rescore(l, cfg)
            stats["details"] += 1
            await scraper.human_pause(3, 7)
        await browser.close()

    # optional LLM pass on the best un-rated listings
    if llm.enabled():
        todo = sorted((l for l in known.values() if "opener" not in (l.get("llm") or {}) and not l.get("messaged_at") and l["score"] >= cfg.get("min_score_in_report", 35) - 10),
                      key=lambda l: -l["score"])
        for lid, verdict in llm.rate(todo, cfg).items():
            known[lid]["llm"] = verdict
            rescore(known[lid], cfg)
            stats["llm"] += 1
    return stats


def prune(state: dict, keep_days: int):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
    state["listings"] = {k: v for k, v in state["listings"].items() if v.get("last_seen", "") >= cutoff}


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    state = load_state()
    alerts: list[str] = []
    stats_txt = "report only"

    if "--report-only" not in sys.argv:
        stats = asyncio.run(crawl(cfg, state, alerts))
        stats_txt = (f"{stats['searches']} searches · {stats['seen']} listings · {stats['new']} new · "
                     f"{stats['details']} read in detail" + (f" · {stats['llm']} rated by Claude" if stats["llm"] else ""))
        state["last_run"] = {"at": now_iso(), "stats": stats_txt, "alerts": alerts}
        if not stats["searches"] and not alerts:
            alerts.append("No searches completed — Facebook may be blocking this IP. See README → 'If it gets blocked'.")
    else:
        for l in state["listings"].values():
            rescore(l, cfg)

    sent_log = ROOT / "data" / "sent.json"
    if sent_log.exists():
        for lid, rec in json.loads(sent_log.read_text()).items():
            if lid in state["listings"]:
                state["listings"][lid]["messaged_at"] = rec.get("at")
    prune(state, cfg.get("keep_days", 21))
    save_state(state)
    shown = [l for l in state["listings"].values() if l.get("final_score", 0) >= cfg.get("min_score_in_report", 35)]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    write_report(str(REPORT), shown, f"{stats_txt} · {len(shown)} in report", alerts,
                 cfg.get("github_repo", ""), cfg.get("github_branch", "main"))
    print(f"Report: {REPORT} ({len(shown)} listings)")
    if alerts:
        print("ALERTS:", *alerts, sep="\n  ")


if __name__ == "__main__":
    main()
