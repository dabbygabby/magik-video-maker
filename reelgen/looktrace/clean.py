"""Clean a reference screenshot: keep the art area and repaint the phone app's interface that lies over it.

    from reelgen.looktrace.clean import clean_reference
    info = clean_reference(Path("ref_1.png"), out_dir, name="1")      # writes 1_clean.png, 1_ui_mask.png, 1_ui.json

    python -m reelgen.looktrace.clean <png> <out_dir>                   # quick run, name = the file's stem

How it works (measured in experiments/looks_v3/trace/REPORT.md):

1. Art area, no model: the app's bar under the video ("Add comment...") is a run of rows at the bottom, each
   almost one colour across the whole width, whose colour jumps at the art's edge. It is cut only when step 2 finds an interface, so a picture that is just art is
   never cropped.
2. One Jev request on the picture: a presence check and a box per interface element. An element counts when it is
   present, its box is confident and it sits where an app puts it (status bar at the very top, icon column on the
   right edge, account row low on the left). No status bar and fewer than three other elements = no interface: the
   picture comes back unchanged after that one request.
3. Up to three more requests, one per group (top strip, right column, bottom strip), each on a close crop with one
   question per small thing: Jev's boxes move in 1 % steps of the image it sees and a question that names two things
   boxes only the first.
4. Jev's boxes are pointers, not masks (9 of 25 clipped their icon). Icons and counts are repainted only where the
   picture is white (whiter than halfway between the local ground and pure white, never below 200 or above 245)
   and thin like a stroke: the white pixels inside a box are followed along connected white pixels a little way
   outside it, and a count is looked for right under its icon whether or not Jev boxed it. Photos, buttons and faint
   text are repainted as whole boxes. Three layout rules cover what boxes miss: the status bar is one band across
   the width, the tab words are one band mirrored about the middle of the screen (the second, fainter word cannot be
   boxed), the account row is one band around its members.
5. Each hole pixel is interpolated between the nearest known pixels left/right and above/below, trusting the
   direction whose two ends agree, then softened. No model. Texture under an icon (halftone, dither) is not rebuilt.

Burned-in captions are the reel's own picture, not the app's interface: they are recorded in the json
(`"repainted": false`) and left alone. Whatever was seen but could not be trusted is listed under `"missed"`.
All boxes in the json are in pixels of the clean picture.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from reelgen.looktrace import jev

MAX_REQUESTS = 10          # hard cap per picture; the normal path uses 4
PRESENT = 0.5              # noul at or above this = the element is there
MIN_CONF = 0.3             # box confidence below this = not trusted
SURE = 0.6                 # a box this confident is repainted whole when no white glyph is found in it
WHITE = 245                # min(R, G, B) of app glyphs on light ground: paper stays below it (measured max 243)
WHITE_DARK = 200           # the same on dark ground, where thin or JPEG-compressed digits never reach 245
NOTE = ("`pic` is part of a phone screenshot of a short-video app; `region` is where it sits in the screenshot, "
        "in pixels (left, top, right, bottom).")

# id, group, presence question, what to box, zone the box's centre must lie in (x0, y0, x1, y1 as fractions)
ELEMENTS = [
    ("status_bar", "top", "Is there a phone status bar (clock, signal, wifi, battery) drawn over the top of `pic`?",
     "the phone status bar at the very top of `pic`: one box from the clock on the left to the battery on the right",
     (0, 0, 1, 0.08)),
    ("back_arrow", "top", "Is there a white back arrow icon ('<') near the top left of `pic`?",
     "the white back arrow icon ('<') near the top left of `pic`", (0, 0, 0.35, 0.17)),
    ("plus_icon", "top", "Is there a white plus icon ('+') near the top right of `pic`?",
     "the white plus icon ('+') near the top right of `pic`", (0.65, 0, 1, 0.17)),
    ("search_icon", "top", "Is there a white magnifying-glass search icon near the top right of `pic`?",
     "the white magnifying-glass search icon near the top right of `pic`", (0.65, 0, 1, 0.17)),
    ("tabs_text", "top", "Is there white app navigation text such as 'Reels' or 'Friends' near the top centre of `pic`?",
     "the white app navigation words near the top centre of `pic` (such as 'Reels' and 'Friends'), all of them in one box",
     (0, 0, 1, 0.17)),
    ("like", "right", "Is there a white heart (like) icon with a number under it on the right edge of `pic`?",
     "the white heart icon on the right edge of `pic` together with the number under it", (0.75, 0.2, 1, 1)),
    ("comment", "right", "Is there a white speech-bubble (comment) icon with a number under it on the right edge of `pic`?",
     "the white speech-bubble icon on the right edge of `pic` together with the number under it", (0.75, 0.2, 1, 1)),
    ("repost", "right", "Is there a white repost icon (two arrows forming a loop) on the right edge of `pic`?",
     "the white repost icon (two arrows forming a loop) on the right edge of `pic`, with the number under it if it has one",
     (0.75, 0.2, 1, 1)),
    ("send", "right", "Is there a white paper-plane (send) icon on the right edge of `pic`?",
     "the white paper-plane icon on the right edge of `pic` together with the number under it", (0.75, 0.2, 1, 1)),
    ("save", "right", "Is there a white bookmark (save) icon on the right edge of `pic`?",
     "the white bookmark icon on the right edge of `pic`, with the number under it if it has one", (0.75, 0.2, 1, 1)),
    ("more", "right", "Is there a small white menu icon made of two short horizontal lines at the bottom right of `pic`?",
     "the small white icon made of two short horizontal lines at the bottom right of `pic`", (0.75, 0.2, 1, 1)),
    ("avatar", "bottom", "Is there a round profile photo at the bottom left of `pic`?",
     "the round profile photo (or the overlapping pair of round profile photos) at the bottom left of `pic`", (0, 0.7, 0.8, 1)),
    ("account_text", "bottom", "Is there an account name written next to a profile photo at the bottom left of `pic`?",
     "the account name text next to the profile photo at the bottom left of `pic`, including any small label under it, but not the Follow button",
     (0, 0.7, 0.8, 1)),
    ("follow_button", "bottom", "Is there a 'Follow' button near the bottom of `pic`?",
     "the 'Follow' button near the bottom of `pic`", (0, 0.7, 0.9, 1)),
    ("post_caption", "bottom", "Is there a line of white post-caption text under the account row at the very bottom of `pic`?",
     "the line of white post-caption text at the very bottom of `pic`, under the account row", (0, 0.7, 1, 1)),
    ("video_caption", "caption", "Is there large subtitle text burned into the video in the upper half of `pic`?",
     "the large subtitle text burned into the video in the upper half of `pic`", (0, 0, 1, 1)),
]
# one question per small thing, asked on the group's crop: id, what, how it is repainted
DETAILS = {
    "top": [
        ("clock", "the clock time at the top left of `pic`, together with the small icon right next to it", "band"),
        ("status_icons", "the group of signal bars, wifi and battery icons at the top right of `pic`", "band"),
        ("back_arrow", "the white back arrow icon ('<') on the left of `pic`", "glyph"),
        ("plus_icon", "the white plus icon ('+') on the right of `pic`", "glyph"),
        ("search_icon", "the white magnifying-glass search icon on the right of `pic`", "glyph"),
        ("tab_word_1", "the bright white navigation word near the centre of `pic` (for example 'Reels')", "band"),
        ("tab_word_2", "the fainter second navigation word to the right of the first one near the centre of `pic` (for example 'Friends')", "band"),
    ],
    "right": [
        ("like", "the white heart icon in `pic`", "icon"),
        ("like_count", "the number written directly under the white heart icon in `pic`", "glyph"),
        ("comment", "the white speech-bubble icon in `pic`", "icon"),
        ("comment_count", "the number written directly under the white speech-bubble icon in `pic`", "glyph"),
        ("repost", "the white repost icon (two arrows forming a loop) in `pic`", "icon"),
        ("repost_count", "the number written directly under the white repost icon in `pic`", "glyph"),
        ("send", "the white paper-plane icon in `pic`", "icon"),
        ("send_count", "the number written directly under the white paper-plane icon in `pic`", "glyph"),
        ("save", "the white bookmark icon in `pic`", "icon"),
        ("save_count", "the number written directly under the white bookmark icon in `pic`", "glyph"),
        ("more", "the small white icon made of two short horizontal lines near the bottom of `pic`", "glyph"),
    ],
    "bottom": [
        ("avatar", "the round profile photo (or the overlapping pair of round profile photos) on the left of `pic`", "band"),
        ("account_name", "the account name text (one or two lines) right of the profile photo in `pic`", "band"),
        ("verified_badge", "the small round check-mark badge right after the account name in `pic`", "band"),
        ("follow_button", "the 'Follow' button in `pic`", "band"),
        ("small_label", "the small faint label under the account name in `pic` (for example 'AI content')", "band"),
        ("post_caption", "the line of white post-caption sentence text along the bottom of `pic`", "glyph"),
    ],
}
ZONES = {"top": (0, 0, 1, 0.17), "right": (0.75, 0.2, 1, 1), "bottom": (0, 0.7, 1, 1)}
STATUS, TABS = ("clock", "status_icons"), ("tab_word_1", "tab_word_2")
ACCOUNT = ("avatar", "account_name", "verified_badge", "small_label", "follow_button")


# ------------------------------------------------------------------------------------------------------ art area
def find_art_box(a: np.ndarray) -> list[int]:
    """[x0, y0, x1, y1] of the picture without an app bar under it. Rows are walked up from the bottom while they
    are flat (most pixels within 14 of the row's median colour) and their colour stays close to the row below; the
    art starts where that stops. A band under 3 % or over 30 % of the height is not a bar, and neither is a band
    whose typical row is under 80 % one colour: a real bar measured 0.92-1.0, art with a calm bottom 0.56."""
    H, W = a.shape[:2]
    px = a.astype(np.int16)
    med = np.median(px, axis=1)
    flat = (np.abs(px - med[:, None, :]).max(axis=2) <= 14).mean(axis=1)
    y = H - 1
    while y > 0 and flat[y] >= 0.55 and (y == H - 1 or np.abs(med[y] - med[y + 1]).max() <= 40):
        y -= 1
    band = H - 1 - y
    if band < 0.03 * H or band > 0.30 * H or float(np.median(flat[y + 1:])) < 0.8:
        return [0, 0, W, H]
    return [0, 0, W, y + 1 - max(1, round(2 * W / 1170))]


# ------------------------------------------------------------------------------------------------------- asking
class _Asker:
    """Counts requests, tokens and seconds, and refuses to go past the cap."""

    def __init__(self, ask, cap: int):
        self.ask, self.cap = ask, cap
        self.requests = self.tokens = 0
        self.seconds = 0.0

    def __call__(self, image: Image.Image, region, questions: dict) -> dict | None:
        if self.requests >= self.cap or not questions:
            return None
        self.requests += 1
        t0 = time.time()
        raw = self.ask({"pic": jev.IMG(image), "region": [int(v) for v in region], "note": NOTE}, questions) or {}
        self.seconds += time.time() - t0
        usage = raw.get("usage") or {}
        self.tokens += int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
        return raw.get("answers") or {}


def _read(answers: dict, key: str, size, offset) -> tuple[float, float, list[int] | None]:
    """(presence, confidence, box in art pixels or None) for one element of one answer set."""
    presence = float((answers.get(f"has_{key}") or {}).get("noul") or 0.0)
    a = answers.get(key) or {}
    b = a.get("box")
    if not isinstance(b, dict) or not all(k in b for k in ("left", "top", "right", "bottom")):
        return presence, 0.0, None
    l, t, r, btm = jev.pixels(b, size)
    box = [l + offset[0], t + offset[1], r + offset[0], btm + offset[1]]
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        return presence, 0.0, None
    return presence, float(a.get("confidence") or 0.0), box


def _trusted(presence: float, conf: float) -> bool:
    """Present and boxed with some confidence; or a very confident box whose presence check was only lukewarm
    (on a small JPEG, Jev answered 0.46-0.49 for icons it boxed at 0.75-0.94)."""
    return (presence >= PRESENT and conf >= MIN_CONF) or (presence >= 0.35 and conf >= 0.7)


def _in_zone(box, zone, W: int, H: int) -> bool:
    cx, cy = (box[0] + box[2]) / 2 / W, (box[1] + box[3]) / 2 / H
    return zone[0] <= cx <= zone[2] and zone[1] <= cy <= zone[3]


def _widen(crop, W: int, H: int, max_ratio: float = 4.0):
    """Jev takes 280-1568 px per side, so a crop may be at most ~5.6 times longer than wide: grow the short side
    (staying inside the picture) until long / short <= max_ratio."""
    x0, y0, x1, y1 = crop
    w, h = x1 - x0, y1 - y0
    if h > w * max_ratio:
        need = round(h / max_ratio) - w
        x0 = max(0, x0 - need)
        x1 = min(W, x0 + w + need)
        x0 = max(0, x1 - w - need)
    elif w > h * max_ratio:
        need = round(w / max_ratio) - h
        y0 = max(0, y0 - need // 2)
        y1 = min(H, y0 + h + need)
        y0 = max(0, y1 - h - need)
    return (x0, y0, x1, y1)


# ---------------------------------------------------------------------------------------------------- repainting
def _follow(whiteness: np.ndarray, seed_box, reach: int, stroke: int) -> tuple[np.ndarray, tuple[int, int, int, int], float]:
    """The white pixels inside `seed_box`, followed along connected white pixels up to `reach` px outside it.
    "White" = whiter than halfway between the window's ground (its 75th percentile of min(R, G, B)) and 255,
    kept within WHITE_DARK..WHITE: 245 on paper, 200 on a dark scene. Glyphs are strokes: white areas at least
    `stroke` px thick in both directions (a cloud, a snow bank, a white card in the art) are not glyph.
    Returns (mask of the window, window, share of the followed glyph that was inside the seed box)."""
    H, W = whiteness.shape
    x0, y0, x1, y1 = (max(0, seed_box[0]), max(0, seed_box[1]), min(W, seed_box[2]), min(H, seed_box[3]))
    wx0, wy0, wx1, wy1 = max(0, x0 - reach), max(0, y0 - reach), min(W, x1 + reach), min(H, y1 + reach)
    if wx1 - wx0 < 1 or wy1 - wy0 < 1 or x1 <= x0 or y1 <= y0:
        return np.zeros((max(0, wy1 - wy0), max(0, wx1 - wx0)), dtype=bool), (wx0, wy0, wx1, wy1), 0.0
    wh = whiteness[wy0:wy1, wx0:wx1]
    ground = float(np.percentile(wh, 75))
    win = wh >= min(WHITE, max(WHITE_DARK, ground + 0.5 * (255.0 - ground)))
    if min(win.shape) >= stroke:
        thick = Image.fromarray(win.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(stroke)).filter(ImageFilter.MaxFilter(stroke))
        win = win & ~(np.asarray(thick) > 0)
    cur = np.zeros_like(win)
    cur[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0] = win[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0]
    n_seed = int(cur.sum())
    for _ in range(4 * reach):
        nxt = (np.asarray(Image.fromarray(cur.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0) & win
        if nxt.sum() == cur.sum():
            break
        cur = nxt
    total = int(cur.sum())
    return cur, (wx0, wy0, wx1, wy1), (n_seed / total if total else 0.0)


def _along_rows(a: np.ndarray, hole: np.ndarray):
    """Per hole pixel: the colour interpolated between the nearest known pixels left and right of it on its row,
    how much those two disagree, and how far apart they are."""
    H, W = hole.shape
    idx = np.broadcast_to(np.arange(W)[None, :], (H, W))
    prev = np.maximum.accumulate(np.where(~hole, idx, -1), axis=1)
    nxt = np.minimum.accumulate(np.where(~hole, idx, W)[:, ::-1], axis=1)[:, ::-1]
    has_p, has_n = prev >= 0, nxt < W
    rows = np.arange(H)[:, None]
    cp, cn = a[rows, np.clip(prev, 0, W - 1)], a[rows, np.clip(nxt, 0, W - 1)]
    gap = np.maximum(nxt - prev, 1).astype(np.float32)
    t = ((idx - prev) / gap)[..., None]
    fill = cp * (1 - t) + cn * t
    fill = np.where((has_p & ~has_n)[..., None], cp, fill)
    fill = np.where((~has_p & has_n)[..., None], cn, fill)
    mismatch = np.where(has_p & has_n, np.abs(cp - cn).sum(axis=-1), 400.0)
    return fill, mismatch, gap


def directional_fill(a: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """Fill holes by interpolating across them along rows and along columns, trusting the direction whose two ends
    agree (a vertical edge under an icon continues as an edge instead of becoming a blur), then soften the fill."""
    if not hole.any():
        return a
    H, W = hole.shape
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    # end colours come from a median of the picture (taken at half size: fast, about 10 px wide), so a snow speck
    # or a spark that touches a hole's edge is not smeared across the hole
    small = im.resize((max(1, W // 2), max(1, H // 2)), Image.BILINEAR).filter(ImageFilter.MedianFilter(5))
    soft = np.asarray(small.resize((W, H), Image.BILINEAR), dtype=np.float32)
    grown = np.asarray(Image.fromarray(hole.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(5))) > 0
    src = np.where((grown & ~hole)[..., None], soft, a)          # calmer end colours right next to the holes
    fh, mh, gh = _along_rows(src, hole)
    fv, mv, gv = _along_rows(src.transpose(1, 0, 2), hole.T)
    fv, mv, gv = fv.transpose(1, 0, 2), mv.T, gv.T
    wh = 1.0 / ((mh + 12.0) ** 2 * gh)
    wv = 1.0 / ((mv + 12.0) ** 2 * gv)
    mix = (fh * wh[..., None] + fv * wv[..., None]) / (wh + wv)[..., None]
    res = np.where(hole[..., None], mix, a)
    blur = np.asarray(Image.fromarray(np.clip(res, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.0)), dtype=np.float32)
    return np.where(hole[..., None], blur, a)


# ------------------------------------------------------------------------------------------------------ the step
def _locate(art: Image.Image, origin, asker: _Asker) -> tuple[dict, dict, list[dict], bool]:
    """(coarse elements, detail elements, missed, interface found). Boxes are in art pixels."""
    W, H = art.size
    region = [origin[0], origin[1], origin[0] + W, origin[1] + H]
    q = {}
    for key, _, question, what, _ in ELEMENTS:
        q[f"has_{key}"] = jev.noul(question)
        q[key] = jev.box(what)
    answers = asker(art, region, q) or {}
    coarse, missed = {}, []
    for key, group, _, _, zone in ELEMENTS:
        presence, conf, box = _read(answers, key, (W, H), (0, 0))
        if box is None or not _trusted(presence, conf):
            if presence >= PRESENT:
                missed.append({"id": key, "why": "seen, but its box is not trusted", "presence": round(presence, 2),
                               "confidence": round(conf, 2)})
        elif not _in_zone(box, zone, W, H):
            missed.append({"id": key, "why": "seen, but not where an app puts it: taken as part of the art",
                           "presence": round(presence, 2), "confidence": round(conf, 2), "box": box})
        else:
            coarse[key] = {"group": group, "presence": round(presence, 2), "confidence": round(conf, 2), "box": box}
    ui = [k for k, e in coarse.items() if e["group"] != "caption"]
    found = "status_bar" in coarse or len(ui) >= 3
    details: dict[str, dict] = {}
    if not found:
        return coarse, details, missed, False
    m = round(70 * W / 1170)
    for group in ("top", "right", "bottom"):
        bs = [e["box"] for e in coarse.values() if e["group"] == group]
        if not bs:
            continue
        crop = _widen((max(0, min(b[0] for b in bs) - m), max(0, min(b[1] for b in bs) - m),
                       min(W, max(b[2] for b in bs) + m), min(H, max(b[3] for b in bs) + m)), W, H)
        sub = art.crop(crop)
        q = {}
        for key, what, _ in DETAILS[group]:
            q[f"has_{key}"] = jev.noul(f"Is this in `pic`: {what}?")
            q[key] = jev.box(what)
        answers = asker(sub, [crop[0] + origin[0], crop[1] + origin[1], crop[2] + origin[0], crop[3] + origin[1]], q)
        if answers is None:
            missed.append({"id": f"{group} group", "why": f"request cap of {asker.cap} reached: only the first-pass boxes were used"})
            continue
        for key, _, mode in DETAILS[group]:
            presence, conf, box = _read(answers, key, sub.size, crop[:2])
            if box is None or not _trusted(presence, conf):
                if presence >= PRESENT:
                    missed.append({"id": key, "why": "seen, but its box is not trusted", "presence": round(presence, 2),
                                   "confidence": round(conf, 2)})
            elif not _in_zone(box, ZONES[group], W, H):
                missed.append({"id": key, "why": "seen, but not where an app puts it", "presence": round(presence, 2),
                               "confidence": round(conf, 2), "box": box})
            else:
                details[key] = {"group": group, "mode": mode, "presence": round(presence, 2),
                                "confidence": round(conf, 2), "box": box}
    return coarse, details, missed, True


def _plan(a: np.ndarray, coarse: dict, details: dict, missed: list[dict]) -> tuple[np.ndarray, list[dict]]:
    """The hole mask and the list of what was repainted (and what was only recorded)."""
    H, W = a.shape[:2]
    u = W / 1170
    pad, reach, grow = round(12 * u), max(4, round(30 * u)), 2 * max(2, round(7 * u)) + 1
    whiteness = a.min(axis=2)
    hole = np.zeros((H, W), dtype=bool)
    glyphs = np.zeros((H, W), dtype=np.uint8)           # every followed glyph; widened once at the end
    boxes: list[dict] = []

    def clip(b):
        return [max(0, int(b[0])), max(0, int(b[1])), min(W, int(b[2])), min(H, int(b[3]))]

    def whole(key, box, source, extra=None):
        b = clip(box)
        hole[b[1]:b[3], b[0]:b[2]] = True
        boxes.append({"id": key, "mode": "box", "source": source, "box": b, "repainted": True, **(extra or {})})

    def glyph(key, e, seeds):
        """Repaint the white glyph the seed boxes touch; a confident box with no white in it is repainted whole."""
        px = cover = 0
        for seed in seeds:
            g, (wx0, wy0, wx1, wy1), cov = _follow(whiteness, clip(seed), reach, grow)
            glyphs[wy0:wy1, wx0:wx1] |= (g * 255).astype(np.uint8)
            if seed is seeds[0]:
                cover = cov
            px += int(g.sum())
        info = {"presence": e["presence"], "confidence": e["confidence"]}
        if px:
            boxes.append({"id": key, "mode": "glyph", "source": "jev", "box": clip(e["box"]), "repainted": True,
                          "coverage": round(cover, 2), **info})
        elif e["confidence"] >= SURE:
            p = round(6 * u)
            whole(key, [e["box"][0] - p, e["box"][1] - p, e["box"][2] + p, e["box"][3] + p], "jev", info)
        else:
            missed.append({"id": key, "why": "no white glyph in its box and the box is not confident enough to repaint whole",
                           **info, "box": clip(e["box"])})

    def union(keys, src):
        bs = [src[k]["box"] for k in keys if k in src]
        return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)] if bs else None

    # layout rule 1: the status bar is one band across the whole width
    b = union(STATUS, details) or (coarse["status_bar"]["box"] if "status_bar" in coarse else None)
    if b:
        whole("status_band", [0, b[1] - pad, W, b[3] + pad], "layout")
    # layout rule 2: tab words are centred on the screen, so their band is mirrored about the middle
    b = union(TABS, details) or (coarse["tabs_text"]["box"] if "tabs_text" in coarse else None)
    if b:
        x0 = max(0, min(b[0], W - b[2]) - pad)
        whole("tabs_band", [x0, b[1] - round(8 * u), W - x0, b[3] + round(8 * u)], "layout")
    # layout rule 3: the account row is one band around its members
    b = union(ACCOUNT, details) or union(("avatar", "account_text", "follow_button"), coarse)
    if b:                                              # taller, not wider: art often starts right after the button
        px, py = round(6 * u), round(16 * u)
        whole("account_band", [b[0] - px, b[1] - py, b[2] + px, b[3] + py], "layout")
    banded = set(STATUS + TABS + ACCOUNT)
    for key, e in details.items():
        if key in banded:
            boxes.append({"id": key, "mode": "band", "source": "jev", "box": clip(e["box"]), "repainted": True,
                          "presence": e["presence"], "confidence": e["confidence"]})
            continue
        x0, y0, x1, y1 = e["box"]
        p = round(6 * u)
        seeds = [[x0 - p, y0 - p, x1 + p, y1 + p]]
        if e["mode"] == "icon":                       # its count sits right under it, wider than the icon
            w, h = x1 - x0, y1 - y0
            seeds.append([x0 - round(0.35 * w), y1, x1 + round(0.35 * w), y1 + h])
        glyph(key, e, seeds)
    # elements of a group whose close crop was never asked (request cap): fall back on the first-pass boxes
    asked = {e["group"] for e in details.values()}
    for key, e in coarse.items():
        if e["group"] in ("caption",) or e["group"] in asked or key in ("status_bar", "tabs_text", "avatar", "account_text", "follow_button"):
            continue
        x0, y0, x1, y1 = e["box"]
        p = round(6 * u)
        glyph(key, e, [[x0 - p, y0 - p, x1 + p, y1 + p]])
    if "video_caption" in coarse:
        e = coarse["video_caption"]
        boxes.append({"id": "video_caption", "mode": "none", "source": "jev", "box": clip(e["box"]), "repainted": False,
                      "presence": e["presence"], "confidence": e["confidence"],
                      "why": "burned into the video: part of the reel, not the app's interface"})
    if glyphs.any():
        hole |= np.asarray(Image.fromarray(glyphs).filter(ImageFilter.MaxFilter(grow))) > 0
    return hole, boxes


def clean_reference(src: Path, out_dir: Path, *, name: str, ask=jev.ask) -> dict:
    """Write <name>_clean.png, <name>_ui_mask.png and <name>_ui.json into `out_dir` (see the module docstring).
    Returns {"clean", "mask", "art_box", "repainted", "boxes", "requests", "tokens", "missed", "seconds"}."""
    t0 = time.time()
    src, out_dir = Path(src), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shot = Image.open(src).convert("RGB")
    full = np.asarray(shot)
    candidate = find_art_box(full)
    asker = _Asker(ask, MAX_REQUESTS)
    art = shot.crop(candidate)
    coarse, details, missed, found = _locate(art, candidate[:2], asker)
    if found:
        art_box = candidate
        a = np.asarray(art, dtype=np.float32)
        hole, boxes = _plan(a, coarse, details, missed)
        res = np.clip(directional_fill(a, hole), 0, 255).astype(np.uint8)
    else:                                              # no app interface: the picture is the art, untouched
        art_box = [0, 0, shot.width, shot.height]
        res = full
        hole = np.zeros(full.shape[:2], dtype=bool)
        boxes = []
    clean, mask = out_dir / f"{name}_clean.png", out_dir / f"{name}_ui_mask.png"
    Image.fromarray(res).save(clean)
    Image.fromarray(hole.astype(np.uint8) * 255).save(mask)
    info = {"art_box": [int(v) for v in art_box], "boxes": boxes, "repainted": round(float(hole.mean()), 4),
            "interface": bool(found), "missed": missed, "requests": asker.requests, "tokens": asker.tokens,
            "seconds": round(time.time() - t0, 2), "jev_seconds": round(asker.seconds, 2), "source": src.name}
    (out_dir / f"{name}_ui.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return {"clean": clean, "mask": mask, "art_box": info["art_box"], "repainted": info["repainted"], "boxes": boxes,
            "requests": asker.requests, "tokens": asker.tokens, "missed": missed, "seconds": info["seconds"]}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: python -m reelgen.looktrace.clean <png> <out_dir>")
        return 2
    r = clean_reference(Path(args[0]), Path(args[1]), name=Path(args[0]).stem)
    print(f"{r['clean']}: art {r['art_box']}, repainted {r['repainted'] * 100:.1f}%, {r['requests']} requests, "
          f"{r['tokens']} tokens, {r['seconds']} s")
    for b in r["boxes"]:
        print(f"  {b['id']:16s} {b['mode']:5s} {b['source']:6s} {b['box']}" + ("" if b["repainted"] else "  (left alone)"))
    for m in r["missed"]:
        print(f"  missed {m['id']}: {m['why']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
