"""Run ONCE on your own computer to capture a logged-in Facebook session.

    pip install playwright pyyaml && python -m playwright install chromium
    python save_session.py

A browser opens; log in to Facebook (finish any 2FA), then come back here and
press Enter. Writes fb_session.json and fb_session.b64.txt — paste the .b64
contents into a GitHub secret named FB_STORAGE_STATE_B64. Never commit either file.
"""
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    ctx = browser.new_context(locale="en-US", timezone_id="America/Los_Angeles")
    page = ctx.new_page()
    page.goto("https://www.facebook.com/login")
    input("Log in in the browser window, open Marketplace once, then press Enter here… ")
    ctx.storage_state(path="fb_session.json")
    browser.close()

raw = Path("fb_session.json").read_bytes()
Path("fb_session.b64.txt").write_text(base64.b64encode(raw).decode())
print("Saved fb_session.json and fb_session.b64.txt")
