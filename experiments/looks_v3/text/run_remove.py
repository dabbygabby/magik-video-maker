"""Remove the lettering from every reference of both looks: <look>/<n>_textfree.png, <n>_text_mask.png, and
removed_sheet.png (clean | text-free, per reference), removed.json. The repaint uses no model; Jev is then asked
whether lettering can still be seen (two requests per type subject: before and after).

    .venv/bin/python experiments/looks_v3/text/run_remove.py
"""
from __future__ import annotations

import json
import time

import numpy as np
from PIL import Image

from common import HERE, LOOKS, cached_ask, clean_png, spent, type_subjects
from reelgen.looktrace import text


def main() -> None:
    rows, pairs = [], []
    for look in LOOKS:
        out = HERE / look
        out.mkdir(exist_ok=True)
        refs = sorted({s["ref"] for s in type_subjects(look)})
        for n in refs:
            src = clean_png(look, n)
            t = time.time()
            report: list = []
            mask = text.text_mask(src, type_subjects(look, n), report=report)
            t_mask = time.time() - t
            Image.fromarray((mask * 255).astype(np.uint8)).save(out / f"{n}_text_mask.png")
            t = time.time()
            info = text.remove_text(src, mask, out / f"{n}_textfree.png")
            t_fill = time.time() - t
            # Jev: can lettering still be seen where each subject was? (before the repaint, for comparison, too)
            left = text.check_removed(info["picture"], type_subjects(look, n), ask=cached_ask, picture=src)
            was = text.check_removed(src, type_subjects(look, n), ask=cached_ask, picture=src)
            for row, a, b in zip(report, left, was):
                row["lettering_seen_after"] = a["left"]
                row["lettering_seen_before"] = b["left"]
            rows.append({"look": look, "ref": n, "repainted": info["repainted"], "mask_seconds": round(t_mask, 2),
                         "fill_seconds": round(t_fill, 2), "subjects": report})
            pairs.append((Image.open(src).convert("RGB"), Image.open(info["picture"]).convert("RGB")))
            print(look, n, rows[-1]["repainted"], rows[-1]["mask_seconds"], rows[-1]["fill_seconds"],
                  [(r["id"], r["lettering_seen_before"], r["lettering_seen_after"]) for r in report])
    (HERE / "removed.json").write_text(json.dumps(rows, indent=1))
    print("spent", spent())
    hgt = 900
    tiles = []
    for a, b in pairs:
        k = hgt / a.height
        tiles += [a.resize((round(a.width * k), hgt)), b.resize((round(b.width * k), hgt))]
    half = (len(tiles) + 1) // 2 if len(tiles) > 8 else len(tiles)
    rows_ = [tiles[:half], tiles[half:]] if len(tiles) > 8 else [tiles]
    width = max(sum(t.width + 6 for t in row) for row in rows_)
    sheet = Image.new("RGB", (width, (hgt + 6) * len(rows_)), (50, 50, 50))
    for j, row in enumerate(rows_):
        x = 0
        for t in row:
            sheet.paste(t, (x, j * (hgt + 6)))
            x += t.width + 6
    sheet.save(HERE / "removed_sheet.png")


if __name__ == "__main__":
    main()
