"""Which repaint is easier to trace? On the REAL lettering positions (no ground truth there), repaint with the old
fill (clean.directional_fill) and the new one (text.fill_from_around), then count what a tracer and the region
splitter make of the repainted area: fewer paths / regions = flatter, cleaner shapes. fill_trace.json.

    .venv/bin/python experiments/looks_v3/text/eval_fill_trace.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from common import HERE, LOOKS, clean_png, type_subjects
from reelgen.looktrace import clean, segment, text, trace


def main() -> None:
    rows = []
    for look in LOOKS:
        for n in sorted({s["ref"] for s in type_subjects(look)}):
            rgb = np.asarray(Image.open(clean_png(look, n)).convert("RGB"))
            hole = text.text_mask(rgb, type_subjects(look, n))
            ys, xs = np.nonzero(hole)
            b = (max(0, int(xs.min()) - 12), max(0, int(ys.min()) - 12), min(rgb.shape[1], int(xs.max()) + 13), min(rgb.shape[0], int(ys.max()) + 13))
            row = {"look": look, "ref": n, "hole_px": int(hole.sum())}
            for name, out in (("old", np.clip(clean.directional_fill(rgb.copy(), hole), 0, 255).astype(np.uint8)),
                              ("new", text.fill_from_around(rgb, hole))):
                crop = np.ascontiguousarray(out[b[1]:b[3], b[0]:b[2]])
                with tempfile.TemporaryDirectory() as tmp:
                    Image.fromarray(crop).save(Path(tmp) / "c.png")
                    row[f"{name}_paths"] = trace.trace_image(Path(tmp) / "c.png", Path(tmp) / "c.svg")["paths"]
                rmap = segment.split_regions(crop)
                rmap = rmap[0] if isinstance(rmap, tuple) else rmap
                inside = rmap[hole[b[1]:b[3], b[0]:b[2]]]
                ids, counts = np.unique(inside, return_counts=True)
                row[f"{name}_regions"] = int((counts >= 20).sum())
            rows.append(row)
            print(row)
    total = {k: sum(r[k] for r in rows) for k in ("old_paths", "new_paths", "old_regions", "new_regions")}
    print("all", total)
    (HERE / "fill_trace.json").write_text(json.dumps({"rows": rows, "all": total}, indent=1))


if __name__ == "__main__":
    main()
