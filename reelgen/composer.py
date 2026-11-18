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
import zlib
from pathlib import Path

import numpy as np

from reelgen.config import ROOT
from reelgen.hello import _mulberry32, mouth_keys
from reelgen.job import Job, StageError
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
_RESERVED_SEL = re.compile(r"""["'`][^"'`]*?(\.flip|\.shot-in|\.shot|\.cam|#captions|#label)(?![\w-])""")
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
            parts.append(f'<span class="em">{esc}</span>' if core and core in emph_set else esc)
        out.append(f'<div class="slot" id="{c["id"]}"><span class="cap" id="{c["id"]}-t">{" ".join(parts)}</span></div>')
    return "\n      ".join(out)


CSS = """
  @font-face { font-family: "ReelCaption"; src: url("assets/fonts/__ROMAN__"); font-weight: 800; }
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
  .slot { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; visibility:hidden; }
  .cap { display:inline-block; max-width:500px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800;
         font-size:72px; line-height:1.12; color:#fff;
         text-shadow:-4px -4px 0 #120a06, 4px -4px 0 #120a06, -4px 4px 0 #120a06, 4px 4px 0 #120a06,
                     0 -5px 0 #120a06, 0 5px 0 #120a06, -5px 0 0 #120a06, 5px 0 0 #120a06,
                     0 8px 26px rgba(0,0,0,.8); }
  .cap .em { color:__ACCENT__; font-size:1.1em; }
"""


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

def assemble(job: Job, cfg: dict, plan: dict, bible: dict, creative: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    for sub in ("assets/vendor", "assets/fonts", "assets/kit", "assets/textures"):
        (out_dir / sub).mkdir(parents=True)

    shutil.copy(job.path("audio.wav"), out_dir / "assets/audio.wav")
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", out_dir / "assets/vendor/gsap.min.js")
    shutil.copy(ROOT / "assets/kit/kit.js", out_dir / "assets/kit/kit.js")
    fonts = cfg["fonts"]
    for key in ("caption_roman", "caption_devanagari"):
        src = ROOT / fonts[key]
        shutil.copy(src, out_dir / "assets/fonts" / src.name)
    (out_dir / "assets/textures/grain.png").write_bytes(_grain_png())

    style = bible.get("style", {})
    palette = {k: style.get(k, d) for k, d in (("ground", "#1e140d"), ("ink", "#f2e6d0"),
                                                 ("accent", "#7fa8b8"), ("shadow", "#0d0806"))}
    D = plan["duration"]
    envelope = job.read_json("envelope.json")

    # characters: svg text + pivots
    cids = []
    for shot in plan["shots"]:
        for ch in shot.get("characters", []):
            if ch["id"] not in cids:
                cids.append(ch["id"])
    svgs, pivots = {}, {}
    for cid in cids:
        p = job.path(f"characters/{cid}.svg")
        if not p.exists():
            raise StageError(f"plan uses character '{cid}' but {p} does not exist")
        svgs[cid] = p.read_text(encoding="utf-8")
        pivots[cid] = parts_info(svgs[cid])["pivots"]

    settings = {s["id"]: s for s in creative.get("settings", [])}
    cshots = {s["id"]: s for s in creative.get("shots", [])}

    dark_chars = {c["id"] for c in bible.get("characters", []) if needs_rim(c, palette)}
    shot_html = []
    for shot in plan["shots"]:
        sid = shot["id"]
        cs = cshots.get(sid, {})
        st = settings.get(shot["setting"], {})
        actors = []
        for ch in sorted(shot.get("characters", []), key=lambda c: c.get("y", 0)):
            cid, sc = ch["id"], float(ch.get("scale", 1.0))
            left, top = ch.get("x", 0.5) * W - 300 * sc, ch.get("y", 0.8) * H - 880 * sc
            flip = " left" if ch.get("facing") == "left" else ""
            rim = " rim" if cid in dark_chars else ""
            svg = inline_svg(svgs[cid], f"{sid}-{cid}", width="100%", height="100%")
            actors.append(
                f'<div id="{sid}-{cid}" class="actor{rim}" style="left:{left:.1f}px;top:{top:.1f}px;width:{600 * sc:.1f}px;height:{900 * sc:.1f}px">'
                f'<div class="flip{flip}">{svg}</div></div>')
        shot_html.append(
            f'<div id="{sid}" class="shot clip" data-start="{shot["start"]}" data-duration="{round(shot["end"] - shot["start"], 3)}" data-track-index="1">'
            f'<div id="{sid}-in" class="shot-in"><div id="{sid}-cam" class="cam">'
            f'<div class="set set-{shot["setting"]}">{prefix_ids(st.get("html", ""), sid)}</div>'
            f'<div class="actors">{"".join(actors)}</div>'
            f'<div class="props">{prefix_ids(cs.get("props", ""), sid)}</div>'
            f'<div class="fg">{prefix_ids(cs.get("fg", ""), sid)}</div>'
            f'</div></div></div>')

    css = (CSS.replace("__ROMAN__", Path(fonts["caption_roman"]).name).replace("__DEVA__", Path(fonts["caption_devanagari"]).name)
           .replace("__GROUND__", palette["ground"]).replace("__INK__", palette["ink"])
           .replace("__ACCENT__", palette["accent"]).replace("__ACCENT_RIM_STRONG__", _rgba(palette["accent"], .75)).replace("__ACCENT_RIM__", _rgba(palette["accent"], .45)).replace("__LABELY__", str(cfg.get("label_y", 300))))
    creative_css = "\n".join([s.get("css", "") for s in creative.get("settings", [])] + [creative.get("css", "")])

    reel = {"plan": plan, "mouths": mouth_tracks(plan, envelope),
            "blinks": {s["id"]: {c["id"]: blink_times(s["id"], c["id"], s["start"], s["end"]) for c in s.get("characters", [])}
                       for s in plan["shots"]},
            "palette": palette, "pivots": pivots}
    shot_fns = ",\n".join(
        f'{json.dumps(s["id"])}: function (tl, k) {{\n{cshots.get(s["id"], {}).get("js", "")}\n}}' for s in plan["shots"])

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
    <div id="dust" data-layout-ignore>{_dust()}</div>
    <div id="grain" data-layout-ignore></div>
    <div id="vignette" data-layout-ignore></div>
    <div id="dip" data-layout-ignore></div>
    <div id="label">{html.escape(_label(plan))}</div>
    <div id="captions" class="clip" data-start="0" data-duration="{D}" data-track-index="2" data-track-kind="captions">
      {_caption_html(plan)}
    </div>
  </div>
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
