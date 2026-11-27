"""A look learnt from reels sets how reels made in it move (decision 0029, level 2).

`look_source.py` measures the reference reels (`library/looks/<id>/motion.json`, pooled): cuts per 10 s, the
average shot, zooms and pans per 10 s, and the share of time the camera moves. `apply(cfg, look)` turns that into the
config of every story in the look, the way `voice_pace.apply` turns the narrator's pace into its word budget:

- shot length: the storyboard's `series_shot_min/max` and `shot_min/max` bracket the measured average shot;
- camera energy (`camera_move_share`, 0 = the camera never moves, 1 = it always does): the kit's push, drift and
  static-drift amounts go from calm to busy (today's defaults sit at about 0.35).

A look with no reels (no motion.json) keeps the camera and cut pace as they are. `story_cfg` applies it after the
voice pace.

Every look also has a cartoony dial (decision 0037): how cartoony its characters move, 0 a grounded storybook, 1 a
rubbery cartoon. It is the config's `motion_cartoon`, which scales the motion grammar's amounts (anticipation,
overshoot, squash and stretch, arcs: kitsettings.with_dial). `cartoon(look)` finds it: the number the look writer set
(style.json `style.cartoon`, judged from the reference frames), else the built-in looks' own, else a reading of what
the look says about how its characters move, else none (the rulebook's default). It is not measured from the reference
reels' movement: those numbers (media.py) are of whole frames, where the camera and the cuts outweigh a squash or an
overshoot of one figure by far.
"""
from __future__ import annotations

import json
import re

from reelgen import kitsettings as ks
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
    """The config with the look's measured movement (unchanged for a look without reels, or applied twice) and its
    cartoony dial (when it has one)."""
    out = cfg
    if cfg.get("look_motion") != look:
        m = measured(look)
        if m:
            out = {**cfg, **numbers(m), "look_motion": look}
    dial = cartoon(look)
    if dial and out.get(ks.DIAL_KEY) != dial[0]:
        out = {**out, ks.DIAL_KEY: dial[0]}
    st = steps(look)
    if st and out.get(STEPS_KEY) != st[0]:
        out = {**out, STEPS_KEY: st[0]}
    sm = smear(look)
    if sm and out.get(SMEAR_KEY) != sm:
        out = {**out, SMEAR_KEY: sm}
    op = opening(look)
    if op and any(out.get(k) != v for k, v in op.items()):
        out = {**out, **op}
    return out


# ------------------------------------------------------------------------------------------------ the cartoony dial
BUILTIN_CARTOON = {"dark_storybook": 0.25, "cartoon_stage": 0.75}
RUBBERY = ("squash", "stretch", "bouncy", "bounce", "rubber", "elastic", "springy", "snappy", "wobbl", "jiggl",
           "exaggerat", "cartoony", "slapstick", "zany", "overshoot", "jump")
GROUNDED = ("slow", "steady", "gentle", "calm", "quiet", "subtle", "restrain", "stiff", "grounded", "realistic",
            "naturalistic", "deadpan", "weighty", "heavy", "still", "limited animation")
_ACTING = ("character", "acting", "acts ", "act with", "pose", "face", "faces", "body", "gesture", "walk", "limb",
           "squash", "people")
_CAMERA = ("camera", "push", "pan", "zoom", "cut", "caption", "parallax", "graphic", "sticker", "card", "title", "loop")


def read_dial(text: str) -> float | None:
    """How cartoony a look's written motion notes say its characters move (0.15-0.85), or None when they don't say:
    the sentences about the characters (else those not about the camera or graphics) are scored on words for rubbery
    motion against words for grounded motion."""
    parts = [x.strip().lower() for x in re.split(r"(?<=[.;!?])\s+|\n+", text or "") if x.strip()]
    acting = [x for x in parts if any(w in x for w in _ACTING)]
    pick = acting or [x for x in parts if not any(w in x for w in _CAMERA)]
    words = " ".join(pick)
    r = sum(words.count(w) for w in RUBBERY)
    g = sum(words.count(w) for w in GROUNDED)
    if not r + g:
        return None
    return round(max(0.15, min(0.85, 0.5 + 0.35 * (r - g) / (r + g))), 2)


def _look_style(look: str) -> dict:
    try:
        data = json.loads((styles.LIB_LOOKS / look / "style.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    st = data.get("style") if isinstance(data, dict) else None
    return st if isinstance(st, dict) else {}


def cartoon(look: str | None) -> tuple[float, str] | None:
    """(the look's cartoony dial 0-1, where it came from), or None when the look doesn't say."""
    if not look:
        return None
    st = _look_style(look)
    v = st.get("cartoon")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return round(max(0.0, min(1.0, float(v))), 2), "set by the look"
    if look in BUILTIN_CARTOON:
        return BUILTIN_CARTOON[look], "the built-in look"
    try:
        notes = styles.section(look, "Motion")
    except ValueError:
        notes = ""
    v = read_dial(f"{notes}\n{st.get('motion') or ''}")
    return (v, "read from its motion notes") if v is not None else None


# ------------------------------------------------------------------------------------------------ on twos
# A look may animate its characters on twos (decision 0038): style.json `style.on_twos` true (or 2, or 3 for threes)
# steps every character's poses every that many frames while the camera stays smooth (kit.js stepTl); false or
# nothing keeps them on ones. The look writer judges it from the references; it isn't measured from reels: a whole
# frame's change is mostly the camera and the cuts, so a held character pose doesn't show in media.py's numbers.
STEPS_KEY = "motion_steps"


def steps(look: str | None) -> tuple[int, str] | None:
    """(poses step every this many frames, where it came from), or None when the look doesn't say."""
    if not look:
        return None
    v = _look_style(look).get("on_twos")
    if v is True:
        return 2, "set by the look"
    if v is False:
        return 1, "set by the look"
    if isinstance(v, int) and not isinstance(v, bool) and v in (1, 2, 3):
        return v, "set by the look"
    return None


def steps_text(n: int) -> str:
    return {1: "on ones: a new pose every frame",
            2: "on twos: a new pose every other frame (about 15 a second); the camera stays smooth",
            3: "on threes: a new pose every third frame (10 a second); the camera stays smooth"}.get(n, f"every {n} frames")


# ------------------------------------------------------------------------------------------------ smears
# How a look's fast moves smear (decision 0042): style.json `style.smear`, "stretch" (the copies of a fast part
# stretched into one streak: soft, painterly) or "multiples" (spaced copies: a snappy, rubber-hose cartoon), judged by
# the look writer from the references. Without it the rulebook's `smear_style` holds. How readily things smear is the
# cartoony dial's (kitsettings.with_dial).
SMEAR_KEY = "smear_style"


def smear(look: str | None) -> str | None:
    if not look:
        return None
    v = _look_style(look).get("smear")
    return v if v in ("stretch", "multiples") else None


# ------------------------------------------------------------------------------------------------ the opening's pace
# A look may ask for a fast opening (rule storyboard.opening-pace): style.json `style.opening` {"seconds": 20,
# "picture_max": 3} sets the rulebook's `opening_seconds` / `opening_picture_max` for every story in it. A story's own
# `settings` still win (stories.own_settings runs last).
def opening(look: str | None) -> dict | None:
    if not look:
        return None
    v = _look_style(look).get("opening")
    if not isinstance(v, dict):
        return None
    out = {}
    for src, key in (("seconds", "opening_seconds"), ("picture_max", "opening_picture_max")):
        x = v.get(src)
        if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0:
            out[key] = float(x)
    return out or None


def dial_text(value: float) -> str:
    """"grounded storybook" ... "rubbery cartoon" for a dial value."""
    return ("grounded storybook" if value < 0.35 else "a little cartoony" if value < 0.65 else "rubbery cartoon")


def describe(m: dict | None, look: str | None = None) -> list[dict]:
    """What reels made in the look will use, for the look page: [{label, value}] (with `look`, its cartoony dial too)."""
    dial = cartoon(look) if look else None
    extra = [{"label": "Characters", "value": f"{dial_text(dial[0])} ({dial[0]:g}, {dial[1]}): wind-ups, overshoot and "
                                              f"squash at {round(ks.dial_factor(dial[0]) * 100)}% of the rulebook's"}] if dial else []
    st = steps(look) if look else None
    if st:
        extra.append({"label": "Poses", "value": steps_text(st[0])})
    sm = smear(look) if look else None
    if sm:
        extra.append({"label": "Smears", "value": {"stretch": "fast moves leave a stretched streak behind them",
                                                    "multiples": "fast moves leave a few copies behind them"}[sm]})
    if not m:
        return extra
    n = numbers(m)
    e = _clamp(float(m.get("camera_move_share") or 0.0), 0.0, 1.0)
    energy = "calm" if e < 0.2 else "lively" if e < 0.5 else "busy"
    return [{"label": "Shots", "value": f"{n['series_shot_min']:g}–{n['series_shot_max']:g} s each "
                                       f"(the reels average {float(m['avg_shot_s']):.1f} s)"},
            {"label": "Camera", "value": f"{energy}: pushes in {round(n['motion_push_amount'] * 100)}% a shot, "
                                        f"drifts {n['motion_drift_x']} px"},
            {"label": "Still shots", "value": f"a {n['motion_static_drift'] * 100:.1f}% creep so no frame freezes"},
            *extra]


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
