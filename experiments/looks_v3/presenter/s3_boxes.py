"""Step 3a: ask Jev image for a Box per part of the presenter. Answers are cached in work/jev_boxes.json.

    .venv/bin/python experiments/looks_v3/presenter/s3_boxes.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
sys.path.insert(0, str(HERE.parent))
from jev import IMG, ask, box, noul, pixels  # noqa: E402

PARTS = {
    "cap": "the whole baseball cap on the man's head in `pic`, crown and green brim together",
    "cap_brim": "only the dark green brim (visor) of the cap in `pic`",
    "cap_badge": "the square patch on the front of the cap in `pic` (green border, picture of a dog, a word)",
    "face_skin": "the man's face in `pic` from the cap brim down to the bottom of his chin, without the ears",
    "ear_l": "the ear on the left side of the picture in `pic` (mostly hidden behind the face)",
    "ear_r": "the ear on the right side of the picture in `pic`, the fully visible one",
    "glasses": "the black-framed glasses in `pic`, both lenses and the bridge and the arm that goes to the ear",
    "eye_l": "the eye on the left side of the picture in `pic` (white, iris and eyelid), not the glasses",
    "eye_r": "the eye on the right side of the picture in `pic` (white, iris and eyelid), not the glasses",
    "brow_l": "the eyebrow on the left side of the picture in `pic`",
    "brow_r": "the eyebrow on the right side of the picture in `pic`",
    "nose": "the man's nose in `pic`",
    "mouth": "the man's mouth in `pic`: lips, teeth and the inside of the mouth only, not the beard",
    "beard": "the man's ginger beard and moustache in `pic`",
    "neck": "the man's bare neck in `pic`, between the beard and the t-shirt",
    "jacket": "the green jacket (overshirt) in `pic`, both sides",
    "collar_l": "the jacket's collar flap on the left side of the picture in `pic`",
    "collar_r": "the jacket's collar flap on the right side of the picture in `pic`",
    "tshirt": "the black t-shirt in `pic`",
    "shadow": "the band of black halftone dots that runs along the right edge of the man in `pic`",
    "earring": "the small black earring in the earlobe in `pic`",
}


def main() -> None:
    cache = WORK / "jev_boxes.json"
    src = WORK / "presenter_cut.png"
    im = Image.open(src).convert("RGB")
    big = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    if cache.is_file():
        data = json.loads(cache.read_text())
    else:
        t = time.time()
        pic = IMG(big)
        questions = {k: box(v) for k, v in PARTS.items()}
        questions["white_edge"] = noul("Does the man in `pic` have a white outline (like the white border of a cut-out sticker) all around his silhouette?")
        r = ask({"pic": pic}, questions)
        data = {"answers": r["answers"], "seconds": round(time.time() - t, 1), "requests": 1, "raw_keys": list(r.keys())}
        cache.write_text(json.dumps(data, indent=1))
    out = {}
    vis = big.copy()
    d = ImageDraw.Draw(vis)
    for k in PARTS:
        a = data["answers"].get(k, {})
        b = a.get("box")
        if not b:
            print(k, "NO BOX", a)
            continue
        l, t_, r_, bo = pixels(b, im.size)
        out[k] = {"box": [l, t_, r_, bo], "confidence": a.get("confidence", b.get("confidence"))}
        d.rectangle([l * 2, t_ * 2, r_ * 2, bo * 2], outline=(230, 30, 30), width=2)
        d.text((l * 2 + 3, t_ * 2 + 2), k, fill=(230, 30, 30))
        print(f"{k:10s} {out[k]['box']}  conf {out[k]['confidence']}")
    print("white_edge:", data["answers"].get("white_edge"))
    print("seconds:", data.get("seconds"))
    vis.save(WORK / "jev_boxes.png")
    (WORK / "part_boxes.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
