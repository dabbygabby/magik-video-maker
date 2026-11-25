"""Prove every pose of the kit's library solves on every real rig (decision 0038).

    .venv/bin/python scripts/check_gestures.py [-v]

For each front rig in library/cast/*/hose.json, and for two side (profile) rigs, the real hose.js builds the rig
with the library's pose table (every gesture, both sides, every cycle's other pose `~b`) and, on front rigs, every
body spot for both hands. Each pose is verified (joint limits it clamps, how far each sent hand ends from its target),
posed and drawn.

Fails (exit 1) when a front pose leaves a hand more than REACH_MAX units from its target, any pose throws (front or
side), or a repeating gesture's two poses bend an arm joint more than FLIP_MAX degrees apart (the cycle would swing
the arm through a broken in-between: the clap once dropped the hands to the hips on 14 rigs). Joint-limit clamps are counted per gesture and printed, they do not fail. A side rig's misses are only notes.

Since decision 0040 (relaxed stance, principle 11) every front rig is also checked standing relaxed, for each hand style
(hip, pocket, loose) and both weight sides: the stance itself must solve with no planted-foot or knee report and its
hand (hip, pocket) must land within REACH_MAX of its target, and every gesture and spot played from that stance
must solve with its hands within REACH_MAX and without an exception.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import rig as R  # noqa: E402
from reelgen.rig_convert import REACH_MAX  # noqa: E402

HOSE_JS = ROOT / "assets/kit/hose.js"
FLIP_MAX = 90
SIDE_RIGS = [ROOT / "work/motion-grammar-demo-design/characters/kabir_side_hose.json",
             ROOT / "tests/fixtures/rig/arjun_rig.json"]      # the second one is posed as a profile below

NODE = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = {};
for (const rg of job.rigs) {
  const res = {};
  out[rg.label] = res;
  let r;
  try { r = Hose.create(rg.rig, rg.poses); } catch (e) { res["*create*"] = { error: String(e && e.message ? e.message : e) }; continue; }
  for (const name of Object.keys(rg.poses)) {
    try {
      const v = r.verify(name); r.pose(name); r.markup();
      res[name] = { miss: v.miss, limits: v.limits.map((x) => x.joint), why: v.limits.map((x) => x.joint + ": " + (x.why || "clamped")) };
      if (name.endsWith("~b")) {          // a repeating gesture goes between its two poses: no joint may flip
        const a = r.full(name.slice(0, -2)), b = r.full(name);
        let w = 0, ch = "";
        for (const k of ["shoulder_l", "elbow_l", "wrist_l", "shoulder_r", "elbow_r", "wrist_r"]) {
          const d = Math.abs(a[k] - b[k]); if (d > w) { w = d; ch = k; }
        }
        res[name].flip = [Math.round(w), ch];
      }
    } catch (e) { res[name] = { error: String(e && e.message ? e.message : e) }; }
  }
}
process.stdout.write(JSON.stringify(out));
"""


def rigs() -> list[tuple[str, dict, bool]]:
    out: list[tuple[str, dict, bool]] = []
    for f in sorted((ROOT / "library/cast").glob("*/hose.json")):
        rig = R.load(f)
        if rig is not None and not R.is_profile(rig):
            out.append((f.parent.name, rig, False))
    for f in SIDE_RIGS:
        rig = R.load(f)
        if rig is None:                       # the demo story's side rig is local data: not every checkout has it
            continue
        rig = copy.deepcopy(rig)
        rig["view"] = "side"
        out.append((f"side:{f.stem}", rig, True))
    return out


def gesture_of_pose(name: str) -> str:
    """The library gesture a pose-table name belongs to ("wave_r~b" -> "wave", "spot chin l" -> "spot chin")."""
    if name.startswith("spot "):
        return name.rsplit(" ", 1)[0]
    base = name.split(R.CYCLE)[0]
    g = R.gesture_of(base)
    if g is not None:
        lib = R.library()["gestures"]
        for k, v in lib.items():
            if v is g:
                return k
    return base


def relaxed_jobs() -> tuple[list[dict], dict]:
    """One job per front rig, hand style and weight side: the rig with the relaxed pose table (gestures and spots on it)."""
    jobs, meta = [], {}
    for label, rig, prof in rigs():
        if prof:
            continue
        for hand in R.STANCE_HANDS:
            for w in "lr":
                table = R.poses_for(rig, {"weight": w, "hand": hand})
                for sp in R.spot_names():
                    for h in "lr":
                        table[f"spot {sp} {h}"] = {"from": R.STANCE, **R.spot_reach(sp, h, rig)}
                key = f"{label}|{hand}|{w}"
                jobs.append({"label": key, "rig": rig, "poses": table})
                meta[key] = (label, hand, w)
    return jobs, meta


def run_node(jobs: list[dict]) -> dict | None:
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "job.json"
        f.write_text(json.dumps({"rigs": jobs}), encoding="utf-8")
        p = subprocess.run(["node", "-e", NODE, str(HOSE_JS), str(f)], capture_output=True, text=True, timeout=1200)
    if p.returncode != 0:
        print("node failed:", (p.stderr or p.stdout)[-500:])
        return None
    return json.loads(p.stdout)


def check_relaxed() -> list[str]:
    """The relaxed stance on every front rig: returns the failures (and prints a compact summary per hand style)."""
    jobs, meta = relaxed_jobs()
    res = run_node(jobs)
    if res is None:
        return ["node failed on the relaxed stance run"]
    fails: list[str] = []
    stats = {h: {"runs": 0, "poses": 0, "stance": 0, "miss": 0, "err": 0} for h in R.STANCE_HANDS}
    for key, poses in res.items():
        label, hand, w = meta[key]
        st = stats[hand]
        st["runs"] += 1
        for name, v in poses.items():
            st["poses"] += 1
            if "error" in v:
                st["err"] += 1
                fails.append(f"relaxed {label} {hand}/{w}: {name} throws: {v['error']}")
                continue
            far = {h: m for h, m in (v.get("miss") or {}).items() if m > REACH_MAX}
            if far:
                st["stance" if name in ("standing", R.STANCE) else "miss"] += 1
                fails.append(f"relaxed {label} {hand}/{w}: {name}: " + ", ".join(
                    f"{'left' if h == 'l' else 'right'} hand ends {m:.1f} units from its target" for h, m in far.items()))
            if name in ("standing", R.STANCE) and v.get("why"):
                st["stance"] += 1
                fails.append(f"relaxed {label} {hand}/{w}: {name} reports {'; '.join(v['why'])}")
    print("\nrelaxed stance (every front rig, both weight sides):")
    for hand, st in stats.items():
        print(f"  {hand:<7} rig runs {st['runs']:>3}, poses {st['poses']:>6}, stance problems {st['stance']}, "
              f"hand misses {st['miss']}, errors {st['err']}")
    return fails


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    jobs, meta = [], {}
    for label, rig, prof in rigs():
        table = R.poses_for(rig)
        if not prof:
            for sp in R.spot_names():
                for h in "lr":
                    table[f"spot {sp} {h}"] = {"from": R.STANCE, **R.spot_reach(sp, h, rig)}
        jobs.append({"label": label, "rig": rig, "poses": table})
        meta[label] = prof
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "job.json"
        f.write_text(json.dumps({"rigs": jobs}), encoding="utf-8")
        p = subprocess.run(["node", "-e", NODE, str(HOSE_JS), str(f)], capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        print("node failed:", (p.stderr or p.stdout)[-500:])
        return 2
    res = json.loads(p.stdout)

    errors: list[str] = []
    flips: list[str] = []
    misses: list[str] = []
    notes: list[str] = []
    clamps: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))   # gesture -> rig -> poses that clamp
    totals: dict[str, int] = defaultdict(int)                                   # gesture -> poses checked
    for label, poses in res.items():
        prof = meta[label]
        for name, v in poses.items():
            g = gesture_of_pose(name)
            totals[g] += 1
            if "error" in v:
                errors.append(f"{label}: {name} throws: {v['error']}")
                continue
            if v.get("flip") and v["flip"][0] > FLIP_MAX:
                flips.append(f"{label}: {name}: {v['flip'][1]} jumps {v['flip'][0]} degrees between the cycle's poses")
            far = {h: m for h, m in (v.get("miss") or {}).items() if m > REACH_MAX}
            for h, m in far.items():
                line = f"{label}: {name}: {'left' if h == 'l' else 'right'} hand ends {m:.1f} units from its target"
                (notes if prof else misses).append(line)
            if v.get("limits"):
                clamps[g][label] += 1
                if verbose:
                    print(f"clamp {label}: {name}: {','.join(v['limits'])}")

    n_front = sum(1 for p in meta.values() if not p)
    print(f"rigs: {n_front} front, {len(meta) - n_front} side; poses checked: {sum(totals.values())}")
    print(f"{'gesture / spot':<22}{'poses':>6}{'clamped on':>12}   worst rigs")
    for g in sorted(totals):
        c = clamps.get(g, {})
        n = sum(c.values())
        worst = ", ".join(f"{k}x{v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1])[:3])
        if n or verbose:
            print(f"{g:<22}{totals[g]:>6}{n:>12}   {worst}")
    print(f"gestures/spots with any clamp: {len(clamps)} of {len(totals)}; clamped poses: {sum(sum(c.values()) for c in clamps.values())}")
    for t, lines in (("side-rig notes (not failures)", notes), ("MISSES", misses), ("FLIPS", flips), ("ERRORS", errors)):
        if lines:
            print(f"\n{t}: {len(lines)}")
            for ln in lines[:60]:
                print("  " + ln)
    relaxed = check_relaxed()
    if relaxed:
        print(f"\nRELAXED STANCE FAILURES: {len(relaxed)}")
        for ln in relaxed[:60]:
            print("  " + ln)
    ok = not misses and not errors and not flips and not relaxed
    print("\nPASS" if ok else "\nFAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
