"""Step 3 of a new story: run the design kit from a spec JSON (see docs/series-mode.md, "A new story").

    .venv/bin/python scripts/design_from_spec.py work/<design-job>/design_spec.json

Spec: {"bible", "rig": [character ids with legs], "views": [ids], "poses": {id: ["sitting", ...]},
"pose_briefs": {pose: brief}, "pose_briefs_by_char": {cid: {pose: brief}}, "props": {id: {...}}, "extras": {...}, "angles": {setting: {name: {...}}}};
work/they-did-it-design/design_spec.json is a full example. Calls Claude (Opus), roughly $0.25-0.5 per drawing.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from reelgen.config import load_config, load_env
from reelgen import design
from reelgen.poses import ensure_poses
load_env(); cfg = load_config()
spec = json.loads(Path(sys.argv[1]).read_text())
bp = Path(spec["bible"])
t0 = time.time()
def tup(d):
    out = {}
    for k, v in d.items():
        v = dict(v)
        for f in ("viewbox", "ground"):
            if f in v: v[f] = tuple(v[f])
        out[k] = v
    return out
if spec.get("extras"):
    design.ensure_extras(bp, cfg, extras=spec["extras"])
design.ensure_rig_upgrade(bp, cfg, characters=spec["rig"])
jobs = [lambda: design.ensure_views(bp, cfg, characters=spec["views"]),
        lambda: design.ensure_props(bp, cfg, props=tup(spec.get("props", {})))]
for sid, angles in spec.get("angles", {}).items():
    jobs.append(lambda sid=sid, angles=angles: design.ensure_set_angles(bp, cfg, sid, angles=angles))
with ThreadPoolExecutor(max_workers=8) as ex:
    futs = [ex.submit(f) for f in jobs]
    for f in futs:
        try:
            print(f.result() and "ok")
        except Exception as e:
            print("FAILED:", e)
from reelgen import poses as P
for name, brief in spec.get("pose_briefs", {}).items():
    P.POSES[name]["brief"] = brief
base_briefs = {k: v.get("brief") for k, v in P.POSES.items()}
for cid, poses in spec.get("poses", {}).items():   # after the batch: these mutate the global pose briefs (bible writes are locked since 2026-11-20)
    for name, brief in (spec.get("pose_briefs_by_char", {}).get(cid) or {}).items():
        P.POSES[name]["brief"] = brief                # a per-character brief (an armchair for one, an office chair for another)
    try:
        print(ensure_poses(bp, cfg, poses=tuple(poses), characters=[cid]))
    except Exception as e:
        print("FAILED poses:", e)
    for name, brief in spec.get("pose_briefs", {}).items():
        P.POSES[name]["brief"] = brief
    for name in (spec.get("pose_briefs_by_char", {}).get(cid) or {}):
        if name not in spec.get("pose_briefs", {}):
            P.POSES[name]["brief"] = base_briefs.get(name)
print(design.render_review_sheets(bp, cfg))
print("cost", design.llm_cost(bp.parent / "llm", t0, names=("s4_rig_upgrade", "s4_view_svg", "s4_prop_svg", "s4_character_svg", "s4_set_angle", "s4_pose_svg")))
print(f"done {time.time()-t0:.0f}s")
