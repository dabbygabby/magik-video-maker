#!/usr/bin/env python3
"""Where one studio reel's time went, from the model-call logs already on disk.

    python scripts/reel_timing.py <story_id> [--root <repo root>] [--json]

Reads every *.json in work/<id>/llm, work/<id>/room/llm, work/<id>-design/llm and work/<id>-p1..p3/llm. A call's end
is the file's mtime, its start is mtime minus `seconds`. Read-only, standard library only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BURST_GAP = 60.0  # seconds with none of a step's calls running that split it into separate bursts

# (name prefix or exact name) -> step; first match wins. Extend here when "other" lists a name.
STEP_RULES: list[tuple[str, str]] = [
    ("room_", "script"), ("studio_script", "script"),
    ("studio_hooks", "hooks"), ("s_hooks", "hooks"),
    ("s4_character_svg", "cast drawings"), ("s4_view_svg", "cast drawings"), ("s4_rig_upgrade", "cast drawings"),
    ("studio_kit_character", "cast drawings"), ("s4_drag_parts", "cast drawings"), ("s4_height_svg", "cast drawings"),
    ("studio_design_plan", "set and prop drawings"), ("s4_set_angle", "set and prop drawings"),
    ("s4_set_height", "set and prop drawings"), ("s4_prop_svg", "set and prop drawings"),
    ("s4_prop_side", "set and prop drawings"), ("s4_pose_svg", "set and prop drawings"),
    ("s5_", "storyboard"), ("s6_", "animation"),
    ("studio_sound", "sound"), ("s_sound", "sound"),
]

# step -> steps that must finish before it starts (used for the side-by-side estimate; easy to edit)
DEPENDS: dict[str, list[str]] = {
    "script": [],
    "hooks": ["script"],
    "cast drawings": ["script"],
    "set and prop drawings": ["script"],
    "storyboard": ["script", "hooks"],
    "animation": ["storyboard", "cast drawings", "set and prop drawings"],
    "sound": ["script"],
}

FOLDERS = ["work/{id}/llm", "work/{id}/room/llm", "work/{id}-design/llm",
           "work/{id}-p1/llm", "work/{id}-p2/llm", "work/{id}-p3/llm"]


def step_of(name: str) -> str:
    for prefix, step in STEP_RULES:
        if name.startswith(prefix):
            return step
    return "other"


def load_calls(root: Path, story_id: str) -> list[dict]:
    calls = []
    for pattern in FOLDERS:
        folder = root / pattern.format(id=story_id)
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                d = json.loads(f.read_text())
                end = f.stat().st_mtime
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or not isinstance(d.get("seconds"), (int, float)):
                continue
            usage = d.get("usage") if isinstance(d.get("usage"), dict) else {}
            name = str(d.get("name") or f.stem)
            calls.append(dict(name=name, step=step_of(name), seconds=float(d["seconds"]), end=end,
                              start=end - float(d["seconds"]), failed=bool(d.get("error")),
                              out_tokens=int(usage.get("output_tokens") or 0),
                              cost=float(d.get("list_cost_usd") or 0.0)))
    return calls


def peak_parallel(calls: list[dict]) -> int:
    events = [(c["start"], 1) for c in calls] + [(c["end"], -1) for c in calls]
    events.sort(key=lambda e: (e[0], e[1]))  # ends before starts at the same instant
    cur = peak = 0
    for _, d in events:
        cur += d
        peak = max(peak, cur)
    return peak


def split_bursts(calls: list[dict], gap: float = BURST_GAP) -> list[list[dict]]:
    out: list[list[dict]] = []
    reach = None
    for c in sorted(calls, key=lambda c: c["start"]):
        if reach is None or c["start"] - reach > gap:
            out.append([])
            reach = c["end"]
        out[-1].append(c)
        reach = max(reach, c["end"])
    return out


def per_prompt(calls: list[dict]) -> list[dict]:
    rows: dict[str, dict] = {}
    for c in calls:
        r = rows.setdefault(c["name"], dict(name=c["name"], step=c["step"], calls=0, failed=0, seconds=0.0,
                                            slowest=0.0, out_tokens=0, cost=0.0))
        r["calls"] += 1
        r["failed"] += c["failed"]
        r["seconds"] += c["seconds"]
        r["slowest"] = max(r["slowest"], c["seconds"])
        r["out_tokens"] += c["out_tokens"]
        r["cost"] += c["cost"]
    return sorted(rows.values(), key=lambda r: -r["seconds"])


def per_step(calls: list[dict]) -> list[dict]:
    """One row per burst of each step, in time order."""
    by_step: dict[str, list[dict]] = {}
    for c in calls:
        by_step.setdefault(c["step"], []).append(c)
    rows = []
    for step, cs in by_step.items():
        bursts = split_bursts(cs)
        for i, b in enumerate(bursts, 1):
            first = min(c["start"] for c in b)
            last = max(c["end"] for c in b)
            rows.append(dict(step=step, label=step if len(bursts) == 1 else f"{step} #{i}",
                             first_start=first, last_end=last, wall=last - first,
                             call_seconds=sum(c["seconds"] for c in b), calls=len(b),
                             slowest=max(c["seconds"] for c in b), peak=peak_parallel(b)))
    return sorted(rows, key=lambda r: r["first_start"])


def idle_gaps(rows: list[dict]) -> list[dict]:
    gaps = []
    reach = None
    prev = None
    for r in rows:  # already in start order; reach = latest end so far, so overlaps leave no gap
        if reach is not None and r["first_start"] - reach > 0:
            gaps.append(dict(after=prev, before=r["label"], seconds=r["first_start"] - reach))
        if reach is None or r["last_end"] > reach:
            reach, prev = r["last_end"], r["label"]
    return gaps


def side_by_side(rows: list[dict], depends: dict[str, list[str]] | None = None) -> dict:
    """Earliest finish if each step started once its dependencies were done, taking (a) its measured wall seconds
    and (b) its slowest single call (per burst). Returns both totals and the chain that sets each."""
    depends = DEPENDS if depends is None else depends
    dur_wall: dict[str, float] = {}
    dur_slow: dict[str, float] = {}
    for r in rows:
        dur_wall[r["step"]] = dur_wall.get(r["step"], 0.0) + r["wall"]
        dur_slow[r["step"]] = dur_slow.get(r["step"], 0.0) + r["slowest"]

    def solve(dur: dict[str, float]) -> tuple[float, list[str]]:
        done: dict[str, tuple[float, list[str]]] = {}

        def finish(s: str, stack=()) -> tuple[float, list[str]]:
            if s in done:
                return done[s]
            deps = [d for d in depends.get(s, []) if d in dur and d not in stack]
            best = max((finish(d, stack + (s,)) for d in deps), key=lambda x: x[0], default=(0.0, []))
            done[s] = (best[0] + dur[s], best[1] + [s])
            return done[s]
        if not dur:
            return 0.0, []
        return max((finish(s) for s in dur), key=lambda x: x[0])

    w_total, w_chain = solve(dur_wall)
    s_total, s_chain = solve(dur_slow)
    return dict(wall_total=w_total, wall_chain=w_chain, slowest_total=s_total, slowest_chain=s_chain)


def build_report(calls: list[dict]) -> dict:
    rows = per_step(calls)
    return dict(
        calls=len(calls),
        prompts=per_prompt(calls),
        steps=rows,
        idle=idle_gaps(rows),
        idle_total=sum(g["seconds"] for g in idle_gaps(rows)),
        side_by_side=side_by_side(rows),
        other_names=sorted({c["name"] for c in calls if c["step"] == "other"}),
        span=(max(c["end"] for c in calls) - min(c["start"] for c in calls)) if calls else 0.0,
    )


def fmt_s(s: float) -> str:
    return f"{s:7.0f}s"


def render_text(story_id: str, rep: dict) -> str:
    L = [f"Reel timing: {story_id}  ({rep['calls']} calls, first start to last end {rep['span']:.0f}s)", ""]
    if not rep["calls"]:
        return "\n".join(L + ["no model-call logs found"])
    L.append("Per prompt")
    L.append(f"  {'prompt':28} {'step':22} {'calls':>5} {'fail':>4} {'sum':>8} {'slowest':>8} {'out tok':>8} {'cost $':>7}")
    for r in rep["prompts"]:
        L.append(f"  {r['name'][:28]:28} {r['step']:22} {r['calls']:5d} {r['failed']:4d} {fmt_s(r['seconds'])} "
                 f"{fmt_s(r['slowest'])} {r['out_tokens']:8d} {r['cost']:7.2f}")
    L += ["", "Per step (time order, clock = seconds from the first call)"]
    t0 = min(r["first_start"] for r in rep["steps"])
    L.append(f"  {'step':26} {'start':>7} {'end':>7} {'wall':>8} {'sum calls':>9} {'slowest':>8} {'peak':>4} {'calls':>5}")
    for r in rep["steps"]:
        L.append(f"  {r['label']:26} {r['first_start'] - t0:7.0f} {r['last_end'] - t0:7.0f} {fmt_s(r['wall'])} "
                 f"{fmt_s(r['call_seconds']):>9} {fmt_s(r['slowest'])} {r['peak']:4d} {r['calls']:5d}")
    L += ["", f"Idle gaps (waiting on a person or non-model work): total {rep['idle_total']:.0f}s"]
    for g in rep["idle"]:
        L.append(f"  {g['seconds']:7.0f}s  after {g['after']}, before {g['before']}")
    if not rep["idle"]:
        L.append("  none")
    sb = rep["side_by_side"]
    L += ["", "Side by side (every step starts as soon as the steps it depends on are done)",
          f"  at measured wall seconds: {sb['wall_total']:.0f}s  chain: {' > '.join(sb['wall_chain'])}",
          f"  at slowest single call:   {sb['slowest_total']:.0f}s  chain: {' > '.join(sb['slowest_chain'])}"]
    if rep["other_names"]:
        L += ["", "Names mapped to 'other' (extend STEP_RULES): " + ", ".join(rep["other_names"])]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("story_id")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rep = build_report(load_calls(Path(a.root), a.story_id))
    print(json.dumps(rep, indent=1) if a.json else render_text(a.story_id, rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
