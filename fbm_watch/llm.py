"""Optional: have Claude judge flip potential for the top candidates."""
from __future__ import annotations

import json
import os
import re

PROMPT = """You evaluate Facebook Marketplace listings as resale ("flip") opportunities for this buyer:
{about_me}

Listing:
{listing}

Estimate realistically for the Southern California used market. Respond with ONLY a JSON object:
{{"resale_usd": <typical sale price once fixed/cleaned>,
  "fix_cost_usd": <parts + supplies estimate>,
  "fix_difficulty": <1 trivial .. 5 major/specialist>,
  "flip_score": <0-100, how good a flip for THIS buyer considering profit, effort, hauling, risk>,
  "verdict": "<one short sentence: what's likely wrong, the fix, and the catch>",
  "opener": "<first Messenger message to the seller, see rules>"}}

Rules for "opener" (written as the buyer, plain text, one short paragraph, 2-3 sentences, under 280 characters):
- Open with a simple "Hi" and confirm interest in the item by name. No exclamation marks, no emoji, no flattery.
- Ask exactly ONE specific question that someone who knows this kind of item would ask, about the
  thing that decides whether the fix is easy (e.g. bass with snapped neck: "Is it a clean break at the
  heel, or did it crack into the top too?"; car that ran when parked: "Roughly how long has it been
  sitting, and does it turn over?"). It should be easy for the seller to answer and should not imply flaws they didn't mention.
- If it helps, mention you could pick it up soon, or that you're local. Keep it relaxed and low-pressure.
- Do NOT negotiate price, make offers, mention flipping or reselling, or ask "is this still available?" by itself.
- Never invent facts about the buyer beyond the description above."""


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def rate(listings: list[dict], cfg: dict) -> dict[str, dict]:
    if not enabled() or not listings:
        return {}
    import anthropic

    client = anthropic.Anthropic()
    llm_cfg = cfg.get("llm", {})
    results: dict[str, dict] = {}
    for l in listings[: llm_cfg.get("max_per_run", 20)]:
        listing = {k: l.get(k) for k in ("title", "price_text", "subtitle", "location")}
        listing["description"] = (l.get("description") or "")[:2000]
        try:
            msg = client.messages.create(
                model=llm_cfg.get("model", "claude-haiku-5-5"),
                max_tokens=700,
                messages=[{"role": "user", "content": PROMPT.format(
                    about_me=llm_cfg.get("about_me", ""), listing=json.dumps(listing, indent=1))}],
            )
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            m = re.search(r"\{.*\}", text, re.S)
            if m:
                results[l["id"]] = json.loads(m.group(0))
        except Exception as e:  # never let the LLM step kill a run
            print(f"[llm] {l['id']}: {e}")
    return results
