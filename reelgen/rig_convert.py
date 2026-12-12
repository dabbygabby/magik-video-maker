"""Make a rubber-hose rig (a hose file for assets/kit/hose.js) from a cast drawing by MEASURING the drawing.

    from reelgen.rig_convert import convert
    res = convert(svg_text, cfg)        # {"ok", "rig", "rest_diff", "legs", "problems", "notes", ...}

Nothing here reads how the artist built a limb (lines, paths, circles, in any order). The drawing only has to keep
the cast contract: viewBox 0 0 600 900, groups body, head, arm-l, arm-r (data-pivot at the shoulder, data-hand at the
palm if known), optionally leg-l, leg-r (data-pivot at the hip), and the face groups inside head.

How it works
  1. Each limb group is rendered on its own (headless Chrome, 2 px per unit) and "unrolled" along its axis, so every
     row is one cross-section of the limb. From the rows: where the tube starts and ends, its centre and width, the
     colour in the middle (the limb's colour stretches: sleeve, cuff, skin) and the outline stroke at the edges.
  2. Joints: the shoulder is the centre of the limb's round top (near the artist's pivot), the wrist is where the
     hand starts (palm minus the hand's own half length), the elbow sits at a colour change near the middle or at 53 %.
  3. What is not a tube stays the artist's own drawing, shown through a clip and re-anchored: the hand is the arm
     group beyond the wrist line, a shoe is the leg group beyond the ankle line, chest and pelvis are the body without
     limbs and head, cut at the waist (a disc in the torso's side colour hides the joint).
  4. The result is only kept if it passes: the rig at rest must reproduce the drawing, every pose of the kit's library
     must solve with every reach landing, and the ids the kit needs must be there exactly once.

No per-character code and no LLM calls. A drawing that cannot be measured is reported, never rigged anyway.
"""
from __future__ import annotations

import colorsys
import copy
import json
import math
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

from reelgen import rig as R
from reelgen.config import ROOT
from reelgen.looktrace.render import svg_to_png
from reelgen.svgkit import DRAG_ATTR

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")

K = 2                      # mask pixels per drawing unit
VB = (600, 900)
BG = "#f6efe0"
HOSE_JS = ROOT / "assets/kit/hose.js"
FACE_IDS = ("eyes", "eye-l", "eye-r", "brows", "mouth-closed", "mouth-half", "mouth-open")
LIMBS = ("arm-l", "arm-r", "leg-l", "leg-r")
SGN = {"l": 1, "r": -1}

# Acceptance. rest_diff is the share of the 600x900 picture whose colour differs visibly (any channel by more than 24
# of 255) between the drawing and the rig at rest. Arjun's hand-made rig scores 0.27 %. What a hose cannot keep is the
# detail drawn INSIDE a limb (a fold line, a shading stripe, a watch face): on these drawings that is 0.3-1 % of the
# picture. A wrong joint, a missing hand or a mis-coloured sleeve costs 1.5 % and more (one forearm is about 1.2 %).
REST_MAX = 1.2 / 100
# The outline may also not move: pixels that are drawing in one picture and background in the other.
SHAPE_MAX = 0.5 / 100
# And no single limb may lose its look: the share of a limb's OWN area that differs. Good rigs stay under 15 %
# (a cuff, a watch, a fold line); a striped arm drawn as one flat colour, or a two-tone robot arm, is 21-39 %.
LIMB_MAX = 0.20
# A thing drawn into the hand travels with the hand. A phone or a sheet of paper is fine; a walking stick or a
# calculator with a paper roll would sweep across the face in "hands on head" and through the floor in "slump".
HELD_MAX = 3.0             # the hand piece may spread this many hand-widths from the palm
REACH_MAX = 3.0            # drawing units a hand may end from where a pose sent it
# The pose library was tuned on Arjun. Its offsets round a body spot ("hand 66 units beside the top of the head") are
# stretched per character by these sizes, measured on Arjun by this same converter (written to the rig as reach_scale).
REF = {"head_w": 171.5, "head_h": 246.2, "torso_half": 59.8, "hand_w": 30.0, "hip_inset": 11.0}
ARM_MATCH = 0.18           # left and right arm lengths may differ by this share before it is called a mismatch


# The walk a profile rig must play cleanly (decision 0033): three steps of the kit's stride (hose.js GAIT.stride; a
# long stride, 1.2 of them, so a slightly long walk still passes), sampled every few frames, and the trailing foot
# closing up after it.
WALK_CHECK = {"t": 0.0, "dur": 1.6, "steps": 3, "settle": 0.12, "stride_x": 1.2, "samples": 40}


def res_legs_ok(rig: dict) -> bool:
    """A rig with legs of its own (an arms-only rig keeps its drawn legs and cannot walk)."""
    return not rig.get("legless")


class Fail(Exception):
    """The drawing cannot be rigged; the message says why."""


# ---------------------------------------------------------------- small helpers
def _tag(el) -> str:
    return el.tag.split("}")[-1]


def _ser(el) -> str:
    s = ET.tostring(el, encoding="unicode")
    s = re.sub(r'\s+xmlns(:\w+)?="[^"]+"', "", s)
    return s.strip()


def _nums(s: str | None) -> list[float]:
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", s or "")]


def _r(v, n: int = 2) -> float:
    return round(float(v), n)


def _phi(dx: float, dy: float) -> float:
    """Limb direction as hose.js counts it: 0 = straight down, + = clockwise on screen."""
    return math.degrees(math.atan2(-dx, dy))


def _wrap(a: float) -> float:
    return (a + 180) % 360 - 180


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(float(v))))) for v in c[:3])


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _cdist(a, b) -> float:
    return float(np.max(np.abs(np.asarray(a[:3], dtype=float) - np.asarray(b[:3], dtype=float))))


def _shade(h: str, k: float) -> str:
    return _hex([v * k for v in _rgb(h)])


def _prefixed(text: str, p: str) -> str:
    text = re.sub(r'\bid="', f'id="{p}', text)
    text = re.sub(r"url\(#", f"url(#{p}", text)
    return re.sub(r'href="#', f'href="#{p}', text)


def _strip_ids(text: str) -> str:
    return re.sub(r'\s+id="[^"]*"', "", text)


def _is_skin(h: str) -> bool:
    r, g, b = (v / 255 for v in _rgb(h))
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    return 0.01 <= hue <= 0.13 and 0.16 <= sat <= 0.78 and 0.24 <= val <= 0.99


# ---------------------------------------------------------------- the drawing
class Drawing:
    """The parsed SVG and what the cast contract says about it."""

    def __init__(self, svg_text: str, drag: bool = True):
        self.drag_on = drag
        try:
            self.root = ET.fromstring(svg_text.strip())
        except ET.ParseError as e:
            raise Fail(f"the SVG does not parse: {e}") from e
        if _tag(self.root) != "svg":
            raise Fail("the file is not an <svg>")
        vb = _nums(self.root.get("viewBox"))
        if [round(v) for v in vb] != [0, 0, *VB]:
            raise Fail(f"viewBox is {self.root.get('viewBox')!r}, the cast contract is 0 0 600 900")
        self.parent = {c: p for p in self.root.iter() for c in p}
        self.ids: dict[str, ET.Element] = {}
        for el in self.root.iter():
            i = el.get("id")
            if i:
                if i in self.ids:
                    raise Fail(f"the id {i!r} is used twice in the drawing")
                self.ids[i] = el
        missing = [i for i in ("body", "head", "arm-l", "arm-r", *FACE_IDS) if i not in self.ids]
        if missing:
            raise Fail("the drawing has no " + ", ".join(missing))
        self.body, self.head = self.ids["body"], self.ids["head"]
        for i in ("head", "arm-l", "arm-r"):
            if self.parent.get(self.ids[i]) is not self.body:
                raise Fail(f"{i} is not a direct child of body")
            if len(_nums(self.ids[i].get("data-pivot"))) != 2:
                raise Fail(f"{i} has no data-pivot")
        for i in FACE_IDS:
            if not self._inside(self.ids[i], self.head):
                raise Fail(f"{i} is not inside head")
        if any(a.get("transform") for a in (self.root, self.body)):
            raise Fail("svg or body carries a transform")
        g = _nums(self.body.get("data-pivot"))
        self.ground = g if len(g) == 2 else [300.0, 880.0]
        self.has_legs = all(i in self.ids and self.parent.get(self.ids[i]) is self.body
                            and len(_nums(self.ids[i].get("data-pivot"))) == 2 for i in ("leg-l", "leg-r"))
        self.limbs = [i for i in LIMBS if i in self.ids and self.parent.get(self.ids[i]) is self.body]
        # floppy parts that hang from the body (decision 0040) are kept apart from the torso when `drag` is on; off, they
        # stay in their lists as plain drawing and lose data-drag in every copy (the kit would swing half of a dupatta)
        self.body_drag_ids = [k.get("id") or "" for k in self.body if k.get(DRAG_ATTR) is not None]
        if not drag:
            for k in self.body:
                k.attrib.pop(DRAG_ATTR, None)
        self._sort_children()

    def _inside(self, el, anc) -> bool:
        while el in self.parent:
            el = self.parent[el]
            if el is anc:
                return True
        return False

    def pivot(self, i: str) -> tuple[float, float]:
        x, y = _nums(self.ids[i].get("data-pivot"))
        return x, y

    def hand_hint(self, i: str) -> tuple[float, float] | None:
        v = _nums(self.ids[i].get("data-hand"))
        return (v[0], v[1]) if len(v) == 2 else None

    def _sort_children(self) -> None:
        """Every child of body by the layer it will have in the rig (document order decides what is in front)."""
        kids = list(self.body)
        idx = {el: n for n, el in enumerate(kids)}
        limb_els = {self.ids[i] for i in self.limbs}
        arms = [self.ids["arm-l"], self.ids["arm-r"]]
        legs = [self.ids[i] for i in ("leg-l", "leg-r") if i in self.ids and self.ids[i] in limb_els]
        first_leg = min((idx[e] for e in legs), default=None)
        last_arm, head_i = max(idx[e] for e in arms), idx[self.head]
        self.shadow_el = None
        self.under, self.torso, self.over, self.top = [], [], [], []
        self.drag: list[tuple[ET.Element, str]] = []         # (floppy part, the layer it would have had)
        for n, el in enumerate(kids):
            if el in limb_els or el is self.head or _tag(el) in ("defs", "style", "title", "desc"):
                continue
            if el.get(DRAG_ATTR) is not None:
                layer = ("top" if n > head_i else "over" if n > last_arm
                         else "under" if first_leg is not None and n < first_leg else "torso")
                self.drag.append((el, layer))
            elif n == 0 and _tag(el) == "ellipse" and float(el.get("cy") or 0) > self.ground[1] - 30:
                self.shadow_el = el
            elif n > head_i:
                self.top.append(el)
            elif n > last_arm:
                self.over.append(el)
            elif first_leg is not None and n < first_leg:
                self.under.append(el)
            else:
                self.torso.append(el)
        if not self.torso:
            raise Fail("body has no torso shapes besides the limbs and the head")
        before = [k for k in self.root if k is not self.body and _tag(k) not in ("defs", "style", "title", "desc")]
        body_i = list(self.root).index(self.body)
        self.outside_under = [k for k in before if list(self.root).index(k) < body_i]
        self.outside_top = [k for k in before if list(self.root).index(k) > body_i]
        # an arm drawn before most of the torso is behind it
        t_idx = [idx[e] for e in self.torso]
        self.arm_layer = {}
        for k in "lr":
            a = idx[self.ids[f"arm-{k}"]]
            behind = sum(1 for t in t_idx if t > a)
            self.arm_layer[k] = "back" if behind > len(t_idx) / 2 else "mid"

    def defs(self) -> str:
        out = ""
        for el in self.root.iter():
            if _tag(el) == "defs":
                out += "".join(_ser(k) for k in el)
        return out

    def only(self, *els) -> str:
        """Inner SVG markup that draws just these elements (each with its own ancestors' attributes)."""
        out = ""
        for el in els:
            s = _ser(el)
            p = self.parent.get(el)
            while p is not None and p is not self.root:
                attrs = "".join(f' {k}="{v}"' for k, v in p.attrib.items() if k in ("transform", "opacity", "fill", "stroke", "stroke-width"))
                s = f"<g{attrs}>{s}</g>"
                p = self.parent.get(p)
            out += s
        return out


# ---------------------------------------------------------------- rendering
def _sprite(tiles: dict[str, str], defs: str, scale: int = K, background: str = "transparent") -> dict[str, np.ndarray]:
    """Render several 600x900 pictures in one Chrome call. Returns RGBA arrays (H*scale, W*scale, 4)."""
    names = list(tiles)
    cols = min(len(names), 6)
    rows = -(-len(names) // cols)
    w, h = VB
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cols * w} {rows * h}">']
    for n, name in enumerate(names):
        x, y = (n % cols) * w, (n // cols) * h
        p = f"t{n}-"
        inner = _prefixed(f"<defs>{defs}</defs>{tiles[name]}", p)
        o.append(f'<clipPath id="tile{n}"><rect width="{w}" height="{h}"/></clipPath>'
                 f'<g transform="translate({x} {y})" clip-path="url(#tile{n})">{inner}</g>')
    o.append("</svg>")
    with tempfile.TemporaryDirectory() as tmp:
        png = svg_to_png("".join(o), Path(tmp) / "s.png", cols * w * scale, rows * h * scale, background=background)
        im = np.asarray(Image.open(png).convert("RGBA")).copy()
    out = {}
    for n, name in enumerate(names):
        x, y = (n % cols) * w * scale, (n // cols) * h * scale
        out[name] = im[y:y + h * scale, x:x + w * scale]
    return out


def _unroll(rgba: np.ndarray, origin, d, t_lo: float, t_hi: float, half: float) -> np.ndarray:
    """The picture resampled so that rows run along the limb (t, from t_lo to t_hi) and columns across it (n, from
    -half to +half; +n is to the right of someone looking along the limb... i.e. d turned a quarter turn)."""
    m = (d[1], -d[0])
    wn, ht = int(round(2 * half * K)), int(round((t_hi - t_lo) * K))
    # output pixel (ox, oy) -> unit point origin + t*d + n*m, with n = (ox + .5)/K - half, t = (oy + .5)/K + t_lo
    def coef(o, dv, mv):
        return (mv, dv, K * (o + t_lo * dv - half * mv) + 0.5 * (mv + dv) - 0.5)
    a, b, c = coef(origin[0], d[0], m[0])
    e, f, g = coef(origin[1], d[1], m[1])
    im = Image.fromarray(rgba, "RGBA").transform((wn, ht), Image.AFFINE, (a, b, c, e, f, g), resample=Image.NEAREST)
    return np.asarray(im)


def _runs_of(row: np.ndarray) -> list[tuple[int, int]]:
    """Stretches of True in a boolean row as (start, end) with end exclusive."""
    if not row.any():
        return []
    d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


# ---------------------------------------------------------------- measuring one limb
class Limb:
    """A tube measured from its mask: where it runs, how wide it is, what colour, and where its end piece starts."""

    def __init__(self, name: str, rgba: np.ndarray, root, hint=None):
        self.name, self.kind, self.side = name, name.split("-")[0], name.split("-")[1]
        self.root, self.notes = (float(root[0]), float(root[1])), []
        alpha = rgba[..., 3] > 127
        if alpha.sum() < 80 * K * K:
            raise Fail(f"{name} draws almost nothing")
        ys, xs = np.nonzero(alpha)
        px, py = (xs + 0.5) / K, (ys + 0.5) / K
        self.hint = hint
        if hint is not None:
            v = (hint[0] - root[0], hint[1] - root[1])
            if math.hypot(*v) < 40:
                raise Fail(f"{name}: data-hand is {math.hypot(*v):.0f} units from the pivot, that is no arm")
        else:
            v = (px.mean() - root[0], py.mean() - root[1])
        d = self._unit(v)
        self._track(rgba, d)
        if hint is None:                           # second pass: aim the axis down the middle of the tube itself
            lo, hi = self.t_top + 0.45 * (self.t_tip - self.t_top), self.t_top + 0.9 * (self.t_tip - self.t_top)
            sel = [(t, c) for t, c, w in zip(self.ts, self.cs, self.ws) if lo <= t <= hi]
            if sel:
                t_m, c_m = float(np.mean([s[0] for s in sel])), float(np.mean([s[1] for s in sel]))
                m = (d[1], -d[0])
                d = self._unit((t_m * d[0] + c_m * m[0], t_m * d[1] + c_m * m[1]))
                self._track(rgba, d)

    @staticmethod
    def _unit(v):
        n = math.hypot(*v)
        if n < 1e-6:
            raise Fail("a limb has no direction")
        return v[0] / n, v[1] / n

    def point(self, t: float, n: float = 0.0) -> tuple[float, float]:
        d, m = self.d, (self.d[1], -self.d[0])
        return self.root[0] + t * d[0] + n * m[0], self.root[1] + t * d[1] + n * m[1]

    def _track(self, rgba: np.ndarray, d) -> None:
        """Follow the tube row by row from the pivot, up to its top and down to where it stops."""
        self.d = d
        t_lo, t_hi, half = -120.0, 760.0, 170.0
        U = _unroll(rgba, self.root, d, t_lo, t_hi, half)
        A = U[..., 3] > 127
        self.U, self.t_lo, self.half = U, t_lo, half
        row0, col0 = int(round(-t_lo * K)), int(round(half * K))

        def nearest(runs, a, b):
            best, score = None, 0
            for s, e in runs:
                ov = min(e, b) - max(s, a)
                if ov > score:
                    best, score = (s, e), ov
            return best

        start = None
        for off in range(0, 70 * K):               # the pivot may sit a little above where the limb is drawn
            for r in ((row0 + off), (row0 - off)):
                if 0 <= r < A.shape[0]:
                    runs = _runs_of(A[r])
                    hit = nearest(runs, col0 - 14 * K, col0 + 14 * K)
                    if hit:
                        start = (r, hit)
                        break
            if start:
                break
        if not start:
            raise Fail(f"{self.name}: its pivot {self.root[0]:.0f},{self.root[1]:.0f} is not on the limb")
        rows = {start[0]: start[1]}
        for step in (-1, 1):
            r, cur = start[0], start[1]
            while 0 <= r + step < A.shape[0]:
                r += step
                hit = nearest(_runs_of(A[r]), cur[0], cur[1])
                if not hit:
                    break
                rows[r], cur = hit, hit
        order = sorted(rows)
        self.rows = order
        self.ts = [(r + 0.5) / K + t_lo for r in order]
        self.cs = [((rows[r][0] + rows[r][1]) / 2) / K - half for r in order]
        self.ws = [(rows[r][1] - rows[r][0]) / K for r in order]
        self.spans = [rows[r] for r in order]
        self.t_top, self.t_end = self.ts[0], self.ts[-1]
        # where the tube really stops: a stick or a paper roll hanging from the hand is far thinner than the limb
        body = [w for t, w in zip(self.ts, self.ws) if self.t_top + 0.15 * (self.t_end - self.t_top) <= t <= self.t_top + 0.6 * (self.t_end - self.t_top)]
        ref = float(np.median(body)) if body else max(self.ws)
        self.w_ref, self.t_tip, thin = ref, self.t_end, 0
        for t, w in zip(self.ts, self.ws):
            if t < self.t_top + 0.3 * (self.t_end - self.t_top):
                continue
            thin = thin + 1 if w < 0.4 * ref else 0
            if thin >= 3 * K:
                self.t_tip = t - 3
                break

    # ---- reading the rows
    def _at(self, t: float) -> int:
        i = int(np.searchsorted(self.ts, t))
        return max(0, min(len(self.ts) - 1, i))

    def width(self, t0: float, t1: float) -> float:
        a, b = self._at(t0), max(self._at(t1), self._at(t0) + 1)
        return float(np.median(self.ws[a:b]))

    def taper(self, t0: float, t1: float) -> tuple[float, float]:
        """Width at t0 and at t1 from a straight line fitted to the rows between them (limbs taper evenly)."""
        span = t1 - t0
        a, b = self._at(t0 + 0.12 * span), self._at(t1 - 0.12 * span)
        if b - a < 6:
            w = self.width(t0, t1)
            return w, w
        t, w = np.asarray(self.ts[a:b]), np.asarray(self.ws[a:b])
        med = np.median(w)
        keep = np.abs(w - med) <= max(3.0, 0.25 * med)          # a pocket or a cuff sticking out is not the taper
        if keep.sum() < 6:
            return float(med), float(med)
        k, c = np.polyfit(t[keep], w[keep], 1)
        lo, hi = float(w[keep].min()), float(w[keep].max())
        return float(min(hi, max(lo, k * t0 + c))), float(min(hi, max(lo, k * t1 + c)))

    def profile(self, t0: float, t1: float, less: float = 0.0) -> list[float]:
        """The measured width at equal steps from t0 to t1 (about one every 6 units), each a median over 3 units."""
        n = int(max(2, min(10, round((t1 - t0) / 6) + 1)))
        return [_r(max(4.0, self.width(t - 1.5, t + 1.5) - less), 1) for t in np.linspace(t0, t1, n)]

    def centre(self, t: float, span: float = 3.0) -> float:
        a, b = self._at(t - span), max(self._at(t + span), self._at(t - span) + 1)
        return float(np.median(self.cs[a:b]))

    def colours(self):
        """Per row: the colour in the middle of the tube, and the colour at its two edges."""
        mid, edge = [], []
        for r, (s, e) in zip(self.rows, self.spans):
            w = e - s
            c = (s + e) / 2
            a, b = int(c - 0.18 * w), int(c + 0.18 * w) + 1
            mid.append(np.median(self.U[r, max(s, a):min(e, b), :3], axis=0))
            k = max(1, K // 2)
            edge.append(np.median(np.concatenate([self.U[r, s + 1:s + 1 + k, :3], self.U[r, e - 1 - k:e - 1, :3]]), axis=0)
                        if w > 6 * K else mid[-1])
        return np.asarray(mid, dtype=float), np.asarray(edge, dtype=float)

    def outline(self, t0: float, t1: float, mid: np.ndarray, edge: np.ndarray):
        """An outline stroke drawn round the limb, if most rows have darker edges than their middle."""
        a, b = self._at(t0), self._at(t1)
        if b - a < 8 * K:
            return None
        lum = lambda c: 0.299 * c[..., 0] + 0.587 * c[..., 1] + 0.114 * c[..., 2]  # noqa: E731
        darker = (lum(mid[a:b]) - lum(edge[a:b]) > 30) & (np.max(np.abs(mid[a:b] - edge[a:b]), axis=1) > 40)
        self.outlined = float(darker.mean())
        if darker.mean() < 0.45:
            return None
        col = np.median(edge[a:b][darker], axis=0)
        widths = []
        for r, (s, e) in list(zip(self.rows, self.spans))[a:b]:
            for side in (range(s, min(s + 8 * K, e)), range(e - 1, max(e - 1 - 8 * K, s), -1)):
                n = 0
                for x in side:
                    if _cdist(self.U[r, x, :3], col) < 55:
                        n += 1
                    elif n:
                        break
                widths.append(n / K)
        sw = float(np.median(widths)) if widths else 0
        return {"color": _hex(col), "width": _r(max(1.0, min(5.0, sw)), 1)} if sw >= 0.9 else None

    def stretches(self, t0: float, t1: float, mid: np.ndarray) -> list[dict]:
        """The limb's colours between t0 and t1 as stretches {t0, t1, color}: sleeve, cuff, skin..."""
        a, b = self._at(t0), max(self._at(t1), self._at(t0) + 2)
        col = mid[a:b]
        n = len(col)
        g = K
        cut = [0]
        i = g
        while i < n - g:
            if _cdist(np.median(col[max(0, i - 3 * g):i], axis=0), np.median(col[i:i + 3 * g], axis=0)) > 13:
                # walk to the sharpest row of this change
                j = max(range(i, min(n - g, i + 3 * g)), key=lambda q: _cdist(col[q - 1], col[min(n - 1, q + 1)]))
                cut.append(j)
                i = j + 3 * g
            else:
                i += 1
        cut.append(n)
        runs = []
        for s, e in zip(cut[:-1], cut[1:]):
            if e > s:
                runs.append({"a": s, "b": e, "rgb": np.median(col[s:e], axis=0)})
        changed = True
        while changed and len(runs) > 1:           # join neighbours of one colour, swallow slivers
            changed = False
            for q in range(len(runs) - 1):
                if _cdist(runs[q]["rgb"], runs[q + 1]["rgb"]) < 10:
                    runs[q] = {"a": runs[q]["a"], "b": runs[q + 1]["b"], "rgb": np.median(col[runs[q]["a"]:runs[q + 1]["b"]], axis=0)}
                    del runs[q + 1]
                    changed = True
                    break
            if changed:
                continue
            short = [q for q, rn in enumerate(runs) if (rn["b"] - rn["a"]) / K < 3.5]
            if short or len(runs) > 7:
                q = short[0] if short else min(range(len(runs)), key=lambda z: runs[z]["b"] - runs[z]["a"])
                nb = [z for z in (q - 1, q + 1) if 0 <= z < len(runs)]
                z = min(nb, key=lambda z: _cdist(runs[q]["rgb"], runs[z]["rgb"]))
                lo, hi = min(q, z), max(q, z)
                keep = runs[z]["rgb"]
                runs[lo] = {"a": runs[lo]["a"], "b": runs[hi]["b"], "rgb": keep}
                del runs[hi]
                changed = True
        ts = self.ts[a:b]
        return [{"t0": ts[rn["a"]] if rn["a"] else t0, "t1": ts[rn["b"] - 1] if rn["b"] < n else t1, "color": _hex(rn["rgb"])} for rn in runs]


def _measure_arm(limb: Limb, like: dict | None = None) -> dict:
    """Shoulder, elbow, wrist, the hand's size, colours and outline of one arm. `like` = the other arm's bones, for an
    arm whose own hand cannot be measured cleanly (it holds something): the two arms of a drawing are the same arm."""
    mid, edge = limb.colours()
    L = limb
    # the hand: the palm is the artist's data-hand, or the middle of the blob the tube ends in
    if L.hint is not None:
        t_palm = math.hypot(L.hint[0] - L.root[0], L.hint[1] - L.root[1])
        if t_palm > L.t_end + 4:
            raise Fail(f"{L.name}: data-hand lies {t_palm - L.t_end:.0f} units beyond the end of the arm")
        w_palm = L.width(t_palm - 3, t_palm + 3)
        tip = min(L.t_tip, L.t_end)
        half = max(0.3 * w_palm, min(tip - t_palm, 0.75 * w_palm, 0.17 * t_palm))
    else:
        tip = L.t_tip
        span = tip - L.t_top
        w_end = max(L.ws[L._at(tip - 0.16 * span):L._at(tip) + 1] or [L.w_ref])
        half = max(6.0, min(0.5 * w_end, 0.12 * span))
        last = L.stretches(L.t_top + 0.5 * span, tip, mid)          # the hand is the last colour the arm ends in
        if len(last) > 1 and 0.05 * span <= tip - last[-1]["t0"] <= 0.25 * span:
            half = (tip - last[-1]["t0"]) / 2
        t_palm = tip - half
        w_palm = w_end
        L.notes.append(f"{L.name} has no data-hand: the palm was taken as the middle of the blob the arm ends in")
    t_w = t_palm - half
    # the shoulder: centre of the round top
    w_top = L.width(L.t_top + 10, L.t_top + 34)
    t_c = L.t_top + w_top / 2
    if abs(t_c) > 14:
        L.notes.append(f"{L.name}: the round top of the arm is {abs(t_c):.0f} units from its pivot; the pivot was kept as the shoulder")
        t_c = 0.0
    if like:
        t_w = t_c + like["upper"] + like["fore"]
        t_palm, half = t_w + like["palm_len"], like["palm_len"]
    if t_w - t_c < 60:
        raise Fail(f"{L.name}: only {t_w - t_c:.0f} units from shoulder to wrist, too short to bend")
    stroke = L.outline(t_c + 4, t_w - 4, mid, edge)
    sw = stroke["width"] if stroke else 0.0
    runs = L.stretches(t_c, t_w, mid)
    # snap the wrist to a colour change close to it (the cuff ends, the skin starts)
    for rn in ([] if like else runs[:-1]):
        if abs(rn["t1"] - t_w) < 0.5 * half and rn["t1"] - t_c > 60:
            t_w = rn["t1"]
            runs = L.stretches(t_c, t_w, mid)
            break
    length = t_w - t_c
    t_e = t_c + 0.53 * length
    near_mid = [rn["t1"] for rn in runs[:-1] if 0.42 * length <= rn["t1"] - t_c <= 0.62 * length]
    if like:
        t_e = t_c + like["upper"]
    elif near_mid:                                     # a sleeve that ends near the middle ends at the elbow
        t_e = min(near_mid, key=lambda t: abs(t - t_c - 0.53 * length))
    S, E, W = L.point(t_c, L.centre(t_c + 2, 4)), L.point(t_e, L.centre(t_e)), L.point(t_w, L.centre(t_w - 2, 3))
    upper, fore = math.dist(S, E), math.dist(E, W)

    def u_of(t):
        return (t - t_c) / (t_e - t_c) if t <= t_e else 1 + (t - t_e) / (t_w - t_e)

    out_runs = []
    for q, rn in enumerate(runs):
        ws = L.profile(max(rn["t0"], t_c + (0.5 * w_top if not q else 0)), min(rn["t1"], t_w - 1.5), sw)
        out_runs.append({"u0": _r(u_of(rn["t0"]), 3) if q else 0.0, "u1": _r(u_of(rn["t1"]), 3) if q < len(runs) - 1 else 2.0,
                         "w0": ws[0], "w1": ws[-1], "ws": ws, "color": rn["color"]})
    p1, p2 = _phi(E[0] - S[0], E[1] - S[1]), _phi(W[0] - E[0], W[1] - E[1])
    s = SGN[L.side]
    palm_pt = L.point(t_palm, L.centre(t_palm, 3))
    # the hand piece: what lies beyond the wrist line
    hand_px = L.U[L.rows[L._at(t_w)]:, :, :]
    hmask = hand_px[..., 3] > 127
    dom = np.median(L.U[L.rows[L._at(t_palm)], L.spans[L._at(t_palm)][0] + 2:L.spans[L._at(t_palm)][1] - 2, :3], axis=0)
    def near(rgb, tol):
        return (np.max(np.abs(hand_px[..., :3].astype(float) - np.asarray(rgb, dtype=float)), axis=2) < tol) & hmask

    # what belongs to a bare hand: its own colour, the outline, and a sliver of the cuff the wrist line cuts through
    mine = near(dom, 46) | near(_rgb(runs[-1]["color"]), 45)       # 46: the thumb's shade yes, a coral phone no
    if stroke:
        mine |= near(_rgb(stroke["color"]), 70)
    own = mine.sum()
    far = (np.nonzero(hmask.any(axis=1))[0].max() / K) if hmask.any() else 0
    # a plain hand is nearly all its own colours (0.87-1.0 on the library, one outlined pair 0.77); one that holds a
    # phone or a paper is 0.11-0.58. Below 0.8 the drawn hand is kept in every gesture, so nothing it holds can vanish.
    clean = hmask.sum() > 0 and own / hmask.sum() >= 0.8 and far <= 3.4 * half
    # how far the hand piece spreads from the palm: a phone stays within two hands, a walking stick does not
    hy, hx = np.nonzero(hmask)
    palm_row, palm_col = (t_palm - t_w) * K, (L.centre(t_palm, 3) + L.half) * K
    spread = float(np.max(np.hypot(hy - palm_row, hx - palm_col)) / K) if len(hy) else 0.0
    w_hand = max(L.ws[L._at(t_w):L._at(min(t_palm + half, L.t_end)) + 1] or [w_palm])
    return {
        "S": S, "E": E, "W": W, "palm": palm_pt, "upper": upper, "fore": fore, "palm_len": math.dist(W, palm_pt),
        "p1": p1, "p2": p2, "rest": {"shoulder": _r(s * p1), "elbow": _r(s * _wrap(p2 - p1)), "wrist": 0},
        "runs": out_runs, "stroke": stroke, "hand_color": _hex(dom), "hand_clean": bool(clean),
        "hand_w": float(min(w_hand, 2.2 * w_palm)), "hand_half": half, "notes": L.notes, "t_end": L.t_end - t_c,
        "spread": spread, "hand_own": float(own / max(1, hmask.sum())),
    }


def _measure_leg(limb: Limb) -> dict:
    """Hip, knee, ankle, colours and outline of one leg; the shoe is whatever lies beyond the ankle line."""
    L = limb
    mid, edge = L.colours()
    tip = L.t_tip
    t0 = 0.0
    full = tip - t0
    if full < 80:
        raise Fail(f"{L.name}: only {full:.0f} units long")
    shin_w = L.width(t0 + 0.55 * full, t0 + 0.75 * full)
    cands = []
    for rn in L.stretches(t0 + 0.5 * full, tip, mid)[:-1]:          # trouser -> sock / skin / shoe
        if rn["t1"] - t0 >= 0.72 * full:
            cands.append(rn["t1"])
            break
    for t, w in zip(L.ts, L.ws):                                     # the shoe sticks out sideways
        if t - t0 >= 0.72 * full and w > 1.3 * shin_w:
            cands.append(t - 1.5)
            break
    t_a = min(cands) if cands else t0 + 0.9 * full
    t_a = min(t_a, tip - 6)
    stroke = L.outline(t0 + 0.2 * full, t_a - 4, mid, edge)
    sw = stroke["width"] if stroke else 0.0
    start = max(L.t_top, t0)
    runs = L.stretches(start + 2, t_a, mid)
    t_k = t0 + 0.5 * (t_a - t0)
    H, A = L.root, L.point(t_a, L.centre(t_a - 3, 3))

    def u_of(t):
        return max(0.0, (t - t0) / (t_k - t0)) if t <= t_k else 1 + (t - t_k) / (t_a - t_k)

    out_runs = []
    for q, rn in enumerate(runs):
        ws = L.profile(max(rn["t0"], start + 3), min(rn["t1"], t_a - 1.5), sw)
        out_runs.append({"u0": _r(u_of(rn["t0"]), 3) if q else 0.0, "u1": _r(u_of(rn["t1"]), 3) if q < len(runs) - 1 else 2.0,
                         "w0": ws[0], "w1": ws[-1], "ws": ws, "color": rn["color"]})
    length = math.dist(H, A)
    s = SGN[L.side]
    return {"H": H, "A": A, "thigh": length / 2, "shin": length / 2, "runs": out_runs, "stroke": stroke,
            "rest": {"hip": _r(s * _phi(A[0] - H[0], A[1] - H[1])), "knee": 0, "ankle": 0},
            "width": [L.width(start + 6, start + 0.2 * full) - sw, L.width(t0 + 0.45 * full, t0 + 0.55 * full) - sw, L.width(t_a - 0.12 * full, t_a - 3) - sw],
            "d": L.d, "notes": L.notes}


# ---------------------------------------------------------------- parts built from the drawing
def _half_plane(pt, d, reach: float = 1400.0) -> str:
    """Polygon points of everything beyond the line through pt that is square to direction d."""
    m = (d[1], -d[0])
    c = [(pt[0] + m[0] * reach, pt[1] + m[1] * reach), (pt[0] - m[0] * reach, pt[1] - m[1] * reach),
         (pt[0] - m[0] * reach + d[0] * reach, pt[1] - m[1] * reach + d[1] * reach),
         (pt[0] + m[0] * reach + d[0] * reach, pt[1] + m[1] * reach + d[1] * reach)]
    return " ".join(f"{_r(x)},{_r(y)}" for x, y in c)


def _hand_shapes(skin: str, stroke, scale: float, mirror: bool, own: str) -> dict:
    """The drawn hand ("rest") plus fist, point, open and hold in the hand's colour and size. Hand frame: wrist at
    0,0, fingers towards +y, thumb towards +x on the viewer's-left arm."""
    thumb, crease = _shade(skin, 0.93), _shade(skin, 0.84)
    ol = f' stroke="{stroke["color"]}" stroke-width="{_r(stroke["width"] / scale, 2)}"' if stroke else ""
    cr = f'fill="none" stroke="{crease}" stroke-width="2" stroke-linecap="round"'
    fing = f'fill="none" stroke="{skin}" stroke-linecap="round"'
    fist = (f'<ellipse cx="0" cy="18" rx="18" ry="17.5" fill="{skin}"{ol}/>'
            f'<ellipse cx="3" cy="25" rx="12.5" ry="7" fill="{thumb}" transform="rotate(-14 3 25)"/>'
            f'<path d="M-11,11 q4.5,-4 9,-1 M0,9 q4.5,-3 9,0" {cr}/>')
    point = (f'<path d="M7,26 L8,55" {fing} stroke-width="10.5"/>'
             f'<ellipse cx="-1" cy="18" rx="17.5" ry="17" fill="{skin}"{ol}/>'
             f'<ellipse cx="-2" cy="26" rx="12" ry="7" fill="{thumb}" transform="rotate(-10 -2 26)"/>'
             f'<path d="M-12,11 q4.5,-4 9,-1" {cr}/>')
    opened = (f'<path d="M10,12 L25,6" fill="none" stroke="{thumb}" stroke-width="10.5" stroke-linecap="round"/>'
              f'<path d="M-10,21 L-14,34 M-3.5,23 L-5.5,40 M3.5,23 L5,42 M10,21 L14.5,37" {fing} stroke-width="9.6"/>'
              f'<ellipse cx="0" cy="14" rx="15.5" ry="14.5" fill="{skin}"{ol}/>'
              f'<path d="M-8,14 Q0,21 8,12" {cr}/>')
    hold_back = (f'<ellipse cx="0" cy="17" rx="15" ry="17" fill="{skin}"{ol}/>'
                 f'<ellipse cx="13" cy="17" rx="6" ry="11" fill="{thumb}"/>')
    hold_front = (f'<path d="M-14,8 L3,8 M-15,16 L5,16 M-15,24 L5,24 M-13,32 L2,32" {fing} stroke-width="7.4"/>'
                  f'<path d="M-13,12 L3,12 M-14,20 L4,20 M-13,28 L3,28" fill="none" stroke="{crease}" stroke-width="1.4" stroke-linecap="round"/>')
    out = {"rest": {"back": own, "front": ""}}
    tr = f'scale({"-" if mirror else ""}{_r(scale, 3)} {_r(scale, 3)})'
    for name, (back, front) in {"fist": (fist, ""), "point": (point, ""), "open": (opened, ""), "hold": (hold_back, hold_front)}.items():
        out[name] = {"back": f'<g transform="{tr}">{back}</g>', "front": f'<g transform="{tr}">{front}</g>' if front else ""}
    return out


def _torso(dr: Drawing, torso_rgba: np.ndarray, shoulder_y: float, hip_y: float) -> dict:
    """Where the torso bends, and the disc that hides the joint."""
    cx = dr.ground[0]
    A = torso_rgba[..., 3] > 127
    waist_y = shoulder_y + 0.735 * (hip_y - shoulder_y)
    best = None
    for dy in (0, -6, 6, -12, 12, -18, 18):                 # the first row near there that crosses the body's middle
        r = int(round((waist_y + dy) * K))
        if not 0 <= r < A.shape[0]:
            continue
        runs = [(s, e) for s, e in _runs_of(A[r]) if s <= cx * K <= e]
        if runs:
            best = (waist_y + dy, runs[0])
            break
    if not best:
        raise Fail("no torso found at the waist (between the shoulders and the hips, on the body's middle line)")
    waist_y, (s, e) = best
    xl, xr = s / K, e / K
    wc, rad = (xl + xr) / 2, (xr - xl) / 2 - 0.75
    yy, xx = np.mgrid[0:A.shape[0], 0:A.shape[1]]
    for _ in range(14):                                      # the disc must hide inside the torso at rest
        disc = (xx / K - wc) ** 2 + (yy / K - waist_y) ** 2 <= rad ** 2
        if (disc & ~A).sum() <= 0.004 * disc.sum() + 2:
            break
        rad *= 0.955
    row = int(round(waist_y * K))
    left = np.median(torso_rgba[row - 2:row + 3, int((xl + 5) * K):int((xl + 9) * K), :3].reshape(-1, 3), axis=0)
    right = np.median(torso_rgba[row - 2:row + 3, int((xr - 9) * K):int((xr - 5) * K), :3].reshape(-1, 3), axis=0)
    if _cdist(left, right) < 16:
        disc_markup = f'<circle cx="{_r(wc)}" cy="{_r(waist_y)}" r="{_r(rad)}" fill="{_hex(left)}"/>'
    else:
        disc_markup = (f'<path d="M{_r(wc)},{_r(waist_y - rad)} A{_r(rad)},{_r(rad)} 0 0,0 {_r(wc)},{_r(waist_y + rad)} Z" fill="{_hex(left)}"/>'
                       f'<path d="M{_r(wc)},{_r(waist_y - rad)} A{_r(rad)},{_r(rad)} 0 0,1 {_r(wc)},{_r(waist_y + rad)} Z" fill="{_hex(right)}"/>')
    def edges(y):
        rr = int(round(min(max(y, 0), A.shape[0] / K - 1) * K))
        hit = [(s2, e2) for s2, e2 in _runs_of(A[rr]) if s2 <= cx * K <= e2]
        return (hit[0][0] / K, hit[0][1] / K) if hit else (xl, xr)

    hl, hr = edges(hip_y)
    return {"waist": [_r(wc), _r(waist_y)], "radius": rad, "full_radius": (xr - xl) / 2, "disc": disc_markup,
            "hip_half": (hr - hl) / 2, "edges": edges}


def _head_anchors(masks: dict[str, np.ndarray], neck, profile: bool = False) -> dict:
    """Named points of the head. A profile (side view) shows one eye: the other eye's group may be empty, and the
    ears are one point, behind the eye in the middle of the head."""
    def box(name, empty_ok=False):
        a = masks[name][..., 3] > 60
        if not a.any():
            if empty_ok:
                return None
            raise Fail(f"{name} draws nothing")
        ys, xs = np.nonzero(a)
        return xs.min() / K, ys.min() / K, (xs.max() + 1) / K, (ys.max() + 1) / K

    el, er = box("eye-l", profile), box("eye-r", profile)
    if el is None and er is None:
        raise Fail("neither eye draws anything")
    el, er = el or er, er or el
    mo, hd = box("mouth-closed"), box("head")
    eye_l, eye_r = ((el[0] + el[2]) / 2, (el[1] + el[3]) / 2), ((er[0] + er[2]) / 2, (er[1] + er[3]) / 2)
    ex, ey = (eye_l[0] + eye_r[0]) / 2, (eye_l[1] + eye_r[1]) / 2
    my = (mo[1] + mo[3]) / 2
    if not (hd[1] < ey < my < hd[3] + 1):
        raise Fail("eyes and mouth are not where a face is (eyes above the mouth, both inside the head)")
    A = masks["head"][..., 3] > 127
    row = A[int(round(min(ey + 6, hd[3] - 2) * K))]
    xs = np.nonzero(row)[0]
    left, right = (xs.min() / K, xs.max() / K) if len(xs) else (hd[0], hd[2])
    inset = 0.07 * (right - left)
    chin_y = min(my + 0.8 * (my - ey), hd[3], neck[1] + 2)
    if profile:                                  # seen from the side both ears are the one ear, mid-head
        left = right = (left + right) / 2 - 0.05 * (right - left)
        inset = 0.0
    return {
        "head": [_r(ex), _r(ey - 1)], "head_top": [_r(ex), _r(hd[1])], "chin": [_r(ex), _r(chin_y)],
        "ear_l": [_r(left + inset), _r(ey + 6)], "ear_r": [_r(right - inset), _r(ey + 6)],
        "eyes": [_r(ex), _r(ey)], "eye_l": [_r(eye_l[0]), _r(eye_l[1])], "eye_r": [_r(eye_r[0]), _r(eye_r[1])],
        "_width": (xs.max() - xs.min()) / K if len(xs) else hd[2] - hd[0], "_height": chin_y - hd[1],
    }


def _head_markup(dr: Drawing) -> str:
    """The head group as drawn; the tail of it that holds the face gets a #face wrapper (the rig nods it)."""
    head = copy.deepcopy(dr.head)
    kids = list(head)
    face_top = set()
    for k in kids:
        ids = {e.get("id") for e in k.iter() if e.get("id")}
        if ids & set(FACE_IDS):
            face_top.add(k)
    idx = [n for n, k in enumerate(kids) if k in face_top]
    if idx and "face" not in dr.ids:
        first = idx[0]
        face = ET.Element(f"{{{NS}}}g", {"id": "face"})
        for k in kids[first:]:
            head.remove(k)
            face.append(k)
        head.append(face)
    return _ser(head)


# ---------------------------------------------------------------- checks with the real runtime
_NODE = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = { rest: {}, poses: {}, errors: [] };
for (const name of Object.keys(job.rigs)) {
  try {
    const r = Hose.create(job.rigs[name], { rest: {} });
    out.rest[name] = r.pose("rest").markup();
    const k = Hose.create(job.rigs[name], { rest: {} }); k.prefix = "x1-"; k.bodyId = "body";
    out.rest[name + "/kit"] = k.pose("rest").markup({});
  } catch (e) { out.errors.push(name + ": " + (e && e.message ? e.message : e)); }
}
if (job.poses) {
  const r = Hose.create(job.rigs[job.check], job.poses);
  for (const name of Object.keys(job.poses)) {
    try { const v = r.verify(name); r.pose(name); r.markup(); out.poses[name] = { miss: v.miss, limits: v.limits.map((x) => x.joint) }; }
    catch (e) { out.poses[name] = { error: String(e && e.message ? e.message : e) }; }
  }
  const w0 = job.walk;
  if (w0) {                        // a profile rig: the walk the kit plays, frame by frame
    const rg = job.rigs[job.check], L = (rg.legs.l.thigh + rg.legs.l.shin + rg.legs.r.thigh + rg.legs.r.shin) / 2;
    const w = Object.assign({ dist: Hose.GAIT.stride * w0.stride_x * L * w0.steps }, w0), rest = r.full("rest");
    for (let i = 0; i <= w.samples; i++) {
      const t = w.t + (w.dur + w.settle) * i / w.samples, name = "walk " + t.toFixed(2) + " s";
      try {
        const P = r.walk(rest, w, t), v = r.verify(P); r.set(P); r.markup();
        out.poses[name] = { miss: {}, limits: v.limits.map((x) => x.joint), why: v.limits.map((x) => x.why + (x.by != null ? " by " + x.by : "")) };
      } catch (e) { out.poses[name] = { error: String(e && e.message ? e.message : e) }; }
    }
  }
}
process.stdout.write(JSON.stringify(out));
"""


def _node(job: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "job.json"
        f.write_text(json.dumps(job), encoding="utf-8")
        p = subprocess.run(["node", "-e", _NODE, str(HOSE_JS), str(f)], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise Fail("hose.js could not draw the rig: " + (p.stderr or p.stdout).strip().splitlines()[-1][:200])
    return json.loads(p.stdout)


def rest_difference(original_inner: str, rig_markup: dict[str, str], defs: str) -> dict[str, dict]:
    """Share of the picture that differs visibly between the drawing and each rig at rest (colour, and outline only)."""
    tiles = {"__orig": original_inner, **{k: v for k, v in rig_markup.items()}}
    px = _sprite(tiles, defs, scale=1)
    bg = np.asarray(_rgb(BG), dtype=float)

    def flat(a):
        al = a[..., 3:4].astype(float) / 255
        return a[..., :3].astype(float) * al + bg * (1 - al)

    o, oa = flat(px["__orig"]), px["__orig"][..., 3] > 127
    out = {}
    for name in rig_markup:
        if name.startswith("__"):
            continue
        diff = np.max(np.abs(flat(px[name]) - o), axis=2) > 24
        shape = (px[name][..., 3] > 127) != oa
        ys, xs = np.nonzero(diff)
        out[name] = {"rest": float(diff.mean()), "shape": float(shape.mean()),
                     "where": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None,
                     "map": diff}
    return out


# ---------------------------------------------------------------- the converter
def convert(svg_text: str, cfg: dict | None = None, *, cid: str | None = None, view: str = "front") -> dict:
    """Rig one cast drawing. Returns {"ok", "rig" (None unless ok), "rest_diff", "legs", "problems", "notes"} plus
    "shape_diff", "poses" (limits and reach misses per pose) and "draft" (the rig that was tried, for looking at).

    `view` "side" rigs a profile drawing (reelgen/views.py, facing the viewer's right; decision 0033): one eye may be
    empty, the rig is posed facing right (knees bend forward, shoes point the way it walks) and instead of the front
    gestures and body spots it must solve the profile walk (feet planted where they land) and the profile gestures.

    Floppy parts hung on the body (data-drag, decision 0040) are drawn apart from the torso (rig parts.drag). Taking
    one out of the torso can change what is in front of what; if the rig then no longer reproduces the drawing, it is
    converted again with those parts kept still in the torso (no data-drag), and a note says so.

    A look that keeps its characters' drawn limbs (style.json `"hose": false`, the rich illustrated looks: decision
    0055) gets no rig: the drawing keeps working as a drawing (shoulder-pivot arms, a sliding walk)."""
    cfg = cfg or {}
    from reelgen import look_drawing
    if not look_drawing.hose_allowed(cfg):
        return {"ok": False, "rig": None, "rest_diff": 1.0, "shape_diff": None, "legs": False, "draft": None,
                "poses": {}, "problems": ["this look keeps its characters' drawn limbs (no rubber-hose rig)"],
                "notes": []}
    res = _convert(svg_text, cfg, cid, view, True)
    ids = _body_drag_ids(svg_text)
    if ids and not res["ok"]:
        still = _convert(svg_text, cfg, cid, view, False)
        if still["ok"]:
            still["notes"].append("floppy parts kept still on the rig (drawn apart they changed the picture): " + ", ".join(ids))
            return still
    return res


def _body_drag_ids(svg_text: str) -> list[str]:
    try:
        root = ET.fromstring(svg_text.strip())
    except ET.ParseError:
        return []
    for el in root.iter():
        if el.get("id") == "body":
            return [k.get("id") or "?" for k in el if k.get(DRAG_ATTR) is not None]
    return []


def _convert(svg_text: str, cfg: dict, cid: str | None, view: str, drag: bool) -> dict:
    if view not in ("front", "side"):
        raise ValueError(f"only the front and the side view can be rigged, not {view!r}")
    profile = view == "side"
    res = {"ok": False, "rig": None, "rest_diff": 1.0, "shape_diff": 1.0, "limb_diff": {}, "legs": False, "problems": [], "notes": [], "poses": {}, "draft": None}
    rest_max = float(cfg.get("rig_rest_max", REST_MAX))
    shape_max = float(cfg.get("rig_shape_max", SHAPE_MAX))
    try:
        dr = Drawing(svg_text, drag)
        defs = dr.defs()
        tiles = {"torso": dr.only(*dr.torso), "head": dr.only(dr.head), "eye-l": dr.only(dr.ids["eye-l"]),
                 "eye-r": dr.only(dr.ids["eye-r"]), "mouth-closed": dr.only(dr.ids["mouth-closed"])}
        for i in dr.limbs:
            tiles[i] = dr.only(dr.ids[i])
        masks = _sprite(tiles, defs)
        arms, limbs = {}, {}
        for k in "lr":
            name = f"arm-{k}"
            limbs[k] = Limb(name, masks[name], dr.pivot(name), dr.hand_hint(name))
            arms[k] = _measure_arm(limbs[k])
        # One arm is the model for both when they are the same arm drawn twice: the one whose hand is a plain hand
        # (the other may hold a phone or a stick, which hides where its wrist is).
        la, lb = (arms[k]["upper"] + arms[k]["fore"] for k in "lr")
        if abs(la - lb) / max(la, lb) <= 0.14:
            model = "l" if arms["l"]["hand_clean"] or not arms["r"]["hand_clean"] else "r"
            other = "r" if model == "l" else "l"
            m = arms[model]
            if m["upper"] + m["fore"] + 2 <= arms[other]["t_end"]:
                plain = arms[other]["hand_clean"]                  # judged where its own wrist was found
                arms[other] = _measure_arm(limbs[other], like={"upper": m["upper"], "fore": m["fore"], "palm_len": m["palm_len"]})
                arms[other]["hand_clean"] = arms[other]["hand_clean"] and plain
        for k in "lr":
            res["notes"] += list(dict.fromkeys(arms[k]["notes"]))
        legs, leg_fail = None, None
        if dr.has_legs:
            try:
                legs = {k: _measure_leg(Limb(f"leg-{k}", masks[f"leg-{k}"], dr.pivot(f"leg-{k}"))) for k in "lr"}
            except Fail as e:
                leg_fail = str(e)
        shoulder_y = (arms["l"]["S"][1] + arms["r"]["S"][1]) / 2
        arm_len = (arms["l"]["upper"] + arms["l"]["fore"] + arms["r"]["upper"] + arms["r"]["fore"]) / 2
        if dr.has_legs:
            hip_y = (dr.pivot("leg-l")[1] + dr.pivot("leg-r")[1]) / 2
        else:
            wrist_y = (arms["l"]["W"][1] + arms["r"]["W"][1]) / 2
            span = dr.ground[1] - shoulder_y
            hip_y = min(max(wrist_y - 0.075 * arm_len, shoulder_y + 0.3 * span), shoulder_y + 0.6 * span)
        if hip_y - shoulder_y < 50:
            raise Fail(f"only {hip_y - shoulder_y:.0f} units between the shoulders and the hips: there is no torso to bend")
        torso = _torso(dr, masks["torso"], shoulder_y, hip_y)
        neck = dr.pivot("head")
        anchors = _head_anchors(masks, neck, profile)
        head_w, head_h = anchors.pop("_width"), anchors.pop("_height")
        if torso["radius"] < 0.8 * torso["full_radius"]:
            res["notes"].append("the torso is not a plain column at the waist: the disc that hides the bend is smaller than the body, a strong lean will show a gap")

        # ---- parts
        clips, parts = [], {"seat": "", "watch": ""}
        cx, wy = torso["waist"]
        clips.append(f'<clipPath id="rc-chest"><rect x="-900" y="-900" width="2400" height="{_r(wy + 900)}"/></clipPath>')
        clips.append(f'<clipPath id="rc-pelvis"><rect x="-900" y="{_r(wy)}" width="2400" height="1900"/></clipPath>')
        t_markup = "".join(_ser(e) for e in dr.torso)
        parts["chest"] = f'<g clip-path="url(#rc-chest)">{t_markup}</g>'
        parts["pelvis"] = torso["disc"] + f'<g clip-path="url(#rc-pelvis)">{_strip_ids(t_markup)}</g>'
        if dr.over:
            o_markup = "".join(_ser(e) for e in dr.over)
            parts["chest_over"] = f'<g clip-path="url(#rc-chest)">{o_markup}</g>'
            parts["pelvis_over"] = f'<g clip-path="url(#rc-pelvis)">{_strip_ids(o_markup)}</g>'
        under = "".join(_ser(e) for e in dr.outside_under) + "".join(_ser(e) for e in dr.under)
        shadow = {"cx": dr.ground[0], "cy": dr.ground[1] + 2, "rx": 0, "ry": 0, "fill": "none"}
        sh = dr.shadow_el
        if sh is not None:
            plain = re.fullmatch(r"#[0-9a-fA-F]{6}", sh.get("fill") or "") and not sh.get("opacity") and not sh.get("transform")
            if plain:
                shadow = {"cx": float(sh.get("cx")), "cy": float(sh.get("cy")), "rx": float(sh.get("rx")), "ry": float(sh.get("ry")), "fill": sh.get("fill")}
            else:
                under = _ser(sh) + under
        if under:
            parts["under"] = under
        top = "".join(_ser(e) for e in dr.top) + "".join(_ser(e) for e in dr.outside_top)
        if top:
            parts["top"] = top
        parts["head"] = _head_markup(dr)
        if dr.drag:
            parts["drag"] = [{"id": e.get("id") or "", "frame": "chest" if (_nums(e.get("data-pivot")) or [0, 0])[1] < wy else "pelvis",
                              "layer": layer, "markup": _ser(e)} for e, layer in dr.drag]
            res["notes"].append("floppy parts drawn apart from the torso and swung by the kit: "
                                + ", ".join(f"{d['id']} (on the {d['frame']})" for d in parts["drag"]))

        rig_arms, hands, hand_notes = {}, {}, {}
        for k in "lr":
            a = arms[k]
            el = dr.ids[f"arm-{k}"]
            dF = Limb._unit((a["W"][0] - a["E"][0], a["W"][1] - a["E"][1]))
            clips.append(f'<clipPath id="rc-hand-{k}"><polygon points="{_half_plane(a["W"], dF)}"/></clipPath>')
            inner = "".join(_ser(c) for c in el)
            if el.get("transform"):
                inner = f'<g transform="{el.get("transform")}">{inner}</g>'
            own = (f'<g transform="rotate({_r(-a["p2"], 3)}) translate({_r(-a["W"][0])} {_r(-a["W"][1])})">'
                   f'<g clip-path="url(#rc-hand-{k})">{inner}</g></g>')
            if a["hand_clean"] and _is_skin(a["hand_color"]):
                hands[k] = _hand_shapes(a["hand_color"], a["stroke"], max(0.6, min(1.6, a["hand_w"] / 30)), k == "r", own)
                hand_notes[k] = "drawn hand at rest; fist, point, open and hold made in its colour and size"
            else:
                hands[k] = {"rest": {"back": own, "front": ""}}
                why = "it holds something or is not one plain shape" if not a["hand_clean"] else "it is not skin-coloured (a glove, a robot hand)"
                hand_notes[k] = f"the drawn hand is kept in every gesture: {why}"
            first, last = a["runs"][0], a["runs"][-1]
            rig_arms[k] = {
                "shoulder": [_r(a["S"][0]), _r(a["S"][1])], "upper": _r(a["upper"]), "fore": _r(a["fore"]), "palm": _r(a["palm_len"]),
                "width": [first["w0"], first["w1"], last["w0"], last["w1"]],
                "colors": {"upper": first["color"], "fore": last["color"], "cuff": first["color"]}, "cuff": {"rx": 0, "ry": 0},
                "sleeve_u": 1.0, "fore_u": 1.0, "rest": a["rest"], "runs": a["runs"],
            }
            if a["stroke"]:
                rig_arms[k]["stroke"] = a["stroke"]
            if dr.arm_layer[k] != "mid":
                rig_arms[k]["layer"] = dr.arm_layer[k]
        parts["hands"] = hands
        for k in "lr":
            if hands[k].keys() != hands["l" if k == "r" else "r"].keys():
                res["notes"].append("the two hands differ: one changes shape in gestures, the other keeps its drawn shape")
                break
        res["notes"] += [f"hand {k}: {hand_notes[k]}" for k in "lr" if "kept" in hand_notes[k]]

        hand_w = min(arms["l"]["hand_w"], arms["r"]["hand_w"])       # the emptier hand shows how big a hand is
        for k in "lr":
            a = arms[k]
            if a["spread"] > HELD_MAX * hand_w and not cfg.get("rig_allow_held"):
                res["problems"].append(
                    f"the {'left' if k == 'l' else 'right'} hand holds a long or big thing drawn inside arm-{k} (it reaches {a['spread']:.0f} units from the palm): "
                    "it would swing with the hand, across the face and through the floor. Draw it as a separate prop")
        la, lb = arms["l"]["upper"] + arms["l"]["fore"], arms["r"]["upper"] + arms["r"]["fore"]
        if abs(la - lb) / max(la, lb) > ARM_MATCH:
            res["problems"].append(f"left and right arm do not match: {la:.0f} and {lb:.0f} units from shoulder to wrist")

        pelvis = [_r(cx), _r(hip_y)]
        nominal = {}
        for k in "lr":
            hx = cx - SGN[k] * 0.43 * torso["hip_half"]
            ay = dr.ground[1] - 27
            nominal[k] = {"hip": [_r(hx), _r(hip_y)], "thigh": _r((ay - hip_y) / 2), "shin": _r((ay - hip_y) / 2), "ankle": [_r(hx), _r(ay)],
                          "width": [0, 0, 0], "color": "none", "rest": {"hip": 0, "knee": 0, "ankle": 0}, "knee_tint": "none", "drawn": True}

        def base() -> dict:
            return {"id": cid or "character", "view": view, "made_by": "reelgen/rig_convert.py", "viewbox": list(VB),
                    "ground": [_r(dr.ground[0]), _r(dr.ground[1])], "pelvis": pelvis, "waist": torso["waist"],
                    "neck": [_r(neck[0]), _r(neck[1])], "head": anchors, "softness": {"arm": 0.5, "leg": 0.34},
                    "arms": copy.deepcopy(rig_arms), "watch": None, "shadow": dict(shadow), "hand_notes": hand_notes,
                    "reach_scale": reach_scale, "anchors": spots}

        # how the library's offsets stretch on this body, and where a hand rests on the hip
        leg_len = (legs["l"]["thigh"] + legs["l"]["shin"]) if legs else (nominal["l"]["thigh"] + nominal["l"]["shin"])
        s_leg = leg_len / R.library()["authored"]["leg"]
        hw, hh = head_w / REF["head_w"], head_h / REF["head_h"]
        tw = torso["full_radius"] / REF["torso_half"]
        hand = (arms["l"]["hand_w"] + arms["r"]["hand_w"]) / 2 / REF["hand_w"]
        lib_head = R.library()["spots"]["head"]                    # the library's "hand on the head": dx, dy from head_top
        top = anchors["head_top"]
        down = hh
        for _ in range(12):
            ok_ = all(math.dist(arms[k]["S"], (top[0] - SGN[k] * lib_head["dx"] * hw, top[1] + lib_head["dy"] * down))
                      <= 0.985 * (arms[k]["upper"] + arms[k]["fore"] + arms[k]["palm_len"]) for k in "lr")
            if ok_ or lib_head["dy"] * down >= 0.62 * head_h:
                break
            down += 0.08 * hh
        if down > hh:
            res["notes"].append("the arms do not reach the top of the head: \"hands on head\" holds the sides of the head, lower down")
        reach_scale = {"head_top": [_r(hw / s_leg, 3), _r(down / s_leg, 3)], "head": [_r(hw / s_leg, 3), _r(hh / s_leg, 3)],
                       "chin": [_r(hw / s_leg, 3), _r(hh / s_leg, 3)], "ear_l": [_r(hw / s_leg, 3)] * 2, "ear_r": [_r(hw / s_leg, 3)] * 2,
                       "chest": [_r(tw / s_leg, 3), 1.0], "hand_l": [_r(hand / s_leg, 3)] * 2, "hand_r": [_r(hand / s_leg, 3)] * 2}
        wrist_y = (arms["l"]["W"][1] + arms["r"]["W"][1]) / 2
        rest_y = min(hip_y, wrist_y - 0.12 * arm_len)              # hips lower than the hands hang cannot be touched
        el_, er_ = torso["edges"](rest_y)
        inset = REF["hip_inset"] * min(1.3, (er_ - el_) / 2 / 58)
        spots = {"hip_l": [_r(el_ + inset + 22 * s_leg), _r(rest_y + 4 * s_leg), "pelvis"],
                 "hip_r": [_r(er_ - inset - 22 * s_leg), _r(rest_y + 4 * s_leg), "pelvis"]}

        cands: dict[str, dict] = {}
        if legs:
            rig = base()
            p = dict(parts)
            feet, rl = {}, {}
            for k in "lr":
                g, el = legs[k], dr.ids[f"leg-{k}"]
                clips.append(f'<clipPath id="rc-foot-{k}"><polygon points="{_half_plane(g["A"], g["d"])}"/></clipPath>')
                inner = "".join(_ser(c) for c in el)
                if el.get("transform"):
                    inner = f'<g transform="{el.get("transform")}">{inner}</g>'
                feet[k] = f'<g transform="translate({_r(-g["A"][0])} {_r(-g["A"][1])})"><g clip-path="url(#rc-foot-{k})">{inner}</g></g>'
                main = max(g["runs"], key=lambda rn: rn["u1"] - rn["u0"])["color"]
                rl[k] = {"hip": [_r(g["H"][0]), _r(g["H"][1])], "thigh": _r(g["thigh"]), "shin": _r(g["shin"]),
                         "ankle": [_r(g["A"][0]), _r(g["A"][1])], "width": [_r(max(4, w), 1) for w in g["width"]], "color": main,
                         "rest": g["rest"], "knee_tint": _shade(main, 1.1), "runs": g["runs"]}
                if g["stroke"]:
                    rl[k]["stroke"] = g["stroke"]
            p["feet"] = feet
            rig["legs"], rig["pelvis"] = rl, [_r((rl["l"]["hip"][0] + rl["r"]["hip"][0]) / 2), _r(hip_y)]
            rig["parts"] = p
            cands["legs"] = rig
        # arms only: the lower body stays as drawn (legs, if the drawing has leg groups, keep their ids)
        rig = base()
        p = dict(parts)
        p["feet"] = {"l": "", "r": ""}
        if dr.has_legs:
            p["seat"] = "".join(_ser(dr.ids[f"leg-{k}"]) for k in "lr")
            for k in "lr":
                hx, hy = dr.pivot(f"leg-{k}")
                nominal[k]["hip"], nominal[k]["ankle"] = [_r(hx), _r(hy)], [_r(hx), _r(dr.ground[1] - 27)]
                nominal[k]["thigh"] = nominal[k]["shin"] = _r((dr.ground[1] - 27 - hy) / 2)
        rig["legs"], rig["legless"], rig["parts"] = nominal, True, p
        cands["arms"] = rig
        for rg in cands.values():
            rg["parts"]["defs"] = defs + "".join(clips)

        # ---- the rig at rest against the drawing
        drawn = _node({"rigs": cands})
        if drawn["errors"]:
            raise Fail("hose.js could not draw the rig: " + "; ".join(drawn["errors"])[:240])
        original = "".join(_ser(k) for k in dr.root if _tag(k) != "defs")
        diffs = rest_difference(original, {n: drawn["rest"][n] for n in cands}, defs)
        small = {i: (masks[i][::K, ::K, 3] > 127) for i in dr.limbs}                 # each limb's own area, 1 px per unit
        for n in diffs:
            diffs[n]["limbs"] = {i: float((diffs[n]["map"] & m).sum() / max(1, m.sum())) for i, m in small.items()}
        limb_max = float(cfg.get("rig_limb_max", LIMB_MAX))

        def passes(n: str) -> bool:
            d = diffs[n]
            mine = [v for i, v in d["limbs"].items() if i.startswith("arm") or n == "legs"]
            return d["rest"] <= rest_max and d["shape"] <= shape_max and max(mine, default=0) <= limb_max

        pick = next((n for n in ("legs", "arms") if n in diffs and passes(n)), None)
        if pick is None:
            pick = min(diffs, key=lambda n: diffs[n]["rest"])
            d = diffs[pick]
            worst = max(((v, i) for i, v in d["limbs"].items() if i.startswith("arm") or pick == "legs"), default=(0, ""))
            if d["rest"] > rest_max or d["shape"] > shape_max:
                res["problems"].append(
                    f"the rig at rest does not reproduce the drawing: {100 * d['rest']:.2f} % of the picture differs (limit {100 * rest_max:.1f} %), "
                    f"outline {100 * d['shape']:.2f} % (limit {100 * shape_max:.1f} %)")
            if worst[0] > limb_max:
                res["problems"].append(
                    f"{worst[1]} loses its look as a rubber-hose limb: {100 * worst[0]:.0f} % of it differs from the drawing at rest "
                    f"(limit {100 * limb_max:.0f} %); a hose is flat colour in stretches, it cannot carry stripes, a second tone or a pattern along the limb")
        rig = cands[pick]
        res["rest_diff"], res["shape_diff"] = round(diffs[pick]["rest"], 5), round(diffs[pick]["shape"], 5)
        res["limb_diff"] = {i: round(v, 3) for i, v in diffs[pick]["limbs"].items()}
        res["legs"] = pick == "legs"
        if dr.has_legs and pick != "legs":
            why = leg_fail or (f"with rigged legs {100 * diffs['legs']['rest']:.2f} % of the picture differed at rest" if "legs" in diffs else "")
            res["notes"].append(f"legs are kept as drawn (arms-only rig): {why}")
        if not dr.has_legs:
            res["notes"].append("no leg groups in the drawing: arms-only rig, the lower body stays as drawn")

        # ---- every pose of the kit's library, with the real runtime
        table = R.poses_for(rig)
        if not profile:                  # a profile has no body spots of the front's kind; it checks its walk instead
            for sp in R.spot_names():
                for h in "lr":
                    table[f"spot {sp} {h}"] = {"from": R.STANCE, **R.spot_reach(sp, h, rig)}
        job = {"rigs": {"x": rig}, "check": "x", "poses": table}
        if profile and res_legs_ok(rig):
            job["walk"] = dict(WALK_CHECK)
        checked = _node(job)
        res["poses"] = checked["poses"]
        for name, v in checked["poses"].items():
            if "error" in v:
                res["problems"].append(f"pose {name} does not solve: {v['error']}")
                continue
            if name.startswith("walk "):
                bad = sorted({w for w in v.get("why") or [] if "foot" in w or "knee" in w})
                if bad:
                    res["problems"].append(f"the walk at {name[5:]}: " + "; ".join(bad))
                continue
            far = {h: m for h, m in (v.get("miss") or {}).items() if m > REACH_MAX}
            if far:
                # seen from the side a gesture is the front's body language turned forward, not a spot to land on: a
                # hand that falls short there is worth a note; the walk is what a profile rig must get right
                (res["notes"] if profile else res["problems"]).append(
                    f"pose {name}: " + ", ".join(f"the {('left' if h == 'l' else 'right')} hand ends {m:.0f} units from its target" for h, m in far.items()))
        short = [(n, m) for n, v in checked["poses"].items() for m in (v.get("miss") or {}).values() if m > REACH_MAX]
        if not profile and len(short) >= 4 and max(m for _, m in short) > 30:      # not one awkward pose: the arms are too short
            spots = sorted({n.replace("spot ", "").rsplit(" ", 1)[0] if n.startswith("spot ") else n.rsplit("_", 1)[0] if n[-2:] in ("_l", "_r") else n for n, _ in short})
            first = next(i for i, p_ in enumerate(res["problems"]) if p_.startswith("pose "))
            res["problems"].insert(first, f"the arms are too short for this body: in {len({n for n, _ in short})} of the library's poses the hand cannot get to its spot "
                                          f"({', '.join(spots)}), by up to {max(m for _, m in short):.0f} units")
        swing = [e.get("id") for e in dr.root.iter() if e.get(DRAG_ATTR) is not None and e.get("id")]
        res["problems"] += _contract(drawn["rest"][pick + "/kit"], res["legs"], rig, swing)
        res["draft"] = rig
        res["ok"] = not res["problems"]
        res["rig"] = rig if res["ok"] else None
    except Fail as e:
        res["problems"].append(str(e))
    return res


def _contract(markup: str, legs: bool, rig: dict, swing: list[str] | None = None) -> list[str]:
    """The ids the kit looks up, as the kit mounts the rig (prefix + id, body group named "body")."""
    out = []
    ids = re.findall(r'\bid="([^"]+)"', markup)
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        out.append("ids used twice in the rigged character: " + ", ".join(dup[:6]))
    need = ["body", "head", *FACE_IDS, "arm-l", "arm-r", "hand-l-held", "hand-r-held"] + (["leg-l", "leg-r"] if legs else [])
    missing = [i for i in need if f"x1-{i}" not in ids]
    if missing:
        out.append("the rigged character lacks the ids " + ", ".join(missing))
    if not all(f'id="{i}"' in rig["parts"]["head"] for i in FACE_IDS):
        out.append("parts.head does not carry the face ids")
    for i in swing or []:         # every floppy group the kit is to swing: once, whole, with its data-drag
        n = len(re.findall(r'<g\b[^>]*\bid="x1-' + re.escape(i) + r'"[^>]*\bdata-drag=', markup))
        if n != 1:
            out.append(f"the floppy part {i} is in the rigged character {n} times with its data-drag (it must be exactly once)")
    return out


# ---------------------------------------------------------------- library command
def cast_svg(folder: Path) -> Path | None:
    """The standing front drawing of a library character."""
    p = folder / f"{folder.name}.svg"
    if p.is_file():
        return p
    try:
        prev = json.loads((folder / "item.json").read_text(encoding="utf-8")).get("preview") or ""
        p = folder / prev.split("/")[-1]
        return p if p.is_file() and p.suffix == ".svg" else None
    except (OSError, ValueError):
        return None


def report_of(res: dict) -> dict:
    return {"ok": res["ok"], "rest_diff": res["rest_diff"], "shape_diff": res.get("shape_diff"), "legs": res["legs"],
            "problems": res["problems"], "notes": res["notes"]}


def rig_library(ids: list[str], cfg: dict, force: bool = False, log=print) -> dict[str, dict]:
    """Rig library characters: writes hose.json (only when the rig passes), rig_sheet.png and rig_report.json into
    library/cast/<id>/. A hose.json that this converter did not make (Arjun's is hand-tuned) is never overwritten."""
    out = {}
    for cid in ids:
        folder = ROOT / "library/cast" / cid
        src = cast_svg(folder) if folder.is_dir() else None
        if src is None:
            out[cid] = {"ok": False, "problems": [f"no drawing found in library/cast/{cid}"], "notes": [], "rest_diff": 1.0, "legs": False}
            log(f"{cid}: no drawing found")
            continue
        hose, rep = folder / "hose.json", folder / "rig_report.json"
        if hose.is_file():
            try:
                mine = json.loads(hose.read_text(encoding="utf-8")).get("made_by") == "reelgen/rig_convert.py"
            except (OSError, ValueError):
                mine = False
            if not mine:
                log(f"{cid}: has a hand-made hose.json, left alone")
                out[cid] = {"ok": True, "skipped": "hand-made hose.json", "problems": [], "notes": [], "rest_diff": 0.0, "legs": True}
                continue
            if not force and rep.is_file():
                out[cid] = json.loads(rep.read_text(encoding="utf-8"))
                log(f"{cid}: already rigged (use --force to redo)")
                continue
        out[cid] = rig_folder(folder, src.read_text(encoding="utf-8"), cfg, cid=cid, source=str(src.relative_to(ROOT)))
        if out[cid]["ok"]:
            log(f"{cid}: rigged ({'arms and legs' if out[cid]['legs'] else 'arms only'}), rest difference {100 * out[cid]['rest_diff']:.2f} %")
        else:
            log(f"{cid}: not rigged: {out[cid]['problems'][0]}")
    return out


def rig_folder(folder: Path, svg_text: str, cfg: dict | None, *, cid: str, source: str | None = None, sheet: bool = True) -> dict:
    """Rig one character drawing into `folder`: rig_report.json always; hose.json (stamped with the drawing it was
    made from) and rig_sheet.png only when the rig passes. A failed or impossible conversion is a report, never an
    error, and removes a rig this converter made for an earlier drawing. Returns the report."""
    hose, sheet_png = folder / "hose.json", folder / "rig_sheet.png"
    try:
        res = convert(svg_text, cfg, cid=cid)
    except Exception as e:   # noqa: BLE001 - a drawing we cannot measure must not break whoever drew it
        res = {"ok": False, "rig": None, "rest_diff": 1.0, "shape_diff": None, "legs": False,
               "problems": [f"the drawing could not be measured: {e}"], "notes": []}
    report = report_of(res)
    (folder / "rig_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    if res["ok"]:
        if source:
            res["rig"]["source"] = source
        hose.write_text(json.dumps(R.stamp(res["rig"], svg_text), indent=1), encoding="utf-8")
        script = ROOT / "scripts/rig_sheet.py"
        if sheet and script.is_file():
            subprocess.run([sys.executable, str(script), str(hose), str(sheet_png)], capture_output=True, text=True, check=False, cwd=str(ROOT))
    else:
        hose.unlink(missing_ok=True)               # a rig made for an earlier drawing, or one that no longer passes
        sheet_png.unlink(missing_ok=True)
    return report
