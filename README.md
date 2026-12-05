# Flip Finder: Facebook Marketplace watcher

This tool runs on GitHub Actions every 3 hours. It runs your Marketplace searches around Ventura and gives each fresh listing a score for how good an easy flip it would be (high value, low price, a cheap fix). The results go into `docs/index.html`.

## Setup (about 10 minutes)

1. **Make a private GitHub repo** and push this folder to it.
2. **Capture a Facebook session** on your own computer. This step is optional, but without it Facebook shows only a handful of results before a login wall.
   ```
   pip install playwright pyyaml && python -m playwright install chromium
   python save_session.py
   ```
   Log in when the browser opens, then press Enter in the terminal.
3. **Add repo secrets** under Settings → Secrets and variables → Actions:
   - `FB_STORAGE_STATE_B64`: the contents of `fb_session.b64.txt`
   - `ANTHROPIC_API_KEY` (optional): Claude rates the top candidates and adds estimated resale value, fix cost, a 1–5 difficulty rating and a one-line verdict. That rating replaces the keyword score.
   - `FBM_PROXY` (optional): see *If it gets blocked* below
4. **Check `location`** in `config.yaml`. Open Marketplace in a browser, set Ventura and your radius, and copy the part of the URL that comes after `/marketplace/`.
5. Go to Actions → *marketplace-flip-finder* → **Run workflow**.

**Viewing the report:** each run commits `docs/index.html` and also attaches it to the run as the `flip-report` artifact. To open it in a browser, either enable GitHub Pages from `/docs` (this needs a public repo or a paid plan) or download the artifact.

## Messaging sellers

With `ANTHROPIC_API_KEY` set, Claude writes a short first message for each top listing. The message asks one specific question, chosen to show the seller you know the item (for a bass with a snapped neck: "clean break at the heel, or did it crack into the top?"). It doesn't make an offer or ask the generic "is this still available?". You can edit the text in the card before sending.

- **Copy & open** copies the message and opens the listing. Tap *Message* and paste. Nothing is automated, so this is the zero-risk option.
- **Send** starts the `send-message` workflow, which sends the message from your Facebook account with the saved session and uploads a screenshot as proof. If the send fails, the run fails and GitHub emails you. Setup:
  1. Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new) for **this repo only** with **Actions: Read and write**.
  2. Press Send once. When it asks, paste the token. It's stored only in that browser's localStorage.
  3. If the report isn't served from GitHub Pages, set `github_repo: your-user/your-repo` in `config.yaml`.

Sent messages are recorded in `data/sent.json`, and their cards show a MESSAGED badge.

## Tuning

All tuning happens in `config.yaml`:
- `searches`: the queries to run, each with an optional `max_price`. You can also paste any Marketplace URL as `url:`.
- `value_items`: keyword → typical value once the item is working. This drives the estimated profit.
- `fix_signals` / `red_flags`: phrases that raise or lower a listing's score.

After editing, run `python -m fbm_watch --report-only` to rescore saved listings without crawling again.

## If it gets blocked

GitHub runners use datacenter IPs, and Facebook sometimes serves them login walls or checkpoints. When that happens, the report shows a banner explaining what went wrong. Fixes, easiest first:
- Refresh the session with `save_session.py` and update the secret. Cookies last weeks to months.
- Run less often by editing the cron line in the workflow.
- Set `FBM_PROXY` to a residential proxy (`http://user:pass@host:port`).
- Run it at home instead: `python -m fbm_watch` works on any machine with a scheduler (cron or Task Scheduler).

Automated scraping is against Facebook's terms, so the account you log in with could be rate-limited or restricted. Keep the schedule modest.
