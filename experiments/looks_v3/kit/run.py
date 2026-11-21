"""Kit experiment: new characters built only from clean shapes, measured on the artist's own character.

    .venv/bin/python experiments/looks_v3/kit/run.py                 # everything (Claude's recipes are kept)
    .venv/bin/python experiments/looks_v3/kit/run.py boy             # one brief
    .venv/bin/python experiments/looks_v3/kit/run.py --kit           # measure the look's kit again first

Kept between runs: library/looks/in_a_nutshell/trace/kit.json and <brief>/recipes.json. Delete one to redo it.

Writes reconstruction.png / reconstruction.json (the artist's girl rebuilt from her own numbers), <brief>/{lineup.png,
<id>.svg, <id>_hose.json, <id>_rig_sheet.png, result.json} and overview.png next to this file.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent / "adapt"))

from PIL import Image, ImageDraw  # noqa: E402

from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.looktrace import adapt, kit  # noqa: E402
from reelgen.looktrace.render import svg_to_png  # noqa: E402
from run import BRIEFS  # noqa: E402  (the three briefs of the adapt experiment)

LOOK = ROOT / "library/looks/in_a_nutshell"
TITLES = {"boy": "a 10-year-old boy", "woman": "a 25-year-old woman in a kurta with a braid", "uncle": "a 60-year-old shopkeeper with a moustache"}


def reconstruction(k: dict) -> dict:
    """The artist's own character beside the same character rebuilt from the kit's numbers, with the overlap per part."""
    from reelgen.looktrace import redraw
    rec = kit.reconstruct(k, LOOK, scale=1.0)
    face = k["faces"][rec["subject"]]
    clean = kit.clean_subject(LOOK / "trace" / rec["subject"])
    W = face["unit_px"]
    box = (face["axis_px"] - 0.95 * W, face["eye_line_px"] - 1.02 * W, 1.9 * W, 1.6 * W)
    view = f'viewBox="{box[0]:.1f} {box[1]:.1f} {box[2]:.1f} {box[3]:.1f}"'
    theirs = re.sub(r'viewBox="[^"]*"', view, redraw.clean_svg(clean), count=1)
    theirs = re.sub(r'\s(?:width|height)="[^"]*"', "", theirs, count=2)
    ours = f'<svg xmlns="http://www.w3.org/2000/svg" {view}>' + "".join(kit.shape_svg(s) for s in rec["shapes"]) + "</svg>"
    h = 620
    w = int(h * box[2] / box[3])
    paper = clean.get("paper") or "#FFFFFF"
    a = Image.open(svg_to_png(theirs, HERE / "work" / "rec_theirs.png", w, h, background=paper)).convert("RGB")
    b = Image.open(svg_to_png(ours, HERE / "work" / "rec_ours.png", w, h, background=paper)).convert("RGB")
    out = Image.new("RGB", (2 * w + 30, h + 96), (255, 255, 255))
    d = ImageDraw.Draw(out)
    big, small = adapt._font(22), adapt._font(17)
    out.paste(a, (10, 40))
    out.paste(b, (w + 20, 40))
    d.text((10, 8), "the artist's girl, redrawn with clean shapes from the screenshot", fill=(26, 23, 20), font=big)
    d.text((w + 20, 8), "the same girl, built by the maker from the kit's numbers", fill=(26, 23, 20), font=big)
    line = "   ".join(f"{g} {v:.3f}" for g, v in rec["overlap"].items())
    d.text((10, h + 48), "overlap with the artist's own parts (1 = identical; " + f"{kit.OVERLAP_MIN} wanted for head, eyes, brows, cheeks, mouth, hair):", fill=(110, 104, 98), font=small)
    d.text((10, h + 70), line, fill=(26, 23, 20), font=small)
    out.save(HERE / "reconstruction.png")
    res = {"subject": rec["subject"], "overlap": rec["overlap"], "ok": rec["ok"], "wanted": kit.OVERLAP_MIN, "groups": list(kit.GROUPS)}
    (HERE / "reconstruction.json").write_text(json.dumps(res, indent=1))
    return res


def one(key: str, llm: LLM, model: str, cfg: dict) -> tuple[dict, list[dict]]:
    out = HERE / key
    out.mkdir(parents=True, exist_ok=True)
    rp = out / "recipes.json"
    recipes = json.loads(rp.read_text()) if rp.is_file() else None
    t0 = time.time()
    res = kit.make_character(BRIEFS[key], LOOK, llm=llm, model=model, cfg=cfg, n=3, recipes=recipes, dest=out / "lineup.png")
    if recipes is None:
        rp.write_text(json.dumps([c["recipe"] for c in res["candidates"]], indent=1))
    paper = json.loads((LOOK / "trace" / res["kit"]["base"] / "model.json").read_text()).get("paper") or "#EDE6DA"
    rows, report = [], []
    for c in res["candidates"]:
        report.append({k: c[k] for k in ("id", "problems", "notes", "recipe", "layout", "bytes", "rest_diff")} | {"rigged": c["rig"] is not None})
        if not c["svg"]:
            continue
        (out / f"{c['id']}.svg").write_text(c["svg"])
        hose = out / f"{c['id']}_hose.json"
        if c["rig"]:
            hose.write_text(json.dumps(c["rig"], indent=1))
            subprocess.run([sys.executable, str(ROOT / "scripts/rig_sheet.py"), str(hose), str(out / f"{c['id']}_rig_sheet.png")],
                           capture_output=True, text=True, check=False, cwd=str(ROOT))
        rows.append({"name": f"{TITLES[key]} / {c['id']}", "svg": c["svg"], "face_box": c["face_box"], "rig": c["rig"], "paper": paper,
                     "note": ("passes every check" if not c["problems"] else f"{len(c['problems'])} problem(s)") + ": " + c["recipe"]["idea"]})
    result = {"brief": BRIEFS[key], "seconds": round(time.time() - t0, 1), "candidates": report}
    (out / "result.json").write_text(json.dumps(result, indent=1))
    return result, rows


def main() -> None:
    args = sys.argv[1:]
    keys = [a for a in args if a in BRIEFS] or list(BRIEFS)
    cfg = load_config()
    (HERE / "work").mkdir(exist_ok=True)
    llm = LLM(cfg, HERE / "work" / "llm")
    model = cfg.get("model_compose") or cfg["model_default"]
    t0 = time.time()
    k = kit.build_kit(LOOK, force="--kit" in args)
    print(f"kit: base {k['base']}, faces {list(k['faces'])}, skipped {k['skipped']}  ({time.time() - t0:.0f} s)")
    rec = reconstruction(k)
    print("reconstruction:", rec["overlap"], "ok" if rec["ok"] else "NOT ok")
    every = []
    for key in keys:
        res, rows = one(key, llm, model, cfg)
        every += rows
        print(f"\n== {key}  ({res['seconds']:.0f} s)")
        for c in res["candidates"]:
            print(f"  {c['id']}: rigged {c['rigged']}, {c['bytes']} B, rest {c['rest_diff']} | {c['recipe']['idea'][:120]}")
            for p in c["problems"]:
                print(f"      problem: {p}")
            for p in c["notes"]:
                print(f"      note: {p}")
    if len(keys) == len(BRIEFS):
        art = kit.artist_face(k, LOOK, HERE / "work" / "artist_face.png")
        kit.rows_picture(every, HERE / "overview.png", artist=art, height=330,
                         title="New characters from clean shapes only: the artist's face, each candidate's face at the same zoom, the figure, three gestures")


if __name__ == "__main__":
    main()
