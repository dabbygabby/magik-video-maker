"""Step 1: find the phone app's interface over the art with Jev, draw the boxes, and fill them from their surroundings.

    .venv/bin/python experiments/looks_v3/trace/s1_ui.py

Per picture writes  <name>_ui.json  <name>_ui_boxes.png  <name>_ui_mask.png  <name>_clean.png

How it works
  1. presence: one Jev request, a Noul per interface element (all elements in one request);
  2. pass 1: one request, a Box per present element (noul >= 0.5) on the whole picture;
  3. pass 2: three requests, the same Box questions on a close crop of each group (top strip, right column, bottom
     strip), where the icons are 1.5-2x bigger for the model. Kept for the comparison only;
  4. pass 3 (the boxes that are used): three requests on the same crops, but one question per small thing (the heart
     and the number under it are separate; clock and battery are separate), each with its own Noul presence check
     in the same request. A box is used when its noul >= 0.5 and its confidence >= MIN_CONF;
  5. fill. `box` elements are filled whole (+12 px). `glyph` elements are filled only where the picture is pure white
     (min(R,G,B) >= 245: the icons are, the art almost never is): the white pixels inside the box are the seed, the
     seed is grown along connected white pixels up to 30 px outside the box (so a box that clips an icon still
     removes all of it), then widened 7 px for the soft edge and shadow. `coverage` = seed / grown glyph says how
     complete Jev's box was. Each hole pixel is interpolated between the nearest known pixels left/right and
     above/below, trusting the direction whose two ends agree (`directional_fill`), then softened: a plain "fill
     from the surroundings", no model. `<name>_clean_plainfill.png` is the simpler push-pull average for comparison.
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from common import HERE, PICS, art_image, font, jev, jev_ask

# key, presence question, box instruction, fill mode, group
ELEMENTS = [
    ("status_bar", "Is there a phone status bar (clock, signal, wifi, battery) drawn over the top of `pic`?",
     "the phone status bar at the very top of `pic`: one box from the clock on the left to the battery on the right", "box", "top"),
    ("back_arrow", "Is there a white back arrow icon ('<') near the top left of `pic`?",
     "the white back arrow icon ('<') near the top left of `pic`", "glyph", "top"),
    ("plus_icon", "Is there a white plus icon ('+') near the top right of `pic`?",
     "the white plus icon ('+') near the top right of `pic`", "glyph", "top"),
    ("search_icon", "Is there a white magnifying-glass search icon near the top right of `pic`?",
     "the white magnifying-glass search icon near the top right of `pic`", "glyph", "top"),
    ("tabs_text", "Is there white app navigation text such as 'Reels' or 'Friends' near the top centre of `pic`?",
     "the white app navigation words near the top centre of `pic` (such as 'Reels' and 'Friends'), all of them in one box", "box", "top"),
    ("like", "Is there a white heart (like) icon with a number under it on the right edge of `pic`?",
     "the white heart icon on the right edge of `pic` together with the number under it", "glyph", "right"),
    ("comment", "Is there a white speech-bubble (comment) icon with a number under it on the right edge of `pic`?",
     "the white speech-bubble icon on the right edge of `pic` together with the number under it", "glyph", "right"),
    ("repost", "Is there a white repost icon (two arrows forming a loop) on the right edge of `pic`?",
     "the white repost icon (two arrows forming a loop) on the right edge of `pic`, with the number under it if it has one", "glyph", "right"),
    ("send", "Is there a white paper-plane (send) icon on the right edge of `pic`?",
     "the white paper-plane icon on the right edge of `pic` together with the number under it", "glyph", "right"),
    ("save", "Is there a white bookmark (save) icon on the right edge of `pic`?",
     "the white bookmark icon on the right edge of `pic`, with the number under it if it has one", "glyph", "right"),
    ("more", "Is there a small white menu icon made of two short horizontal lines at the bottom right of `pic`?",
     "the small white icon made of two short horizontal lines at the bottom right of `pic`", "glyph", "right"),
    ("avatar", "Is there a round profile photo at the bottom left of `pic`?",
     "the round profile photo (or the overlapping pair of round profile photos) at the bottom left of `pic`", "box", "bottom"),
    ("account_text", "Is there an account name written next to a profile photo at the bottom left of `pic`?",
     "the account name text next to the profile photo at the bottom left of `pic`, including any small label under it, but not the Follow button", "box", "bottom"),
    ("follow_button", "Is there a 'Follow' button near the bottom of `pic`?",
     "the 'Follow' button near the bottom of `pic`", "box", "bottom"),
    ("post_caption", "Is there a line of white post-caption text under the account row at the very bottom of `pic`?",
     "the line of white post-caption text at the very bottom of `pic`, under the account row", "glyph", "bottom"),
    ("video_caption", "Is there large subtitle text burned into the video in the upper half of `pic`?",
     "the large subtitle text burned into the video in the upper half of `pic`", "box", "caption"),
]
# pass 3: one question per small thing, asked on the group's crop. key, what it is, fill mode
DETAILS = {
    "top": [
        ("clock", "the clock time at the top left of `pic`, together with the small icon right next to it", "box"),
        ("status_icons", "the group of signal bars, wifi and battery icons at the top right of `pic`", "box"),
        ("back_arrow", "the white back arrow icon ('<') on the left of `pic`", "glyph"),
        ("plus_icon", "the white plus icon ('+') on the right of `pic`", "glyph"),
        ("search_icon", "the white magnifying-glass search icon on the right of `pic`", "glyph"),
        ("tab_word_1", "the bright white navigation word near the centre of `pic` (for example 'Reels')", "box"),
        ("tab_word_2", "the fainter second navigation word to the right of the first one near the centre of `pic` (for example 'Friends')", "box"),
    ],
    "right": [
        ("like", "the white heart icon in `pic`", "glyph"),
        ("like_count", "the number written directly under the white heart icon in `pic`", "glyph"),
        ("comment", "the white speech-bubble icon in `pic`", "glyph"),
        ("comment_count", "the number written directly under the white speech-bubble icon in `pic`", "glyph"),
        ("repost", "the white repost icon (two arrows forming a loop) in `pic`", "glyph"),
        ("repost_count", "the number written directly under the white repost icon in `pic`", "glyph"),
        ("send", "the white paper-plane icon in `pic`", "glyph"),
        ("send_count", "the number written directly under the white paper-plane icon in `pic`", "glyph"),
        ("save", "the white bookmark icon in `pic`", "glyph"),
        ("save_count", "the number written directly under the white bookmark icon in `pic`", "glyph"),
        ("more", "the small white icon made of two short horizontal lines near the bottom of `pic`", "glyph"),
    ],
    "bottom": [
        ("avatar", "the round profile photo (or the overlapping pair of round profile photos) on the left of `pic`", "box"),
        ("account_name", "the account name text (one or two lines) right of the profile photo in `pic`", "box"),
        ("verified_badge", "the small round check-mark badge right after the account name in `pic`", "box"),
        ("follow_button", "the 'Follow' button in `pic`", "box"),
        ("small_label", "the small faint label under the account name in `pic` (for example 'AI content')", "box"),
        ("post_caption", "the line of white post-caption sentence text along the bottom of `pic`", "glyph"),
    ],
}
MODE = {e[0]: e[3] for e in ELEMENTS}
GROUP = {e[0]: e[4] for e in ELEMENTS}
# what Jev may flag but is part of the art, so it is never filled (the editorial's headline is the look itself)
KEEP = {"paper_editorial_1": {"video_caption"}}
PRESENT = 0.5
MIN_CONF = 0.3
WHITE = 245
PAD = {"box": 12, "glyph": 6}
# Two layout rules on top of Jev's boxes (the boxes alone left the battery tip, a second profile photo and a letter):
# the status bar is filled as one band across the whole width, the account row as one band around its members.
BANDS = {"status_band": ("full_width", ("clock", "status_icons"), 12),
         "account_band": ("union", ("avatar", "account_name", "verified_badge", "small_label", "follow_button"), 16)}
# Boxes added BY HAND where Jev could not box the thing at all (see REPORT.md): the faint second tab word.
MANUAL = {"paper_editorial_1": {"tab_word_2_manual": [556, 176, 836, 262]}}
REACH = 30        # how far outside its box a glyph may be followed
GROW = 15         # MaxFilter size: widens the glyph mask by 7 px
COLOURS = {"top": (255, 210, 0), "right": (0, 230, 255), "bottom": (255, 90, 200), "caption": (120, 255, 120)}


def px(ans: dict, size, offset=(0, 0)) -> list[int]:
    l, t, r, b = jev.pixels(ans["box"], size)
    return [l + offset[0], t + offset[1], r + offset[0], b + offset[1]]


def widen(crop, W: int, H: int, max_ratio: float = 4.0):
    """Jev takes images of 280-1568 px per side, so a crop may be at most ~5.6 times longer than wide: grow the short
    side (staying inside the picture) until long / short <= max_ratio."""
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


def locate(name: str) -> dict:
    im = art_image(name)
    W, H = im.size
    tag = name.split("_")[0]
    r0 = jev_ask(f"{tag}_ui_presence", im, {k: jev.noul(q) for k, q, *_ in ELEMENTS})
    presence = {k: r0["answers"][k]["noul"] for k, *_ in ELEMENTS}
    present = [e for e in ELEMENTS if presence[e[0]] >= PRESENT]
    r1 = jev_ask(f"{tag}_ui_boxes_whole", im, {k: jev.box(b) for k, _, b, *_ in present})
    out = {"size": [W, H], "elements": {}, "requests": [
        {"tag": r["tag"], "latency_s": r["latency_s"], "usage": r["usage"], "questions": r["questions"]} for r in (r0, r1)]}
    for k, *_ in present:
        a = r1["answers"][k]
        out["elements"][k] = {"presence": presence[k], "mode": MODE[k], "group": GROUP[k],
                              "pass1": px(a, (W, H)), "pass1_confidence": a.get("confidence")}
    out["absent"] = {k: presence[k] for k, *_ in ELEMENTS if presence[k] < PRESENT}
    # pass 2 (same wording, close crop) and pass 3 (one question per small thing, with its own presence check)
    out["details"] = {}
    for group in ("top", "right", "bottom"):
        keys = [k for k in out["elements"] if GROUP[k] == group]
        if not keys:
            continue
        bs = [out["elements"][k]["pass1"] for k in keys]
        m = 70
        crop = (max(0, min(b[0] for b in bs) - m), max(0, min(b[1] for b in bs) - m),
                min(W, max(b[2] for b in bs) + m), min(H, max(b[3] for b in bs) + m))
        crop = widen(crop, W, H)
        sub = im.crop(crop)
        note = "`pic` is a close crop of one edge of a phone screenshot of a video app."
        instr = {k: next(e[2] for e in ELEMENTS if e[0] == k) for k in keys}
        r2 = jev_ask(f"{tag}_ui_boxes_{group}", sub, {k: jev.box(instr[k]) for k in keys}, note=note)
        for k in keys:
            a = r2["answers"][k]
            out["elements"][k]["pass2"] = px(a, sub.size, crop[:2])
            out["elements"][k]["pass2_confidence"] = a.get("confidence")
        q3 = {}
        for k, what, _ in DETAILS[group]:
            q3[f"has_{k}"] = jev.noul(f"Is this in `pic`: {what}?")
            q3[k] = jev.box(what)
        r3 = jev_ask(f"{tag}_ui_detail_{group}", sub, q3, note=note)
        for r in (r2, r3):
            out["requests"].append({"tag": r["tag"], "latency_s": r["latency_s"], "usage": r["usage"], "questions": r["questions"]})
        for k, what, mode in DETAILS[group]:
            a = r3["answers"][k]
            present_p = r3["answers"][f"has_{k}"]["noul"]
            conf = a.get("confidence") or 0.0
            out["details"][k] = {"group": group, "mode": mode, "presence": present_p, "confidence": conf,
                                 "box": px(a, sub.size, crop[:2]), "crop": list(crop),
                                 "used": bool(present_p >= PRESENT and conf >= MIN_CONF)}
    cap = out["elements"].get("video_caption")
    if cap:                                   # only seen on the whole picture
        out["details"]["video_caption"] = {"group": "caption", "mode": "box", "presence": cap["presence"],
                                           "confidence": cap["pass1_confidence"], "box": cap["pass1"],
                                           "used": "video_caption" not in KEEP.get(name, set()),
                                           "kept_as_art": "video_caption" in KEEP.get(name, set())}
    return out


def dashed(d: ImageDraw.ImageDraw, box, c, width: int = 2) -> None:
    x0, y0, x1, y1 = box
    for i in range(x0, x1, 16):
        d.line([(i, y0), (min(i + 8, x1), y0)], fill=c, width=width)
        d.line([(i, y1), (min(i + 8, x1), y1)], fill=c, width=width)
    for j in range(y0, y1, 16):
        d.line([(x0, j), (x0, min(j + 8, y1))], fill=c, width=width)
        d.line([(x1, j), (x1, min(j + 8, y1))], fill=c, width=width)


def draw_boxes(name: str, ui: dict) -> None:
    """Solid = pass 3 boxes that are used; dashed = pass 3 boxes that were rejected (absent or low confidence).
    The label is `name presence/confidence`. A second picture shows pass 1 (dashed) against pass 2 (solid)."""
    im = art_image(name).convert("RGB")
    d = ImageDraw.Draw(im)
    f = font(19)
    for k, e in ui["details"].items():
        c = COLOURS[e["group"]] if e["used"] or e.get("kept_as_art") else (255, 60, 60)
        if e["used"]:
            d.rectangle(e["box"], outline=c, width=3)
        else:
            dashed(d, e["box"], c)
        label = f"{k} {e['presence']:.2f}/{e['confidence']:.2f}"
        if e.get("kept_as_art"):
            label += " kept: art"
        elif not e["used"]:
            label += " NOT USED"
        tw = d.textlength(label, font=f)
        bx = e["box"]
        if e["group"] == "right":             # labels to the left of the column so they do not pile up
            lx, ly = bx[0] - tw - 10, bx[1]
        else:
            lx, ly = min(max(4, bx[0]), im.width - tw - 8), (bx[1] - 25 if bx[1] > 30 else bx[3] + 3)
        d.rectangle([lx - 3, ly - 1, lx + tw + 3, ly + 22], fill=(0, 0, 0))
        d.text((lx, ly), label, fill=c, font=f)
    for label, box in list(ui.get("bands", {}).items()) + list(ui.get("manual", {}).items()):
        c = (255, 255, 255)
        dashed(d, box, c, 3)
        text = label + (" (layout rule)" if label in ui.get("bands", {}) else " (BY HAND: Jev failed)")
        tw = d.textlength(text, font=f)
        lx, ly = min(max(4, box[2] - tw - 6), im.width - tw - 8), box[3] + 3
        d.rectangle([lx - 3, ly - 1, lx + tw + 3, ly + 22], fill=(0, 0, 0))
        d.text((lx, ly), text, fill=c, font=f)
    im.save(HERE / f"{name}_ui_boxes.png")

    im = art_image(name).convert("RGB")
    d = ImageDraw.Draw(im)
    for k, e in ui["elements"].items():
        c = COLOURS[e["group"]]
        dashed(d, e["pass1"], c)
        if "pass2" in e:
            d.rectangle(e["pass2"], outline=c, width=4)
        bx = e.get("pass2") or e["pass1"]
        label = f"{k} p1 {e['pass1_confidence']:.2f}" + (f" p2 {e['pass2_confidence']:.2f}" if "pass2" in e else "")
        tw = d.textlength(label, font=f)
        lx = min(max(4, bx[0]), im.width - tw - 8)
        ly = bx[1] - 25 if bx[1] > 30 else bx[3] + 3
        d.rectangle([lx - 3, ly - 1, lx + tw + 3, ly + 22], fill=(0, 0, 0))
        d.text((lx, ly), label, fill=c, font=f)
    im.save(HERE / f"{name}_ui_boxes_pass1_pass2.png")


def push_pull(a: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Fill the pixels where `valid` is False from their surroundings (push-pull pyramid, bilinear pull)."""
    col = a * valid[..., None]
    wgt = valid.astype(np.float32)
    pyr = []
    while True:
        pyr.append((col, wgt))
        if not (wgt == 0).any() or min(wgt.shape) <= 1:
            break
        h, w = wgt.shape
        ph, pw = h % 2, w % 2
        c = np.pad(col, ((0, ph), (0, pw), (0, 0)))
        g = np.pad(wgt, ((0, ph), (0, pw)))
        col = c.reshape((h + ph) // 2, 2, (w + pw) // 2, 2, 3).sum(axis=(1, 3))
        wgt = g.reshape((h + ph) // 2, 2, (w + pw) // 2, 2).sum(axis=(1, 3))
    col, wgt = pyr[-1]
    filled = col / np.maximum(wgt, 1e-6)[..., None]
    for col, wgt in reversed(pyr[:-1]):
        h, w = wgt.shape
        up = np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(filled[..., k]).astype(np.float32), "F")
                                  .resize((w, h), Image.BILINEAR)) for k in range(3)], axis=-1)
        own = col / np.maximum(wgt, 1e-6)[..., None]
        filled = np.where((wgt > 0)[..., None], own, up)
    return filled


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
    agree (so a vertical edge under an icon continues as a vertical edge instead of becoming a blur), then soften
    the filled pixels a little."""
    soft = np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32)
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


def follow_glyph(white: np.ndarray, box, W: int, H: int) -> tuple[np.ndarray, tuple[int, int, int, int], float]:
    """The white pixels inside `box`, followed along connected white pixels up to REACH px outside it.
    Returns (mask of the window, window, coverage = share of the followed glyph that was inside the box)."""
    x0, y0, x1, y1 = box
    p = PAD["glyph"]
    bx0, by0, bx1, by1 = max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p)
    wx0, wy0, wx1, wy1 = max(0, x0 - REACH), max(0, y0 - REACH), min(W, x1 + REACH), min(H, y1 + REACH)
    win = white[wy0:wy1, wx0:wx1]
    seed = np.zeros_like(win)
    seed[by0 - wy0:by1 - wy0, bx0 - wx0:bx1 - wx0] = win[by0 - wy0:by1 - wy0, bx0 - wx0:bx1 - wx0]
    n_seed = int(seed.sum())
    cur = seed
    for _ in range(4 * REACH):
        nxt = (np.asarray(Image.fromarray(cur.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0) & win
        if nxt.sum() == cur.sum():
            break
        cur = nxt
    total = int(cur.sum())
    return cur, (wx0, wy0, wx1, wy1), (n_seed / total if total else 0.0)


def clean(name: str, ui: dict) -> dict:
    im = art_image(name)
    a = np.asarray(im, dtype=np.float32)
    H, W = a.shape[:2]
    white = a.min(axis=2) >= WHITE
    hole = np.zeros((H, W), dtype=bool)
    ui["bands"], banded = {}, set()
    for band, (kind, members, pad) in BANDS.items():
        bs = [ui["details"][k]["box"] for k in members if ui["details"].get(k, {}).get("used")]
        if not bs:
            continue
        x0, y0, x1, y1 = min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)
        box = [0 if kind == "full_width" else max(0, x0 - pad), max(0, y0 - pad),
               W if kind == "full_width" else min(W, x1 + pad), min(H, y1 + pad)]
        ui["bands"][band] = box
        banded.update(members)
        hole[box[1]:box[3], box[0]:box[2]] = True
    ui["manual"] = MANUAL.get(name, {})
    for box in ui["manual"].values():
        hole[box[1]:box[3], box[0]:box[2]] = True
    for k, e in ui["details"].items():
        if not e["used"] or k in banded:
            continue
        x0, y0, x1, y1 = e["box"]
        if e["mode"] == "box":
            p = PAD["box"]
            hole[max(0, y0 - p):min(H, y1 + p), max(0, x0 - p):min(W, x1 + p)] = True
            continue
        glyph, (wx0, wy0, wx1, wy1), cov = follow_glyph(white, e["box"], W, H)
        m = np.zeros((H, W), dtype=np.uint8)
        m[wy0:wy1, wx0:wx1] = glyph * 255
        hole |= np.asarray(Image.fromarray(m).filter(ImageFilter.MaxFilter(GROW))) > 0
        e["coverage"] = round(cov, 3)
        e["glyph_px"] = int(glyph.sum())
    res = directional_fill(a, hole)
    Image.fromarray(np.clip(res, 0, 255).astype(np.uint8)).save(HERE / f"{name}_clean.png")
    plain = np.where(hole[..., None], push_pull(a, ~hole), a)      # the plain fill, kept for the comparison
    Image.fromarray(np.clip(plain, 0, 255).astype(np.uint8)).save(HERE / f"{name}_clean_plainfill.png")
    mask_view = (a * 0.35).astype(np.uint8)
    mask_view[hole] = (255, 40, 200)
    Image.fromarray(mask_view).save(HERE / f"{name}_ui_mask.png")
    return {"hole_share": round(float(hole.mean()), 4)}


def main() -> None:
    for name in PICS:
        ui = locate(name)
        ui.update(clean(name, ui))
        draw_boxes(name, ui)
        (HERE / f"{name}_ui.json").write_text(json.dumps(ui, indent=1))
        print(f"\n{name}: absent on the whole picture: {ui['absent']}; filled {ui['hole_share'] * 100:.1f}% of the picture")
        print("  whole-picture elements (pass 1 = whole picture, pass 2 = close crop, same wording)")
        for k, e in ui["elements"].items():
            print(f"    {k:14s} presence {e['presence']:.2f}  pass1 {e['pass1']} ({e['pass1_confidence']})  pass2 {e.get('pass2')} ({e.get('pass2_confidence')})")
        print("  pass 3 (used for the fill)")
        for k, e in ui["details"].items():
            cov = f"  glyph coverage {e['coverage']:.2f}" if "coverage" in e else ""
            print(f"    {k:14s} presence {e['presence']:.2f}  conf {e['confidence']:.2f}  {'USED' if e['used'] else 'skip'}  {e['mode']:5s} {e['box']}{cov}")
        for r in ui["requests"]:
            print(f"  request {r['tag']:28s} {r['latency_s']:5.2f} s  {r['usage']}")


if __name__ == "__main__":
    main()
