"""The camera playbook (decision 0035, phase 5 of the angles work): which camera move winning reels use, for which
moment, how often, how long and how strong, learnt from measured reels.

Measured by the reel study's `examples/reel-study/game/camera.py` (shots, moves and the moments they serve; local, no
paid AI). Two sources:
- a look's own reference reels (`library/looks/<id>/camera.json`, written by look_source when the look is learnt from
  reel links): they set the kit's move sizes for every story in the look (`apply`, like look_motion) and lead the
  planner's guidance. A look without reels changes nothing.
- the reel study's best reels of the story's kind (`examples/reel-study/runs/<reel>/camera.json`): the same production
  (animation, talking head ...) and, when there are enough, the same format, most viewed first.

The storyboard planner gets the playbook as guidance: `prompt_text` fills `{{camera_playbook}}`, which the rule
`storyboard.camera-playbook` (rulebook v14, its own section of s5_plan_script.md) places under its heading; the
rulebook's other rules win where they clash. Everything is rates and shares, never counts to hit.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from reelgen.config import ROOT
from reelgen.voice_examples import reel_genre, study_genres

STUDY = ROOT / "examples" / "reel-study" / "runs"
MIN_REELS = 3            # a kind's playbook needs this many measured reels of it
PICK = 8                 # the best reels of a kind it is learnt from
MIN_MOMENTS = 3          # a kind of moment is described only when the reels have this many of them
MIN_SHARE = 0.1          # a move is named for a moment when it serves at least this share of them
MIN_FOR_KIT = 2          # a move sets a kit size only when the look's reels have it this many times
SIZE_KEYS = ("zoom", "travel", "px", "hz", "slide", "rate", "dur_s")
MOVE_NAMES = {"push_in": "push in", "pull_out": "pull out", "pan": "pan / drift", "crash_zoom": "crash zoom",
              "snap_out": "snap out (a sudden pull out)", "whip_pan": "whip pan", "handheld": "handheld shake",
              "orbit": "orbit (or a camera following a walk)", "cut": "a cut", "none": "no move (a held shot)"}
# what the planner writes for each measured move
PLAN_AS = {"push_in": "`push_in`", "pull_out": "`pull_out`", "pan": "`pan_left` / `pan_right` / `drift`",
           "crash_zoom": "`crash_zoom`", "snap_out": "a short `pull_out`", "whip_pan": "`whip_pan` (camera, or "
           "`transition_in` between two shots)", "handheld": "`camera.shake`", "orbit": "`orbit_left` / `orbit_right`",
           "cut": "a cut", "none": "a held shot"}
MOMENT_NAMES = {"hook": "the hook (the first 2.5 s)", "turn": "a turn ([TURN])", "reveal": "a reveal or punch line "
                "([REVEAL])", "hit": "a sound hit or scare", "emphasis": "a stressed word", "cta": "the ask ([CTA])"}
MOMENT_ORDER = ("hook", "turn", "reveal", "hit", "emphasis", "cta")
MOVE_ORDER = ("crash_zoom", "whip_pan", "push_in", "pull_out", "pan", "snap_out", "handheld", "orbit")
# kit sizes a look's measured moves set: key -> (move, measured size, factor, lo, hi, digits)
KIT = {"motion_crash_amount": ("crash_zoom", "zoom", 1.0, 0.15, 0.6, 3),
       "motion_crash_dur": ("crash_zoom", "dur_s", 1.0, 0.12, 0.45, 3),
       "motion_whip_cam_dur": ("whip_pan", "dur_s", 1.0, 0.18, 0.5, 3),
       "motion_whip_dur": ("whip_pan", "dur_s", 1.0, 0.2, 0.5, 3),
       "motion_shake_px": ("handheld", "px", 1.4, 2.0, 14.0, 1),      # measured RMS -> the jitter's reach
       "motion_shake_hz": ("handheld", "hz", 2.0, 2.0, 10.0, 1),      # oscillations -> direction changes a second
       "motion_push_amount": ("push_in", "zoom", 1.0, 0.03, 0.2, 3)}


def _json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _median(vals: list[float]) -> float | None:
    return round(float(statistics.median(vals)), 3) if vals else None


# ------------------------------------------------------------------------------------------------ pooling


def pool(measures: list[dict]) -> dict | None:
    """One playbook from several reels' camera measures (camera.py's output):
    {"reels", "seconds", "shots", "avg_shot_s",
     "moves": {move: {"n", "reels", "per_10s", "shot_share", "dur_s", <sizes>, "joins_share"}},
     "handheld_share": share of the time the camera shakes,
     "moments": {moment: {"n", "moves": {move: share of those moments}}}}"""
    rows = [m for m in measures if m and m.get("seconds")]
    if not rows:
        return None
    secs = sum(float(m["seconds"]) for m in rows)
    shots = sum(len(m.get("shots") or []) for m in rows)
    out: dict = {"reels": len(rows), "seconds": round(secs, 1), "shots": shots,
                 "avg_shot_s": round(secs / max(1, shots), 2), "moves": {}, "moments": {}}
    for mv in MOVE_ORDER:
        inst = [x for m in rows for x in m.get("moves") or [] if x.get("move") == mv]
        base = sum(1 for m in rows for s in m.get("shots") or [] if s.get("move") == mv)
        if not inst:
            continue
        e = {"n": len(inst), "reels": sum(1 for m in rows if any(x.get("move") == mv for x in m.get("moves") or [])),
             "per_10s": round(10 * len(inst) / secs, 2), "shot_share": round(base / max(1, shots), 3)}
        durs = [float(x["dur"]) for x in inst if isinstance(x.get("dur"), (int, float))]
        if durs:
            e["dur_s"] = _median(durs)
        for key in SIZE_KEYS[:-1]:
            vals = [abs(float(x[key])) for x in inst if isinstance(x.get(key), (int, float))]
            if vals:
                e[key] = _median(vals)
        if mv == "whip_pan":
            e["joins_share"] = round(sum(1 for x in inst if x.get("joins")) / len(inst), 2)
        if mv == "crash_zoom":
            e["hold_share"] = round(sum(1 for x in inst if x.get("after") == "hold") / len(inst), 2)
        out["moves"][mv] = e
    shake_s = sum(float(x.get("dur") or 0) for m in rows for x in m.get("moves") or [] if x.get("move") == "handheld")
    out["handheld_share"] = round(min(1.0, shake_s / secs), 3)
    for kind in MOMENT_ORDER:
        n = sum(int(((m.get("moments") or {}).get(kind) or {}).get("n") or 0) for m in rows)
        if not n:
            continue
        counts: dict[str, int] = {}
        for m in rows:
            for mv, c in (((m.get("moments") or {}).get(kind) or {}).get("moves") or {}).items():
                counts[mv] = counts.get(mv, 0) + int(c)
        out["moments"][kind] = {"n": n, "moves": {mv: round(c / n, 2) for mv, c in
                                                 sorted(counts.items(), key=lambda kv: -kv[1])}}
    return out


# ------------------------------------------------------------------------------------------------ sources


def study_reels(runs: Path = STUDY) -> list[dict]:
    """Every study reel with a camera measure: {"id", "format", "production", "genre", "views", "camera"}."""
    out = []
    audit = study_genres(Path(runs))
    for folder in sorted(Path(runs).glob("*")):
        cam = _json(folder / "camera.json")
        an = _json(folder / "anatomy.json")
        if not isinstance(cam, dict) or not isinstance(an, dict):
            continue
        meta = _json(folder / "vault" / "reel.json") or {}
        out.append({"id": folder.name, "format": an.get("format") or "", "production": an.get("production") or "",
                    "genre": reel_genre(folder, an, audit), "views": int(meta.get("views") or 0), "camera": cam})
    return out


def pick_reels(kind: dict | None, runs: Path = STUDY, n: int = PICK) -> tuple[list[dict], str]:
    """The best measured study reels of a kind and how they match: when the kind has a genre, the same genre, production
    and format when there are at least MIN_REELS of them, else the same genre and production; then the same production
    and format, else the same production; most viewed first. ([], "") when there are too few."""
    kind = kind or {}
    reels = study_reels(runs)
    prod, fmt = kind.get("production"), kind.get("format")
    both = [r for r in reels if prod and fmt and r["production"] == prod and r["format"] == fmt]
    same = [r for r in reels if prod and r["production"] == prod]
    tiers = [(both, f"{fmt} reels made as {prod}"), (same, f"reels made as {prod}")]
    genre = kind.get("genre")
    if genre:
        g = [r for r in reels if r["genre"] == genre]
        tiers = [([r for r in g if r in both], f"{genre} {fmt} reels made as {prod}"),
                 ([r for r in g if r in same], f"{genre} reels made as {prod}")] + tiers
    for rows, how in tiers:
        if len(rows) >= MIN_REELS:
            rows = sorted(rows, key=lambda r: -r["views"])[:n]
            return rows, how
    return [], ""


def for_kind(kind: dict | None, runs: Path = STUDY, n: int = PICK) -> dict | None:
    """The playbook of a kind of reel from the study's best reels of it, or None when too few are measured."""
    rows, how = pick_reels(kind, runs, n)
    pb = pool([r["camera"] for r in rows])
    if not pb:
        return None
    return {**pb, "source": "study", "about": how, "from": [r["id"] for r in rows]}


def look_file(look: str) -> Path:
    from reelgen import styles
    return styles.LIB_LOOKS / look / "camera.json"


def for_look(look: str | None) -> dict | None:
    """The playbook of a look's own reference reels (camera.json, pooled), or None for a look without reels."""
    if not look:
        return None
    data = _json(look_file(look))
    pb = data.get("pooled") if isinstance(data, dict) else None
    if not isinstance(pb, dict) or not pb.get("reels"):
        return None
    return {**pb, "source": "look", "about": f"the {look} look's own reference reels"}


# ------------------------------------------------------------------------------------------------ the kit


def numbers(pb: dict | None) -> dict:
    """The kit sizes a look's measured moves set (only moves its reels show at least MIN_FOR_KIT times)."""
    out: dict = {}
    for key, (mv, size, factor, lo, hi, nd) in KIT.items():
        e = ((pb or {}).get("moves") or {}).get(mv) or {}
        v = e.get(size)
        if int(e.get("n") or 0) < MIN_FOR_KIT or not isinstance(v, (int, float)):
            continue
        v = max(lo, min(hi, float(v) * factor))
        out[key] = int(round(v)) if nd == 0 else round(v, nd)
    return out


def apply(cfg: dict, look: str | None) -> dict:
    """The config with the look's measured move sizes (unchanged for a look without reels, or applied twice).
    Records the look in `camera_playbook_look` so the planner's guidance can read the same reels."""
    if not look or cfg.get("camera_playbook_look") == look:
        return cfg
    pb = for_look(look)
    if not pb:
        return cfg
    return {**cfg, **numbers(pb), "camera_playbook_look": look}


# ------------------------------------------------------------------------------------------------ the planner


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _size(mv: str, e: dict) -> str:
    parts = []
    if mv in ("crash_zoom", "snap_out") and e.get("zoom"):
        parts.append(f"{_pct(e['zoom'])} of zoom in {e.get('dur_s', 0):.2f} s")
        if mv == "crash_zoom" and e.get("hold_share") is not None:
            parts.append(f"then it holds {_pct(e['hold_share'])} of the time")
    elif mv in ("push_in", "pull_out") and e.get("zoom"):
        parts.append(f"{_pct(e['zoom'])} over a {e.get('dur_s', 0):.1f} s shot")
    elif mv == "pan" and e.get("travel"):
        parts.append(f"{_pct(e['travel'])} of the frame width over {e.get('dur_s', 0):.1f} s")
    elif mv == "whip_pan":
        parts.append(f"{e.get('dur_s', 0):.2f} s")
        if e.get("joins_share") is not None:
            parts.append(f"{_pct(e['joins_share'])} of them join two shots")
    elif mv == "handheld" and e.get("px"):
        parts.append(f"about {e['px'] * 1.4:.0f} px of jitter at {e.get('hz', 0) * 2:.0f} moves a second, "
                     f"over {e.get('dur_s', 0):.1f} s")
    elif mv == "orbit" and e.get("slide"):
        parts.append(f"the background slides {_pct(e['slide'])} of the width round a held subject")
    return "; ".join(parts)


def _block(pb: dict, shake_px: float) -> list[str]:
    lines = [f"Measured from {pb['reels']} reel{'s' if pb['reels'] != 1 else ''} ({pb['about']}, "
             f"{pb['seconds']:.0f} s): a new shot every {pb['avg_shot_s']:.1f} s."]
    moves = pb.get("moves") or {}
    for mv in MOVE_ORDER:
        e = moves.get(mv)
        if not e:
            continue
        how = (f"in {_pct(e['shot_share'])} of shots" if e.get("shot_share", 0) >= 0.05
               else f"{e['per_10s']:g} per 10 s")
        size = _size(mv, e)
        extra = ""
        if mv == "handheld" and e.get("px"):
            extra = f"; as `shake` that is about {min(1.0, max(0.1, e['px'] * 1.4 / shake_px)):.1f}"
        lines.append(f"- {MOVE_NAMES[mv]} ({PLAN_AS[mv]}): {how} in {e['reels']} of the reels"
                     f"{': ' + size if size else ''}{extra}.")
    static = 1.0 - sum(float(e.get("shot_share") or 0) for e in moves.values())
    if static > 0:
        lines.append(f"- held shots (no camera move of their own): {_pct(max(0.0, static))} of shots.")
    moments = pb.get("moments") or {}
    rows = []
    for kind in MOMENT_ORDER:
        m = moments.get(kind)
        if not m or m["n"] < (1 if kind in ("hook", "cta") else MIN_MOMENTS):
            continue
        picks = [(mv, sh) for mv, sh in m["moves"].items() if sh >= MIN_SHARE][:4]
        if not picks:
            continue
        rows.append(f"- {MOMENT_NAMES[kind]} ({m['n']} in these reels): "
                    + ", ".join(f"{MOVE_NAMES.get(mv, mv)} {_pct(sh)}" for mv, sh in picks) + ".")
    if rows:
        lines.append("What the camera does on each kind of moment (share of those moments; a moment can get a cut and "
                     "a move):")
        lines += rows
    return lines


def prompt_text(look_pb: dict | None, kind_pb: dict | None, shake_px: float = 7.0) -> str:
    """The measured playbook for the storyboard planner (the rule storyboard.camera-playbook puts it under its heading
    and says how to use it). The look's own reels come first and win for this look; the kind's reels fill in."""
    if not look_pb and not kind_pb:
        return "Nothing is measured yet for this look or this kind of reel: direct the camera by the rules above.\n"
    out: list[str] = []
    if look_pb:
        out += ["### This look's own reference reels", *_block(look_pb, shake_px), ""]
    if kind_pb:
        out += [f"### The reel study's best {kind_pb['about']}", *_block(kind_pb, shake_px), ""]
    return "\n".join(out).rstrip() + "\n"


def for_story(cfg: dict) -> str:
    """The planner's playbook text for a story's config (its look, recorded by `apply`, and its kind)."""
    look_pb = for_look(cfg.get("camera_playbook_look"))
    kind_pb = for_kind(cfg.get("reel_kind")) if cfg.get("reel_kind") else None
    return prompt_text(look_pb, kind_pb, float(cfg.get("motion_shake_px", 7.0)))
