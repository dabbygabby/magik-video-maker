"""How this fixture was made (run once, from the repo root; not run by the tests):

    .venv/bin/python tests/fixtures/looktrace/presenter/build_fixture.py

It converts the presenter experiment's data (experiments/looks_v3/presenter/) into the inputs docs/looktrace.md
gives `tidy.build_model`: what `segment.label_parts` is expected to write for this subject.

    clean.png    the cleaned crop at screenshot size (570 x 677). The test helper enlarges it x2 into crop.png, as
                 label_parts does, so the fixture stays small.
    labels.png   1140 x 1354, 0 = not the subject, i + 1 = parts[i]
    figure.png   1140 x 1354, white = the subject (the dotted shadow included)
    parts.json   the parts back to front, each {id, name, kind, thin}

Differences from the experiment's own label map: the collar's lines are part of the jacket, the dotted shadow is a
part (from the experiment's shadow mask), and the eyes and the mouth are the areas of the experiment's x6 re-trace
(its label map had them from boxes, with bits of the glasses frame among the eyes).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXP = ROOT / "experiments/looks_v3/presenter"
sys.path.insert(0, str(ROOT))
from reelgen.looktrace import svgpath as sp  # noqa: E402

OLD = ["shadow", "neck", "tshirt", "jacket", "collar", "ears", "earring", "face_skin", "beard", "mouth", "nose", "eyes",
       "brows", "glasses", "cap", "cap_brim", "cap_badge"]                 # the experiment's ORDER (label = index + 1)
PARTS = [
    {"id": "shadow", "name": "dotted shadow", "kind": "shadow", "thin": False, "from": ["shadow"]},
    {"id": "neck", "name": "neck", "kind": "neck", "thin": False, "from": ["neck"]},
    {"id": "t-shirt", "name": "t-shirt", "kind": "clothing", "thin": False, "from": ["tshirt"]},
    {"id": "jacket", "name": "jacket", "kind": "clothing", "thin": False, "from": ["jacket", "collar"]},
    {"id": "ears", "name": "ears", "kind": "ears", "thin": False, "from": ["ears"]},
    {"id": "earring", "name": "earring", "kind": "accessory", "thin": True, "from": ["earring"]},
    {"id": "face", "name": "face", "kind": "skin", "thin": False, "from": ["face_skin"]},
    {"id": "beard", "name": "beard and moustache", "kind": "facial-hair", "thin": False, "from": ["beard"]},
    {"id": "mouth", "name": "mouth", "kind": "mouth", "thin": True, "from": ["mouth"]},
    {"id": "nose", "name": "nose", "kind": "nose", "thin": False, "from": ["nose"]},
    {"id": "eyes", "name": "eyes", "kind": "eyes", "thin": True, "from": ["eyes"]},
    {"id": "brows", "name": "eyebrows", "kind": "brows", "thin": False, "from": ["brows"]},
    {"id": "glasses", "name": "glasses", "kind": "glasses", "thin": True, "from": ["glasses"]},
    {"id": "cap", "name": "cap crown", "kind": "headwear", "thin": False, "from": ["cap"]},
    {"id": "cap-brim", "name": "cap brim", "kind": "headwear", "thin": False, "from": ["cap_brim"]},
    {"id": "cap-badge", "name": "cap badge", "kind": "accessory", "thin": False, "from": ["cap_badge"]},
]


def main() -> None:
    old = np.asarray(Image.open(EXP / "work/part_labels_clean.png")).astype(np.int16) // 14
    h, w = old.shape
    fig = np.asarray(Image.open(EXP / "work/figure_mask.png").resize((w, h), Image.BICUBIC)) > 127
    shadow = (np.asarray(Image.open(EXP / "work/shadow_mask.png").resize((w, h), Image.BICUBIC)) > 127) & ~fig
    lab = np.zeros((h, w), dtype=np.uint8)
    index = {p["id"]: i + 1 for i, p in enumerate(PARTS)}
    for p in PARTS:
        for name in p["from"]:
            lab[(old == OLD.index(name) + 1) & fig] = index[p["id"]]
    lab[shadow] = index["shadow"]
    tidy = json.loads((EXP / "work/tidy_parts.json").read_text())
    for part, keys in (("eyes", ("eyes:l", "eyes:r")), ("mouth", ("mouth",))):
        area = np.zeros((h, w), dtype=bool)
        for s in tidy["shapes"]:
            if s["part"] in keys:
                area |= sp.raster({"d": s["d"]}, (w, h))
        lab[(lab == index[part]) & ~area] = 0               # the old box-made label: left for tidy to hand to a neighbour
        lab[area & fig] = index[part]
    Image.fromarray(lab).save(HERE / "labels.png", optimize=True)
    Image.fromarray(((fig | shadow) * 255).astype(np.uint8)).convert("1").save(HERE / "figure.png", optimize=True)
    shutil.copyfile(EXP / "presenter_clean.png", HERE / "clean.png")
    (HERE / "parts.json").write_text(json.dumps([{k: p[k] for k in ("id", "name", "kind", "thin")} for p in PARTS], indent=1) + "\n")
    for f in sorted(HERE.iterdir()):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    main()
