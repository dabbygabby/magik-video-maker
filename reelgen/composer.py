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
from html.parser import HTMLParser
import zlib
from pathlib import Path

import numpy as np

from reelgen.config import ROOT
from reelgen.hello import _mulberry32, mouth_keys
from reelgen import kitsettings as ks
from reelgen import orbit
from reelgen import prop_angles
from reelgen import acting
from reelgen import camera_height
from reelgen import fidgets
from reelgen import mirror as never_flip   # (a local `mirror` in assemble is a prop's flip)
from reelgen import rig as rigmod
from reelgen import styles
from reelgen.job import Job, StageError
from reelgen.stages.s5_plan import pose_entry, pose_geometry
from reelgen.svgkit import inline_svg, parts_info, prefix_ids

_MIRROR = ' transform="scale(-1 1)"'      # a held prop mirrored in the hand's frame (the grip is at x = 0)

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


def blink_times(sid: str, cid: str, start: float, end: float, cfg: dict | None = None) -> list[float]:
    """Seeded blinks: first 0.8-3.0 s after the shot start, then gaps of 2-5 s; all inside [start, end - 0.3]
    (the rulebook's `motion_blink_*` settings move these numbers)."""
    first, first_sp = ks.get(cfg, "motion_blink_first_min"), ks.get(cfg, "motion_blink_first_spread")
    gap, gap_sp = ks.get(cfg, "motion_blink_gap_min"), ks.get(cfg, "motion_blink_gap_spread")
    rnd = _mulberry32(zlib.crc32(f"{sid}:{cid}".encode()))
    t = start + first + rnd() * first_sp
    out: list[float] = []
    while t < end - 0.3:
        out.append(round(t, 3))
        t += gap + rnd() * gap_sp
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
    (r"<text\b", "<text> (no SVG <text> elements: words go in HTML stickers or cards, max 3 words)"),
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


# ---- null origins, placeholder output, missing selectors, long stickers (found on 1-rupee-p1, 2026-11-20)
_NULL_ORIGIN = re.compile(r"""['"]?\b(svgOrigin|transformOrigin)['"]?\s*:\s*(null|undefined|(['"`])\s*\3)""")
_PLACEHOLDER_WHOLE = re.compile(r"^\s*\(?(?:PLACEHOLDER|TODO|TBD|FIXME|N/?A|\.{3}|…|(?:see|same as|as|unchanged from|omitted|truncated)(?: (?:above|below|before|previous|earlier))?)\)?\.?\s*$", re.I)
_LIT_LOOKUP = re.compile(r"""\bk\s*\.\s*(?:(?:el|all)|m\s*\.\s*\w+)\s*\(\s*(['"])([^'"`$\\]*)\1\s*,|\bk\s*\.\s*(?:el|all)\s*\(\s*(['"])([^'"`$\\]*)\3\s*\)""")
_DYNAMIC_DOM = re.compile(r"createElement|innerHTML|outerHTML|insertAdjacentHTML|appendChild|\.append\s*\(|\.prepend\s*\(|cloneNode|classList|className|setAttribute\s*\(\s*['\"]class|\.id\s*=")
# classes / ids the shell, the kit or the k.m helpers always provide inside a shot
_KIT_CLASSES = {"actor", "var", "flip", "prop", "props", "fx", "fg", "fg-edge", "fg-set", "set", "set-angle", "cam", "shot",
                "shot-in", "w", "hl", "em", "sticker", "kit-light", "cont", "clip", "screen"}
_SIMPLE_SEL = re.compile(r"^[\w\s.#>+~-]+$")
MAX_STICKER_WORDS = 3


def _origin_problems(sid: str, js: str) -> list[str]:
    out = []
    for m in _NULL_ORIGIN.finditer(js):
        out.append(f"shot {sid} js: {m.group(1)}: {m.group(2)} crashes GSAP when the tween starts (and stops the whole clip); "
                   f"use a string like '50% 50%', k.pivot(...) only after checking it is not null, or drop the key")
    return out


_CODE_TEXT = re.compile(r"\bk\s*\.\s*(?:el|all|m|actor|part|act|anchor)\s*\(|\btl\s*\.\s*(?:to|from|fromTo|set)\s*\(")


def _code_in_markup_problems(where: str, text) -> list[str]:
    """A markup field that holds the shot's JavaScript (seen: fx answered with the js again) would print the code
    on screen as text."""
    if not isinstance(text, str) or not text.strip():
        return []
    outside = re.sub(r"<(script|style)\b.*?</\1>", "", text, flags=re.S | re.I)
    outside = re.sub(r"<[^>]*>", " ", outside)
    if _CODE_TEXT.search(outside):
        return [f"{where}: holds JavaScript, not markup (the code goes in js; this field takes elements only)"]
    return []


def _placeholder_problems(where: str, text) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    if _PLACEHOLDER_WHOLE.match(text) or re.search(r"\bPLACEHOLDER\b", text):
        return [f"{where}: is a placeholder, write the real content"]
    return []


def _own_names(markup: str) -> tuple[set[str], set[str]]:
    classes, ids = set(), set()
    for m in re.finditer(r"""\bclass\s*=\s*(?:"([^"]*)"|'([^']*)')""", markup):
        classes.update((m.group(1) or m.group(2) or "").split())
    for m in re.finditer(r"""\bid\s*=\s*(?:"([^"]*)"|'([^']*)')""", markup):
        ids.add(m.group(1) or m.group(2) or "")
    return classes, ids


def _selector_problems(sid: str, part: dict, js: str, extra_markup: str = "") -> list[str]:
    if _DYNAMIC_DOM.search(js):
        return []
    markup = "\n".join([str(part.get(f) or "") for f in ("props", "fg", "fx")] + [extra_markup])
    classes, ids = _own_names(markup)
    out = []
    for m in _LIT_LOOKUP.finditer(js):
        sel = (m.group(2) if m.group(2) is not None else m.group(4) or "").strip()
        if not sel or not _SIMPLE_SEL.match(sel):
            continue
        toks = re.findall(r"[.#]([\w-]+)", sel)
        if any(t in ("set", "set-angle") or t.startswith("set-") for t in toks):
            continue  # targets the set art (not this shot's markup)
        missing = []
        for kind, name in re.findall(r"([.#])([\w-]+)", sel):
            if kind == "." and (name in _KIT_CLASSES or name.startswith("set-")):
                continue
            if kind == "#" and name.startswith(sid):
                continue  # kit-made ids (#<sid>-<cid>...)
            if (kind == "." and name not in classes) or (kind == "#" and name not in ids):
                missing.append(kind + name)
        if missing:
            out.append(f"shot {sid} js: k lookup '{sel}' finds nothing: {', '.join(missing)} is not in this shot's "
                       f"props/fg/fx markup (add the element there, or drop the lookup)")
    return out


class _TextWalk(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.svg = 0
        self.skip = 0
        self.stack: list[list] = []   # [tag, text]
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "svg":
            self.svg += 1
        if tag in ("style", "script"):
            self.skip += 1
        if tag not in ("br", "img", "hr", "input"):
            self.stack.append([tag, ""])

    def handle_endtag(self, tag):
        if tag == "svg":
            self.svg = max(0, self.svg - 1)
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        while self.stack:
            t, txt = self.stack.pop()
            if txt.strip() and not self.svg:
                self.found.append(txt.strip())
            if t == tag:
                break

    def handle_data(self, data):
        if self.stack and not self.skip:
            self.stack[-1][1] += data


def sticker_text_problems(sid: str, part: dict) -> list[str]:
    out = []
    for f in ("props", "fg", "fx"):
        markup = part.get(f)
        if not isinstance(markup, str) or "<" not in markup:
            continue
        w = _TextWalk()
        try:
            w.feed(markup)
            w.close()
        except Exception:
            continue
        for txt in w.found:
            n = len([t for t in txt.split() if re.search(r"\w", t)])
            if n > MAX_STICKER_WORDS:
                out.append(f"shot {sid} {f}: text '{txt[:40]}' has {n} words; at most {MAX_STICKER_WORDS} words per sticker or card")
    return out


def _scan(where: str, text, js: bool, probs: list[str]) -> None:
    if not isinstance(text, str):
        return
    for pat, label in (_JS_BANNED if js else []) + _ANY_BANNED:
        if re.search(pat, text):
            probs.append(f"{where}: remove {label}")


# Fonts a composition may name: the shell's @font-face families, CSS generic families, and the families the renderer
# resolves by name (HyperFrames 0.9.65, the pinned CLI: its bundled fonts and the system fonts it aliases to them).
# Any other family fails the renderer's check (`font_family_without_font_face`), and a shot can't declare its own
# @font-face (no `url(`), so it is caught here, on the shot that names it.
KIT_FONTS = frozenset({"reelcaption", "reelhead", "reelhand", "reeldeva"})
_GENERIC_FONTS = frozenset({
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif", "ui-monospace",
    "ui-rounded", "math", "emoji", "fangsong", "-apple-system", "blinkmacsystemfont", "inherit", "initial", "unset",
    "revert"})
RENDERER_FONTS = frozenset((
    "andale mono|archivo black|arial|arial black|avenir|avenir next|bebas neue|book antiqua|calibri|cambria|candara|"
    "consolas|corbel|courier|courier new|dejavu sans|dejavu sans mono|dejavu serif|din alternate|eb garamond|futura|"
    "garamond|geneva|georgia|helvetica|helvetica bold|helvetica neue|ibm plex mono|inter|jetbrains mono|lato|"
    "league gothic|liberation mono|liberation sans|liberation serif|lucida console|lucida grande|lucida sans|"
    "lucida sans typewriter|lucida sans unicode|menlo|monaco|montserrat|noto sans|noto sans japanese|noto sans jp|"
    "nunito|open sans|optima|oswald|outfit|palatino|palatino linotype|playfair display|poppins|roboto|segoe ui|sf mono|"
    "sf pro|sf pro display|sf pro rounded|sf pro text|source code pro|space mono|tahoma|times|times new roman|"
    "trebuchet ms|verdana").split("|"))
# A family list in CSS runs to the end of its declaration (`;`, `}`) or of the attribute or tag it sits in.
_DECL_VALUE = r"((?:\"[^\"]*\"|'[^']*'|[^;}{\"'<>`])+)"
_CSS_FONT = re.compile(r"(?<![\w-])(font-family|font)\s*:\s*" + _DECL_VALUE, re.I)
_STYLE_ATTR = re.compile(r"""(?<![\w-])style\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_STYLE_TAG = re.compile(r"<style[^>]*>(.*?)</style>", re.I | re.S)
_SVG_FONT_ATTR = re.compile(r"""(?<![\w-])font-family\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_JS_FONT = re.compile(r"""(?<![\w$-])["']?(fontFamily|font-family|font)["']?\s*[:=]\s*(["'`])((?:(?!\2)[^\\]|\\.)*)\2""")
_JS_STRING = re.compile(r""""(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`""")
# In the `font:` shorthand the family list follows the size (and line height): `900 300px/1 "Arial Black", Impact`.
_FONT_SIZE = re.compile(
    r"(?<![\w.-])(?:\d*\.?\d+(?:px|em|rem|pt|pc|%|vh|vw|vmin|vmax|ex|ch|cm|mm|in|q|lh|rlh)|xx-small|x-small|small|"
    r"medium|large|x-large|xx-large|xxx-large|smaller|larger|calc\([^)]*\))"
    r"(?:\s*/\s*(?:\d*\.?\d+[a-z%]*|normal|calc\([^)]*\)))?\s+", re.I)
_DEVA_HINT = re.compile(r"devanagari|mangal|mukta|kokila|aparajita|utsaah|sanskrit", re.I)


def _family_span(prop: str, value: str) -> tuple[int, int] | None:
    """Where the family list sits inside one declaration's value (None: none, e.g. `font: inherit`)."""
    if "var(" in value.lower():
        return None                    # a custom property: its value is checked where it is set, if at all
    if prop.lower() in ("font-family", "fontfamily"):
        return 0, len(value)
    m = _FONT_SIZE.search(value)
    return (m.end(), len(value)) if m else None


def _font_spans(text: str, kind: str) -> list[tuple[int, int]]:
    """(start, end) offsets of every font family list in one field (`kind`: css | html | js)."""
    out: list[tuple[int, int]] = []
    if not isinstance(text, str) or "ont" not in text:
        return out

    def css_in(a: int, b: int) -> None:
        for m in _CSS_FONT.finditer(text, a, b):
            sp = _family_span(m.group(1), m.group(2))
            if sp:
                out.append((m.start(2) + sp[0], m.start(2) + sp[1]))

    if kind == "css":
        css_in(0, len(text))
    elif kind == "html":
        for rx in (_STYLE_ATTR, _SVG_FONT_ATTR):
            for m in rx.finditer(text):
                g = 1 if m.group(1) is not None else 2
                if rx is _STYLE_ATTR:
                    css_in(m.start(g), m.end(g))
                else:
                    out.append((m.start(g), m.end(g)))
        for m in _STYLE_TAG.finditer(text):
            css_in(m.start(1), m.end(1))
    else:
        values = []
        for m in _JS_FONT.finditer(text):
            values.append(m.start(3))
            sp = _family_span(m.group(1), m.group(3))
            if sp:
                out.append((m.start(3) + sp[0], m.start(3) + sp[1]))
        for m in _JS_STRING.finditer(text):       # CSS written inside a string: "font: 700 50px Baloo"
            if m.start() + 1 not in values:
                css_in(m.start() + 1, m.end() - 1)
    return sorted(set(out))


def _split_families(value: str) -> list[str]:
    return re.split(r",(?=(?:[^\"']|\"[^\"]*\"|'[^']*')*$)", value)


def _family_name(part: str) -> str:
    name = re.sub(r"\s*!important\s*$", "", part.strip(), flags=re.I).strip().replace("\\", "")
    return name.strip("\"'").strip().lower()


def _is_name(n: str) -> bool:
    return bool(n) and "(" not in n and "$" not in n and "{" not in n


def _font_names(value: str) -> list[str]:
    if "var(" in value.lower():
        return []
    return [n for n in map(_family_name, _split_families(value)) if _is_name(n)]


def _loadable(name: str) -> bool:
    return name in KIT_FONTS or name in _GENERIC_FONTS or name in RENDERER_FONTS


def font_names(text, kind: str) -> set[str]:
    """Every font family one field names (`kind`: css | html | js), lower case."""
    if not isinstance(text, str):
        return set()
    return {n for a, b in _font_spans(text, kind) for n in _font_names(text[a:b])}


def font_problems(where: str, text, kind: str) -> list[str]:
    """Font families in one field (`kind`: css | html | js) that the render can't load."""
    bad = sorted(n for n in font_names(text, kind) if not _loadable(n))
    return [f"{where}: font '{n}' can't be loaded at render time; use the kit's fonts (\"ReelHead\" for titles and "
            f"numbers, \"ReelCaption\" for labels, \"ReelHand\" for handwriting, \"ReelDeva\" for Devanagari) or "
            f"sans-serif" for n in bad]


def _repair_family_list(value: str) -> str:
    """The list without the families the render can't load. The page already falls back past them, so this only
    writes down what the render does; a list left with nothing gets the kit's head font (ReelDeva when the lost
    family was a Devanagari one). Unquoted names: the list may sit inside a quoted attribute or JS string."""
    if "var(" in value.lower():
        return value
    core = value.rstrip()
    tail = value[len(core):]
    imp = re.search(r"\s*!important\s*$", core, re.I)
    if imp:
        core, tail = core[:imp.start()], core[imp.start():] + tail
    lead = core[:len(core) - len(core.lstrip())]
    keep, lost = [], []
    for p in _split_families(core):
        n = _family_name(p)
        if _is_name(n) and not _loadable(n):
            lost.append(n)
        else:
            keep.append(p.strip())
    if not lost:
        return value
    keep = [p for p in keep if p]
    names = [_family_name(p) for p in keep]
    if not any(n not in _GENERIC_FONTS for n in names):
        # only a generic family is left: lead with the kit font closest to what was asked for
        if any(_DEVA_HINT.search(n) for n in lost):
            kit = ["ReelDeva"]
        elif "cursive" in names:
            kit = ["ReelHand"]
        elif not names or names[0] in ("sans-serif", "system-ui", "ui-sans-serif", "ui-rounded", "fantasy"):
            kit = ["ReelHead", "ReelDeva"]
        else:
            kit = []                   # serif, monospace: the generic is the intent
        keep = kit + (keep or ["sans-serif"])
    return lead + ", ".join(keep) + tail


def repair_fonts(text, kind: str):
    """`text` with every family the render can't load taken out of its font stacks (`kind`: css | html | js):
    `font-family:` and the `font:` shorthand, style attributes, <style> tags, SVG attributes and JS."""
    if not isinstance(text, str):
        return text
    spans = _font_spans(text, kind)
    if not spans:
        return text
    out, pos = [], 0
    for a, b in spans:
        if a < pos:
            continue
        out += [text[pos:a], _repair_family_list(text[a:b])]
        pos = b
    out.append(text[pos:])
    return "".join(out)


# ---------------------------------------------------------------- scoping a part's CSS
_UNSCOPABLE = re.compile(r"^(?:html|body|:root|\*|&)(?![\w-])", re.I)
_NESTING_AT = re.compile(r"@(media|supports|container|layer)\b", re.I)


def _css_blocks(css: str) -> list[tuple[str, str]]:
    """Top-level (head, body) pairs; a head with no braces after it comes back with body None."""
    css = re.sub(r"/\*.*?\*/", "", css or "", flags=re.S)
    out, pos = [], 0
    while pos < len(css):
        brace = css.find("{", pos)
        if brace < 0:
            if css[pos:].strip():
                out.append((css[pos:], None))
            break
        depth, j = 1, brace + 1
        while j < len(css) and depth:
            depth += (css[j] == "{") - (css[j] == "}")
            j += 1
        out.append((css[pos:brace], css[brace + 1:j - 1]))
        pos = j
    return out


def scope_css(css: str, scope: str) -> str:
    """`css` with `scope` (`#<shot id>` or `.set-<id>`) put in front of every selector that lacks it, inside @media and
    @supports too. Safe: the part's markup only ever lives inside that element. Selectors that start with `html`,
    `body`, `:root`, `*` or another `#id` (another shot) are left alone, so the part check still names them."""
    if not isinstance(css, str) or "{" not in css:
        return css
    tail = r"(?![\w-])" if scope.startswith(".") else r"(?![A-Za-z0-9_])"
    own = re.compile(re.escape(scope) + tail)
    changed = [False]

    def walk(s: str) -> str:
        out = []
        for head, body in _css_blocks(s):
            if body is None:
                out.append(head)
                continue
            h = head.strip()
            if h.startswith("@"):
                out.append(f"{head}{{{walk(body) if _NESTING_AT.match(h) else body}}}")
                continue
            sels = []
            for sel in (x.strip() for x in h.split(",")):
                if sel and not (own.match(sel) or sel.startswith("#") or _UNSCOPABLE.match(sel)):
                    sel, changed[0] = f"{scope} {sel}", True
                if sel:
                    sels.append(sel)
            out.append(f"{', '.join(sels)}{{{body}}}")
        return "\n".join(out)

    new = walk(css)
    return new if changed[0] else css


def css_of_shot(css: str, sid: str) -> tuple[str, str]:
    """(the rules of the combined creative CSS that belong to shot `sid`, the rest). A rule belongs to the shot when
    every selector in it (inside @media too) starts with `#<sid>`."""
    own = re.compile(rf"#{re.escape(sid)}(?![A-Za-z0-9_])")

    def mine(head: str, body: str | None) -> bool:
        h = head.strip()
        if body is None or not h:
            return False
        if h.startswith("@"):
            inner = [b for b in _css_blocks(body)] if _NESTING_AT.match(h) else []
            return bool(inner) and all(mine(a, b) for a, b in inner)
        sels = [x.strip() for x in h.split(",") if x.strip()]
        return bool(sels) and all(own.match(x) for x in sels)

    a, b = [], []
    for head, body in _css_blocks(css or ""):
        text = head.strip() if body is None else f"{head.strip()}{{{body}}}"
        (a if mine(head, body) else b).append(text)
    return "\n".join(a), "\n".join(x for x in b if x)


def tidy_part(kind: str, part_id: str, part: dict) -> dict:
    """Mend in code what the part check would otherwise send back to the model (in place, returned): font stacks that
    name a family the render can't load, and CSS selectors not scoped under the part."""
    if not isinstance(part, dict):
        return part
    fields = {"html": "html", "css": "css"} if kind == "setting" else \
        {"props": "html", "fg": "html", "fx": "html", "css": "css", "js": "js"}
    for f, k in fields.items():
        if isinstance(part.get(f), str):
            part[f] = repair_fonts(part[f], k)
    if isinstance(part.get("css"), str) and part_id:
        part["css"] = scope_css(part["css"], f".set-{part_id}" if kind == "setting" else f"#{part_id}")
    return part


def tidy_creative_fonts(creative: dict) -> dict:
    """A copy of the creative layer with every font stack repaired (`repair_fonts`), for the assembled page."""
    c = {**creative, "css": repair_fonts(creative.get("css", ""), "css")}
    c["settings"] = [{**s, "css": repair_fonts(s.get("css", ""), "css"), "html": repair_fonts(s.get("html", ""), "html")}
                     for s in creative.get("settings") or []]
    c["shots"] = [{**s, **{f: repair_fonts(s.get(f, ""), "html") for f in ("props", "fg", "fx") if f in s},
                   **({"js": repair_fonts(s["js"], "js")} if "js" in s else {})} for s in creative.get("shots") or []]
    return c


def shot_context(plan: dict, settings: dict | list, sid: str) -> dict:
    """Keyword arguments for `part_problems("shot", sid, ...)`: the set art markup the shot may look elements up in, and
    whether its literal selectors can be checked at all (a `continuous` shot is merged into the previous shot's DOM,
    so `k.el` can find that shot's elements too). `settings` is {id: {html}} or the creative `settings` list."""
    by = settings if isinstance(settings, dict) else {x.get("id"): x for x in settings or []}
    shots = plan.get("shots", [])
    i = next((n for n, x in enumerate(shots) if x.get("id") == sid), None)
    if i is None:
        return {}
    cur = shots[i]
    prev = shots[i - 1] if i else None
    merged = bool(prev) and cur.get("transition_in") == "continuous" and prev.get("setting") == cur.get("setting") \
        and prev.get("angle") == cur.get("angle")
    return {"extra_markup": str((by.get(cur.get("setting")) or {}).get("html") or ""), "check_selectors": not merged}


def part_problems(kind: str, part_id: str, part: dict, extra_markup: str = "", check_selectors: bool = True) -> list[str]:
    """Static checks for ONE creative part: a setting ({css, html}) or a shot ({props, fg, js, css?}).
    `shot_context` gives the keyword arguments for a shot (the set art its lookups may target)."""
    probs: list[str] = []
    if kind == "setting":
        _scan(f"setting '{part_id}' html", part.get("html", ""), False, probs)
        _scan(f"setting '{part_id}' css", part.get("css", ""), False, probs)
        for f in ("html", "css"):
            probs += _placeholder_problems(f"setting '{part_id}' {f}", part.get(f))
            probs += font_problems(f"setting '{part_id}' {f}", part.get(f), f)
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
        for f in ("props", "fg", "fx", "css"):
            probs += _placeholder_problems(f"shot {sid} {f}", part.get(f))
            if f != "css":
                probs += _code_in_markup_problems(f"shot {sid} {f}", part.get(f))
            probs += font_problems(f"shot {sid} {f}", part.get(f), "css" if f == "css" else "html")
        probs += _placeholder_problems(f"shot {sid} js", js)
        probs += font_problems(f"shot {sid} js", js, "js")
        probs += _origin_problems(sid, js)
        if check_selectors:
            probs += _selector_problems(sid, part, js, extra_markup)
        probs += sticker_text_problems(sid, part)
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
        probs += part_problems("shot", s.get("id"), s, **shot_context(plan, settings, s.get("id")))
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


# ---------------------------------------------------------------- code-made textures
def _png_bytes(px: np.ndarray) -> bytes:
    """px: (h, w) uint8 -> grayscale PNG, or (h, w, 2) -> grayscale+alpha PNG."""
    h, w = px.shape[:2]
    ctype = 0 if px.ndim == 2 else 4
    raw = b"".join(b"\x00" + px[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _wrap_noise(rng, size: int, sx: float, sy: float | None = None) -> np.ndarray:
    """Seamless gaussian-blurred noise (blur done in the frequency domain, so it wraps), scaled to mean 0, std 1."""
    sy = sx if sy is None else sy
    n = rng.normal(0, 1, (size, size))
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.fftfreq(size)[None, :]
    k = np.exp(-2 * (np.pi ** 2) * ((fx * sx) ** 2 + (fy * sy) ** 2))
    out = np.fft.ifft2(np.fft.fft2(n) * k).real
    return (out - out.mean()) / (out.std() or 1.0)


def _smooth(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _la(alpha: np.ndarray, gray: int = 24) -> np.ndarray:
    a = np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)
    return np.stack([np.full_like(a, gray), a], axis=-1)


def texture_png(kind: str, size: int = 512, seed: int = 11) -> bytes:
    """A tileable PNG for a texture kind: paper | halftone | hatch | riso (deterministic; ValueError otherwise)."""
    if kind not in ("paper", "halftone", "hatch", "riso"):
        raise ValueError(f"unknown texture {kind!r}; choose from paper, halftone, hatch, riso")
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    if kind == "paper":
        mottle = _wrap_noise(rng, size, size / 14)           # soft clouds
        mid = _wrap_noise(rng, size, size / 60)
        fine = _wrap_noise(rng, size, 1.2)
        # fibres: short streaks in a few directions, blended
        fib = _wrap_noise(rng, size, 9.0, 0.7) * 0.5 + _wrap_noise(rng, size, 0.7, 9.0) * 0.5
        fib = np.clip(fib, -3, 3)
        v = 196 + 9 * mottle + 5 * mid + 4 * fine + 6 * np.where(np.abs(fib) > 1.3, fib, 0)
        return _png_bytes(np.clip(v, 0, 255).astype(np.uint8))
    if kind == "halftone":
        n = 24                                                # lattice cells across the tile (even, so it wraps)
        s = size / n
        fxv, fyv = xx / s, yy / s
        k0, l0 = np.round(fxv), np.round(fyv)
        size_noise = _wrap_noise(rng, size, size / 5)
        best = np.full((size, size), 1e9)
        rad = np.zeros((size, size))
        for dk in (-1, 0, 1):
            for dl in (-1, 0, 1):
                k, l = k0 + dk, l0 + dl
                ok = ((k + l) % 2 == 0)
                d = np.hypot(fxv - k, fyv - l) * s
                cx = ((k * s) % size).astype(int) % size
                cy = ((l * s) % size).astype(int) % size
                r = s * (0.40 + 0.07 * size_noise[cy, cx])
                upd = ok & (d < best)
                best = np.where(upd, d, best)
                rad = np.where(upd, r, rad)
        return _png_bytes(_la(np.clip(rad - best + 0.6, 0, 1) * 0.9))
    if kind == "hatch":
        n = 56                                                # lines across the tile
        wob = _wrap_noise(rng, size, 40) * 0.22 + _wrap_noise(rng, size, 6) * 0.05
        ph = (xx + yy) * n / size + wob
        f = ph - np.floor(ph)
        line = _smooth(0.28 - np.abs(f - 0.5), 0.0, 0.1)
        # small short gaps (fine noise), per-line weight, and a very gentle low-frequency density drift (about +-15%)
        gaps = _smooth(_wrap_noise(rng, size, 2.5) + 2.0, 0.0, 1.2)
        per_line = rng.uniform(0.75, 1.0, n)[np.floor(ph).astype(int) % n]
        drift = 1 + 0.15 * np.clip(_wrap_noise(rng, size, 90), -1.5, 1.5)
        tooth = _smooth(_wrap_noise(rng, size, 1.0) + 1.3, 0.0, 1.0)
        return _png_bytes(_la(np.clip(line * gaps * per_line * drift * tooth, 0, 1) * 0.75))
    # riso: clumped speckle plus faint horizontal streaks
    clump = _wrap_noise(rng, size, 14)
    spec = _wrap_noise(rng, size, 0.9)
    streak = _wrap_noise(rng, size, 30, 1.0)
    v = spec + 0.9 * clump + 0.5 * streak
    alpha = _smooth(v, 1.7, 2.6) * 0.9 + _smooth(streak, 1.6, 3.0) * 0.18
    return _png_bytes(_la(np.clip(alpha, 0, 1)))


def texture_layer(tokens: dict) -> tuple[str, str, dict[str, bytes]]:
    """(html, css, files) for the look's texture overlay; ("", "", {}) when the look has none. Pure function."""
    tex = (tokens or {}).get("texture") or {}
    kind = tex.get("kind", "none")
    try:
        strength = min(1.0, max(0.0, float(tex.get("strength", 0.0))))
        scale = min(4.0, max(0.25, float(tex.get("scale", 1.0))))
    except (TypeError, ValueError):
        return "", "", {}
    if kind == "none" or strength <= 0:
        return "", "", {}
    if kind not in styles.TEXTURES:
        raise ValueError(f"unknown texture {kind!r}")
    blend = tex.get("blend") if tex.get("blend") in styles.TEXTURE_BLENDS else "multiply"
    px = f"{512 * scale:g}px"
    path = f"assets/textures/{kind}.png"
    css = (f'  #texture {{ position:absolute; inset:0; pointer-events:none; background:url("{path}") 0 0 / {px} {px} repeat;\n'
           f'             opacity:{strength:g}; mix-blend-mode:{blend}; }}\n')
    return '<div id="texture" data-layout-ignore></div>', css, {path: texture_png(kind)}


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
  #captions { position:absolute; left:0; top:__CAPY__px; width:1080px; height:__CAPH__px; overflow:visible; }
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
  .card.twist .ct { font-size:64px; color:#160e09; background:__ACCENT__; padding:18px 34px 22px; border-radius:22px;
                    transform:rotate(-2deg); box-shadow:0 12px 0 rgba(0,0,0,.35), 0 22px 50px rgba(0,0,0,.5); }
  .card.outro { left:0; top:0; width:1080px; height:1920px; background:#000; align-items:center; justify-content:center; }
  .card.outro .ct { font-size:76px; color:#fff; letter-spacing:1px; padding:0 60px; }
  .card.send_after { left:0; top:0; width:1080px; height:1920px; background:rgba(0,0,0,.25); align-items:flex-start; padding-top:__SENDY__px; box-sizing:border-box; }
  .card.send_after .ct { font-size:40px; font-weight:700; color:#fff; letter-spacing:1px; max-width:780px; line-height:1.2;
                         text-shadow:0 3px 14px rgba(0,0,0,.85), 0 1px 3px rgba(0,0,0,.9); }
  .card.vote { left:0; top:0; width:1080px; height:1920px; background:rgba(0,0,0,.55); flex-direction:column; align-items:center;
               justify-content:flex-start; box-sizing:border-box; padding-top:__VOTEY__px; }
  .card.vote .vbox { display:flex; flex-direction:column; align-items:center; }
  .card.vote .vq { max-width:900px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800; font-size:70px;
                   line-height:1.1; color:#fff; text-wrap:balance; text-shadow:0 6px 24px rgba(0,0,0,.8); }
  .card.vote .vrow { display:flex; gap:28px; margin-top:64px; width:960px; justify-content:center; }
  .card.vote .vh { flex:1 1 0; height:360px; border-radius:36px; border:5px solid rgba(255,255,255,.9); display:flex; align-items:center;
                   justify-content:center; text-align:center; padding:0 24px; box-sizing:border-box; color:#fff;
                   font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800; font-size:62px; line-height:1.1; text-wrap:balance; }
  .card.vote .vy { background:rgba(46,160,90,.82); }
  .card.vote .vn { background:rgba(205,64,64,.82); }
  .card.vote .vc { margin-top:56px; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800; font-size:34px; letter-spacing:5px;
                   color:#fff; opacity:.85; text-shadow:0 3px 14px rgba(0,0,0,.8); }
  #hud { position:absolute; left:50%; top:__HUDY__px; transform:translateX(-50%); display:flex; align-items:center; gap:14px;
         padding:12px 34px 14px; border-radius:999px; background:rgba(22,14,9,.86); border:5px solid __ACCENT__; opacity:0;
         pointer-events:none; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800; font-size:46px; color:#fff;
         white-space:nowrap; line-height:1.1; }
  #hud .lab { color:__ACCENT__; letter-spacing:5px; }
  #hud .n { position:relative; display:inline-block; width:1.1em; height:1.1em; text-align:center; }
  #hud .n b { position:absolute; inset:0; opacity:0; font-weight:800; }
  .slot { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; visibility:hidden; }
  .cap { display:inline-block; max-width:__CAPW__px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800;
         font-size:__CAPFS__px; line-height:__CAPLH__; color:#fff;
         text-shadow:-__CAPS__px -__CAPS__px 0 #120a06, __CAPS__px -__CAPS__px 0 #120a06, -__CAPS__px __CAPS__px 0 #120a06, __CAPS__px __CAPS__px 0 #120a06,
                     0 -__CAPS2__px 0 #120a06, 0 __CAPS2__px 0 #120a06, -__CAPS2__px 0 0 #120a06, __CAPS2__px 0 0 #120a06,
                     0 8px 26px rgba(0,0,0,__CAPSH__); }
  .cap { text-wrap:balance; }
  .cap .w { display:inline-block; white-space:nowrap; }
  .cap .em { position:relative; color:#160e09; text-shadow:none; padding:0 6px; margin:0 2px; isolation:isolate; }
  .cap .em > i { position:absolute; left:-6px; right:-6px; top:8%; bottom:4%; z-index:-1; border-radius:16px;
                 background:__ACCENT__; transform-origin:0% 50%; box-shadow:0 6px 0 rgba(0,0,0,.35); }
  .sticker { color:#1b130d; filter: drop-shadow(0 0 0 #f4ead8) drop-shadow(5px 0 0 #f4ead8) drop-shadow(-5px 0 0 #f4ead8)
             drop-shadow(0 5px 0 #f4ead8) drop-shadow(0 -5px 0 #f4ead8) drop-shadow(0 14px 18px rgba(0,0,0,.45)); }
  .hl { position:relative; display:inline-block; isolation:isolate; }
  .hl > i { position:absolute; left:-8px; right:-8px; top:10%; bottom:2%; z-index:-1; border-radius:14px;
            background:__ACCENT__; transform-origin:0% 50%; }
  .hand { font-family:"ReelHand", cursive; font-weight:700; }
  .head { font-family:"ReelHead", sans-serif; font-weight:800; }
  .slot .cap { position:relative; isolation:isolate; }
  .slot .cap::before { content:""; position:absolute; left:-70px; right:-70px; top:-34px; bottom:-34px; z-index:-1; pointer-events:none;
         background:radial-gradient(closest-side, rgba(10,6,4,__CAPSC__), rgba(10,6,4,__CAPSC2__) 55%, rgba(10,6,4,0) 100%); }
"""


def _num(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


# A look's meme hook (styles.HOOK_STYLES "meme"): the hook card as a full-width white band with black text, like a meme
# caption. Only on pages whose look asks for it, so every other page stays byte for byte as it was.
MEME_HOOK_CSS = """
  .card.hook.meme { left:0; width:1080px; top:150px; }
  .card.hook.meme .ct { display:block; width:1080px; max-width:1080px; box-sizing:border-box; font-size:60px; color:#111;
                        background:#fff; padding:30px 56px 34px; border-radius:0; box-shadow:0 10px 30px rgba(0,0,0,.35);
                        line-height:1.14; }
"""


def _caption_css(css: str, cfg: dict) -> str:
    """Fill the caption look placeholders from the rulebook's `caption_*` settings (today's values by default)."""
    g = lambda k: ks.get(cfg, k)  # noqa: E731
    sc = g("caption_scrim_opacity")
    # the send line sits at the top, above the part label (9.4 %, just under the platform's top bar), on the dark top
    # of the frame: at 31 % it covered Nani's forehead and at 20 % her hood (26 Nov 2026); the vote card at 22 %
    css = css.replace("__SENDY__", "180").replace("__VOTEY__", "420")
    return (css.replace("__CAPY__", _num(g("caption_band_y"))).replace("__CAPH__", _num(ks.CAPTION_BOX_H)).replace("__CAPW__", _num(g("caption_width")))
            .replace("__CAPFS__", _num(g("caption_font_size"))).replace("__CAPLH__", _num(g("caption_line_height")))
            .replace("__CAPS2__", _num(g("caption_stroke_px") + 1)).replace("__CAPS__", _num(g("caption_stroke_px")))
            .replace("__CAPSH__", _num(g("caption_shadow_opacity")).removeprefix("0")).replace("__CAPSC2__", _num(round(sc * 0.59375, 3)))
            .replace("__CAPSC__", _num(sc)).replace("__CAPCARDFS__", _num(g("caption_card_font_size"))))


def _cards_html(plan: dict, hook_style: str = "pill") -> str:
    """The Reels hook / CTA cards (plan["cards"]); kit.js times them. hook_style "meme": the hook card is a full-width
    white band with the premise in black at the top, up for the whole reel (styles.HOOK_STYLES)."""
    out = []
    for c in plan.get("cards") or []:
        if c["kind"] == "outro":
            continue
        if c["kind"] == "vote":
            e = html.escape
            out.append(f'<div id="card-vote" class="card vote" data-layout-ignore><div class="vbox">'
                       f'<div class="vq">{e(str(c.get("question", "")))}</div>'
                       f'<div class="vrow"><div class="vh vy">{e(str(c.get("yes", "")))}</div>'
                       f'<div class="vh vn">{e(str(c.get("no", "")))}</div></div>'
                       f'<div class="vc">{e(str(c.get("comment") or "COMMENT KARO"))}</div></div></div>')
            continue
        icon = f'<i>{html.escape(str(c.get("icon", "+")))}</i>' if c["kind"] == "cta" else ""
        meme = " meme" if c["kind"] == "hook" and hook_style == "meme" else ""
        out.append(f'<div id="card-{c["kind"]}" class="card {c["kind"]}{meme}" data-layout-ignore>'
                   f'<span class="ct">{icon}{html.escape(str(c["text"]))}</span></div>')
    return "\n    ".join(out)


def _outro_html(plan: dict) -> str:
    """The black "Follow for Part N" end card (plan["cards"] kind outro); drawn after the captions so it covers all."""
    for c in plan.get("cards") or []:
        if c["kind"] == "outro":
            return (f'<div id="card-outro" class="card outro" data-layout-ignore>'
                    f'<span class="ct">{html.escape(str(c["text"]))}</span></div>')
    return ""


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
  .cap { color:__INK__; text-shadow:none; font-size:__CAPCARDFS__px; }
  .slot .cap::before { left:-38px; right:-38px; top:-20px; bottom:-24px; border-radius:30px;
         background:#fbf8f2; box-shadow:0 10px 0 rgba(31,42,68,.16), 0 22px 44px rgba(31,42,68,.22); }
  .cap .em { color:__INK__; }
"""


def _effects_html(tokens: dict) -> str:
    """Dust motes, grain and the vignette, as the story's style direction wants them (bright styles have none)."""
    out = []
    if tokens.get("dust", True):
        out.append(f'<div id="dust" data-layout-ignore>{_dust()}</div>')
    tex_html = texture_layer(tokens)[0]
    if tex_html:
        out.append(tex_html)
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
_TRANS_KEY = {"cross_dissolve": "motion_dissolve_dur", "whip_pan": "motion_whip_dur", "zoom_through": "motion_zoom_through_dur",
              "flash": "motion_flash_dur", "dip_to_black": "motion_dip_dur"}
CONTINUOUS_MOVE = 0.5
_STATE_ACTIONS = ("turn", "pose_to")


def action_name(a: dict) -> str | None:
    return a.get("do") or a.get("kind") or a.get("action") or a.get("type")


def shot_groups(plan: dict, cfg: dict | None = None) -> list[dict]:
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
                and prev.get("angle") == shot.get("angle")
                and camera_height.height_of(prev) == camera_height.height_of(shot)):   # a new height is a new picture
            groups[-1]["shots"].append(shot)
            continue
        kind = None if (tin is None or not groups) else (tin if tin in TRANSITIONS else "cut")
        dur, overlap = TRANSITIONS.get(kind, (0.0, 0.0))
        if cfg and kind in _TRANS_KEY:      # the rulebook's transition lengths (the overlap follows the length)
            dur = ks.get(cfg, _TRANS_KEY[kind])
            overlap = dur if TRANSITIONS[kind][1] else 0.0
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
                    if isinstance(a, dict) and a.get("auto") == "orbit":
                        evs[-1]["by"] = "camera"      # the camera went round, the character didn't turn (decision 0037)
                state[cid] = new
    return out


def twin_of(stance: dict | None, cfg: dict | None) -> dict | None:
    """The twin offset a rigged character's symmetric gestures get (decision 0040): the free arm (opposite the weight
    leg) starts twin_lag s later and stops twin_share short. None when both are 0 (a mirror image, as before)."""
    lag, share = float(ks.get(cfg, "twin_lag")), float(ks.get(cfg, "twin_share"))
    if lag <= 0 and share <= 0:
        return None
    return {"side": rigmod.twin_side(stance or {}), "lag": round(lag, 3), "share": round(share, 3)}


def rig_items(cid: str, shots: list[dict], hose: dict, table: dict, sc: float, ground: tuple[float, float],
              props: dict, cfg: dict | None = None) -> list[dict]:
    """What a rigged actor does with its limbs over a group, as items for rig.track: gestures (and the old arm
    actions) from `acting`, and `reach` actions. A reach goes to a spot on the actor's own body or to a free-standing
    library prop of the group; `props` is {instance or library id: (lib_props entry, prop asset)}. The prop's grip
    point is turned from frame pixels into the actor's drawing units, from where the actor stands at that moment
    (its entry in that shot, or the end of a walk that finished before the reach)."""
    names = set(rigmod.gesture_names()) | set(rigmod.LEGACY)
    fnames = set(rigmod.fidget_names())
    gx0, gy0 = ground
    items: list[dict] = []
    for shot in shots:
        for ch in shot.get("characters", []):
            if ch.get("id") != cid:
                continue
            for a in ch.get("acting") or []:
                if a.get("fidget") and action_name(a) in fnames and action_name(a) in table \
                        and isinstance(a.get("t"), (int, float)):
                    # a small idle move (decision 0042): its own times, no size, accent or twin
                    it = {"t": float(a["t"]), "pose": action_name(a), "hold": float(a.get("dur") or 0.8),
                          "in": fidgets.num(cfg, "fidget_in"), "out": fidgets.num(cfg, "fidget_out"), "ease": "inOut"}
                    g = rigmod.fidget_of(action_name(a))
                    if g and isinstance(g.get("cycle"), dict) and action_name(a) + rigmod.CYCLE in table:
                        it["cycle"] = {"pose": action_name(a) + rigmod.CYCLE, "period": float(g["cycle"]["period"])}
                    items.append(it)
                    continue
                if action_name(a) in names and isinstance(a.get("t"), (int, float)):
                    # its speed, size and accent (decision 0038); a repeating gesture goes back and forth as it holds
                    it = {"t": float(a["t"]), "pose": action_name(a), "hold": float(a.get("dur") or 0.8),
                          **acting.rig_move(a, cfg)}
                    if rigmod.symmetric(action_name(a)):
                        it["symmetric"] = True       # both arms alike: one trails (decision 0040)
                    period = rigmod.cycle_period(action_name(a))
                    if period and action_name(a) + rigmod.CYCLE in table:
                        it["cycle"] = {"pose": action_name(a) + rigmod.CYCLE,
                                       "period": round(period * acting.timing(acting.speed_of(a), cfg)["out"], 3)}
                    items.append(it)
            acts = [a for a in ch.get("actions") or [] if isinstance(a.get("t"), (int, float))]
            for a in acts:
                if action_name(a) != "reach":
                    continue
                hand, to = ("l" if a.get("hand") == "l" else "r"), a.get("to")
                if to in rigmod.spot_names():
                    pose = rigmod.spot_reach(to, hand, hose)
                elif to in props:
                    hp, pa = props[to]
                    px, py = float(ch.get("x", 0.5)), float(ch.get("y", 0.8))
                    for w in sorted(acts, key=lambda w: w["t"]):
                        if action_name(w) == "walk_to" and w["t"] + float(w.get("dur") or 0) <= a["t"] + 1e-6:
                            px, py = float(w.get("x", px)), float(w.get("y", py))
                    ax, ay = pa["anchors"]["grip"]
                    side = -1.0 if hp.get("facing") == "left" else 1.0
                    sx = hp["x"] * W + (ax - pa["ground"][0]) * hp["scale"] * side
                    sy = hp["y"] * H + (ay - pa["ground"][1]) * hp["scale"]
                    face = -1.0 if ch.get("facing") == "left" else 1.0
                    rest = table.get(ch.get("pose") or "standing") or {}
                    pose = rigmod.point_reach(gx0 + face * (sx - px * W) / sc - float(rest.get("body_x") or 0),
                                              gy0 + (sy - py * H) / sc - float(rest.get("body_y") or 0), hand)
                else:
                    continue
                items.append({"t": float(a["t"]), "pose": pose, "hold": float(a.get("dur") or 1.0),
                              **acting.rig_move(a, cfg, reach=True)})
    return items


SEAT_MIN_W = 400.0      # a free prop at least this wide (frame px) can be sat on: someone sitting on it stays in front
PROP_LINE_TOL = 0.03    # a free prop within this share of the frame height of someone's feet stands on their ground line


def prop_depth(hp: dict, spots: list[tuple], tol: float = PROP_LINE_TOL) -> tuple[float, int]:
    """A free prop's place in the draw order (y, kind; actors are kind 1): in front of everyone standing on its ground
    line (within `tol` of its y) who doesn't sit, kneel or lie on it, else where its y puts it (behind actors at equal
    y, as before). `spots`: (y, x, pose) of the group's actors where they start."""
    if hp.get("held_by"):
        return float(hp["y"]), 0
    py, px = float(hp["y"]), float(hp["x"])
    e = hp.get("entry") or {}
    vb = e.get("viewbox") or [100, 100]
    gx = float((e.get("ground") or [vb[0] / 2])[0])
    bx = (e.get("rig") or {}).get("bbox") or [0, 0, vb[0], vb[1]]
    sc = float(hp.get("scale") or 1.0)
    x0, x1 = px + (float(bx[0]) - gx) * sc / W, px + (float(bx[0]) + float(bx[2]) - gx) * sc / W
    seat = (x1 - x0) * W >= SEAT_MIN_W               # big enough to sit or lie on (a charpai, a scooter; not a laptop)
    front = [y for y, x, pose in spots
             if abs(y - py) <= tol and not (seat and pose in ("sitting", "kneeling", "lying") and x0 <= x <= x1)]
    if not front:
        return py, 0
    return max([py] + front), 2


def follow_moves(hp: dict, members: list[dict]) -> list[dict]:
    """A free prop that goes with someone (`follow`, reelgen/prop_staging.py: a prop too big to hold, stood beside its
    holder) moves as that person walks: one move per walk, by the walk's offset from where the person started."""
    cid = hp.get("follow")
    if not cid or hp.get("held_by"):
        return []
    x0 = y0 = None
    out = []
    for s in members:
        c = next((c for c in s.get("characters") or [] if c.get("id") == cid), None)
        if c is None:
            continue
        if x0 is None:
            x0, y0 = float(c.get("x", 0.5)), float(c.get("y", 0.8))
        for a in c.get("actions") or []:
            if (a.get("kind") or a.get("do")) == "walk_to" and a.get("x") is not None and a.get("y") is not None:
                out.append({"t": float(a["t"]), "dx": round((float(a["x"]) - x0) * 1080, 2),
                            "dy": round((float(a["y"]) - y0) * 1920, 2), "dur": float(a.get("dur") or 1.5),
                            "ease": "power1.inOut"})
    return sorted(out, key=lambda m: m["t"])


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
                        "motion": p.get("motion") or "fade", "facing": p.get("facing"), "view": p.get("view"),
                        "aim": p.get("aim"), "orbit_views": p.get("orbit_views") or [], "follow": p.get("follow")})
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


SET2_SHIFT = 150     # px: the second drawing of an orbit is lifted/dropped to keep the floor under the characters' feet

_SMEAR_DEFS = ('<svg id="whip-defs" width="0" height="0" style="position:absolute" aria-hidden="true" data-layout-ignore>'
               '<filter id="whip-smear" x="-30%" y="0%" width="160%" height="100%" color-interpolation-filters="sRGB">'
               '<feGaussianBlur id="whip-smear-blur" stdDeviation="0 0"/></filter></svg>')


def needs_shake(members: list[dict]) -> bool:
    """A group gets the shake wrapper when a shot has a handheld shake or a crash zoom (its landing kick)."""
    return any(float((m.get("camera") or {}).get("shake") or 0) > 0 or (m.get("camera") or {}).get("type") == "crash_zoom"
               for m in members)


def makes_gestures(members: list[dict], cid: str) -> bool:
    """Whether an actor does a rig gesture or a reach anywhere in a group (decision 0041: such a group keeps the rigged
    eye-level drawing, tilted, when the drawing from its height has no rig)."""
    names = set(rigmod.gesture_names())
    for m in members:
        for ch in m.get("characters") or []:
            if ch.get("id") == cid and (any(action_name(a) in names for a in ch.get("acting") or [])
                                        or any(action_name(a) == "reach" for a in (ch.get("actions") or []) + (ch.get("acting") or []))):
                return True
    return False


def walks_into_depth(members: list[dict], cid: str) -> bool:
    """Whether an actor has a walk_to with a `depth_scale` (staging: it grows or shrinks as it walks, decision 0041)."""
    return any(action_name(a) == "walk_to" and isinstance(a.get("depth_scale"), (int, float)) and not isinstance(a.get("depth_scale"), bool)
               for m in members for ch in m.get("characters") or [] if ch.get("id") == cid
               for a in (ch.get("actions") or []) + (ch.get("acting") or []))


def orbit_set2(members: list[dict], bsets: dict, host: dict) -> tuple[str, float] | None:
    """(svg path key, dy) of the second drawing of the place an orbit in this group ends on: the `to_angle` of the
    group's first orbit shot. dy lifts or drops it so its ground line meets the first angle's (clamped)."""
    o = next((m["orbit"] for m in members if m.get("orbit") and (m.get("camera") or {}).get("type") in orbit.TYPES), None)
    if not o or not o.get("to_angle"):
        return None
    angles = (bsets.get(host.get("setting")) or {}).get("angles") or {}
    second, first = angles.get(o["to_angle"]), angles.get(host.get("angle")) or {}
    if not second or not second.get("svg"):
        return None
    h = camera_height.height_of(host)
    try:
        # the ground lines of the drawings that will be shown (the height's own when it has one)
        dy = float((camera_height.set_entry(first, h) or first)["ground_y"]) - float((camera_height.set_entry(second, h) or second)["ground_y"])
    except (KeyError, TypeError, ValueError):
        dy = 0.0
    return o["to_angle"], round(max(-SET2_SHIFT, min(SET2_SHIFT, dy)), 1)


def assemble(job: Job, cfg: dict, plan: dict, bible: dict, creative: dict, out_dir: Path,
             shifts: dict[str, float] | None = None) -> Path:
    """`shifts` ({shot id: seconds}, a hook variant): those shots' code was written for the main video's timeline and
    the kit runs it shifted by that many seconds (REEL.shift). No shifts: the page is exactly the main's."""
    # fonts the render can't load come out of every stack (the page falls back past them anyway), here on the creative
    # layer and once more on the finished page, so the check never stops the clip for a name nobody sees
    creative = tidy_creative_fonts(_with_default_coords(creative))
    # a `hold` keeps the moves it catches in their pose until it ends (decision 0038); the page and the rigs see that
    plan = {**plan, "shots": acting.apply_holds(plan["shots"], ks.with_dial(cfg))}
    # idle characters fidget now and then (decision 0042): seeded, planned here like blinks, only while the rule is published
    from reelgen import scriptgen
    # (studio reels only, like smears: the old single-video pipeline's plans compose as before)
    if is_v2(plan, bible) and scriptgen.rule_on(scriptgen.strengths_of(cfg), "animation.fidgets"):
        plan = {**plan, "shots": fidgets.add(plan["shots"], plan.get("beats"),
                                             fidgets.cast_info(job.dir, bible), ks.with_dial(cfg))}
    # a drawing marked data-mirror="never" (letters, a logo) always shows as drawn, whatever way its shots face it
    plan = {**plan, "shots": never_flip.unmirror(plan["shots"], never_flip.never_mirrored(job.dir, bible))}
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
    for rel, data in texture_layer(styles.render_tokens(bible))[2].items():
        (out_dir / rel).write_bytes(data)

    style = bible.get("style", {})
    palette = {k: style.get(k, d) for k, d in (("ground", "#1e140d"), ("ink", "#f2e6d0"),
                                                 ("accent", "#7fa8b8"), ("shadow", "#0d0806"))}
    D = plan["duration"]
    envelope = job.read_json("envelope.json")
    v2 = is_v2(plan, bible)
    groups = shot_groups(plan, cfg)
    hosts = {s["id"]: g["host"]["id"] for g in groups for s in g["shots"][1:]}
    any_overlap = any(g["overlap"] for g in groups)

    bchars = {c["id"]: c for c in bible.get("characters", [])}
    bsets = {s["id"]: s for s in bible.get("settings", [])}
    # rubber-hose rigs (docs/rig.md): a character with a hose file is drawn by assets/kit/hose.js in the stances the
    # rig has (front view), so its gestures and reaches are pose keys instead of rigid arm turns
    hoses = {cid: h for cid, c in bchars.items()
             if v2 and c.get("hose") and (h := rigmod.load(job.path(rigmod.hose_file(c))))}
    # a turned view may carry its own rig (the side view: decision 0033), keyed "<character>/<view>"
    for cid, c in bchars.items():
        for vname, ventry in ((c.get("views") or {}).items() if v2 else ()):
            if vname != "front" and isinstance(ventry, dict) and rigmod.hose_file(ventry):
                if h := rigmod.load(job.path(rigmod.hose_file(ventry))):
                    hoses[f"{cid}/{vname}"] = h
    # a drawing from below or above may carry its own rig, keyed "<character>/<view>@<height>" (decision 0041); only while
    # the rule is on, and only a plan with a shot at such a height looks at the rulebook
    views_on = False
    if v2 and any(camera_height.height_of(s) != "eye" for s in plan["shots"]):
        from reelgen import scriptgen
        views_on = scriptgen.rule_on(scriptgen.strengths_of(cfg), camera_height.VIEWS_RULE)
    if views_on:
        for cid, c in bchars.items():
            for hname in camera_height.DRAWN:
                for vname, hentry in ((c.get("heights") or {}).get(hname) or {}).items():
                    if isinstance(hentry, dict) and rigmod.hose_file(hentry):
                        if h := rigmod.load(job.path(rigmod.hose_file(hentry))):
                            hoses[f"{cid}/{vname}@{hname}"] = h
    # every rigged character stands relaxed when it isn't acting, its weight on one leg (decision 0040); a side rig keeps
    # its drawn stance (it walks from it)
    stances = {cid: rigmod.stance_of(c) for cid, c in bchars.items()}
    rig_tables = {key: rigmod.poses_for(h, stance=stances.get(key.split("/")[0]), settings=cfg) for key, h in hoses.items()}
    svgs: dict = {}      # (character id, pose, view[, height]) -> svg text
    infos: dict = {}     # same key -> {"pivots", "hands", "vb": (w, h), "ground": (x, y)}

    def height_drawing(bc: dict | None, cid: str, pose: str, view: str, height: str, gestures: bool) -> dict | None:
        """The character's drawing of this view from a low or high camera, when the rule is on, one was drawn and it is
        the one to show: not when the eye-level drawing is rigged, this one is not, and the actor gestures or reaches
        (then the rigged drawing plays, tilted)."""
        if height == "eye" or not views_on or pose != "standing":
            return None
        # a drawing that landed after the plan was staged must not be shown on a staging made without it
        staged = plan.get("staged_heights")
        if staged is not None and f"{cid}/{view}@{height}" not in (staged.get("characters") or []):
            return None
        e = camera_height.char_entry(bc, view, height)
        if not e or not job.path(e["svg"]).exists():
            return None
        hk = f"{cid}/{view}@{height}"
        ok = hk in hoses and rigmod.fits(hoses[hk], job.path(e["svg"]).read_text(encoding="utf-8"))
        if (f"{cid}/{view}" if view != "front" else cid) in hoses and not ok and gestures:
            return None
        return {"e": e, "hk": hk, "rigged": ok and (view != "front" or "standing" in rigmod.stance_names(hoses[hk]))}

    def pose_asset(cid: str, pose: str, view: str = "front", height: str = "eye", gestures: bool = False) -> dict:
        bc = bchars.get(cid)
        hd = height_drawing(bc, cid, pose, view, height, gestures)
        # a turned view (three_quarter, side, back: reelgen/views.py) is its own standing drawing; front otherwise
        tq = ((bc or {}).get("views") or {}).get(view) if (view != "front" and pose == "standing") else None
        key = (cid, pose, view if tq else "front")
        rig_key = f"{cid}/{view}" if tq else cid
        # which rig plays this drawing is acting.rig_key's rule, the one the planner checks its gestures with; the
        # rig file must also have loaded
        rigged = rig_key in hoses and acting.rig_key(bc, pose, view if tq else "front") == rig_key
        if hd:                                    # drawn from that height: its own entry, rig and cache slot
            tq, key, rig_key, rigged = hd["e"], (cid, pose, view, height), hd["hk"], hd["rigged"]
        if key not in svgs:
            if tq:
                entry, vbz, grd = tq, tq.get("viewbox") or [600, 900], tq.get("ground") or [300, 880]
                p = job.path(tq["svg"])
                vb, ground = (float(vbz[0]), float(vbz[1])), (float(grd[0]), float(grd[1]))
            else:
                # a rigged stance is posed from the standing drawing's own parts, so that is the drawing to measure
                src = "standing" if rigged else pose
                entry = pose_entry(bc, src)
                if src != "standing" and not entry.get("svg"):
                    raise StageError(f"plan puts '{cid}' in pose '{pose}' but the bible has no such pose for it")
                rel = entry.get("svg") if src != "standing" else None
                p = job.path(rel or (bc or {}).get("svg") or f"characters/{cid}.svg")
                if not p.exists() and src == "standing":
                    p = job.path(f"characters/{cid}.svg")
                vb, ground = pose_geometry(bc, src)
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
            if tq and not hd and rigged and not acting.playable(
                    bc, rigmod.gesture_names()[0], pose, view, {rig_key: rigmod.fits(hoses[rig_key], svgs[key])}):
                rigged = False                       # the angle was redrawn after it was rigged: play the drawing
            infos[key] = {"pivots": piv, "hands": hands, "vb": vb, "ground": ground, "rig": rigged,
                          "rig_key": rig_key if rigged else None, "height_drawn": bool(hd)}
        return infos[key] | {"key": key}

    props_cache: dict = {}

    def prop_asset(pid: str, view: str | None = None) -> dict:
        """A library prop's drawing: its own, or the one of another side (`view`, decision 0034)."""
        key = (pid, view)
        if key not in props_cache:
            entry = (bible.get("props") or {})[pid]
            if view:
                entry = {k: v for k, v in entry.items() if k not in ("grip", "beam_origin", "beam", "flame")} \
                    | entry["views"][view]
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
            props_cache[key] = {"text": text, "marked": _with_markers(text, anchors), "vb": (float(vbz[0]), float(vbz[1])),
                                "ground": (float(ground[0]), float(ground[1])), "anchors": anchors, "pivots": ex["pivots"]}
        return props_cache[key]

    def free_asset(hp: dict) -> tuple[dict, bool]:
        """A free-standing prop's drawing for its placement (the side its view shows) and whether it is mirrored."""
        dv, mirror = prop_angles.pick((bible.get("props") or {}).get(hp["id"]), hp.get("view"), hp.get("facing"))
        return prop_asset(hp["id"], dv), mirror

    def held_asset(hp: dict, holder_view: str) -> tuple[dict, bool]:
        """A held prop in its holder's drawing: it turns with the holder (decision 0034)."""
        entry = (bible.get("props") or {}).get(hp["id"])
        if not prop_angles.turns(entry):
            return prop_asset(hp["id"]), False
        dv, mirror = prop_angles.pick(entry, *prop_angles.held_view(entry, holder_view))
        return prop_asset(hp["id"], dv), mirror

    def _orbit_variants(hp: dict, pa0: dict, mirror0: bool) -> dict:
        """A free prop under an orbit: {"drawings": [(asset, mirrored)] distinct drawings, the start one first, then in
        order of first use; "swaps": [{"t", "from", "to"}]}. Views that show the same drawing share one."""
        drawings = [(pa0, mirror0)]
        keys = [(id(pa0), mirror0)]
        swaps, cur = [], 0
        for ov in hp.get("orbit_views") or []:
            pa, mir = free_asset({"id": hp["id"], "view": ov["view"], "facing": ov.get("facing")})
            key = (id(pa), mir)
            if key not in keys:
                keys.append(key)
                drawings.append((pa, mir))
            j = keys.index(key)
            if j != cur:
                swaps.append({"t": float(ov["t"]), "from": cur, "to": j})
                cur = j
        return {"drawings": drawings, "swaps": swaps}

    pivots: dict = {}    # shot id -> character id -> part -> [x, y] in that shot's pose (variant 0 of the shot)
    for g in groups:                       # a group's height decides which drawing each of its shots shows
        for shot in g["shots"]:
            for ch in shot.get("characters", []):
                st = _norm_state(ch)
                pivots.setdefault(shot["id"], {})[ch["id"]] = pose_asset(
                    ch["id"], st[1], st[0], camera_height.height_of(g["host"]), makes_gestures(g["shots"], ch["id"]))["pivots"]

    settings = {s["id"]: s for s in creative.get("settings", [])}
    cshots = {s["id"]: s for s in creative.get("shots", [])}
    dark_chars = {c["id"] for c in bible.get("characters", []) if needs_rim(c, palette)}

    def angle_svg(shot: dict, ang: str | None = None) -> str | None:
        ang = ang or shot.get("angle")
        entry = ((bsets.get(shot.get("setting")) or {}).get("angles") or {}).get(ang) if ang else None
        if not entry:
            return None
        p = job.path(entry["svg"])
        if not p.exists():
            raise StageError(f"plan uses angle '{ang}' of '{shot.get('setting')}' but {p} does not exist")
        he = camera_height.set_entry(entry, camera_height.height_of(shot))     # the place seen from a low or high camera
        if he and job.path(he["svg"]).exists():
            p = job.path(he["svg"])
        return p.read_text(encoding="utf-8")

    reel_actors: dict = {}
    reel_props: dict = {}
    trans: dict = {}
    shot_html = []
    shakers: list[str] = []
    set2_groups: list[str] = []
    for gi, g in enumerate(groups):
        host, members = g["host"], g["shots"]
        hid = host["id"]
        gh = camera_height.height_of(host)
        cn = camera_height.numbers(cfg) if gh != "eye" else None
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
                a = pose_asset(cid, pose, view, gh, makes_gestures(members, cid))
                (vw, vh), (gx, gy) = a["vb"], a["ground"]
                vlist.append({"view": view, "pose": pose, "facing": facing, "a": a, "vw": vw, "vh": vh, "gx": gx, "gy": gy,
                              "prefix": f"{hid}-{cid}" if vi == 0 else f"{hid}-{cid}-v{vi}"})
            (vw0, vh0), (gx0, gy0) = (vlist[0]["vw"], vlist[0]["vh"]), (vlist[0]["gx"], vlist[0]["gy"])
            left, top = first.get("x", 0.5) * W - gx0 * sc, first.get("y", 0.8) * H - gy0 * sc
            rim = " rim" if cid in dark_chars else ""
            held = [p for p in props if p["held_by"] == cid]
            multi = len(vlist) > 1
            inner = []

            def tilted(v, markup):
                """From a low or high camera a figure without its own drawing from there leans about its feet."""
                if gh == "eye" or v["a"]["height_drawn"]:
                    return markup
                return (f'<div class="tilt" style="position:absolute;inset:0;transform-origin:{v["gx"] * sc:.1f}px {v["gy"] * sc:.1f}px;'
                        f'transform:{camera_height.tilt_css(gh, cn, sc)}">{markup}</div>')
            for vi, v in enumerate(vlist):
                flip = f' left" style="transform-origin:{v["gx"] * sc:.1f}px 50%' if v["facing"] == "left" else ""
                v["held"] = []
                if v["a"]["rig"]:
                    # the kit mounts the rig into #<prefix>-rigmount; a seated stance brings its own seat, drawn behind
                    hose = hoses[v["a"]["rig_key"]]
                    seat = ((hose.get("stances") or {}).get(v["pose"]) or {}).get("seat") or ""
                    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {v["vw"]:g} {v["vh"]:g}" width="100%" '
                           f'height="100%" overflow="visible"><g id="{v["prefix"]}-chair">{prefix_ids(seat, v["prefix"] + "-chair")}</g>'
                           f'<g id="{v["prefix"]}-rigmount"></g></svg>')
                    for hp in held:
                        # a held prop lives in the hand's own frame: wrist at 0,0, forearm pointing down, palm below it
                        (pa, mirror), ps = held_asset(hp, v["view"]), hp["scale"]
                        gp, palm = pa["anchors"]["grip"], float(hose["arms"][hp["hand"]]["palm"])
                        pre = f"{hid}-prop-{hp['inst']}" + (f"-v{vi}" if vi else "")
                        v["held"].append({"inst": hp["inst"], "hand": hp["hand"], "markup": f'<g id="{pre}"{_MIRROR if mirror else ""}>' + inline_svg(
                            pa["marked"], pre, x=f"{-gp[0] * ps:.2f}", y=f"{palm - gp[1] * ps:.2f}",
                            width=f"{pa['vb'][0] * ps:.2f}", height=f"{pa['vb'][1] * ps:.2f}", overflow="visible") + "</g>"})
                else:
                    svg = inline_svg(svgs[v["a"]["key"]], v["prefix"], width="100%", height="100%")
                for hp in ([] if v["a"]["rig"] else held):
                    arm = f"arm-{hp['hand']}"
                    hand = v["a"]["hands"].get(arm)
                    if not hand:
                        raise StageError(f"shot {hid}: {cid} ({v['pose']}, {v['view']}) has no palm point on {arm}, "
                                         f"so the held {hp['id']} can't be attached; add data-hand to that drawing")
                    pa, mirror = held_asset(hp, v["view"])
                    ps = hp["scale"]
                    gp = pa["anchors"]["grip"]
                    pre = f"{hid}-prop-{hp['inst']}" + (f"-v{vi}" if vi else "")
                    turn = f' transform="translate({2 * hand[0]:.2f} 0) scale(-1 1)"' if mirror else ""
                    frag = (f'<g id="{pre}"{turn}>' + inline_svg(
                        pa["marked"], pre, x=f"{hand[0] - gp[0] * ps:.2f}", y=f"{hand[1] - gp[1] * ps:.2f}",
                        width=f"{pa['vb'][0] * ps:.2f}", height=f"{pa['vb'][1] * ps:.2f}", overflow="visible") + "</g>")
                    svg, found = _insert_into_group(svg, f"{v['prefix']}-{arm}", frag)
                    if not found:
                        raise StageError(f"shot {hid}: {cid} drawing has no <g id={arm}> to hold {hp['id']}")
                if multi:
                    box = "" if vi == 0 else (
                        f' style="left:{(gx0 - v["gx"]) * sc:.1f}px;top:{(gy0 - v["gy"]) * sc:.1f}px;'
                        f'width:{v["vw"] * sc:.1f}px;height:{v["vh"] * sc:.1f}px;opacity:0"')
                    inner.append(f'<div id="{v["prefix"]}-var" class="var"{box}>{tilted(v, f"""<div class="flip{flip}">{svg}</div>""")}</div>')
                else:
                    inner.append(tilted(v, f'<div class="flip{flip}">{svg}</div>'))
            inner_html = "".join(inner)
            if walks_into_depth(members, cid):    # staging says this walker grows or shrinks as it walks (decision 0041)
                inner_html = (f'<div id="{hid}-{cid}-dz" style="position:absolute;inset:0;transform-origin:'
                              f'{gx0 * sc:.1f}px {gy0 * sc:.1f}px">{inner_html}</div>')
            entries.append((first.get("y", 0), 1, ci,
                f'<div id="{hid}-{cid}" class="actor{rim}" style="left:{left:.1f}px;top:{top:.1f}px;width:{vw0 * sc:.1f}px;height:{vh0 * sc:.1f}px">'
                f'{inner_html}</div>'))
            reel_actors[hid][cid] = {
                "start": [first.get("x", 0.5), first.get("y", 0.8)], "scale": sc, "appear": fshot["start"],
                "events": ap["events"],
                "variants": [{"id": v["prefix"], "view": v["view"], "pose": v["pose"], "facing": v["facing"],
                              "origin": f'{v["gx"] * sc:.1f}px {v["gy"] * sc:.1f}px', "pivots": v["a"]["pivots"]}
                             | ({"rig": True, "rig_key": v["a"]["rig_key"], "held": v["held"]} if v["a"]["rig"] else {})
                             for v in vlist]}
            if any(v["a"]["rig"] for v in vlist):
                # one pose track for the actor, played by each of its rigs (every rig's table has every gesture)
                rk = next(v["a"]["rig_key"] for v in vlist if v["a"]["rig"])
                free = [p for p in props if not p["held_by"]]
                reel_actors[hid][cid]["track"] = rigmod.track(g["start"], rig_items(
                    cid, members, hoses[rk], rig_tables[rk], sc, (gx0, gy0),
                    {p["inst"]: (p, free_asset(p)[0]) for p in free} | {p["id"]: (p, free_asset(p)[0]) for p in reversed(free)},
                    ks.with_dial(cfg)),
                    antic=ks.anticipation(cfg),      # every gesture winds up first (decision 0037)
                    twin=twin_of(stances.get(cid), cfg))   # a symmetric one is never a mirror image (decision 0040)
        # ground library props (held ones live inside their actor's arm group)
        reel_props[hid] = {}
        for pi, hp in enumerate(props):
            pa, mirror = free_asset(hp) if not hp["held_by"] else (prop_asset(hp["id"]), False)
            reel_props[hid][hp["inst"]] = {
                "id": hp["id"], "held_by": hp["held_by"], "hand": hp["hand"], "enter_t": hp["enter_t"],
                "motion": hp["motion"], "scale": hp["scale"], "anchors": sorted(pa["anchors"]), "pivots": pa["pivots"],
                "start": hp["shot"]["start"], "aim": hp.get("aim"), "end": hp["shot"]["end"],
                "beam": "beam" in pa["anchors"],
                "moves": [{"t": m["t"], "dx": round((m["x"] - hp["x"]) * 1080, 2), "dy": round((m["y"] - hp["y"]) * 1920, 2),
                           "dur": m["dur"]} for m in hp.get("moves", [])] + follow_moves(hp, members)}
            if hp["held_by"]:
                if hp["held_by"] not in aplan:
                    raise StageError(f"prop '{hp['inst']}' is held_by '{hp['held_by']}', who is not in shot {hid}")
                continue
            (vw, vh), (gx, gy) = pa["vb"], pa["ground"]
            ps = hp["scale"]
            pl, pt = hp["x"] * W - gx * ps, hp["y"] * H - gy * ps
            pre = f"{hid}-prop-{hp['inst']}"
            flip = f' left" style="transform-origin:{gx * ps:.1f}px 50%' if mirror else ""
            svg = inline_svg(pa["marked"], pre, width="100%", height="100%")
            ovs = _orbit_variants(hp, pa, mirror)           # the drawings a prop shows as the camera circles it
            ptilt = (lambda gx_, gy_, m: m) if gh == "eye" else (
                lambda gx_, gy_, m: f'<div class="tilt" style="position:absolute;inset:0;transform-origin:{gx_ * ps:.1f}px {gy_ * ps:.1f}px;'
                                    f'transform:{camera_height.tilt_css(gh, cn, 1.0)}">{m}</div>')
            inner = ptilt(gx, gy, f'<div class="flip{flip}">{svg}</div>')
            if len(ovs["drawings"]) > 1:
                parts = []
                for vi, (da, dmir) in enumerate(ovs["drawings"]):
                    (dw, dh), (dgx, dgy) = da["vb"], da["ground"]
                    dflip = f' left" style="transform-origin:{dgx * ps:.1f}px 50%' if dmir else ""
                    dsvg = svg if vi == 0 else inline_svg(da["marked"], f"{pre}-v{vi}", width="100%", height="100%")
                    box = "" if vi == 0 else (f' style="left:{(gx - dgx) * ps:.1f}px;top:{(gy - dgy) * ps:.1f}px;'
                                              f'width:{dw * ps:.1f}px;height:{dh * ps:.1f}px;opacity:0"')
                    parts.append(f'<div id="{pre}-ov{vi}" class="var"{box}>{ptilt(dgx, dgy, f"""<div class="flip{dflip}">{dsvg}</div>""")}</div>')
                inner = "".join(parts)
                reel_props[hid][hp["inst"]]["swaps"] = ovs["swaps"]
            entries.append((hp["y"], 0, pi,
                f'<div id="{pre}" class="prop" style="left:{pl:.1f}px;top:{pt:.1f}px;width:{vw * ps:.1f}px;height:{vh * ps:.1f}px">'
                f'{inner}</div>'))
        # a free prop on the same ground line as someone is drawn in front of them, unless they sit, kneel or lie on it
        tol = PROP_LINE_TOL
        spots = [(float(ap["first"].get("y", 0.8)), float(ap["first"].get("x", 0.5)), ap["first"].get("pose") or "standing")
                 for ap in aplan.values()]
        for k, e in enumerate(entries):
            if e[1] != 0:
                continue
            hp = props[e[2]]
            entries[k] = (*prop_depth(hp, spots, tol), e[2], e[3])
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
            second = orbit_set2(members, bsets, host)         # an orbit that ends on another drawing of the place
            fg_id = f' id="{hid}-fgset"' if second else ""      # the orbit fades this one out
            fg_set = f'<div{fg_id} class="fg-set">{inline_svg(fr, f"{hid}-fr", width="100%", height="100%")}</div>'
            if second:
                bg2, fr2 = split_set_layers(angle_svg(host, second[0]))
                lift = f"opacity:0;transform:translateY({second[1]:g}px)"
                set_html += (f'<div id="{hid}-set2" class="set set-{host["setting"]} set-angle" style="{lift}">'
                             f'{inline_svg(bg2, f"{hid}-bg2", width="100%", height="100%")}</div>')
                fg_set += (f'<div id="{hid}-fgset2" class="fg-set" style="{lift}">'
                           f'{inline_svg(fr2, f"{hid}-fr2", width="100%", height="100%")}</div>')
                set2_groups.append(hid)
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
        shake_in, shake_out = "", ""
        if needs_shake(members):            # the handheld layer and the crash zoom's kick live between -in and -cam
            shake_in, shake_out = f'<div id="{hid}-shake" class="cam-shake" style="position:absolute;inset:0">', "</div>"
            shakers.append(hid)
        # the layer fixed to the screen (k.toScreen): only for a group with a shot framed by its subject's size
        screen = (f'<div id="{hid}-screen" class="screen" style="position:absolute;inset:0;pointer-events:none"></div>'
                  if any(m.get("framed") for m in members) else "")
        shot_html.append(
            f'<div id="{hid}" class="shot clip" data-start="{host["start"]}" data-duration="{round(g["clip_end"] - host["start"], 3)}" '
            f'data-track-index="{1 + gi % 2 if any_overlap else 1}">'
            f'<div id="{hid}-in" class="shot-in">{shake_in}<div id="{hid}-cam" class="cam">{body}</div>{shake_out}'
            f'{screen}</div></div>')
        if g["in"]:
            trans[hid] = {"type": g["in"], "dur": g["dur"], "overlap": g["overlap"], "t": host["start"],
                          "from": groups[gi - 1]["host"]["id"]}

    tokens = styles.render_tokens(bible)
    css = ((CSS + (CAPTION_CARD_CSS if tokens["caption"] == "card" else "") + (MEME_HOOK_CSS if tokens.get("hook_style") == "meme" else "")).replace("__ROMAN__", Path(fonts["caption_roman"]).name).replace("__DEVA__", Path(fonts["caption_devanagari"]).name)
           .replace("__HAND__", Path(fonts.get("hand", fonts["caption_roman"])).name)
           .replace("__GROUND__", palette["ground"]).replace("__INK__", palette["ink"])
           .replace("__ACCENT__", palette["accent"]).replace("__ACCENT_RIM_STRONG__", _rgba(palette["accent"], .75)).replace("__ACCENT_RIM__", _rgba(palette["accent"], .45)).replace("__LABELY__", str(cfg.get("label_y", 300))).replace("__CARDY__", str(cfg.get("card_y", 210))).replace("__HUDY__", str(cfg.get("hud_y", 190))))
    css = _caption_css(css, cfg)
    css += texture_layer(tokens)[1]
    creative_css = "\n".join([s.get("css", "") for s in creative.get("settings", [])] + [creative.get("css", "")])
    for fid in hosts:
        creative_css = _expand_follower_css(creative_css, fid)

    reel = {"plan": plan, "mouths": mouth_tracks(plan, envelope),
            "blinks": {s["id"]: {c["id"]: blink_times(s["id"], c["id"], s["start"], s["end"], cfg) for c in s.get("characters", [])}
                       for s in plan["shots"]},
            "palette": palette, "pivots": pivots}
    kit_cfg = ks.with_dial(cfg)     # the motion grammar's amounts scaled by the look's cartoony dial (decision 0037)
    if ks.kit_overrides(kit_cfg):   # the rulebook's kit settings that differ from kit.js's own defaults
        reel["settings"] = ks.kit_overrides(kit_cfg)
    shift = {k: round(float(v), 3) for k, v in (shifts or {}).items() if abs(float(v)) > 1e-6}
    if shift:
        reel["shift"] = shift
    if v2:
        reel.update(hosts=hosts, trans=trans, actors=reel_actors, props=reel_props)
    # the kit decides by these flags, never by whether an element exists; a plan without the moves has none of them
    smear = any(t["type"] == "whip_pan" for t in trans.values()) or any(
        (s.get("camera") or {}).get("type") == "whip_pan" for s in plan["shots"])
    if smear:
        reel["smear"] = True
    # fast parts smear (decision 0042): the kit draws copies of a fast hand, arm or body, only while the rule is published
    if v2 and scriptgen.rule_on(scriptgen.strengths_of(cfg), "animation.smears"):
        reel["smears"] = True
    if shakers:
        reel["shakers"] = shakers
    if set2_groups:
        reel["set2"] = set2_groups
    used_rigs = {v["rig_key"] for acts in reel_actors.values() for a in acts.values() for v in a["variants"] if v.get("rig")}
    if used_rigs:
        shutil.copy(ROOT / "assets/kit/hose.js", out_dir / "assets/kit/hose.js")
        reel.update(rigs={c: hoses[c] for c in sorted(used_rigs)}, rig_poses={c: rig_tables[c] for c in sorted(used_rigs)})
    # every page names the rig gestures, rigs or not, so the kit always knows a gesture from an unknown action
    reel["gestures"] = rigmod.gesture_names() + rigmod.fidget_names()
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
    </div>{chr(10) + "    " + _SMEAR_DEFS if smear else ""}
    {_effects_html(tokens)}
    <div id="dip" data-layout-ignore></div>
    {flash}<div id="label">{html.escape(_label(plan))}</div>
    {_cards_html(plan, tokens.get("hook_style", "pill"))}
    {_hud_html(plan)}
    <div id="captions" class="clip" data-start="0" data-duration="{D}" data-track-index="{cap_track}" data-track-kind="captions">
      {_caption_html(plan)}
    </div>
    {_outro_html(plan)}
  </div>
  <script src="assets/kit/kit_motion.js"></script>{chr(10) + '  <script src="assets/kit/hose.js"></script>' if used_rigs else ""}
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
    (out_dir / "index.html").write_text(repair_fonts(page, "html"), encoding="utf-8")
    return out_dir
