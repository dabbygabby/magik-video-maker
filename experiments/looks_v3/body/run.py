"""Body experiment: full standing, rigged figures for characters built from traced parts.

    .venv/bin/python experiments/looks_v3/body/run.py                          # everything (Claude and Jev answers are kept)
    .venv/bin/python experiments/looks_v3/body/run.py in_a_nutshell boy        # one look, one brief

Kept between runs: the look's body spec (library/looks/<look>/trace/body.json), recipes.json, outfits.json and
scores.json per brief. Delete one to ask again; a second run only redraws.

Writes <look>/<brief>/{<id>.svg, <id>_bust.svg, <id>_hose.json, <id>_rig_sheet.png, rows.png, result.json} and
overview.png next to this file.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent / "adapt"))

from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.looktrace import adapt, body, jev  # noqa: E402
from run import BRIEFS  # noqa: E402  (the adapt experiment's three briefs)

# look -> briefs; bases a candidate may be built on (the clown is too much of a guess to be a base)
PLAN = {"in_a_nutshell": (("boy", "woman", "uncle"), ("r2-girl", "r3-wizard")),
        "paper_editorial": (("uncle",), None)}
TITLES = {"boy": "a 10-year-old boy", "woman": "a 25-year-old woman in a kurta with a braid", "uncle": "a 60-year-old shopkeeper with a moustache"}


def recipes_for(look: str, key: str, ds, llm, model, bases) -> list[dict]:
    mine = HERE / look / key / "recipes.json"
    if mine.is_file():
        return json.loads(mine.read_text())
    theirs = HERE.parent / "adapt" / look / key / "recipes.json"
    recipes = json.loads(theirs.read_text()) if theirs.is_file() else []
    recipes = [r for r in recipes if not adapt.recipe_problems(r, ds)]
    if not recipes:                                               # the look was re-traced since: ask again
        recipes = adapt.write_recipes(BRIEFS[key], ds, llm=llm, model=model, n=3)
    if bases:
        recipes = [r for r in recipes if r["base"] in bases]
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_text(json.dumps(recipes, indent=1))
    return recipes


def one(look: str, key: str, llm: LLM, model: str, cfg: dict, bases) -> tuple[dict, list[dict]]:
    out = HERE / look / key
    out.mkdir(parents=True, exist_ok=True)
    look_dir = ROOT / "library/looks" / look
    ds = adapt.donors(look_dir)
    by = {d["id"]: d for d in ds}
    recipes = recipes_for(look, key, ds, llm, model, bases)
    op, sp_ = out / "outfits.json", out / "scores.json"
    outfits = json.loads(op.read_text()) if op.is_file() else None
    scores = json.loads(sp_.read_text()) if sp_.is_file() else None
    t0 = time.time()
    res = body.cast_character(BRIEFS[key], look_dir, llm=llm, model=model, cfg=cfg, n=len(recipes), recipes=recipes,
                              outfits=[outfits[r["id"]] for r in recipes] if outfits else None,
                              ask=None if scores else jev.ask, dest=out / "rows.png")
    cands = res["candidates"]
    if outfits is None:
        op.write_text(json.dumps({c["id"]: c["outfit"] for c in cands if c["outfit"]}, indent=1))
    if scores is None:
        scores = {c["id"]: c["scores"] for c in cands}
        sp_.write_text(json.dumps(scores, indent=1))
    rows, report = [], []
    for c in cands:
        c["scores"] = scores.get(c["id"]) or c["scores"]
        row = {"id": c["id"], "base": c["base"], "idea": (c["recipe"] or {}).get("idea"), "problems": c["problems"], "notes": c["notes"],
               "scores": c["scores"], "outfit": c["outfit"], "layout": c["layout"], "rigged": c["rig"] is not None,
               "rest_diff": c.get("rest_diff"), "bytes": c.get("bytes")}
        report.append(row)
        if not c["svg"]:
            continue
        (out / f"{c['id']}.svg").write_text(c["svg"])
        (out / f"{c['id']}_bust.svg").write_text(c["bust_svg"])
        hose = out / f"{c['id']}_hose.json"
        if c["rig"]:
            hose.write_text(json.dumps(c["rig"], indent=1))
            subprocess.run([sys.executable, str(ROOT / "scripts/rig_sheet.py"), str(hose), str(out / f"{c['id']}_rig_sheet.png")],
                           capture_output=True, text=True, check=False, cwd=str(ROOT))
        else:
            hose.unlink(missing_ok=True)
        s = c["scores"] or {}
        bits = [f"{len(c['problems'])} problem(s)" if c["problems"] else "passes every check"]
        if s.get("same_artist") is not None:
            bits.append(f"Jev: same artist {s['same_artist']:.2f}, same head as the bust {s.get('same_as_bust') or 0:.2f}")
        rows.append({"name": f"{look} / {TITLES[key]} / {c['id']} (from {c['base']})", "crop": by[c["base"]]["crop"], "bust_svg": c["bust_svg"],
                     "svg": c["svg"], "rig": c["rig"], "paper": c["paper"], "note": ", ".join(bits)})
    body.rows_picture(rows, out / "rows.png")
    result = {"look": look, "brief": BRIEFS[key], "seconds": round(time.time() - t0, 1), "spec": res["spec"], "candidates": report}
    (out / "result.json").write_text(json.dumps(result, indent=1))
    return result, rows


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    looks = [a for a in args if a in PLAN] or list(PLAN)
    keys = [a for a in args if a in BRIEFS]
    cfg = load_config()
    llm = LLM(cfg, HERE / "work" / "llm")
    model = cfg.get("model_compose") or cfg["model_default"]
    every = []
    for look in looks:
        briefs, bases = PLAN[look]
        for key in [k for k in briefs if not keys or k in keys]:
            res, rows = one(look, key, llm, model, cfg, bases)
            every += rows
            print(f"\n== {look} / {key}  ({res['seconds']:.0f} s)")
            for c in res["candidates"]:
                s = c["scores"] or {}
                print(f"  {c['id']} base {c['base']}: rigged {c['rigged']}, artist {s.get('same_artist')} person {s.get('same_person')} "
                      f"bust {s.get('same_as_bust')} | {c['outfit'] and c['outfit']['top']}")
                for p in c["problems"]:
                    print(f"      problem: {p}")
                for p in c["notes"]:
                    print(f"      note: {p}")
    if every and not args:
        body.rows_picture(every, HERE / "overview.png", height=340, title="Full standing figures from traced heads: original, bust, full figure, four gestures of its rig")


if __name__ == "__main__":
    main()
