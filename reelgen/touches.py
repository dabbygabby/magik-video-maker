"""Touches: small ready-made per-shot extras (a glow, fog, a number card, a hand-written note ...) that CODE renders from
a few parameters, in exactly the form the compose model writes them: a part `{props, fg, fx, js, css, notes}` that plays
on the kit (docs/compose-kit.md) and passes `composer.part_problems`.

A touch is a small dict in a staged plan shot's `touches` list; its times are seconds from the start of the shot:

    glow    on, color, size small|normal|big, mode steady|flicker|pulse|flare, t
    fog     where low|high|all, color, amount light|normal|heavy
    steam   on, t
    dust    what dust|sparks|glints, on (missing: across the frame), color
    flash   color, strength soft|normal|strong, t
    rings   on, color, count 1-4, style arcs|rings (arcs when `on` is a character), t
    shake   strength soft|normal|strong, t
    card    text, sub, tone neutral|bad|good, near, t, dur
    label   text, on, t, dur
    note    text, to, t
    word    text, on, style sound|stamp, t

`on` / `near` / `to` is a character id, a prop of the shot (its instance or library id) or `[x, y]` as fractions of the
frame. `color` is warm | cold | accent | danger | ink or a hex.

`normalize` validates and repairs without raising. `render` makes the part for one shot; `layout` says where the words
went. Mood touches (glow, steam, dust on a target, rings) sit in the world at their target, so the camera moves them with
the scene; fog, flash and shake cover the frame; words (card, label, note, word) go on the screen layer, are never
magnified by the camera, never sit on the caption band, the top 8 % or the bottom 15 % of the frame, or over a face.
Everything is deterministic (positions seeded from the shot id, timings from `k.rand()`). No I/O, no model calls."""
from __future__ import annotations

import hashlib
import html
import json
import math
import random
import re

from reelgen import staging

W, H = 1080.0, 1920.0
RULE = "storyboard.touches"          # the rulebook rule that switches touches on (config shot_touches: set)
MAX_PER_SHOT = 6
KINDS = ("glow", "fog", "steam", "dust", "flash", "rings", "shake", "card", "label", "note", "word")
WORD_KINDS = ("card", "label", "note", "word")
WORD_LIMIT = {"card": 3, "label": 3, "note": 3, "word": 1}
SUB_LIMIT = 3

# where words may not sit (frame px): the caption band, the platform's top 8 % and bottom 15 %
CAPTION_BAND = (1040.0, 1220.0)
TOP_BAND = 0.08 * H
BOTTOM_BAND = 0.85 * H
SIDE = 32.0                    # margin kept free at the left and right edge
GAP = 24.0                     # between a word and what it names

# colour names -> hex; accent / ink come from the story's style (bible `style`)
NAMED = {"warm": "#ffbe5a", "cold": "#9bb8dc", "danger": "#b3121f"}
DEFAULT_ACCENT = "#ffd23f"
DEFAULT_INK = "#f4efe6"
CARD_BG = "#f4ead8"
CARD_INK = "#1b130d"
TONE = {"neutral": CARD_INK, "bad": "#b3121f", "good": "#1a7f45"}
KIND_COLOR = {"glow": "warm", "fog": "cold", "dust": "ink", "flash": "warm", "rings": "accent", "word": "accent"}

ENUMS = {
    "glow": {"size": ("small", "normal", "big"), "mode": ("steady", "flicker", "pulse", "flare")},
    "fog": {"where": ("low", "high", "all"), "amount": ("light", "normal", "heavy")},
    "dust": {"what": ("dust", "sparks", "glints")},
    "flash": {"strength": ("soft", "normal", "strong")},
    "shake": {"strength": ("soft", "normal", "strong")},
    "card": {"tone": ("neutral", "bad", "good")},
    "word": {"style": ("sound", "stamp")},
}
ENUM_DEFAULT = {"size": "normal", "mode": "steady", "where": "low", "amount": "normal", "what": "dust",
                "strength": "normal", "tone": "neutral", "style": "sound"}
DEFAULT_T = {"glow": 0.0, "fog": 0.0, "steam": 0.0, "dust": 0.0, "flash": 0.3, "rings": 0.3, "shake": 0.3,
             "card": 0.4, "label": 0.4, "note": 0.4, "word": 0.4}
FREE_POINT = (0.5, 0.35)       # where a mood touch goes when the id it names is not in the shot
TARGET_KEYS = {"glow": ("on",), "steam": ("on",), "dust": ("on",), "rings": ("on",), "label": ("on",),
               "word": ("on",), "card": ("near",), "note": ("to",)}
NEEDS_TARGET = ("label", "steam")


# ------------------------------------------------------------------------------------------------ small helpers
def _n(x: float, d: int = 1) -> str:
    v = round(float(x), d)
    return str(int(v)) if v == int(v) else str(v)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(float(v)) else None


def _hex(value) -> str | None:
    """A '#rgb' or '#rrggbb' colour as lower-case '#rrggbb'; None for anything else."""
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", value.strip())
    if not m:
        return None
    h = m.group(1).lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h


def _rgb(hexcolor: str) -> tuple[int, int, int]:
    h = hexcolor.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgba(hexcolor: str, a: float) -> str:
    r, g, b = _rgb(hexcolor)
    return f"rgba({r},{g},{b},{_n(a, 3)})"


def _lum(hexcolor: str) -> float:
    r, g, b = _rgb(hexcolor)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def _style_color(name: str, style: dict | None) -> str:
    st = style or {}
    if name == "accent":
        return _hex(st.get("accent")) or DEFAULT_ACCENT
    if name == "ink":
        return _hex(st.get("ink")) or DEFAULT_INK
    return NAMED[name]


def resolve_color(value, style: dict | None, default_name: str = "warm") -> tuple[str, bool]:
    """(hex, repaired): a colour name or hex as '#rrggbb'; `repaired` when the value was given but not usable."""
    if isinstance(value, str):
        v = value.strip().lower()
        if v in NAMED or v in ("accent", "ink"):
            return _style_color(v, style), False
        h = _hex(v)
        if h:
            return h, False
    return _style_color(default_name, style), value is not None


def _rng(sid: str, i: int, salt: str = "") -> random.Random:
    return random.Random(int(hashlib.md5(f"{sid}:{i}:{salt}".encode()).hexdigest()[:12], 16))


def _safe(sid) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(sid))


def _deva(text: str) -> bool:
    return any("ऀ" <= c <= "ॿ" for c in text)


def _js(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _points(v) -> tuple[float, float] | None:
    """A point as fractions of the frame: [x, y], or the text "x, y" a short-form answer writes."""
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d*\.?\d+\s*,\s*-?\d*\.?\d+\s*", v):
        v = [float(x) for x in v.split(",")]
    if isinstance(v, (list, tuple)) and len(v) == 2:
        a, b = _num(v[0]), _num(v[1])
        if a is not None and b is not None:
            return _clamp(a, 0.0, 1.0), _clamp(b, 0.0, 1.0)
    return None


def _shot_dur(shot: dict) -> float:
    a, b = _num(shot.get("start")), _num(shot.get("end"))
    return max(0.1, b - a) if a is not None and b is not None else 3.0


def _shot_ids(shot: dict) -> set[str]:
    ids = {str(c.get("id")) for c in shot.get("characters") or [] if c.get("id")}
    for p in shot.get("props") or []:
        for key in ("inst", "id"):
            if p.get(key):
                ids.add(str(p[key]))
    return ids


# ------------------------------------------------------------------------------------------------ normalize
def _words(text, limit: int) -> str:
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    text = re.sub(r"[\x00-\x1f]+", " ", text)
    return " ".join(text.split()[:limit])


def normalize(touches, shot: dict, style: dict | None = None, limit: int | None = None,
              words: int | None = None) -> tuple[list[dict], list[str]]:
    """The clean touches of a shot and plain-words notes of what was changed. Never raises: unknown kinds are dropped,
    unknown ids are dropped or turned into a free place, texts are cut to their word limits, times are clamped into the
    shot, colours are resolved to hex and at most `limit` (the rule's touches_per_shot; never more than MAX_PER_SHOT)
    are kept. `words` (the rule's touch_words_per_shot; None: no limit) is how many word touches (WORD_KINDS) a shot
    keeps: 0 drops them all. Empty values (a short-form answer writes "" for what it leaves out) count as missing."""
    notes: list[str] = []
    if not isinstance(touches, (list, tuple)):
        return [], notes
    shot = shot or {}
    dur = _shot_dur(shot)
    ids = _shot_ids(shot)
    out: list[dict] = []
    for raw in touches:
        if not isinstance(raw, dict):
            notes.append("dropped a touch that was not a dictionary")
            continue
        raw = {k: v for k, v in raw.items() if v is not None and v != "" and v != []}
        kind = str(raw.get("kind", "")).strip().lower()
        if kind not in KINDS:
            notes.append(f"dropped a touch of unknown kind '{raw.get('kind')}'")
            continue
        c: dict = {"kind": kind}
        for key, allowed in ENUMS.get(kind, {}).items():
            val = str(raw.get(key)).strip().lower() if raw.get(key) is not None else ""
            if val in allowed:
                c[key] = val
            else:
                c[key] = ENUM_DEFAULT[key]
                if raw.get(key) is not None:
                    notes.append(f"{kind}: '{raw.get(key)}' is not a {key}; used {c[key]}")
        t = _num(raw.get("t"))
        if t is None:
            t = DEFAULT_T[kind]
            if raw.get("t") is not None:
                notes.append(f"{kind}: t was not a number; used {t}")
        lim = max(0.0, dur - 0.1)
        if t < 0 or t > lim:
            notes.append(f"{kind}: t {_n(t, 2)} moved into the shot ({_n(_clamp(t, 0, lim), 2)})")
        c["t"] = round(_clamp(t, 0.0, lim), 3)
        if kind in ("card", "label"):
            d = _num(raw.get("dur"))
            if d is not None and d > 0:
                c["dur"] = round(_clamp(d, 0.4, max(0.4, dur - c["t"])), 3)
            elif raw.get("dur") is not None:
                notes.append(f"{kind}: dur was not usable; it stays to the end of the shot")
        if kind in KIND_COLOR:
            c["color"], bad = resolve_color(raw.get("color"), style, KIND_COLOR[kind])
            if bad:
                notes.append(f"{kind}: '{raw.get('color')}' is not a colour; used {KIND_COLOR[kind]}")
        if kind == "rings":
            n = _num(raw.get("count"))
            count = 2 if n is None else int(round(n))
            if n is not None and not 1 <= count <= 4:
                notes.append(f"rings: count {count} moved into 1-4")
            c["count"] = int(_clamp(count, 1, 4))
        if kind in WORD_KINDS:
            full = str(raw.get("text") or "")
            txt = _words(full, WORD_LIMIT[kind])
            if not txt:
                notes.append(f"{kind}: dropped, it has no text")
                continue
            if len(full.split()) > WORD_LIMIT[kind]:
                notes.append(f"{kind}: text cut to {WORD_LIMIT[kind]} word{'s' if WORD_LIMIT[kind] > 1 else ''} ('{txt}')")
            c["text"] = txt
        if kind == "card":
            sub = _words(raw.get("sub"), SUB_LIMIT)
            if sub:
                c["sub"] = sub
        dropped = False
        for key in TARGET_KEYS.get(kind, ()):
            v = raw.get(key)
            if v is None or v == "" or v == []:
                if kind in NEEDS_TARGET:
                    notes.append(f"{kind}: dropped, it names nothing")
                    dropped = True
                continue
            pt = _points(v)
            if pt:
                c[key] = [round(pt[0], 4), round(pt[1], 4)]
            elif isinstance(v, str) and v in ids:
                c[key] = v
            elif kind in NEEDS_TARGET:
                notes.append(f"{kind}: dropped, '{v}' is not in the shot")
                dropped = True
            elif kind in ("glow", "rings", "word"):
                c[key] = [FREE_POINT[0], FREE_POINT[1]]
                notes.append(f"{kind}: '{v}' is not in the shot; put it in a free place")
            else:
                notes.append(f"{kind}: '{v}' is not in the shot; it takes a free place")
        if kind == "rings":
            want = str(raw.get("style")).strip().lower() if raw.get("style") is not None else ""
            on = c.get("on")
            chars = {str(x.get("id")) for x in shot.get("characters") or []}
            default = "arcs" if isinstance(on, str) and on in chars else "rings"
            if want not in ("arcs", "rings"):
                if raw.get("style") is not None:
                    notes.append(f"rings: '{raw.get('style')}' is not a style; used {default}")
                want = default
            c["style"] = want
        if not dropped:
            out.append(c)
    if words is not None:
        keep = max(0, int(words))
        said = [c for c in out if c["kind"] in WORD_KINDS]
        if len(said) > keep:
            gone = said[keep:]
            notes.append(f"dropped {len(gone)} word touch{'es' if len(gone) > 1 else ''} "
                         f"({', '.join(c['kind'] for c in gone)}): "
                         + ("words are off" if keep == 0 else f"at most {keep} a shot"))
            out = [c for c in out if not any(c is g for g in gone)]
    cap = MAX_PER_SHOT if not limit else int(_clamp(int(limit), 1, MAX_PER_SHOT))
    if len(out) > cap:
        notes.append(f"kept the first {cap} touches of {len(out)}")
        out = out[:cap]
    return out, notes


def _target_of(c: dict):
    for k in TARGET_KEYS.get(c["kind"], ()):
        if c.get(k) is not None:
            return c[k]
    return None


# ------------------------------------------------------------------------------------------------ geometry
def _cam(shot: dict, t: float) -> tuple:
    try:
        return staging.cam_at(shot, t)
    except Exception:       # a shot with no usable camera: the frame as it is
        return (1.0, W / 2, H / 2, 0.0, 0.0)


def _stage_pt(x: float, y: float, cam: tuple) -> tuple[float, float]:
    """A screen point's place in stage space (before the camera)."""
    s, ox, oy, tx, ty = cam
    s = s or 1.0
    return ox + (x - ox - tx) / s, oy + (y - oy - ty) / s


def _centre(b) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _overlap(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _grow(b, p: float):
    return [b[0] - p, b[1] - p, b[2] + p, b[3] + p]


def _head_of(a: dict) -> list[float]:
    """The box that stands for an actor's head: its head box, or its face box when the head box is half the frame high
    or more (a hood or a cloth measured with the body)."""
    h = a.get("head")
    if h and (h[3] - h[1]) <= 0.5 * H:
        return h
    return a.get("face") or h


def _plan_boxes(shot: dict, cam: tuple) -> tuple[dict, dict]:
    """Where the plan puts each character and prop, on screen: ({cid: {head, face, body}}, {key: box}). A rough stand-in
    for plan_check.frames when the caller has none (a standing figure 880 units tall at `scale` px)."""
    actors, props = {}, {}
    for c in shot.get("characters") or []:
        cid = c.get("id")
        if not cid:
            continue
        X, Y = float(c.get("x", 0.5) or 0.5) * W, float(c.get("y", 0.8) or 0.8) * H
        sc = float(c.get("scale", 1.0) or 1.0)
        body = [X - 300 * sc, Y - 880 * sc, X + 300 * sc, Y]
        head = [X - 120 * sc, Y - 880 * sc, X + 120 * sc, Y - 880 * sc + 260 * sc]
        face = [X - 95 * sc, Y - 880 * sc + 40 * sc, X + 95 * sc, Y - 880 * sc + 250 * sc]
        actors[cid] = {"head": staging.on_screen(head, cam), "face": staging.on_screen(face, cam),
                       "body": staging.on_screen(body, cam)}
    for p in shot.get("props") or []:
        key = p.get("inst") or p.get("id")
        if not key:
            continue
        sc = float(p.get("scale", 1.0) or 1.0)
        holder = actors.get(p.get("held_by")) if p.get("held_by") not in (None, "", "none") else None
        if holder:
            b = holder["body"]
            w, h = b[2] - b[0], b[3] - b[1]
            props[key] = [b[0] + 0.35 * w, b[1] + 0.62 * h, b[0] + 0.85 * w, b[1] + 0.8 * h]
        else:
            X, Y = float(p.get("x", 0.5) or 0.5) * W, float(p.get("y", 0.8) or 0.8) * H
            props[key] = staging.on_screen([X - 120 * sc, Y - 240 * sc, X + 120 * sc, Y], cam)
    return actors, props


class _Geo:
    """What a shot shows at its sample times (from `plan_check.frames`, filled in from the plan where it is silent)."""

    def __init__(self, shot: dict, frame: dict | None):
        self.shot = shot
        a, b = float(shot.get("start", 0.0) or 0.0), float(shot.get("end", 0.0) or 0.0)
        if b <= a:
            b = a + _shot_dur(shot)
        self.start, self.end = a, b
        self.inst: dict[str, str] = {}        # any id of a prop -> its instance key
        for p in shot.get("props") or []:
            key = p.get("inst") or p.get("id")
            for nm in (p.get("inst"), p.get("id")):
                if nm:
                    self.inst.setdefault(str(nm), key)
        self.chars = {str(c.get("id")) for c in shot.get("characters") or []}
        samples = (frame or {}).get("samples") or []
        times = [float(s["t"]) for s in samples] or [a + 0.05 * (b - a), (a + b) / 2, b - 0.05 * (b - a)]
        by_t = {round(float(s["t"]), 3): s for s in samples}
        self.samples = []
        for t in times:
            cam = _cam(shot, t)
            pa, pp = _plan_boxes(shot, cam)
            s = by_t.get(round(t, 3)) or {}
            self.samples.append({"t": t, "cam": cam, "actors": {**pa, **(s.get("actors") or {})},
                                 "props": {**{k: {"box": v} for k, v in pp.items()}, **(s.get("props") or {})}})

    def window(self, t0: float, t1: float) -> list[dict]:
        a, b = self.start + t0, self.start + t1
        inside = [s for s in self.samples if a - 0.05 <= s["t"] <= b + 0.05]
        return inside or [min(self.samples, key=lambda s: abs(s["t"] - (a + b) / 2))]

    def nearest(self, t: float) -> dict:
        return min(self.samples, key=lambda s: abs(s["t"] - (self.start + t)))

    def keepouts(self, samples: list[dict]) -> list[list[float]]:
        """Every actor's head box, grown by HEAD_PAD, at every sample: where no word may sit."""
        out = []
        for s in samples:
            for a in s["actors"].values():
                h = a.get("head")
                big = bool(h) and (h[3] - h[1]) > 0.5 * H
                if h and not big:
                    out.append(_grow(h, HEAD_PAD))
                if a.get("face"):
                    out.append(_grow(a["face"], HEAD_PAD * (3 if big else 1)))
        return out

    def bodies(self, samples: list[dict]) -> list[list[float]]:
        return [a["body"] for s in samples for a in s["actors"].values() if a.get("body")]

    def target(self, ref) -> dict | None:
        """What an id or point names: {"kind": point | char | prop, "id", "inst", "pt"}; None when it is not in the shot."""
        pt = _points(ref)
        if pt is not None:
            return {"kind": "point", "id": None, "inst": None, "pt": (pt[0] * W, pt[1] * H)}
        if isinstance(ref, str) and ref in self.chars:
            return {"kind": "char", "id": ref, "inst": None, "pt": None}
        if isinstance(ref, str) and ref in self.inst:
            return {"kind": "prop", "id": ref, "inst": self.inst[ref], "pt": None}
        return None

    def boxes(self, tg: dict, s: dict) -> dict | None:
        """{"box", "head", "face"} of a target on screen in one sample (None when it is not there)."""
        if tg["kind"] == "point":
            x, y = tg["pt"]
            return {"box": [x - 8, y - 8, x + 8, y + 8], "head": None, "face": None}
        if tg["kind"] == "char":
            a = s["actors"].get(tg["id"])
            if not a:
                return None
            return {"box": a.get("body") or a["head"], "head": _head_of(a), "face": a.get("face")}
        p = s["props"].get(tg["inst"])
        return {"box": p["box"], "head": None, "face": None} if p else None

    def _mood(self, tg: dict, s: dict):
        bx = self.boxes(tg, s)
        if not bx:
            return None
        ref = (bx["head"] or bx["box"]) if tg["kind"] == "char" else bx["box"]
        cx, cy = _centre(ref)
        x, y = _stage_pt(cx, cy, s["cam"])
        size = 200.0 if tg["kind"] == "point" else max(ref[2] - ref[0], ref[3] - ref[1]) / (s["cam"][0] or 1.0)
        return s["t"], x, y, size

    def track(self, tg: dict, t0: float, t1: float) -> list[tuple[float, float, float, float]]:
        """[(absolute t, stage x, stage y, stage size)] of a target's mood centre (the head of a character, the box
        of a prop, the point itself) over a window, one per sample, the camera taken out."""
        samples = [self.nearest(t0)] if tg["kind"] == "point" else self.window(t0, t1)
        out = [m for m in (self._mood(tg, s) for s in samples) if m]
        if not out:               # not there in the window: the nearest sample that has it
            for s in sorted(self.samples, key=lambda s: abs(s["t"] - (self.start + t0))):
                m = self._mood(tg, s)
                if m:
                    out.append(m)
                    break
        if not out:
            x, y = _stage_pt(FREE_POINT[0] * W, FREE_POINT[1] * H, self.nearest(t0)["cam"])
            out.append((self.start + t0, x, y, 200.0))
        return out

    def visible(self, t: float) -> list[float]:
        """The stage rectangle the screen shows around time t (the camera taken out)."""
        cam = self.nearest(t)["cam"]
        x0, y0 = _stage_pt(0, 0, cam)
        x1, y1 = _stage_pt(W, H, cam)
        return [x0, y0, x1, y1]


# ------------------------------------------------------------------------------------------------ words: size and place
# sizes (px) measured on the model's own cards, stickers and notes
CARD_NUM = (72.0, 64.0, 56.0)    # number: up to 5 characters, up to 8, longer
CARD_MIN_W = 360.0               # the model's cards are about this wide at least
CARD_SUB = 30.0                  # the small line above the number
LABEL_FS = 52.0
NOTE_FS = 72.0
WORD_FS = 120.0                  # a sound word (Devanagari a little larger)
STAMP_FS = 96.0
HEAD_PAD = 24.0                  # a head's box grows by this before a word may touch it
LOW_START = 1240.0               # the free band under the captions: y 1240 to 1600 (the chest of a close-up)
BIG_HEAD = 0.22 * H                # a head taller than this (a close-up) sends words to the band under the captions
ORDER = {"card": ("below", "right", "left", "above"), "label": ("above", "right", "left", "below"),
         "note": ("right", "left", "above", "below"), "word": ("right", "left", "above", "below")}


def _tw(text: str, fs: float, k: float = 0.64, spacing: float = 0.0) -> float:
    """A generous width estimate of a line of text in px (bold display fonts run wide)."""
    return len(text) * (fs * k + spacing)


def _card_fs(text: str) -> float:
    n = len(text)
    return CARD_NUM[0] if n <= 5 else CARD_NUM[1] if n <= 8 else CARD_NUM[2]


def _size_of(c: dict) -> tuple[float, float]:
    k, t = c["kind"], c.get("text", "")
    if k == "card":
        fs = _card_fs(t)
        sub = c.get("sub", "")
        w = max(_tw(t, fs, 0.66), _tw(sub, CARD_SUB, 0.7, 4) if sub else 0) + 72
        w = max(w, CARD_MIN_W)
        return w, 32 + fs * 1.05 + (CARD_SUB * 1.1 + 6 if sub else 0)
    if k == "label":
        return _tw(t, LABEL_FS, 0.66, 2) + 64, LABEL_FS * 1.1 + 34
    if k == "note":
        return _tw(t, NOTE_FS, 0.5) + 24, NOTE_FS * 1.1
    if c.get("style") == "stamp":
        return _tw(t, STAMP_FS, 0.7) + 72, STAMP_FS * 1.1 + 28
    fs = WORD_FS + (6 if _deva(t) else 0)
    return _tw(t, fs, 0.5 if _deva(t) else 0.58) + 30, fs * 1.2


def _allowed(b) -> bool:
    if b[0] < SIDE or b[2] > W - SIDE:
        return False
    return any(b[1] >= lo and b[3] <= hi for lo, hi in ((TOP_BAND, CAPTION_BAND[0]), (CAPTION_BAND[1], BOTTOM_BAND)))


def _fit_y(top: float, h: float) -> float:
    """The top that puts a box of height h nearest `top` inside one of the allowed bands."""
    best, bd = None, 1e9
    for lo, hi in ((TOP_BAND, CAPTION_BAND[0]), (CAPTION_BAND[1], BOTTOM_BAND)):
        if hi - lo < h:
            continue
        v = _clamp(top, lo, hi - h)
        if abs(v - top) < bd:
            best, bd = v, abs(v - top)
    return best if best is not None else top


def _candidates(w: float, h: float, tb, order: tuple[str, ...], big: bool) -> list[tuple[str, list[float]]]:
    """Places beside or under a target's head or box (screen px), in the order they are tried. A big head (a
    close-up) tries the band under the captions first."""
    cx, cy = _centre(tb)
    sides = (("under",) + tuple(s for s in order if s != "below")) if big else order + ("under",)
    out = []
    for side in sides:
        if side == "right":
            l, t = tb[2] + GAP, cy - h / 2
        elif side == "left":
            l, t = tb[0] - GAP - w, cy - h / 2
        elif side == "above":
            l, t = cx - w / 2, tb[1] - GAP - h
        elif side == "under":
            l, t = cx - w / 2, LOW_START
        else:                                         # below: under the head, then out of the caption band
            l, t = cx - w / 2, tb[3] + GAP
            if t + h > CAPTION_BAND[0] and t < CAPTION_BAND[1]:
                t = LOW_START
        l = _clamp(l, SIDE, W - SIDE - w)
        if side in ("right", "left"):
            t = _fit_y(t, h)
        out.append((side, [l, t, l + w, t + h]))
    return out


def _free_spots(w: float, h: float) -> list[tuple[str, list[float]]]:
    out = []
    for name, x, y in (("top right", W - SIDE - w, 250), ("top left", SIDE, 250), ("middle right", W - SIDE - w, 700),
                       ("middle left", SIDE, 700), ("low right", W - SIDE - w, LOW_START), ("low left", SIDE, LOW_START)):
        y = _fit_y(y, h)
        out.append((name, [x, y, x + w, y + h]))
    return out


def _cost(b, heads, taken, bodies=()) -> tuple[float, float]:
    """(overlap with the keep-out boxes, overlap with earlier words and, lightly, bodies); zero for the first means the
    place is clear of every head."""
    f = sum(_overlap(b, x) for x in heads)
    o = sum(_overlap(b, x) for x in taken) * 10 + sum(_overlap(b, x) for x in bodies) * 0.02
    return f, o


def _place(w: float, h: float, tb, heads, taken, bodies, order=("right", "left", "above", "below"),
           big: bool = False) -> tuple[str, list[float]]:
    """The first free place beside or under the target `tb` (None: a free place), else the best on a grid of the allowed
    frame. A place is free when inside the allowed bands and touching no head's keep-out box or earlier word."""
    cands = _candidates(w, h, tb, order, big) if tb is not None else _free_spots(w, h)
    for side, b in cands:
        if not _allowed(b):
            continue
        f, _ = _cost(b, heads, taken)
        if f == 0 and sum(_overlap(b, x) for x in taken) == 0:
            return side, b
    ref = _centre(tb) if tb is not None else (W / 2, 500.0)
    best = None
    for lo, hi in ((TOP_BAND, CAPTION_BAND[0]), (CAPTION_BAND[1], BOTTOM_BAND)):
        y = lo if lo < CAPTION_BAND[0] else LOW_START
        while y + h <= hi + 1e-6:
            x = SIDE
            while x + w <= W - SIDE + 1e-6:
                b = [x, y, x + w, y + h]
                f, o = _cost(b, heads, taken, bodies)
                c = _centre(b)
                ow = sum(_overlap(b, x) for x in taken)
                key = (f > 0, f, ow > 0, math.hypot(c[0] - ref[0], c[1] - ref[1]) + (o - ow * 10) * 0.004)
                if best is None or key < best[0]:
                    best = (key, b)
                x += 36
            y += 36
    if best is None:               # a word wider than the frame: keep it in the upper band
        y = _fit_y(250, h)
        return "crowded", [SIDE, y, SIDE + w, y + h]
    return ("crowded" if best[0][0] else "free"), best[1]


def _words_layout(clean: list[dict], geo: _Geo) -> dict[int, dict]:
    """{touch index: {"box", "side", "target", "target_box"}} for every word touch, in frame px, in order (a later
    word keeps clear of the earlier ones). `target_box` is the head of a character, else the box of a prop."""
    out: dict[int, dict] = {}
    taken: list = []
    total = geo.end - geo.start
    for i, c in enumerate(clean):
        if c["kind"] not in WORD_KINDS:
            continue
        w, h = _size_of(c)
        t0 = c["t"]
        t1 = t0 + c["dur"] if c.get("dur") else min(total, t0 + 4.0)
        win = geo.window(t0, t1)
        heads, bodies = geo.keepouts(win), geo.bodies(win)
        ref = _target_of(c)
        tg = geo.target(ref) if ref is not None else None
        tb = tgbox = None
        big = False
        if tg is not None:
            bx = geo.boxes(tg, geo.nearest(t0)) or next((b for s in win if (b := geo.boxes(tg, s))), None)
            if bx:
                tb = tgbox = bx["head"] if (tg["kind"] == "char" and bx.get("head")) else bx["box"]
                big = tg["kind"] == "char" and (tb[3] - tb[1]) > BIG_HEAD
        side, box = _place(w, h, tb, heads, taken, bodies, ORDER[c["kind"]], big)
        taken.append(_grow(box, 8))
        out[i] = {"box": [round(v, 1) for v in box], "side": side, "target": ref, "target_box": tgbox}
    return out


def layout(shot: dict, frame: dict | None, style: dict | None = None) -> list[dict]:
    """Where `render` puts each word touch of the shot: [{"touch": {...}, "box": [l, t, r, b], "side": ...}] in frame
    px. `side` is right, left, above or below the target, a named free corner, "free" (found by search) or "crowded"
    (nothing was clear of the faces; this is where it overlaps least)."""
    clean, _ = normalize(shot.get("touches"), shot, style)
    placed = _words_layout(clean, _Geo(shot, frame))
    return [{"touch": clean[i], "box": p["box"], "side": p["side"]} for i, p in sorted(placed.items())]


# ------------------------------------------------------------------------------------------------ the builders
EDGE = "-3px -3px 0 #120a06,3px -3px 0 #120a06,-3px 3px 0 #120a06,3px 3px 0 #120a06,0 5px 12px rgba(0,0,0,.7)"      # a dark edge round bright words so they read on any background
class _Part:
    def __init__(self, sid: str):
        self.sid = sid
        self.fx: list[str] = []
        self.css: list[str] = []
        self.js: list[str] = []

    def rule(self, sel: str, body: str) -> None:
        self.css.append(f"#{self.sid} {sel}{{{body}}}")


def _follow_js(var: str, pts: list[tuple[float, float, float, float]], threshold: float = 40.0) -> str:
    """Tweens that carry a wrapper along a target's path (positions relative to its first point); empty when the
    target stays put."""
    if len(pts) < 2:
        return ""
    x0, y0 = pts[0][1], pts[0][2]
    if max(math.hypot(p[1] - x0, p[2] - y0) for p in pts) < threshold:
        return ""
    lines = []
    for a, b in zip(pts, pts[1:]):
        if b[0] - a[0] < 0.05:
            continue
        lines.append(f"  tl.fromTo({var}, {{x: {_n(a[1] - x0)}, y: {_n(a[2] - y0)}}}, {{x: {_n(b[1] - x0)}, "
                     f"y: {_n(b[2] - y0)}, duration: {_n(b[0] - a[0], 3)}, ease: \"none\", immediateRender: false}}, "
                     f"{_n(a[0], 3)});")
    return "\n".join(lines)


def _b_glow(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-g{i}"
    tg = geo.target(c.get("on")) or geo.target(list(FREE_POINT))
    t0 = c["t"]
    pts = geo.track(tg, t0, geo.end - geo.start)
    cx, cy, size = pts[0][1], pts[0][2], pts[0][3]
    d = _clamp(size * {"small": 2.2, "normal": 3.4, "big": 5.0}[c["size"]], 260.0, 1200.0)
    col = c["color"]
    p.fx.append(f'<div class="{cls}-at"><div class="{cls}"></div></div>')
    p.rule(f".{cls}-at", f"position:absolute;left:{_n(cx)}px;top:{_n(cy)}px;width:0;height:0;pointer-events:none")
    p.rule(f".{cls}", f"position:absolute;left:{_n(-d / 2)}px;top:{_n(-d / 2)}px;width:{_n(d)}px;height:{_n(d)}px;"
           f"border-radius:50%;background:radial-gradient(circle,{_rgba(col, .55)} 0%,{_rgba(col, .18)} 45%,"
           f"{_rgba(col, 0)} 70%);mix-blend-mode:screen;opacity:0;pointer-events:none")
    m = c["mode"]
    s = f"S + {_n(t0, 3)}"
    if m == "steady":
        body = (f'  tl.fromTo(g, {{opacity: 0}}, {{opacity: 0.75, duration: 0.9, ease: "sine.out"}}, {s});\n'
                f'  tl.fromTo(g, {{opacity: 0.75}}, {{opacity: 0.6, duration: Math.max(0.5, E - ({s}) - 0.95), '
                f'ease: "sine.inOut", immediateRender: false}}, {s} + 0.9);')
    elif m == "flicker":
        body = (f'  tl.fromTo(g, {{opacity: 0}}, {{opacity: 0.7, duration: 0.5, ease: "sine.out"}}, {s});\n'
                f'  var t = {s} + 0.55, prev = 0.7;\n'
                '  while (t < E - 0.2) {\n'
                '    var d = 0.1 + k.rand() * 0.18, o = 0.45 + k.rand() * 0.4;\n'
                '    tl.fromTo(g, {opacity: prev}, {opacity: o, duration: d, ease: "sine.inOut", immediateRender: false}, t);\n'
                '    prev = o; t += d;\n'
                '  }')
    elif m == "pulse":
        body = (f'  var cyc = 0.55, reps = Math.max(1, Math.floor((E - ({s}) - 0.55) / cyc) - 1);\n'
                f'  tl.fromTo(g, {{opacity: 0}}, {{opacity: 0.7, duration: 0.5, ease: "sine.out"}}, {s});\n'
                f'  tl.fromTo(g, {{opacity: 0.7}}, {{opacity: 0.38, duration: cyc, ease: "sine.inOut", yoyo: true, '
                f'repeat: reps, immediateRender: false}}, {s} + 0.5);\n'
                f'  tl.fromTo(g, {{scale: 0.96, transformOrigin: "50% 50%"}}, {{scale: 1.06, transformOrigin: "50% 50%", '
                f'duration: cyc, ease: "sine.inOut", yoyo: true, repeat: reps, immediateRender: false}}, {s} + 0.5);')
    else:   # flare: peaks at t
        pk = max(t0, 0.12)
        sp = f"S + {_n(pk, 3)}"
        lead = ""
        if pk - 0.12 > 0.6:
            lead = ('  tl.fromTo(g, {opacity: 0, scale: 0.9, transformOrigin: "50% 50%"}, {opacity: 0.22, scale: 1, '
                    'transformOrigin: "50% 50%", duration: 0.4, ease: "sine.out"}, S);\n')
            first = (f'  tl.fromTo(g, {{opacity: 0.22, scale: 1, transformOrigin: "50% 50%"}}, {{opacity: 1, scale: 1.25, '
                     f'transformOrigin: "50% 50%", duration: 0.12, ease: "expo.out", immediateRender: false}}, {sp} - 0.12);\n')
        else:
            first = (f'  tl.fromTo(g, {{opacity: 0, scale: 0.9, transformOrigin: "50% 50%"}}, {{opacity: 1, scale: 1.25, '
                     f'transformOrigin: "50% 50%", duration: 0.12, ease: "expo.out"}}, {sp} - 0.12);\n')
        body = (lead + first +
                f'  tl.to(g, {{opacity: 0.4, scale: 1.05, duration: 0.7, ease: "sine.inOut"}}, {sp});\n'
                f'  tl.to(g, {{opacity: 0.28, duration: Math.max(0.3, E - ({sp}) - 0.75), ease: "sine.inOut"}}, {sp} + 0.7);')
    follow = _follow_js("at", pts)
    p.js.append(f'(function () {{\n  var g = k.el(".{cls}");\n' + (f'  var at = k.el(".{cls}-at");\n' if follow else "")
                + body + ("\n" + follow if follow else "") + "\n})();")
    on = c.get("on")
    return f"{m} glow" + (f" on {on}" if isinstance(on, str) else "")


def _b_fog(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-f{i}"
    cam = geo.nearest((geo.end - geo.start) / 2)["cam"]
    x0, _ = _stage_pt(0, 0, cam)
    x1, _ = _stage_pt(W, 0, cam)
    scale = cam[0] or 1.0
    # screen bands the banks sit in (clear of the caption band's busiest part), taken into stage space
    bands = {"low": [(1280, 280), (1440, 330)], "high": [(230, 240), (470, 280)],
             "all": [(230, 240), (700, 300), (1280, 280), (1440, 330)]}[c["where"]]
    peak = {"light": 0.12, "normal": 0.2, "heavy": 0.34}[c["amount"]]
    col = c["color"]
    width, left = (x1 - x0) * 1.3, x0 - (x1 - x0) * 0.15
    sgn = 1 if _rng(geo.shot.get("id", "s"), i, "fog").random() < 0.5 else -1
    tt = _n(c["t"], 3)
    for ys, hs in bands:
        p.fx.append(f'<div class="{cls}" style="left:{_n(left)}px;top:{_n(_stage_pt(0, ys, cam)[1])}px;'
                    f'width:{_n(width)}px;height:{_n(hs / scale)}px"></div>')
    p.rule(f".{cls}", f"position:absolute;border-radius:50%;pointer-events:none;opacity:0;"
           f"background:radial-gradient(ellipse at center,{_rgba(col, .55)} 0%,{_rgba(col, 0)} 70%)")
    p.js.append(f'(function () {{\n  k.all(".{cls}").forEach(function (b, n) {{\n'
                f'    var sgn = (n % 2 === 0 ? 1 : -1) * {sgn};\n'
                f'    tl.fromTo(b, {{opacity: 0}}, {{opacity: {_n(peak, 3)} * (0.8 + 0.4 * k.rand()), duration: 1.2, '
                f'ease: "sine.out"}}, S + {tt});\n'
                f'    tl.fromTo(b, {{x: -60 * sgn}}, {{x: 50 * sgn, duration: Math.max(0.5, E - S - {tt} - 0.05), '
                f'ease: "sine.inOut"}}, S + {tt});\n  }});\n}})();')
    return f"{c['amount']} fog {c['where']}"


def _b_steam(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-st{i}"
    tg = geo.target(c.get("on")) or geo.target(list(FREE_POINT))
    pts = geo.track(tg, c["t"], geo.end - geo.start)
    x, y = pts[0][1], pts[0][2]
    if tg["kind"] != "point":               # rise off the top of the head or of the thing
        y -= pts[0][3] * (0.55 if tg["kind"] == "char" else 0.5)
    inst = tg.get("inst")
    paths = ("M60 240 C40 200 85 170 62 130 C42 95 80 70 66 30", "M90 240 C110 205 72 175 95 135 C115 100 82 72 98 35",
             "M76 240 C62 210 96 185 78 150 C62 120 92 95 80 60")
    wisps = "".join(f'<g class="{cls}-w {cls}-w{n + 1}"><path class="{cls}-e" d="{d}"/><path class="{cls}-c" d="{d}"/></g>'
                    for n, d in enumerate(paths))
    p.fx.append(f'<svg class="{cls}" width="160" height="260" viewBox="0 0 160 260">{wisps}</svg>')
    p.rule(f".{cls}", "position:absolute;left:0;top:0;overflow:visible;pointer-events:none")
    p.rule(f".{cls}-w", "opacity:0")
    p.rule(f".{cls}-e", "fill:none;stroke:#7a5230;stroke-opacity:0.55;stroke-width:13;stroke-linecap:round")
    p.rule(f".{cls}-c", "fill:none;stroke:#fff6e8;stroke-width:7;stroke-linecap:round")
    tt = _n(c["t"], 3)
    anchor = (f'  var a = null;\n  try {{ a = k.anchor({_js(inst)}, "grip", S + {tt}); }} catch (e) {{ a = null; }}\n'
              if inst else "  var a = null;\n")
    p.js.append("(function () {\n" + anchor + f"  if (!a) a = {{x: {_n(x)}, y: {_n(y)}}};\n"
                f'  tl.set(k.el(".{cls}"), {{x: a.x - 80, y: a.y - 270}}, S);\n'
                f'  var cycle = 1.1;\n  [".{cls}-w1", ".{cls}-w2", ".{cls}-w3"].forEach(function (sel, n) {{\n'
                f'    var s = S + {tt} + 0.1 + n * 0.35;\n    var rep = Math.max(0, Math.floor((E - 0.05 - s) / cycle) - 1);\n'
                '    tl.fromTo(k.el(sel), {opacity: 0, y: 40}, {keyframes: [{opacity: 0.8, y: 10, duration: cycle * 0.4, '
                'ease: "sine.out"}, {opacity: 0, y: -40, duration: cycle * 0.6, ease: "sine.in"}], repeat: rep}, s);\n'
                "  });\n})();")
    return f"steam on {c['on'] if isinstance(c.get('on'), str) else 'a spot'}"


def _b_dust(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-d{i}"
    what, col = c["what"], c["color"]
    rng = _rng(geo.shot.get("id", "s"), i, "dust")
    n = {"dust": 18, "sparks": 12, "glints": 9}[what]
    ref = c.get("on")
    tg = geo.target(ref) if ref is not None else None
    if tg is not None:
        cx, cy, size = geo.track(tg, c["t"], geo.end - geo.start)[0][1:]
        rx = ry = _clamp(size * 0.9, 170, 420)
    else:
        v = geo.visible((geo.end - geo.start) / 2)
        cx, cy = (v[0] + v[2]) / 2, (v[1] + v[3]) / 2
        rx, ry = (v[2] - v[0]) * 0.42, (v[3] - v[1]) * 0.36
    marks = [(cx + (rng.random() * 2 - 1) * rx, cy + (rng.random() * 2 - 1) * ry, 3.0 + rng.random() * 3.5)
             for _ in range(n)]
    t0 = f"S + {_n(c['t'], 3)}"
    if what == "dust":
        circles = "".join(f'<circle class="{cls}-m" cx="{_n(x)}" cy="{_n(y)}" r="{_n(r)}"/>' for x, y, r in marks)
        p.fx.append(f'<svg class="{cls}" viewBox="0 0 1080 1920" width="1080" height="1920">{circles}</svg>')
        p.rule(f".{cls}", "position:absolute;left:0;top:0;pointer-events:none;overflow:visible")
        p.rule(f".{cls}-m", f"fill:{col};opacity:0")
        cyc, dxs, dy0, dy1, peak = 3.4, 120, 60, 120, "0.8"
    elif what == "sparks":
        for x, y, r in marks:
            p.fx.append(f'<i class="{cls}-m" style="left:{_n(x - 6)}px;top:{_n(y - 6)}px"></i>')
        p.rule(f".{cls}-m", f"position:absolute;width:12px;height:12px;border-radius:50%;background:{col};"
               f"box-shadow:0 0 16px 5px {_rgba(col, .75)},0 0 3px 1px #fff3c8;mix-blend-mode:screen;opacity:0;"
               "pointer-events:none")
        cyc, dxs, dy0, dy1, peak = 1.7, 90, 130, 110, "1"
    else:
        for x, y, r in marks:
            sz = 46 + r * 7
            p.fx.append(f'<svg class="{cls}-m" style="left:{_n(x - sz / 2)}px;top:{_n(y - sz / 2)}px" width="{_n(sz)}" '
                        f'height="{_n(sz)}" viewBox="-20 -20 40 40"><path d="M0 -18 L4 -4 L18 0 L4 4 L0 18 L-4 4 L-18 0 L-4 -4 Z"/></svg>')
        p.rule(f".{cls}-m", f"position:absolute;opacity:0;pointer-events:none;mix-blend-mode:screen;overflow:visible;"
               f"filter:drop-shadow(0 0 10px {_rgba(col, .95)})")
        p.rule(f".{cls}-m path", f"fill:{col}")
        cyc = 0.9
    if what == "glints":
        p.js.append(f'(function () {{\n  var cyc = {_n(cyc, 2)};\n  k.all(".{cls}-m").forEach(function (m, n) {{\n'
                    f'    var t0 = {t0} + n * 0.23 + k.rand() * 0.4;\n'
                    '    var rep = Math.max(0, Math.floor((E - 0.05 - t0) / (cyc + 0.5)) - 1);\n'
                    '    tl.fromTo(m, {opacity: 0, scale: 0.2, rotation: -20, transformOrigin: "50% 50%"}, {keyframes: '
                    '[{opacity: 1, scale: 1, rotation: 0, duration: cyc * 0.35, ease: "power2.out"}, {opacity: 0, scale: 0.3, '
                    'rotation: 25, duration: cyc * 0.65, ease: "sine.in"}], repeat: rep, repeatDelay: 0.5}, t0);\n  });\n})();')
    else:
        p.js.append(f'(function () {{\n  var cyc = {_n(cyc, 2)};\n  k.all(".{cls}-m").forEach(function (m, n) {{\n'
                    f'    var t0 = {t0} + n * 0.16 + k.rand() * 0.3;\n'
                    f'    var dx = (k.rand() - 0.4) * {dxs}, dy = -{dy0} - k.rand() * {dy1};\n'
                    '    var rep = Math.max(0, Math.floor((E - 0.05 - t0) / cyc) - 1);\n'
                    f'    tl.fromTo(m, {{x: 0, y: 0, opacity: 0}}, {{keyframes: [{{opacity: {peak}, x: dx * 0.4, y: dy * 0.4, '
                    'duration: cyc * 0.3, ease: "sine.out"}, {opacity: 0, x: dx, y: dy, duration: cyc * 0.7, '
                    'ease: "sine.in"}], repeat: rep}, t0);\n  });\n})();')
    return what + (f" on {ref}" if isinstance(ref, str) else "")


def _b_flash(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-fl{i}"
    col = c["color"]
    peak = {"soft": 0.14, "normal": 0.28, "strong": 0.5}[c["strength"]]
    p.fx.append(f'<div class="{cls}"></div>')
    p.rule(f".{cls}", f"position:absolute;left:-540px;top:-960px;width:2160px;height:3840px;background:{col};opacity:0;"
           f"mix-blend-mode:{'screen' if _lum(col) > 0.45 else 'normal'};pointer-events:none")
    p.js.append(f'(function () {{\n  var f = k.el(".{cls}"), s = S + {_n(c["t"], 3)};\n'
                f'  tl.fromTo(f, {{opacity: 0}}, {{opacity: {_n(peak, 2)}, duration: 0.06, ease: "none"}}, s);\n'
                f'  tl.to(f, {{opacity: 0, duration: 0.5, ease: "power2.out"}}, s + 0.06);\n}})();')
    return f"{c['strength']} flash"


def _b_rings(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    cls = f"{p.sid}-r{i}"
    tg = geo.target(c.get("on")) or geo.target(list(FREE_POINT))
    cx, cy, size = geo.track(tg, c["t"], c["t"] + 0.3 * c["count"] + 0.8)[0][1:]
    col, n = c["color"], c["count"]
    tt = _n(c["t"], 3)
    if c["style"] == "arcs":
        # short bold sound arcs fanning out beside the head, on the side with more room
        right = cx < W / 2
        sgn = 1 if right else -1
        px, py = cx + sgn * size * 0.5, cy - size * 0.1
        ang = math.radians(40)
        paths = []
        for k_ in range(n):
            r = _clamp(size * 0.16, 42, 90) + _clamp(size * 0.13, 36, 70) * k_
            x1, y1 = px + sgn * r * math.cos(ang), py - r * math.sin(ang)
            x2, y2 = px + sgn * r * math.cos(ang), py + r * math.sin(ang)
            paths.append(f'<path class="{cls}-arc" d="M{_n(x1)} {_n(y1)} A{r} {r} 0 0 {1 if right else 0} {_n(x2)} {_n(y2)}"/>')
        p.fx.append(f'<svg class="{cls}" viewBox="0 0 1080 1920" width="1080" height="1920">{"".join(paths)}</svg>')
        p.rule(f".{cls}", "position:absolute;left:0;top:0;pointer-events:none;overflow:visible")
        p.rule(f".{cls}-arc", f"fill:none;stroke:{col};stroke-width:7;stroke-linecap:round;opacity:0")
        p.js.append(f'(function () {{\n  var s = S + {tt};\n  k.all(".{cls}-arc").forEach(function (a, n) {{\n'
                    f'    tl.fromTo(a, {{opacity: 0, x: {-sgn * 8}}}, {{keyframes: [{{opacity: 1, x: 0, duration: 0.12, '
                    f'ease: "power2.out"}}, {{opacity: 0, x: {sgn * 14}, duration: 0.55, ease: "sine.in"}}]}}, s + n * 0.18);\n'
                    f'  }});\n}})();')
        return f"{n} sound arc{'s' if n > 1 else ''}"
    r0, r1 = _clamp(size * 0.35, 50, 160), _clamp(size * 1.1, 160, 420)
    circles = "".join(f'<circle class="{cls}-ring" cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r0)}" fill="none" stroke="{col}" '
                      f'stroke-width="{5 if k_ < n - 1 else 7}" opacity="0"/>' for k_ in range(n))
    p.fx.append(f'<svg class="{cls}" viewBox="0 0 1080 1920" width="1080" height="1920">{circles}</svg>')
    p.rule(f".{cls}", "position:absolute;left:0;top:0;mix-blend-mode:screen;pointer-events:none;overflow:visible")
    p.js.append(f'(function () {{\n  var s = S + {tt};\n  k.all(".{cls}-ring").forEach(function (r, n) {{\n'
                f'    tl.fromTo(r, {{attr: {{r: {_n(r0)}}}, opacity: 0.85}}, {{attr: {{r: {_n(r1)}}}, opacity: 0, duration: 0.7, '
                f'ease: "sine.out", immediateRender: false}}, s + n * 0.3);\n  }});\n}})();')
    return f"{n} ring{'s' if n > 1 else ''}"


def _b_shake(p: _Part, c: dict, i: int, geo: _Geo) -> str:
    amp = {"soft": 6, "normal": 12, "strong": 20}[c["strength"]]
    p.js.append(f"k.m.shake(S + {_n(c['t'], 3)}, {{amp: {amp}, dur: 0.3}});")
    return f"{c['strength']} jolt"


def _tail(c: dict, geo: _Geo, cls: str, s: str, lines: list[str], amp: float, per: float, lead: float, out_dist: int) -> None:
    """The hold and the exit of a card or label: a slow sway while it stays, a drop out when it has a `dur`."""
    total = geo.end - geo.start
    end = f"S + {_n(c['t'] + c['dur'], 3)}" if c.get("dur") else "E"
    if (c.get("dur") or total - c["t"]) > 1.6:
        lines.append(f'k.m.sway(".{cls}", {s} + {lead}, {end}, {{amp: {amp}, per: {per}, origin: "50% 0%"}});')
    if c.get("dur") and c["t"] + c["dur"] < total - 0.3:
        lines.append(f'k.m.out(".{cls}", {end}, {{to: "bottom", dist: {out_dist}, dur: 0.35, blur: 5}});')


def _b_card(p: _Part, c: dict, i: int, geo: _Geo, pl: dict, style) -> str:
    cls = f"{p.sid}-c{i}"
    l, t, r, b = pl["box"]
    text, sub, tone = c["text"], c.get("sub", ""), TONE[c["tone"]]
    fs = _card_fs(text)
    stack = '"ReelDeva","ReelHead",sans-serif' if _deva(text) else '"ReelHead",sans-serif'
    sstack = '"ReelDeva","ReelCaption",sans-serif' if _deva(sub) else '"ReelCaption",sans-serif'
    p.fx.append(f'<div class="{cls}">' + (f'<span class="{cls}-sub">{html.escape(sub)}</span>' if sub else "")
                + f'<span class="{cls}-num">{html.escape(text)}</span></div>')
    p.rule(f".{cls}", f"position:absolute;left:{_n(l)}px;top:{_n(t)}px;width:{_n(r - l)}px;height:{_n(b - t)}px;"
           f"box-sizing:border-box;padding:16px 24px;background:{CARD_BG};border-radius:22px;display:flex;"
           f"flex-direction:column;align-items:center;justify-content:center;gap:6px;opacity:0;color:{CARD_INK};white-space:nowrap")
    if sub:
        p.rule(f".{cls}-sub", f"font-family:{sstack};font-size:{_n(CARD_SUB)}px;font-weight:800;letter-spacing:4px;color:{tone};"
               "line-height:1.1")
    p.rule(f".{cls}-num", f"font-family:{stack};font-size:{_n(fs)}px;line-height:1.05;color:{tone};"
           f"font-variant-numeric:tabular-nums")
    s = f"S + {_n(c['t'], 3)}"
    lines = [f'k.toScreen(".{cls}");', f'k.m.sticker(".{cls}");',
             f'k.m.fly(".{cls}", {s}, {{from: "bottom", dist: 60, dur: 0.6, blur: 6}});']
    m = re.fullmatch(r"([^\d\s]{0,3})(\d+(?:\.\d+)?)([^\d\s]{0,3})", text)
    if m:
        dec = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
        lines.append(f'k.m.count(".{cls}-num", 0, {m.group(2)}, {s} + 0.3, 0.7, {{prefix: {_js(m.group(1))}, '
                     f'suffix: {_js(m.group(3))}, decimals: {dec}, steps: 10}});')
    _tail(c, geo, cls, s, lines, 1.2, 1.8, 0.9, 50)
    p.js.append("\n".join(lines))
    near = c.get("near")
    return f"card '{(sub + ' ' if sub else '') + text}' {pl['side']}" + (f" of {near}" if isinstance(near, str) else "")


def _b_label(p: _Part, c: dict, i: int, geo: _Geo, pl: dict, style) -> str:
    cls = f"{p.sid}-lb{i}"
    l, t, r, b = pl["box"]
    text = c["text"]
    stack = '"ReelDeva","ReelCaption",sans-serif' if _deva(text) else '"ReelCaption",sans-serif'
    p.fx.append(f'<div class="{cls}">{html.escape(text)}</div>')
    p.rule(f".{cls}", f"position:absolute;left:{_n(l)}px;top:{_n(t)}px;width:{_n(r - l)}px;height:{_n(b - t)}px;"
           f"box-sizing:border-box;display:flex;align-items:center;justify-content:center;background:{CARD_BG};"
           f"border-radius:16px;border-bottom:6px solid {_style_color('accent', style)};font-family:{stack};"
           f"font-size:{_n(LABEL_FS)}px;letter-spacing:2px;line-height:1.1;color:{CARD_INK};white-space:nowrap;opacity:0")
    s = f"S + {_n(c['t'], 3)}"
    lines = [f'k.toScreen(".{cls}");', f'k.m.sticker(".{cls}");', f'k.m.pop(".{cls}", {s}, {{rot: -3, dur: 0.45}});']
    _tail(c, geo, cls, s, lines, 1.5, 1.6, 0.7, 40)
    p.js.append("\n".join(lines))
    return f"label '{text}' {pl['side']} of {c.get('on')}"


def _arrow(note_box, target_box) -> tuple[str, str]:
    """(shaft path, head path) of a hand-drawn arrow from a note to the edge of its target (frame px)."""
    nb = note_box
    ncx, ncy = _centre(nb)
    tcx, tcy = _centre(target_box)
    if abs(tcx - ncx) * (nb[3] - nb[1]) > abs(tcy - ncy) * (nb[2] - nb[0]):
        sx, sy = (nb[2] + 10, ncy) if tcx > ncx else (nb[0] - 10, ncy)
    else:
        sx, sy = (ncx, nb[3] + 10) if tcy > ncy else (ncx, nb[1] - 10)
    dx, dy = sx - tcx, sy - tcy
    hw, hh = max(1.0, (target_box[2] - target_box[0]) / 2), max(1.0, (target_box[3] - target_box[1]) / 2)
    f = 1.0 / max(abs(dx) / hw, abs(dy) / hh, 1e-6)          # where the line from the target's centre leaves its box
    ex, ey = tcx + dx * f, tcy + dy * f
    ln = math.hypot(sx - ex, sy - ey) or 1.0
    back = min(16.0, ln * 0.3)
    ex, ey = ex + (sx - ex) / ln * back, ey + (sy - ey) / ln * back
    ln = math.hypot(sx - ex, sy - ey) or 1.0
    mx, my = (sx + ex) / 2, (sy + ey) / 2
    qx, qy = mx - (ey - sy) / ln * 0.24 * ln, my + (ex - sx) / ln * 0.24 * ln
    ang = math.atan2(ey - qy, ex - qx)
    a1, a2 = ang + math.pi - 0.45, ang + math.pi + 0.45
    return (f"M{_n(sx)} {_n(sy)} Q{_n(qx)} {_n(qy)} {_n(ex)} {_n(ey)}",
            f"M{_n(ex + 34 * math.cos(a1))} {_n(ey + 34 * math.sin(a1))} L{_n(ex)} {_n(ey)} "
            f"L{_n(ex + 34 * math.cos(a2))} {_n(ey + 34 * math.sin(a2))}")


def _b_note(p: _Part, c: dict, i: int, geo: _Geo, pl: dict, style) -> str:
    cls = f"{p.sid}-n{i}"
    l, t, r, b = pl["box"]
    text = c["text"]
    ink = _style_color("ink", style)
    stack = '"ReelDeva","ReelHand",sans-serif' if _deva(text) else '"ReelHand",sans-serif'
    parts = [f'<div class="{cls} hand">{html.escape(text)}</div>']
    tb = pl.get("target_box")
    if tb is not None:
        shaft, head = _arrow(pl["box"], tb)
        parts.append(f'<svg class="{cls}-arrow" viewBox="0 0 1080 1920" width="1080" height="1920"><path d="{shaft}"/>'
                     f'<path d="{head}"/></svg>')
        p.rule(f".{cls}-arrow", "position:absolute;left:0;top:0;pointer-events:none;overflow:visible;opacity:0.95;"
               "filter:drop-shadow(0 3px 4px rgba(0,0,0,.65))")
        p.rule(f".{cls}-arrow path", f"fill:none;stroke:{ink};stroke-width:6;stroke-linecap:round;stroke-linejoin:round")
    p.fx.append("".join(parts))
    p.rule(f".{cls}", f"position:absolute;left:{_n(l)}px;top:{_n(t)}px;width:{_n(r - l)}px;height:{_n(b - t)}px;"
           f"display:flex;align-items:center;justify-content:center;font-family:{stack};font-size:{_n(NOTE_FS)}px;line-height:1;"
           f"color:{ink};opacity:0;letter-spacing:1px;white-space:nowrap;font-weight:700;"
           "text-shadow:-2px -2px 0 #120a06,2px -2px 0 #120a06,-2px 2px 0 #120a06,2px 2px 0 #120a06,0 3px 10px rgba(0,0,0,.7)")
    s = f"S + {_n(c['t'], 3)}"
    lines = [f'k.toScreen(".{cls}");']
    if tb is not None:
        lines += [f'k.toScreen(".{cls}-arrow");', f'k.m.drawOn(".{cls}-arrow", {s}, {{dur: 0.8}});',
                  f'k.m.fly(".{cls}", {s} + 0.3, {{from: "bottom", dist: 30, dur: 0.9, blur: 4}});']
    else:
        lines.append(f'k.m.fly(".{cls}", {s}, {{from: "bottom", dist: 30, dur: 0.9, blur: 4}});')
    p.js.append("\n".join(lines))
    return f"note '{text}'" + (f" pointing at {c['to']}" if isinstance(c.get("to"), str) else "")


def _b_word(p: _Part, c: dict, i: int, geo: _Geo, pl: dict, style) -> str:
    cls = f"{p.sid}-w{i}"
    l, t, r, b = pl["box"]
    text, deva, col = c["text"], _deva(c["text"]), c["color"]
    s = f"S + {_n(c['t'], 3)}"
    p.fx.append(f'<div class="{cls}">{html.escape(text)}</div>')
    base = (f"position:absolute;left:{_n(l)}px;top:{_n(t)}px;width:{_n(r - l)}px;height:{_n(b - t)}px;display:flex;"
            "align-items:center;justify-content:center;white-space:nowrap;opacity:0;")
    if c["style"] == "stamp":
        stack = '"ReelDeva","ReelHead",sans-serif' if deva else '"ReelHead",sans-serif'
        p.rule(f".{cls}", base + f"box-sizing:border-box;font-family:{stack};font-size:{_n(STAMP_FS)}px;line-height:1.1;color:{col};"
               f"border:7px solid {col};border-radius:10px;background:{_rgba('#020305', .45)};"
               "text-shadow:0 4px 0 #020305")
        lines = [f'k.toScreen(".{cls}");',
                 f'tl.fromTo(k.el(".{cls}"), {{opacity: 0, scale: 1.8, rotation: -6, transformOrigin: "50% 50%"}}, '
                 f'{{opacity: 1, scale: 1, rotation: -6, transformOrigin: "50% 50%", duration: 0.28, ease: "power4.out"}}, {s});',
                 f"k.m.shake({s} + 0.06, {{amp: 12}});"]
    else:
        stack = '"ReelDeva","ReelHand",sans-serif' if deva else '"ReelHand",sans-serif'
        p.rule(f".{cls}", base + f"font-family:{stack};font-size:{_n(WORD_FS + (6 if deva else 0))}px;line-height:1.2;color:{col};font-weight:800;"
               f"text-shadow:{EDGE},0 0 22px {_rgba(col, .7)}")
        lines = [f'k.toScreen(".{cls}");', f'k.m.pop(".{cls}", {s}, {{from: 0.4, rot: -6, dur: 0.3}});']
        if geo.end - geo.start - c["t"] > 2.0:
            lines.append(f'k.m.out(".{cls}", {s} + 1.5, {{to: "top", dist: 80, dur: 0.6, blur: 6}});')
    p.js.append("\n".join(lines))
    return f"{c['style']} word '{text}'"


# ------------------------------------------------------------------------------------------------ the part
_MOOD = {"glow": _b_glow, "fog": _b_fog, "steam": _b_steam, "dust": _b_dust, "flash": _b_flash, "rings": _b_rings,
         "shake": _b_shake}
_WORDS = {"card": _b_card, "label": _b_label, "note": _b_note, "word": _b_word}


def render(shot: dict, frame: dict | None, style: dict | None = None, fps: int = 30) -> dict:
    """The creative part `{props, fg, fx, js, css, notes}` for one staged shot carrying `touches`; `plain_part("shot")`
    when it carries none. `frame` is this shot's entry from `plan_check.frames` (None: the plan's own positions)."""
    from reelgen.stages.s6_compose import plain_part
    shot = shot or {}
    clean, repairs = normalize(shot.get("touches"), shot, style)
    if not clean:
        return plain_part("shot")
    geo = _Geo(shot, frame)
    placed = _words_layout(clean, geo)
    p = _Part(_safe(shot.get("id", "s")))
    said: list[str] = []
    for i, c in enumerate(clean):
        if c["kind"] in _MOOD:
            said.append(_MOOD[c["kind"]](p, c, i, geo))
        else:
            said.append(_WORDS[c["kind"]](p, c, i, geo, placed[i], style))
    notes = "Touches: " + "; ".join(said) + "."
    if repairs:
        notes += " Repaired: " + "; ".join(repairs) + "."
    crowded = [said[i] for i, pl in placed.items() if pl["side"] == "crowded"]
    if crowded:
        notes += " Crowded frame, so these sit where they overlap least: " + "; ".join(crowded) + "."
    return {"props": "", "fg": "", "fx": "".join(p.fx), "js": "var S = k.start, E = k.end;\n" + "\n".join(p.js),
            "css": "\n".join(p.css), "notes": notes}
