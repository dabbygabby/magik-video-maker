"""A traced subject as a complete drawing, also where something stood in front of it in the screenshot (looks v3).

A clown holds a balloon in front of his chest: cut out alone he has a balloon-shaped hole. This module says what
was in front of what, which of a subject's pixels were hidden, and rebuilds the tidy model with the subject's own
flat shapes carried on across the hidden area where that is safe. Nothing is generated: hidden pixels take the
colour of the nearest visible pixel of the same part, and `tidy.build_model` traces the result.

    overlaps = find_overlaps(clean, subjects, llm=llm, model=model)       # once per screenshot: who is in front
    relations = relate(subjects, overlaps)                                # id -> in_front_of / behind / held_by / ...
    done = complete_subject("r5-clown", subjects, folders, overlaps, out_dir)
    done["model"]        # same shape as tidy.build_model's, some shapes carry "guessed": true
    done["line"]         # "38% was behind the balloon and the gas tank"

`subjects` are the subject rows of ONE screenshot (id, name, kind, box in clean px, parts); `folders` maps a subject
id to the folder `segment.label_parts` wrote for it (crop.png, labels.png, figure.png, labels.json).

How hidden pixels are found (`hidden_parts`):

- The pixels of whatever is in front come from the other subjects' own label maps, moved into this subject's crop.
  A subject without a label map (lettering, a photo) is taken from this subject's `other-subject` answers inside
  its box. A hand in front of the thing it holds is in front although its owner is behind (`front_parts`).
- **Covered**: a pixel of the thing in front is inside this subject's outline when a straight line through it
  reaches visible pixels of the subject on both sides without crossing free background (a chord through the
  occluder, tried in twelve directions). That carries a straight edge on under a hand and joins the two sides of
  a coat under a balloon; it never grows the subject past its own convex outline, so a hidden corner stays cut.
- **Seen through**: a pixel both subjects claim (a leg behind a translucent cloud). Its part is known from this
  subject's own labels; only its colour is not to be trusted.
- A covered pixel takes the part found at both ends of its shortest chord, or the one further back when the ends
  differ. Thin parts, facial features and parts that lie in front of the occluder never grow. Where no part may
  grow the pixel is hidden but left open: transparent in the drawing.

`complete_subject` then runs `tidy.build_model` on completed inputs. Under something narrow (lettering) the hidden
pixels are repainted from the nearest visible pixel of the same part and traced like seen ones, so tones cross it.
Under something wide they are handed to tidy as `extend`: the part's base shape covers them, flat or with the
part's own gradient, and no tone is invented. Every shape is then cut at the hidden area: the piece inside it is a
shape of its own with `"guessed": true`, drawn just under the piece that was seen.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from reelgen.looktrace import segment as sg
from reelgen.looktrace import svgpath as sp
from reelgen.looktrace import tidy

DIRECTIONS = 12                         # chords are tried every 180 / DIRECTIONS degrees
RIM = 3                                 # px at scale 2: the antialiased seam between two subjects belongs to the one in front
SEE_THROUGH = 0.25                      # of a translucent thing's part claimed by the subject too: it shows through that part
NEVER_GROW = ("eyes", "brows", "nose", "mouth", "glasses", "text", "facial-hair")   # kinds too detailed to carry on unseen
# When a subject is flagged "pick another screenshot". Set on five real subjects (experiments/looks_v3/complete):
TOO_HIDDEN = 0.35                       # of the completed subject was not seen in the clear at all
TOO_COVERED = 0.30                      # of it was covered by something solid and had to be guessed
TOO_OPEN = 0.08                         # of it is hidden where nothing could be carried on
TOO_CUT = 0.06                          # of the completed outline: seen pixels end at the thing in front (a limb disappears)
TOO_CHORD = 0.25                        # of the completed outline: a filled area ends in a straight guess (a lost corner)
_NONE = np.iinfo(np.int32).max
_MIXED = 100_000                        # added to a chord's length when its two ends are different parts


# ---- who is in front of whom ---------------------------------------------------------------------------------------
def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S = {"type": "string"}
OVERLAPS_SCHEMA = _obj({"pairs": {"type": "array", "items": _obj({
    "a": _S, "b": _S, "front": _S, "see_through": {"type": "boolean"}, "held_by": _S,
    "front_parts": {"type": "array", "items": _S}, "why": _S})}})


def touching_pairs(subjects: list[dict], grow: float = 0.02) -> list[tuple[str, str]]:
    """Pairs of subjects whose boxes meet (each box grown by `grow` of its size). The background is behind
    everything and is never part of a pair."""
    rows = [s for s in subjects if s.get("kind") != "background"]

    def box(s):
        x0, y0, x1, y1 = (float(v) for v in s["box"])
        mx, my = grow * (x1 - x0) + 2, grow * (y1 - y0) + 2
        return x0 - mx, y0 - my, x1 + mx, y1 + my

    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            p, q = box(a), box(b)
            if min(p[2], q[2]) > max(p[0], q[0]) and min(p[3], q[3]) > max(p[1], q[1]):
                out.append((a["id"], b["id"]))
    return out


def check_overlaps(pairs: list[tuple[str, str]], subjects: list[dict]):
    """A validator for Claude's answer: every asked pair once, `front` and `held_by` one of the two or `none`."""
    wanted = {frozenset(p) for p in pairs}

    def check(data) -> None:
        rows = data.get("pairs") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError("`pairs` must be a list")
        problems, seen = [], set()
        for r in rows:
            key = frozenset((r.get("a"), r.get("b")))
            if key not in wanted:
                continue
            if key in seen:
                problems.append(f"pair {r.get('a')} / {r.get('b')} is answered twice")
            seen.add(key)
            for field in ("front", "held_by"):
                if r.get(field) not in (r.get("a"), r.get("b"), "none"):
                    problems.append(f"pair {r.get('a')} / {r.get('b')}: `{field}` must be one of the two ids or `none`")
            if r.get("held_by") not in ("none", None) and r.get("front") == "none":
                problems.append(f"pair {r.get('a')} / {r.get('b')}: something held overlaps its holder, so `front` cannot be `none`")
        missing = [" / ".join(sorted(k)) for k in wanted - seen]
        if missing:
            problems.append("no answer for " + "; ".join(sorted(missing)))
        if problems:
            raise ValueError("; ".join(problems[:30]))
    return check


def _boxes_picture(im: Image.Image, subjects: list[dict], dest: Path) -> Path:
    from PIL import ImageDraw
    k = min(1.0, sg.SHEET_SIDE / max(im.size), (sg.SHEET_PIXELS / (im.width * im.height)) ** 0.5)
    pic = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS) if k < 1 else im.copy()
    draw = ImageDraw.Draw(pic)
    font = sg._font(15)
    for s in subjects:
        if s.get("kind") == "background":
            continue
        x0, y0, x1, y1 = (v * k for v in s["box"])
        draw.rectangle([x0, y0, x1, y1], outline=(0, 255, 255), width=2)
        l, t, r, b = draw.textbbox((0, 0), s["id"], font=font)
        draw.rectangle([x0, y0, x0 + (r - l) + 8, y0 + (b - t) + 8], fill=(0, 0, 0))
        draw.text((x0 + 4 - l, y0 + 4 - t), s["id"], font=font, fill=(255, 255, 255))
    pic.save(dest, "PNG")
    return dest


def find_overlaps(clean: Path, subjects: list[dict], *, llm, model: str) -> list[dict]:
    """Who is in front of whom in one screenshot: one Claude call (prompt `studio_trace_overlaps`), none when no two
    boxes meet.

    Returns one entry per pair that really overlaps: `{"front": id, "behind": id, "see_through": bool (the one in
    front is translucent: the other shows through it), "held_by": id | None, "front_parts": [part ids of `behind`
    that lie in front of `front`: the hand around what it holds], "why": str}`. Pairs Claude calls `none` (side by
    side) are left out.
    """
    pairs = touching_pairs(subjects)
    if not pairs:
        return []
    by_id = {s["id"]: s for s in subjects}
    im = Image.open(clean).convert("RGB")
    w, h = im.size
    lines = []
    for s in subjects:
        if s.get("kind") == "background":
            continue
        x0, y0, x1, y1 = s["box"]
        parts = ", ".join(f"`{p['id']}`" for p in s.get("parts") or []) or "none listed"
        lines.append(f"- `{s['id']}` ({s.get('kind')}): {s.get('describe') or s.get('name') or s['id']}. Box x {round(100 * x0 / w)}-"
                     f"{round(100 * x1 / w)}%, y {round(100 * y0 / h)}-{round(100 * y1 / h)}%. Parts: {parts}")
    with tempfile.TemporaryDirectory(prefix="reelgen-trace-") as tmp:
        images = [sg._for_claude(im, Path(tmp) / "picture.png"), _boxes_picture(im, subjects, Path(tmp) / "boxes.png")]
        data = llm.ask("studio_trace_overlaps",
                       {"subjects": "\n".join(lines), "pairs": "\n".join(f"- `{a}` and `{b}`" for a, b in pairs),
                        "count": str(len(pairs))},
                       schema=OVERLAPS_SCHEMA, images=images, model=model, effort="medium", max_tokens=8000,
                       validate=check_overlaps(pairs, subjects), retries=1)
    out, seen = [], set()
    for r in data["pairs"]:
        key = frozenset((r["a"], r["b"]))
        if key in seen or key not in {frozenset(p) for p in pairs} or r["front"] == "none":
            continue
        seen.add(key)
        behind = r["b"] if r["front"] == r["a"] else r["a"]
        known = {p["id"] for p in by_id[behind].get("parts") or []}
        out.append({"front": r["front"], "behind": behind, "see_through": bool(r.get("see_through")),
                    "held_by": None if r["held_by"] in ("none", None) else r["held_by"],
                    "front_parts": [p for p in r.get("front_parts") or [] if p in known], "why": str(r.get("why") or "")})
    return out


def relate(subjects: list[dict], overlaps: list[dict]) -> dict[str, dict]:
    """The overlaps as facts per subject: id -> {"in_front_of": [ids], "behind": [ids], "held_by": id | None,
    "held_with": [the holder's part ids that close around it], "holds": [ids]}. Every subject has an entry."""
    out = {s["id"]: {"in_front_of": [], "behind": [], "held_by": None, "held_with": [], "holds": []} for s in subjects}
    for o in overlaps:
        if o["front"] not in out or o["behind"] not in out:
            continue
        out[o["front"]]["in_front_of"].append(o["behind"])
        out[o["behind"]]["behind"].append(o["front"])
        holder = o.get("held_by")
        if holder in (o["front"], o["behind"]):
            held = o["behind"] if holder == o["front"] else o["front"]
            out[held]["held_by"] = holder
            out[holder]["holds"].append(held)
            if holder == o["behind"]:
                out[held]["held_with"] = list(o.get("front_parts") or [])
    return out


# ---- masks ---------------------------------------------------------------------------------------------------------
def read_labels(folder: Path) -> dict:
    """What label_parts wrote: {"labels": uint8 map, "meta": labels.json, "size": (w, h)}."""
    folder = Path(folder)
    with Image.open(folder / "labels.png") as im:
        labels = np.asarray(im.convert("L")).copy()
    meta = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    return {"labels": labels, "meta": meta, "size": (labels.shape[1], labels.shape[0])}


def place(arr: np.ndarray, origin: list[int], scale: int, to_origin: list[int], to_scale: int,
          to_size: tuple[int, int]) -> np.ndarray:
    """A map of one crop (its `origin` in clean px, enlarged by `scale`) in the pixels of another crop; 0 outside."""
    if scale != to_scale:
        im = Image.fromarray(arr)
        arr = np.asarray(im.resize((max(1, round(arr.shape[1] * to_scale / scale)), max(1, round(arr.shape[0] * to_scale / scale))),
                                   Image.NEAREST))
    out = np.zeros((to_size[1], to_size[0]), dtype=arr.dtype)
    dx, dy = (origin[0] - to_origin[0]) * to_scale, (origin[1] - to_origin[1]) * to_scale
    h, w = arr.shape
    x0, y0, x1, y1 = max(0, dx), max(0, dy), min(to_size[0], dx + w), min(to_size[1], dy + h)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = arr[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return out


def other_mask(folder: Path) -> np.ndarray | None:
    """The pixels of a subject's crop that were answered `other-subject`: other.png when label_parts wrote one,
    otherwise rebuilt from labels.json's answers (the region split is deterministic). None when neither works."""
    folder = Path(folder)
    if (folder / "other.png").is_file():
        with Image.open(folder / "other.png") as im:
            return np.asarray(im.convert("L")) > 127
    meta = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    answers = meta.get("answers")
    if not answers:
        return None
    with Image.open(folder / "crop.png") as im:
        rgb = np.asarray(im.convert("RGB"))
    nmap, regions, _, _ = sg.regions_of(rgb, scale=int(meta.get("scale") or 2))
    if len(regions) != len(answers):
        return None                                                # split by another version of the code
    lut = np.zeros(len(regions) + 1, dtype=bool)
    for n, part in answers.items():
        lut[int(n)] = part == "other-subject"
    return lut[nmap]


def front_of(subject_id: str, subjects: list[dict], folders: dict, overlaps: list[dict]) -> dict:
    """Everything that lies in front of a subject, in the pixels of its crop.

    Returns {"front": bool map, "seen": bool map (the subject's own pixels that a translucent part in front also
    claims), "by": int map (index + 1 into "names"), "names": [{"id", "name"}], "mine_in_front": set of this
    subject's part ids that lie in front of something (they never grow under it)}.
    """
    me = read_labels(folders[subject_id])
    lab, meta, size = me["labels"], me["meta"], me["size"]
    origin, scale = meta["origin"], int(meta["scale"])
    by_id = {s["id"]: s for s in subjects}
    fig = lab > 0
    front = np.zeros(lab.shape, dtype=bool)
    seen = np.zeros(lab.shape, dtype=bool)
    by = np.zeros(lab.shape, dtype=np.uint8)
    names: list[dict] = []
    mine_in_front: set[str] = set()
    whole_in_front: list[tuple[str, np.ndarray]] = []
    other: list = []                                               # this subject's `other-subject` pixels, read once
    near = sg._dilate(fig, max(8, int(0.05 * (fig.sum() ** 0.5))))

    def others() -> np.ndarray | None:
        if not other:
            other.append(other_mask(folders[subject_id]))
        return other[0]

    def add(mask: np.ndarray, sid: str) -> None:
        if not mask.any():
            return
        entry = {"id": sid, "name": by_id[sid].get("name") or sid}
        if entry not in names:
            names.append(entry)
        k = names.index(entry) + 1
        new = mask & ~front
        by[new] = k
        front[mask] = True

    for o in overlaps:
        if subject_id == o["behind"]:
            tid, parts_only = o["front"], None                    # the whole of the other subject is in front of this one
            mine_in_front |= set(o.get("front_parts") or [])
            translucent = bool(o.get("see_through"))
        elif subject_id == o["front"] and o.get("front_parts"):
            tid, parts_only = o["behind"], set(o["front_parts"])   # only its hand (or the like) is in front
            translucent = False
        else:
            continue
        t = by_id.get(tid)
        if t is None:
            continue
        if tid in folders and (Path(folders[tid]) / "labels.png").is_file():
            theirs = read_labels(folders[tid])
            tl = place(theirs["labels"], theirs["meta"]["origin"], int(theirs["meta"]["scale"]), origin, scale, size)
            ids = [p["id"] for p in theirs["meta"].get("parts") or t.get("parts") or []]
            solid = np.zeros(lab.shape, dtype=bool)
            for i, pid in enumerate(ids, 1):
                if parts_only is not None and pid not in parts_only:
                    continue
                m = tl == i
                if not m.any():
                    continue
                both = m & fig
                # a part of something translucent that this subject claims a good share of: what shows through it
                # is this subject (its own labels say where), and the rest of that part covers nothing of it
                if translucent and both.sum() >= SEE_THROUGH * max(1, int((m & near).sum())):
                    seen |= both
                    add(both, tid)
                else:
                    add(m, tid)
                    solid |= m
            if parts_only is None and solid.any():
                whole_in_front.append((tid, solid))
        else:                                                      # no label map (lettering, a photo): our own answers
            if others() is None:
                continue
            x0, y0, x1, y1 = ((v - o_) * scale for v, o_ in zip(t["box"], origin * 2))
            mx, my = 0.04 * (x1 - x0) + 4, 0.04 * (y1 - y0) + 4
            box = np.zeros(lab.shape, dtype=bool)
            box[max(0, int(y0 - my)):max(0, int(y1 + my)), max(0, int(x0 - mx)):max(0, int(x1 + mx))] = True
            add(others() & box & ~fig, tid)
    # What a subject's own map misses (a piece outside its crop, a region it called background) is still not this
    # subject: the `other-subject` pixels that hang together with it are in front too. Done last, so that each
    # subject's own pixels are counted for it first.
    for tid, solid in whole_in_front:
        rest = others() & ~fig & ~front if others() is not None else None
        if rest is not None and rest.any():
            piece = sg.components(rest.astype(np.int32))
            add(rest & np.isin(piece, np.unique(piece[rest & sg._dilate(solid, 4)])), tid)
    keep = np.zeros(len(meta.get("parts") or []) + 1, dtype=bool)
    for i, p in enumerate(meta.get("parts") or [], 1):
        keep[i] = p["id"] in mine_in_front
    front &= ~keep[np.minimum(lab, len(keep) - 1)]                 # this subject's hand stays its own, whoever claims it
    seen &= front
    return {"front": front, "seen": seen, "by": np.where(front, by, 0).astype(np.uint8), "names": names,
            "mine_in_front": mine_in_front, "labels": lab, "meta": meta}


def _rotate(arr: np.ndarray, angle: float, fill: int) -> np.ndarray:
    return np.asarray(Image.fromarray(arr.astype(np.int32)).rotate(angle, resample=Image.NEAREST, expand=True, fillcolor=fill))


def _centre(arr: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    y0, x0 = (arr.shape[0] - shape[0]) // 2, (arr.shape[1] - shape[1]) // 2
    return arr[y0:y0 + shape[0], x0:x0 + shape[1]]


def _chords(cls: np.ndarray, lab: np.ndarray, grows: np.ndarray) -> np.ndarray:
    """Along every row: for a pixel of the occluder (cls 2), the nearest pixels that are not occluder to its left
    and right. When both are the subject (cls 1) the pixel lies on a chord; its code is
    (chord length [+ _MIXED when the ends are different parts, + 2 _MIXED when neither may grow]) * 256 + part."""
    h, w = cls.shape
    xs = np.broadcast_to(np.arange(w, dtype=np.int32), (h, w))
    stop = cls != 2
    left = np.maximum.accumulate(np.where(stop, xs, -1), axis=1)
    right = np.minimum.accumulate(np.where(stop, xs, w)[:, ::-1], axis=1)[:, ::-1]
    rows = np.arange(h)[:, None]
    lc = np.where(left >= 0, cls[rows, np.maximum(left, 0)], 0)
    rc = np.where(right < w, cls[rows, np.minimum(right, w - 1)], 0)
    lp = lab[rows, np.maximum(left, 0)]
    rp = lab[rows, np.minimum(right, w - 1)]
    ok = (cls == 2) & (lc == 1) & (rc == 1)
    gl, gr = grows[lp], grows[rp]
    same = (lp == rp) & gl
    back = np.where(gl & gr, np.minimum(lp, rp), np.where(gl, lp, np.where(gr, rp, 0)))
    span = (right - left).astype(np.int64)
    score = span + np.where(same, 0, np.where(back > 0, _MIXED, 2 * _MIXED))
    code = score * 256 + np.where(same, lp, back)
    return np.where(ok, code, _NONE).astype(np.int32)


def hidden_parts(labels: np.ndarray, front: np.ndarray, grows: np.ndarray, *, seen: np.ndarray | None = None,
                 directions: int = DIRECTIONS, rim: int = RIM) -> tuple[np.ndarray, np.ndarray]:
    """Which pixels of the thing in front hide this subject, and which part carries on under each.

    `labels`: the subject's label map (0 = not the subject); `front`: the pixels of what is in front; `grows`:
    per label value, whether that part may carry on unseen (index 0 is False); `seen`: pixels the subject and a
    translucent part in front both claim. Returns (hidden: bool map, part: uint8 map, 0 where hidden is left open).
    """
    seen = np.zeros(labels.shape, dtype=bool) if seen is None else seen & (labels > 0)
    fig = labels > 0
    mine = fig & (~front | seen)                                   # visible, or seen through: its outline is known
    occ = front & ~mine
    if rim > 0:                                                    # the antialiased seam between the two is neither's
        occ |= sg._dilate(occ, rim) & sg._dilate(mine, rim) & ~mine
    cls = np.where(mine, 1, np.where(occ, 2, 0)).astype(np.int32)
    lab = np.where(mine, labels, 0).astype(np.int32)
    best = np.full(labels.shape, _NONE, dtype=np.int32)
    for k in range(directions):
        angle = 180.0 * k / directions
        if k == 0:
            code = _chords(cls, lab, grows)
        else:
            c, l = _rotate(cls, angle, 0), _rotate(lab, angle, 0)
            code = _centre(_rotate(_chords(c, l, grows), -angle, _NONE), labels.shape)
        best = np.minimum(best, code)
    hidden = occ & (best != _NONE)
    part = np.where(hidden, best & 255, 0).astype(np.uint8)
    if hidden.any():                                               # rotation leaves pin-holes and specks: smooth both
        hidden = (sg._erode(sg._dilate(hidden, 2), 2) | hidden) & occ
        hidden &= sg._dilate(sg._erode(hidden, 1), 1)
        part = _vote(_vote(part, hidden, 3), hidden, 12)           # single pixels first, then islands of a part
    hidden |= seen
    part = np.where(seen, labels, part).astype(np.uint8)
    return hidden, part


def _vote(part: np.ndarray, hidden: np.ndarray, r: int) -> np.ndarray:
    """Inside `hidden`, every pixel takes the part most common among the hidden pixels of the (2r+1) square around
    it ("left open" is one of the choices); pixels outside do not vote, so the filled area keeps its edge."""
    values = [int(v) for v in np.unique(part[hidden])]
    if len(values) < 2:
        return part
    most = np.zeros(part.shape, dtype=np.int32)
    out = part.copy()
    for v in values:
        count = sg._box_sum(hidden & (part == v), r)
        better = hidden & (count > most)
        out[better] = v
        most[better] = count[better]
    return out


def nearest_pixel(src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every pixel, the (row, column) of the nearest True pixel of `src` by city-block distance."""
    h, w = src.shape
    big = h + w
    xs = np.broadcast_to(np.arange(w, dtype=np.int32), (h, w))
    ys = np.broadcast_to(np.arange(h, dtype=np.int32)[:, None], (h, w))
    left = np.maximum.accumulate(np.where(src, xs, -big), axis=1)
    right = np.minimum.accumulate(np.where(src, xs, 2 * big)[:, ::-1], axis=1)[:, ::-1]
    sx = np.where(xs - left <= right - xs, left, right)
    d = np.minimum(np.minimum(xs - left, right - xs), big)
    v = d - ys
    acc = np.minimum.accumulate(v, axis=0)
    up = np.maximum.accumulate(np.where(v == acc, ys, 0), axis=0)
    v2 = (d + ys)[::-1]
    acc2 = np.minimum.accumulate(v2, axis=0)
    down = np.minimum.accumulate(np.where(v2 == acc2, ys[::-1], h - 1), axis=0)[::-1]
    sy = np.where(acc + ys <= acc2[::-1] - ys, up, down)
    return sy, np.clip(sx[sy, xs], 0, w - 1)


def _paper(rgb: np.ndarray, free: np.ndarray) -> str:
    """The commonest colour among the pixels that are neither the subject nor in front of it."""
    px = rgb[free]
    if len(px) < 20:
        return "#FFFFFF"
    q = (px >> 4).astype(np.int32)
    key = (q[:, 0] << 8) | (q[:, 1] << 4) | q[:, 2]
    top = np.bincount(key).argmax()
    return sp.rgb_hex(np.median(px[key == top], axis=0))


# ---- the completed model -------------------------------------------------------------------------------------------
def split_guessed(model: dict, guessed: np.ndarray) -> dict:
    """Cut every shape of a model at the `guessed` area (bool map in the model's pixels). A shape wholly inside it
    gets `"guessed": true`; a shape that crosses its edge becomes two, the guessed piece first (it runs two pixels
    under the seen piece, so no seam shows) and both keep the shape's part, role, side and fill."""
    if not guessed.any():
        return model
    w, h = int(model["viewBox"][2]), int(model["viewBox"][3])
    under = sg._dilate(guessed, 2)
    shapes = []
    for s in model["shapes"]:
        m = sp.raster(s, (w, h))
        area = int(m.sum())
        inside = int((m & guessed).sum())
        if area == 0 or inside < max(16, 0.01 * area):
            shapes.append(s)
        elif area - inside < max(16, 0.03 * area):
            shapes.append({**s, "guessed": True})
        else:
            for piece, flag in ((m & under, True), (m & ~guessed, False)):
                subs = tidy._trace_mask(piece, 0, 0, 3, 0.6)
                if subs:
                    new = {**s, "d": sp.to_d(subs, 1), "area": float(piece.sum())}
                    if flag:
                        new["guessed"] = True
                    shapes.append(new)
    pts = sum(sp.points({"d": s["d"]}) for s in shapes)
    return {**model, "shapes": shapes, "stats": {"paths": len(shapes), "points": int(pts)}}


def _names(names: list[str]) -> str:
    names = [n[4:] if n.lower().startswith("the ") else n for n in names]
    names = [f"the {n[:1].lower() + n[1:]}" for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def complete_subject(subject_id: str, subjects: list[dict], folders: dict, overlaps: list[dict], out_dir: Path, *,
                     paper: str | None = None) -> dict:
    """The complete drawing of one subject of a screenshot (see the module text).

    Writes into `out_dir`: hidden.png (same size as the subject's crop: 255 = hidden and filled, 128 = hidden and
    left open, 0 = not hidden), front.png (255 = every pixel of the crop that shows something in front of the
    subject, over it or beside it: leave these out when the drawing is compared with the crop), complete_crop.png / complete_labels.png / complete_figure.png / complete_extend.png
    (what the model was traced from: tidy.build_model's inputs and its `extend`) and complete.json (the numbers
    below). Returns:

    {"model": tidy's model, shapes over hidden pixels carrying "guessed": true,
     "hidden": share of the completed subject that was hidden, "covered": the opaque share of that, "seen_through":
     the translucent share, "open": the share that is hidden and was left transparent, "filled": share of the hidden
     pixels that were filled, "cut" / "chord": shares of the completed outline that run along what is in front,
     where known pixels end at it / where a filled area ends at it (see the comment at the numbers),
     "by": [{"id", "name", "share"}], "line": "38% was behind the balloon",
     "flag": None or the reason to pick another screenshot (TOO_HIDDEN, TOO_COVERED, TOO_OPEN, TOO_CUT, TOO_CHORD),
     "parts": {part id: share of its pixels guessed},
     "files": {"hidden", "front", "crop", "labels", "figure", "extend"}}

    A subject with nothing in front of it comes back with tidy's plain model and zeros.
    """
    if subject_id not in folders:
        raise ValueError(f"{subject_id}: no label map to complete (label_parts has not run for it)")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    src = Path(folders[subject_id])
    f = front_of(subject_id, subjects, folders, overlaps)
    lab, meta = f["labels"], f["meta"]
    parts = meta["parts"]
    with Image.open(src / "crop.png") as im:
        rgb = np.asarray(im.convert("RGB")).copy()
    grows = np.zeros(256, dtype=bool)
    for i, p in enumerate(parts, 1):
        grows[i] = not p.get("thin") and p.get("kind") not in NEVER_GROW and p["id"] not in f["mine_in_front"]
    hidden, part = hidden_parts(lab, f["front"], grows, seen=f["seen"])

    # ---- the inputs tidy traces
    # Under something narrow (lettering) the part's tones are carried across: those pixels are repainted from the
    # nearest pixel seen in the clear and count as seen. Under something wide, and where the part is only seen
    # through something, nothing can be said about its tones: the pixels go to tidy as `extend`, which gives the
    # part's base shape (flat, or its gradient) and reads no colour there.
    clear = (lab > 0) & ~hidden
    sliver = clear & ~sg._dilate(sg._erode(clear, 3), 3) & sg._dilate(hidden, 4) & grows[lab]
    hidden |= sliver                                               # a strip of the subject between two things in front
    part = np.where(sliver, lab, part).astype(np.uint8)            # is mostly their antialiasing: its colour is not kept
    filled = hidden & (part > 0)
    reach = int(min(40, max(12, 0.04 * float((lab > 0).sum()) ** 0.5)))
    covered = filled & ~f["seen"] & ~sliver
    narrow = np.zeros(lab.shape, dtype=bool)
    if covered.any():                                              # a hidden piece is narrow when no point of it is deep
        piece = sg.components(covered.astype(np.int32))
        depth = np.zeros(int(piece.max()) + 1, dtype=np.int32)
        np.maximum.at(depth, piece.ravel(), sg.inner_distance(piece).ravel())
        narrow = covered & (depth <= reach)[piece]
    labels = np.where(narrow, part, np.where(hidden, 0, lab)).astype(np.uint8)
    extend = np.where(filled & ~narrow, part, 0).astype(np.uint8)
    seam = sg._dilate(f["front"], RIM + 1)
    for i in np.unique(part[narrow]):
        own = (lab == i) & ~hidden
        clear = sg._erode(own, 3) & ~seam
        if not clear.any():
            clear = own & ~seam if (own & ~seam).any() else own
        if not clear.any():
            continue
        todo = narrow & (part == i)
        sy, sx = nearest_pixel(clear)
        rgb[todo] = rgb[sy[todo], sx[todo]]
    figure = labels > 0
    files = {"hidden": out_dir / "hidden.png", "front": out_dir / "front.png", "crop": out_dir / "complete_crop.png",
             "labels": out_dir / "complete_labels.png", "figure": out_dir / "complete_figure.png",
             "extend": out_dir / "complete_extend.png"}
    Image.fromarray(np.where(filled, 255, np.where(hidden, 128, 0)).astype(np.uint8)).save(files["hidden"])
    Image.fromarray(np.where(f["front"] | hidden, 255, 0).astype(np.uint8)).save(files["front"])
    Image.fromarray(rgb).save(files["crop"])
    Image.fromarray(labels).save(files["labels"])
    Image.fromarray(np.where(figure, 255, 0).astype(np.uint8)).save(files["figure"])
    Image.fromarray(extend).save(files["extend"])
    free = (lab == 0) & ~hidden & ~f["front"]
    if paper is None and hidden.any():                             # tidy would count the thing in front as paper
        paper = _paper(rgb, free)
    model = tidy.build_model(files["crop"], files["labels"], files["figure"], parts, paper=paper,
                             extend=files["extend"] if extend.any() else None)
    model = split_guessed(model, filled)
    labels = np.where(filled, part, labels).astype(np.uint8)       # from here on: the completed subject, part by part
    figure = labels > 0

    # ---- numbers
    whole = max(1, int((figure | hidden).sum()))
    n_hidden, n_filled = int(hidden.sum()), int(filled.sum())
    n_seen = int((hidden & (f["seen"] | sliver)).sum())
    by = []
    for k, entry in enumerate(f["names"], 1):
        share = float((hidden & (f["by"] == k)).sum() / whole)
        if share >= 0.002:
            by.append({**entry, "share": round(share, 4)})
    by.sort(key=lambda b: -b["share"])
    res = {"hidden": round(n_hidden / whole, 4), "covered": round((n_hidden - n_seen) / whole, 4),
           "seen_through": round(n_seen / whole, 4), "open": round((n_hidden - n_filled) / whole, 4),
           "filled": round(n_filled / n_hidden, 4) if n_hidden else 1.0, "by": by,
           "parts": {p["id"]: round(float((filled & (labels == i)).sum() / max(1, int((labels == i).sum()))), 4)
                     for i, p in enumerate(parts, 1) if (filled & (labels == i)).any()}}
    # Where the completed outline runs along what is in front, the subject goes on behind it. `cut` counts the
    # stretches where pixels whose place is known (seen, or seen through something) end at it: a leg that
    # disappears into a cloud. `chord` counts the stretches where a covered area that was filled ends at it: the
    # straight line a chord draws, which is right for a bitten edge and wrong for a lost corner.
    edge = (figure | hidden) & sg._dilate(~(figure | hidden), 1)
    along = edge & sg._dilate(f["front"] & ~hidden, 2)
    known = ~hidden | f["seen"] | sliver
    res["cut"] = round(float((along & known).sum() / max(1, int(edge.sum()))), 4)
    res["chord"] = round(float((along & ~known).sum() / max(1, int(edge.sum()))), 4)
    res["line"] = (f"{round(100 * res['hidden'])}% was behind {_names([b['name'] for b in by[:3]])}" if by and n_hidden
                   else "nothing stood in front of it")
    flag = None
    front_names = _names([b["name"] for b in by[:2]]) if by else "what is in front"
    if res["covered"] >= TOO_COVERED:
        flag = f"too hidden: {round(100 * res['covered'])}% of it was covered and had to be guessed"
    elif res["open"] >= TOO_OPEN:
        flag = f"too hidden: {round(100 * res['open'])}% of it was covered where nothing could be carried on"
    elif res["hidden"] >= TOO_HIDDEN:
        flag = f"too hidden: only {round(100 * (1 - res['hidden']))}% of it is seen in the clear"
    elif res["cut"] >= TOO_CUT:
        flag = f"cut off: it ends at {front_names} along {round(100 * res['cut'])}% of its outline, and what is behind was not found"
    elif res["chord"] >= TOO_CHORD:
        flag = (f"cut off: {round(100 * res['chord'])}% of its outline is a straight guess across {front_names}; a corner or a "
                "side of it is lost there")
    res["flag"] = flag
    (out_dir / "complete.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return {**res, "model": model, "files": files}
