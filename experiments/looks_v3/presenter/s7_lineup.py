"""Step 7: the line-up (original | traced and tidied | new character | old loop's result) and Jev's verdict.

    .venv/bin/python experiments/looks_v3/presenter/s7_lineup.py            # answers cached in work/jev_verdict.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from jev import IMG, ask, choice, score  # noqa: E402

W, H = 570, 677
OLD = ROOT / "library/looks/paper_editorial/recreation/round_6.png"
OLD_BOX = (572, 1500, 1080, 2104)          # the presenter in the old loop's best round, same framing as ours

Q = ("`reference` is a portrait drawn by an illustrator. `a` and `b` are two drawings of OTHER people, made by two "
     "different methods. Ignore who the person is, their clothes, hat, glasses, hair and all colours, and ignore the "
     "background. Judge only HOW it is drawn: the construction of the head and its proportions, the three-quarter "
     "angle, how the shading planes are placed, the softness and quality of the edges. Which of the two is drawn "
     "more like `reference`?")
SCALE = ["the head is built the same way (same three-quarter angle, volumes and proportions)",
         "the shading planes are placed and shaped the same way", "the edges and curves have the same quality"]
OPTS = {"a": "`a` is drawn more like `reference`", "b": "`b` is drawn more like `reference`"}


def font(size: int):
    for f in ("assets/fonts/BricolageGrotesque.ttf", "assets/fonts/Poppins-ExtraBold.ttf"):
        if (ROOT / f).is_file():
            return ImageFont.truetype(str(ROOT / f), size)
    return ImageFont.load_default()


def panels() -> dict[str, Image.Image]:
    old = Image.open(OLD).convert("RGB").crop(OLD_BOX).resize((W, H), Image.LANCZOS)
    old.save(WORK / "old_loop_presenter.png")
    return {"original": Image.open(HERE / "presenter_clean.png").convert("RGB"),
            "traced and tidied": Image.open(HERE / "traced_tidy.png").convert("RGB"),
            "new character (ours)": Image.open(WORK / "new_character_half.png").convert("RGB"),
            "old loop's result": old}


def lineup(ps: dict[str, Image.Image]) -> None:
    gap, top = 14, 40
    out = Image.new("RGB", (len(ps) * W + (len(ps) + 1) * gap, H + top + gap), (255, 255, 255))
    d = ImageDraw.Draw(out)
    f = font(22)
    for i, (label, im) in enumerate(ps.items()):
        x = gap + i * (W + gap)
        out.paste(im.resize((W, H), Image.LANCZOS), (x, top))
        d.text((x + 2, 8), label, fill=(26, 23, 20), font=f)
    out.save(HERE / "lineup.png")


def head(im: Image.Image, box) -> Image.Image:
    return im.crop(box).resize((560, 560), Image.LANCZOS)


def judge(ps: dict[str, Image.Image]) -> dict:
    cache = WORK / "jev_verdict.json"
    if cache.is_file():
        return json.loads(cache.read_text())
    ref, new, old, tidy = ps["original"], ps["new character (ours)"], ps["old loop's result"], ps["traced and tidied"]
    out = {"question": Q, "runs": [], "requests": 0}
    t0 = time.time()

    def one(name: str, r_im, first, second, first_name: str, second_name: str) -> None:
        r = ask({"reference": IMG(r_im, 1024), "a": IMG(first, 1024), "b": IMG(second, 1024)},
                {"closer": choice(Q, OPTS),
                 "a_like": score("How much is `a` drawn like `reference` (construction, shading planes, edges; not who it is)?",
                                 SCALE),
                 "b_like": score("How much is `b` drawn like `reference` (construction, shading planes, edges; not who it is)?",
                                 SCALE)})
        out["requests"] += 1
        out["runs"].append({"view": name, "a": first_name, "b": second_name, "answers": r.get("answers", r)})

    hb = (130, 30, 490, 390)                               # head and hat, same box in all four pictures
    one("whole figure", ref, new, old, "new", "old")
    one("whole figure", ref, old, new, "old", "new")
    one("head only", head(ref, hb), head(new, hb), head(old, hb), "new", "old")
    one("head only", head(ref, hb), head(old, hb), head(new, hb), "old", "new")
    # control: the tidied trace of the reference itself against the old loop (should be a clear win for the trace)
    one("control: tidied trace vs old", ref, tidy, old, "tidy", "old")
    one("control: tidied trace vs old", ref, old, tidy, "old", "tidy")
    out["seconds"] = round(time.time() - t0, 1)
    cache.write_text(json.dumps(out, indent=1))
    return out


def extra(ps: dict[str, Image.Image]) -> dict:
    """Two follow-ups after the first verdict came back near a coin flip: (1) plain yes / no facts about each
    candidate, (2) the same A/B with the traced glasses and beard put back on ours (a diagnostic, not a deliverable)."""
    cache = WORK / "jev_extra.json"
    if cache.is_file():
        return json.loads(cache.read_text())
    from jev import noul
    ref, new, old = ps["original"], ps["new character (ours)"], ps["old loop's result"]
    diag = Image.open(WORK / "diagnostic_glasses_beard.png").convert("RGB")
    out = {"requests": 0, "facts": {}, "diagnostic": []}
    facts = {
        "three_quarter": "The head in `x` is turned in a three-quarter view with real volume (one ear visible, the far side of the face shortened), not a flat front-facing symbol.",
        "organic": "The outlines in `x` are organic drawn curves, not shapes built from geometric primitives such as circles, ellipses and rounded rectangles.",
        "soft_planes": "The face in `x` is shaded with soft planes that follow the form of the head.",
        "white_border": "The figure in `x` has a thick white sticker border all around it.",
        "same_hand": "`x` could have been drawn by the same illustrator as `reference`.",
    }
    for name, im in (("reference_itself", ref), ("new", new), ("old", old)):
        r = ask({"reference": IMG(ref, 1024), "x": IMG(im, 1024)}, {k: noul(v) for k, v in facts.items()})
        out["requests"] += 1
        out["facts"][name] = {k: v.get("noul") for k, v in r["answers"].items()}
    for first, second, fn, sn in ((diag, old, "ours+glasses+beard", "old"), (old, diag, "old", "ours+glasses+beard")):
        r = ask({"reference": IMG(ref, 1024), "a": IMG(first, 1024), "b": IMG(second, 1024)}, {"closer": choice(Q, OPTS)})
        out["requests"] += 1
        out["diagnostic"].append({"a": fn, "b": sn, "answer": r["answers"]["closer"]})
    cache.write_text(json.dumps(out, indent=1))
    return out


def main() -> None:
    ps = panels()
    lineup(ps)
    v = judge(ps)
    e = extra(ps)
    print(json.dumps(e, indent=1))
    for r in v["runs"]:
        print(r["view"], "| a =", r["a"], "b =", r["b"], "|", json.dumps(r["answers"]))
    print("requests", v["requests"], "seconds", v.get("seconds"))


if __name__ == "__main__":
    main()
