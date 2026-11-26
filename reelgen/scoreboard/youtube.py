"""YouTube numbers from YouTube Studio: a script run inside a signed-in Studio tab reads the channel's Shorts through
Studio's own reports, and hands them to the studio.

The script (`snippet`) asks Studio's internal API, signed the way Studio's own page signs it, for:
- the channel's Shorts (`creator/list_creator_videos`);
- each Short's totals since it was published (`yta_web/join`: VIEWS, EXTERNAL_VIEWS, SHARINGS, RATINGS_LIKES, COMMENTS,
  SHORTS_FEED_IMPRESSIONS_VTR, AVERAGE_WATCH_TIME, AVERAGE_WATCH_PERCENTAGE, SUBSCRIBERS_NET_CHANGE);
- each Short's retention: AUDIENCE_WATCH_RELATIVE and organic AUDIENCE_RELATIVE over AUDIENCE_INDEX (100 points), the
  same report Studio's Engagement tab draws, so nothing is digitised.
It only reads. It then opens the studio's import page (`/api/scoreboard/youtube/import#<data>`), which posts the data
to `record_import`. A page on studio.youtube.com can't call localhost itself (Chrome's local-network rules), and
Claude in Chrome's script results are cut at ~1,000 characters, so the data travels in the import page's URL fragment
(never sent to any server but ours).

Two ways to run it: Claude in Chrome (the "Refresh YouTube" task, `run_refresh_task`, in the right browser) or the
creator's own bookmark (`bookmarklet`).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from reelgen.scoreboard import store

SNIPPET_VERSION = 1
MAX_VIDEOS = 30          # newest Shorts read per run
MAX_DAYS = 180           # and only those published in this many days

_JS = r"""
(async () => {
  const STUDIO = __STUDIO__, EXPECT = __EXPECT__, HANDOFF = __HANDOFF__, VERSION = __VERSION__, MAX_VIDEOS = __MAX_VIDEOS__, MAX_DAYS = __MAX_DAYS__;
  const METRICS = ['VIEWS', 'EXTERNAL_VIEWS', 'SHARINGS', 'RATINGS_LIKES', 'COMMENTS', 'SHORTS_FEED_IMPRESSIONS_VTR',
                   'AVERAGE_WATCH_TIME', 'AVERAGE_WATCH_PERCENTAGE', 'SUBSCRIBERS_NET_CHANGE'];
  let box = null;
  const say = (text) => {
    try {
      if (!box) { box = document.createElement('div'); box.style.cssText = 'position:fixed;z-index:99999;right:16px;bottom:16px;max-width:360px;padding:12px 14px;border-radius:8px;background:#111;color:#fff;font:14px system-ui;box-shadow:0 4px 16px #0006'; document.body.appendChild(box); }
      box.textContent = 'ReelGen: ' + text;
    } catch (e) {}
  };
  if (location.hostname !== 'studio.youtube.com' || typeof ytcfg === 'undefined') {
    const m = 'Open YouTube Studio (studio.youtube.com) for the channel first, then run this again.';
    try { alert(m); } catch (e) {}
    return 'ERROR ' + m;
  }
  const sha1 = async (s) => [...new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(s)))].map(x => x.toString(16).padStart(2, '0')).join('');
  const cookie = (n) => { const m = document.cookie.split(';').map(s => s.trim()).find(s => s.startsWith(n + '=')); return m ? decodeURIComponent(m.slice(n.length + 1)) : null; };
  const auth = async () => {
    const ts = Math.floor(Date.now() / 1000), parts = [];
    for (const [name, c] of [['SAPISIDHASH', 'SAPISID'], ['SAPISID1PHASH', '__Secure-1PAPISID'], ['SAPISID3PHASH', '__Secure-3PAPISID']]) {
      const v = cookie(c); if (v) parts.push(name + ' ' + ts + '_' + await sha1(ts + ' ' + v + ' ' + location.origin));
    }
    return parts.join(' ');
  };
  const call = async (path, body) => {
    const r = await fetch('/youtubei/v1/' + path + '?alt=json&key=' + ytcfg.get('INNERTUBE_API_KEY'), {
      method: 'POST', credentials: 'include',
      headers: {'Content-Type': 'application/json', 'Authorization': await auth(), 'X-Goog-AuthUser': String(ytcfg.get('SESSION_INDEX') ?? 0),
                'X-Origin': location.origin, 'X-Goog-Visitor-Id': ytcfg.get('VISITOR_DATA'),
                'X-YouTube-Client-Name': String(ytcfg.get('INNERTUBE_CONTEXT_CLIENT_NAME')),
                'X-YouTube-Client-Version': ytcfg.get('INNERTUBE_CONTEXT_CLIENT_VERSION'),
                'X-YouTube-Delegation-Context': ytcfg.get('INNERTUBE_CONTEXT_SERIALIZED_DELEGATION_CONTEXT')},
      body: JSON.stringify({context: JSON.parse(JSON.stringify(ytcfg.get('INNERTUBE_CONTEXT'))), ...body})});
    if (!r.ok) throw new Error(path + ' answered ' + r.status);
    return r.json();
  };
  const ctxUser = (ytcfg.get('INNERTUBE_CONTEXT') || {}).user || {};
  const fromPath = (location.pathname.match(/\/channel\/(UC[\w-]{22})/) || [])[1];
  const channel = fromPath || (ctxUser.delegationContext || {}).externalChannelId || ytcfg.get('CHANNEL_ID');
  if (!channel) return 'ERROR no channel open in YouTube Studio';
  if (EXPECT && channel !== EXPECT) { say('this Studio tab shows another channel; nothing was read.'); return 'ERROR WRONG_CHANNEL'; }
  try {
    say('reading the Shorts list...');
    const list = await call('creator/list_creator_videos', {
      filter: {and: {operands: [{channelIdIs: {value: channel}}, {contentTypeIs: {value: 'CREATOR_CONTENT_TYPE_SHORTS'}}]}},
      order: 'VIDEO_ORDER_DISPLAY_TIME_DESC', pageSize: MAX_VIDEOS,
      mask: {videoId: true, title: true, lengthSeconds: true, timePublishedSeconds: true, privacy: true}});
    const cutoff = Date.now() / 1000 - MAX_DAYS * 86400;
    const vids = (list.videos || []).filter(v => v.privacy === 'VIDEO_PRIVACY_PUBLIC' && Number(v.timePublishedSeconds) > cutoff);
    const ptDay = (ms) => Number(new Date(ms).toLocaleDateString('en-CA', {timeZone: 'America/Los_Angeles'}).replaceAll('-', ''));
    const end = ptDay(Date.now() + 86400000);
    const one = (col) => { for (const k of ['counts', 'percentages', 'milliseconds', 'seconds', 'values']) { const o = col[k]; if (o) return o.total ?? (o.values || [])[0] ?? null; } return null; };
    const series = (res) => { const c = (((res || {}).resultTable || {}).metricColumns || [])[0]; const o = c && (c.percentages || c.counts); return o && o.values && o.values.length === 100 ? o.values.map(x => Math.round(x * 10) / 10) : null; };
    const out = [];
    for (let i = 0; i < vids.length; i += 4) {
      const chunk = vids.slice(i, i + 4), nodes = [];
      chunk.forEach((v, j) => {
        const restricts = [{dimension: {type: 'VIDEO'}, inValues: [v.videoId]}];
        const base = {restricts, timeRange: {dateIdRange: {inclusiveStart: ptDay(Number(v.timePublishedSeconds) * 1000 - 86400000), exclusiveEnd: end}},
                      currency: 'USD', returnDataInNewFormat: true, limitedToBatchedData: false};
        const byIndex = {dimensions: [{type: 'AUDIENCE_INDEX'}], orders: [{dimension: {type: 'AUDIENCE_INDEX'}, direction: 'ANALYTICS_ORDER_DIRECTION_ASC'}]};
        nodes.push({key: j + '__T', value: {query: {...base, dimensions: [], orders: [], metrics: METRICS.map(t => ({type: t, includeTotal: true}))}}});
        nodes.push({key: j + '__C', value: {query: {...base, ...byIndex, metrics: [{type: 'AUDIENCE_WATCH_RELATIVE'}]}}});
        nodes.push({key: j + '__R', value: {query: {...base, ...byIndex, restricts: [...restricts, {dimension: {type: 'AUDIENCE_TYPE'}, inValues: ['ORGANIC']}], metrics: [{type: 'AUDIENCE_RELATIVE'}]}}});
      });
      say('reading Shorts ' + (i + 1) + '-' + (i + chunk.length) + ' of ' + vids.length + '...');
      const res = await call('yta_web/join', {nodes, connectors: []});
      const got = {};
      for (const r of res.results || []) got[r.key] = r.value;
      chunk.forEach((v, j) => {
        const t = {};
        for (const col of (((got[j + '__T'] || {}).resultTable || {}).metricColumns || [])) t[col.metric.type] = one(col);
        out.push({id: v.videoId, title: v.title || '', published_at: new Date(Number(v.timePublishedSeconds) * 1000).toISOString(),
                  length_s: Number(v.lengthSeconds) || null, views: t.EXTERNAL_VIEWS ?? null, engaged_views: t.VIEWS ?? null,
                  likes: t.RATINGS_LIKES ?? null, comments: t.COMMENTS ?? null, shares: t.SHARINGS ?? null,
                  subs: t.SUBSCRIBERS_NET_CHANGE ?? null, stayed_pct: t.SHORTS_FEED_IMPRESSIONS_VTR ?? null,
                  avg_view_s: t.AVERAGE_WATCH_TIME == null ? null : Math.round(t.AVERAGE_WATCH_TIME / 100) / 10,
                  avg_pct: t.AVERAGE_WATCH_PERCENTAGE ?? null, curve: series(got[j + '__C']), rel: series(got[j + '__R'])});
      });
    }
    const payload = {kind: 'reelgen-youtube', v: VERSION, yt_channel_id: channel, browser: navigator.userAgent.includes('Edg/') ? 'edge' : 'chrome',
                     read_at: new Date().toISOString(), videos: out};
    if (HANDOFF === 'chunks') {
      const text = JSON.stringify({...payload, yt_channel_id: 'EXPECTED'}), size = 700, n = Math.ceil(text.length / size);
      window.__reelgenChunk = (i) => 'C' + i + '/' + n + ' ' + text.slice(i * size, (i + 1) * size);
      say('read ' + out.length + ' Shorts; Claude is copying them to the studio...');
      return 'READY ' + n;
    }
    const url = STUDIO + '/api/scoreboard/youtube/import#' + encodeURIComponent(JSON.stringify(payload));
    say('read ' + out.length + ' Shorts; handing them to the studio...');
    const w = window.open(url, '_blank');
    if (!w) location.href = url;
    return 'SENT ' + out.length + ' Shorts';
  } catch (e) {
    say('could not read: ' + e.message);
    return 'ERROR ' + e.message;
  }
})()
"""


def snippet(origin: str, expect: str | None = None, handoff: str = "page") -> str:
    """The script for a YouTube Studio tab. `origin` is the studio's web address (http://localhost:4100), `expect` a
    channel id it must find open (the refresh task passes it; the bookmark reads whichever channel is open).
    handoff "page": the script opens the studio's import page with the data; "chunks" (the refresh task): it keeps the
    data in the page and `window.__reelgenChunk(i)` returns it 700 characters at a time ("C<i>/<n> <text>"), so it
    also works from a browser on another computer, where localhost isn't this studio."""
    if handoff not in ("page", "chunks") or (handoff == "chunks" and not expect):
        raise store.ScoreError("handoff is page, or chunks with an expected channel")
    if not re.match(r"^https?://[\w.\-]+(:\d+)?$", origin or ""):
        raise store.ScoreError("The studio address looks like http://localhost:4100")
    if expect is not None and not re.match(r"^UC[\w-]{22}$", expect):
        raise store.ScoreError("A YouTube channel id starts with UC and has 24 characters")
    js = (_JS.replace("__STUDIO__", json.dumps(origin)).replace("__EXPECT__", json.dumps(expect))
          .replace("__HANDOFF__", json.dumps(handoff))
          .replace("__VERSION__", str(SNIPPET_VERSION)).replace("__MAX_VIDEOS__", str(MAX_VIDEOS))
          .replace("__MAX_DAYS__", str(MAX_DAYS)))
    return "\n".join(line.strip() for line in js.strip().splitlines() if line.strip())


def bookmarklet(origin: str) -> str:
    """The same script as a bookmark the creator can drag to the bookmarks bar."""
    js = " ".join(snippet(origin).splitlines())
    return "javascript:" + quote(js, safe="()[]{}=;:,.'!*/+-_?<>|&@$~ ")


# ------------------------------------------------------------------------------------------------- recording a read


def _num(v: Any, kind: type = float) -> Any:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if x != x:   # NaN
        return None
    return int(round(x)) if kind is int else round(x, 2)


def _curve(v: Any) -> list[float] | None:
    if not isinstance(v, list) or len(v) != 100:
        return None
    out = [_num(x) for x in v]
    return None if any(x is None for x in out) else out


def _video(v: dict[str, Any]) -> dict[str, Any] | None:
    vid = v.get("id") if isinstance(v, dict) else None
    if not isinstance(vid, str) or not re.match(r"^[A-Za-z0-9_-]{11}$", vid):
        return None
    return {"id": vid, "title": str(v.get("title") or "")[:300], "published_at": v.get("published_at") or None,
            "length_s": _num(v.get("length_s")), "views": _num(v.get("views"), int),
            "engaged_views": _num(v.get("engaged_views"), int), "likes": _num(v.get("likes"), int),
            "comments": _num(v.get("comments"), int), "shares": _num(v.get("shares"), int),
            "subs": _num(v.get("subs"), int), "stayed_pct": _num(v.get("stayed_pct")),
            "avg_view_s": _num(v.get("avg_view_s")), "avg_pct": _num(v.get("avg_pct")),
            "curve": _curve(v.get("curve")), "rel": _curve(v.get("rel"))}


def channel_for(yt_channel_id: str) -> str:
    """The studio channel whose scoreboard settings carry this YouTube channel id."""
    for c in store.channels():
        if store.settings(c["id"])["youtube"]["channel_id"] == yt_channel_id:
            return c["id"]
    raise store.ScoreError(f"The YouTube channel {yt_channel_id} isn't set on any channel's scoreboard yet: add it under "
                     "Refresh YouTube > YouTube settings, then run the script again")


def record_import(payload: dict[str, Any], via: str = "studio-snippet") -> dict[str, Any]:
    """Save the script's payload as one YouTube read of the channel it belongs to."""
    if not isinstance(payload, dict) or payload.get("kind") != "reelgen-youtube":
        raise store.ScoreError("That isn't a ReelGen YouTube read")
    if payload.get("v") != SNIPPET_VERSION:
        raise store.ScoreError("The script is out of date: copy it again from the scoreboard")
    ytc = payload.get("yt_channel_id")
    if not isinstance(ytc, str) or not re.match(r"^UC[\w-]{22}$", ytc):
        raise store.ScoreError("The read doesn't say which YouTube channel it came from")
    cid = channel_for(ytc)
    videos = [x for x in (_video(v) for v in payload.get("videos") or []) if x]
    browser = payload.get("browser") if payload.get("browser") in store.BROWSERS else None
    want = store.settings(cid)["youtube"]["browser"]
    notes = f"Read in {browser}, but this channel is set to {want}." if want and browser and want != browser else ""
    taken = {r["id"] for r in store.yt_reads(cid)}
    read = {"id": store.new_read_id(datetime.now(), taken), "channel": cid, "read_at": store.now_iso(),
            "via": via, "browser": browser, "yt_channel_id": ytc, "notes": notes, "videos": videos}
    store.save_yt_read(cid, read)
    try:
        name = store.channel(cid)["name"]
    except KeyError:
        name = cid
    return {"channel": cid, "channel_name": name, "read_id": read["id"], "videos": len(videos)}


IMPORT_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReelGen: YouTube read</title>
<style>body{font:16px/1.5 system-ui,sans-serif;margin:48px auto;max-width:600px;padding:0 16px;color:#111;background:#fff}
@media (prefers-color-scheme:dark){body{color:#eee;background:#111}a{color:#8ab4ff}}</style></head>
<body><h1 id="h">Saving the YouTube numbers...</h1><p id="msg"></p>
<script>
(async () => {
  const h = document.getElementById('h'), msg = document.getElementById('msg');
  const raw = location.hash.length > 1 ? decodeURIComponent(location.hash.slice(1)) : '';
  if (!raw) { h.textContent = 'Nothing to save'; msg.textContent = 'Open this page from the ReelGen script on YouTube Studio.'; return; }
  history.replaceState(null, '', location.pathname);
  try {
    const r = await fetch('/api/scoreboard/youtube/import', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: raw});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || ('the studio answered ' + r.status));
    h.textContent = 'YouTube numbers saved';
    const a = document.createElement('a');
    a.href = '/scoreboard?channel=' + encodeURIComponent(j.channel);
    a.textContent = 'Open the scoreboard';
    msg.textContent = j.videos + ' Shorts saved for ' + j.channel_name + '. ';
    msg.appendChild(a);
    if (window.opener) {   // opened by the script on YouTube Studio: close this tab and leave Studio as it was
      msg.appendChild(document.createTextNode('. This tab closes itself.'));
      setTimeout(() => window.close(), 3000);
    } else {
      msg.appendChild(document.createTextNode('. You can close this tab.'));
    }
  } catch (e) {
    h.textContent = 'Could not save the YouTube numbers';
    msg.textContent = e.message;
  }
})();
</script></body></html>
"""


# ------------------------------------------------------------------------------------- the "Refresh YouTube" task

REFRESH_MODEL = "claude-sonnet-5-5"
REFRESH_TIMEOUT = 420
NO_BROWSER_HELP = ("Claude in Chrome isn't available to the studio's background jobs here (their Claude login can't use "
                   "the browser). Use \"Read it yourself\": open YouTube Studio in {browser} and click the ReelGen "
                   "bookmark. To let background jobs use the browser, run `claude` once in a terminal and log in "
                   "with /login.")


def start_refresh(cid: str, origin: str = "http://localhost:4100"):
    """Start the background task that reads this channel's YouTube Studio through Claude in Chrome."""
    from reelgen.studio import tasks   # noqa: PLC0415
    s = store.settings(cid)["youtube"]
    if not s["channel_id"] or not s["browser"]:
        raise store.ScoreError("Set this channel's YouTube channel id and browser first (YouTube settings)")
    snippet(origin, s["channel_id"])   # validates
    name = store.channel(cid)["name"]
    return tasks.create("scoreboard_youtube", f"Reading YouTube for {name}", {"channel": cid, "origin": origin})


def refresh_prompt(cid: str, origin: str) -> str:
    s = store.settings(cid)["youtube"]
    want = "Google Chrome (its user agent has no \"Edg/\")" if s["browser"] == "chrome" else \
        "Microsoft Edge (its user agent has \"Edg/\")"
    check = ("(navigator.userAgent.includes('Edg/') ? 'edge' : 'chrome') + '|' + "
             f"(location.pathname.includes('{s['channel_id']}') && typeof ytcfg !== 'undefined' ? 'studio' : 'other')")
    return f"""You read YouTube Studio numbers for an automated scoreboard, using only the Claude in Chrome tools. Read only: never click, type or change anything on YouTube.

1. Call list_connected_browsers. Try the browsers one at a time, those with onThisComputer true first.
2. For a browser: select_browser with its deviceId, then tabs_context_mcp with createIfEmpty true, then tabs_create_mcp, then navigate that new tab to https://studio.youtube.com/channel/{s['channel_id']}/videos/short and wait 4 seconds (computer action wait).
3. Run javascript_tool in that tab with exactly this code:
{check}
   The right browser is {want} and must answer "{s['browser']}|studio". If the answer is different, close the tab you made and try the next browser. Never use a browser that answers otherwise.
4. In the right browser's tab, run javascript_tool with exactly this code (copy it exactly, every character, including the leading await):
await {snippet(origin, s['channel_id'], handoff="chunks")}
5. It returns "READY <n>" (or a line starting with ERROR: then reply with that line and stop).
6. Then run javascript_tool in the same tab once for each i from 0 to n-1, in order, with the code window.__reelgenChunk(i) (the number written in, e.g. window.__reelgenChunk(0)). Each answer starts with "C<i>/<n>". Don't repeat or summarise them.
7. Close the tab you created, and reply with only DONE.
If no browser was right, reply NO_BROWSER. If the Claude in Chrome tools are missing, reply NO_CHROME_TOOLS."""


_CHUNK = re.compile(r"C(\d+)/(\d+) ([^\n]*)")


def chunks_payload(texts: list[str], expected: str) -> dict[str, Any] | None:
    """Rebuild the script's data from the javascript_tool answers ("C<i>/<n> <700 characters>")."""
    parts: dict[int, str] = {}
    total = None
    for t in texts:
        m = _CHUNK.search(t or "")
        if m:
            parts[int(m.group(1))] = m.group(3)
            total = int(m.group(2))
    if total is None or sorted(parts) != list(range(total)):
        return None
    try:
        data = json.loads("".join(parts[i] for i in range(total)))
    except ValueError:
        return None
    if isinstance(data, dict) and data.get("yt_channel_id") == "EXPECTED":
        data["yt_channel_id"] = expected
    return data


def _tool_texts(stdout: str) -> tuple[list[str], list[str], str]:
    """From a stream-json run: the Claude in Chrome tools it had, every tool result's text, and its final answer."""
    tools: list[str] = []
    texts: list[str] = []
    final = ""
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            tools = [t for t in ev.get("tools") or [] if "claude-in-chrome" in t]
        elif ev.get("type") == "user":
            for block in (ev.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    c = block.get("content")
                    if isinstance(c, str):
                        texts.append(c)
                    elif isinstance(c, list):
                        texts.extend(str(x.get("text") or "") for x in c if isinstance(x, dict))
        elif ev.get("type") == "result":
            final = str(ev.get("result") or "")
    return tools, texts, final


def _clean_env() -> dict[str, str]:
    """The CLI's own login: a setup-token (CLAUDE_CODE_OAUTH_TOKEN) or API key can't use Claude in Chrome."""
    drop = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT",
            "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION")
    return {k: v for k, v in os.environ.items() if k not in drop}


def run_refresh_task(raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    cid = raw["params"]["channel"]
    origin = raw["params"].get("origin") or "http://localhost:4100"
    yt = store.settings(cid)["youtube"]
    browser = {"chrome": "Chrome", "edge": "Edge"}.get(yt["browser"] or "", "the channel's browser")
    exe = shutil.which("claude")
    if not exe:
        raise store.ScoreError("The claude command isn't installed, so Claude in Chrome can't be used. " +
                         NO_BROWSER_HELP.format(browser=browser))
    step(f"Claude is opening YouTube Studio in {browser}")
    cmd = [exe, "-p", "--chrome", "--model", cfg.get("scoreboard_youtube_model", REFRESH_MODEL),
           "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--max-turns", "60",
           "--allowedTools", "mcp__claude-in-chrome__*"]
    try:
        proc = subprocess.run(cmd, input=refresh_prompt(cid, origin), capture_output=True, text=True,
                              timeout=REFRESH_TIMEOUT, env=_clean_env(), cwd=str(store.perf_dir()))
    except subprocess.TimeoutExpired:
        raise store.ScoreError("Claude in Chrome took too long; try again or use the bookmark") from None
    tools, texts, final = _tool_texts(proc.stdout)
    if not tools or "NO_CHROME_TOOLS" in final:
        raise store.ScoreError(NO_BROWSER_HELP.format(browser=browser))
    if "NO_BROWSER" in final:
        raise store.ScoreError(f"No connected browser had this channel's YouTube Studio open in {browser}. "
                         "Sign in there, or use the bookmark.")
    errors = [t for t in texts if t.startswith("ERROR")]
    payload = chunks_payload(texts, yt["channel_id"])
    if payload is None:
        why = errors[0][:200] if errors else (final[:200] or "no answer")
        raise store.ScoreError(f"Claude couldn't bring the numbers back ({why}). Try again, or use the bookmark.")
    step("Saving the numbers")
    return record_import(payload, via="claude-in-chrome")
