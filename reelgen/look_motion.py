"""A look learnt from reels sets how reels made in it move (decision 0029, level 2).

`look_source.py` measures the reference reels (`library/looks/<id>/motion.json`, pooled): cuts per 10 s, the
average shot, zooms and pans per 10 s, and the share of time the camera moves. `apply(cfg, look)` turns that into the
config of every story in the look, the way `voice_pace.apply` turns the narrator's pace into its word budget:

- shot length: the storyboard's `series_shot_min/max` and `shot_min/max` bracket the measured average shot;
- camera energy (`camera_move_share`, 0 = the camera never moves, 1 = it always does): the kit's push, drift and
  static-drift amounts go from calm to busy (today's defaults sit at about 0.35).

A look with no reels (no motion.json) changes nothing. `story_cfg` applies it after the voice pace.
"""
from __future__ import annotations

import json

from reelgen import styles

AVG_SHOT = (1.0, 8.0)          # the measured average shot is clamped to this before it sets anything
SHOT_MIN = (0.8, 4.0)
SHOT_MAX_TOP = 10.0
# (calm, busy) ends of each kit number; the measured camera energy picks the point between them
CAMERA = {"motion_push_amount": (0.04, 0.16, 3), "motion_drift_lo": (1.02, 1.06, 3), "motion_drift_hi": (1.03, 1.10, 3),
          "motion_drift_x": (6, 26, 0), "motion_drift_y": (3, 11, 0), "motion_static_drift": (0.004, 0.02, 4)}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def measured(look: str | None) -> dict | None:
    """The look's pooled movement (motion.json), or None for a look without reels."""
    if not look:
        return None
    try:
        data = json.loads((styles.LIB_LOOKS / look / "motion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    m = data.get("pooled") if isinstance(data, dict) else None
    return m if isinstance(m, dict) and m.get("avg_shot_s") else None


def numbers(m: dict) -> dict:
    """The config values the measured movement sets."""
    avg = _clamp(float(m["avg_shot_s"]), *AVG_SHOT)
    smin = round(_clamp(avg * 0.6, *SHOT_MIN), 2)
    smax = round(_clamp(avg * 1.7, smin + 1.0, SHOT_MAX_TOP), 2)
    e = _clamp(float(m.get("camera_move_share") or 0.0), 0.0, 1.0)
    out = {"series_shot_min": smin, "series_shot_max": smax, "shot_min": smin, "shot_max": smax}
    for k, (calm, busy, nd) in CAMERA.items():
        v = calm + (busy - calm) * e
        out[k] = int(round(v)) if nd == 0 else round(v, nd)
    return out


def apply(cfg: dict, look: str | None) -> dict:
    """The config with the look's measured movement (unchanged for a look without reels, or applied twice)."""
    if cfg.get("look_motion") == look:
        return cfg
    m = measured(look)
    if not m:
        return cfg
    return {**cfg, **numbers(m), "look_motion": look}


def describe(m: dict | None) -> list[dict]:
    """What reels made in the look will use, for the look page: [{label, value}]."""
    if not m:
        return []
    n = numbers(m)
    e = _clamp(float(m.get("camera_move_share") or 0.0), 0.0, 1.0)
    energy = "calm" if e < 0.2 else "lively" if e < 0.5 else "busy"
    return [{"label": "Shots", "value": f"{n['series_shot_min']:g}–{n['series_shot_max']:g} s each "
                                       f"(the reels average {float(m['avg_shot_s']):.1f} s)"},
            {"label": "Camera", "value": f"{energy}: pushes in {round(n['motion_push_amount'] * 100)}% a shot, "
                                        f"drifts {n['motion_drift_x']} px"},
            {"label": "Still shots", "value": f"a {n['motion_static_drift'] * 100:.1f}% creep so no frame freezes"}]


def prompt_text(m: dict | None) -> str:
    """The measured movement for the look-writing prompt (level 1), or "" when the look has no reels."""
    if not m:
        return ""
    return ("## How the reference reels move (measured from the videos)\n\n"
            f"Measured from {m['reels']} reel{'s' if m['reels'] != 1 else ''} ({m['seconds']:g} s): an average shot "
            f"of {float(m['avg_shot_s']):.1f} s ({m['cuts_per_10s']:g} cuts per 10 s), {m['zooms_per_10s']:g} zooms "
            f"and {m['pans_per_10s']:g} pans per 10 s, the camera moving {round(m['camera_move_share'] * 100)}% of "
            f"the time and holding still {round(m['still_share'] * 100)}%. Write the `motion` bullets and the style "
            "block's `motion` from these numbers: state the shot length and cut pace, how much the camera pushes, "
            "pans or holds, and keep the eases and pops in the same spirit. Reels made in this look will be cut and "
            "moved to match these numbers.\n")
