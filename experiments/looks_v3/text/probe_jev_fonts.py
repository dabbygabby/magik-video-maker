"""Can Jev pick a typeface? For styles where the code's pick is clear (and two where it is a toss-up), show Jev the
picture's letters over the candidates set in black on white and ask which row is closest. jev_fonts_<order>.json, jev_fonts/*.png.

    .venv/bin/python experiments/looks_v3/text/probe_jev_fonts.py [best-first | reversed]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from common import HERE, cached_ask, clean_png, type_subjects
from reelgen.looktrace import jev, text

CASES = [("paper_editorial", "r2-headline", 0), ("paper_editorial", "r3-headline", 1), ("paper_editorial", "r2-section-label", 0),
         ("in_a_nutshell", "r1-headline", 0), ("in_a_nutshell", "r5-headline", 0), ("paper_editorial", "r1-corner-label", 0),
         ("in_a_nutshell", "r3-caption", 0)]
LETTERS = "ABCDEF"
ORDER = sys.argv[1] if len(sys.argv) > 1 else "best-first"


def main() -> None:
    (HERE / "jev_fonts").mkdir(exist_ok=True)
    rows = []
    for look, sid, si in CASES:
        rec = json.loads((HERE / look / sid / "type.json").read_text())
        s = next(x for x in type_subjects(look) if x["id"] == sid)
        ink = text.find_ink(clean_png(look, s["ref"]), s)
        run = max((r for r in rec["runs"] if r["style"] == si), key=lambda r: len(r["text"]))
        ox, oy = ink["origin"]
        x0, y0, x1, y1 = run["box"]
        mask = ink["fill"][y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        cands = [c for c in rec["styles"][si]["candidates"] if not c.get("error")][:5]
        best = cands[0]
        if ORDER == "reversed":
            cands = cands[::-1]
        k = max(1.0, 70 / mask.shape[0])
        size = (round(mask.shape[1] * k), round(mask.shape[0] * k))
        strips = [Image.fromarray((~mask * 255).astype(np.uint8)).resize(size, Image.LANCZOS)]
        for c in cands:
            path = text.tryout_font(c["family"], c["weight"], c["italic"])
            fit = text.fit_run(mask, run["text"], Path(path), c["weight"])
            got, _, _ = text.set_text(text._font(Path(path), fit["size"] * k, c["weight"]), run["text"], fit["tracking"] * k)
            strips.append(Image.fromarray((~got * 255).astype(np.uint8)))
        w = max(im.width for im in strips) + 90
        gap = 26
        sheet = Image.new("RGB", (w, sum(im.height + gap for im in strips) + 10), (255, 255, 255))
        d, y = ImageDraw.Draw(sheet), 8
        for i, im in enumerate(strips):
            d.text((8, y + im.height // 2 - 6), "picture" if i == 0 else LETTERS[i - 1], fill=(200, 0, 0))
            sheet.paste(im.convert("RGB"), (80, y))
            y += im.height + gap
        sheet.save(HERE / "jev_fonts" / f"{ORDER}_{look}_{sid}_{si}.png")
        options = {LETTERS[i]: f"row {LETTERS[i]}" for i in range(len(cands))}
        reply = cached_ask({"pic": jev.IMG(sheet)}, {"closest": jev.choice(
            "`pic` shows the same words several times. The top row, marked 'picture', is the original lettering. Which lettered "
            "row is set in the typeface closest to the top row: same letter shapes, same stroke thickness, same width?", options)})
        a = reply["answers"]["closest"]
        rows.append({"look": look, "id": sid, "style": si, "text": run["text"],
                     "code": [f'{LETTERS[i]} {c["family"]} {c["weight"]} {c["score"]:.2f}' for i, c in enumerate(cands)],
                     "jev_choice": a["choice"], "jev_confidence": a["confidence"],
                     "jev_probabilities": {key: round(v, 2) for key, v in a["probabilities"].items()},
                     "order": ORDER, "agree": cands[LETTERS.index(a["choice"])] is best, "tokens": reply["usage"]["input_tokens"]})
        print(json.dumps(rows[-1]))
    print("agree", sum(r["agree"] for r in rows), "of", len(rows))
    (HERE / f"jev_fonts_{ORDER}.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
