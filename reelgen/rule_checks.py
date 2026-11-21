"""Reel-study numbers measured on a part, as advice next to the step's own rules (decision 0022).

The rulebook holds the reel-study lessons as rules (`study.<lesson>`); some carry a check with engine "measure":
`{"measure": "changes_per_10s", "pass": "at_least_low", "row": {"low", "high", "median", "n"}, "step": ...}`.
`rulebook.MEASURES` says which step can measure what. This module computes the values and judges them:
- `script_measures` (Retention step): first proof, words a second, turns a minute, where the payoff lands, from a
  part's estimated lines.
- `faces` (Storyboard step): from plan.json.
- `frame_changes` (Animation step): from frames one second apart, exactly as the reel study measures a reel.
`evaluate` turns values into check dicts (the RetentionCheck shape); `script_checks`, `storyboard_checks` and
`animation_checks` pick the rules of one rulebook version that apply to a reel kind. Advice only: pass or warn.
"""
from __future__ import annotations

from pathlib import Path

from reelgen import rulebook

CHANGE, STILL = 22.0, 4.0   # the reel study's thresholds (anatomy.py): a big change, and a still second


# ------------------------------------------------------------------------------------------ measuring

def script_measures(lines: list[dict], duration: float) -> dict:
    """A part's lines (start, beat, text, as `retention.estimate_timing` makes them) measured: proof_s,
    words_per_s, turns_per_min, payoff_share (None where absent)."""
    out = {"proof_s": None, "words_per_s": None, "turns_per_min": None, "payoff_share": None}
    if not lines or duration <= 0:
        return out
    out["proof_s"] = next((ln["start"] for ln in lines if ln.get("beat") == "proof"), None)
    words = sum(len(str(ln.get("hinglish") or ln.get("text") or "").split()) for ln in lines)
    out["words_per_s"] = words / duration
    out["turns_per_min"] = 60 * sum(1 for ln in lines if ln.get("beat") == "turn") / duration
    reveal = next((ln["start"] for ln in lines if ln.get("beat") == "reveal"), None)
    out["payoff_share"] = reveal / duration if reveal is not None else None
    return out


def faces(plan: dict) -> dict:
    """Faces in a planned part (plan.json): the share of its time in shots with a character (every cast drawing has
    a face) and whether one shows in the first 3 s. Reliable from the plan alone."""
    duration = float(plan.get("duration") or 0)
    shots = plan.get("shots") or []
    faced = sum(max(0.0, min(float(s["end"]), duration) - max(float(s["start"]), 0.0))
                for s in shots if s.get("characters"))
    return {"face_share": round(faced / duration, 2) if duration > 0 else 0.0,
            "face_in_first_3s": any(s.get("characters") for s in shots if float(s["start"]) < 3.0)}


def _grey(path: Path) -> list[int]:
    from PIL import Image
    with Image.open(path) as im:
        return list(im.convert("L").resize((36, 64)).tobytes())


def frame_changes(frames: list[Path]) -> dict:
    """How much the picture changes, from frames one second apart, measured exactly as the reel study measures a
    winning reel (examples/reel-study/game/anatomy.py `picture_changes`): the mean grey difference between two frames
    a second apart, at 36x64; a big change is at least CHANGE, a still second is under STILL."""
    diffs, prev = [], None
    for f in frames:
        g = _grey(Path(f))
        if prev is not None:
            diffs.append(sum(abs(a - b) for a, b in zip(g, prev)) / len(g))
        prev = g
    big = sum(1 for d in diffs if d >= CHANGE)
    longest = run = 0
    for d in diffs:
        run = run + 1 if d < STILL else 0
        longest = max(longest, run)
    span = max(1, len(frames))
    return {"seconds": len(frames), "big_changes": big, "changes_per_10s": round(10 * big / span, 2),
            "longest_still_s": longest}


# ------------------------------------------------------------------------------------------ judging

def _fmt(v: float, unit: str) -> str:
    if unit == "%":
        return f"{round(100 * v)}%"
    return f"{v:g} s" if unit == "s" else f"{v:g}"


def _shown(measure: str, v, unit: str) -> str:
    if measure == "face_in_first_3s":
        return "a face in the first 3 s" if v else "no face in the first 3 s"
    if measure == "face_share":
        return f"a face on screen {round(100 * v)}% of the time (from the storyboard)"
    if measure == "changes_per_10s":
        return f"{v:g} big picture changes per 10 s (measured on the animation)"
    if measure == "longest_still_s":
        return f"longest still stretch {v:g} s (measured on the animation)"
    if measure == "proof_s":
        return f"{v:.1f} s"
    if measure == "words_per_s":
        return f"{v:.2f} words a second"
    if measure == "turns_per_min":
        return f"{v:.1f} turns a minute"
    if measure == "payoff_share":
        return f"{round(100 * v)}% of the way"
    return _fmt(v, unit)


def _ok(kind: str, v, row: dict) -> bool:
    if kind == "at_least_low":
        return v >= row["low"]
    if kind == "at_most_high":
        return v <= row["high"]
    if kind == "within":
        return row["low"] <= v <= row["high"]
    return bool(v)


def evaluate(rules: list[dict], values: dict, version: int | None) -> list[dict]:
    """Check dicts (RetentionCheck shape) for every measure rule whose measure has a value in `values`."""
    out = []
    for r in rules:
        c = r.get("check") or {}
        if c.get("engine") != "measure":
            continue
        v = values.get(c.get("measure"))
        if v is None:
            continue
        row = c.get("row") or {}
        unit = c.get("unit", "")
        if c.get("pass") == "is_true":
            aim = "a face in the first 3 s" if c.get("measure") == "face_in_first_3s" else "true"
        else:
            aim = f"{_fmt(row['low'], unit)} to {_fmt(row['high'], unit)}"
            if row.get("median") is not None:
                aim += f" (median {_fmt(row['median'], unit)})"
        out.append({"id": "study-" + c["id"], "title": r.get("title", c["id"]),
                    "status": "pass" if _ok(c.get("pass"), v, row) else "warn",
                    "detail": f"this part: {_shown(c['measure'], v, unit)}; winning reels: {aim}",
                    "why": f"Measured on {row.get('n', '?')} reels that did well (rule {r['id']}, rulebook "
                           f"v{version}). Advice, not a rule.",
                    "line": None})
    return out


def _rules(step: str, kind: dict | None, version: int | None,
           book: dict | None = None) -> tuple[list[dict], int | None]:
    if book is None:
        try:
            book = rulebook.published(version) if version else rulebook.current()
        except FileNotFoundError:
            book = None
    if not book:
        return [], None
    rules = [r for r in rulebook.active(book, kind)
             if (r.get("check") or {}).get("engine") == "measure" and (r["check"].get("step") == step)]
    return rules, book.get("version")


def script_checks(lines: list[dict], duration: float, kind: dict | None, version: int | None = None,
                  book: dict | None = None) -> list[dict]:
    rules, v = _rules("retention", kind, version, book)
    return evaluate(rules, script_measures(lines, duration), v) if rules and lines and duration > 0 else []


def storyboard_checks(plan: dict, kind: dict | None, version: int | None = None,
                      book: dict | None = None) -> list[dict]:
    if not plan.get("shots") or float(plan.get("duration") or 0) <= 0:
        return []
    rules, v = _rules("storyboard", kind, version, book)
    return evaluate(rules, faces(plan), v)


def animation_checks(plan: dict, measured: dict | None, kind: dict | None, version: int | None = None,
                     book: dict | None = None) -> list[dict]:
    out = storyboard_checks(plan, kind, version, book)
    if measured:
        rules, v = _rules("animation", kind, version, book)
        out += evaluate(rules, measured, v)
    return out
