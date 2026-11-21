"""Scratch: each damaged subject's crop with its own figure and every other subject of the same screenshot laid over.

    .venv/bin/python experiments/looks_v3/complete/look.py
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
CASES = (("in_a_nutshell", "r5-clown"), ("in_a_nutshell", "r5-gas-tank"), ("in_a_nutshell", "r1-creature"),
         ("in_a_nutshell", "r4-chicken"), ("paper_editorial", "r3-phone"))
COLOURS = [(255, 60, 60), (60, 120, 255), (255, 200, 0), (0, 200, 200), (200, 0, 200), (255, 130, 0)]


def placed(other_dir: Path, origin, size, scale=2):
    """Another subject's figure mask in this subject's crop pixels."""
    meta = json.loads((other_dir / "labels.json").read_text())
    fig = np.asarray(Image.open(other_dir / "figure.png").convert("L")) > 127
    out = np.zeros((size[1], size[0]), dtype=bool)
    dx, dy = (meta["origin"][0] - origin[0]) * scale, (meta["origin"][1] - origin[1]) * scale
    h, w = fig.shape
    x0, y0, x1, y1 = max(0, dx), max(0, dy), min(size[0], dx + w), min(size[1], dy + h)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = fig[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return out


for look, sid in CASES:
    td = ROOT / "library/looks" / look / "trace"
    rows = json.loads((td / "subjects.json").read_text())
    me = next(r for r in rows if r["id"] == sid)
    d = td / sid
    meta = json.loads((d / "labels.json").read_text())
    crop = Image.open(d / "crop.png").convert("RGB")
    fig = np.asarray(Image.open(d / "figure.png").convert("L")) > 127
    rgb = np.asarray(crop).astype(np.float32)
    over = rgb * 0.45 + 255 * 0.55
    over[fig] = rgb[fig] * 0.5 + np.array([40, 200, 80]) * 0.5
    legend = [("this subject", (40, 200, 80))]
    k = 0
    for r in rows:
        if r["ref"] != me["ref"] or r["id"] == sid:
            continue
        od = td / r["id"]
        if (od / "figure.png").is_file() and (od / "labels.json").is_file():
            m = placed(od, meta["origin"], crop.size) & ~fig
            if m.any():
                c = COLOURS[k % len(COLOURS)]; k += 1
                over[m] = rgb[m] * 0.4 + np.array(c) * 0.6
                legend.append((f"{r['id']} ({r['kind']}) {int(m.sum())} px, overlaps figure {int((placed(od, meta['origin'], crop.size) & fig).sum())}", c))
        else:
            x0, y0, x1, y1 = [(v - o) * 2 for v, o in zip(r["box"], meta["origin"] * 2)]
            legend.append((f"{r['id']} ({r['kind']}) no mask, box {[x0, y0, x1, y1]}", (120, 120, 120)))
    out = Image.new("RGB", (crop.width * 2 + 8, crop.height + 30 * len(legend) + 10), "white")
    out.paste(crop, (0, 0)); out.paste(Image.fromarray(over.astype(np.uint8)), (crop.width + 8, 0))
    dr = ImageDraw.Draw(out); font = ImageFont.load_default(size=22)
    for i, (text, c) in enumerate(legend):
        dr.rectangle([8, crop.height + 8 + 30 * i, 30, crop.height + 30 + 30 * i], fill=c)
        dr.text((40, crop.height + 6 + 30 * i), text, font=font, fill=(0, 0, 0))
    out.thumbnail((1500, 1500))
    out.save(HERE / f"look_{sid}.png")
    print(sid, "figure", int(fig.sum()), "of", fig.size, [t for t, _ in legend[1:]])
