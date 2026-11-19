"""S6 deterministic shell: turns plan + bible + creative layer into a HyperFrames project.

The creative layer (settings art, props, per-shot JS) comes from the model; everything that must never drift
(characters, captions, mouths, blinks, camera, transitions, dust, grain, label, audio) is built here and in
assets/kit/kit.js. See docs/compose-kit.md.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import numpy as np

from reelgen.config import ROOT
from reelgen.hello import _mulberry32, mouth_keys
from reelgen import styles
from reelgen.job import Job, StageError
from reelgen.stages.s5_plan import pose_entry, pose_geometry
from reelgen.svgkit import inline_svg, parts_info, prefix_ids

W, H = 1080, 1920


# ---------------------------------------------------------------- mouths and blinks
def _intervals(shot: dict, ch: dict) -> list[tuple[float, float]]:
    sp = ch.get("speaking")
    out: list[tuple[float, float]] = []
    if sp is True:
        out = [(shot["start"], shot["end"])]
    elif isinstance(sp, list):
        for iv in sp:
            if isinstance(iv, dict) and "start" in iv and "end" in iv:
                out.append((float(iv["start"]), float(iv["end"])))
            elif isinstance(iv, (list, tuple)) and len(iv) == 2:
                out.append((float(iv[0]), float(iv[1])))
    clipped = []
    for a, b in out:
        a, b = max(a, shot["start"]), min(b, shot["end"])
        if b > a:
            clipped.append((a, b))
    return sorted(clipped)


def mouth_tracks(plan: dict, envelope: dict) -> dict:
    """{shot_id: {char_id: [[t, state], ...]}}; absolute seconds; 0 closed / 1 half / 2 open; changes only."""
    fps = envelope.get("fps", plan.get("fps", 30))
    values = envelope["values"]
    tracks: dict = {}
    for shot in plan["shots"]:
        per: dict = {}
        for ch in shot.get("characters", []):
            events: list[list] = [[round(shot["start"], 3), 0]]
            for a, b in _intervals(shot, ch):
                i0, i1 = int(round(a * fps)), int(round(b * fps))
                seg = values[i0:i1]
                if not seg:
                    continue
                events.extend([round(i0 / fps + t, 3), s] for t, s in mouth_keys(seg, fps))
                events.append([round(i1 / fps, 3), 0])
            by_t: dict = {}
            for t, s in events:           # same instant: the last event wins
                by_t[t] = s
            out: list[list] = []
            for t in sorted(by_t):
                if out and out[-1][1] == by_t[t]:
                    continue
                out.append([t, by_t[t]])
            per[ch["id"]] = out
        tracks[shot["id"]] = per
    return tracks


def blink_times(sid: str, cid: str, start: float, end: float) -> list[float]:
    """Seeded blinks: first 0.8-3.0 s after the shot start, then gaps of 2-5 s; all inside [start, end - 0.3]."""
    rnd = _mulberry32(zlib.crc32(f"{sid}:{cid}".encode()))
    t = start + 0.8 + rnd() * 2.2
    out: list[float] = []
    while t < end - 0.3:
        out.append(round(t, 3))
        t += 2 + rnd() * 3
    return out


# ---------------------------------------------------------------- static checks of the creative layer
_JS_BANNED = [
    (r"Math\.random", "Math.random (use k.rand())"),
    (r"\bDate\b", "Date"),
    (r"\bsetTimeout\b", "setTimeout"),
    (r"\bsetInterval\b", "setInterval"),
    (r"\brequestAnimationFrame\b", "requestAnimationFrame"),
    (r"\bfetch\s*\(", "fetch("),
    (r"\bXMLHttpRequest\b", "XMLHttpRequest"),
    (r"\bimport\b", "import"),
    (r"\beval\s*\(", "eval("),
    (r"new\s+Function", "new Function"),
    (r"repeat\s*:\s*-1", "repeat: -1 (use a finite repeat)"),
    (r"</script", "</script"),
]
_ANY_BANNED = [
    (r"https?://(?!www\.w3\.org/(2000/svg|1999/xlink)[\"'])", "http(s):// URLs (network requests are not allowed)"),
    (r"@import", "@import"),
    (r"url\(\s*(?!['\"]?\s*#)", "url( that is not url(#id)"),
    (r"<img\b", "<img>"),
    (r"<script\b", "<script>"),
    (r"<iframe\b", "<iframe>"),
    (r"<video\b", "<video>"),
    (r"<audio\b", "<audio>"),
    (r"<text\b", "<text> (no text of any kind)"),
    (r"\son[a-z]+\s*=", "on*= event attribute"),
]
_RESERVED_SEL = re.compile(r"""["'`][^"'`]*?(\.flip|\.shot-in|\.shot|\.cam|\.var|\.fg-set|\.set-angle|#captions|#label)(?![\w-])""")
_TWEEN_CAM = re.compile(r"\btl\s*\.\s*(?:to|from|fromTo|set)\s*\(\s*k\s*\.\s*cam\b")


_TL_CALL = re.compile(r"\btl\s*\.\s*(to|from|fromTo|set)\s*\(")
_ACTOR_ALIAS = re.compile(r"\b(?:var|let|const)\s+(\w+)\s*=\s*(?:k\s*\.\s*actor\s*\(|k\s*\.\s*(?:all|el)\s*\(\s*['\"`][^'\"`]*\.actor)")
_XY_LIT = re.compile(r"\b([xy])\s*:\s*(['\"]?)\s*([+-]=)?\s*(-?\d+(?:\.\d+)?)\s*\2")
MAX_ACTOR_MOVE = 120


def _split_args(js: str, start: int) -> list[str]:
    """Top-level comma-separated arguments of the call whose '(' is at js[start-1]."""
    depth, cur, args, quote = 0, [], [], ""
    for i in range(start, len(js)):
        ch = js[i]
        if quote:
            cur.append(ch)
            if ch == quote and js[i - 1] != "\\":
                quote = ""
            continue
        if ch in "'\"`":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                args.append("".join(cur))
                return args
            depth -= 1
        elif ch == "," and depth == 0:
            args.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    args.append("".join(cur))
    return args


def _xy_values(vars_text: str) -> dict[str, tuple[bool, float]]:
    return {m.group(1): (m.group(3) is not None, (-1 if m.group(3) == "-=" else 1) * abs(float(m.group(4)))
                         if m.group(3) else float(m.group(4))) for m in _XY_LIT.finditer(vars_text)}


def actor_move_problems(sid: str, js: str) -> list[str]:
    """Tweens of an actor's x/y by a literal amount over MAX_ACTOR_MOVE px (the plan places characters)."""
    aliases = set(_ACTOR_ALIAS.findall(js))
    probs: list[str] = []
    for m in _TL_CALL.finditer(js):
        args = _split_args(js, m.end())
        if len(args) < 2:
            continue
        target = args[0].strip()
        is_actor = ("k.actor" in target.replace(" ", "") or ".actor" in target
                    or any(re.match(rf"{re.escape(a)}\b", target) for a in aliases))
        if not is_actor:
            continue
        vars_ = [_xy_values(a) for a in args[1:3 if m.group(1) == "fromTo" else 2]]
        for axis in ("x", "y"):
            vals = [v[axis] for v in vars_ if axis in v]
            if not vals:
                continue
            if m.group(1) == "fromTo" and len(vals) == 2 and not vals[0][0] and not vals[1][0]:
                amount = abs(vals[1][1] - vals[0][1])
            else:
                amount = max(abs(v[1]) for v in vals)
            if amount > MAX_ACTOR_MOVE:
                probs.append(f"shot {sid} js: moves an actor's {axis} by {amount:.0f} px; move characters in the plan, "
                             f"not in choreography; keep actor x/y moves within ±{MAX_ACTOR_MOVE} px "
                             f"(steps, leans, flinches)")
                break
    return probs


def _css_selectors(css: str) -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out: list[str] = []

    def walk(s: str) -> None:
        pos = 0
        while pos < len(s):
            brace = s.find("{", pos)
            if brace < 0:
                break
            head = s[pos:brace].strip()
            depth, j = 1, brace + 1
            while j < len(s) and depth:
                depth += (s[j] == "{") - (s[j] == "}")
                j += 1
            body = s[brace + 1:j - 1]
            if head.startswith("@"):
                if re.match(r"@(media|supports|container|layer)", head):
                    walk(body)
            else:
                out.extend(x.strip() for x in head.split(",") if x.strip())
            pos = j

    walk(css)
    return out


def _node_check(js: str) -> str | None:
    """Syntax-check a shot body wrapped as the kit calls it. Returns a message, or None when it parses."""
    src = "(function (tl, k) {\n" + js + "\n})"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "shot.js"
        p.write_text(src, encoding="utf-8")
        try:
            r = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
    if r.returncode == 0:
        return None
    lines = (r.stderr or "").strip().splitlines()
    line_no = None
    msg = ""
    if lines:
        m = re.search(r":(\d+)$", lines[0])
        if m:
            line_no = int(m.group(1)) - 1
    for ln in lines:
        if re.match(r"\w*Error:", ln):
            msg = ln.strip()
            break
    msg = msg or (lines[-1].strip() if lines else "syntax error")
    return f"{msg} (js line {line_no})" if line_no else msg


def _scan(where: str, text, js: bool, probs: list[str]) -> None:
    if not isinstance(text, str):
        return
    for pat, label in (_JS_BANNED if js else []) + _ANY_BANNED:
        if re.search(pat, text):
            probs.append(f"{where}: remove {label}")


def part_problems(kind: str, part_id: str, part: dict) -> list[str]:
    """Static checks for ONE creative part: a setting ({css, html}) or a shot ({props, fg, js, css?})."""
    probs: list[str] = []
    if kind == "setting":
        _scan(f"setting '{part_id}' html", part.get("html", ""), False, probs)
        _scan(f"setting '{part_id}' css", part.get("css", ""), False, probs)
        ok = re.compile(rf"^\.set-{re.escape(str(part_id))}(?![\w-])")
        for sel in _css_selectors(part.get("css", "") or ""):
            if not ok.match(sel):
                probs.append(f"setting '{part_id}' css: scope selector '{sel}' under .set-{part_id}")
    elif kind == "shot":
        sid = part_id
        _scan(f"shot {sid} props", part.get("props", ""), False, probs)
        _scan(f"shot {sid} fg", part.get("fg", ""), False, probs)
        _scan(f"shot {sid} fx", part.get("fx", ""), False, probs)
        _scan(f"shot {sid} css", part.get("css", ""), False, probs)
        js = part.get("js", "") or ""
        _scan(f"shot {sid} js", js, True, probs)
        for m in _RESERVED_SEL.finditer(js):
            probs.append(f"shot {sid} js: do not touch '{m.group(1)}' (the kit owns it)")
        if _TWEEN_CAM.search(js):
            probs.append(f"shot {sid} js: do not animate k.cam (the kit owns the camera)")
        probs += actor_move_problems(sid, js)
        err = _node_check(js)
        if err:
            probs.append(f"shot {sid} js: syntax error, {err}")
        ok = re.compile(rf"^#{re.escape(str(sid))}(?![A-Za-z0-9_])")
        for sel in _css_selectors(part.get("css", "") or ""):
            if not ok.match(sel):
                probs.append(f"shot {sid} css: scope selector '{sel}' under #{sid}")
    else:
        raise ValueError(f"unknown part kind {kind!r}")
    return probs


def static_problems(creative: dict, plan: dict) -> list[str]:
    probs: list[str] = []
    plan_shots = plan.get("shots", [])
    plan_sids = [s["id"] for s in plan_shots]
    used = {s.get("setting") for s in plan_shots}
    settings = creative.get("settings") or []
    have = [s.get("id") for s in settings]
    for sid in sorted(x for x in used if x and x not in have):
        probs.append(f"settings: add an entry for setting '{sid}', which the plan uses")
    for sid in sorted(x for x in set(have) if x not in used):
        probs.append(f"settings: remove setting '{sid}': no shot in the plan uses it")
    dup = {x for x in have if have.count(x) > 1}
    for sid in sorted(dup):
        probs.append(f"settings: setting '{sid}' appears more than once; list each once")

    shots = creative.get("shots") or []
    cshots = [s.get("id") for s in shots]
    for sid in plan_sids:
        if sid not in cshots:
            probs.append(f"shots: add an entry for shot '{sid}'")
    for sid in cshots:
        if sid not in plan_sids:
            probs.append(f"shots: remove shot '{sid}': it is not in the plan")

    for s in settings:
        probs += part_problems("setting", s.get("id"), s)
    for s in shots:
        probs += part_problems("shot", s.get("id"), s)
    _scan("css", creative.get("css", ""), False, probs)

    sid_alt = "|".join(re.escape(x) for x in plan_sids) or "s\\d+"
    global_ok = re.compile(rf"^(?:\.set-[\w-]+|#(?:{sid_alt})(?![A-Za-z0-9_]))")
    for sel in _css_selectors(creative.get("css", "") or ""):
        if not global_ok.match(sel):
            probs.append(f"css: scope selector '{sel}' under .set-<setting id> or #<shot id>")
    # de-dupe, keep order
    seen, out = set(), []
    for p in probs:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


# ---------------------------------------------------------------- assets
def _grain_png(size: int = 512, seed: int = 7) -> bytes:
    rng = np.random.default_rng(seed)
    px = np.clip(rng.normal(128, 42, (size, size)), 0, 255).astype(np.uint8)
    raw = b"".join(b"\x00" + px[y].tobytes() for y in range(size))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _dust(n: int = 36) -> str:
    rnd = _mulberry32(1337)
    out = []
    for i in range(n):
        size = 2 + rnd() * 4
        x, y = rnd() * W, 200 + rnd() * 1500
        op = 0.12 + rnd() * 0.33
        out.append(f'<i style="left:{x:.0f}px;top:{y:.0f}px;width:{size:.1f}px;height:{size:.1f}px;opacity:{op:.2f}"></i>')
    return "".join(out)


def _caption_html(plan: dict) -> str:
    out = []
    for c in plan.get("captions", []):
        words = c.get("words") or c["text"].split()
        texts = [w["w"] if isinstance(w, dict) else str(w) for w in words]
        if not texts or " ".join(texts).strip() == "":
            texts = c["text"].split()
        emph = c.get("emphasis")
        emph_set = {e.lower().strip(".,?!।…") for e in ([emph] if isinstance(emph, str) else (emph or []))}
        parts = []
        for w in texts:
            core = w.lower().strip(".,?!।…")
            esc = html.escape(w)
            parts.append(f'<span class="w em"><i></i>{esc}</span>' if core and core in emph_set
                         else f'<span class="w">{esc}</span>')
        out.append(f'<div class="slot" id="{c["id"]}"><span class="cap" id="{c["id"]}-t">{" ".join(parts)}</span></div>')
    return "\n      ".join(out)


CSS = """
  @font-face { font-family: "ReelCaption"; src: url("assets/fonts/__ROMAN__"); font-weight: 200 800; }
  @font-face { font-family: "ReelHead"; src: url("assets/fonts/__ROMAN__"); font-weight: 200 800; }
  @font-face { font-family: "ReelHand"; src: url("assets/fonts/__HAND__"); font-weight: 400 700; }
  @font-face { font-family: "ReelDeva"; src: url("assets/fonts/__DEVA__"); font-weight: 100 900; }
  html, body { margin:0; width:1080px; height:1920px; overflow:hidden; background:__GROUND__; }
  #root { position:absolute; left:0; top:0; width:1080px; height:1920px; overflow:hidden; background:__GROUND__; }
  #shots { position:absolute; inset:0; }
  .shot { position:absolute; inset:0; overflow:hidden; }
  .shot-in, .cam { position:absolute; inset:0; }
  .set { position:absolute; inset:-10%; }
  .actors, .props, .fg { position:absolute; inset:0; pointer-events:none; }
  .actor { position:absolute; }
  .flip { position:absolute; inset:0; }
  .flip.left { transform:scaleX(-1); }
  .actor svg { display:block; overflow:visible; }
  .actor.rim svg { filter: drop-shadow(0 0 2px __ACCENT_RIM_STRONG__) drop-shadow(0 0 10px __ACCENT_RIM__); }
  .set.set-angle { inset:auto; left:-108px; top:-192px; width:1296px; height:2304px; }
  .set.set-angle > svg { display:block; width:100%; height:100%; }
  .fg-set { position:absolute; left:-108px; top:-192px; width:1296px; height:2304px; pointer-events:none; }
  .fg-set > svg { display:block; width:100%; height:100%; }
  .fx, .cont { position:absolute; inset:0; pointer-events:none; }
  .fg.fg-edge { clip-path:polygon(0% 0%,18% 0%,18% 100%,0% 100%,0% 0%,82% 0%,82% 100%,100% 100%,100% 0%,82% 0%); }
  .var { position:absolute; inset:0; }
  .prop { position:absolute; }
  .prop svg { display:block; overflow:visible; }
  .probe { position:absolute; left:0; top:0; width:100px; height:100px; opacity:0; pointer-events:none; }
  #flash { position:absolute; inset:0; background:#fff; opacity:0; pointer-events:none; }
  #dust { position:absolute; inset:0; pointer-events:none; }
  #dust i { position:absolute; border-radius:50%; background:#fff1d6; }
  #grain { position:absolute; inset:0; pointer-events:none; background:url("assets/textures/grain.png") 0 0 / 512px 512px;
           opacity:.07; mix-blend-mode:overlay; }
  #vignette { position:absolute; inset:0; pointer-events:none;
              background:radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,.72) 100%); }
  #dip { position:absolute; inset:0; background:#000; opacity:0; pointer-events:none; }
  #label { position:absolute; left:0; top:__LABELY__px; width:1080px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif;
           font-weight:800; font-size:30px; letter-spacing:6px; color:__INK__; opacity:.6; }
  #captions { position:absolute; left:0; top:814px; width:1080px; height:600px; overflow:visible; }
  .card { position:absolute; left:60px; width:960px; top:__CARDY__px; display:flex; justify-content:center; opacity:0;
          pointer-events:none; }
  .card .ct { display:inline-block; max-width:900px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif;
              font-weight:800; line-height:1.08; text-wrap:balance; }
  .card.hook .ct { font-size:84px; color:#160e09; background:__ACCENT__; padding:22px 40px 26px; border-radius:26px;
                   box-shadow:0 14px 0 rgba(0,0,0,.35), 0 24px 60px rgba(0,0,0,.55); }
  .card.cta .ct { font-size:62px; color:#fff; background:#160e09; padding:20px 44px 24px 36px; border-radius:999px;
                  border:6px solid __ACCENT__; box-shadow:0 0 0 10px __ACCENT_RIM__, 0 20px 50px rgba(0,0,0,.6); }
  .card.cta .ct i { display:inline-block; width:58px; height:58px; margin-right:18px; vertical-align:-8px; border-radius:50%;
                    background:__ACCENT__; color:#160e09; font-style:normal; font-size:56px; line-height:52px; }
  #hud { position:absolute; left:50%; top:__HUDY__px; transform:translateX(-50%); display:flex; align-items:center; gap:14px;
         padding:12px 34px 14px; border-radius:999px; background:rgba(22,14,9,.86); border:5px solid __ACCENT__; opacity:0;
         pointer-events:none; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800; font-size:46px; color:#fff;
         white-space:nowrap; line-height:1.1; }
  #hud .lab { color:__ACCENT__; letter-spacing:5px; }
  #hud .n { position:relative; display:inline-block; width:1.1em; height:1.1em; text-align:center; }
  #hud .n b { position:absolute; inset:0; opacity:0; font-weight:800; }
  .slot { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; visibility:hidden; }
  .cap { display:inline-block; max-width:500px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800;
         font-size:72px; line-height:1.12; color:#fff;
         text-shadow:-4px -4px 0 #120a06, 4px -4px 0 #120a06, -4px 4px 0 #120a06, 4px 4px 0 #120a06,
                     0 -5px 0 #120a06, 0 5px 0 #120a06, -5px 0 0 #120a06, 5px 0 0 #120a06,
                     0 8px 26px rgba(0,0,0,.8); }
  .cap { text-wrap:balance; }
  .cap .w { display:inline-block; white-space:nowrap; }
  .cap .em { position:relative; color:#160e09; text-shadow:none; padding:0 6px; margin:0 2px; isolation:isolate; }
  .cap .em > i { position:absolute; left:-6px; right:-6px; top:8%; bottom:4%; z-index:-1; border-radius:16px;
                 background:__ACCENT__; transform-origin:0% 50%; box-shadow:0 6px 0 rgba(0,0,0,.35); }
  .sticker { filter: drop-shadow(0 0 0 #f4ead8) drop-shadow(5px 0 0 #f4ead8) drop-shadow(-5px 0 0 #f4ead8)
             drop-shadow(0 5px 0 #f4ead8) drop-shadow(0 -5px 0 #f4ead8) drop-shadow(0 14px 18px rgba(0,0,0,.45)); }
  .hl { position:relative; display:inline-block; isolation:isolate; }
  .hl > i { position:absolute; left:-8px; right:-8px; top:10%; bottom:2%; z-index:-1; border-radius:14px;
            background:__ACCENT__; transform-origin:0% 50%; }
  .hand { font-family:"ReelHand", cursive; font-weight:700; }
  .head { font-family:"ReelHead", sans-serif; font-weight:800; }
  .slot .cap { position:relative; isolation:isolate; }
  .slot .cap::before { content:""; position:absolute; left:-70px; right:-70px; top:-34px; bottom:-34px; z-index:-1; pointer-events:none;
         background:radial-gradient(closest-side, rgba(10,6,4,0.64), rgba(10,6,4,0.38) 55%, rgba(10,6,4,0) 100%); }
"""


def _cards_html(plan: dict) -> str:
    """The Reels hook / CTA cards (plan["cards"]); kit.js times them."""
    out = []
    for c in plan.get("cards") or []:
        icon = f'<i>{html.escape(str(c.get("icon", "+")))}</i>' if c["kind"] == "cta" else ""
        out.append(f'<div id="card-{c["kind"]}" class="card {c["kind"]}" data-layout-ignore>'
                   f'<span class="ct">{icon}{html.escape(str(c["text"]))}</span></div>')
    return "\n    ".join(out)


def _hud_html(plan: dict) -> str:
    """The ticking item counter (plan["hud"]); kit.js shows one digit at a time."""
    h = plan.get("hud")
    if not h:
        return ""
    n = int(h.get("total", 0))
    digits = "".join(f"<b>{k}</b>" for k in range(n + 1))
    return (f'<div id="hud" data-layout-ignore><span class="lab">{html.escape(str(h.get("label", "")))}</span>'
            f'<span class="n">{digits}</span><span class="of">/{n}</span></div>')


CAPTION_CARD_CSS = """
  /* caption: "card" (bright styles): ink text on a white rounded card instead of white text on a dark scrim */
  .cap { color:__INK__; text-shadow:none; font-size:68px; }
  .slot .cap::before { left:-38px; right:-38px; top:-20px; bottom:-24px; border-radius:30px;
         background:#fbf8f2; box-shadow:0 10px 0 rgba(31,42,68,.16), 0 22px 44px rgba(31,42,68,.22); }
  .cap .em { color:__INK__; }
"""


def _effects_html(tokens: dict) -> str:
    """Dust motes, grain and the vignette, as the story's style direction wants them (bright styles have none)."""
    out = []
    if tokens.get("dust", True):
        out.append(f'<div id="dust" data-layout-ignore>{_dust()}</div>')
    if tokens.get("grain", True):
        out.append('<div id="grain" data-layout-ignore></div>')
    if tokens.get("vignette", True):
        out.append('<div id="vignette" data-layout-ignore></div>')
    return "\n    ".join(out)


def _label(plan: dict) -> str:
    return f"{str(plan.get('title', '')).upper()} · {plan.get('part_label', '')}".strip(" ·")


def _json_script(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")



def _rgba(hexcol: str, a: float) -> str:
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def _lum(hexcol: str) -> float:
    """Relative luminance (WCAG) of a #rrggbb colour."""
    h = hexcol.lstrip("#")
    def ch(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def needs_rim(char: dict, palette: dict) -> bool:
    """A character whose main colours barely separate from the ground (e.g. a charcoal being on a near-black
    forest) gets a faint rim light in the accent colour so it still reads on a phone."""
    pal = char.get("palette") or {}
    main = [pal.get(k) for k in ("outfit", "skin") if pal.get(k)]
    if not main:
        return False
    ground = _lum(palette.get("ground", "#1e140d"))
    contrast = max((max(_lum(c), ground) + 0.05) / (min(_lum(c), ground) + 0.05) for c in main)
    return contrast < 1.6



# ---------------------------------------------------------------- kit v2: groups, variants, props
# transition type -> (visible duration, clip overlap). The incoming shot starts at the boundary T; with an overlap
# the outgoing shot's clip is extended past T by that many seconds so both are on screen together.
TRANSITIONS = {"cross_dissolve": (0.6, 0.6), "whip_pan": (0.35, 0.35), "zoom_through": (0.5, 0.5),
               "match_cut": (0.0, 0.0), "flash": (0.15, 0.0), "dip_to_black": (0.6, 0.0), "cut": (0.0, 0.0)}
_TRANS_ALIAS = {"fade": "cross_dissolve", "dissolve": "cross_dissolve", "whip": "whip_pan", "zoom": "zoom_through",
                "dip": "dip_to_black"}
CONTINUOUS_MOVE = 0.5
_STATE_ACTIONS = ("turn", "pose_to")


def action_name(a: dict) -> str | None:
    return a.get("do") or a.get("kind") or a.get("action") or a.get("type")


def shot_groups(plan: dict) -> list[dict]:
    """Group the plan's shots into DOM groups. A `continuous` shot (same setting and angle as the shot before it)
    joins that shot's group and has no DOM of its own; every other shot starts a group.
    {"host", "shots", "in" (None = legacy / first), "dur", "overlap", "start", "end", "clip_end"}"""
    groups: list[dict] = []
    for shot in plan["shots"]:
        tin = shot.get("transition_in")
        if isinstance(tin, dict):
            tin = tin.get("type")
        tin = _TRANS_ALIAS.get(tin, tin)
        prev = groups[-1]["shots"][-1] if groups else None
        if (tin == "continuous" and prev is not None and prev.get("setting") == shot.get("setting")
                and prev.get("angle") == shot.get("angle")):
            groups[-1]["shots"].append(shot)
            continue
        kind = None if (tin is None or not groups) else (tin if tin in TRANSITIONS else "cut")
        dur, overlap = TRANSITIONS.get(kind, (0.0, 0.0))
        groups.append({"host": shot, "shots": [shot], "in": kind, "dur": dur, "overlap": overlap})
    for i, g in enumerate(groups):
        g["start"], g["end"] = g["host"]["start"], g["shots"][-1]["end"]
        g["clip_end"] = g["end"] + (groups[i + 1]["overlap"] if i + 1 < len(groups) else 0.0)
    return groups


def _xy(s) -> list[float] | None:
    if isinstance(s, (list, tuple)) and len(s) == 2:
        return [float(s[0]), float(s[1])]
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)[\s,]+(-?\d+(?:\.\d+)?)\s*", s if isinstance(s, str) else "")
    return [float(m.group(1)), float(m.group(2))] if m else None


def svg_extras(text: str) -> dict:
    """Rig data beyond svgkit.parts_info: every `data-pivot` by id (legs, tails...), `data-hand` on the arms, the
    `data-<name>="x y"` anchors (grip, beam, flame...) and the root viewBox."""
    root = ET.fromstring(text)
    pivots, hands, anchors = {}, {}, {}
    for el in root.iter():
        i = el.get("id")
        pv = _xy(el.get("data-pivot"))
        if i and pv:
            pivots[i] = pv
        if i in ("arm-l", "arm-r"):
            h = _xy(el.get("data-hand"))
            if h:
                hands[i] = h
        for k, v in el.attrib.items():
            if k.startswith("data-") and k not in ("data-pivot", "data-hand"):
                xy = _xy(v)
                if xy:
                    anchors.setdefault(k[5:], xy)
    vb = re.split(r"[\s,]+", (root.get("viewBox") or "").strip())
    return {"pivots": pivots, "hands": hands, "anchors": anchors,
            "viewbox": [float(vb[2]), float(vb[3])] if len(vb) == 4 else None}


def _insert_into_group(svg: str, gid: str, frag: str) -> tuple[str, bool]:
    """Append `frag` as the last child of the <g id=gid>. Returns (svg, found)."""
    m = re.search(rf"""<g\b[^>]*\bid=["']{re.escape(gid)}["'][^>]*>""", svg)   # drawings use either quote
    if not m:
        return svg, False
    if m.group(0).endswith("/>"):
        return svg[:m.start()] + m.group(0)[:-2] + ">" + frag + "</g>" + svg[m.end():], True
    depth, pos = 1, m.end()
    for t in re.finditer(r"<g\b[^>]*>|</g>", svg[pos:]):
        tok = t.group(0)
        if tok == "</g>":
            depth -= 1
            if depth == 0:
                i = pos + t.start()
                return svg[:i] + frag + svg[i:], True
        elif not tok.endswith("/>"):
            depth += 1
    return svg, False


def _with_markers(text: str, anchors: dict) -> str:
    """Invisible 2 px circles at each anchor so the page can measure them (getBoundingClientRect)."""
    marks = "".join(f'<circle id="anchor-{n}" cx="{xy[0]:g}" cy="{xy[1]:g}" r="1" fill="none"/>'
                    for n, xy in anchors.items())
    i = text.rfind("</svg>")
    return text if i < 0 or not marks else text[:i] + marks + text[i:]


def _norm_state(ch: dict) -> tuple:
    return (ch.get("view") or "front", ch.get("pose") or "standing", "left" if ch.get("facing") == "left" else "right")


def actor_plan(shots: list[dict]) -> dict:
    """Simulate what each actor looks like over a group: {cid: {"variants": [(view, pose, facing)], "events":
    [{"t", "from", "to", "kind"}], "first": char entry of the first shot it appears in, "shot": that shot}}.
    A later shot whose entry differs from the current state is an implicit turn / pose_to at that shot's start."""
    out: dict = {}
    state: dict = {}
    for shot in shots:
        for ch in shot.get("characters", []):
            cid, cur = ch["id"], _norm_state(ch)
            if cid not in out:
                out[cid] = {"variants": [cur], "events": [], "first": ch, "shot": shot}
                state[cid] = cur
            local = []
            if cur != state[cid]:
                local.append((shot["start"], "pose_to" if cur[1] != state[cid][1] else "turn", cur))
            acts = [a for a in (ch.get("actions") or []) + (ch.get("acting") or [])
                    if action_name(a) in _STATE_ACTIONS and isinstance(a.get("t"), (int, float))]
            for a in sorted(acts, key=lambda a: a["t"]):
                local.append((float(a["t"]), action_name(a), a))
            local.sort(key=lambda e: e[0])
            for t, kind, a in local:
                v, p, f = state[cid]
                if isinstance(a, tuple):
                    new = a
                elif kind == "turn":
                    new = (a.get("view") or v, p, "left" if a.get("facing") == "left" else
                           ("right" if a.get("facing") == "right" else f))
                else:
                    new = (v, a.get("pose") or p, f)
                if new == state[cid]:
                    continue
                vs = out[cid]["variants"]
                if new not in vs:
                    vs.append(new)
                evs = out[cid]["events"]
                if evs and abs(evs[-1]["t"] - t) < 0.05:
                    # several changes at one moment (turn to her and kneel) are a single swap: three drawings
                    # cross-fading at once showed a ghosted double for a few frames
                    first = vs[evs[-1]["from"]]
                    evs[-1].update(to=vs.index(new), kind="pose_to" if new[1] != first[1] else "turn")
                    if evs[-1]["to"] == evs[-1]["from"]:
                        evs.pop()
                else:
                    evs.append({"t": round(t, 3), "from": vs.index(state[cid]), "to": vs.index(new),
                                "kind": "pose_to" if new[1] != state[cid][1] else "turn"})
                state[cid] = new
    return out


def lib_props(shots: list[dict], bible: dict) -> list[dict]:
    """Library props of a group: [{"inst", "id", "shot", "entry", "held_by", "hand", "scale", "x", "y", "enter_t",
    "motion", "facing"}] with unique instance ids (`inst` field, else the library id, `_2`, `_3` for repeats)."""
    lib = bible.get("props") or {}
    out, seen, placed = [], {}, {}
    for shot in shots:
        for p in shot.get("props") or []:
            pid = p.get("id")
            if pid not in lib:
                continue
            base = p.get("inst") or pid
            # the same free-standing prop listed again by a later (continuous) shot of the group is the SAME object
            # at a new place: record a move on the first instance instead of drawing a second copy
            first = placed.get(base)
            if not p.get("held_by") and first is not None and first["shot"] is not shot:
                nx, ny = float(p.get("x", first["x"])), float(p.get("y", first["y"]))
                last = (first["moves"][-1] if first.get("moves") else first)
                if abs(nx - last["x"]) > 0.005 or abs(ny - last["y"]) > 0.005:
                    first.setdefault("moves", []).append({"t": shot["start"], "x": nx, "y": ny, "dur": 0.8})
                continue
            seen[base] = seen.get(base, 0) + 1
            inst = base if seen[base] == 1 else f"{base}_{seen[base]}"
            et = p.get("enter_t")
            out.append({"inst": inst, "id": pid, "shot": shot, "entry": lib[pid], "held_by": p.get("held_by"),
                        "hand": "l" if p.get("hand") == "l" else "r", "scale": float(p.get("scale", 1.0)),
                        "x": float(p.get("x", 0.5)), "y": float(p.get("y", 0.8)),
                        "enter_t": float(et) if isinstance(et, (int, float)) else shot["start"],
                        "motion": p.get("motion") or "fade", "facing": p.get("facing"),
                        "aim": p.get("aim")})
            if not p.get("held_by") and base not in placed:
                placed[base] = out[-1]
    return out


def is_v2(plan: dict, bible: dict) -> bool:
    lib = bible.get("props") or {}
    for s in plan["shots"]:
        if s.get("angle") or s.get("transition_in") or any(p.get("id") in lib for p in s.get("props") or []):
            return True
        for c in s.get("characters", []):
            if c.get("view") or c.get("actions"):
                return True
    return False


def _expand_follower_css(css: str, fid: str) -> str:
    """Rules scoped under #<follower shot id> also apply inside its fg and fx wrappers (#<id>-fgw, #<id>-fxw)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    pat = re.compile(rf"#{re.escape(fid)}(?![A-Za-z0-9_-])")

    def walk(s: str) -> str:
        out, pos = [], 0
        while pos < len(s):
            brace = s.find("{", pos)
            if brace < 0:
                out.append(s[pos:])
                break
            head = s[pos:brace]
            depth, j = 1, brace + 1
            while j < len(s) and depth:
                depth += (s[j] == "{") - (s[j] == "}")
                j += 1
            body = s[brace + 1:j - 1]
            h = head.strip()
            if h.startswith("@"):
                out.append(f"{head}{{{walk(body) if re.match(r'@(media|supports)', h) else body}}}")
            else:
                sels = [x.strip() for x in h.split(",") if x.strip()]
                ex = []
                for x in sels:
                    ex.append(x)
                    if pat.match(x):
                        ex += [pat.sub(f"#{fid}-fgw", x, count=1), pat.sub(f"#{fid}-fxw", x, count=1)]
                out.append(f"{', '.join(ex)}{{{body}}}")
            pos = j
        return "".join(out)

    return walk(css)


def split_set_layers(svg: str) -> tuple[str, str]:
    """(behind, in front) copies of a set angle: the background hides `fg-left`/`fg-right`, the foreground
    shows only them. Ids may be single- or double-quoted (the set drawings use id='sky'; matching only "sky"
    once left the whole painted set over the actors)."""
    bg = re.sub(r"""(<g\b[^>]*\bid=["'](?:fg-left|fg-right)["'])""", r'\1 display="none"', svg)
    fr = re.sub(r"""(<g\b[^>]*\bid=["'](?:sky|far|mid|ground)["'])""", r'\1 display="none"', svg)
    return bg, fr


_COORD_DEFAULTS = {"circle": ("cx", "cy"), "ellipse": ("cx", "cy"), "rect": ("x", "y"),
                   "line": ("x1", "y1", "x2", "y2")}
_SHAPE_TAG = re.compile(r"<(circle|ellipse|rect|line)\b([^>]*?)(/?)>", re.I)


def default_svg_coords(markup: str) -> str:
    """When the timeline seeks back before a tween, GSAP restores the attribute's value from before it; for an
    attribute the markup left out that is "", which Chrome logs as an error (motes drawn as `<circle r="2"/>`
    and placed by a cx/cy tween). Give such shapes an explicit 0 for their missing coordinates."""
    def fix(m):
        tag, attrs, close = m.group(1), m.group(2), m.group(3)
        add = [a for a in _COORD_DEFAULTS[tag.lower()] if not re.search(rf"\s{a}\s*=", attrs)]
        return m.group(0) if not add else f"<{tag}{attrs}" + "".join(f' {a}="0"' for a in add) + f"{close}>"
    return _SHAPE_TAG.sub(fix, markup or "")


def _with_default_coords(creative: dict) -> dict:
    out = dict(creative)
    for group in ("settings", "shots"):
        items = creative.get(group)
        if isinstance(items, list):
            out[group] = [{k: default_svg_coords(v) if k in ("html", "props", "fg", "fx") and isinstance(v, str)
                           else v for k, v in it.items()} if isinstance(it, dict) else it for it in items]
    return out


def assemble(job: Job, cfg: dict, plan: dict, bible: dict, creative: dict, out_dir: Path) -> Path:
    creative = _with_default_coords(creative)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    for sub in ("assets/vendor", "assets/fonts", "assets/kit", "assets/textures"):
        (out_dir / sub).mkdir(parents=True)

    shutil.copy(job.path("audio.wav"), out_dir / "assets/audio.wav")
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", out_dir / "assets/vendor/gsap.min.js")
    shutil.copy(ROOT / "assets/kit/kit.js", out_dir / "assets/kit/kit.js")
    if (ROOT / "assets/kit/kit_motion.js").exists():
        shutil.copy(ROOT / "assets/kit/kit_motion.js", out_dir / "assets/kit/kit_motion.js")
    fonts = cfg["fonts"]
    for key in ("caption_roman", "caption_devanagari", "hand"):
        if not fonts.get(key):
            continue
        src = ROOT / fonts[key]
        shutil.copy(src, out_dir / "assets/fonts" / src.name)
    (out_dir / "assets/textures/grain.png").write_bytes(_grain_png())

    style = bible.get("style", {})
    palette = {k: style.get(k, d) for k, d in (("ground", "#1e140d"), ("ink", "#f2e6d0"),
                                                 ("accent", "#7fa8b8"), ("shadow", "#0d0806"))}
    D = plan["duration"]
    envelope = job.read_json("envelope.json")
    v2 = is_v2(plan, bible)
    groups = shot_groups(plan)
    hosts = {s["id"]: g["host"]["id"] for g in groups for s in g["shots"][1:]}
    any_overlap = any(g["overlap"] for g in groups)

    bchars = {c["id"]: c for c in bible.get("characters", [])}
    bsets = {s["id"]: s for s in bible.get("settings", [])}
    svgs: dict = {}      # (character id, pose, view) -> svg text
    infos: dict = {}     # same key -> {"pivots", "hands", "vb": (w, h), "ground": (x, y)}

    def pose_asset(cid: str, pose: str, view: str = "front") -> dict:
        bc = bchars.get(cid)
        tq = ((bc or {}).get("views") or {}).get("three_quarter") if (view == "three_quarter" and pose == "standing") else None
        key = (cid, pose, "three_quarter" if tq else "front")
        if key not in svgs:
            if tq:
                entry, vbz, grd = tq, tq.get("viewbox") or [600, 900], tq.get("ground") or [300, 880]
                p = job.path(tq["svg"])
                vb, ground = (float(vbz[0]), float(vbz[1])), (float(grd[0]), float(grd[1]))
            else:
                entry = pose_entry(bc, pose)
                if pose != "standing" and not entry.get("svg"):
                    raise StageError(f"plan puts '{cid}' in pose '{pose}' but the bible has no such pose for it")
                rel = entry.get("svg") if pose != "standing" else None
                p = job.path(rel or (bc or {}).get("svg") or f"characters/{cid}.svg")
                if not p.exists() and pose == "standing":
                    p = job.path(f"characters/{cid}.svg")
                vb, ground = pose_geometry(bc, pose)
            if not p.exists():
                raise StageError(f"plan uses character '{cid}' ({pose}) but {p} does not exist")
            svgs[key] = p.read_text(encoding="utf-8")
            ex = svg_extras(svgs[key])
            piv = {**(ex["pivots"] if v2 else {}), **parts_info(svgs[key])["pivots"]}
            hands = dict(ex["hands"])
            if len(hands) < 2 and key != (cid, "standing", "front"):
                # pose drawings (kneeling, sitting...) have no data-hand: put the palm where the front drawing has
                # it relative to the shoulder, so a held prop stays in the hand instead of vanishing
                base = pose_asset(cid, "standing", "front")
                for arm in ("arm-l", "arm-r"):
                    if arm not in hands and arm in piv and arm in base["hands"] and arm in base["pivots"]:
                        hands[arm] = [piv[arm][0] + base["hands"][arm][0] - base["pivots"][arm][0],
                                      piv[arm][1] + base["hands"][arm][1] - base["pivots"][arm][1]]
            infos[key] = {"pivots": piv, "hands": hands, "vb": vb, "ground": ground}
        return infos[key] | {"key": key}

    props_cache: dict = {}

    def prop_asset(pid: str) -> dict:
        if pid not in props_cache:
            entry = (bible.get("props") or {})[pid]
            p = job.path(entry["svg"])
            if not p.exists():
                raise StageError(f"plan uses library prop '{pid}' but {p} does not exist")
            text = p.read_text(encoding="utf-8")
            ex = svg_extras(text)
            vbz = entry.get("viewbox") or ex["viewbox"] or [100, 100]
            ground = entry.get("ground") or [vbz[0] / 2, vbz[1]]
            anchors = dict(ex["anchors"])
            for src, name in (("grip", "grip"), ("beam_origin", "beam"), ("beam", "beam"), ("flame", "flame")):
                if _xy(entry.get(src)):
                    anchors[name] = _xy(entry[src])
            anchors.setdefault("grip", [vbz[0] / 2, vbz[1] / 2])
            props_cache[pid] = {"text": text, "marked": _with_markers(text, anchors), "vb": (float(vbz[0]), float(vbz[1])),
                                "ground": (float(ground[0]), float(ground[1])), "anchors": anchors, "pivots": ex["pivots"]}
        return props_cache[pid]

    pivots: dict = {}    # shot id -> character id -> part -> [x, y] in that shot's pose (variant 0 of the shot)
    for shot in plan["shots"]:
        for ch in shot.get("characters", []):
            st = _norm_state(ch)
            pivots.setdefault(shot["id"], {})[ch["id"]] = pose_asset(ch["id"], st[1], st[0])["pivots"]

    settings = {s["id"]: s for s in creative.get("settings", [])}
    cshots = {s["id"]: s for s in creative.get("shots", [])}
    dark_chars = {c["id"] for c in bible.get("characters", []) if needs_rim(c, palette)}

    def angle_svg(shot: dict) -> str | None:
        ang = shot.get("angle")
        entry = ((bsets.get(shot.get("setting")) or {}).get("angles") or {}).get(ang) if ang else None
        if not entry:
            return None
        p = job.path(entry["svg"])
        if not p.exists():
            raise StageError(f"plan uses angle '{ang}' of '{shot.get('setting')}' but {p} does not exist")
        return p.read_text(encoding="utf-8")

    reel_actors: dict = {}
    reel_props: dict = {}
    trans: dict = {}
    shot_html = []
    for gi, g in enumerate(groups):
        host, members = g["host"], g["shots"]
        hid = host["id"]
        cs = cshots.get(hid, {})
        aplan = actor_plan(members)
        props = lib_props(members, bible)
        angle = angle_svg(host)
        entries = []     # (y, kind order, html)
        reel_actors[hid] = {}
        for ci, (cid, ap) in enumerate(aplan.items()):
            first, fshot = ap["first"], ap["shot"]
            sc = float(first.get("scale", 1.0))
            vlist = []
            for vi, (view, pose, facing) in enumerate(ap["variants"]):
                a = pose_asset(cid, pose, view)
                (vw, vh), (gx, gy) = a["vb"], a["ground"]
                vlist.append({"view": view, "pose": pose, "facing": facing, "a": a, "vw": vw, "vh": vh, "gx": gx, "gy": gy,
                              "prefix": f"{hid}-{cid}" if vi == 0 else f"{hid}-{cid}-v{vi}"})
            (vw0, vh0), (gx0, gy0) = (vlist[0]["vw"], vlist[0]["vh"]), (vlist[0]["gx"], vlist[0]["gy"])
            left, top = first.get("x", 0.5) * W - gx0 * sc, first.get("y", 0.8) * H - gy0 * sc
            rim = " rim" if cid in dark_chars else ""
            held = [p for p in props if p["held_by"] == cid]
            multi = len(vlist) > 1
            inner = []
            for vi, v in enumerate(vlist):
                flip = f' left" style="transform-origin:{v["gx"] * sc:.1f}px 50%' if v["facing"] == "left" else ""
                svg = inline_svg(svgs[v["a"]["key"]], v["prefix"], width="100%", height="100%")
                for hp in held:
                    arm = f"arm-{hp['hand']}"
                    hand = v["a"]["hands"].get(arm)
                    if not hand:
                        raise StageError(f"shot {hid}: {cid} ({v['pose']}, {v['view']}) has no palm point on {arm}, "
                                         f"so the held {hp['id']} can't be attached; add data-hand to that drawing")
                    pa = prop_asset(hp["id"])
                    ps = hp["scale"]
                    gp = pa["anchors"]["grip"]
                    pre = f"{hid}-prop-{hp['inst']}" + (f"-v{vi}" if vi else "")
                    frag = (f'<g id="{pre}">' + inline_svg(
                        pa["marked"], pre, x=f"{hand[0] - gp[0] * ps:.2f}", y=f"{hand[1] - gp[1] * ps:.2f}",
                        width=f"{pa['vb'][0] * ps:.2f}", height=f"{pa['vb'][1] * ps:.2f}", overflow="visible") + "</g>")
                    svg, found = _insert_into_group(svg, f"{v['prefix']}-{arm}", frag)
                    if not found:
                        raise StageError(f"shot {hid}: {cid} drawing has no <g id={arm}> to hold {hp['id']}")
                if multi:
                    box = "" if vi == 0 else (
                        f' style="left:{(gx0 - v["gx"]) * sc:.1f}px;top:{(gy0 - v["gy"]) * sc:.1f}px;'
                        f'width:{v["vw"] * sc:.1f}px;height:{v["vh"] * sc:.1f}px;opacity:0"')
                    inner.append(f'<div id="{v["prefix"]}-var" class="var"{box}><div class="flip{flip}">{svg}</div></div>')
                else:
                    inner.append(f'<div class="flip{flip}">{svg}</div>')
            entries.append((first.get("y", 0), 1, ci,
                f'<div id="{hid}-{cid}" class="actor{rim}" style="left:{left:.1f}px;top:{top:.1f}px;width:{vw0 * sc:.1f}px;height:{vh0 * sc:.1f}px">'
                f'{"".join(inner)}</div>'))
            reel_actors[hid][cid] = {
                "start": [first.get("x", 0.5), first.get("y", 0.8)], "scale": sc, "appear": fshot["start"],
                "events": ap["events"],
                "variants": [{"id": v["prefix"], "view": v["view"], "pose": v["pose"], "facing": v["facing"],
                              "origin": f'{v["gx"] * sc:.1f}px {v["gy"] * sc:.1f}px', "pivots": v["a"]["pivots"]}
                             for v in vlist]}
        # ground library props (held ones live inside their actor's arm group)
        reel_props[hid] = {}
        for pi, hp in enumerate(props):
            pa = prop_asset(hp["id"])
            reel_props[hid][hp["inst"]] = {
                "id": hp["id"], "held_by": hp["held_by"], "hand": hp["hand"], "enter_t": hp["enter_t"],
                "motion": hp["motion"], "scale": hp["scale"], "anchors": sorted(pa["anchors"]), "pivots": pa["pivots"],
                "start": hp["shot"]["start"], "aim": hp.get("aim"), "end": hp["shot"]["end"],
                "beam": "beam" in pa["anchors"],
                "moves": [{"t": m["t"], "dx": round((m["x"] - hp["x"]) * 1080, 2), "dy": round((m["y"] - hp["y"]) * 1920, 2),
                           "dur": m["dur"]} for m in hp.get("moves", [])]}
            if hp["held_by"]:
                if hp["held_by"] not in aplan:
                    raise StageError(f"prop '{hp['inst']}' is held_by '{hp['held_by']}', who is not in shot {hid}")
                continue
            (vw, vh), (gx, gy) = pa["vb"], pa["ground"]
            ps = hp["scale"]
            pl, pt = hp["x"] * W - gx * ps, hp["y"] * H - gy * ps
            pre = f"{hid}-prop-{hp['inst']}"
            flip = f' left" style="transform-origin:{gx * ps:.1f}px 50%' if hp["facing"] == "left" else ""
            svg = inline_svg(pa["marked"], pre, width="100%", height="100%")
            entries.append((hp["y"], 0, pi,
                f'<div id="{pre}" class="prop" style="left:{pl:.1f}px;top:{pt:.1f}px;width:{vw * ps:.1f}px;height:{vh * ps:.1f}px">'
                f'<div class="flip{flip}">{svg}</div></div>'))
        entries.sort(key=lambda e: e[:3])
        actors_html = "".join(e[3] for e in entries)

        # creative layers: the host's own, plus (wrapped, hidden until their shot starts) those of its followers
        def layer(key: str) -> str:
            h = prefix_ids(cs.get(key, ""), hid)
            for f in members[1:]:
                fm = cshots.get(f["id"], {}).get(key, "")
                if fm:
                    wid = f["id"] if key == "props" else f'{f["id"]}-{"fgw" if key == "fg" else "fxw"}'
                    h += f'<div id="{wid}" class="cont">{prefix_ids(fm, f["id"])}</div>'
            return h

        if angle is not None:
            bg, fr = split_set_layers(angle)
            set_html = (f'<div class="set set-{host["setting"]} set-angle">'
                        f'{inline_svg(bg, f"{hid}-bg", width="100%", height="100%")}</div>')
            fg_set = f'<div class="fg-set">{inline_svg(fr, f"{hid}-fr", width="100%", height="100%")}</div>'
        else:
            st = settings.get(host["setting"], {})
            set_html = f'<div class="set set-{host["setting"]}">{prefix_ids(st.get("html", ""), hid)}</div>'
            fg_set = ""
        creative_props = f'<div class="props">{layer("props")}</div>'
        fx_html = layer("fx")
        has_beam = any(p["held_by"] and p.get("aim") and "beam" in prop_asset(p["id"])["anchors"] for p in props)
        has_dark = any("darken" in (m.get("fx") or []) for m in members)
        fx_layer = f'<div class="fx">{fx_html}</div>' if (angle is not None or fx_html or has_beam or has_dark) else ""
        probe = f'<i id="{hid}-probe" class="probe" data-layout-ignore></i>' if (v2 and (props or has_dark)) else ""
        behind = angle is not None and host.get("props_layer") != "front"
        fg_cls = "fg fg-edge" if angle is not None else "fg"
        body = (f'{probe}{set_html}{creative_props if behind else ""}<div class="actors">{actors_html}</div>'
                f'{"" if behind else creative_props}{fx_layer}{fg_set}<div class="{fg_cls}">{layer("fg")}</div>')
        shot_html.append(
            f'<div id="{hid}" class="shot clip" data-start="{host["start"]}" data-duration="{round(g["clip_end"] - host["start"], 3)}" '
            f'data-track-index="{1 + gi % 2 if any_overlap else 1}">'
            f'<div id="{hid}-in" class="shot-in"><div id="{hid}-cam" class="cam">{body}</div></div></div>')
        if g["in"]:
            trans[hid] = {"type": g["in"], "dur": g["dur"], "overlap": g["overlap"], "t": host["start"],
                          "from": groups[gi - 1]["host"]["id"]}

    tokens = styles.render_tokens(bible)
    css = ((CSS + (CAPTION_CARD_CSS if tokens["caption"] == "card" else "")).replace("__ROMAN__", Path(fonts["caption_roman"]).name).replace("__DEVA__", Path(fonts["caption_devanagari"]).name)
           .replace("__HAND__", Path(fonts.get("hand", fonts["caption_roman"])).name)
           .replace("__GROUND__", palette["ground"]).replace("__INK__", palette["ink"])
           .replace("__ACCENT__", palette["accent"]).replace("__ACCENT_RIM_STRONG__", _rgba(palette["accent"], .75)).replace("__ACCENT_RIM__", _rgba(palette["accent"], .45)).replace("__LABELY__", str(cfg.get("label_y", 300))).replace("__CARDY__", str(cfg.get("card_y", 210))).replace("__HUDY__", str(cfg.get("hud_y", 190))))
    creative_css = "\n".join([s.get("css", "") for s in creative.get("settings", [])] + [creative.get("css", "")])
    for fid in hosts:
        creative_css = _expand_follower_css(creative_css, fid)

    reel = {"plan": plan, "mouths": mouth_tracks(plan, envelope),
            "blinks": {s["id"]: {c["id"]: blink_times(s["id"], c["id"], s["start"], s["end"]) for c in s.get("characters", [])}
                       for s in plan["shots"]},
            "palette": palette, "pivots": pivots}
    if v2:
        reel.update(hosts=hosts, trans=trans, actors=reel_actors, props=reel_props)
    shot_fns = ",\n".join(
        f'{json.dumps(s["id"])}: function (tl, k) {{\n{cshots.get(s["id"], {}).get("js", "")}\n}}' for s in plan["shots"])
    cap_track = 3 if any_overlap else 2
    flash = '<div id="flash" data-layout-ignore></div>\n    ' if any(t["type"] == "flash" for t in trans.values()) else ""

    page = f"""<!doctype html>
<html lang="hi"><head>
  <meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
  <title>{html.escape(str(plan.get("title", "ReelGen")))}</title>
  <script src="assets/vendor/gsap.min.js"></script>
  <style>{css}</style>
  <style>{creative_css}</style>
</head><body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="1080" data-height="1920">
    <audio id="voice" class="clip" src="assets/audio.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="0"></audio>
    <div id="shots">
      {chr(10).join(shot_html)}
    </div>
    {_effects_html(tokens)}
    <div id="dip" data-layout-ignore></div>
    {flash}<div id="label">{html.escape(_label(plan))}</div>
    {_cards_html(plan)}
    {_hud_html(plan)}
    <div id="captions" class="clip" data-start="0" data-duration="{D}" data-track-index="{cap_track}" data-track-kind="captions">
      {_caption_html(plan)}
    </div>
  </div>
  <script src="assets/kit/kit_motion.js"></script>
  <script src="assets/kit/kit.js"></script>
  <script>window.REEL = {_json_script(reel)};</script>
  <script>window.REEL_SHOTS = {{
{shot_fns}
}};</script>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    kit.build(tl, window.REEL, window.REEL_SHOTS || {{}});
    window.__timelines = window.__timelines || {{}};
    window.__timelines["main"] = tl;
  </script>
</body></html>
"""
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    return out_dir
