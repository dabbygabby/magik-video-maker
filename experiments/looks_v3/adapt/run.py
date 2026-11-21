"""Adapt experiment: three briefs in each traced look, four recipes each, line-up and acting sheet per brief.

    .venv/bin/python experiments/looks_v3/adapt/run.py                       # everything (recipes and Jev answers are cached)
    .venv/bin/python experiments/looks_v3/adapt/run.py paper_editorial uncle # one look, one brief

Recipes (recipes.json) and Jev's answers (scores.json) are kept; delete one to ask again. A second run only rebuilds
the drawings and pictures from them.

Writes <look>/<brief>/{lineup.png, acting_sheet.png, <candidate>.svg, recipes.json, result.json} next to this file.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.looktrace import adapt, jev  # noqa: E402

LOOKS = ("paper_editorial", "in_a_nutshell")
N = 4
BRIEFS = {
    "uncle": {"id": "sharma_uncle", "name": "Sharma uncle", "role": "kirana shopkeeper", "age": 60,
              "look": "stout, grey hair thinning on top, thick grey moustache, cream kurta under a brown waistcoat",
              "palette": ["#F2E6CF", "#7A4B2A", "#9A9A9A", "#B9824F"],
              "personality": "warm, talkative, a little sly: raised brows and a tilted head"},
    "woman": {"id": "meera", "name": "Meera", "role": "young schoolteacher", "age": 25,
              "look": "slim, long black hair in one braid over her shoulder, small red bindi, mustard yellow kurta",
              "palette": ["#D9A21B", "#1E1A1A", "#C98B5E", "#B03A2E"],
              "personality": "calm and observant, small smiles"},
    "boy": {"id": "chintu", "name": "Chintu", "role": "curious kid", "age": 10,
            "look": "small and skinny, big round eyes, short messy black hair, red t-shirt",
            "palette": ["#D23B2E", "#1E1A1A", "#C98B5E", "#2F5DA8"],
            "personality": "restless, wide-eyed, grins a lot"},
}


def one(look: str, key: str, llm: LLM, model: str) -> dict:
    out = HERE / look / key
    out.mkdir(parents=True, exist_ok=True)
    ds = adapt.donors(ROOT / "library/looks" / look)
    by = {d["id"]: d for d in ds}
    rp = out / "recipes.json"
    t0 = time.time()
    if rp.is_file():
        recipes = json.loads(rp.read_text())
    else:
        recipes = adapt.write_recipes(BRIEFS[key], ds, llm=llm, model=model, n=N)
        rp.write_text(json.dumps(recipes, indent=1))
    t_llm = time.time() - t0
    cands, rows = [], []
    for r in recipes:
        row = {"id": r["id"], "idea": r["idea"], "base": r["base"]}
        try:
            built = adapt.run_recipe(r, ds)
        except adapt.RecipeError as e:
            row["error"] = str(e)
            rows.append(row)
            continue
        probs = adapt.check_character(built["svg"], changes=built["changes"])
        (out / f"{r['id']}.svg").write_text(built["svg"])
        row.update(problems=probs, changes=built["changes"], notes=built["notes"], stats=built["stats"], rig=built["rig"])
        rows.append(row)
        cands.append({"name": f"{r['id']} (from {r['base']})", "svg": built["svg"], "paper": built["paper"],
                      "crop": by[r["base"]]["crop"], "note": f"{len(probs)} problem(s), {built['stats']['bytes'] // 1024} KB",
                      "row": row})
    sp = out / "scores.json"
    bases = list(dict.fromkeys(by[c["row"]["base"]]["crop"] for c in cands))
    cached = json.loads(sp.read_text()) if sp.is_file() else None
    asked = [0]

    def ask(state, questions):
        asked[0] += 1
        return jev.ask(state, questions)

    if cached and len(cached) == len(cands):
        answers = iter(cached)
        scores = adapt.lineup(cands, bases, out / "lineup.png",
                              ask=lambda s, q: {"answers": {"artist": {"noul": (a := next(answers))["same_artist"]},
                                                            "person": {"noul": a["same_person"]}, "logo": {"noul": a["logo"]}}})
    else:
        scores = adapt.lineup(cands, bases, out / "lineup.png", ask=ask)
        sp.write_text(json.dumps(scores, indent=1))
    for c, s in zip(cands, scores):
        c["row"]["jev"] = s
    # the acting sheet of the candidate with the fewest problems, then the best "same artist"
    if cands:
        best = min(cands, key=lambda c: (len(c["row"]["problems"]), -(c["row"]["jev"].get("same_artist") or 0)))
        adapt.acting_sheet(best["svg"], out / "acting_sheet.png", paper=best["paper"])
        for c in cands:
            c["row"]["acting_sheet"] = c is best
    result = {"look": look, "brief": BRIEFS[key], "seconds_recipes": round(t_llm, 1), "jev_requests": asked[0], "candidates": rows}
    (out / "result.json").write_text(json.dumps(result, indent=1))
    return result


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    looks = [a for a in args if a in LOOKS] or list(LOOKS)
    keys = [a for a in args if a in BRIEFS] or list(BRIEFS)
    cfg = load_config()
    llm = LLM(cfg, HERE / "work" / "llm")
    model = cfg.get("model_compose") or cfg["model_default"]
    for look in looks:
        for key in keys:
            t0 = time.time()
            res = one(look, key, llm, model)
            print(f"\n== {look} / {key}  ({time.time() - t0:.0f} s, recipes {res['seconds_recipes']} s, Jev {res['jev_requests']})")
            for c in res["candidates"]:
                if "error" in c:
                    print(f"  {c['id']}: DID NOT RUN: {c['error'][:300]}")
                    continue
                j = c.get("jev") or {}
                print(f"  {c['id']} base {c['base']}: artist {j.get('same_artist')} person {j.get('same_person')} logo {j.get('logo')} "
                      f"| {c['stats']['bytes']} B, {c['stats']['paths']} paths | {c['idea'][:110]}")
                for p in c["problems"]:
                    print(f"      problem: {p}")


if __name__ == "__main__":
    main()
