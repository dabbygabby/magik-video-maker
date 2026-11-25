"""Re-time a series plan from one line timing to another.

The studio plans the storyboard before the voice exists, on line times estimated from the script
(`retention.estimate_timing`); when the voice is made (or a scene is re-voiced) every time in the plan moves with its
line: shot boundaries, acting beats, actions, speaking windows and prop entrances follow a piecewise-linear map between
the old and the new line starts and ends, and the captions, cards, beats and HUD are rebuilt from the new lines and
words. The staging (who stands where, cameras, poses) doesn't change, so the storyboard stays valid without a re-plan.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

from reelgen import scriptgen
from reelgen.stages import s5_plan

MIN_DUR = 0.05


def anchors(old_lines: list[dict], new_lines: list[dict], old_dur: float, new_dur: float) -> list[tuple[float, float]]:
    """(old time, new time) pairs: the clip edges plus each line's start and end, matched on (scene, i)."""
    new_by = {(ln["scene"], int(ln["i"])): ln for ln in new_lines}
    pts = [(0.0, 0.0)]
    for ln in sorted(old_lines, key=lambda x: float(x["start"])):
        nl = new_by.get((ln["scene"], int(ln["i"])))
        if nl is None:
            continue
        pts += [(float(ln["start"]), float(nl["start"])), (float(ln["end"]), float(nl["end"]))]
    pts.append((float(old_dur), float(new_dur)))
    out: list[tuple[float, float]] = []
    for a, b in sorted(pts):
        # keep the map monotonic: skip a point that would run backwards in either timeline
        if out and (a < out[-1][0] or b < out[-1][1]):
            continue
        if out and a == out[-1][0]:
            out[-1] = (a, max(out[-1][1], b))
            continue
        out.append((a, b))
    return out


def time_map(points: list[tuple[float, float]]) -> Callable[[float], float]:
    """A piecewise-linear map through the anchor points, flat beyond the ends."""
    def f(t: float) -> float:
        if t <= points[0][0]:
            return points[0][1]
        for (a0, b0), (a1, b1) in zip(points, points[1:]):
            if t <= a1:
                return b0 if a1 == a0 else b0 + (t - a0) * (b1 - b0) / (a1 - a0)
        return points[-1][1]
    return f


def _span(f: Callable[[float], float], t: Any, dur: Any) -> tuple[Any, Any]:
    if not isinstance(t, (int, float)):
        return t, dur
    nt = round(f(float(t)), 3)
    if isinstance(dur, (int, float)):
        return nt, round(max(MIN_DUR, f(float(t) + float(dur)) - nt), 3)
    return nt, dur


def retime_plan(plan: dict, part: dict, old_lines: list[dict], new_lines: list[dict], new_words: list[dict],
                new_dur: float, cfg: dict | None = None) -> dict:
    """A copy of `plan` timed to `new_lines` / `new_words` (the voice) instead of `old_lines`."""
    old_dur = float(plan.get("duration") or (max((float(ln["end"]) for ln in old_lines), default=0.0)))
    f = time_map(anchors(old_lines, new_lines, old_dur, new_dur))
    out = copy.deepcopy(plan)
    shots = out.get("shots") or []
    for s in shots:
        s["start"], s["end"] = round(f(float(s["start"])), 3), round(f(float(s["end"])), 3)
        for c in s.get("characters") or []:
            for ac in c.get("acting") or []:
                ac["t"], ac["dur"] = _span(f, ac.get("t"), ac.get("dur"))
            for ac in c.get("actions") or []:
                ac["t"], ac["dur"] = _span(f, ac.get("t"), ac.get("dur"))
            for sp in c.get("speaking") or []:
                sp["start"], sp["end"] = round(f(float(sp["start"])), 3), round(f(float(sp["end"])), 3)
        for p in s.get("props") or []:
            if isinstance(p.get("enter_t"), (int, float)):
                p["enter_t"] = round(f(float(p["enter_t"])), 3)
    if shots:   # the shots still tile the clip exactly
        shots[0]["start"] = 0.0
        shots[-1]["end"] = round(float(new_dur), 3)
        for a, b in zip(shots, shots[1:]):
            b["start"] = a["end"]
    # the emphasised words, in order: each new caption takes the next one it contains (a word emphasised once
    # isn't emphasised again every time it comes back)
    old_emph = [c["emphasis"] for c in plan.get("captions") or [] if c.get("emphasis")]
    caps, j = [], 0
    for g in s5_plan.caption_groups(new_words, cfg):
        words = [w["w"] for w in g["words"]]
        norm = {s5_plan._norm(w) for w in words}
        k = next((k for k in range(j, min(j + 3, len(old_emph))) if s5_plan._norm(old_emph[k]) in norm), None)
        emph = None
        if k is not None:
            emph, j = old_emph[k], k + 1
        caps.append({"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"], "words": words,
                     "emphasis": emph})
    out["captions"] = caps
    out["duration"] = round(float(new_dur), 3)
    out["cards"] = s5_plan.plan_cards(part, new_lines, new_dur,
                                      read_cfg=s5_plan.read_cfg(cfg, scriptgen.strengths_of(cfg)))
    out["beats"] = s5_plan.beat_times(part, new_lines)
    hud = s5_plan.plan_hud(part, new_lines, out["cards"], new_dur)
    if hud:
        out["hud"] = hud
    else:
        out.pop("hud", None)
    return out


def retime_job(job_dir: Path, old_lines: list[dict], cfg: dict | None = None) -> bool:
    """Re-time `job_dir/plan.json` from `old_lines` to the job's current lines.json / words.json / envelope.json.
    Returns False when there is no plan to re-time."""
    plan_path = Path(job_dir) / "plan.json"
    if not plan_path.exists():
        return False
    read = lambda name: json.loads((Path(job_dir) / name).read_text(encoding="utf-8"))  # noqa: E731
    lines = read("lines.json")
    lines = lines["lines"] if isinstance(lines, dict) else lines
    new = retime_plan(read("plan.json"), read("part.json"), old_lines, lines, read("words.json")["words"],
                      float(read("envelope.json")["duration"]), cfg)
    plan_path.write_text(json.dumps(new, ensure_ascii=False, indent=2), encoding="utf-8")
    return True
