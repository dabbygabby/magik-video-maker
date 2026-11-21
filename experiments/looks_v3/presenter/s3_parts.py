"""Step 3b: give every traced shape a part name. Writes traced_parts.svg (named groups) and parts_sheet.png.

Rule: the smallest Jev box that contains the shape's centre, then corrections by colour family and position.
The grouping uses the trace in vtracer's "cutout" mode (same settings as traced_raw.svg, shapes do not overlap):
in "stacked" mode shapes nest by colour, not by part (the black of the glasses lies UNDER the skin seen through the
lenses), so a stacked trace cannot be re-ordered into part groups without changing the picture.

    .venv/bin/python experiments/looks_v3/presenter/s3_parts.py
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import svgpath as sp  # noqa: E402
from render_svg import svg_to_png  # noqa: E402

S = 2                                   # the trace is at twice the crop's pixel size
W, H = 570, 677
# bottom to top
ORDER = ["shadow", "neck", "tshirt", "jacket", "collar", "ears", "earring", "face_skin", "beard", "mouth", "nose",
         "eyes", "brows", "glasses", "cap", "cap_brim", "cap_badge"]


def family(hex_fill: str) -> str:
    r, g, b = sp.hex_rgb(hex_fill)
    mx, mn = max(r, g, b), min(r, g, b)
    sat = mx - mn
    if g >= r + 9 and g >= b + 4:
        return "green"
    if mx <= 80 and sat <= 26:
        return "black"
    if mn >= 205 and sat < 34:
        return "white"
    if b >= r - 12 and sat < 60:
        return "bluegrey"
    if r >= 222 and g >= 198 and b >= 150:
        return "cream"
    if r > g > b:
        return "skin" if r >= 170 else "brown"
    return "other"


def inside(c, box) -> bool:
    return box[0] <= c[0] <= box[2] and box[1] <= c[1] <= box[3]


def assign(shapes: list[dict], boxes: dict, fig: np.ndarray) -> list[str]:
    area_of = {k: (b[2] - b[0]) * (b[3] - b[1]) for k, b in boxes.items()}
    names = []
    for sh in shapes:
        m = sp.measure(sh)
        c = (m["centre"][0] / S, m["centre"][1] / S)
        box = [v / S for v in m["box"]]
        area = m["area"] / S / S
        fam = family(sh["fill"])
        r, g, b = sp.hex_rgb(sh["fill"])
        sh["_m"] = {"c": c, "box": box, "area": area, "fam": fam}
        if box[2] - box[0] > W * 0.95 and box[3] - box[1] > H * 0.95:
            names.append("paper")
            continue
        cx, cy = int(min(W - 1, max(0, c[0]))), int(min(H - 1, max(0, c[1])))
        if not fig[cy, cx]:
            names.append("shadow" if (r + g + b) / 3 < 215 else "paper")
            continue
        hits = sorted((k for k, bx in boxes.items() if inside(c, bx)), key=lambda k: area_of[k])
        first = hits[0] if hits else None
        name = first
        # ---- corrections by colour and position
        bb = boxes["cap_badge"]
        in_badge = box[0] >= bb[0] - 6 and box[1] >= bb[1] - 6 and box[2] <= bb[2] + 6 and box[3] <= bb[3] + 8
        if in_badge:
            name = "cap_badge"
        elif fam != "green" and c[1] < 205 and box[3] < 262:
            name = "cap"                                      # everything above the brim that is not the badge
        elif fam == "green":
            if box[1] < 150 and c[1] < 200:
                name = "cap_badge"                            # the patch's green border
            elif c[1] < 290 and "cap" in hits:
                name = "cap_brim"
            elif c[1] < 300:
                name = "cap_brim"
            else:
                name = "collar" if (("collar_l" in hits or "collar_r" in hits) and area < 5000) else "jacket"
        elif fam == "cream" and c[1] < 250 and not ("eye_l" in hits or "eye_r" in hits):
            name = "cap"
        elif fam == "black":
            if "earring" in hits or (c[0] > 430 and 300 < c[1] < 350):
                name = "earring"
            elif ("eye_l" in hits or "eye_r" in hits) and area < 150:
                name = "eyes"
            elif "glasses" in hits or (c[1] < 340 and c[1] > 230):
                name = "glasses"
            elif c[1] > 420:
                name = "tshirt"
        elif fam in ("cream", "white") and r >= 240 and g >= 208 and "glasses" in hits and area > 60 and (box[3] - box[1]) > 22:
            name = "glasses"                                  # the long glare streaks on the lenses
        elif "eye_l" in hits or "eye_r" in hits:
            name = "eyes" if fam in ("white", "bluegrey", "brown", "other") else "face_skin"
        elif fam in ("white", "bluegrey") and 240 < c[1] < 335:
            name = "glasses"                                  # the glare streaks on the lenses
        elif "mouth" in hits and (fam in ("white", "bluegrey", "other") or (r - b) < 82 or r < 150):
            name = "mouth"                                    # teeth, pink lips, dark inside
        elif fam in ("skin", "brown", "cream"):
            ginger = (r - b) >= 88 and r < 216                 # beard / brow colour: saturated and darker than skin
            if ("brow_l" in hits or "brow_r" in hits) and ginger and c[1] < 262:
                name = "brows"
            elif "ear_r" in hits and c[0] > 432:
                name = "ears"
            elif "ear_l" in hits and c[0] < 186 and c[1] > 262:
                name = "ears"
            elif cy > 400 and ("neck" in hits or "tshirt" in hits or "collar_l" in hits or "collar_r" in hits or "jacket" in hits) and not ginger:
                name = "neck"
            elif ("beard" in hits or "mouth" in hits or c[1] > 330) and ginger:
                name = "beard"
            elif "nose" in hits and area < 2200 and 262 < c[1] < 350 and not ginger:
                name = "nose"
            else:
                name = "face_skin"
        if name in ("ear_l", "ear_r"):
            name = "ears"
        if name in ("eye_l", "eye_r"):
            name = "eyes"
        if name in ("brow_l", "brow_r"):
            name = "brows" if fam in ("skin", "brown") and (r - b) >= 88 else "face_skin"
        if name in ("collar_l", "collar_r"):
            name = "collar" if fam == "green" else "neck"
        if name is None:
            name = "face_skin" if fam in ("skin", "brown") else "paper"
        names.append(name)
    return names


def sheet(groups: dict[str, list[dict]], dest: Path) -> None:
    cols = 6
    tw, th = 285, 338
    rows = -(-len(ORDER) // cols)
    parts = []
    for i, name in enumerate(ORDER):
        x, y = (i % cols) * tw, (i // cols) * (th + 26)
        body = "".join(sp.path_tag(s) for s in groups.get(name, []))
        parts.append(f'<g transform="translate({x},{y})"><rect width="{tw - 4}" height="{th + 22}" fill="#D6D2CB" stroke="#B9B5AE"/>'
                     f'<g transform="translate(0,22) scale({tw / (W * S)})">{body}</g>'
                     f'<text x="8" y="16" font-family="ReelGrotesk" font-size="14" fill="#1A1714">{name} · {len(groups.get(name, []))} shapes</text></g>')
    sw, shh = cols * tw, rows * (th + 26)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {sw} {shh}"><rect width="100%" height="100%" fill="#FFFFFF"/>{"".join(parts)}</svg>'
    svg_to_png(svg, dest, sw, shh, background="white")


def main() -> None:
    t0 = time.time()
    shapes = sp.read_shapes((WORK / "trace_fine_cutout_2x.svg").read_text())
    boxes = {k: v["box"] for k, v in json.loads((WORK / "part_boxes.json").read_text()).items()}
    fig = np.asarray(Image.open(WORK / "figure_mask.png")) > 127
    names = assign(shapes, boxes, fig)
    overrides = json.loads((HERE / "part_overrides.json").read_text()) if (HERE / "part_overrides.json").is_file() else {}
    for k, v in overrides.items():
        names[int(k)] = v
    groups: dict[str, list[dict]] = defaultdict(list)
    for i, (sh, n) in enumerate(zip(shapes, names)):
        sh["_i"] = i
        groups[n].append(sh)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W * S} {H * S}" width="{W}" height="{H}">']
    for name in ORDER:
        out.append(f'<g id="{name.replace("_", "-")}">' + "".join(sp.path_tag(s) for s in groups.get(name, [])) + "</g>")
    out.append("</svg>")
    (HERE / "traced_parts.svg").write_text("\n".join(out))
    svg_to_png(HERE / "traced_parts.svg", WORK / "traced_parts.png", W, H)
    sheet(groups, HERE / "parts_sheet.png")
    # label map at trace scale for the next step
    lab = np.zeros((H * S, W * S), dtype=np.uint8)
    for li, name in enumerate(ORDER, start=1):
        for s in groups.get(name, []):
            lab[np.asarray(sp.raster(s, (W * S, H * S)))] = li
    Image.fromarray(lab).save(WORK / "part_labels.png")
    counts = {n: len(groups.get(n, [])) for n in ORDER}
    counts["paper (dropped)"] = len(groups.get("paper", []))
    meta = [{"i": s["_i"], "part": n, "fill": s["fill"], "fam": s["_m"]["fam"], "c": [round(v, 1) for v in s["_m"]["c"]],
             "area": round(s["_m"]["area"], 1)} for s, n in zip(shapes, names)]
    (WORK / "parts_meta.json").write_text(json.dumps(meta))
    (WORK / "s3_report.json").write_text(json.dumps({"counts": counts, "shapes": len(shapes), "overrides": len(overrides),
                                                     "seconds": round(time.time() - t0, 1)}, indent=1))
    print(counts, "overrides", len(overrides), "secs", round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
