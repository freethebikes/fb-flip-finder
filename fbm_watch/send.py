"""Send one Messenger message to a listing's seller.

    LISTING_ID=123 MESSAGE="Hi ..." python -m fbm_watch.send

Only ever run from an explicit button press (send-message workflow). Exits
non-zero on failure so GitHub emails you, and saves a screenshot either way.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from .__main__ import ROOT, UA, storage_state_file
from .scraper import FB, dismiss_login_wall, human_pause, session_problem

SHOT = ROOT / "send-result.png"
SENT_LOG = ROOT / "data" / "sent.json"


async def find_composer(page):
    """Return (textbox locator, uses_enter_to_send)."""
    # 1) Inline "Send seller a message" box on the item page
    inline = page.locator('div[role="main"] textarea, div[role="main"] [role="textbox"][contenteditable="true"]')
    if await inline.count():
        return inline.first, False
    # 2) Click the "Message" button, which opens a Messenger chat
    btn = page.get_by_role("button", name=re.compile(r"^(Message|Message seller|Send seller a message)$", re.I))
    if await btn.count():
        await btn.first.click(timeout=5000)
        await human_pause(2.5, 4)
        box = page.locator('[role="dialog"] [role="textbox"][contenteditable="true"], '
                           '[aria-label^="Message"][contenteditable="true"]')
        await box.first.wait_for(timeout=10000)
        # a dialog may itself have a textarea + Send button
        dlg_ta = page.locator('[role="dialog"] textarea')
        if await dlg_ta.count():
            return dlg_ta.first, False
        return box.first, True
    return None, False


async def send(listing_id: str, message: str) -> str:
    from playwright.async_api import async_playwright

    message = " ".join(message.split())  # single line: Enter would send early
    url = f"{FB}/marketplace/item/{listing_id}/"
    async with async_playwright() as p:
        proxy = {"server": os.environ["FBM_PROXY"]} if os.environ.get("FBM_PROXY") else None
        browser = await p.chromium.launch(headless=True, proxy=proxy)
        ctx = await browser.new_context(storage_state=storage_state_file(), user_agent=UA, locale="en-US",
                                        timezone_id="America/Los_Angeles", viewport={"width": 1366, "height": 900})
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await human_pause(3, 5)
            if problem := session_problem(page.url):
                raise RuntimeError(problem)
            if await page.get_by_text(re.compile(r"^(This listing is no longer available|Sold)$")).count():
                raise RuntimeError("Listing is sold or no longer available.")
            await dismiss_login_wall(page)

            box, enter_sends = await find_composer(page)
            if box is None:
                raise RuntimeError("Couldn't find a Message button. Not logged in, or Facebook changed the page.")

            await box.click()
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")  # clear the default "Is this still available?"
            await box.type(message, delay=35)
            await human_pause(0.8, 1.6)

            if enter_sends:
                await page.keyboard.press("Enter")
            else:
                send_btn = page.get_by_role("button", name=re.compile(r"^Send( message)?$", re.I))
                await send_btn.last.click(timeout=5000)
            await human_pause(3, 5)

            # Verify: the start of our text should now be visible in a chat bubble or thread
            probe = message[:40]
            ok = await page.get_by_text(probe, exact=False).count() > 0
            await page.screenshot(path=str(SHOT))
            if not ok:
                raise RuntimeError("Clicked Send but couldn't confirm the message appeared. Check send-result.png.")
            return "sent"
        except Exception:
            try:
                await page.screenshot(path=str(SHOT))
            except Exception:
                pass
            raise
        finally:
            await browser.close()


def main():
    listing_id = re.sub(r"\D", "", os.environ.get("LISTING_ID", ""))
    message = os.environ.get("MESSAGE", "").strip()
    if not listing_id or not message:
        sys.exit("LISTING_ID and MESSAGE are required")
    if len(message) > 1000:
        sys.exit("Message too long")
    log = json.loads(SENT_LOG.read_text()) if SENT_LOG.exists() else {}
    if listing_id in log and os.environ.get("FORCE") != "1":
        print(f"Already messaged {listing_id} at {log[listing_id]['at']} — sending again because you pressed the button.")
    try:
        asyncio.run(send(listing_id, message))
    except Exception as e:
        print(f"FAILED: {e}")
        sys.exit(1)
    log[listing_id] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "message": message}
    SENT_LOG.parent.mkdir(parents=True, exist_ok=True)
    SENT_LOG.write_text(json.dumps(log, indent=1, ensure_ascii=False))
    print(f"Sent to seller of {listing_id}")


if __name__ == "__main__":
    main()
