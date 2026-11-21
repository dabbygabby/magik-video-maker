"""Before / after for the two characters that had lettering traced into them: cut the character into parts and build
its model again, this time from the text-free picture, with the studio's own code (look_trace._trace_subject).

    .venv/bin/python experiments/looks_v3/text/run_trace.py

Writes in_a_nutshell/<subject>_after/ (crop, labels, model, tidy, compare), before_after_<subject>.png (crop with
lettering | traced before | text-free crop | traced after) and before_after.json. Two Claude calls (cached).
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image, ImageDraw

from common import HERE, CachedLLM, clean_png, model_for, spent, subjects, trace_dir
from reelgen.studio import look_trace

LOOK = "in_a_nutshell"
WHO = ("r4-chicken", "r2-girl")


def diff(a: Image.Image, b: Image.Image, where: np.ndarray | None = None) -> float:
    x = np.abs(np.asarray(a.convert("RGB"), dtype=np.float32) - np.asarray(b.convert("RGB").resize(a.size), dtype=np.float32)).mean(axis=2) / 255
    return round(float(x[where].mean() if where is not None and where.any() else x.mean()), 4)


def main() -> None:
    mods = look_trace._mods()
    rows = []
    for sid in WHO:
        row = next(s for s in subjects(LOOK) if s["id"] == sid)
        n = row["ref"]
        before_dir = trace_dir(LOOK) / sid
        after_root = HERE / LOOK / "after"
        subject = {**row, "id": sid}
        llm = CachedLLM(f"after-{sid}")
        look_trace._trace_subject(mods, HERE / LOOK / f"{n}_textfree.png", subject, after_root, llm, model_for(llm.cfg), lambda s: None)
        after_dir = after_root / sid
        if subject.get("error"):
            rows.append({"id": sid, "error": subject["error"]})
            print(rows[-1])
            continue
        crop_b, tidy_b = Image.open(before_dir / "crop.png"), Image.open(before_dir / "tidy.png")
        crop_a, tidy_a = Image.open(after_dir / "crop.png"), Image.open(after_dir / "tidy.png")
        # where the lettering was, in the crop's pixels: the two crops differ only there
        gone = np.abs(np.asarray(crop_b.convert("RGB"), dtype=np.int32) - np.asarray(crop_a.convert("RGB").resize(crop_b.size), dtype=np.int32)).max(axis=2) > 24
        figure = np.asarray(Image.open(after_dir / "figure.png").convert("L").resize(crop_b.size)) > 127
        rows.append({
            "id": sid,
            "studio_diff_before": row.get("diff"), "studio_diff_after": subject.get("diff"),
            "paths_before": row.get("paths"), "paths_after": subject.get("paths"),
            "lettering_share_of_crop": round(float(gone.mean()), 4),
            "lettering_share_of_figure": round(float((gone & figure).sum() / max(1, figure.sum())), 4),
            "traced_vs_textfree_before": diff(crop_a, tidy_b), "traced_vs_textfree_after": diff(crop_a, tidy_a),
            "same_where_lettering_was_before": diff(crop_a, tidy_b, gone & figure),
            "same_where_lettering_was_after": diff(crop_a, tidy_a, gone & figure),
            "same_elsewhere_before": diff(crop_a, tidy_b, ~gone & figure), "same_elsewhere_after": diff(crop_a, tidy_a, ~gone & figure),
        })
        print(rows[-1])
        tiles = [("reference crop", crop_b), ("traced before", tidy_b), ("text-free crop", crop_a), ("traced after", tidy_a)]
        hgt = 900
        ims = [im.convert("RGB").resize((round(im.width * hgt / im.height), hgt), Image.LANCZOS) for _, im in tiles]
        sheet = Image.new("RGB", (sum(i.width + 8 for i in ims), hgt + 26), (40, 40, 40))
        d, x = ImageDraw.Draw(sheet), 0
        for (name, _), im in zip(tiles, ims):
            d.text((x + 6, 6), name, fill=(255, 255, 0))
            sheet.paste(im, (x, 26))
            x += im.width + 8
        sheet.save(HERE / f"before_after_{sid}.png")
    (HERE / "before_after.json").write_text(json.dumps(rows, indent=1))
    print("spent", spent())


if __name__ == "__main__":
    main()
