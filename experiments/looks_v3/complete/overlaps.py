"""Step 1 for real: ask Claude who is in front of whom in the four screenshots the five damaged subjects come from.

    .venv/bin/python experiments/looks_v3/complete/overlaps.py

Writes <look>/overlaps_r<n>.json (and prints them). Answers are cached: a re-run costs nothing.
"""
from __future__ import annotations

import json
import time

from common import CASES, HERE, CachedLLM, look_rows, spent

from reelgen.looktrace import complete as cp

done = set()
for look, sid in CASES:
    td, rows = look_rows(look)
    ref = next(r["ref"] for r in rows if r["id"] == sid)
    if (look, ref) in done:
        continue
    done.add((look, ref))
    subjects = [r for r in rows if r["ref"] == ref]
    llm = CachedLLM(f"{look}_r{ref}")
    model = llm.cfg.get("model_look") or llm.cfg["model_compose"]
    t = time.time()
    overlaps = cp.find_overlaps(td / "refs" / f"{ref}_clean.png", subjects, llm=llm, model=model)
    out = HERE / look
    out.mkdir(exist_ok=True)
    (out / f"overlaps_r{ref}.json").write_text(json.dumps({"overlaps": overlaps, "relations": cp.relate(subjects, overlaps)}, indent=1))
    print(f"{look} screenshot {ref}: {len(cp.touching_pairs(subjects))} pairs asked, {len(overlaps)} overlap, {time.time() - t:.1f}s")
    for o in overlaps:
        print(f"   {o['front']} in front of {o['behind']}" + (f", held by {o['held_by']}" if o["held_by"] else "")
              + (f", but {o['front_parts']} of {o['behind']} in front" if o["front_parts"] else "") + f"  ({o['why']})")
print("spent:", spent()["claude"], "Claude calls")
