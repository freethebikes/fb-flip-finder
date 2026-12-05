"""Heuristic 'easy flip' scoring. Pure functions, no network."""
from __future__ import annotations

import math
import re

_YEAR_RE = re.compile(r"^\s*(19[3-9]\d|20[0-2]\d)\b")


def norm(s: str | None) -> str:
    s = (s or "").lower().replace("’", "'")
    return re.sub(r"\s+", " ", s)


def has_kw(text: str, kw: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])", text) is not None


def estimate_value(title: str, cfg: dict) -> tuple[int, str | None]:
    t = norm(title)
    best, name = 0, None
    for item in cfg.get("value_items", []):
        if any(has_kw(t, kw) for kw in item["match"]) and item["value"] > best:
            best, name = item["value"], item["name"]
    if not best and _YEAR_RE.match(t):
        best, name = cfg.get("vehicle_year_value", 3500), "vehicle"
    return best, name


def score_listing(l: dict, cfg: dict) -> dict:
    """Returns {'score', 'est_value', 'category', 'reasons'}."""
    title = norm(l.get("title"))
    text = title + " \n " + norm(l.get("description"))
    price = l.get("price")
    reasons: list[str] = []
    score = 0.0

    est, cat = estimate_value(l.get("title", ""), cfg)
    if est:
        reasons.append(f"{cat} ≈ ${est:,}")
        if price is not None:
            margin = est - price
            if margin <= 0:
                score -= 10
                reasons.append("priced at/above typical value")
            else:
                score += max(0.0, min(45.0, 15 * math.log10(margin) - 15))
                score += 25 * max(0.0, 1 - price / est)

    if price == 0:
        score += 10
        reasons.append("FREE")

    fix = 0
    for sig in cfg.get("fix_signals", []):
        if has_kw(text, sig["kw"]):
            fix += sig["pts"]
            reasons.append(f"“{sig['kw']}”")
    score += min(fix, 30)

    for flag in cfg.get("red_flags", []):
        if has_kw(text, flag["kw"]):
            score -= flag["pts"]
            reasons.append(f"⚠ {flag['kw']}")

    if l.get("prev_price") is not None and price is not None and price < l["prev_price"]:
        score += 5
        reasons.append(f"price drop from ${l['prev_price']:,.0f}")

    if not est:
        score *= 0.75  # unknown value: trust it less

    return {"score": round(max(0.0, min(100.0, score))), "est_value": est or None,
            "category": cat, "reasons": reasons}
