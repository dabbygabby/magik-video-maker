"""Run find_subjects and label_parts for real on one picture (answers cached, see common.py).

    .venv/bin/python experiments/looks_v3/segment/run.py <name> <picture> [subject ids to label ...]

Writes experiments/looks_v3/segment/<name>/subjects.json and subjects.png (the boxes drawn on the picture), then for
each subject id given: <name>/<subject>/{crop,labels,figure,sheet}.png, labels.json and labels_overlay.png.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import HERE, ROOT, CachedLLM, cached_ask, model_for, overlay, spent

from reelgen.looktrace import segment as sg


def main() -> None:
    name, picture, wanted = sys.argv[1], ROOT / sys.argv[2], sys.argv[3:]
    out = HERE / name
    out.mkdir(exist_ok=True)
    llm = CachedLLM(name)
    model = model_for(llm.cfg)
    t = time.time()
    subjects = sg.find_subjects(picture, llm=llm, model=model, ask=cached_ask)
    print(f"find_subjects: {len(subjects)} subjects in {time.time() - t:.1f}s (model {model})")
    (out / "subjects.json").write_text(json.dumps(subjects, indent=1, ensure_ascii=False))
    im = Image.open(picture).convert("RGB")
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(size=max(16, im.height // 70))
    for s in subjects:
        colour = {"character": (230, 30, 30), "prop": (30, 90, 230), "type": (20, 150, 60)}.get(s["kind"], (150, 150, 150))
        d.rectangle(s["box"], outline=colour, width=3)
        d.text((s["box"][0] + 5, s["box"][1] + 3), f"{s['id']} {s['confidence']}", font=font, fill=colour)
        print(f"  {s['id']:16s} {s['kind']:10s} box {s['box']} conf {s['confidence']}  name \"{s['name']}\"  describe \"{s['describe']}\"")
        print("      parts:", "; ".join(f"{p['id']}{'*' if p['thin'] else ''} = {p['name']} ({p['describe']})" for p in s["parts"]) or "none")
    im.save(out / "subjects.png")
    for sid in wanted:
        subject = next(s for s in subjects if s["id"] == sid)
        t = time.time()
        res = sg.label_parts(picture, subject, out / sid, llm=llm, model=model, ask=cached_ask)
        labels = np.asarray(Image.open(res["labels"]))
        overlay(Image.open(res["crop"]), labels, res["parts"], out / sid / "labels_overlay.png")
        print(f"label_parts {sid}: {res['regions']} regions on {res['sheets']} sheets, radius {res['radius']}, folded "
              f"{res['unlabelled']}, flagged {res['flagged']}, changed {res['changed']}, {time.time() - t:.1f}s")
        print("      pixels:", res["pixels"])
    print("spent so far:", spent())


if __name__ == "__main__":
    main()
