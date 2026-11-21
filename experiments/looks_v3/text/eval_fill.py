"""How good is the repaint? Each reference's lettering mask is moved to a place with no lettering, the pixels there
are repainted, and the result is compared with what was really there. Old fill (clean.directional_fill) against the
new one (text.fill_from_around). fill_eval.json, fill_eval.png (truth | old | new for the hardest case).

    .venv/bin/python experiments/looks_v3/text/eval_fill.py
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image

from common import HERE, LOOKS, clean_png, type_subjects
from reelgen.looktrace import clean, text


def moved(mask: np.ndarray) -> tuple[np.ndarray, int] | None:
    """The mask shifted up or down to where it does not touch itself (the first shift that fits)."""
    near = text.dilate(mask, 6)
    h = mask.shape[0]
    ys = np.flatnonzero(mask.any(axis=1))
    tall = int(ys.max() - ys.min()) + 1
    for dy in (tall + 30, -(tall + 30), 2 * tall + 60, -(2 * tall + 60), 3 * tall, -3 * tall):
        if ys.min() + dy < 4 or ys.max() + dy >= h - 4:
            continue
        m = np.zeros_like(mask)
        m[max(0, dy):h + min(0, dy)] = mask[max(0, -dy):h + min(0, -dy)]
        if not (m & near).any():
            return m, dy
    return None


def main() -> None:
    rows, shown = [], None
    for look in LOOKS:
        for n in sorted({s["ref"] for s in type_subjects(look)}):
            rgb = np.asarray(Image.open(clean_png(look, n)).convert("RGB"))
            mask = text.text_mask(rgb, type_subjects(look, n))
            got = moved(mask)
            if got is None:
                continue
            hole, dy = got
            old = np.clip(clean.directional_fill(rgb.copy(), hole), 0, 255).astype(np.uint8)
            new = text.fill_from_around(rgb, hole)
            row = {"look": look, "ref": n, "shift": dy, "hole_px": int(hole.sum())}
            for name, out in (("old", old), ("new", new)):
                err = np.abs(out.astype(np.int32) - rgb.astype(np.int32)).max(axis=2)[hole]
                row[f"{name}_mean"] = round(float(err.mean()), 2)
                row[f"{name}_over_30"] = round(float((err > 30).mean()), 4)
            rows.append(row)
            print(row)
            if shown is None or row["hole_px"] > shown[0]["hole_px"]:
                ys, xs = np.nonzero(hole)
                b = tuple(int(v) for v in (max(0, xs.min() - 20), max(0, ys.min() - 20), min(rgb.shape[1], xs.max() + 20), min(rgb.shape[0], ys.max() + 20)))
                shown = (row, [Image.fromarray(a).crop(b) for a in (rgb, old, new)])
    total = sum(r["hole_px"] for r in rows)
    summary = {k: round(sum(r[k] * r["hole_px"] for r in rows) / total, 3) for k in ("old_mean", "new_mean", "old_over_30", "new_over_30")}
    print("all", summary)
    (HERE / "fill_eval.json").write_text(json.dumps({"rows": rows, "all": summary, "shown": shown[0]}, indent=1))
    tiles = shown[1]
    sheet = Image.new("RGB", (sum(t.width + 8 for t in tiles), tiles[0].height), (40, 40, 40))
    x = 0
    for t in tiles:
        sheet.paste(t, (x, 0))
        x += t.width + 8
    sheet.save(HERE / "fill_eval.png")


if __name__ == "__main__":
    main()
