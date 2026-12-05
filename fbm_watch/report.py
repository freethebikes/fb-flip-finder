"""Self-contained HTML report."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone

TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Flip Finder — Marketplace</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1b;--mute:#6b6a65;--line:#e4e2dc;--acc:#0b7a5c;--warn:#b54708;--chip:#efede7}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--ink:#ecebe6;--mute:#9b9a93;--line:#2e2e2b;--acc:#3fc29a;--warn:#f59e5b;--chip:#2a2a27}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}
header{padding:20px 16px 8px;max-width:1200px;margin:auto}
h1{margin:0 0 4px;font-size:22px}.meta{color:var(--mute);font-size:13px}
.alert{margin:10px 0;padding:10px 12px;border:1px solid var(--warn);color:var(--warn);border-radius:8px}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
.controls input,.controls select{padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);font:inherit}
.controls input{flex:1;min-width:180px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;padding:8px 16px 40px;max-width:1200px;margin:auto}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column;text-decoration:none;color:inherit}
.card:hover{border-color:var(--acc)}
.img{aspect-ratio:4/3;background:var(--chip) center/cover no-repeat;position:relative}
.score{position:absolute;top:8px;left:8px;background:var(--acc);color:#fff;font-weight:700;border-radius:999px;padding:2px 10px;font-size:14px}
.new{position:absolute;top:8px;right:8px;background:#111;color:#fff;border-radius:999px;padding:2px 8px;font-size:12px}
.body{padding:10px 12px 12px;display:flex;flex-direction:column;gap:6px}
.title{font-weight:600}
.price{font-size:18px;font-weight:700}.price s{color:var(--mute);font-weight:400;font-size:14px;margin-left:6px}
.est{color:var(--acc);font-size:13px;font-weight:600}
.sub{color:var(--mute);font-size:13px}
.verdict{font-size:13px;border-left:3px solid var(--acc);padding-left:8px}
.chips{display:flex;flex-wrap:wrap;gap:4px}.chip{background:var(--chip);border-radius:6px;padding:1px 6px;font-size:12px}
.chip.w{color:var(--warn)}
a.title{color:inherit;text-decoration:none}a.title:hover{text-decoration:underline}
.new.sent{background:var(--acc)}
.msg{border-top:1px solid var(--line);padding-top:8px;margin-top:2px}
.msg summary{cursor:pointer;font-size:13px;font-weight:600;color:var(--mute)}
.msg textarea{width:100%;margin-top:6px;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);font-family:inherit;font-size:13px;line-height:1.4;resize:vertical}
.btns{display:flex;gap:6px;margin-top:6px}
.btns button{flex:1;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:inherit;font-size:13px;font-weight:600;cursor:pointer}
.btns button.primary{background:var(--acc);border-color:var(--acc);color:#fff}
.btns button:disabled{opacity:.5}
.status{font-size:12px;color:var(--mute);margin-top:4px}.status a{color:var(--acc)}
.empty{grid-column:1/-1;text-align:center;color:var(--mute);padding:40px}
</style></head><body>
<header>
<h1>Flip Finder</h1>
<div class="meta">Updated __UPDATED__ · __STATS__</div>
__ALERTS__
<div class="controls">
<input id="q" placeholder="Filter (e.g. bass, free, motorcycle)…">
<select id="sort"><option value="score">Best flip</option><option value="new">Newest found</option><option value="price">Lowest price</option><option value="profit">Biggest est. profit</option></select>
<select id="min"><option value="0">All scores</option><option value="50" selected>50+</option><option value="65">65+</option><option value="80">80+</option></select>
</div></header>
<main id="grid"></main>
<script>
const DATA = __DATA__;
const GH_REPO = __GH_REPO__, GH_BRANCH = __GH_BRANCH__;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const money = v => v == null ? '?' : (v === 0 ? 'FREE' : '$' + Math.round(v).toLocaleString());
function profit(d){ const r = d.llm?.resale_usd ?? d.est_value; return r == null || d.price == null ? -1 : r - d.price - (d.llm?.fix_cost_usd ?? 0); }
function render(){
  const q = $('#q').value.toLowerCase().trim(), min = +$('#min').value, sort = $('#sort').value;
  let rows = DATA.filter(d => d.final_score >= min && (!q || (d.title + ' ' + (d.category||'') + ' ' + d.reasons.join(' ') + ' ' + (d.price === 0 ? 'free' : '')).toLowerCase().includes(q)));
  rows.sort(sort === 'new' ? (a,b) => b.first_seen.localeCompare(a.first_seen)
          : sort === 'price' ? (a,b) => (a.price ?? 1e9) - (b.price ?? 1e9)
          : sort === 'profit' ? (a,b) => profit(b) - profit(a)
          : (a,b) => b.final_score - a.final_score);
  $('#grid').innerHTML = rows.length ? rows.map(d => {
    const resale = d.llm?.resale_usd ?? d.est_value;
    const p = profit(d);
    const sent = d.messaged_at || SENT[d.id];
    return `<div class="card">
      <a href="${esc(d.url)}" target="_blank" rel="noopener" class="img" style="background-image:url('${esc(d.photo||'')}')">
        <span class="score">${d.final_score}</span>${sent ? '<span class="new sent">MESSAGED</span>' : d.is_new ? '<span class="new">NEW</span>' : ''}</a>
      <div class="body">
        <div class="price">${money(d.price)}${d.strikethrough ? `<s>${esc(d.strikethrough)}</s>` : ''}</div>
        <a class="title" href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.title)}</a>
        ${resale ? `<div class="est">Resale ≈ ${money(resale)}${p > 0 ? ` · est. profit ${money(p)}` : ''}${d.llm?.fix_difficulty ? ` · fix ${d.llm.fix_difficulty}/5` : ''}</div>` : ''}
        ${d.llm?.verdict ? `<div class="verdict">${esc(d.llm.verdict)}</div>` : ''}
        <div class="chips">${d.reasons.map(r => `<span class="chip${r.startsWith('⚠') ? ' w' : ''}">${esc(r)}</span>`).join('')}</div>
        <div class="sub">${esc([d.location, d.subtitle].filter(Boolean).join(' · '))}</div>
        <div class="sub">Found ${esc(new Date(d.first_seen).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}))} · via “${esc(d.search)}”</div>
        ${d.llm?.opener ? `<details class="msg"${sent ? '' : ' open'}><summary>${sent ? 'Messaged ' + esc(new Date(sent).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'})) : 'First message'}</summary>
          <textarea id="m-${esc(d.id)}" rows="5">${esc(d.llm.opener)}</textarea>
          <div class="btns"><button onclick="copyOpen('${esc(d.id)}')">Copy &amp; open</button>
          <button class="primary" onclick="sendMsg('${esc(d.id)}', this)">Send</button></div>
          <div class="status" id="s-${esc(d.id)}"></div></details>` : ''}
      </div></div>`;
  }).join('') : '<div class="empty">Nothing above this score yet.</div>';
}

// ---- messaging -------------------------------------------------------
const LS = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };
let SENT = {}; try { SENT = JSON.parse(LS('fbm_sent') || '{}'); } catch (e) {}
function repoName(){
  if (GH_REPO) return GH_REPO;
  const m = location.hostname.match(/^([^.]+)\\.github\\.io$/);
  return m ? m[1] + '/' + location.pathname.split('/')[1] : null;
}
async function copyOpen(id){
  const d = DATA.find(x => x.id === id), ta = document.getElementById('m-' + id);
  try { await navigator.clipboard.writeText(ta.value); } catch (e) { ta.select(); document.execCommand('copy'); }
  document.getElementById('s-' + id).textContent = 'Copied. Tap “Message” on the listing and paste.';
  window.open(d.url, '_blank');
}
async function sendMsg(id, btn){
  const st = document.getElementById('s-' + id), msg = document.getElementById('m-' + id).value.trim();
  const repo = repoName();
  if (!repo) { st.textContent = 'Set github_repo in config.yaml to enable Send.'; return; }
  if (SENT[id] && !confirm('You already messaged this seller. Send again?')) return;
  if (!confirm('Send this message to the seller from your Facebook account?\\n\\n' + msg)) return;
  let tok = LS('fbm_gh_token');
  if (!tok) { tok = prompt('GitHub fine-grained token with "Actions: write" on ' + repo + ' (stored only in this browser):'); if (!tok) return; LS('fbm_gh_token', tok.trim()); }
  btn.disabled = true; st.textContent = 'Queuing…';
  const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/send-message.yml/dispatches`, {
    method: 'POST', headers: {Authorization: 'Bearer ' + LS('fbm_gh_token'), Accept: 'application/vnd.github+json'},
    body: JSON.stringify({ref: GH_BRANCH, inputs: {listing_id: id, message: msg}})});
  if (r.status === 204) {
    SENT[id] = new Date().toISOString(); LS('fbm_sent', JSON.stringify(SENT));
    st.innerHTML = `Queued ✓ Sends in ~1–2 min. <a href="https://github.com/${repo}/actions/workflows/send-message.yml" target="_blank">Watch it</a>`;
  } else {
    if (r.status === 401 || r.status === 403) LS('fbm_gh_token', '');
    st.textContent = 'GitHub said ' + r.status + (r.status === 401 ? ' (bad token, you’ll be asked again)' : '') + '.';
    btn.disabled = false;
  }
}
['#q','#sort','#min'].forEach(s => $(s).addEventListener('input', render));
render();
</script></body></html>"""


def write_report(path: str, listings: list[dict], stats: str, alerts: list[str],
                 gh_repo: str = "", gh_branch: str = "main"):
    data = json.dumps(listings, ensure_ascii=False).replace("</", "<\\/")
    alert_html = "".join(f'<div class="alert">{html.escape(a)}</div>' for a in alerts)
    updated = datetime.now(timezone.utc).astimezone().strftime("%b %d, %Y %H:%M %Z")
    out = (TEMPLATE.replace("__GH_REPO__", json.dumps(gh_repo or None))
           .replace("__GH_BRANCH__", json.dumps(gh_branch or "main"))
           .replace("__DATA__", data).replace("__ALERTS__", alert_html)
           .replace("__UPDATED__", html.escape(updated)).replace("__STATS__", html.escape(stats)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
