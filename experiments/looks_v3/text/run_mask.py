"""Find the lettering of every type subject in both looks and draw it: masks_sheet.png (fill red, rest of the mask
yellow), masks.json (what was measured). No model, no network.

    .venv/bin/python experiments/looks_v3/text/run_mask.py
"""
from __future__ import annotations

import json
import time

import numpy as np
from PIL import Image, ImageDraw

from common import HERE, LOOKS, clean_png, type_subjects
from reelgen.looktrace import text


def main() -> None:
    tiles, rows = [], []
    for look in LOOKS:
        for s in type_subjects(look):
            rgb = np.asarray(Image.open(clean_png(look, s["ref"])).convert("RGB"))
            t = time.time()
            ink = text.find_ink(rgb, s)
            secs = round(time.time() - t, 2)
            x0, y0, x1, y1 = [int(v) for v in s["box"]]
            if ink is None:
                rows.append({"look": look, "id": s["id"], "found": False, "seconds": secs})
                view = [max(0, x0 - 30), max(0, y0 - 30), min(rgb.shape[1], x1 + 30), min(rgb.shape[0], y1 + 30)]
                crop = Image.fromarray(rgb[view[1]:view[3], view[0]:view[2]])
                tiles.append((f"{look[:5]} {s['id']} NOT FOUND", crop, crop))
                continue
            ox, oy = ink["origin"]
            m, f = ink["mask"], ink["fill"]
            win = rgb[oy:oy + m.shape[0], ox:ox + m.shape[1]]
            over = win.astype(np.float32)
            over[m & ~f] = 0.35 * over[m & ~f] + 0.65 * np.array([255, 230, 0])
            over[f] = 0.3 * over[f] + 0.7 * np.array([255, 30, 30])
            over = Image.fromarray(over.astype(np.uint8))
            d = ImageDraw.Draw(over)
            d.rectangle((x0 - ox, y0 - oy, x1 - ox - 1, y1 - oy - 1), outline=(0, 255, 255))
            rows.append({"look": look, "id": s["id"], "found": True, "seconds": secs, "subject_box": [x0, y0, x1, y1],
                         "box": ink["box"], "fills": [f_["hex"] for f_ in ink["fills"]], "shares": [f_["share"] for f_ in ink["fills"]],
                         "outline": ink["outline"] and {"hex": ink["outline"]["hex"], "width": ink["outline"]["width"]},
                         "halo": ink["halo"], "glyph_height": ink["glyph_height"], "stroke": ink["stroke"],
                         "rounds": ink["rounds"], "mask_px": int(m.sum()), "fill_px": int(f.sum())})
            tiles.append((f"{look[:5]} {s['id']} fill {rows[-1]['fills']} outline {rows[-1]['outline']} h {ink['glyph_height']}",
                          Image.fromarray(win), over))
    (HERE / "masks.json").write_text(json.dumps(rows, indent=1))
    width, y, placed = 1500, 0, []
    for name, a, b in tiles:
        k = min(1.0, (width - 20) / (2 * a.width))
        a2, b2 = [im.resize((max(1, round(im.width * k)), max(1, round(im.height * k)))) for im in (a, b)]
        placed.append((name, a2, b2, y))
        y += a2.height + 26
    sheet = Image.new("RGB", (width, y + 4), (50, 50, 50))
    d = ImageDraw.Draw(sheet)
    for name, a2, b2, yy in placed:
        d.text((4, yy + 2), name, fill=(255, 255, 0))
        sheet.paste(a2, (0, yy + 16))
        sheet.paste(b2, (a2.width + 12, yy + 16))
    sheet.save(HERE / "masks_sheet.png")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
