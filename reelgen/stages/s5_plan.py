"""S5: scene plan. Claude directs the clip as a fast shot list (shot_min-shot_max s each, with character poses);
shot boundaries snap to word starts."""
from __future__ import annotations

import copy
import hashlib
import inspect
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor

from rich.console import Console
from rich.table import Table

from reelgen.captions import group_captions, group_kwargs
from reelgen.job import Job, StageError
from reelgen.llm import LLM
from reelgen import asks as reel_asks
from reelgen import rulebook, scriptgen
from reelgen import acting as actmod
from reelgen import rig as rigmod
from reelgen import (camera_angles, camera_height, camera_playbook, mirror, orbit, plan_check, prop_angles, prop_staging, readtime,
                     touches,
                     staging, walks)

NAME = "plan"
OUTPUTS = ["plan.json"]

ACTIONS = ["brows_raise", "brows_furrow", "eyes_wide", "eyes_narrow", "look_left", "look_right", "look_up",
           "look_down", "head_tilt_left", "head_tilt_right", "nod", "head_shake", "flinch", "shiver",
           "arm_raise_l", "arm_raise_r", "point_l", "point_r", "lean_in", "step_back", "step_forward", "freeze",
           "scared", "hold"]
ACTION_HELP = {
    "brows_raise": "brows go up (surprise, curiosity)",
    "brows_furrow": "brows go down and in (worry, anger)",
    "eyes_wide": "eyes grow big (shock, fear)",
    "eyes_narrow": "eyes squint (suspicion, focus)",
    "look_left": "pupils glance left",
    "look_right": "pupils glance right",
    "look_up": "pupils glance up",
    "look_down": "pupils glance down",
    "head_tilt_left": "head tilts about 8 degrees to the left (curious, uneasy)",
    "head_tilt_right": "head tilts about 8 degrees to the right",
    "nod": "two small nods (agreement, reassurance)",
    "head_shake": "three small head shakes (no, disbelief)",
    "flinch": "quick shrink and duck, then recover (a sudden scare)",
    "shiver": "small fast trembling for the duration (cold, dread)",
    "arm_raise_l": "left arm lifts about 70 degrees (shielding, reaching)",
    "arm_raise_r": "right arm lifts about 70 degrees",
    "point_l": "left arm points out, held",
    "point_r": "right arm points out, held",
    "lean_in": "body leans about 5 degrees forward (peering, tension)",
    "step_back": "character slides a little backwards, away from where it faces; persists to the end of the shot",
    "step_forward": "character slides a little forwards, the way it faces; persists to the end of the shot",
    "freeze": "all idle breathing stops from this moment to the end of the shot (dread)",
    "scared": "a frightened face held for `dur` (up to the shot's end): eyes wide, brows up and pinched, the smile "
              "gone (mouth a small open gasp unless the character is speaking); horror, fear, shock",
    "hold": "the character keeps still for `dur`: a move it is in keeps its pose until the hold ends, breathing, sway "
            "and blinks pause (a beat to land, a stunned stillness)",
}
# Whole-arm gestures of a character with a rubber-hose rig (docs/rig.md). The kit plays them as poses of jointed
# limbs; a character without a rig can't do them, and validate_plan says so.
GESTURES = rigmod.gesture_help()
GESTURE_PROBE = next(iter(GESTURES))     # any rig gesture: a drawing plays all of them or none (acting.playable)
ACTIONS = ACTIONS + list(GESTURES)
ACTION_HELP.update({k: f"{v}; only for a `jointed` character, standing or sitting in front view" for k, v in GESTURES.items()})
# acting choices (decision 0038): every move's speed and size; "auto" takes the default from the script
SPEEDS = list(actmod.SPEEDS)
SIZES = list(actmod.SIZES)
MOODS = list(actmod.MOODS)
AUTO = actmod.AUTO
CAMERA_TYPES = ["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "drift",
                "crash_zoom", "whip_pan", "orbit_left", "orbit_right"]
ORBIT_MIN = 1.2          # an orbit needs this long to read as a move round someone
FRAMINGS = ["wide", "medium", "close_up"]
POSES = ["standing", "sitting", "kneeling", "lying"]
SHOT_MIN, SHOT_MAX, MAX_SHOTS = 1.2, 4.0, 16
ZOOM_MIN, ZOOM_MAX = 1.0, 1.35
TRANSITIONS = ["cut", "fade", "dip_to_black"]
FX = ["dust", "fog", "flicker", "darken"]
CAPTION_BAND = (1040, 1220)  # px


def _obj(props: dict, optional: tuple = ()) -> dict:
    """A closed object; every property is required except `optional` (few: each one grows the output grammar)."""
    return {"type": "object", "additionalProperties": False, "required": [k for k in props if k not in optional],
            "properties": props}


_S = {"type": "string"}
_N = {"type": "number"}


def _enum(vals) -> dict:
    return {"type": "string", "enum": list(vals)}


def _arr(item: dict) -> dict:
    return {"type": "array", "items": item}


PLAN_SCHEMA = _obj({
    "shots": _arr(_obj({
        "id": _S, "start": _N, "end": _N, "setting": _S, "framing": _enum(FRAMINGS),
        "camera": _obj({"type": _enum(CAMERA_TYPES), "from": _N, "to": _N, "focus_x": _N, "focus_y": _N}),
        "characters": _arr(_obj({
            "id": _S, "pose": _enum(POSES), "x": _N, "y": _N, "scale": _N, "facing": _enum(["left", "right"]),
            "acting": _arr(_obj({"t": _N, "do": _enum(ACTIONS), "dur": _N})),
            "speaking": _arr(_obj({"start": _N, "end": _N})),
        })),
        "props": _arr(_obj({"id": _S, "description": _S, "x": _N, "y": _N, "enter_t": _N, "motion": _S})),
        "fx": _arr(_enum(FX)),
        "transition_out": _enum(TRANSITIONS),
        "beat": _S,
    })),
    "emphasis": _arr(_obj({"id": _S, "word": _S})),
})


# ---------------------------------------------------------------- pure helpers
def caption_groups(words: list[dict], cfg: dict | None = None) -> list[dict]:
    return group_captions(words, **group_kwargs(cfg))


def cut_points(words: list[dict]) -> list[float]:
    return [0.0] + [float(w["start"]) for w in words]


def snap_shots_window(shots: list[dict], words: list[dict], a0: float, a1: float, tol: float = 0.6) -> list[dict]:
    """Snap interior shot boundaries to word starts inside [a0, a1]; first start is a0, last end is a1."""
    out = sorted(copy.deepcopy(shots), key=lambda s: s["start"])
    if not out:
        return out
    cuts = [a0] + [float(w["start"]) for w in words if a0 <= float(w["start"]) <= a1]
    bounds = [a0]
    for s in out[1:]:
        b = float(s["start"])
        near = min(cuts, key=lambda c: abs(c - b))
        bounds.append(near if abs(near - b) <= tol else b)
    bounds.append(float(a1))
    for i, s in enumerate(out):
        s["start"] = round(bounds[i], 3)
        s["end"] = round(bounds[i + 1], 3)
    return out


def snap_shots(shots: list[dict], words: list[dict], duration: float, tol: float = 0.6) -> list[dict]:
    return snap_shots_window(shots, words, 0.0, float(duration), tol)


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(min(max(v, lo), hi), 3)


def shot_range(dur: float, shot_min: float = SHOT_MIN, shot_max: float = SHOT_MAX) -> tuple[int, int]:
    """How many shots a span of `dur` seconds takes when each lasts shot_min-shot_max s (at most MAX_SHOTS)."""
    hi = max(1, min(MAX_SHOTS, int(math.floor(dur / shot_min + 1e-9))))
    lo = min(max(1, int(math.ceil(dur / shot_max - 1e-9))), hi)
    return lo, hi


def repair_shots(shots: list[dict]) -> list[dict]:
    """Clamp harmless near-misses (times just outside the snapped window, long durations, camera values)
    instead of burning a model retry on them; a `static` camera becomes a gentle drift. Shot times are never
    touched, so a repair cannot create a shot shorter than shot_min. Structural problems are left for
    validate_plan."""
    out = copy.deepcopy(shots)
    for s in out:
        a, b = s["start"], s["end"]
        cam = s["camera"]
        for k in ("from", "to"):
            cam[k] = _clamp(cam[k], ZOOM_MIN, ZOOM_MAX)
        if cam.get("type") == "static":
            cam.update(type="drift", **{"from": 1.0, "to": 1.04})
        if "shake" in cam:                 # PLAN_SCHEMA_V2 only: the legacy schema has no shake
            cam["shake"] = _clamp(float(cam.get("shake") or 0.0), 0.0, 1.0)
        if cam.get("type") == "crash_zoom" and cam["to"] < cam["from"]:
            cam["from"], cam["to"] = cam["to"], cam["from"]
        if cam.get("type") in orbit.TYPES and (not s["characters"] or b - a < ORBIT_MIN):
            cam.update(type="drift", **{"from": 1.0, "to": 1.04})     # nobody to circle round, or too short to read
        for k in ("focus_x", "focus_y"):
            cam[k] = _clamp(cam[k], 0.0, 1.0)
        for c in s["characters"]:
            for ac in c["acting"]:
                ac["t"] = _clamp(ac["t"], a, b)
                ac["dur"] = _clamp(ac["dur"], 0.1, 6.0)
            for sp in c["speaking"]:
                sp["start"] = _clamp(sp["start"], a, b)
                sp["end"] = _clamp(sp["end"], a, b)
            # an interval lying outside the shot clamps to nothing: drop it rather than fail validation
            c["speaking"] = [sp for sp in c["speaking"] if sp["end"] - sp["start"] >= 0.05]
        for p in s["props"]:
            p["enter_t"] = _clamp(p["enter_t"], a, b)
    return out


HEAD_TOP_MIN, HEAD_BOTTOM_MAX = 260, 990


def pose_names(bible_char: dict | None) -> list[str]:
    """Poses a character has: standing always, then the bible's `poses` keys in canonical order."""
    have = set((bible_char or {}).get("poses") or {}) | set(rigmod.bible_stances(bible_char))
    return ["standing"] + [p for p in POSES if p != "standing" and p in have]


def poses_text(bible_char: dict | None) -> str:
    """The character's poses for the planner, each drawn from a brief of its own followed by what its drawing shows
    (a pose drawn from behind already faces away: Do Maa, 29 Nov, the planner stood the Maa up to get her back)."""
    out = []
    for pose in pose_names(bible_char):
        brief = (((bible_char or {}).get("poses") or {}).get(pose) or {}).get("brief") or ""
        from reelgen import poses as posemod      # late: poses imports the stages package
        default = (posemod.POSES.get(pose) or {}).get("brief") or ""
        if pose == "standing" or not brief or brief == default:
            out.append(pose)
        else:
            out.append(f"{pose} (drawn as: {' '.join(brief.split())[:220]}; play it as drawn, heading none)")
    return ", ".join(out)


def jointed_line(bible_char: dict | None) -> dict:
    """{"jointed": ...} for a character with a rig (what its limbs can do, for the planner's character list), else {}."""
    if not rigmod.hose_file(bible_char):
        return {}
    return {"jointed": "yes: its arms bend. Acting can use " + ", ".join(GESTURES) + "; a hand can `reach` to "
                       + ", ".join(rigmod.spot_names()) + " or to a prop nobody holds"}


def gesture_where(bible_char: dict | None, fits: dict | None = None) -> dict:
    """{"gestures_play": ...} for a rigged character: the poses and views whose drawing has a rig, so its gestures and
    reaches play there (acting.playable decides the same way; elsewhere code swaps a gesture for a face move). {} for
    a character without a rig (the move list already says gestures are for `jointed` characters only)."""
    if not rigmod.hose_file(bible_char):
        return {}
    yes, no = [], []
    views = view_names(bible_char)
    for pose in pose_names(bible_char):
        if pose == "standing":
            ok = [v for v in views if actmod.playable(bible_char, GESTURE_PROBE, "standing", v, fits)]
            bad = [v for v in views if v not in ok]
            if ok:
                yes.append("standing" + (f" ({', '.join(ok)} view{'s' if len(ok) > 1 else ''})" if bad else ""))
            if bad:
                no.append(f"standing in the {', '.join(bad)} view{'s' if len(bad) > 1 else ''}")
        elif actmod.playable(bible_char, GESTURE_PROBE, pose, "front", fits):
            yes.append(pose)
        else:
            no.append(pose)
    text = (("only " if no else "") + " or ".join(yes)) if yes else "nowhere"
    if no:
        text += "; " + ", ".join(no) + ": face moves, point and arm_raise only"
    return {"gestures_play": text}


def pose_entry(bible_char: dict | None, pose: str = "standing") -> dict:
    """The bible's `poses[pose]` entry ({} for standing unless the bible lists one, or an unknown pose)."""
    return (((bible_char or {}).get("poses") or {}).get(pose)) or {}


def view_entry(bible_char: dict | None, view: str | None) -> dict:
    """The bible's `views[view]` drawing entry for a turned view ({} for front/unknown, i.e. use the standing
    drawing). The design kit adds `views.three_quarter` = {svg, viewbox, ground, rig}."""
    if not view or view == "front":
        return {}
    return (((bible_char or {}).get("views") or {}).get(view)) or {}


def view_names(bible_char: dict | None) -> list[str]:
    """Views a character can be drawn in: front always, then the bible's `views` keys other than front."""
    return ["front"] + [v for v in ((bible_char or {}).get("views") or {}) if v != "front"]


def pose_geometry(bible_char: dict | None, pose: str = "standing",
                  view: str | None = None) -> tuple[tuple[float, float], tuple[float, float]]:
    """((viewBox w, h), (ground x, y)) of a character's pose; standing is 600x900 with the ground point 300,880.
    A turned `view` (standing only) uses views[view]'s own viewbox/ground when the bible has them."""
    e = view_entry(bible_char, view) if pose == "standing" else {}
    e = e or pose_entry(bible_char, pose)
    vb = e.get("viewbox") or [600, 900]
    gr = e.get("ground") or [300, 880]
    return (float(vb[0]), float(vb[1])), (float(gr[0]), float(gr[1]))


def head_key(cid: str, pose: str = "standing", view: str | None = None) -> str:
    """Key of a head box in ctx["heads"]: the character id for standing, "id:pose" for the other poses,
    "id@view" for a turned standing view."""
    if pose == "standing" and view and view != "front":
        return f"{cid}@{view}"
    return cid if pose == "standing" else f"{cid}:{pose}"


def _head_bbox(bible_char: dict | None, pose: str = "standing", view: str | None = None) -> list[float]:
    """Head box [x, y, w, h] in the pose's viewBox: measured if available, else (standing) estimated from the
    neck pivot. A pose without its own box falls back to the standing one; so does a view without one."""
    if pose == "standing" and view and view != "front":
        try:
            return list(view_entry(bible_char, view)["rig"]["head_bbox"])
        except (KeyError, TypeError):
            pass
    if pose != "standing":
        try:
            return list(pose_entry(bible_char, pose)["rig"]["head_bbox"])
        except (KeyError, TypeError):
            pass
    try:
        return list((bible_char.get("rig") or {})["head_bbox"])
    except (KeyError, TypeError, AttributeError):
        pass
    neck = 330.0
    try:
        neck = float(bible_char["rig"]["pivots"]["head"][1])
    except (KeyError, TypeError, IndexError):
        pass
    return [200.0, neck - 230.0, 200.0, 230.0]


def head_span(char_plan: dict, head_bbox: list[float], camera: dict | None = None,
              ground: tuple[float, float] | list[float] = (300, 880)) -> tuple[float, float]:
    """Top and bottom of the head in frame px, including how the camera zoom (about focus_y) moves them.
    `ground` is the pose's ground point in its viewBox (feet at y=880 for standing; the plan's y puts that point
    on screen). (Measured on lucknow-p1: a head centred at 945 px passed the old face-centre check but a 1.15x
    push-in put it on the first caption line.)"""
    gy = float(ground[1])
    y_feet, sc = char_plan["y"] * 1920, char_plan["scale"]
    top0 = y_feet - (gy - head_bbox[1]) * sc
    bot0 = y_feet - (gy - head_bbox[1] - head_bbox[3]) * sc
    zooms, fy = [1.0], 0.5 * 1920
    if camera:
        zooms = [float(camera.get("from", 1.0)), float(camera.get("to", 1.0))]
        fy = float(camera.get("focus_y", 0.5)) * 1920
    return (min(fy + (top0 - fy) * z for z in zooms), max(fy + (bot0 - fy) * z for z in zooms))


HEAD_SIDE_MARGIN = 16.0


def head_span_x(char_plan: dict, head_bbox: list[float], camera: dict | None = None,
                ground: tuple[float, float] | list[float] = (300, 880)) -> tuple[float, float]:
    """Left and right of the head in frame px, including the camera zoom about focus_x and a left-facing flip
    (mirrored about the ground point). A lying close-up put Kavita's head past the frame edge in 18 frames of
    lucknow-3min-v2's first QA round; head_span only checked top/bottom."""
    gx = float(ground[0])
    x_feet, sc = char_plan["x"] * 1080, char_plan["scale"]
    if char_plan.get("facing") == "left":
        left0 = x_feet - (head_bbox[0] + head_bbox[2] - gx) * sc
    else:
        left0 = x_feet - (gx - head_bbox[0]) * sc
    right0 = left0 + head_bbox[2] * sc
    zooms, fx = [1.0], 0.5 * 1080
    if camera:
        zooms = [float(camera.get("from", 1.0)), float(camera.get("to", 1.0))]
        fx = float(camera.get("focus_x", 0.5)) * 1080
    return (min(fx + (left0 - fx) * z for z in zooms), max(fx + (right0 - fx) * z for z in zooms))


def face_y(char_plan: dict, bible_char: dict | None) -> float:
    neck = 330.0
    try:
        neck = float(bible_char["rig"]["pivots"]["head"][1])
    except (KeyError, TypeError, IndexError):
        pass
    return char_plan["y"] * 1920 - (880 - neck + 80) * char_plan["scale"]


def _norm(w: str) -> str:
    return re.sub(r"[^\w]+", "", w, flags=re.UNICODE).casefold()


def _cast(shot: dict) -> set:
    """Who is in a shot, with poses: {(character id, pose)}."""
    return {(c.get("id"), c.get("pose") or "standing") for c in shot.get("characters", [])}


def validate_plan(data: dict, ctx: dict) -> None:
    errs: list[str] = []
    shots = data.get("shots") or []
    duration = ctx["duration"]
    words = ctx["words"]
    mids = [(w["start"] + w["end"]) / 2 for w in words]
    lo, hi = CAPTION_BAND
    w0, w1 = ctx.get("window") or (0.0, duration)
    smin, smax = float(ctx.get("shot_min", SHOT_MIN)), float(ctx.get("shot_max", SHOT_MAX))
    lo_n, hi_n = shot_range(w1 - w0, smin, smax)
    min_shots, max_shots = ctx.get("min_shots", lo_n), ctx.get("max_shots", hi_n)

    if not min_shots <= len(shots) <= max_shots:
        errs.append(f"Use {min_shots}-{max_shots} shots (you gave {len(shots)}); each shot lasts "
                    f"{smin:g}-{smax:g} s.")
    seen: set = set()
    framings = set()
    for s in shots:
        sid = s.get("id", "?")
        if sid in seen:
            errs.append(f"{sid}: duplicate shot id. Give every shot a unique id.")
        seen.add(sid)
        a, b = s["start"], s["end"]
        if a < w0 - 0.001 or b > w1 + 0.001:
            errs.append(f"{sid}: {a}-{b} is outside this act's window ({w0:g}-{w1:g} s). Keep every shot "
                        f"inside the window; times are absolute episode seconds.")
        if b - a < smin - 0.001:
            errs.append(f"{sid}: lasts {b - a:.2f} s after snapping to word boundaries; every shot must be at "
                        f"least {smin:g} s. Merge it with a neighbour or move its start.")
        slack = 0.5 if b >= w1 - 0.001 else 0.3    # snapping to word starts can stretch a shot a little
        if counted_length(a, b, ctx) > smax + slack:     # the silent tail after the last line isn't counted
            errs.append(f"{sid}: lasts {b - a:.2f} s after snapping to word boundaries; every shot must be at "
                        f"most {smax:g} s. Split it in two (cut on a beat or a sentence start) or move its end.")
        if s["setting"] not in ctx["settings"]:
            errs.append(f"{sid}: unknown setting {s['setting']!r}. Use one of: {', '.join(sorted(ctx['settings']))}.")
        framings.add(s["framing"])
        cam = s["camera"]
        zmax = float(ctx.get("zoom_max", ZOOM_MAX))
        for k in ("from", "to"):
            if not ZOOM_MIN <= cam[k] <= zmax:
                errs.append(f"{sid}: camera.{k}={cam[k]} is outside {ZOOM_MIN}-{zmax}. Keep the zoom between "
                            f"{ZOOM_MIN} and {zmax}.")
        for k in ("focus_x", "focus_y"):
            if not 0 <= cam[k] <= 1:
                errs.append(f"{sid}: camera.{k}={cam[k]} must be between 0 and 1.")
        for f in s["fx"]:
            if f not in FX:
                errs.append(f"{sid}: unknown fx {f!r}. Use only: {', '.join(FX)}.")
        chars = s["characters"]
        if len(chars) > 3:
            errs.append(f"{sid}: {len(chars)} characters; use at most 3.")
        cseen: set = set()
        for c in chars:
            cid = c["id"]
            if cid in cseen:
                errs.append(f"{sid}: {cid} appears twice in the shot. List each character once.")
            cseen.add(cid)
            bc = ctx["characters"].get(cid)
            if bc is None:
                errs.append(f"{sid}: unknown character {cid!r}. Use one of: {', '.join(sorted(ctx['characters']))}.")
                continue
            if not 0 <= c["x"] <= 1:
                errs.append(f"{sid}: {cid} x={c['x']} must be between 0 and 1.")
            if not 0.3 <= c["y"] <= 2.2:
                errs.append(f"{sid}: {cid} y={c['y']} must be between 0.3 and 2.2.")
            if not 0.4 <= c["scale"] <= 3.0:
                errs.append(f"{sid}: {cid} scale={c['scale']} must be between 0.4 and 3.0.")
            pose = c.get("pose") or "standing"
            have = pose_names(bc)
            if pose not in have:
                errs.append(f"{sid}: {cid} has no {pose!r} pose. Available poses for {cid}: {', '.join(have)}. "
                            f"Pick one of those.")
                pose = "standing"
            view = c.get("view")
            gy = pose_geometry(bc, pose, view)[1][1]
            hb = (ctx.get("heads") or {}).get(head_key(cid, pose, view)) or _head_bbox(bc, pose, view)
            top, bot = head_span(c, hb, cam, pose_geometry(bc, pose, view)[1])
            # series plans are checked by reelgen.staging instead, state by state under the camera of that moment
            if ctx.get("staged"):
                top, bot = HEAD_TOP_MIN, HEAD_BOTTOM_MAX
            if top < HEAD_TOP_MIN or bot > HEAD_BOTTOM_MAX:
                up_top, up_bot = (gy - hb[1]) * c["scale"], (gy - hb[1] - hb[3]) * c["scale"]
                y_lo, y_hi = (HEAD_TOP_MIN + up_top) / 1920, (HEAD_BOTTOM_MAX - 40 + up_bot) / 1920
                where = ("below the captions, under the platform buttons" if top >= hi else
                         "inside the caption band" if bot > HEAD_BOTTOM_MAX else "too near the top of the frame")
                fix = (f"at scale {c['scale']}, y between {y_lo:.2f} and {y_hi:.2f} keeps the head in "
                       f"{HEAD_TOP_MIN}-{HEAD_BOTTOM_MAX} px" if y_lo <= y_hi else
                       f"scale {c['scale']} is too big for this camera; reduce it")
                errs.append(f"{sid}: {cid}'s ({pose}) head would span y≈{top:.0f}-{bot:.0f} px after the camera move, "
                            f"{where} (keep the whole head between {HEAD_TOP_MIN} and {HEAD_BOTTOM_MAX} px; "
                            f"captions start at {lo} px). Change y or scale ({fix}), or zoom less / move "
                            f"camera.focus_y up to the head.")
            for ac in c["acting"]:
                if not a - 0.001 <= ac["t"] <= b + 0.001:
                    errs.append(f"{sid}: {cid} acting {ac['do']} at t={ac['t']} is outside the shot "
                                f"({a}-{b}). Use a time inside the shot.")
                if ac["do"] not in ACTIONS:
                    errs.append(f"{sid}: {cid} unknown action {ac['do']!r}.")
                elif ac["do"] in GESTURES and not rigmod.hose_file(bc):
                    errs.append(f"{sid}: {cid} can't do {ac['do']!r}: only a `jointed` character can. For {cid} use "
                                f"arm_raise_l/r, point_l/r or a face action.")
                if not 0.1 <= ac["dur"] <= 6:
                    errs.append(f"{sid}: {cid} acting {ac['do']} dur={ac['dur']} must be 0.1-6 s. Set dur to 6 or less "
                                f"(for freeze, step_back and step_forward dur is ignored: they last to the end of the shot).")
                if ac.get("speed") not in (None, AUTO, *SPEEDS):
                    errs.append(f"{sid}: {cid} acting {ac['do']} speed {ac.get('speed')!r}: use one of "
                                f"{', '.join(SPEEDS)} or {AUTO!r}.")
                if ac.get("size") not in (None, AUTO, *SIZES):
                    errs.append(f"{sid}: {cid} acting {ac['do']} size {ac.get('size')!r}: use one of "
                                f"{', '.join(SIZES)} or {AUTO!r}.")
            for sp in c["speaking"]:
                if sp["start"] >= sp["end"]:
                    errs.append(f"{sid}: {cid} speaking interval {sp['start']}-{sp['end']} must have start < end.")
                    continue
                if sp["start"] < a - 0.05 or sp["end"] > b + 0.05:
                    errs.append(f"{sid}: {cid} speaking {sp['start']}-{sp['end']} is outside the shot "
                                f"({a}-{b}). Keep it inside, splitting it across shots if needed.")
                if not any(sp["start"] <= m <= sp["end"] for m in mids):
                    errs.append(f"{sid}: {cid} speaking {sp['start']}-{sp['end']} covers no spoken word. "
                                f"Align it with the quoted words.")
        for p in s["props"]:
            if not a - 0.001 <= p["enter_t"] <= b + 0.001:
                errs.append(f"{sid}: prop {p['id']} enter_t={p['enter_t']} is outside the shot ({a}-{b}). "
                            f"Use a time between {a} and {b} (shot times are absolute clip seconds).")
            for k in ("x", "y"):
                if not 0 <= p[k] <= 1:
                    errs.append(f"{sid}: prop {p['id']} {k}={p[k]} must be between 0 and 1.")
    if shots and len(framings) < ctx.get("min_framings", 2):
        errs.append("Use at least 2 different framings across the shots (wide, medium, close_up).")
    if ctx.get("variety", True):
        ordered = sorted((x for x in shots if "start" in x), key=lambda x: x["start"])
        for prev, cur in zip(ordered, ordered[1:]):
            if cur.get("framing") == prev.get("framing") and _cast(cur) == _cast(prev):
                who = ", ".join(f"{cid} {pose}" if pose != "standing" else cid for cid, pose in sorted(_cast(cur))) \
                    or "an empty scene"
                errs.append(f"{cur.get('id', '?')} repeats {prev.get('id', '?')}'s "
                            f"{str(cur.get('framing', '')).replace('_', '-')} shot of {who}; change the framing, "
                            f"who is in frame, or cut to a detail.")

    ids = ctx["caption_ids"]
    groups = ctx.get("caption_texts", {})
    emph = data.get("emphasis") or []
    for e in emph:
        if e["id"] not in ids:
            errs.append(f"emphasis: {e['id']!r} is not a caption group id.")
            continue
        word = _norm(e["word"])
        if word and groups and word not in [_norm(t) for t in groups[e["id"]].split()]:
            errs.append(f"emphasis: {e['word']!r} does not appear in {e['id']} ({groups[e['id']]!r}). "
                        f"Copy a word exactly from the group's text or leave it empty.")
    if ids and len([e for e in emph if e["word"].strip()]) > 0.4 * len(ids):
        errs.append(f"emphasis: too many groups emphasised ({len(emph)} of {len(ids)}); keep it under 40%.")
    if errs:
        raise ValueError("\n".join(errs))


# ---------------------------------------------------------------- prompt vars
def _fmt(t: float) -> str:
    return f"{t:.2f}"


def _head_line(c: dict) -> str:
    """The head geometry of every pose of a character, in the form the prompt quotes it."""
    parts = []
    for pose in pose_names(c):
        hb, gy = _head_bbox(c, pose), pose_geometry(c, pose)[1][1]
        what = "feet" if pose == "standing" else "ground point"
        parts.append(f"head spans {gy - hb[1] - hb[3]:.0f}-{gy - hb[1]:.0f} px × scale above the {what} "
                     f"(head top y = y·1920 − {gy - hb[1]:.0f}·scale)")
    return parts[0] if len(parts) == 1 else "; ".join(f"{n}: {t}" for n, t in zip(pose_names(c), parts))


def poses_line(bible: dict) -> str:
    return "; ".join(f"{c['id']}: {', '.join(pose_names(c))}" for c in bible["characters"])


def _prompt_vars(select: dict, words: dict, bible: dict, duration: float, groups: list[dict],
                 cfg: dict | None = None) -> dict:
    cfg = cfg or {}
    smin, smax = float(cfg.get("shot_min", SHOT_MIN)), float(cfg.get("shot_max", SHOT_MAX))
    lo, hi = shot_range(duration, smin, smax)
    chars = []
    for c in bible["characters"]:
        chars.append({
            "id": c["id"], "name": c["name"], "role": c["role"], "look": c["look"],
            "acting_notes": c["acting_notes"], "gestures": c["gestures"], "scale": c["scale"],
            "poses": poses_text(c), "head": _head_line(c),
        } | jointed_line(c))
    settings = [{k: s[k] for k in ("id", "name", "description", "time_of_day", "lighting")}
                for s in bible["settings"]]
    return {
        "story": bible["story"], "style": bible["style"], "characters": chars, "settings": settings,
        "part_label": select.get("part_label", "PART 1"), "duration": f"{duration:g}",
        "sentences": "\n".join(f"[{_fmt(s['start'])}–{_fmt(s['end'])}] {s['text']}" for s in words["sentences"]),
        "words": "\n".join(f"#{i} {_fmt(w['start'])}–{_fmt(w['end'])} {w['w']}" for i, w in enumerate(words["words"])),
        "caption_groups": "\n".join(f"{g['id']} [{_fmt(g['start'])}–{_fmt(g['end'])}] {g['text']}" for g in groups),
        "actions": "\n".join(f"{k}: {v}" for k, v in ACTION_HELP.items()),
        "camera_types": ", ".join(CAMERA_TYPES),
        "shot_range": f"{lo}–{hi}", "shot_min": f"{smin:g}", "shot_max": f"{smax:g}", "poses": poses_line(bible),
    }


def _measure_heads(job: Job, cfg: dict, bible: dict, face_boxes: dict | None = None,
                   part_boxes: dict | None = None) -> dict:
    """Measured head boxes (headless Chrome, ~1 s) keyed by head_key: the character id for standing, "id:pose"
    for the other poses. Poses whose SVG can't be measured keep the bible's stored head_bbox. Falls back to
    estimates on failure. `face_boxes` (a dict) is filled, from the same measurement, with each drawing's face box
    (brows to mouth), which the closer framing sizes shots on (reelgen/faces.py, rule storyboard.framing-sizes);
    `part_boxes` likewise gets each drawing's hands / feet / eyes boxes (staging.part_boxes) for part inserts."""
    try:
        from reelgen import preview
        svgs, vbs, keys = {}, {}, {}
        for c in bible["characters"]:
            for pose in pose_names(c):
                rel = c.get("svg") if pose == "standing" else pose_entry(c, pose).get("svg")
                if not rel or not job.path(rel).exists():
                    continue
                k = f"{c['id']}__{pose}"
                svgs[k] = job.path(rel).read_text()
                vbs[k] = list(pose_geometry(c, pose)[0])
                keys[k] = head_key(c["id"], pose)
            for view in view_names(c)[1:]:
                rel = view_entry(c, view).get("svg")
                if not rel or not job.path(rel).exists():
                    continue
                k = f"{c['id']}__v_{view}"
                svgs[k] = job.path(rel).read_text()
                vbs[k] = list(pose_geometry(c, "standing", view)[0])
                keys[k] = head_key(c["id"], "standing", view)
        if not svgs:
            return {}
        kw = {"viewboxes": vbs} if "viewboxes" in inspect.signature(preview.measure_svgs).parameters else {}
        out = preview.measure_svgs(cfg, svgs, **kw)
        if face_boxes is not None:
            from reelgen import faces
            for k, m in out.items():
                f = faces.from_parts(m.get("parts") or {})
                if f:
                    face_boxes[keys[k]] = f
        if part_boxes is not None:
            for k, m in out.items():
                pb = staging.part_boxes(m.get("parts") or {})
                if pb:
                    part_boxes[keys[k]] = pb
        return {keys[k]: m["parts"]["head"] for k, m in out.items() if m.get("parts", {}).get("head")}
    except Exception as e:  # noqa: BLE001 - measurement improves the check but isn't required
        Console().print(f"[yellow]head measurement failed ({e}); using estimates[/yellow]")
        return {}


def build_ctx(job: Job, cfg: dict, bible: dict, words: list[dict], envelope: dict) -> dict:
    """Validation context for validate_plan. Also records the measured head boxes on the bible characters
    (rig.head_bbox, poses[pose].rig.head_bbox; in memory only) so prompts quote the measurement, not the
    estimate."""
    groups = caption_groups(words, cfg)
    face_boxes: dict = {}
    part_boxes: dict = {}
    ctx = {
        "duration": envelope["duration"], "words": words, "caption_ids": {g["id"] for g in groups},
        "caption_texts": {g["id"]: g["text"] for g in groups},
        "characters": {c["id"]: c for c in bible["characters"]},
        "settings": {s["id"] for s in bible["settings"]},
        "heads": _measure_heads(job, cfg, bible, face_boxes, part_boxes),
        "faces": face_boxes,
        "parts": part_boxes,
        "shot_min": float(cfg.get("shot_min", SHOT_MIN)), "shot_max": float(cfg.get("shot_max", SHOT_MAX)),
    }
    for c in bible["characters"]:
        for view in view_names(c)[1:]:
            hb = ctx["heads"].get(head_key(c["id"], "standing", view))
            if hb and isinstance(c["views"].get(view), dict):
                c["views"][view].setdefault("rig", {})["head_bbox"] = hb
        for pose in pose_names(c):
            hb = ctx["heads"].get(head_key(c["id"], pose))
            if not hb:
                continue
            if pose == "standing":
                c.setdefault("rig", {})["head_bbox"] = hb
            else:
                c["poses"][pose].setdefault("rig", {})["head_bbox"] = hb
    return ctx


# ---------------------------------------------------------------- long-form (acts)
OUTLINE_SCHEMA = _obj({
    "acts": _arr(_obj({
        "act": {"type": "integer"}, "setting": _S, "characters": _arr(_S), "mood": _S, "through_line": _S,
        "opening_framing": _enum(FRAMINGS), "closing_framing": _enum(FRAMINGS), "continuity": _S,
    })),
})


def split_acts(sentences: list[dict], duration: float, target: float, lo: float, hi: float) -> list[tuple[float, float]]:
    """Split [0, duration] into contiguous acts whose boundaries are sentence starts. Greedy: close an act once
    it reaches `target`; never exceed `hi` unless one sentence forces it; a final act shorter than `lo` is
    merged into the previous one (or the boundary is rebalanced when the merge would exceed `hi`)."""
    duration = float(duration)
    starts = sorted({float(s["start"]) for s in sentences if 0 < float(s["start"]) < duration})
    bounds = [0.0]
    cur = 0.0
    while duration - cur > target:
        cands = [b for b in starts if b > cur]
        pick = next((b for b in cands if b - cur >= target), None)
        if pick is None:
            break
        if pick - cur > hi:
            prev = [b for b in cands if b < pick]
            if prev:
                pick = prev[-1]
        bounds.append(pick)
        cur = pick
    # tail handling
    if len(bounds) > 1 and duration - bounds[-1] < lo:
        last, prev0 = bounds.pop(), bounds[-1]
        if duration - prev0 > hi:
            mid = (prev0 + duration) / 2
            ok = [b for b in starts if prev0 < b < duration and b - prev0 >= lo and duration - b >= lo
                  and b - prev0 <= hi and duration - b <= hi]
            if ok:
                bounds.append(min(ok, key=lambda b: abs(b - mid)))
    edges = bounds + [duration]
    return [(round(edges[i], 3), round(edges[i + 1], 3)) for i in range(len(edges) - 1)]


def outline_prompt_vars(select: dict, words: dict, bible: dict, duration: float,
                        acts: list[tuple[float, float]]) -> dict:
    v = _prompt_vars(select, words, bible, duration, [])
    chars = [{"id": c["id"], "name": c["name"], "role": c["role"], "scale": c["scale"],
              "look": (c["look"] if len(c["look"]) <= 160 else c["look"][:157] + "...")} for c in bible["characters"]]
    settings = [{k: s[k] for k in ("id", "name", "description", "time_of_day")} for s in bible["settings"]]
    lines = []
    for n, (a0, a1) in enumerate(acts, 1):
        text = " ".join(x["text"] for x in words["sentences"] if a0 <= float(x["start"]) < a1 or
                        (n == 1 and float(x["start"]) < a1))
        lines.append(f"Act {n} [{a0:.2f}–{a1:.2f} s]: {text}")
    return {"duration": f"{duration:g}", "story": v["story"], "style": v["style"], "characters": chars,
            "settings": settings, "acts": "\n".join(lines)}


def validate_outline(data: dict, n_acts: int, ctx: dict) -> None:
    errs: list[str] = []
    entries = data.get("acts") or []
    if len(entries) != n_acts:
        errs.append(f"Give exactly one entry per act ({n_acts}); you gave {len(entries)}.")
    for i, e in enumerate(entries, 1):
        if e.get("act") != i:
            errs.append(f"entry {i}: act must be {i} (entries in order, numbered from 1), got {e.get('act')!r}.")
        if e["setting"] not in ctx["settings"]:
            errs.append(f"act {i}: unknown setting {e['setting']!r}. Use one of: {', '.join(sorted(ctx['settings']))}.")
        for c in e["characters"]:
            if c not in ctx["characters"]:
                errs.append(f"act {i}: unknown character {c!r}. Use one of: {', '.join(sorted(ctx['characters']))}.")
        if len(e["characters"]) > 3:
            errs.append(f"act {i}: {len(e['characters'])} characters; use at most 3.")
    if errs:
        raise ValueError("\n".join(errs))


def act_prompt_vars(base: dict, n: int, total_acts: int, window: tuple[float, float], outline: list[dict],
                    wdata: dict, groups: list[dict], cfg: dict | None = None) -> dict:
    a0, a1 = window
    cfg = cfg or {}
    lo, hi = shot_range(a1 - a0, float(cfg.get("shot_min", SHOT_MIN)), float(cfg.get("shot_max", SHOT_MAX)))
    inside = lambda t: a0 <= float(t) < a1  # noqa: E731
    sents = [x for x in wdata["sentences"] if inside(x["start"]) or (n == 1 and float(x["start"]) < a1)]
    wl = [(i, w) for i, w in enumerate(wdata["words"]) if inside(w["start"])]
    gl = [g for g in groups if inside(g["start"])]
    v = dict(base)
    v.update({
        "act": str(n), "acts_total": str(total_acts), "total": base["duration"], "shot_range": f"{lo}–{hi}",
        "outline": outline[n - 1],
        "prev_outline": outline[n - 2] if n > 1 else "none: this is the first act",
        "next_outline": outline[n] if n < total_acts else "none: this is the last act",
        "act_start": _fmt(a0), "act_end": _fmt(a1),
        "sentences": "\n".join(f"[{_fmt(x['start'])}–{_fmt(x['end'])}] {x['text']}" for x in sents),
        "words": "\n".join(f"#{i} {_fmt(w['start'])}–{_fmt(w['end'])} {w['w']}" for i, w in wl),
        "caption_groups": "\n".join(f"{g['id']} [{_fmt(g['start'])}–{_fmt(g['end'])}] {g['text']}" for g in gl),
    })
    return v


def act_ctx(ctx: dict, window: tuple[float, float], groups: list[dict]) -> dict:
    gl = [g for g in groups if window[0] <= g["start"] < window[1]]
    return dict(ctx, window=window, caption_ids={g["id"] for g in gl}, caption_texts={g["id"]: g["text"] for g in gl})


def fit_heads(shots: list[dict], ctx: dict, margin: float = 6.0) -> list[dict]:
    """Deterministically nudge each character so its whole head stays in HEAD_TOP_MIN..HEAD_BOTTOM_MAX after the
    camera move: shift `y` first, then shrink `scale` (5% steps) if the head is taller than the band allows.
    Near-misses are arithmetic, not judgement: Haiku missed by 17 px three times in a row on lucknow-3min-v2 and
    the whole stage failed. Unknown characters/poses are left for validate_plan to report."""
    out = copy.deepcopy(shots)
    for s in out:
        cam = s.get("camera") or {}
        zooms = [float(cam.get("from", 1.0)), float(cam.get("to", 1.0))]
        zmin = max(min(zooms), 1e-6)
        members = []
        for c in s.get("characters", []):
            bc = ctx.get("characters", {}).get(c.get("id"))
            if bc is None:
                continue
            pose = c.get("pose") or "standing"
            if pose not in pose_names(bc):
                continue
            view = c.get("view")
            members.append((c, (ctx.get("heads") or {}).get(head_key(c["id"], pose, view))
                            or _head_bbox(bc, pose, view), pose_geometry(bc, pose, view)[1]))
        if not members:
            continue
        # Move the whole group together so characters keep their relation to each other and to the ground
        # (a lying Kavita stays at Mohit's feet; nudging her alone made her float at his waist on lucknow-3min-v2).
        refocused = False
        for _ in range(40):
            spans = [head_span(c, hb, cam, g) for c, hb, g in members]
            top, bot = min(t for t, _ in spans), max(b for _, b in spans)
            if top >= HEAD_TOP_MIN and bot <= HEAD_BOTTOM_MAX:
                break
            band = HEAD_BOTTOM_MAX - HEAD_TOP_MIN - 2 * margin
            if (bot - top) > band:
                # The span includes how far the zoom drags the heads; aim the push at the heads first (no travel),
                # then shrink the whole group if the heads themselves don't fit the band.
                if not refocused and cam and max(zooms) > 1.0:
                    still = [head_span(c, hb, None, g) for c, hb, g in members]
                    mid = (min(t for t, _ in still) + max(b for _, b in still)) / 2
                    cam["focus_y"] = round(min(1.0, max(0.0, mid / 1920)), 3)
                    refocused = True
                    continue
                for c, _, _ in members:
                    c["scale"] = round(max(0.4, c["scale"] * 0.95), 3)
                continue
            if top < HEAD_TOP_MIN:
                dy = (HEAD_TOP_MIN + margin - top) / zmin / 1920
            else:
                dy = -(bot - (HEAD_BOTTOM_MAX - margin)) / zmin / 1920
            for c, _, _ in members:
                c["y"] = round(c["y"] + dy, 4)
        for c, _, _ in members:
            c["y"] = round(min(2.2, max(0.3, c["y"])), 4)
        # Sideways: keep every head inside the frame. Shift a character alone (characters are spread across x on
        # purpose); if its head is wider than the frame allows at this zoom, shrink that character.
        lo_x, hi_x = HEAD_SIDE_MARGIN, 1080 - HEAD_SIDE_MARGIN
        for c, hb, g in members:
            for _ in range(20):
                left, right = head_span_x(c, hb, cam, g)
                if left >= lo_x and right <= hi_x:
                    break
                if right - left > hi_x - lo_x:
                    c["scale"] = round(max(0.4, c["scale"] * 0.95), 3)
                    continue
                zx = max(min(zooms), 1e-6)
                dx = (lo_x - left) / zx if left < lo_x else -(right - hi_x) / zx
                c["x"] = round(min(1.0, max(0.0, c["x"] + dx / 1080)), 4)
    return out


def check_act(data: dict, words: list[dict], window: tuple[float, float], actx: dict, outline: dict) -> list[dict]:
    """Snap, repair and validate one act's shots; raises ValueError listing every problem. Returns the shots."""
    a0, a1 = window
    shots = fit_heads(repair_shots(snap_shots_window(data["shots"], words, a0, a1)), actx)
    errs: list[str] = []
    try:
        validate_plan(dict(data, shots=shots), actx)
    except ValueError as e:
        errs.append(str(e))
    if shots and shots[0]["setting"] != outline["setting"]:
        errs.append(f"{shots[0]['id']}: the first shot must use the outline's setting {outline['setting']!r}, "
                    f"not {shots[0]['setting']!r}. Change its setting.")
    allowed = set(outline["characters"])
    for sh in shots:
        extra = sorted({c["id"] for c in sh["characters"]} - allowed)
        if extra:
            errs.append(f"{sh['id']}: {', '.join(extra)} is not in this act's outline; use only "
                        f"{', '.join(outline['characters'])}.")
    if errs:
        raise ValueError("\n".join(errs))
    return shots


def merge_acts(acts: list[dict]) -> tuple[list[dict], dict, list[dict]]:
    """acts: [{act, start, end, outline, shots (snapped), emphasis [{id, word}]}] -> (shots renumbered s1..sN,
    emphasis {caption id: word}, acts records with new shot ids). Contiguous by construction (each act's
    window is snapped to its edges)."""
    shots, emph, records, n = [], {}, [], 0
    for a in sorted(acts, key=lambda x: x["start"]):
        ids = []
        for sh in sorted(a["shots"], key=lambda x: x["start"]):
            n += 1
            sh = copy.deepcopy(sh)
            sh["id"] = f"s{n}"
            ids.append(sh["id"])
            shots.append(sh)
        for e in a["emphasis"]:
            if e["word"].strip():
                emph[e["id"]] = e["word"]
        records.append({"act": a["act"], "start": a["start"], "end": a["end"], "outline": a["outline"], "shots": ids})
    return shots, emph, records


def run_long(job: Job, cfg: dict, select: dict, wdata: dict, bible: dict, duration: float, ctx: dict) -> None:
    say = Console().print
    words, groups = wdata["words"], caption_groups(wdata["words"], cfg)
    windows = split_acts(wdata["sentences"], duration, cfg.get("plan_act_target", 30),
                         cfg.get("plan_act_min", 20), cfg.get("plan_act_max", 40))
    n_acts = len(windows)
    model = cfg.get("model_plan", cfg["model_default"])
    llm = LLM(cfg, job.llm_dir)
    stats: dict = {}

    t0 = time.time()
    ovars = outline_prompt_vars(select, wdata, bible, duration, windows)
    outline = llm.ask("s5_outline", ovars, schema=OUTLINE_SCHEMA, model=model, effort="medium", max_tokens=16000,
                      validate=lambda d: validate_outline(d, n_acts, ctx), retries=2)["acts"]
    stats["outline"] = time.time() - t0
    base = _prompt_vars(select, wdata, bible, duration, groups, cfg)

    def one(n: int) -> dict:
        window, ol = windows[n - 1], outline[n - 1]
        actx = act_ctx(ctx, window, groups)
        actx.pop("min_shots", None)
        actx.pop("max_shots", None)   # the per-act range comes from the act's length and shot_min/shot_max
        attempts = [0]

        def check(data: dict) -> None:
            attempts[0] += 1
            check_act(data, words, window, actx, ol)

        t = time.time()
        data = llm.ask("s5_plan_act", act_prompt_vars(base, n, n_acts, window, outline, wdata, groups, cfg),
                       schema=PLAN_SCHEMA, model=model, effort=cfg.get("plan_effort", "medium"), max_tokens=64000, validate=check, retries=2)
        stats[n] = (time.time() - t, attempts[0])
        return {"act": n, "start": window[0], "end": window[1], "outline": ol,
                "shots": check_act(data, words, window, actx, ol), "emphasis": data["emphasis"]}

    with ThreadPoolExecutor(max_workers=max(1, int(cfg.get("plan_workers", 6)))) as ex:
        acts = list(ex.map(one, range(1, n_acts + 1)))

    shots, emph, records = merge_acts(acts)
    # Sanity check of the merged plan. Per-act rules were enforced act by act, so here: the summed shot counts,
    # an act's last shot may be stretched by up to 0.5 s, and the variety rule is skipped (an act boundary can
    # repeat the previous act's last framing and the acts were planned in parallel).
    ranges = [shot_range(w1 - w0, ctx["shot_min"], ctx["shot_max"]) for w0, w1 in windows]
    validate_plan({"shots": shots, "emphasis": [{"id": k, "word": v} for k, v in emph.items()]},
                  dict(ctx, min_shots=sum(r[0] for r in ranges), max_shots=sum(r[1] for r in ranges),
                       shot_max=ctx["shot_max"] + 0.5, variety=False))
    captions = [{"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"],
                 "words": [w["w"] for w in g["words"]], "emphasis": emph.get(g["id"])} for g in groups]
    plan = {"fps": cfg.get("fps", 30), "duration": duration, "part_label": select.get("part_label", "PART 1"),
            "title": bible["story"]["title"], "shots": shots, "captions": captions, "acts": records}
    job.write_json("plan.json", plan)

    by_id = {s["id"]: s for s in shots}
    table = Table(title=f"plan: {n_acts} acts, {len(shots)} shots (outline {stats['outline']:.0f}s)")
    for col in ("act", "window", "setting", "shots (framing)", "call"):
        table.add_column(col)
    for r in records:
        sec, att = stats[r["act"]]
        table.add_row(str(r["act"]), f"{r['start']:.1f}–{r['end']:.1f}", r["outline"]["setting"],
                      " ".join(f"{i}:{by_id[i]['framing'][0]}" for i in r["shots"]), f"{sec:.0f}s x{att}")
    say(table)
    say(f"{len(shots)} shots; total {time.time() - t0:.0f}s")


# ---------------------------------------------------------------- series mode (script-first, plan v2)
TRANSITIONS_V2 = TRANSITIONS + ["match_cut", "whip_pan", "zoom_through", "cross_dissolve", "flash", "continuous"]
VIEWS = ["front", "three_quarter", "side", "back"]      # reelgen/views.py; a heading picks one (camera_angles)
HEADINGS = list(camera_angles.HEADINGS)
ACTION_KINDS = ["walk_to", "turn", "pose_to", "reach"]
HANDS = ["l", "r"]
SERIES_SHOT_MIN, SERIES_SHOT_MAX = 1.5, 6.0
LINE_SNAP_TOL = 0.3          # a shot start this close to a line start snaps onto it
MAX_CUTS_PER_SCENE = 2       # a style number: config `plan_max_cuts_per_scene` (a story or a look may raise it)
SERIES_ACTION_HELP = {
    "walk_to": "walk to ground point x,y over dur seconds starting at t (cross the frame, approach, back away); "
               "`mood` gives the walk an attitude: " + ", ".join(actmod.MOODS) + " (\"none\": a plain walk)",
    "turn": "at t, face a new `heading` in the place (look at something, turn away); code picks the drawing",
    "pose_to": "at t, change to another pose (kneel down, sit up, lie still)",
    "reach": "from t, `hand` (l or r) goes to `to` and stays for dur seconds, then goes back; `to` is a spot on the "
             "character's own body (" + ", ".join(rigmod.spot_names()) + ") or the id of a prop in this shot that nobody "
             "holds (tap the phone, press a button, touch the screen); only for a `jointed` character",
}


# Fields that don't apply are sent as "" / "none" / 0 rather than null: eight `anyOf [X, null]` unions made the
# structured-output grammar too large for the API (400 "compiled grammar is too large", 2026-11-18).
# normalize_series_shots turns them back into None, so everything downstream still sees None.
KEEP = "none"
# where the space opens round a shot's main subject (decision 0039): ahead of its gaze, or behind it (a sneak-up)
LOOKING_ROOM = ["ahead", "behind"]
# Every field the prompt lets be empty takes both words for "empty" ("none" and ""). On the subscription backend the
# model is not held to the schema while it writes: the CLI checks afterwards and has it write the whole plan again
# on one miss (teen-seeti-2: a prop's heading left "" cost a second 14k-token answer). normalize_series_shots cleans
# both to None.
BLANK = [KEEP, ""]

PLAN_SCHEMA_V2 = _obj({
    "shots": _arr(_obj({
        "id": _S, "start": _N, "end": _N, "scene": _S, "angle": _S, "setting": _S, "framing": _enum(FRAMINGS),
        "transition_in": _enum(TRANSITIONS_V2),
        "camera": _obj({"type": _enum(CAMERA_TYPES), "from": _N, "to": _N, "focus_x": _N, "focus_y": _N,
                        "shake": _N}),
        "characters": _arr(_obj({
            "id": _S, "pose": _enum(POSES), "view": _enum(VIEWS + BLANK), "x": _N, "y": _N, "scale": _N,
            "facing": _enum(["left", "right"] + BLANK), "heading": _enum(HEADINGS + BLANK),
            "acting": _arr(_obj({"t": _N, "do": _enum(ACTIONS), "dur": _N,
                                 "speed": _enum(SPEEDS + [AUTO]), "size": _enum(SIZES + [AUTO])})),
            "actions": _arr(_obj({
                "kind": _enum(ACTION_KINDS), "t": _N, "dur": _N, "x": _N, "y": _N,
                "view": _enum(VIEWS + BLANK), "facing": _enum(["left", "right"] + BLANK),
                "heading": _enum(HEADINGS + BLANK), "pose": _S,
                "hand": _enum(HANDS + BLANK), "to": _S,
                "speed": _enum(SPEEDS + [AUTO] + BLANK), "mood": _enum(MOODS + BLANK),
            })),
            "speaking": _arr(_obj({"start": _N, "end": _N})),
            "fidgets": {"type": "boolean"},
        # code sets view and facing from the heading, and fidgets are on unless switched off (decision 0042)
        }, optional=("view", "facing", "fidgets"))),
        "props": _arr(_obj({
            "id": _S, "x": _N, "y": _N, "scale": _N, "held_by": _S, "hand": _enum(HANDS + BLANK), "aim": _S,
            "enter_t": _N, "motion": _S, "heading": _enum(HEADINGS + BLANK),
        })),
        "fx": _arr(_enum(FX)),
        "transition_out": _enum(TRANSITIONS),
        "beat": _S,
        "looking_room": _enum(LOOKING_ROOM),
        # how high the camera stands (decision 0041): eye level, low (looking up) or high (looking down)
        "camera_height": _enum(list(camera_height.HEIGHTS)),
        "fidgets": {"type": "boolean"},
        "about": _S,         # the prop the shot is about, when it is not a person (rule storyboard.prop-subjects)
    # transition_out is dead in series plans (every shot has a transition_in; kit.js legacyTransitions)
    }, optional=("transition_out", "fidgets"))),
    "emphasis": _arr(_obj({"id": _S, "word": _S})),
})
# a retry that asks for some shots only gets them back in the same shape
FIX_SCHEMA = _obj({"shots": PLAN_SCHEMA_V2["properties"]["shots"]})


# The fields the prompt lets the planner leave empty, and the empty values it names for them (s5_plan_script.md:
# "a number as 0, a choice as "none", free text as ""; "none" and "" both mean empty"). The schema must take every
# one of them (tests/test_plan_repairs.py, scripts/replay_plans.py).
EMPTY_ALLOWED = {
    "characters": {"heading": BLANK, "view": BLANK, "facing": BLANK},
    "actions": {"dur": [0], "x": [0], "y": [0], "view": BLANK, "facing": BLANK, "heading": BLANK, "hand": BLANK,
                "speed": BLANK, "mood": BLANK, "pose": BLANK, "to": BLANK},
    "props": {"held_by": BLANK, "hand": BLANK, "aim": BLANK, "motion": BLANK, "heading": BLANK},
    "emphasis": {"word": [""]},
}


def empty_value_problems(schema: dict = None) -> list[tuple[str, object, str]]:
    """(field, empty value, problem) for each empty value the prompt names that `schema` refuses."""
    schema = schema or PLAN_SCHEMA_V2
    shot = schema["properties"]["shots"]["items"]["properties"]
    objs = {"characters": shot["characters"]["items"],
            "actions": shot["characters"]["items"]["properties"]["actions"]["items"],
            "props": shot["props"]["items"], "emphasis": schema["properties"]["emphasis"]["items"]}
    out = []
    for obj, fields in EMPTY_ALLOWED.items():
        for k, vals in fields.items():
            sub = objs[obj]["properties"].get(k)
            for v in vals:
                for _, why in (schema_problems(v, sub) if sub else [("", "no such field")]):
                    out.append((f"{obj}.{k}", v, why))
    return out


def schema_problems(value, schema: dict, path: str = "") -> list[tuple[str, str]]:
    """(path, problem) for every place `value` breaks `schema`, for the subset of JSON Schema the plan schemas use
    (type, enum, required, additionalProperties false, properties, items). On the subscription backend the CLI checks
    the answer only after it is written and has the model write all of it again on any miss, so tests and
    scripts/replay_plans.py use this to find the fields a model fills in ways the schema refuses."""
    out: list[tuple[str, str]] = []
    t = schema.get("type")
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [(path, f"not a number: {value!r}")]
    elif t in kinds and not isinstance(value, kinds[t]):
        return [(path, f"not a {t}: {str(value)[:40]!r}")]
    if "enum" in schema and value not in schema["enum"]:
        out.append((path, f"not one of the allowed values: {value!r}"))
    if t == "object":
        props = schema.get("properties") or {}
        for k in schema.get("required") or []:
            if k not in value:
                out.append((f"{path}/{k}", "missing"))
        for k, v in value.items():
            if k in props:
                out += schema_problems(v, props[k], f"{path}/{k}")
            elif schema.get("additionalProperties") is False:
                out.append((f"{path}/{k}", "not allowed"))
    elif t == "array" and "items" in schema:
        for i, v in enumerate(value):
            out += schema_problems(v, schema["items"], f"{path}/{i}")
    return out


def mid_line_points(lines: list[dict], words: list[dict], min_line: float = 3.0, edge: float = 1.0) -> list[float]:
    """Word starts inside a long line (>= min_line s, at least `edge` s from its ends): where a long line may be
    split into two shots ("a long line may get two" in the prompt)."""
    pts = []
    for ln in lines:
        a, b = float(ln["start"]), float(ln["end"])
        if b - a >= min_line:
            pts += [round(float(w["start"]), 3) for w in words if a + edge <= float(w["start"]) <= b - edge]
    return sorted(set(pts))


def snap_to_lines(shots: list[dict], line_starts: list[float], duration: float,
                  tol: float = LINE_SNAP_TOL, splits: list[float] | None = None) -> list[dict]:
    """Sort the shots; the first starts at 0, the last ends at `duration`, and every interior boundary snaps to
    the nearest line start within `tol` seconds, else to the nearest word start inside a long line (`splits`) within
    0.6 s (else stays where it was, for validation to report)."""
    out = sorted(copy.deepcopy(shots), key=lambda s: s["start"])
    if not out:
        return out
    bounds = [0.0]
    for s in out[1:]:
        b = float(s["start"])
        near = min(line_starts, key=lambda c: abs(c - b)) if line_starts else b
        if abs(near - b) > tol and splits:
            mid = min(splits, key=lambda c: abs(c - b))
            near = mid if abs(mid - b) <= 0.6 else near
            bounds.append(near if abs(near - b) <= max(tol, 0.6) else b)
            continue
        bounds.append(near if abs(near - b) <= tol else b)
    bounds.append(float(duration))
    for i, s in enumerate(out):
        s["start"], s["end"] = round(bounds[i], 3), round(bounds[i + 1], 3)
    return out


def _absolute_times(shot: dict, tol: float = 0.3) -> None:
    """Models sometimes give in-shot times relative to the shot (t=0.8 in a shot at 14.0–17.4). A time clearly
    before the shot that lands inside it once the shot start is added was meant that way: shift it."""
    a, b = float(shot["start"]), float(shot["end"])

    def fix(t):
        if isinstance(t, (int, float)) and t < a - tol and a + t <= b:
            return round(a + t, 3)
        return t

    for c in shot.get("characters", []):
        for ac in c.get("actions", []):
            ac["t"] = fix(ac.get("t"))
        for ac in c.get("acting", []):
            ac["t"] = fix(ac.get("t"))
        for sp in c.get("speaking", []):
            if sp.get("start", a) < a - tol and sp.get("end", a) < a - tol and a + sp["end"] <= b + tol:
                sp["start"], sp["end"] = round(a + sp["start"], 3), round(min(b, a + sp["end"]), 3)
    for p in shot.get("props", []):
        p["enter_t"] = fix(p.get("enter_t"))


def repair_part_about(shots: list[dict], log: list | None = None) -> None:
    """An `about` of the form "<id>:<part>" (a close insert on a part of a character) stays when the character is in
    the shot and the part is feet, hands or eyes; else it is dropped, with a note."""
    for s in shots:
        a = s.get("about")
        if not isinstance(a, str) or ":" not in a:
            continue
        if staging.part_about(s) is None:
            s.pop("about")
            cid = a.partition(":")[0].strip()
            why = ("not one of feet, hands, eyes" if staging.parse_part_about(a) is None
                   else f"{cid} is not in the shot")
            _note(log, "about", s, f"about {a!r} dropped: {why}")


def normalize_series_shots(shots: list[dict]) -> list[dict]:
    """Null the fields that don't apply: a prop that isn't held has no hand; an action keeps only the fields
    its kind uses."""
    out = copy.deepcopy(shots)
    keep = {"walk_to": {"x", "y", "dur", "mood"}, "turn": {"view", "facing", "heading"}, "pose_to": {"pose"},
            "reach": {"dur", "hand", "to", "speed"}}
    blank = (None, "", KEEP)
    for s in out:
        _absolute_times(s)
        if "looking_room" in s and s["looking_room"] not in LOOKING_ROOM:
            s["looking_room"] = "ahead"
        if "about" in s and s["about"] in (None, "", KEEP):
            s.pop("about")
        # idle characters fidget unless the shot (or a character) says otherwise (decision 0042, reelgen/fidgets.py)
        if not isinstance(s.get("fidgets"), bool):
            s["fidgets"] = True
        cast = {c.get("id") for c in s.get("characters", [])}
        for p in s.get("props", []):
            if p.get("held_by") in blank:
                p["held_by"] = None
                p["hand"] = None
            elif p.get("hand") in blank:
                p["hand"] = None
            # a held light aimed at someone in the shot; anything else can't be aimed
            if not p.get("held_by") or p.get("aim") in blank or p.get("aim") not in cast or p["aim"] == p["held_by"]:
                p["aim"] = None
            # where a free-standing prop faces in the place (decision 0034); a held one turns with its holder
            if p.get("held_by") or p.get("heading") in blank:
                p["heading"] = None
        for c in s.get("characters", []):
            if not isinstance(c.get("fidgets"), bool):
                c["fidgets"] = True
            if c.get("heading") in blank:
                c["heading"] = None
            # view and facing are optional (code sets them from the heading); every later step reads both
            if c.get("view") in blank:
                c["view"] = "front"
            if c.get("facing") not in ("left", "right"):
                c["facing"] = "right"
            for ac in c.get("actions", []):
                for k in ("dur", "x", "y", "view", "facing", "heading", "pose", "hand", "to", "speed", "mood"):
                    if k not in ac and k in ("speed", "mood"):
                        continue                      # older plans have no acting choices
                    if k not in keep.get(ac.get("kind"), set()) or ac.get(k) in blank:
                        ac[k] = None
    return out


def _body_bbox(bc: dict | None, pose: str, view: str | None) -> list[float]:
    """The drawing's visible box [x, y, w, h] in its viewBox (the design kit's rig.bbox), else a rough guess."""
    e = view_entry(bc, view) if pose == "standing" else pose_entry(bc, pose)
    for rig in ((e or {}).get("rig"), (bc or {}).get("rig") if pose == "standing" else None):
        bb = (rig or {}).get("bbox")
        if isinstance(bb, (list, tuple)) and len(bb) == 4:
            return [float(v) for v in bb]
    (vw, vh), _ = pose_geometry(bc, pose, view)
    return [vw * 0.3, vh * 0.1, vw * 0.4, vh * 0.88]


def staging_geo(ctx: dict):
    """geo(cid, pose, view) for reelgen.staging: ground point, measured head box and body box per drawing."""
    cache: dict = {}

    def geo(cid: str, pose: str, view: str) -> dict:
        key = (cid, pose, view)
        if key not in cache:
            bc = ctx.get("characters", {}).get(cid)
            p = pose if pose in pose_names(bc) else "standing"      # unknown poses are reported by validation
            v = view if view in view_names(bc) else "front"
            cache[key] = {"ground": pose_geometry(bc, p, v)[1],
                          "head": list((ctx.get("heads") or {}).get(head_key(cid, p, v)) or _head_bbox(bc, p, v)),
                          "body": _body_bbox(bc, p, v)}
            parts = (ctx.get("parts") or {}).get(head_key(cid, p, v))
            if parts:                                   # the boxes a part insert aims at (staging.part_boxes)
                cache[key]["parts"] = parts
        return cache[key]

    def height_drawing(cid: str, pose: str, view: str, height: str) -> dict | None:
        """A character's own drawing from below or above (decision 0041), measured when it was drawn; None when it
        has none (staging then tilts the eye-level figure)."""
        bc = ctx.get("characters", {}).get(cid)
        e = camera_height.char_entry(bc, view, height) if pose == "standing" else None
        rig = (e or {}).get("rig") or {}
        if not rig.get("head_bbox") or not rig.get("bbox"):
            return None
        gr = e.get("ground") or [300, 880]
        return {"ground": (float(gr[0]), float(gr[1])), "head": list(rig["head_bbox"]), "body": list(rig["bbox"])}

    if ctx.get("height_views_on"):
        geo.height_drawing = height_drawing
    from reelgen import faces
    return faces.wrap(geo, ctx.get("faces"))       # the measured face of each drawing, when there is one


def max_cuts(ctx: dict | None) -> int:
    """How many hard cuts a scene may have inside it (config `plan_max_cuts_per_scene`, default 2)."""
    return int((ctx or {}).get("max_cuts", MAX_CUTS_PER_SCENE))


def continuous_to_cut(shots: list[dict]) -> list[dict]:
    """A `continuous` shot must keep its setting, angle, camera height and cast; one that changes any of them is really
    a new set-up, so it becomes a plain `cut` (deterministic; the planner kept repeating this mistake instead of fixing
    it)."""
    for prev, s in zip(shots, shots[1:]):
        if s.get("transition_in") != "continuous":
            continue
        same = (s.get("setting") == prev.get("setting") and s.get("angle") == prev.get("angle")
                and camera_height.height_of(s) == camera_height.height_of(prev)
                and {c["id"] for c in s.get("characters", [])} == {c["id"] for c in prev.get("characters", [])})
        if not same:
            s["transition_in"] = "cut"
            s["auto_cut"] = True
    return shots


def merge_short_shots(shots: list[dict], smin: float) -> list[dict]:
    """A shot shorter than `smin` after snapping (a 4-word line given its own shot, common in ~40 s parts) is folded
    into the next shot of the same scene (else the previous one): the neighbour takes over its time, its transition
    in, and the speaking ranges of characters who appear in both. Deterministic, so the planner isn't asked again."""
    out = copy.deepcopy(shots)
    i = 0
    while i < len(out):
        s = out[i]
        if s["end"] - s["start"] >= smin - 0.001:
            i += 1
            continue
        nxt = out[i + 1] if i + 1 < len(out) and out[i + 1].get("scene") == s.get("scene") else None
        prv = out[i - 1] if i > 0 and out[i - 1].get("scene") == s.get("scene") else None
        host = nxt or prv
        if host is None:                  # alone in its scene: leave it for validation to report
            i += 1
            continue
        if s.get("touches") or host.get("touches"):       # touches count from the shot's start: keep each on its moment
            if host is nxt:
                _retime_touches(host, host["start"] - s["start"])
                host["touches"] = [*(s.get("touches") or []), *(host.get("touches") or [])]
            else:
                _retime_touches(s, s["start"] - host["start"])
                host["touches"] = [*(host.get("touches") or []), *(s.get("touches") or [])]
        if host is nxt:
            host["start"], host["transition_in"] = s["start"], s.get("transition_in", host.get("transition_in"))
        else:
            host["end"] = s["end"]
        # the answer's shot it took over (a retry asked about the host must be shown this one too: its transition
        # is the host's now)
        host["merged_from"] = list(dict.fromkeys([*host.get("merged_from", []), s.get("id"), *s.get("merged_from", [])]))
        mine = {c["id"]: c for c in s.get("characters", [])}
        for c in host.get("characters", []):
            extra = (mine.get(c["id"]) or {}).get("speaking") or []
            c["speaking"] = sorted(extra + c.get("speaking", []), key=lambda r: r["start"])
        del out[i]
        i = max(0, i - 1)
    return out


def face_first(shots: list[dict], horizon: float = 20.0, wide_max: float = 2.0) -> list[dict]:
    """Early on, viewers need a face: a wide shot longer than `wide_max` s that starts before `horizon` becomes a
    medium (staging then aims the camera at the characters)."""
    out = copy.deepcopy(shots)
    for s in out:
        if s["start"] < horizon and s.get("framing") == "wide" and s["end"] - s["start"] > wide_max + 1e-6:
            s["framing"] = "medium"
    return out


# ---------------------------------------------------------------- repairs (fix in code instead of asking again)
# 50 of 62 first answers failed the plan's own checks, and each retry rewrote the whole plan (37 % of all planning
# time) to fix a handful of fields. Where the fix is clear and keeps the planner's choice, code makes it; every
# change is logged ({"kind", "shot", "what"}) and kept with the plan as `repairs`. What needs a creative decision
# is left to a retry.
_note = actmod._note
FRAMING_STEP = {"close_up": "medium", "medium": "wide"}


def _first_of_scenes(shots: list[dict]) -> set[int]:
    """Indices of the shots that open a scene (the first of each run of one scene id)."""
    return {i for i, s in enumerate(shots) if i == 0 or shots[i - 1].get("scene") != s.get("scene")}


def repair_emphasis(data: dict, ctx: dict, log: list | None = None) -> None:
    """Emphasis: drop entries for unknown caption groups, empty a word the group doesn't have, keep the first 40 %."""
    ids, texts = ctx.get("caption_ids") or set(), ctx.get("caption_texts") or {}
    out = []
    for e in data.get("emphasis") or []:
        if ids and e.get("id") not in ids:
            _note(log, "emphasis", None, f"dropped {e.get('id')!r}: not a caption group")
            continue
        w = _norm(e.get("word") or "")
        if w and texts.get(e["id"]) and w not in [_norm(t) for t in texts[e["id"]].split()]:
            _note(log, "emphasis", None, f"{e['id']}: {e.get('word')!r} is not in the group; left unemphasised")
            e = dict(e, word="")
        out.append(e)
    cap = int(0.4 * len(ids)) if ids else None
    if cap is not None:
        kept, n = [], 0
        for e in out:
            if (e.get("word") or "").strip():
                n += 1
                if n > cap:
                    _note(log, "emphasis", None, f"{e['id']}: over the 40 % cap; left unemphasised")
                    e = dict(e, word="")
            kept.append(e)
        out = kept
    data["emphasis"] = out


def repair_answer(data: dict, ctx: dict, log: list | None = None) -> dict:
    """The answer-level repairs, before the shots are prepared: emphasis, each scene's first shot on the scene's first
    line, numbers into their ranges, held props whose holder is not there. Returns a repaired copy."""
    d = copy.deepcopy(data)
    repair_emphasis(d, ctx, log)
    shots = sorted(d.get("shots") or [], key=lambda s: float(s.get("start", 0)))
    first_start = {sc["id"]: float(sc["first_start"]) for sc in ctx.get("scenes") or []}
    seen = set()
    for i, s in enumerate(shots):
        sc = s.get("scene")
        if sc in seen or sc not in first_start:
            continue
        seen.add(sc)
        if i == 0:
            continue                      # the first shot starts at 0 anyway (snap_to_lines)
        want, a = first_start[sc], float(s.get("start", 0))
        lo = float(shots[i - 1]["start"]) if i > 0 else -1.0
        hi = float(shots[i + 1]["start"]) if i + 1 < len(shots) else float(ctx.get("duration", 1e9))
        if abs(a - want) > 0.05 and lo < want < hi:
            _retime_touches(s, a - want)
            s["start"] = want
            _note(log, "scene_start", s, f"start {a:g} -> {want:g} s, the first line of scene {sc}")
    for s in shots:
        cast = {c.get("id") for c in s.get("characters") or []}
        for c in s.get("characters") or []:
            for k, lo, hi in (("x", 0.0, 1.0), ("y", 0.3, 2.2), ("scale", 0.4, 3.0)):
                _clamp_field(c, k, lo, hi, log, s, c.get("id"))
            for ac in c.get("actions") or []:
                if ac.get("kind") == "walk_to" and ac.get("dur"):
                    _clamp_field(ac, "x", 0.0, 1.0, log, s, f"{c.get('id')} walk")
                    _clamp_field(ac, "y", 0.3, 2.2, log, s, f"{c.get('id')} walk")
        props = []
        for p in s.get("props") or []:
            _clamp_field(p, "scale", 0.2, 3.0, log, s, f"prop {p.get('id')}")
            holder = p.get("held_by")
            if holder not in (None, "", KEEP) and holder not in cast:
                x, y = p.get("x"), p.get("y")
                if isinstance(x, (int, float)) and isinstance(y, (int, float)) and 0 <= x <= 1 and 0.2 <= y <= 1:
                    p.update(held_by="", hand=KEEP)
                    _note(log, "held_prop", s, f"prop {p.get('id')}: {holder} is not in the shot; it stands free")
                else:
                    _note(log, "held_prop", s, f"prop {p.get('id')}: {holder} is not in the shot; dropped")
                    continue
            elif holder not in (None, "", KEEP) and p.get("hand") not in HANDS:
                used = {q.get("hand") for q in s.get("props") or [] if q is not p and q.get("held_by") == holder}
                p["hand"] = "l" if "r" in used else "r"
                _note(log, "held_prop", s, f"prop {p.get('id')}: held by {holder} in hand {p['hand']}")
            for k in ("x", "y"):
                _clamp_field(p, k, 0.0, 1.0, log, s, f"prop {p.get('id')}")
            props.append(p)
        if "props" in s:
            s["props"] = props
    d["shots"] = shots
    return d


def _clamp_field(obj: dict, k: str, lo: float, hi: float, log, shot, who) -> None:
    v = obj.get(k)
    if isinstance(v, (int, float)) and not lo <= v <= hi:
        obj[k] = _clamp(float(v), lo, hi)
        _note(log, "range", shot, f"{who} {k} {v:g} -> {obj[k]:g}")


def _bound_points(ctx: dict) -> list[float]:
    return sorted(set(ctx.get("line_starts") or []) | set(ctx.get("split_points") or []))


def repair_line_starts(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """A shot start that snapping left between lines moves to the nearest line start (or a split point of a long line),
    when that keeps the shot order. Ends follow the next start."""
    pts = _bound_points(ctx)
    if not pts:
        return shots
    for i in range(1, len(shots)):
        a = float(shots[i]["start"])
        if any(abs(a - t) < 0.01 for t in pts):
            continue
        lo = float(shots[i - 1]["start"])
        hi = float(shots[i + 1]["start"]) if i + 1 < len(shots) else float(ctx["duration"])
        near = [t for t in pts if lo < t < hi]
        if not near:
            continue
        t = min(near, key=lambda c: abs(c - a))
        _retime_touches(shots[i], a - round(t, 3))
        shots[i]["start"] = round(t, 3)
        shots[i - 1]["end"] = round(t, 3)
        _note(log, "line_boundary", shots[i], f"start {a:g} -> {t:g} s (nearest line start)")
    return shots


def spoken_end(ctx: dict) -> float | None:
    """When the last line ends: the silent tail after it (an end card, the outro) has nothing to cut on, so a shot's
    length is counted only up to here (plus slack)."""
    ends = [float(ln["end"]) for ln in ctx.get("lines") or [] if ln.get("end") is not None]
    return max(ends) if ends else None


def counted_length(a: float, b: float, ctx: dict) -> float:
    """A shot's length as the length check counts it: its whole length, except that the silent tail after the last
    line (an end card, the outro) is left out when the shot has no place left to cut (a fast reel's last shot: nothing
    is said there, so there is no word to cut on). A shot that can still be cut is counted whole, so it is split."""
    last = spoken_end(ctx)
    if last is None or b <= last:
        return b - a
    smin = float(ctx.get("shot_min", SHOT_MIN))
    if any(a + smin <= t <= b - smin for t in _bound_points(ctx)):
        return b - a
    return min(b, last) - a


def _too_long(s: dict, ctx: dict) -> bool:
    smax = float(ctx.get("shot_max", SHOT_MAX))
    slack = 0.5 if float(s["end"]) >= float(ctx["duration"]) - 0.001 else 0.3
    return float(s["end"]) - float(s["start"]) > smax + slack


def _spans(s: dict, p: float) -> bool:
    """Does a walk or a reach of the shot run across time p? (An acting move may: inside a continuous group it plays
    on across the boundary, as moves near any shot's end already do.)"""
    for c in s.get("characters") or []:
        for a in c.get("actions") or []:
            t = a.get("t")
            if isinstance(t, (int, float)) and t < p < t + float(a.get("dur") or 0) + 0.05:
                return True
    return False


def _split_at(s: dict, p: float, new_id: str) -> tuple[dict, dict]:
    """Two continuous halves of a shot at p: moves go to the half they start in, the second half starts where the
    first left each character (walks, turns, pose changes), the camera move is shared out."""
    a, b = float(s["start"]), float(s["end"])
    one, two = copy.deepcopy(s), copy.deepcopy(s)
    one["end"], two["start"] = round(p, 3), round(p, 3)
    two.update(id=new_id, transition_in="continuous", split_from=s.get("id"))
    two.pop("transition_out", None)
    cam = s.get("camera") or {}
    if isinstance(cam.get("from"), (int, float)) and isinstance(cam.get("to"), (int, float)):
        mid = round(cam["from"] + (cam["to"] - cam["from"]) * (p - a) / max(b - a, 1e-6), 3)
        one["camera"]["to"], two["camera"]["from"] = mid, mid
    for c1, c2 in zip(one.get("characters") or [], two.get("characters") or []):
        c1["acting"] = [m for m in c1.get("acting") or [] if float(m.get("t", a)) < p]
        c2["acting"] = [m for m in c2.get("acting") or [] if float(m.get("t", a)) >= p]
        c1["actions"] = [m for m in c1.get("actions") or [] if float(m.get("t", a)) < p]
        c2["actions"] = [m for m in c2.get("actions") or [] if float(m.get("t", a)) >= p]
        for m in sorted(c1["actions"], key=lambda m: float(m.get("t", a))):
            k = m.get("kind")
            if k == "walk_to" and m.get("x") is not None:
                c2["x"], c2["y"] = m["x"], m.get("y", c2.get("y"))
            elif k == "turn":
                for f in ("heading", "view", "facing"):
                    if m.get(f) not in (None, "", KEEP):
                        c2[f] = m[f]
            elif k == "pose_to" and m.get("pose"):
                c2["pose"] = m["pose"]
        for c, lo, hi in ((c1, a, p), (c2, p, b)):
            c["speaking"] = [{"start": round(max(lo, sp["start"]), 3), "end": round(min(hi, sp["end"]), 3)}
                             for sp in c.get("speaking") or [] if min(hi, sp["end"]) - max(lo, sp["start"]) >= 0.05]
    one["props"] = [q for q in one.get("props") or [] if float(q.get("enter_t", a)) < p]
    if s.get("touches"):                      # a touch stays with the half its time falls in (t counts from that half's start)
        cut = p - a
        one["touches"] = [t for t in one["touches"] if not isinstance(t.get("t"), (int, float)) or t["t"] < cut]
        two["touches"] = [dict(t, t=round(max(0.0, t["t"] - cut), 3)) if isinstance(t.get("t"), (int, float)) else t
                          for t in two["touches"] if not isinstance(t.get("t"), (int, float)) or t["t"] >= cut]
        for h in (one, two):
            if not h["touches"]:
                h.pop("touches")
    return one, two


SETTLED_CAMERA = {"crash_zoom": "drift", "whip_pan": "drift"}   # after its one moment, the move's rest
SETTLED_CREEP = 0.02         # a held crash zoom creeps in this much (a drift with less range plays the kit's default)


def _settle_camera(one: dict, two: dict, cam: dict) -> None:
    """The halves of a split crash zoom or whip pan (`cam`: the shot's camera). The move happens at the shot's start
    (kit.js crashSeq, whipIn): a crash zoom punches to its full zoom in the first half and the second holds it with a
    slow creep (a `static` camera would become a drift from 1.0, repair_shots); a whip's second half drifts on as the
    whip's rest does (the zoom shared out by _split_at)."""
    typ = cam.get("type")
    if typ == "crash_zoom" and isinstance(cam.get("to"), (int, float)):
        z = float(cam["to"])
        one["camera"]["to"] = z
        two["camera"]["from"], two["camera"]["to"] = z, round(min(ZOOM_MAX, z + SETTLED_CREEP), 3)
        if two["camera"]["to"] - z < 0.01:           # at the top of the range: creep out of it instead
            two["camera"]["from"] = round(z - SETTLED_CREEP, 3)
    two["camera"]["type"] = SETTLED_CAMERA[typ]


def split_long_shots(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """A shot longer than shot_max is split as `continuous` at a line start (or a long line's split point) near its
    middle where nothing is in motion. An orbit (it circles over the whole shot) leaves it for the planner. A crash
    zoom or a whip pan is one moment at the shot's start: the second half keeps its rest (`_settle_camera`). A held
    prop stays in the hand (the planner's own continuous shots repeat a held prop the same way: 55 times in work/ on
    2026-11-28)."""
    smin = float(ctx.get("shot_min", SHOT_MIN))
    pts = _bound_points(ctx)
    ids = {s.get("id") for s in shots}
    out: list[dict] = []
    queue = list(shots)
    while queue:
        s = queue.pop(0)
        a, b = float(s["start"]), float(s["end"])
        typ = (s.get("camera") or {}).get("type")
        if not _too_long(s, ctx) or typ in orbit.TYPES:
            out.append(s)
            continue
        cands = sorted((t for t in pts if a + smin <= t <= b - smin and not _spans(s, t)),
                       key=lambda t: abs(t - (a + b) / 2))
        if not cands:
            out.append(s)
            continue
        n = 2
        while f"{s.get('id')}_{n}" in ids:
            n += 1
        new_id = f"{s.get('id')}_{n}"
        ids.add(new_id)
        one, two = _split_at(s, cands[0], new_id)
        what = ""
        if typ in SETTLED_CAMERA:
            _settle_camera(one, two, s.get("camera") or {})
            what = f"; the {typ.replace('_', ' ')} stays in {s.get('id')}, {new_id} {SETTLED_CAMERA[typ]}"
        _note(log, "shot_length", s, f"{b - a:.2f} s split at {cands[0]:g} s into {s.get('id')} and {new_id} "
                                     f"(continuous){what}")
        queue[0:0] = [one, two]               # both halves are checked again: an 8 s shot may need two cuts
    return out


# ---------------------------------------------------------------- the opening's pace (rule storyboard.opening-pace)
# A look or a story may ask for a fast opening: for its first `opening_seconds` s no picture stays up longer than
# `opening_picture_max` s (rulebook numbers; opening_seconds 0 = no opening rule). A **picture** is a run of shots
# joined by `continuous` transitions (code already turns a continuous shot that changes place, angle, camera height or
# cast into a cut, so a run is one place, angle and cast); a continuous whip pan or crash zoom starts a new one. Only
# the time inside the opening counts: a picture that starts at 18 s of a 20 s opening has 2 s in it. A picture may run
# OPENING_SLACK past the limit, because shots start on line starts and the split points of long lines, so the limit
# can only be met to about a word. The planner is told the numbers (the rule's text), the plan is checked after the
# code repairs, the pictures still too long are asked again once (alone), and what is still too long is cut in code
# (split_opening_pictures).
OPENING_RULE = "storyboard.opening-pace"
OPENING_PICTURE_MAX = 3.0
OPENING_SLACK = 0.3
SNAP_MOVES = ("whip_pan", "crash_zoom")     # a continuous shot with one of these moves shows a new picture
OTHER_FRAMING = {"close_up": "medium", "medium": "close_up", "wide": "medium"}
_OPENING_CAMERA = {"close_up": ("push_in", "gentle"), "medium": ("push_in", "normal")}


def opening_limits(ctx: dict | None) -> tuple[float, float] | None:
    """(opening seconds, longest picture) when the story has an opening rule and the rule is published, else None."""
    c = ctx or {}
    secs, most = float(c.get("opening_seconds") or 0.0), float(c.get("opening_picture_max") or 0.0)
    if not c.get("opening_on") or secs <= 0 or most <= 0:
        return None
    return secs, most


def in_opening(s: dict, ctx: dict | None) -> bool:
    lim = opening_limits(ctx)
    return lim is not None and float(s.get("start", 0)) < lim[0] - 1e-6


def counts_as_cut(s: dict, ctx: dict | None) -> bool:
    """Whether a shot's cut counts toward its scene's limit: not one code made (auto_cut), not one inside the opening
    while the story has an opening rule (the rule asks for those cuts; its text says they don't count)."""
    return s.get("transition_in") == "cut" and not s.get("auto_cut") and not in_opening(s, ctx)


def pictures(shots: list[dict]) -> list[dict]:
    """The plan's pictures in order: {"ids", "start", "end"} (see the comment above)."""
    out: list[dict] = []
    for s in shots:
        same = (out and s.get("transition_in") == "continuous"
                and (s.get("camera") or {}).get("type") not in SNAP_MOVES)
        if same:
            out[-1]["ids"].append(s.get("id"))
            out[-1]["end"] = float(s["end"])
        else:
            out.append({"ids": [s.get("id")], "start": float(s["start"]), "end": float(s["end"])})
    return out


def opening_pictures(shots: list[dict], ctx: dict) -> list[dict]:
    """The pictures that start inside the opening, each with `seconds`: how long it stays up inside the opening, and
    `over`: whether that is longer than the limit (plus the slack). [] when there is no opening rule."""
    lim = opening_limits(ctx)
    if lim is None:
        return []
    secs, most = lim
    out = []
    for p in pictures(shots):
        if p["start"] >= secs - 1e-6:
            break
        p["seconds"] = round(min(p["end"], secs) - p["start"], 2)
        p["over"] = p["seconds"] > most + OPENING_SLACK + 1e-6
        out.append(p)
    return out


def opening_problems(shots: list[dict], ctx: dict, shape: str = "full") -> list[str]:
    """One line per picture of the opening that stays up too long, for a targeted retry. Each line starts with the
    picture's first shot id (fix_targets reads it); `shape` "slim" words the fix in the short answer's fields."""
    lim = opening_limits(ctx)
    if lim is None:
        return []
    secs, most = lim
    how = ("`cut`: true, and start a shot inside a long line with `word`" if shape == "slim"
           else "`transition_in` cut, and start a shot at a word inside a long line")
    out = []
    for p in opening_pictures(shots, ctx):
        if not p["over"]:
            continue
        n = max(2, math.ceil(p["seconds"] / most - 1e-6))
        out.append(f"{p['ids'][0]}: {' + '.join(p['ids'])} show{'s' if len(p['ids']) == 1 else ''} the same "
                   f"picture for {p['seconds']:.1f} s ({p['start']:.1f}-{p['start'] + p['seconds']:.1f} s); the opening "
                   f"(its first {secs:g} s) changes picture at least every {most:g} s: give it {n} or more shots, each "
                   f"a new angle, framing or subject ({how}).")
    return out


def _opening_camera(s: dict, framing: str) -> None:
    typ, strength = _OPENING_CAMERA.get(framing, ("push_in", "normal"))
    fr, to = ZOOM_PRESETS[typ][strength]
    s["camera"] = dict(s.get("camera") or {}, type=typ, **{"from": fr, "to": to})


def _reframe(s: dict, prev: dict) -> str:
    """Make shot `s` a code-made cut from `prev` to another framing of the same subject; returns what it did."""
    was = s.get("framing")
    s["transition_in"], s["auto_cut"], s["opening_cut"] = "cut", True, True
    if s.get("framing") == prev.get("framing"):
        s["framing"] = OTHER_FRAMING.get(prev.get("framing"), "close_up")
        _opening_camera(s, s["framing"])
    if was != s["framing"]:
        return f"framing {was} -> {s['framing']}"
    return f"already a {s['framing']} after a {prev.get('framing')}"


def split_opening_pictures(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """The code's fallback for the opening (after the planner's retry): a picture that stays up longer than the limit
    is cut, as late as the limit allows and never into a piece shorter than shot_min. Where two shots of the picture
    meet, the later one becomes a cut; inside one shot it is split at a line start (or a long line's split point) where
    nothing is in motion, as split_long_shots does. Either way the new piece is a real change of picture: a `cut` to
    another framing of the same subject (close_up <-> medium, wide -> medium), marked `auto_cut` and `opening_cut`, so
    it does not count toward the scene's cut limit. A picture with no such point is left as it is (and noted)."""
    if opening_limits(ctx) is None:
        return shots
    secs, most = opening_limits(ctx)
    smin = float(ctx.get("shot_min", SHOT_MIN))
    pts = _bound_points(ctx)
    ids = {s.get("id") for s in shots}
    out = list(shots)
    stuck: set = set()
    for _ in range(4 * len(out) + 8):
        long = next((p for p in opening_pictures(out, ctx) if p["over"] and p["ids"][0] not in stuck), None)
        if long is None:
            break
        ps, limit = long["start"], long["start"] + most + OPENING_SLACK
        members = [i for i, s in enumerate(out) if s.get("id") in set(long["ids"])]
        cands = []                       # (time, "join" | "split", index in out)
        for i in members[1:]:
            cands.append((float(out[i]["start"]), "join", i))
        for i in members:
            s = out[i]
            a, b = float(s["start"]), float(s["end"])
            # a camera move that is one moment can't be cut in two; a held prop can (the cut shows it again)
            if (s.get("camera") or {}).get("type") in ("crash_zoom", "whip_pan", *orbit.TYPES):
                continue
            cands += [(t, "split", i) for t in pts if a + smin <= t <= b - smin and not _spans(s, t)]
        cands = [c for c in cands if ps + 0.5 < c[0] < min(long["end"], secs)]
        if not cands:
            stuck.add(long["ids"][0])
            verb = "stays" if len(long["ids"]) == 1 else "stay"
            _note(log, "opening", out[members[0]], f"{' + '.join(long['ids'])} {verb} on one picture for "
                                                   f"{long['seconds']:.1f} s: no line start to cut on while nobody "
                                                   f"walks or reaches (left for the planner)")
            continue
        fit = [c for c in cands if c[0] <= limit]
        # as late as the limit allows, else as early as there is a point; a join beats a split at the same time
        t, how, i = (max(fit, key=lambda c: (c[0], c[1] == "join")) if fit
                     else min(cands, key=lambda c: (c[0], c[1] != "join")))
        if how == "join":
            what = _reframe(out[i], out[i - 1])
            _note(log, "opening", out[i], f"{' + '.join(long['ids'])} stayed on one picture for {long['seconds']:.1f} s"
                                          f"; {out[i].get('id')} becomes a cut at {t:g} s, {what} (the opening changes "
                                          f"picture every {most:g} s)")
            continue
        s = out[i]
        n = 2
        while f"{s.get('id')}_{n}" in ids:
            n += 1
        new_id = f"{s.get('id')}_{n}"
        ids.add(new_id)
        one, two = _split_at(s, t, new_id)
        for q in two.get("props") or []:          # a prop already in the picture is simply there after the cut
            if float(q.get("enter_t") or 0.0) < t:
                q["enter_t"], q["motion"] = round(t, 3), None
        what = _reframe(two, one)
        out[i:i + 1] = [one, two]
        _note(log, "opening", s, f"{' + '.join(long['ids'])} stayed on one picture for {long['seconds']:.1f} s; "
                                 f"split at {t:g} s, {new_id} cuts to the same subject, {what} (the opening changes "
                                 f"picture every {most:g} s)")
    return out


def repair_transitions(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """A scene's first shot takes the script's transition; inside a scene a transition that isn't continuous or a cut
    becomes a cut."""
    scenes = {sc["id"]: sc for sc in ctx.get("scenes") or []}
    for i in range(len(shots)):
        s = shots[i]
        sc = scenes.get(s.get("scene"))
        t = s.get("transition_in")
        if sc is None:
            continue
        if i in _first_of_scenes(shots):
            if t != sc["transition_in"]:
                s["transition_in"] = sc["transition_in"]
                _note(log, "transition", s, f"{t!r} -> {sc['transition_in']!r}, the script's for scene {sc['id']}")
        elif t not in ("continuous", "cut"):
            s["transition_in"] = "cut"
            _note(log, "transition", s, f"{t!r} -> 'cut' (inside a scene)")
    return shots


def repair_times(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """Actions inside their shot (a walk that would run past the end is shortened, or starts earlier), and speaking
    clipped to the character's own lines (an interval on nobody's line of theirs is dropped)."""
    lines = ctx.get("lines") or []
    mids = [(float(w["start"]) + float(w["end"])) / 2 for w in ctx.get("words") or []]
    for s in shots:
        a, b = float(s["start"]), float(s["end"])
        for c in s.get("characters") or []:
            for ac in c.get("actions") or []:
                t = ac.get("t")
                if not isinstance(t, (int, float)):
                    continue
                if not a - 0.001 <= t <= b + 0.001:
                    ac["t"] = _clamp(t, a, b)
                    _note(log, "time", s, f"{c.get('id')} {ac.get('kind')} at {t:g} -> {ac['t']:g} s (inside the shot)")
                    t = ac["t"]
                dur = ac.get("dur")
                if ac.get("kind") == "walk_to" and isinstance(dur, (int, float)) and dur > 0 and t + dur > b + 0.05:
                    if b - t >= 0.5:
                        ac["dur"] = round(b - t, 3)
                    else:
                        ac["dur"] = round(min(dur, b - a), 3)
                        ac["t"] = round(max(a, b - ac["dur"]), 3)
                    _note(log, "time", s, f"{c.get('id')} walk at {t:g} s for {dur:g} s -> at {ac['t']:g} s for "
                                          f"{ac['dur']:g} s (ends inside the shot)")
            if not c.get("speaking"):
                continue
            mine = [(float(ln["start"]), float(ln["end"])) for ln in lines if ln.get("speaker") == c.get("id")]
            kept = []
            for sp in c["speaking"]:
                if sp["start"] >= sp["end"]:
                    kept.append(sp)              # validate_plan reports it
                    continue
                covered = sum(max(0.0, min(sp["end"], e) - max(sp["start"], st)) for st, e in mine)
                if covered >= (sp["end"] - sp["start"]) - 0.15:
                    kept.append(sp)
                    continue
                parts = [{"start": round(max(sp["start"], st), 3), "end": round(min(sp["end"], e), 3)} for st, e in mine
                         if min(sp["end"], e) - max(sp["start"], st) >= 0.05]
                parts = [q for q in parts if any(q["start"] <= m <= q["end"] for m in mids)]
                kept += parts
                _note(log, "speaking", s, f"{c.get('id')} speaking {sp['start']:g}-{sp['end']:g} -> "
                                          + (", ".join(f"{q['start']:g}-{q['end']:g}" for q in parts) or "removed")
                                          + " (its own lines only)")
            c["speaking"] = kept
    return shots


def _setup(s: dict) -> tuple:
    return (s.get("setting"), s.get("angle"), camera_height.height_of(s), s.get("framing"),
            tuple(sorted(c.get("id") for c in s.get("characters") or [])))


def repair_cuts(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """More than MAX_CUTS_PER_SCENE hard cuts in a scene: a cut to the very same set-up (place, angle, height, framing,
    cast) becomes continuous, as many as needed. Still too many: a cut that only changes the framing (same place,
    angle, height and cast) becomes continuous too, from the scene's last cut back (the cuts past the limit, as the
    check names them): the camera moves to the new framing instead of cutting, which is the fix the planner is told to
    make (fix_notes). Cutting elsewhere needs a choice, left to the planner."""
    firsts = _first_of_scenes(shots)
    cuts: dict = {}
    for i, s in enumerate(shots):
        if i not in firsts and counts_as_cut(s, ctx):
            cuts.setdefault(s.get("scene"), []).append(i)
    for scene, idx in cuts.items():
        over = len(idx) - max_cuts(ctx)
        for i in idx:
            if over <= 0:
                break
            if _setup(shots[i]) == _setup(shots[i - 1]):
                shots[i]["transition_in"] = "continuous"
                over -= 1
                _note(log, "cuts", shots[i], f"cut to the same set-up as {shots[i - 1].get('id')} -> continuous")
        for i in reversed(idx):
            if over <= 0:
                break
            if shots[i].get("transition_in") == "cut" and _setup(shots[i])[:3] + _setup(shots[i])[4:] \
                    == _setup(shots[i - 1])[:3] + _setup(shots[i - 1])[4:]:
                shots[i]["transition_in"] = "continuous"
                over -= 1
                _note(log, "cuts", shots[i], f"scene {scene} had too many cuts: the cut from "
                                             f"{shots[i - 1].get('framing')} to {shots[i].get('framing')} of the same "
                                             f"place and cast as {shots[i - 1].get('id')} -> continuous (a camera move)")
    return shots


def repair_views(shots: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """A view (or a turn's view) the character has no drawing for becomes the nearest it has (camera_angles.drawn)."""
    views_of = ctx.get("views_of") or {}
    for s in shots:
        for c in s.get("characters") or []:
            if c.get("id") not in views_of:
                continue
            have = views_of[c["id"]]
            for obj in [c] + [a for a in c.get("actions") or [] if a.get("kind") == "turn"]:
                v = obj.get("view")
                if v is None or v in have:
                    continue
                obj["view"] = camera_angles.drawn(v, have) if v in camera_angles.FALLBACK else "front"
                _note(log, "view", s, f"{c['id']} has no {v!r} drawing -> {obj['view']!r}")
    return shots


def repair_staging(before: list[dict], staged: list[dict], ctx: dict, log: list | None = None) -> list[dict]:
    """A group staging could not fit is staged again one framing wider with its cast 0.9x, up to twice; the first try
    that fits is kept. Dropping a character or moving the camera elsewhere is the planner's call."""
    geo, args = staging_geo(ctx), staging_args(ctx)
    groups = staging.groups_of(staged)
    bad = [g for g in groups if staging.problems(g, geo, args["opts"])]
    for g in bad:
        ids = {s.get("id") for s in g}
        trial = copy.deepcopy(before)
        for step in (1, 2):
            changed = False
            for s in trial:
                if s.get("id") not in ids:
                    continue
                if s.get("framing") in FRAMING_STEP:
                    s["framing"] = FRAMING_STEP[s["framing"]]
                    changed = True
                for c in s.get("characters") or []:
                    if isinstance(c.get("scale"), (int, float)) and c["scale"] > staging.SCALE_MIN:
                        c["scale"] = round(max(staging.SCALE_MIN, c["scale"] * 0.9), 3)
                        changed = True
            if not changed:
                break
            again = staging.stage(trial, geo, **args)
            mine = [s for s in again if s.get("id") in ids]
            if mine and not staging.problems(mine, geo, args["opts"]):
                pos = {s.get("id"): s for s in mine}
                staged = [pos.get(s.get("id"), s) for s in staged]
                for s in mine:
                    _note(log, "staging", s, f"did not fit; staged {step} step(s) wider: {s.get('framing')}, cast 0.9x"
                                             + ("" if step == 1 else " twice"))
                break
    return staged


BEAT_TAGS = {"hook": "[HOOK] ", "proof": "[PROOF] ", "turn": "[TURN] ", "reveal": "[REVEAL] ", "cta": "[CTA] ",
             "rehook": "[HOOK] "}


def _line_beat(part: dict, scene: str, i) -> str:
    try:
        for sc in part["scenes"]:
            if sc["id"] == scene:
                return str(sc["lines"][int(i)].get("beat") or "")
    except (KeyError, IndexError, ValueError, TypeError):
        pass
    return ""


def beat_times(part: dict, lines: list[dict]) -> list[dict]:
    """The script's beats (turn / proof / item / reveal / hook / cta) with their spoken times, joined on (scene, i)."""
    out, n = [], 0
    ordered = sorted(lines, key=lambda ln: float(ln["start"]))
    items = sorted((ln for ln in ordered if _line_beat(part, ln["scene"], ln["i"]) == "item"),
                   key=lambda ln: float(ln["start"]))
    num = {(ln["scene"], ln["i"]): k + 1 for k, ln in enumerate(items)}
    for ln in ordered:
        b = _line_beat(part, ln["scene"], ln["i"])
        if not b:
            continue
        out.append({"beat": b, "start": round(float(ln["start"]), 3), "end": round(float(ln["end"]), 3),
                    "text": ln.get("hinglish", ""), "scene": ln["scene"], "i": ln["i"],
                    "n": num.get((ln["scene"], ln["i"]), 0) if b == "item" else 0})
    return out


def plan_hud(part: dict, lines: list[dict], cards: list[dict], duration: float) -> dict | None:
    """The on-screen counter (LOOT 0/3 ...) that ticks on each item line; None when the part has no HUD."""
    hud = part.get("hud") or {}
    try:
        total = int(hud.get("total", 0) or 0)
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        return None
    ticks = [b["start"] for b in beat_times(part, lines) if b["beat"] == "item"]
    if not ticks:
        return None
    hook = next((c for c in cards if c["kind"] == "hook"), None)
    cta = next((c for c in cards if c["kind"] == "cta"), None)
    return {"label": str(hud.get("label", "")).upper(), "total": total, "ticks": [round(t, 3) for t in ticks],
            "start": round(float(hook["end"]), 3) if hook else 0.0,
            "end": round(float(cta["start"]), 3) if cta else round(duration, 3)}


def prepare_series_shots(raw: list[dict], ctx: dict, repair: bool = True, log: list | None = None) -> list[dict]:
    """Snap to lines, fold too-short shots into a neighbour, null what doesn't apply, clamp near-misses, then stage
    the groups as they will really play (reelgen.staging: kneel at the head, heads in the band, bodies in frame,
    close-ups aimed). With `repair` the clear fixes of the checks are made on the way (see the repairs above) and
    listed in `log`; without it the shots are prepared as before the repairs (scripts/replay_plans.py compares)."""
    st, scfg = ctx.get("strengths"), ctx.get("staging_cfg")
    snapped = snap_to_lines(raw, ctx["line_starts"], ctx["duration"], splits=ctx.get("split_points"))
    if repair:
        snapped = repair_line_starts(snapped, ctx, log)
    snapped = merge_short_shots(snapped, float(ctx.get("shot_min", SHOT_MIN)))
    if repair:
        snapped = split_long_shots(snapped, ctx, log)
    snapped = face_first(snapped, float(ctx.get("face_horizon", 20.0)))
    shots = repair_shots(normalize_series_shots(snapped))
    repair_part_about(shots, log)
    if repair:
        repair_transitions(shots, ctx, log)
        repair_times(shots, ctx, log)
    # the camera's height (decision 0041): honoured while its rule is published; a height whose set could not be drawn
    # goes back to eye level
    shots = camera_height.normalize(shots, bool(ctx.get("height_on")), ctx.get("height_fallback"))
    shots = continuous_to_cut(shots)
    if repair:
        repair_cuts(shots, ctx, log)
    shots = apply_disguises(shots, ctx.get("disguises"),
                            {cid: set(pose_names(c)) for cid, c in (ctx.get("characters") or {}).items()})
    if repair:
        # a continuous shot across a disguise's reveal changes who is drawn there: it becomes a cut
        was = {s.get("id"): s.get("transition_in") for s in shots}
        for s in continuous_to_cut(shots):
            if was.get(s.get("id")) == "continuous" and s.get("transition_in") == "cut":
                _note(log, "cuts", s, "continuous across the disguise's reveal -> cut")
        # the opening's pace: what the planner's retry left too long is cut in code (rule storyboard.opening-pace)
        if ctx.get("opening_fallback", True):
            shots = split_opening_pictures(shots, ctx, log)
    # a prop too big for a hand stands beside its holder (rule storyboard.prop-subjects, reelgen/prop_staging.py)
    if scriptgen.rule_on(st, staging.PROPS_RULE):
        prop_staging.stand_big_props(shots, staging_geo(ctx), ctx.get("prop_geo"), ctx.get("cameras"),
                                     ctx.get("jointed"), ctx.get("staging_opts") or {}, log)
    # where each character faces in the place + the shot's camera -> its drawing and mirroring (decision 0031)
    shots = camera_angles.apply(shots, ctx.get("cameras") or {}, ctx.get("views_of") or {})
    shots = walks.add_walk_turns(shots, ctx.get("views_of") or {})     # a walk turns the way it goes (0032)
    if repair:
        repair_views(shots, ctx, log)
        # a gesture the drawing it plays on can't do becomes the nearest move it can (first-pass-right §8)
        actmod.repair_unplayable(shots, ctx.get("characters") or {}, ctx.get("rig_fits"), log)
    held = ctx.get("held_scale") or {}
    for s in shots:                      # a held prop's size in the hand is the bible's, not a guess
        for p in s.get("props", []):
            if p.get("held_by") and p.get("id") in held:
                p["scale"] = held[p["id"]]
    # the camera circles round the subject: the drawings follow it (0035); staging may calm a camera, so prune after
    shots = orbit.plan(shots, ctx.get("cameras") or {}, ctx.get("views_of") or {}, ctx.get("orbit_deg", orbit.ORBIT_DEG))
    shots = mirror.unmirror(shots, ctx.get("never_mirror") or set())     # staged the way it will play
    staged = staging.stage(shots, staging_geo(ctx), **staging_args(ctx))
    if repair:
        staged = repair_staging(shots, staged, ctx, log)
    shots = orbit.prune(staged, ctx.get("views_of") or {})
    # every move's speed and size: the planner's, else the default from the script's beats (decision 0038)
    shots = actmod.apply_defaults(shots, ctx.get("lines"), ctx.get("beats"))
    if repair:
        if scriptgen.rule_on(st, "storyboard.acting-timing"):
            actmod.repair_beat_moves(shots, ctx.get("lines"), ctx.get("beats"), log)
        if scriptgen.rule_on(st, "storyboard.one-focus"):
            actmod.repair_focus(shots, ctx.get("lines"), scfg, log, beats=ctx.get("beats"))
        if scriptgen.rule_on(st, "storyboard.secondary-action"):
            actmod.repair_face_cover(shots, log=log)
    # the eyes lead: the others glance where something is about to happen (principle 2, rule storyboard.look-before)
    if scriptgen.rule_on(st, "storyboard.look-before"):
        shots = actmod.add_look_before(shots, ctx.get("lines"), ctx.get("beats"), scfg)
    # a reaction shot holds its reaction still for a beat before it cuts (decision 0039)
    if scriptgen.rule_on(st, "storyboard.hold-before-cut"):
        if repair:
            actmod.repair_late_moves(shots, ctx.get("lines"), scfg, log)
        shots = actmod.add_cut_holds(shots, ctx.get("lines"), scfg)
    return shots


def staging_args(ctx: dict) -> dict:
    """staging.stage's keyword arguments for a series plan (decision 0039): the part's lines (each shot's main
    subject), the deep set angles and the options its published rules switch on."""
    return {"lines": ctx.get("lines"), "depth": ctx.get("depth"), "opts": ctx.get("staging_opts"),
            "props": ctx.get("prop_geo"), "names": ctx.get("names")}


def depth_map(settings: list[dict]) -> dict:
    """{(setting, angle): {"ground", "horizon"}} in frame px for every deep set angle: one with a ground line
    (`ground_y`) or a horizon (`horizon_y`) in its 1296x2304 canvas, unless it says `depth: "flat"`."""
    out = {}
    for st in settings or []:
        for name, a in (st.get("angles") or {}).items():
            if not isinstance(a, dict) or a.get("depth") == "flat":
                continue
            g, h = a.get("ground_y"), a.get("horizon_y")
            if g is None and h is None:
                continue
            try:
                off = (float((a.get("viewbox") or [1296, 2304])[1]) - H_FRAME) / 2
                out[(st["id"], name)] = {"ground": float(g) - off if g is not None else None,
                                         "horizon": float(h) - off if h is not None else None}
            except (TypeError, ValueError, IndexError):
                continue
    return out


def apply_disguises(shots: list[dict], disguises: list[dict] | None,
                    poses_of: dict[str, set[str]] | None = None) -> list[dict]:
    """A character who passes as someone else (the part's `disguises`: a spirit wearing a loved one's face) is drawn
    as that person in every shot that starts before the line that shows its true self, so the picture never spoils
    the twist (decided 2026-11-25: the chalawa's own face showed from the first frame). A shot where the real person
    is already on screen keeps the character as it is. So does a shot that puts the character in a pose the person
    has no drawing of (`poses_of`: each character's poses): its own drawing is the only one that shows the moment
    (Do Maa, 29 Nov: the Maa lying beside the boy was swapped for the real Maa standing beside the cot)."""
    for d in disguises or []:
        until = d.get("until_t")
        if until is None or not d.get("id") or not d.get("as"):
            continue
        for s in shots:
            chars = s.get("characters") or []
            if float(s["start"]) >= float(until) - 0.05:
                continue
            if any(c["id"] == d["as"] for c in chars):
                if not any(c["id"] == d["id"] for c in chars):
                    # the planner placed the disguise itself: the hidden one's lines are about that figure (staging's
                    # subject; nimbu-mirchi, 27 Nov: the camera framed a bystander while the disguised Nani spoke)
                    s.setdefault("stand_ins", {})[d["id"]] = d["as"]
                continue
            for c in chars:
                if c["id"] == d["id"]:
                    if poses_of is not None and (c.get("pose") or "standing") not in poses_of.get(d["as"], {"standing"}):
                        continue                   # the person has no drawing in this pose: keep its own
                    c["id"] = d["as"]
                    c["disguise_of"] = d["id"]     # its own lines are still its own (the speaking check)
    return shots


def disguise_times(part: dict, lines: list[dict]) -> list[dict]:
    """The part's disguises with `until_t`, the start of the line that shows the true self."""
    starts = {(ln.get("scene"), ln.get("i")): float(ln["start"]) for ln in lines}
    out = []
    for d in part.get("disguises") or []:
        u = d.get("until") or {}
        t = starts.get((u.get("scene"), u.get("line")))
        if t is not None:
            out.append(dict(d, until_t=t))
    return out


def _prop_ids(bible: dict) -> set:
    props = bible.get("props") or {}
    if isinstance(props, dict):
        return set(props)
    return {p["id"] for p in props if isinstance(p, dict) and "id" in p}


def _angles(setting: dict) -> list[str]:
    return list((setting.get("angles") or {})) or ["default"]


def series_lines(job: Job) -> list[dict]:
    data = job.read_json("lines.json")
    return data["lines"] if isinstance(data, dict) else data


def rig_fits(job: Job, bible: dict) -> dict[str, bool]:
    """{"<character>/<view>": the view's rig was made from the drawing it shows} for every view with its own rig: a
    redrawn angle plays as a drawing (composer.pose_asset), so its gestures can't play (acting.playable)."""
    out = {}
    for c in bible.get("characters") or []:
        for v, e in (c.get("views") or {}).items():
            if v == "front" or not isinstance(e, dict) or not rigmod.hose_file(e):
                continue
            try:
                rig = rigmod.load(job.path(rigmod.hose_file(e)))
                svg = job.path(e["svg"]).read_text(encoding="utf-8") if e.get("svg") else None
            except OSError:
                rig, svg = None, None
            out[f"{c['id']}/{v}"] = bool(rig) and rigmod.fits(rig, svg)
    return out


def series_ctx(job: Job, cfg: dict, bible: dict, wdata: dict, envelope: dict, part: dict,
               lines: list[dict], provisional: dict | None = None) -> dict:
    """Validation context for script-mode plans: build_ctx plus the part's scenes with their line times. With
    `provisional` (the kit's plan, design_spec.json; {} for none) what is planned but not drawn yet is added to `bible`
    in memory first (add_provisional; recorded as ctx["provisional"])."""
    ctx = build_ctx(job, cfg, bible, wdata["words"], envelope)
    if provisional is not None:
        ctx["provisional"] = add_provisional(job, bible, provisional)
    scenes = []
    for i, sc in enumerate(part["scenes"]):
        mine = sorted((ln for ln in lines if ln["scene"] == sc["id"]), key=lambda ln: ln["start"])
        if not mine:
            raise ValueError(f"lines.json has no lines for scene {sc['id']}; re-run the audio stage")
        scenes.append({"id": sc["id"], "place": sc.get("place", ""), "transition_in": sc["transition_in"],
                       "characters": sc.get("characters", []), "lines": mine,
                       "first_start": 0.0 if i == 0 else float(mine[0]["start"])})
    ctx.update(
        shot_min=float(cfg.get("series_shot_min", SERIES_SHOT_MIN)),
        shot_max=float(cfg.get("series_shot_max", SERIES_SHOT_MAX)),
        max_cuts=int(cfg.get("plan_max_cuts_per_scene", MAX_CUTS_PER_SCENE)),
        # the opening's pace (rule storyboard.opening-pace): rulebook numbers a look or a story may set
        opening_seconds=float(cfg.get("opening_seconds") or 0.0),
        opening_picture_max=float(cfg.get("opening_picture_max", OPENING_PICTURE_MAX) or 0.0),
        min_shots=len(scenes), max_shots=999, variety=False, min_framings=1,
        scenes=scenes, lines=lines, line_starts=sorted({round(float(ln["start"]), 3) for ln in lines}),
        disguises=disguise_times(part, lines),
        beats=beat_times(part, lines),
        strengths=scriptgen.strengths_of(cfg),
        # where a long line may be cut mid-line; a fast reel (reelgen/asks.py) lowers both numbers
        split_points=mid_line_points(lines, ctx["words"], float(cfg.get("mid_line_min_s", 3.0)),
                                     float(cfg.get("mid_line_edge_s", 1.0))),
        depth=depth_map(bible["settings"]),
        props=_prop_ids(bible),
        held_scale={pid: float(e["held_scale"]) for pid, e in (bible.get("props") or {}).items()
                    if isinstance(e, dict) and e.get("held_scale")},
        angles={st["id"]: set(_angles(st)) for st in bible["settings"]},
        cameras=camera_angles.angle_lines(bible["settings"]),
        orbit_deg=float(cfg.get("motion_orbit_deg", orbit.ORBIT_DEG)),
        views_of={c["id"]: view_names(c) for c in bible["characters"]},
        # series mode draws sets from the design kit's angles; a setting without them would be improvised by the
        # model in the old style, so it can't be used until its angles are drawn
        drawn_settings={st["id"] for st in bible["settings"] if st.get("angles")},
        # a rich look's close-ups may zoom further (look_drawing, decision 0055)
        zoom_max=max(*staging.ZOOM_LIMIT.values(), float(cfg.get("framing_zoom_max") or 0)),
        prop_geo=prop_staging.prop_geometry(bible),
        jointed={c["id"] for c in bible["characters"] if rigmod.hose_file(c)},
        names={c["id"]: [n for n in str(c.get("name") or "").split() if n] for c in bible["characters"]},
        staged=True,
        staging_cfg={k: cfg[k] for k in (*actmod.STAGING_DEFAULTS, *readtime.DEFAULTS) if k in cfg},
        nonhuman={c["id"] for c in bible["characters"] if nonhuman(c)},
    )
    ctx["rig_fits"] = rig_fits(job, bible)
    ctx["never_mirror"] = mirror.never_mirrored(job.dir, bible)   # letters or a logo: never flipped
    ctx["opening_on"] = scriptgen.rule_on(ctx["strengths"], OPENING_RULE)
    # camera height (decision 0041): the planner may raise or lower the camera; staging takes the horizon from it
    ctx["height_on"] =scriptgen.rule_on(ctx["strengths"], camera_height.RULE)
    ctx["height_views_on"] = ctx["height_on"] and scriptgen.rule_on(ctx["strengths"], camera_height.VIEWS_RULE)
    if ctx["height_on"]:
        ctx["depth"].update(camera_height.depth_lines(bible["settings"], cfg))
        ctx["height_numbers"] = camera_height.numbers(cfg)
    # staging (decision 0039): composition and depth run while their rules are published; camera height and walks into
    # the distance (decision 0041) too
    ctx["staging_opts"] = staging.options(cfg, compose=scriptgen.rule_on(ctx["strengths"], "storyboard.looking-room"),
                                          depth=scriptgen.rule_on(ctx["strengths"], "storyboard.depth-scale"),
                                          height=ctx["height_on"],
                                          walk_depth=scriptgen.rule_on(ctx["strengths"], camera_height.WALK_RULE))
    ctx["plan_check"] = plan_check.options(cfg, ctx["strengths"], bible)    # rule storyboard.plan-check
    # small extras code draws per shot (rule storyboard.touches, config shot_touches: set); the short-form answer only
    ctx["touches_on"] = touches_wanted(cfg, ctx["strengths"]) and answer_shape(cfg)[0] == "slim"
    ctx["touches_limit"] = int(cfg.get("touches_per_shot") or TOUCHES_PER_SHOT)
    # word touches (card, label, note, word) a shot keeps: the rule's touch_words_per_shot; None (no setting) = any
    words = cfg.get("touch_words_per_shot")
    ctx["touch_words"] = int(words) if isinstance(words, (int, float)) and not isinstance(words, bool) else None
    return ctx


def heights_line(angle: dict, n: dict, rendered: bool = True) -> str:
    """How the planner is told the camera heights of a set angle (decision 0041): each height with its ground line,
    and whether it is drawn already or suggested by the Sets step (any height is drawn when a shot first uses it)."""
    planned = set(angle.get("heights_planned") or [])
    out = [f"eye (ground_line_y {camera_height.ground_line(angle, 'eye', n):.2f})"]
    for h in camera_height.DRAWN:
        notes = [f"ground_line_y {camera_height.ground_line(angle, h, n):.2f}"]
        if camera_height.set_entry(angle, h):
            notes.append("drawn")
        elif h in planned:
            notes.append("suggested for this place")
        out.append(f"{h} ({'; '.join(notes)})")
    return ", ".join(out)


def angle_ground(angle: dict) -> float | None:
    """Where an angle's ground line falls in the frame (fraction of 1920): the set is drawn 1296x2304 centred on
    the 1080x1920 frame, so frame y = ground_y - 192."""
    try:
        vh = float(angle.get("viewbox", [1296, 2304])[1])
        return round((float(angle["ground_y"]) - (vh - H_FRAME) / 2) / H_FRAME, 3)
    except (KeyError, TypeError, ValueError, IndexError):
        return None


H_FRAME = 1920.0


NONHUMAN_RE = re.compile(r"\b(robot|bot|ai agent|agent|mascot|app|machine|drone)\b")
PERSON_RE = re.compile(r"\b(teacher|sir|ma'?am|man|woman|boy|girl|student|uncle|aunty|aunt|grandfather|grandmother|dadi|"
                       r"nani|papa|mummy|mother|father|person|human|reporter|doctor)\b")


def nonhuman(c: dict) -> bool:
    """A machine or mascot character (not a face for the faces-first rule): its id, role or look says robot, bot,
    agent, mascot, app, machine or drone, and names no person ("a friendly teacher-mascot" is a person)."""
    text = f"{c.get('id', '')} {c.get('role') or ''} {c.get('look') or ''}".lower().replace("_", " ").replace("-", " ")
    return bool(NONHUMAN_RE.search(text)) and not PERSON_RE.search(text)


def _fmt_list(xs) -> str:
    return ", ".join(sorted(xs))


def series_errors(shots: list[dict], ctx: dict) -> list[str]:
    """Series-mode rules on prepared (snapped) shots; every problem phrased as a fix."""
    errs: list[str] = []
    scenes = {sc["id"]: sc for sc in ctx["scenes"]}
    lines = ctx["lines"]
    starts = ctx["line_starts"]
    prev = None
    order: list[str] = []
    cuts: dict[str, int] = {}
    for idx, s in enumerate(shots):
        sid, a, b = s.get("id", "?"), s["start"], s["end"]
        scene = s.get("scene")
        first = False
        if idx > 0 and not any(abs(a - t) < 0.01 for t in list(starts) + list(ctx.get("split_points") or [])):
            near = sorted(starts, key=lambda t: abs(t - a))[:2]
            errs.append(f"{sid}: starts at {a:g} s, which is not on a line boundary; start it at a line start "
                        f"({', '.join(f'{t:g}' for t in sorted(near))} are the closest).")
        sc = scenes.get(scene)
        if sc is None:
            errs.append(f"{sid}: unknown scene {scene!r}. Use one of: {', '.join(scenes)}.")
        else:
            if not order or order[-1] != scene:
                first = True
                if scene in order:
                    errs.append(f"{sid}: scene {scene} comes back after another scene; keep each scene's shots "
                                f"together, in script order.")
                order.append(scene)
                if abs(a - sc["first_start"]) > 0.05:
                    errs.append(f"{sid}: the first shot of scene {scene} must start at the scene's first line, "
                                f"{sc['first_start']:g} s (it starts at {a:g}). Move its start there.")
                if s.get("transition_in") != sc["transition_in"]:
                    errs.append(f"{sid}: the first shot of scene {scene} must use the scene's transition_in "
                                f"{sc['transition_in']!r}, not {s.get('transition_in')!r}.")
            else:
                t = s.get("transition_in")
                if t not in ("continuous", "cut"):
                    errs.append(f"{sid}: inside scene {scene}, transition_in must be 'continuous' (or a rare 'cut'), "
                                f"not {t!r}. Change it.")
                if t == "cut":
                    cuts[scene] = cuts.get(scene, 0) + (1 if counts_as_cut(s, ctx) else 0)
                    if cuts[scene] == max_cuts(ctx) + 1:
                        errs.append(f"scene {scene}: more than {max_cuts(ctx)} hard cuts inside the scene; make "
                                    f"{sid} (and any further cut) 'continuous'.")
        # continuous shots keep the staging
        if s.get("transition_in") == "continuous" and not first and prev is not None:
            if s.get("angle") != prev.get("angle"):
                errs.append(f"{sid}: a continuous shot keeps its angle ({prev.get('angle')!r}); either use that "
                            f"angle or make this a 'cut'.")
            if s.get("setting") != prev.get("setting"):
                errs.append(f"{sid}: a continuous shot keeps its setting ({prev.get('setting')!r}); change it back "
                            f"or make this a 'cut'.")
            now, before = {c["id"] for c in s["characters"]}, {c["id"] for c in prev["characters"]}
            if now != before:
                errs.append(f"{sid}: a continuous shot keeps the same characters as {prev.get('id')} "
                            f"({_fmt_list(before) or 'nobody'}); you gave {_fmt_list(now) or 'nobody'}. Keep them "
                            f"(move them with actions) or make this a 'cut'.")
        # faces first: a machine character alone on screen early is not a face
        cast = [c["id"] for c in s.get("characters", [])]
        if a < 20.0 and cast and all(c in (ctx.get("nonhuman") or set()) for c in cast):
            gestures = {"arm_raise_l", "arm_raise_r", "point_l", "point_r"}
            gest = any(ac.get("do") in gestures for c in s.get("characters", []) for ac in c.get("acting", []) or [])
            if not (s.get("framing") == "close_up" and gest):
                errs.append(f"{sid}: {', '.join(cast)} alone in the first 20 s; put the human lead in the shot "
                            f"reacting (two-shot), or make it a close_up with an arm gesture (arm_raise_*/point_*)")
        # ids
        setting = s.get("setting")
        drawn = ctx.get("drawn_settings") or set()
        if drawn and setting in ctx["angles"] and setting not in drawn:
            errs.append(f"{sid}: setting {setting!r} has no drawn set angles yet; use one that has: "
                        f"{_fmt_list(sorted(drawn))} (pick the angle whose `shows` fits).")
        elif setting in ctx["angles"] and s.get("angle") not in ctx["angles"][setting]:
            errs.append(f"{sid}: unknown angle {s.get('angle')!r} for {setting}. Use one of: "
                        f"{_fmt_list(ctx['angles'][setting])}.")
        in_shot = {c["id"] for c in s["characters"]}
        for c in s["characters"]:
            cid, bc = c["id"], ctx["characters"].get(c["id"])
            if bc is None:
                continue                      # validate_plan reports unknown characters
            have_views = view_names(bc)
            if c.get("view") not in have_views:
                errs.append(f"{sid}: {cid} has no {c.get('view')!r} view. Available views: {', '.join(have_views)}.")
            poses = pose_names(bc)
            for ac in c.get("actions", []):
                kind, t = ac.get("kind"), ac["t"]
                what = f"{sid}: {cid} {kind} at t={t:g}"
                if not a - 0.001 <= t <= b + 0.001:
                    errs.append(f"{what} is outside the shot ({a:g}-{b:g}). Use a time inside the shot.")
                if kind == "walk_to":
                    if ac.get("x") is None or ac.get("y") is None or not ac.get("dur"):
                        errs.append(f"{what} needs x, y and dur (> 0).")
                    else:
                        if not 0 <= ac["x"] <= 1 or not 0.3 <= ac["y"] <= 2.2:
                            errs.append(f"{what} goes to x={ac['x']}, y={ac['y']}; x must be 0-1 and y 0.3-2.2.")
                        if t + ac["dur"] > b + 0.05:
                            errs.append(f"{what} lasts until {t + ac['dur']:.2f} s, past the shot end ({b:g}). "
                                        f"Start it earlier or shorten dur so it ends inside the shot.")
                elif kind == "turn":
                    if ac.get("view") is None and ac.get("facing") is None and ac.get("heading") is None:
                        errs.append(f"{what} needs a heading (or a view and/or a facing).")
                    if ac.get("view") is not None and ac["view"] not in have_views:
                        errs.append(f"{what}: {cid} has no {ac['view']!r} view. Available views: "
                                    f"{', '.join(have_views)}.")
                elif kind == "pose_to":
                    if ac.get("pose") not in poses:
                        errs.append(f"{what}: {cid} has no {ac.get('pose')!r} pose. Available poses: "
                                    f"{', '.join(poses)}.")
                elif kind == "reach":
                    free = sorted({p.get("inst") or p.get("id") for p in s.get("props", []) if not p.get("held_by")} - {None})
                    if not rigmod.hose_file(bc):
                        errs.append(f"{what}: {cid} is not `jointed`, so it can't reach. Use arm_raise_l/r or point_l/r.")
                    elif ac.get("hand") not in HANDS:
                        errs.append(f"{what} needs hand 'l' or 'r'.")
                    elif ac.get("to") not in set(rigmod.spot_names()) | set(free):
                        errs.append(f"{what}: can't reach {ac.get('to')!r}. Use a spot on its own body "
                                    f"({', '.join(rigmod.spot_names())})"
                                    + (f" or a prop of this shot that nobody holds ({', '.join(free)})." if free else "."))
            mine = [(float(ln["start"]), float(ln["end"])) for ln in lines
                    if ln["speaker"] in (cid, c.get("disguise_of"))]
            for sp in c.get("speaking", []):
                if sp["start"] >= sp["end"]:
                    continue                  # validate_plan reports it
                covered = sum(max(0.0, min(sp["end"], e) - max(sp["start"], st)) for st, e in mine)
                if covered < (sp["end"] - sp["start"]) - 0.15:
                    where = (f"{cid}'s own lines are at " + ", ".join(f"{st:g}-{e:g}" for st, e in mine)
                             if mine else f"{cid} has no line in this part, so it never speaks")
                    errs.append(f"{sid}: {cid} speaking {sp['start']:g}-{sp['end']:g} is not on a line spoken by "
                                f"{cid}; mouths move only on the character's own lines ({where}). Keep the "
                                f"interval inside one of them or remove it.")
        for p in s["props"]:
            pid = p["id"]
            if pid not in ctx["props"]:
                errs.append(f"{sid}: unknown prop {pid!r}. Use one of: "
                            f"{_fmt_list(ctx['props']) or '(the library is empty: leave props empty)'}.")
            if not 0.2 <= p["scale"] <= 3.0:
                errs.append(f"{sid}: prop {pid} scale={p['scale']} must be between 0.2 and 3.0.")
            if p.get("held_by"):
                if p["held_by"] not in in_shot:
                    errs.append(f"{sid}: prop {pid} is held by {p['held_by']!r}, who is not in the shot "
                                f"({_fmt_list(in_shot) or 'nobody'}). Hold it with a character in the shot or "
                                f"set held_by to null.")
                if p.get("hand") not in HANDS:
                    errs.append(f"{sid}: prop {pid} is held but has no hand; set hand to 'l' or 'r'.")
        prev = s
    # acting choices (decision 0038): each check runs only while its rule is published
    strengths = ctx.get("strengths")
    if scriptgen.rule_on(strengths, "storyboard.secondary-action"):
        errs += actmod.face_cover_problems(shots)
    if scriptgen.rule_on(strengths, "storyboard.acting-timing"):
        errs += actmod.beat_move_problems(shots, ctx.get("lines"), ctx.get("beats"))
    # staging (decision 0039): one focus at a time, a held beat before the cut
    if scriptgen.rule_on(strengths, "storyboard.one-focus"):
        errs += actmod.focus_problems(shots, ctx.get("lines"), ctx.get("staging_cfg"))
    if scriptgen.rule_on(strengths, "storyboard.hold-before-cut"):
        errs += actmod.hold_problems(shots, ctx.get("lines"), ctx.get("staging_cfg"))
    if shots:
        want = [sc["id"] for sc in ctx["scenes"]]
        missing = [x for x in want if x not in order]
        if missing:
            errs.append(f"no shot covers scene(s) {', '.join(missing)}; every scene needs at least one shot.")
        elif not any("comes back" in e for e in errs) and [x for x in order if x in want] != want:
            errs.append(f"scenes must appear in script order ({', '.join(want)}); you gave {', '.join(order)}.")
    return errs


class PlanProblems(ValueError):
    """The problems of a plan that code could not repair, one per line, with the prepared shots they name."""

    def __init__(self, errs: list[str], shots: list[dict]):
        super().__init__("\n".join(errs))
        self.errs, self.shots = errs, shots


# A problem the plan can be staged and played with is a style problem: once the retries are spent the plan is kept and
# the problem recorded as a warning (an unattended run never dies on a style number). Everything else must be fixed:
# unknown ids, missing or reordered scenes, staging that can't fit, times that make no sense. (pattern, rule or setting)
STYLE_PROBLEMS = [
    (r"hard cuts inside the scene", "storyboard.scenes-continuous"),
    (r"take the focus at the same time", "storyboard.one-focus"),
    (r"alone in the first 20 s", "storyboard.faces-and-motion"),
    (r"lasts [\d.]+ s after snapping .* at most", "storyboard.shot-length"),
    (r"lasts [\d.]+ s after snapping .* at least", "storyboard.shot-length"),
    (r"has no big move on its subject", "storyboard.acting-timing"),
    (r"without a held beat|so the reaction never lands", "storyboard.hold-before-cut"),
    (r"covers the face", "storyboard.secondary-action"),
    (r"repeats .* shot of|at least 2 different framings", "storyboard.shot-pace"),
]


def style_rule(err: str) -> str | None:
    """The rule (or setting) of a style problem, None for a problem that must be fixed."""
    return next((rule for pat, rule in STYLE_PROBLEMS if re.search(pat, err)), None)


def as_warning(err: str) -> dict:
    """A style problem kept with the plan: {"shot", "scene", "rule", "problem"}."""
    m, sc = _SHOT_ERR.match(err), _SCENE_ERR.match(err)
    return {"shot": m.group(1) if m and not sc else None, "scene": sc.group(1) if sc else None,
            "rule": style_rule(err), "problem": err}


def check_series(data: dict, ctx: dict, repair: bool = True, log: list | None = None,
                 warnings: list | None = None) -> list[dict]:
    """Repair, snap and validate a script-mode plan; raises PlanProblems (a ValueError) listing every problem left.
    Returns the shots. `log` collects the repairs made (see prepare_series_shots). With `warnings` (a list) style
    problems don't raise: they are added to it (`as_warning`), and only problems that must be fixed raise."""
    if repair:
        data = repair_answer(data, ctx, log)
    shots = prepare_series_shots(data["shots"], ctx, repair=repair, log=log)
    errs: list[str] = []
    geo = staging_geo(ctx)
    opts = staging_args(ctx)["opts"]
    for g in staging.groups_of(shots):
        for pr in dict.fromkeys(staging.problems(g, geo, opts)):
            errs.append(f"{pr}: staging could not fit this; space the characters out or use a wider framing.")
    try:
        validate_plan(dict(data, shots=shots), ctx)
    except ValueError as e:
        errs.append(str(e))
    errs += series_errors(shots, ctx)
    errs = [ln for e in errs for ln in str(e).split("\n") if ln.strip()]
    if warnings is not None:
        warnings += [as_warning(e) for e in errs if style_rule(e)]
        errs = [e for e in errs if not style_rule(e)]
    if errs:
        raise PlanProblems(errs, shots)
    return shots


def _view_head_lines(c: dict) -> str:
    out = []
    for v in view_names(c)[1:]:
        hb, gy = _head_bbox(c, "standing", v), pose_geometry(c, "standing", v)[1][1]
        out.append(f"{v}: head top y = y·1920 − {gy - hb[1]:.0f}·scale")
    return "; ".join(out)


def series_prompt_vars(select: dict, bible: dict, part: dict, lines: list[dict], ctx: dict,
                       cfg: dict | None = None, numbered: bool = False) -> dict:
    """The planning prompt's variables. With `numbered` each line of the scene list starts with its number in the
    part ("L7 "), the numbers a slim answer starts its shots on (slim_lines)."""
    chars = []
    for c in bible["characters"]:
        e = {"id": c["id"], "name": c.get("name"), "role": c.get("role"), "look": c.get("look"),
             "acting_notes": c.get("acting_notes"), "scale": c.get("scale"),
             "poses": poses_text(c), "views": ", ".join(view_names(c)), "head": _head_line(c)}
        e |= jointed_line(c)
        e |= gesture_where(c, ctx.get("rig_fits"))      # where its gestures can play (first-pass-right §8)
        if view_names(c)[1:]:
            e["view_heads"] = _view_head_lines(c)
        chars.append(e)
    props = []
    for pid, pr in sorted((bible.get("props") or {}).items()) if isinstance(bible.get("props"), dict) else []:
        pr = pr or {}
        props.append({"id": pid, "description": pr.get("description") or pid.replace("_", " "),
                      "holdable": bool(pr.get("grip")), "emits_beam": bool(pr.get("beam_origin"))}
                     | ({"drawn": prop_angles.drawn_text(pr)} if prop_angles.known(pr) else {}))
    sets, ys = [], []
    for st in bible["settings"]:
        angs = st.get("angles") or {}
        listed = []
        for name, a in angs.items():
            g = angle_ground(a)
            if g is not None:
                ys.append(g)
            listed.append({"angle": name, "shows": a.get("description") or "", "ground_line_y": g,
                           "camera": camera_angles.CAMERA_LABELS[camera_angles.camera_of(name, a)]})
            if ctx.get("height_on") and isinstance(a, dict) and (a.get("svg") or a.get("provisional")):
                listed[-1]["camera_heights"] = heights_line(a, ctx.get("height_numbers") or camera_height.numbers(cfg))
        sets.append({"id": st["id"], "name": st.get("name"), "description": st.get("description"),
                     "time_of_day": st.get("time_of_day"), "lighting": st.get("lighting"),
                     "angles": listed or _angles(st)})
    ys.sort()
    ground = ys[len(ys) // 2] if ys else 0.70
    by_scene = {}
    for ln in lines:
        by_scene.setdefault(ln["scene"], []).append(ln)
    script_lines = {sc["id"]: sc["lines"] for sc in part["scenes"]}
    blocks = []
    _items = [b for b in beat_times(part, lines) if b["beat"] == "item"]
    item_n = {(b["scene"], b["i"]): b["n"] for b in _items}
    item_total = (part.get("hud") or {}).get("total") or len(_items)
    n_line = 0
    for sc in ctx["scenes"]:
        head = (f"### Scene {sc['id']} — place: {sc['place']}\n"
                f"characters: {', '.join(sc['characters']) or '-'}; script transition_in: {sc['transition_in']}")
        rows = []
        for ln in sc["lines"]:
            pic = ""
            try:
                pic = script_lines[sc["id"]][int(ln["i"])]["picture"]
            except (KeyError, IndexError, ValueError, TypeError):
                pass
            tag = BEAT_TAGS.get(_line_beat(part, sc["id"], ln["i"]), "")
            if _line_beat(part, sc["id"], ln["i"]) == "item":
                tag = f"[ITEM {item_n.get((sc['id'], ln['i']), 0)}/{item_total}] "
            n_line += 1
            rows.append((f"L{n_line} " if numbered else "")
                        + f"{tag}[{_fmt(ln['start'])}–{_fmt(ln['end'])}] ({ln['speaker']}, {ln.get('delivery', '')}) "
                          f"{ln['hinglish']} — picture: {pic}")
        blocks.append(head + "\n" + "\n".join(rows))
    sl = part.get("series_title") or select.get("title", "")
    story = (f"{sl}. {part.get('title', '')}\nHook: {part.get('hook', '')}\n"
             f"Cliffhanger: {part.get('cliffhanger', '')}")
    return {
        "part": str(part.get("part", "")), "story": story, "style": bible.get("style", {}),
        "characters": chars, "props": props or "(none in the library: leave props empty)", "sets": sets,
        "scenes": "\n\n".join(blocks),
        "actions": "\n".join(f"{k}: {v}" for k, v in {**ACTION_HELP, **SERIES_ACTION_HELP}.items()),
        "ground_hint": f"{ground:.2f}",
        "caption_groups": "\n".join(f"{g['id']} [{_fmt(g['start'])}–{_fmt(g['end'])}] {g['text']}"
                                    for g in caption_groups(ctx["words"], cfg)),
        "setting_ids": ", ".join(st["id"] for st in bible["settings"]),
        "scene_ids": ", ".join(sc["id"] for sc in ctx["scenes"]),
        "max_cuts": str(max_cuts(ctx)),
        # measured from real reels: the look's own and the study's best of this kind (decision 0035); "" when none
        "camera_playbook": camera_playbook.for_story(cfg or {}),
        # the slim prompt's touches line: "" unless touches are on (rule storyboard.touches)
        "touches": touches_text(ctx, cfg),
    }


END_CARD_S = 1.5    # a silent CTA card over the end of the last line when the ask was said mid-part
OUTRO_GAP = 0.15   # the black outro starts this long after the last line ends


def plan_cards(part: dict, lines: list[dict], duration: float, read_cfg: dict | None = None) -> list[dict]:
    """On-screen Reels cards from the script's punch-up (reelgen hooks): the hook card over the opening (until the
    first line ends, 2-3.5 s) and the CTA card to the end: from the CTA line when it is the last line, else (the send
    line was said mid-part, decision 0023, or there is none and the card is the ask, `cta_silent`, decision 0024)
    silently over the last `END_CARD_S` seconds. With `outro_text` a black "Follow for Part N" card runs from just
    after the last line to the end and replaces the silent CTA card (a spoken CTA card ends where the outro starts).
    With `read_cfg` (rule storyboard.card-read-time, decision 0039) a silent CTA card starts early enough to be read
    three times (`readtime.read_seconds`), at most from the last line's start."""
    cards = []
    ordered = sorted(lines, key=lambda ln: ln["start"])
    rs = (lambda t: readtime.read_seconds(t, read_cfg)) if read_cfg is not None else None
    if part.get("template"):
        cards = _template_cards(part, ordered, duration)
        if "asks" in part:               # the creator's asks (reelgen/asks.py) replace the template's ask card
            cards += reel_asks.cards(part, ordered, duration, _line_beat, rs)
        return cards
    outro_start = None
    if part.get("outro_text") and ordered:
        last_end = max(float(ln["end"]) for ln in ordered)
        outro_start = min(last_end + OUTRO_GAP, max(0.0, duration - 0.5))
    if part.get("hook_text") and ordered:
        end = min(3.5, max(2.0, float(ordered[0]["end"]) + 0.3))
        cards.append({"kind": "hook", "text": part["hook_text"], "start": 0.0, "end": round(min(end, duration), 3)})
    tw = part.get("twist") or {}
    if tw.get("text") and ordered:      # the share moment at the story's twist (rule room.share-moments)
        at = next((ln for ln in ordered if ln.get("scene") == tw.get("scene") and ln.get("i") == tw.get("line")), None)
        if at is not None:
            hook_end = max((c["end"] for c in cards if c["kind"] == "hook"), default=0.0)
            start = max(float(at["start"]), hook_end)
            span = min(3.0, max(2.0, readtime.read_seconds(tw["text"], read_cfg) if read_cfg is not None else 2.5))
            end = min(start + span, duration, outro_start if outro_start is not None else duration)
            if end - start >= 1.0:
                cards.append({"kind": "twist", "text": tw["text"], "start": round(start, 3), "end": round(end, 3)})
    if "asks" in part:                   # the creator's asks: a card over each ask line (reelgen/asks.py)
        cards += reel_asks.cards(part, ordered, duration, _line_beat, rs, until=outro_start)
    elif part.get("cta_text") and ordered:
        last = ordered[-1]
        start = float(last["start"])
        said_mid = any(ln.get("beat") == "cta" for sc in part.get("scenes") or [] for ln in sc.get("lines") or [])
        silent = False
        if (said_mid or part.get("cta_silent")) and _line_beat(part, last.get("scene"), last.get("i")) != "cta":
            silent = True
            span = END_CARD_S if read_cfg is None else max(END_CARD_S, readtime.read_seconds(part["cta_text"], read_cfg))
            start = max(start, min(float(last["end"]), duration) - span)
        if not (silent and part.get("outro_text")):
            cards.append({"kind": "cta", "text": part["cta_text"], "start": round(start, 3),
                          "end": round(outro_start if outro_start is not None else duration, 3),
                          "icon": {"send": "➤", "question": "?", "vote": "✓"}.get(part.get("cta_kind"), "+")})
    if outro_start is not None:
        cards.append({"kind": "outro", "text": part["outro_text"], "start": round(outro_start, 3),
                      "end": round(duration, 3)})
    return cards


def _template_cards(part: dict, ordered: list[dict], duration: float) -> list[dict]:
    """A template part's cards (docs/templates.md): the hook card when the opening has one, then the ask card by kind:
    `send_text_after` (small text over the held last frame), `spoken_vote` (from the ask line) or `text_vote` (after the
    last line): a split vote card. No twist, outro or cta card."""
    cards = []
    if part.get("hook_text") and ordered:
        end = min(3.5, max(2.0, float(ordered[0]["end"]) + 0.3))
        cards.append({"kind": "hook", "text": part["hook_text"], "start": 0.0, "end": round(min(end, duration), 3)})
    ask = part.get("ask") or {}
    kind = ask.get("kind")
    if not ordered or kind not in ("send_text_after", "spoken_vote", "text_vote"):
        return cards
    last_end = max(float(ln["end"]) for ln in ordered)
    after = min(last_end + OUTRO_GAP, max(0.0, duration - 1.0))
    if kind == "send_text_after":
        if ask.get("text"):
            cards.append({"kind": "send_after", "text": ask["text"], "start": round(after, 3),
                          "end": round(duration, 3)})
        return cards
    vote = ask.get("vote") or {}
    if not vote.get("question"):
        return cards
    start = after
    if kind == "spoken_vote":
        at = next((ln for ln in ordered if _line_beat(part, ln.get("scene"), ln.get("i")) == "cta"), ordered[-1])
        start = float(at["start"])
    english = str(part.get("language") or "") == "english"
    cards.append({"kind": "vote", "question": vote["question"], "yes": vote.get("yes", ""), "no": vote.get("no", ""),
                  "comment": "COMMENT YOUR ANSWER" if english else "COMMENT KARO",
                  "start": round(start, 3), "end": round(duration, 3)})
    return cards


def read_cfg(cfg: dict | None, strengths: dict | None) -> dict | None:
    """The config for card read times while their rule is published (decision 0039), else None."""
    return (cfg or {}) if scriptgen.rule_on(strengths, "storyboard.card-read-time") else None


# ---------------------------------------------------------------- asking again for what failed only
FIX_ROUNDS = 2              # extra calls when code can't repair the answer (as many as the old whole-plan retries)
FIX_SHARE_MAX = 0.6         # asked about more of the plan than this, the whole plan is asked for again
_SHOT_ERR = re.compile(r"^([\w.\-~]+): ")
_SCENE_ERR = re.compile(r"^scene ([\w.\-~]+): ")


def fix_targets(errs: list[str], data: dict, prepared: list[dict] | None = None) -> list[str] | None:
    """The answer's shot ids a retry must fix: the shot each problem names (a split half names its whole shot), the
    cuts of a scene for a scene's problem. None when a problem is about the whole plan (scenes missing or out of
    order, emphasis, the shot count) or most of the plan failed: then the whole plan is asked for again."""
    shots = data.get("shots") or []
    ids = [s.get("id") for s in shots]
    alias = {s.get("id"): s.get("split_from") or s.get("id") for s in prepared or []}
    alias.update({i: i for i in ids})
    # a prepared shot that took over a too-short neighbour carries that shot's transition: ask about both
    absorbed = {s.get("id"): [i for i in s.get("merged_from") or [] if i in ids] for s in prepared or []}
    out: list[str] = []
    for e in errs:
        m, sc = _SHOT_ERR.match(e), _SCENE_ERR.match(e)
        if sc:                                     # too many cuts: the scene's cuts (the planner picks which stay)
            mine = [s for s in (prepared or shots) if s.get("scene") == sc.group(1)]
            cuts = [j for s in mine[1:] if s.get("transition_in") == "cut" and not s.get("auto_cut")
                    for j in (*absorbed.get(s.get("id"), []), alias.get(s.get("id")))]
            got = list(dict.fromkeys(i for i in cuts if i in ids)) \
                or [s.get("id") for s in shots if s.get("scene") == sc.group(1)]
        elif m and alias.get(m.group(1)) in ids:
            got = [*absorbed.get(m.group(1), []), alias[m.group(1)]]
        else:
            return None
        if not got:
            return None
        out += [g for g in got if g not in out]
    if not out or len(out) > FIX_SHARE_MAX * max(1, len(shots)):
        return None
    return out


def merge_fix(data: dict, fixed: list[dict]) -> dict:
    """The answer with the retry's shots in place of the ones with the same id (a new id is a new shot)."""
    d = copy.deepcopy(data)
    by_id = {s.get("id"): s for s in fixed}
    d["shots"] = [by_id.pop(s.get("id"), s) for s in d.get("shots") or []] + list(by_id.values())
    d["shots"].sort(key=lambda s: float(s.get("start", 0)))
    return d


def _compact(shot: dict) -> str:
    return json.dumps(shot, ensure_ascii=False, separators=(",", ":"))


_FANCY = ", ".join(t for t in TRANSITIONS_V2 if t not in ("cut", "continuous"))


def fix_notes(errs: list[str], prepared: list[dict] | None, ctx: dict) -> list[str]:
    """What the planner needs to clear a scene's cut count, as code counts it: which shots start with a cut (a fancy
    transition inside a scene is one; a too-short shot is joined to the next and its transition goes with it), and
    what makes a shot continuous. teen-seeti-2: two retries changed the wrong shots because the cuts came from
    joined short shots shown as context."""
    notes = []
    smin = float(ctx.get("shot_min", SHOT_MIN))
    for e in errs:
        sc = _SCENE_ERR.match(e)
        if not sc or "hard cuts" not in e:
            continue
        mine = [s for s in prepared or [] if s.get("scene") == sc.group(1)]
        cuts = []
        for s in mine[1:]:
            if counts_as_cut(s, ctx):
                joined = [i for i in s.get("merged_from") or [] if i]
                cuts.append(s.get("id") + (f" (with {', '.join(joined)} joined to it: its transition is the cut)"
                                           if joined else ""))
        notes.append(
            f"Scene {sc.group(1)} as code counts it: {len(cuts)} shots start with a cut after its first shot "
            f"({'; '.join(cuts) or 'none'}); at most {max_cuts(ctx)} may. Inside a scene {_FANCY} also count as a "
            f"cut, and a shot shorter than {smin:g} s is joined to the next shot and gives it its transition. To "
            f"remove a cut make that shot `continuous`: the same setting, angle, camera height and characters as "
            f"the shot before it (move people with actions, change the framing or camera move instead), or join it "
            f"to the shot before it by giving that shot its time.")
    return notes


def fix_vars(base: str, data: dict, errs: list[str], targets: list[str] | None,
             notes: list[str] | None = None) -> dict:
    """The fix prompt's variables: the planning prompt, the problems left (with `notes` explaining them), and either
    the shots to fix with their neighbours (targets) or the whole answer."""
    problems = "\n".join(f"- {e}" for e in errs) + "".join(f"\n\n{n}" for n in notes or [])
    if targets is None:
        return {"base": base, "problems": problems,
                "shots": "Your whole answer:\n\n```json\n" + json.dumps(data, ensure_ascii=False) + "\n```",
                "ask": "Return the full corrected output (every shot and the emphasis), changing only what these "
                       "problems need."}
    shots = data.get("shots") or []
    want = set(targets)
    show = {i for i, s in enumerate(shots) if s.get("id") in want}
    show |= {j for i in show for j in (i - 1, i + 1) if 0 <= j < len(shots)}
    rows = [("FIX     " if shots[i].get("id") in want else "CONTEXT ") + _compact(shots[i]) for i in sorted(show)]
    return {"base": base, "problems": problems,
            "shots": "The shots to fix (FIX), each with the shots next to it (CONTEXT, kept as they are):\n\n"
                     + "\n".join(rows),
            "ask": f"Return only the shots {', '.join(targets)}, each in full and corrected, with their ids. Keep "
                   "everything about them the problems don't mention. If a fix needs a CONTEXT shot changed too, "
                   "return it as well; a shot you split in two returns both halves, the new one with a new id. Every "
                   "other shot of your answer is kept as it is."}


def opening_probe(answer: dict, ctx: dict, shape: str = "full") -> tuple[list[str], list[dict]]:
    """(one problem line per picture of the opening that stays up too long, the prepared shots) of a full answer
    prepared with every code repair except the opening's own fallback; ([], []) with no opening rule."""
    if opening_limits(ctx) is None:
        return [], []
    pctx = dict(ctx, opening_fallback=False)
    try:
        shots = prepare_series_shots(repair_answer(answer, pctx)["shots"], pctx, log=[])
    except (ValueError, KeyError, TypeError, IndexError):
        return [], []
    return opening_problems(shots, pctx, shape), shots


def opening_excess(shots: list[dict], ctx: dict) -> float:
    """How many seconds the opening's pictures stay up past the limit, in all."""
    lim = opening_limits(ctx)
    return 0.0 if lim is None else round(sum(max(0.0, p["seconds"] - lim[1]) for p in opening_pictures(shots, ctx)
                                             if p["over"]), 2)


def opening_targets(shots: list[dict], ctx: dict, data: dict) -> list[str] | None:
    """The answer's shot ids behind the opening's pictures that stay up too long (every shot of each, through the
    splits and joins code made)."""
    fake = [f"{i}: opening" for p in opening_pictures(shots, ctx) if p["over"] for i in p["ids"]]
    return fix_targets(fake, data, shots) if fake else None


def with_opening(errs: list[str], targets: list[str] | None, full: dict, ctx: dict,
                 shape: str) -> tuple[list[str], list[str] | None, dict]:
    """A fix round's problems and shots with the opening's pace added (rule storyboard.opening-pace), so the problems
    of one plan that are known at the same time go out in one follow-up call, not a fix round and then the opening's
    own retry. Returns (problems, targets, what the opening asked: {} when it had nothing to ask or its long pictures
    cover most of the plan, which `opening_reask` then handles as before)."""
    oerrs, oshots = opening_probe(full, ctx, shape)
    if not oerrs:
        return errs, targets, {}
    otargets = opening_targets(oshots, ctx, full)
    if not otargets:
        return errs, targets, {}
    both = None if targets is None else list(dict.fromkeys(targets + otargets))
    if both is not None and len(both) > FIX_SHARE_MAX * max(1, len(full.get("shots") or [])):
        both = None
    return errs + oerrs, both, {"problems": oerrs, "asked": otargets, "over_s_before": opening_excess(oshots, ctx),
                                "with_fix": True}


def opening_reask(ask, accept, answer: dict, full: dict, ctx: dict, shape: str, say=print,
                  asked: dict | None = None) -> tuple[dict, dict | None]:
    """At most one targeted retry for the opening's pace. `answer` is the planner's answer in its own shape and `full`
    its full form; `ask(errs, targets)` makes the one call and returns the merged answer in the planner's shape (None
    when it could not be read), `accept(answer)` returns its full form when it passes the checks (style warnings
    allowed), else None. The new answer is kept when it passes and leaves less of the opening too long. Returns (the
    answer kept, what happened for the plan's meta, or None when nothing was too long)."""
    errs, shots = opening_probe(full, ctx, shape)
    if asked:
        # the opening had its one ask together with a fix round (`with_opening`): the fix round's answer stands and
        # what is still too long is cut in code; the plan check's findings (off by default) still get their retry
        done = dict(asked, over_s_after=opening_excess(shots, ctx), left=errs, kept=True,
                    why="asked with the other problems: " + ("every picture of the opening changes in time" if not errs
                                                              else f"{len(errs)} picture(s) still too long: cut in code"))
        if not plan_check.reask_findings(full, ctx):
            return answer, done
        out, rec = opening_reask(ask, accept, answer, full, dict(ctx, opening_on=False), shape, say=say)
        return out, (dict(done, plan_check=rec) if rec else done)
    found = plan_check.reask_findings(full, ctx)      # the plan check's must findings share this retry (off by default)
    if not errs and not found:
        return answer, None
    before = opening_excess(shots, ctx)
    targets = opening_targets(shots, ctx, full) if errs else None
    if found:
        more = fix_targets([f"{i}: plan check" for i in found["ids"]], full, found["shots"]) or []
        targets = list(dict.fromkeys((targets or []) + more)) or None
        errs = errs + found["errs"]
    rec: dict = {"problems": errs, "asked": targets, "over_s_before": before}
    if found:
        rec["plan_check_before"] = found["count"]
    if not targets:
        rec.update(kept=False, why="the long pictures cover most of the plan: cut in code instead")
        return answer, rec
    say(f"storyboard: {len(errs) - (found['count'] if found else 0)} picture(s) of the opening stay up too long"
        + (f", {found['count']} plan check finding(s)" if found else "") + "; asking again for shots "
        + ", ".join(targets))
    new = ask(errs, targets)
    new_full = accept(new) if new is not None else None
    if new_full is None:
        rec.update(kept=False, why=("the new shots failed the checks: cut in code instead" if new is not None
                                    else "the answer could not be read: cut in code instead"))
        return answer, rec
    left, shots2 = opening_probe(new_full, ctx, shape)
    after = opening_excess(shots2, ctx)
    rec.update(over_s_after=after, left=left)
    if found:
        again = plan_check.reask_findings(new_full, ctx)
        rec["plan_check_after"] = again["count"] if again else 0
        if after <= before + 1e-6 and rec["plan_check_after"] < found["count"]:
            rec.update(kept=True, why=f"the plan check's must findings went from {found['count']} to "
                                      f"{rec['plan_check_after']}")
            return new, rec
        if before <= 1e-6:
            rec.update(kept=False, why=f"the new shots left {rec['plan_check_after']} plan check finding(s): kept the "
                                       "first answer")
            return answer, rec
    if after >= before - 1e-6:
        rec.update(kept=False, why=f"the new shots left as much of the opening too long ({after:g} s): cut in code")
        return answer, rec
    rec.update(kept=True, why=("every picture of the opening changes in time" if not left else
                               f"{len(left)} picture(s) still too long: cut in code"))
    return new, rec


def plan_answer(llm: LLM, variables: dict, ctx: dict, cfg: dict, note: str | None = None,
                previous: dict | None = None, say=print, meta: dict | None = None) -> dict:
    """The storyboard from the planner: one answer, repaired in code (check_series); while problems are left, a retry
    asks only for the shots they name (the whole plan when a problem is about the whole plan). Returns the answer
    that passes; once FIX_ROUNDS retries are spent, an answer whose problems are all style problems is returned too
    (run_series keeps them as warnings); raises LLMError when problems that must be fixed are left."""
    from reelgen.llm import LLMError, NOTE_SECTION, PREVIOUS_SECTION
    kw = dict(model=cfg.get("model_plan", cfg["model_default"]), effort=cfg.get("plan_effort", "medium"),
              max_tokens=64000)
    # the last answer that could be read (merged into the plan for a partial retry) and what was left wrong with it
    last: dict = {"data": None, "errs": None, "shots": None, "read": False}

    def check(d: dict) -> None:
        last.update(data=d, errs=None, shots=None, read=True)
        try:
            check_series(d, ctx)
        except PlanProblems as e:
            last.update(errs=e.errs, shots=e.shots)
            raise

    def ask(name: str, vs: dict, schema: dict, merge=None, **extra) -> None:
        """One call (logged with its problems by llm.ask); an answer that isn't JSON leaves `last` as it was."""
        validate = (lambda d: check(merge(d))) if merge else check
        try:
            llm.ask(name, vs, schema=schema, validate=validate, retries=0, **kw, **extra)
        except LLMError as e:
            # llm.ask says "failed validation" both for our problems (already in `last`) and for unreadable JSON
            if "failed validation" not in str(e):
                raise

    def passed() -> bool:
        return last["read"] and last["errs"] is None

    opening_asked: dict | None = None

    ask("s5_plan_script", variables, PLAN_SCHEMA_V2, note=note, previous=previous)
    base = llm.render_prompt("s5_plan_script", variables)
    if note and note.strip():
        base += (PREVIOUS_SECTION.format(previous=json.dumps(previous, ensure_ascii=False, indent=1), note=note.strip())
                 if previous is not None else NOTE_SECTION.format(note=note.strip()))
    def finish(data: dict) -> dict:
        """The opening's one targeted retry (rule storyboard.opening-pace), recorded in `meta["opening"]`."""
        def again(errs, targets):
            try:
                d = llm.ask("s5_plan_fix", fix_vars(base, data, errs, targets), schema=FIX_SCHEMA, retries=0, **kw)
            except LLMError as e:
                if "failed validation" not in str(e):
                    raise
                return None
            return merge_fix(data, (d or {}).get("shots") or []) if (d or {}).get("shots") else None

        def accept(d):
            try:
                check_series(copy.deepcopy(d), ctx, warnings=[])
            except PlanProblems:
                return None
            return d
        out, rec = opening_reask(again, accept, data, data, ctx, "full", say=say, asked=opening_asked or None)
        if rec is not None and meta is not None:
            meta["opening"] = rec
        return out

    for _ in range(FIX_ROUNDS):
        if passed():
            return finish(last["data"])
        if not last["read"]:                      # nothing readable yet: plan it again from scratch
            ask("s5_plan_script", variables, PLAN_SCHEMA_V2, note=note, previous=previous)
            continue
        data, errs = last["data"], last["errs"]
        targets = fix_targets(errs, data, last["shots"])
        notes = fix_notes(errs, last["shots"], ctx)
        if opening_asked is None:            # the opening's one ask goes with this call, not in a call of its own
            errs, targets, opening_asked = with_opening(errs, targets, data, ctx, "full")
        say(f"storyboard: {len(errs)} problem(s) left after the code repairs; asking again for "
            + (f"shots {', '.join(targets)}" if targets else "the whole plan"))
        if targets is None:
            ask("s5_plan_fix", fix_vars(base, data, errs, None, notes), PLAN_SCHEMA_V2)
        else:
            ask("s5_plan_fix", fix_vars(base, data, errs, targets, notes), FIX_SCHEMA,
                merge=lambda d, cur=data: merge_fix(cur, d.get("shots") or []))
    if passed():
        return finish(last["data"])
    if last["read"] and all(style_rule(e) for e in last["errs"]):
        say(f"storyboard: kept with {len(last['errs'])} style warning(s) after {FIX_ROUNDS} retries")
        return finish(last["data"])
    raise LLMError(f"s5_plan_script: the storyboard still has problems after {FIX_ROUNDS} retries: "
                   + "\n".join(last["errs"] or ["the answer could not be read"]))


# ---------------------------------------------------------------- a slim answer, and planning per scene
# Both off by default (config `plan_answer: full`, `plan_split: whole`). `plan_answer: slim` asks for the creative
# choices only (prompts/s5_plan_slim.md) and expand_slim turns them into the full answer every later piece takes, so
# repairs, checks, staging and restage are unchanged. `plan_split: scenes` plans in the slim shape: a short outline call,
# then one call per group of scenes at the same time; the pieces are joined and checked once, and a failing piece is
# asked again alone. The time of a planning call is its output (about 164 tokens a second), so both cut seconds.
SLIM_PROMPT = "s5_plan_slim"
CAM_STRENGTHS = ("gentle", "normal", "strong")
# words a model may use for a camera strength; anything else is "normal"
_STRENGTH_WORDS = {"gentle": "gentle", "light": "gentle", "subtle": "gentle", "soft": "gentle", "slow": "gentle",
                   "small": "gentle", "low": "gentle", "strong": "strong", "big": "strong", "hard": "strong",
                   "fast": "strong", "huge": "strong", "high": "strong"}
# the zoom (from, to) of a camera move by its strength: near the 25th / 50th / 75th percentile of what the planner
# chose on the 19 answers of the current schema (2026-11-27); staging aims close-ups and medium shots itself
ZOOM_PRESETS = {
    "push_in": {"gentle": (1.0, 1.1), "normal": (1.0, 1.2), "strong": (1.0, 1.35)},
    "pull_out": {"gentle": (1.1, 1.0), "normal": (1.2, 1.0), "strong": (1.35, 1.0)},
    "crash_zoom": {"gentle": (1.0, 1.2), "normal": (1.0, 1.3), "strong": (1.0, 1.35)},
    "drift": {"gentle": (1.05, 1.08), "normal": (1.05, 1.1), "strong": (1.05, 1.15)},
    "static": {"gentle": (1.0, 1.0), "normal": (1.05, 1.05), "strong": (1.1, 1.1)},
}
ZOOM_OTHER = {"gentle": (1.1, 1.1), "normal": (1.15, 1.15), "strong": (1.25, 1.25)}    # pans, tilts, whips, orbits
# an acting move's dur when the slim answer gives none: the planner's median for that move on the same 19 answers
ACT_DUR = {"hold": 1.5, "scared": 2.0, "freeze": 2.0, "shiver": 2.0, "flinch": 0.5, "eyes_wide": 0.8, "nod": 0.8,
           "look_left": 0.8, "look_right": 0.8, "brows_raise": 1.2}
ACT_DUR_DEFAULT, ACT_DUR_GESTURE = 1.0, 1.6
WALK_DUR = 1.5
REACH_DUR = 1.0
SPEAK_MIN = 0.15            # a derived speaking interval shorter than this is left out

# Every optional field may be left out. Free words (a strength, a pose in an action) are strings mapped in code: on the
# subscription backend a value the schema refuses makes the model write the whole answer again.
_SLIM_ACTION = _obj({"kind": _enum(ACTION_KINDS), "t": _N, "dur": _N, "x": _N, "y": _N,
                     "heading": _enum(HEADINGS + BLANK), "facing": _enum(["left", "right"] + BLANK), "pose": _S,
                     "hand": _enum(HANDS + BLANK), "to": _S, "speed": _enum(SPEEDS + [AUTO] + BLANK),
                     "mood": _enum(MOODS + BLANK)},
                    optional=("dur", "x", "y", "heading", "facing", "pose", "hand", "to", "speed", "mood"))
# `facing` stays: with heading `camera` (and in poses drawn only from the front) camera_angles keeps the planner's
# facing, and staging gives the looking room by it
_SLIM_CHAR = _obj({"id": _S, "x": _N, "scale": _N, "y": _N, "pose": _enum(POSES), "heading": _enum(HEADINGS + BLANK),
                   "facing": _enum(["left", "right"] + BLANK), "acting": _arr(_S), "actions": _arr(_SLIM_ACTION),
                   "quiet": {"type": "boolean"}, "fidgets": {"type": "boolean"}},
                  optional=("y", "pose", "heading", "facing", "acting", "actions", "quiet", "fidgets"))
_SLIM_PROP = _obj({"id": _S, "x": _N, "y": _N, "scale": _N, "held_by": _S, "hand": _enum(HANDS + BLANK), "aim": _S,
                   "t": _N, "motion": _S, "heading": _enum(HEADINGS + BLANK)},
                  optional=("x", "y", "scale", "held_by", "hand", "aim", "t", "motion", "heading"))
_SLIM_SHOT_PROPS = {"id": _S, "line": _N, "word": _S, "set": _S, "framing": _enum(FRAMINGS), "cut": {"type": "boolean"},
                    "camera": _enum(CAMERA_TYPES), "strength": _S, "focus": _arr(_N), "shake": _N,
                    "height": _enum(list(camera_height.HEIGHTS)), "room": _enum(LOOKING_ROOM), "beat": _S,
                    "fx": _arr(_enum(FX)), "fidgets": {"type": "boolean"}, "cast": _arr(_SLIM_CHAR),
                    "props": _arr(_SLIM_PROP), "about": _S}
_SLIM_OPTIONAL = ("word", "cut", "strength", "focus", "shake", "height", "room", "fx", "fidgets", "props", "about")
SLIM_SCHEMA = _obj({"shots": _arr(_obj(_SLIM_SHOT_PROPS, optional=("id", *_SLIM_OPTIONAL))),
                    "emphasis": _arr(_obj({"id": _S, "word": _S}))}, optional=("emphasis",))
# a retry names the shots it returns by id (teen-seeti-2: a retry without ids came back as new shots)
SLIM_FIX_SCHEMA = _obj({"shots": _arr(_obj(_SLIM_SHOT_PROPS, optional=_SLIM_OPTIONAL))})

# Touches (reelgen/touches.py, config shot_touches: set, rule storyboard.touches): small extras code draws, chosen by the
# planner per shot. Only the schema of a run with touches on carries them; every other run asks with the schemas above.
# Free words (a mode, a colour, an id) are strings that touches.normalize maps; `t` is seconds from the shot's start.
_SLIM_TOUCH_FIELDS = {"t": _N, "on": _S, "near": _S, "to": _S, "where": _S, "what": _S, "style": _S, "mode": _S,
                      "size": _S, "strength": _S, "amount": _S, "tone": _S, "color": _S, "text": _S, "sub": _S,
                      "count": _N, "dur": _N}
_SLIM_TOUCH = _obj({"kind": _enum(touches.KINDS), **_SLIM_TOUCH_FIELDS}, optional=tuple(_SLIM_TOUCH_FIELDS))
_SLIM_TOUCH_SHOT = {**_SLIM_SHOT_PROPS, "touches": _arr(_SLIM_TOUCH)}
SLIM_TOUCH_SCHEMA = _obj({"shots": _arr(_obj(_SLIM_TOUCH_SHOT, optional=("id", *_SLIM_OPTIONAL, "touches"))),
                          "emphasis": _arr(_obj({"id": _S, "word": _S}))}, optional=("emphasis",))
SLIM_TOUCH_FIX_SCHEMA = _obj({"shots": _arr(_obj(_SLIM_TOUCH_SHOT, optional=(*_SLIM_OPTIONAL, "touches")))})
TOUCHES_PER_SHOT = 3


def touches_wanted(cfg: dict | None, strengths: dict | None) -> bool:
    """Touches are planned and drawn by code only when the config says `shot_touches: set` and the rule storyboard.touches
    is published; otherwise every plan and reel is exactly as before."""
    return str((cfg or {}).get("shot_touches") or "model") == "set" and scriptgen.rule_on(strengths, touches.RULE)


def slim_schemas(ctx: dict | None) -> tuple[dict, dict]:
    """(answer schema, retry schema) of the slim shape: with touches on they carry the optional `touches` of a shot."""
    return (SLIM_TOUCH_SCHEMA, SLIM_TOUCH_FIX_SCHEMA) if (ctx or {}).get("touches_on") else (SLIM_SCHEMA, SLIM_FIX_SCHEMA)


def touches_text(ctx: dict | None, cfg: dict | None) -> str:
    """The `{{touches}}` of the slim prompt: "" unless touches are on, then the rule's text (section
    s5_plan_slim.touches of the rulebook) on new lines after the field list."""
    if not (ctx or {}).get("touches_on"):
        return ""
    cfg = cfg or {}
    text = rulebook.expand("{{rules:s5_plan_slim.touches}}", cfg.get("rulebook"), kind=cfg.get("reel_kind"), cfg=cfg)
    return "\n" + text if text.strip() else ""


def _retime_touches(shot: dict, delta: float) -> None:
    """A shot that now starts `delta` s later than the time its touches count from (or earlier, negative) keeps each
    touch on the same moment: t is seconds from the shot's start. In place."""
    if not shot.get("touches") or not delta:
        return
    for t in shot["touches"]:
        if isinstance(t, dict) and isinstance(t.get("t"), (int, float)) and not isinstance(t.get("t"), bool):
            t["t"] = round(max(0.0, float(t["t"]) + delta), 3)


def _compact_frame(frame: dict) -> dict:
    """What touches.render needs of plan_check.frames for one shot, small: {"samples": [{"t", "actors": {id: {head,
    face, body}}, "props": {inst: {"box", "id"}}}]}, boxes in frame px to 0.1."""
    def box(b):
        return [round(float(v), 1) for v in b]
    out = []
    for smp in frame.get("samples") or []:
        out.append({"t": round(float(smp["t"]), 3),
                    "actors": {cid: {k: box(a[k]) for k in ("head", "face", "body") if a.get(k)}
                               for cid, a in (smp.get("actors") or {}).items()},
                    "props": {inst: {"box": box(p["box"]), "id": p.get("id")}
                              for inst, p in (smp.get("props") or {}).items()}})
    return {"samples": out}


def stage_touches(shots: list[dict], ctx: dict, bible: dict, log: list | None = None) -> None:
    """After staging (touches on): clean every shot's touches (touches.normalize, the repairs go in `log` as kind
    `touch`) and store on each shot that carries any the on-screen boxes touches.render places them by (`touch_frame`),
    so the shot step needs no planner context. In place."""
    style = bible.get("style") or {}
    carrying = []
    for s in shots:
        if not s.get("touches"):
            s.pop("touches", None)
            s.pop("touch_frame", None)
            continue
        clean, notes = touches.normalize(s["touches"], s, style, ctx.get("touches_limit"), words=ctx.get("touch_words"))
        for n in notes:
            _note(log, "touch", s, n)
        if clean:
            s["touches"] = clean
            carrying.append(s)
        else:
            s.pop("touches", None)
            s.pop("touch_frame", None)
    if not carrying:
        return
    try:
        found = {f["shot"]["id"]: f for f in plan_check.frames(shots, staging_geo(ctx), ctx)}
    except (ValueError, KeyError, TypeError, IndexError):      # touches.render then places by the plan's own positions
        found = {}
    for s in carrying:
        if s["id"] in found:
            s["touch_frame"] = _compact_frame(found[s["id"]])
        else:
            s.pop("touch_frame", None)


def _number(v, default):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def slim_lines(ctx: dict) -> list[dict]:
    """[{"n", "scene", "line"}]: every line of the part numbered from 1 in scene order, as the slim prompt shows them."""
    out = []
    for sc in ctx["scenes"]:
        for ln in sc["lines"]:
            out.append({"n": len(out) + 1, "scene": sc["id"], "line": ln})
    return out


def slim_ctx(ctx: dict, bible: dict) -> dict:
    """ctx plus what expand_slim needs from the bible: the numbered lines, each angle's ground line and each setting's
    angles in order. Returns ctx (changed in place)."""
    grounds, order, ys = {}, {}, []
    for st in bible.get("settings") or []:
        order[st["id"]] = _angles(st)
        for name, a in (st.get("angles") or {}).items():
            g = angle_ground(a) if isinstance(a, dict) else None
            if g is not None:
                grounds[(st["id"], name)] = g
                ys.append(g)
    ys.sort()
    ctx.update(slim_lines=slim_lines(ctx), slim_grounds=grounds, slim_angle_order=order,
               slim_ground_hint=ys[len(ys) // 2] if ys else 0.70)
    return ctx


def _act_dur(do: str) -> float:
    return ACT_DUR.get(do) or (ACT_DUR_GESTURE if do in GESTURES else ACT_DUR_DEFAULT)


_NUMTOK = re.compile(r"^\+?(\d+(?:\.\d+)?)s?$")


def _rel_time(t: float, a: float, b: float, log, shot, who: str) -> float:
    """A time from the shot's start in clip seconds. One that only makes sense as clip seconds (past the shot's length,
    inside the shot) was meant that way."""
    if t > (b - a) + 0.3 and a - 0.05 <= t <= b + 0.05:
        _note(log, "slim", shot, f"{who}: t {t:g} read as clip seconds")
        return round(t, 3)
    return round(a + max(0.0, t), 3)


def parse_acting(text, a: float, b: float, log=None, shot=None, who: str = "") -> dict | None:
    """'<t> <move> [size] [speed] [dur]' (t from the shot's start; dur like "1.2s" or "end") -> a full acting entry
    in clip seconds, or None (logged) when no known move is named. A lone "normal" is the size; "auto" holds a place."""
    t = dur = do = size = speed = None
    for tok in str(text).replace(",", " ").split():
        low = tok.strip().strip(".;").lower()
        if low.startswith("t="):
            low = low[2:]
        if low.startswith("dur="):
            low = low[4:]
        m = _NUMTOK.match(low)
        if m:
            if t is None:
                t = float(m.group(1))
            elif dur is None:
                dur = float(m.group(1))
            continue
        if low in ("end", "to_end", "till_end"):
            dur = "end"
        elif do is None and low in ACTIONS:
            do = low
        elif low in (AUTO, "normal") or low in SIZES or low in SPEEDS:
            if size is None and (low in SIZES or low == AUTO):
                size = low
            elif speed is None and (low in SPEEDS or low == AUTO):
                speed = low
    if do is None:
        _note(log, "slim", shot, f"{who}: acting {str(text)[:40]!r} names no known move; left out")
        return None
    at = _rel_time(t or 0.0, a, b, log, shot, f"{who} {do}")
    if dur == "end":
        d = max(0.1, b - at)
    else:
        d = dur if dur is not None else _act_dur(do)
    return {"t": at, "do": do, "dur": round(_clamp(float(d), 0.1, 6.0), 3), "speed": speed or AUTO, "size": size or AUTO}


def _word_time(line: dict, word, words: list[dict], log, shot) -> float:
    """The start of `word` ("text" or "text#n") inside `line`; the line's start when it is not found (logged)."""
    a0, a1 = float(line["start"]), float(line["end"])
    if not isinstance(word, str) or not word.strip():
        return round(a0, 3)
    txt, nth = word.strip(), 1
    m = re.match(r"^(.*?)\s*#(\d+)$", txt)
    if m:
        txt, nth = m.group(1), max(1, int(m.group(2)))
    want = _norm(txt.split()[0]) if txt.split() else ""
    inside = [w for w in words if a0 - 0.05 <= float(w["start"]) <= a1]
    hits = [w for w in inside if _norm(w["w"]) == want] if want else []
    if not hits and len(want) >= 3:
        hits = [w for w in inside if _norm(w["w"]).startswith(want) or want.startswith(_norm(w["w"]) or "\0")]
    if not hits:
        _note(log, "slim", shot, f"word {word!r} is not in its line; the shot starts with the line")
        return round(a0, 3)
    return round(float(hits[min(nth, len(hits)) - 1]["start"]), 3)


def _set_of(v, ctx: dict) -> tuple[str, str]:
    txt = str(v or "").strip()
    for sep in ("/", ":", "|"):
        if sep in txt:
            st, ang = (x.strip() for x in txt.split(sep, 1))
            break
    else:
        st, ang = txt, ""
    if not ang:
        ang = ((ctx.get("slim_angle_order") or {}).get(st) or ["default"])[0]
    return st, ang


def _strength(v) -> str:
    w = str(v or "").strip().lower()
    return w if w in CAM_STRENGTHS else _STRENGTH_WORDS.get(w, "normal")


def assign_ids(slim: dict, ctx: dict) -> dict:
    """Give every slim shot without an id one: its scene and a letter in order (p1s3_a, p1s3_b ...). In place."""
    by_n = {e["n"]: e for e in ctx["slim_lines"]}
    used = {s.get("id") for s in slim.get("shots") or [] if s.get("id")}
    count: dict = {}
    for s in slim.get("shots") or []:
        if s.get("id"):
            continue
        e = by_n.get(int(_number(s.get("line"), 1)))
        sc = e["scene"] if e else "s"
        while True:
            k = count[sc] = count.get(sc, -1) + 1
            sid = f"{sc}_{chr(97 + k) if k < 26 else k}"
            if sid not in used:
                break
        s["id"] = sid
        used.add(sid)
    return slim


def _line_of(s: dict, ctx: dict, log) -> dict:
    by_n = {e["n"]: e for e in ctx["slim_lines"]}
    n = int(round(_number(s.get("line"), 1)))
    if n not in by_n:
        k = min(max(n, 1), len(ctx["slim_lines"]))
        _note(log, "slim", s, f"line {s.get('line')!r} is not a line of the part; L{k}")
        n = k
    return by_n[n]


def _speaking(cid: str, a: float, b: float, ctx: dict) -> list[dict]:
    """Where `cid`'s own lines are heard inside [a, b]: its mouth moves there (series_errors' own-line rule)."""
    out = []
    for ln in ctx.get("lines") or []:
        if ln.get("speaker") != cid:
            continue
        s0, s1 = max(a, float(ln["start"])), min(b, float(ln["end"]))
        if s1 - s0 >= SPEAK_MIN:
            out.append({"start": round(s0, 3), "end": round(s1, 3)})
    return out


def _expand_action(ac: dict, a: float, b: float, y0: float, log, shot, who: str) -> dict:
    kind = ac.get("kind")
    out = {"kind": kind, "t": _rel_time(_number(ac.get("t"), 0.0), a, b, log, shot, f"{who} {kind}"),
           "dur": 0, "x": 0, "y": 0, "view": KEEP, "facing": KEEP, "heading": KEEP, "pose": "", "hand": KEEP,
           "to": "", "speed": KEEP, "mood": KEEP}
    if kind == "walk_to":
        out.update(dur=_number(ac.get("dur"), WALK_DUR), x=_number(ac.get("x"), 0.5), y=_number(ac.get("y"), y0),
                   mood=ac.get("mood") or KEEP)
    elif kind == "turn":
        out["heading"] = ac.get("heading") or KEEP
        if out["heading"] in BLANK and ac.get("facing") in ("left", "right"):
            out["facing"] = ac["facing"]          # a flip of the front drawing
    elif kind == "pose_to":
        out["pose"] = ac.get("pose") or ""
    elif kind == "reach":
        out.update(dur=_number(ac.get("dur"), REACH_DUR), hand=ac.get("hand") or KEEP, to=ac.get("to") or "",
                   speed=ac.get("speed") if ac.get("speed") not in (None, "", KEEP) else AUTO)
    return out


def expand_slim(slim: dict, ctx: dict, log: list | None = None) -> dict:
    """A slim answer -> the full answer (PLAN_SCHEMA_V2's shape): start from line + word, end at the next shot's start,
    scene from the line, ids, transitions (a scene's first shot takes the script's), the camera's zoom from its strength,
    view and facing left to the heading, y on the angle's ground line, speaking on the character's own lines, every
    empty field filled. `slim` needs ids (assign_ids). Notes what it had to guess in `log`."""
    scenes = {sc["id"]: sc for sc in ctx["scenes"]}
    rows = []
    for k, s in enumerate(slim.get("shots") or []):
        e = _line_of(s, ctx, log)
        rows.append((_word_time(e["line"], s.get("word"), ctx["words"], log, s), k, s, e))
    rows.sort(key=lambda r: (r[0], r[1]))
    duration = float(ctx["duration"])
    shots, prev_scene = [], None
    for i, (a, _k, s, e) in enumerate(rows):
        a = 0.0 if i == 0 else a
        b = rows[i + 1][0] if i + 1 < len(rows) else duration
        b = max(b, a)
        scene = e["scene"]
        first = scene != prev_scene
        prev_scene = scene
        setting, angle = _set_of(s.get("set"), ctx)
        ground = (ctx.get("slim_grounds") or {}).get((setting, angle), ctx.get("slim_ground_hint", 0.70))
        typ = s.get("camera") if s.get("camera") in CAMERA_TYPES else "drift"
        fr, to = ZOOM_PRESETS.get(typ, ZOOM_OTHER)[_strength(s.get("strength"))]
        foc = s.get("focus")
        fx, fy = ((float(foc[0]), float(foc[1])) if isinstance(foc, list) and len(foc) >= 2
                  and all(isinstance(v, (int, float)) for v in foc[:2]) else (0.5, 0.5))
        chars = []
        for c in s.get("cast") or []:
            cid = c.get("id")
            y = _number(c.get("y"), ground)
            heading = c.get("heading") if c.get("heading") not in (None, "", KEEP) else "camera"
            acting = [x for x in (parse_acting(t, a, b, log, s, cid) for t in c.get("acting") or []) if x]
            ch = {"id": cid, "pose": c.get("pose") or "standing", "x": _number(c.get("x"), 0.5), "y": y,
                  "scale": _number(c.get("scale"), 1.0), "heading": heading, "acting": acting,
                  "actions": [_expand_action(ac, a, b, y, log, s, cid) for ac in c.get("actions") or []
                              if isinstance(ac, dict)],
                  "speaking": [] if c.get("quiet") else _speaking(cid, a, b, ctx)}
            if c.get("facing") in ("left", "right"):
                ch["facing"] = c["facing"]
            if isinstance(c.get("fidgets"), bool):
                ch["fidgets"] = c["fidgets"]
            chars.append(ch)
        props = []
        for p in s.get("props") or []:
            props.append({"id": p.get("id"), "x": _number(p.get("x"), 0.5), "y": _number(p.get("y"), min(ground, 1.0)),
                          "scale": _number(p.get("scale"), 1.0), "held_by": p.get("held_by") or "",
                          "hand": p.get("hand") or KEEP, "aim": p.get("aim") or "",
                          "enter_t": _rel_time(_number(p.get("t"), 0.0), a, b, log, s, f"prop {p.get('id')}"),
                          "motion": p.get("motion") or "", "heading": p.get("heading") or KEEP})
        if first:
            tin = (scenes.get(scene) or {}).get("transition_in", "cut")
        else:
            tin = "cut" if s.get("cut") else "continuous"
        shot = {"id": s.get("id"), "start": round(a, 3), "end": round(b, 3), "scene": scene, "angle": angle,
                "setting": setting, "framing": s.get("framing") or "medium", "transition_in": tin,
                "camera": {"type": typ, "from": fr, "to": to, "focus_x": round(fx, 3), "focus_y": round(fy, 3),
                           "shake": round(_clamp(_number(s.get("shake"), 0.0), 0.0, 1.0), 3)},
                "characters": chars, "props": props, "fx": list(s.get("fx") or []), "beat": s.get("beat") or "",
                "looking_room": s.get("room") if s.get("room") in LOOKING_ROOM else "ahead",
                "camera_height": s.get("height") if s.get("height") in camera_height.HEIGHTS else "eye"}
        if isinstance(s.get("fidgets"), bool):
            shot["fidgets"] = s["fidgets"]
        # the prop the shot is about (rule storyboard.prop-subjects); "" when none, as the full shape always has it
        shot["about"] = s["about"] if s.get("about") not in (None, "", KEEP) else ""
        if ctx.get("touches_on") and isinstance(s.get("touches"), list) and s["touches"]:
            shot["touches"] = [dict(t) for t in s["touches"] if isinstance(t, dict)]       # seconds from the shot's start
        shots.append(shot)
    emph = [{"id": e.get("id"), "word": e.get("word") or ""} for e in slim.get("emphasis") or [] if isinstance(e, dict)]
    return {"shots": shots, "emphasis": emph}


def _nearest_strength(typ: str, fr: float, to: float) -> str:
    table = ZOOM_PRESETS.get(typ, ZOOM_OTHER)
    return min(CAM_STRENGTHS, key=lambda k: abs(table[k][0] - fr) + abs(table[k][1] - to))


def _heading_of(view, facing, cam: str = "front") -> str | None:
    """The heading that gives an older answer's view and facing from the angle's camera (only for to_slim)."""
    for h in HEADINGS:
        v, f = camera_angles.view_for(h, cam if cam in camera_angles.CAMERAS else "front")
        if v == view and (f is None or f == facing):
            return h
    return None


def _keeps_facing(heading: str | None, cam: str) -> bool:
    """camera_angles keeps the planner's facing (a front or back drawing, mirrored or not)."""
    return camera_angles.view_for(heading or "camera", cam if cam in camera_angles.CAMERAS else "front")[1] is None


def _word_label(line: dict, t: float, words: list[dict], splits: list[float] | None = None) -> str | None:
    """The word of `line` that starts nearest `t` (a split point of the line when one is within 0.6 s, where snapping
    would put it), as a slim answer names it ("word" or "word#n")."""
    a0, a1 = float(line["start"]), float(line["end"])
    inside = [w for w in words if a0 - 0.05 <= float(w["start"]) <= a1]
    if not inside:
        return None
    near = [p for p in splits or [] if a0 < p <= a1 and abs(p - t) <= 0.6]
    if near:
        t = min(near, key=lambda p: abs(p - t))
    w = min(inside, key=lambda x: abs(float(x["start"]) - t))
    label = re.sub(r"^[^\w]+|[^\w]+$", "", w["w"]) or w["w"]
    n = sum(1 for x in inside[:inside.index(w) + 1] if _norm(x["w"]) == _norm(w["w"]))
    return label if n <= 1 else f"{label}#{n}"


def to_slim(data: dict, ctx: dict) -> dict:
    """A full answer in the slim shape, as the slim prompt asks for it (defaults left out). For measuring the answer's
    size, for showing a previous plan to a slim planner, and for the tests (expand_slim(to_slim(x)) plays like x)."""
    idx = ctx["slim_lines"]
    shots = sorted(data.get("shots") or [], key=lambda s: float(s.get("start", 0)))
    out, prev_scene = [], None
    for i, s in enumerate(shots):
        a, b = float(s["start"]), float(s["end"])
        mine = [e for e in idx if e["scene"] == s.get("scene")] or idx
        e = max((e for e in mine if float(e["line"]["start"]) <= a + LINE_SNAP_TOL),
                key=lambda e: float(e["line"]["start"]), default=mine[0])
        row: dict = {"id": s.get("id"), "line": e["n"]}
        if i > 0 and a - float(e["line"]["start"]) > LINE_SNAP_TOL:
            w = _word_label(e["line"], a, ctx["words"], ctx.get("split_points"))
            if w:
                row["word"] = w
        row["set"] = f"{s.get('setting')}/{s.get('angle')}"
        row["framing"] = s.get("framing")
        first = s.get("scene") != prev_scene
        prev_scene = s.get("scene")
        if not first and s.get("transition_in") not in ("continuous", None):
            row["cut"] = True
        cam = s.get("camera") or {}
        typ = cam.get("type") or "drift"
        row["camera"] = typ
        st = _nearest_strength(typ, _number(cam.get("from"), 1.0), _number(cam.get("to"), 1.0))
        if st != "normal":
            row["strength"] = st
        fx, fy = _number(cam.get("focus_x"), 0.5), _number(cam.get("focus_y"), 0.5)
        if not s.get("characters") and (abs(fx - 0.5) > 0.05 or abs(fy - 0.5) > 0.05):
            row["focus"] = [round(fx, 2), round(fy, 2)]
        if _number(cam.get("shake"), 0.0) > 0:
            row["shake"] = round(float(cam["shake"]), 2)
        if s.get("camera_height") not in (None, "eye"):
            row["height"] = s["camera_height"]
        if s.get("looking_room") == "behind":
            row["room"] = "behind"
        row["beat"] = s.get("beat") or ""
        if s.get("fx"):
            row["fx"] = list(s["fx"])
        if s.get("fidgets") is False:
            row["fidgets"] = False
        if s.get("about"):
            row["about"] = s["about"]
        if ctx.get("touches_on") and s.get("touches"):
            row["touches"] = [dict(t) for t in s["touches"]]
        setting, angle = s.get("setting"), s.get("angle")
        ground = (ctx.get("slim_grounds") or {}).get((setting, angle), ctx.get("slim_ground_hint", 0.70))
        cam = (ctx.get("cameras") or {}).get((setting, angle), "front")
        cast = []
        for c in s.get("characters") or []:
            r: dict = {"id": c.get("id"), "x": round(_number(c.get("x"), 0.5), 2),
                       "scale": round(_number(c.get("scale"), 1.0), 2)}
            y = _number(c.get("y"), ground)
            if abs(y - ground) > 0.005:
                r["y"] = round(y, 3)
            if (c.get("pose") or "standing") != "standing":
                r["pose"] = c["pose"]
            h = c.get("heading") if c.get("heading") not in (None, "", KEEP) else _heading_of(
                c.get("view") or "front", c.get("facing"), cam)
            if h not in (None, "camera"):
                r["heading"] = h
            if c.get("facing") == "left" and _keeps_facing(h, cam):
                r["facing"] = "left"
            acts = []
            for ac in c.get("acting") or []:
                t = max(0.0, _number(ac.get("t"), a) - a)
                txt = f"{round(t, 2):g} {ac.get('do')}"
                size, speed = ac.get("size") or AUTO, ac.get("speed") or AUTO
                if size != AUTO or speed == "normal":
                    txt += f" {size}"
                if speed != AUTO:
                    txt += f" {speed}"
                d = _number(ac.get("dur"), _act_dur(ac.get("do") or ""))
                if abs(d - _act_dur(ac.get("do") or "")) > 0.05:
                    txt += f" {round(d, 2):g}s"
                acts.append(txt)
            if acts:
                r["acting"] = acts
            moves = []
            for ac in c.get("actions") or []:
                kind = ac.get("kind")
                m = {"kind": kind, "t": round(max(0.0, _number(ac.get("t"), a) - a), 2)}
                use = {"walk_to": ("x", "y", "dur", "mood"), "turn": ("heading",), "pose_to": ("pose",),
                       "reach": ("hand", "to", "dur", "speed")}.get(kind, ())
                for k in use:
                    v = ac.get(k)
                    if v not in (None, "", KEEP, AUTO) and not (k in ("x", "y", "dur") and v == 0):
                        m[k] = round(v, 3) if isinstance(v, float) else v
                if kind == "turn" and "heading" not in m:
                    h = _heading_of(ac.get("view"), ac.get("facing"), cam)
                    if h:
                        m["heading"] = h
                    elif ac.get("facing") in ("left", "right"):
                        m["facing"] = ac["facing"]
                moves.append(m)
            if moves:
                r["actions"] = moves
            if not c.get("speaking") and _speaking(c.get("id"), a, b, ctx):
                r["quiet"] = True
            if c.get("fidgets") is False:
                r["fidgets"] = False
            cast.append(r)
        row["cast"] = cast
        props = []
        for p in s.get("props") or []:
            r = {"id": p.get("id")}
            held = p.get("held_by") not in (None, "", KEEP)
            if not held:
                r.update(x=round(_number(p.get("x"), 0.5), 2), y=round(_number(p.get("y"), 0.8), 2))
                if abs(_number(p.get("scale"), 1.0) - 1.0) > 0.01:
                    r["scale"] = round(float(p["scale"]), 2)
            else:
                r["held_by"] = p["held_by"]
                if p.get("hand") in HANDS:
                    r["hand"] = p["hand"]
                if p.get("aim") not in (None, "", KEEP):
                    r["aim"] = p["aim"]
            if _number(p.get("enter_t"), a) - a > 0.05:
                r["t"] = round(float(p["enter_t"]) - a, 2)
            if p.get("motion") not in (None, "", KEEP):
                r["motion"] = p["motion"]
            if not held and p.get("heading") not in (None, "", KEEP):
                r["heading"] = p["heading"]
            props.append(r)
        if props:
            row["props"] = props
        out.append(row)
    return {"shots": out, "emphasis": [{"id": e.get("id"), "word": e.get("word")}
                                       for e in data.get("emphasis") or [] if (e.get("word") or "").strip()]}


def slim_problems(slim: dict, ctx: dict, warnings: list | None = None) -> tuple[list[str], list[dict]]:
    """(problems left, prepared shots) of a slim answer once expanded and repaired; ([], shots) when it passes."""
    assign_ids(slim, ctx)
    try:
        return [], check_series(expand_slim(slim, ctx), ctx, warnings=warnings)
    except PlanProblems as e:
        return e.errs, e.shots


def merge_slim(data: dict, fixed: list[dict], targets: list[str] | None = None) -> dict:
    """The slim answer with a retry's shots in place of the ones with the same id (a new id is a new shot). A returned
    shot without an id takes the id of the target that starts on the same line and word, else of the targets in order
    when as many came back."""
    d = copy.deepcopy(data)
    fixed = [copy.deepcopy(s) for s in fixed if isinstance(s, dict)]
    want = [s for s in d.get("shots") or [] if s.get("id") in set(targets or [])]
    free = [s for s in want if s.get("id") not in {f.get("id") for f in fixed}]
    for f in fixed:
        if f.get("id"):
            continue
        same = next((s for s in free if s.get("line") == f.get("line") and s.get("word") == f.get("word")), None)
        if same is not None:
            f["id"] = same["id"]
            free.remove(same)
    if len([f for f in fixed if not f.get("id")]) == len(free):
        for f, s in zip([f for f in fixed if not f.get("id")], free):
            f["id"] = s["id"]
    by_id = {s.get("id"): s for s in fixed if s.get("id")}
    by_id.update({f"new{i}": s for i, s in enumerate(f for f in fixed if not f.get("id"))})
    d["shots"] = [by_id.pop(s.get("id"), s) for s in d.get("shots") or []] + list(by_id.values())
    return d


def slim_fix_vars(base: str, slim: dict, errs: list[str], targets: list[str] | None, ctx: dict,
                  notes: list[str] | None = None) -> dict:
    """fix_vars for a slim answer: the shots in the slim shape, each row with its clip seconds (the problems name clip
    seconds and the full storyboard's fields)."""
    full = {s["id"]: s for s in expand_slim(slim, ctx)["shots"]}
    shots = slim.get("shots") or []
    problems = ("\n".join(f"- {e}" for e in errs) + "".join(f"\n\n{n}" for n in notes or [])
                + "\n\nThe problems name the full storyboard's fields and clip seconds; your answer keeps the short "
                  "form (times in it are seconds from the shot's start).")
    if targets is None:
        return {"base": base, "problems": problems,
                "shots": "Your whole answer:\n\n```json\n" + json.dumps(slim, ensure_ascii=False) + "\n```",
                "ask": "Return the full corrected output (every shot and the emphasis) in the short form, changing only "
                       "what these problems need."}
    want = set(targets)
    show = {i for i, s in enumerate(shots) if s.get("id") in want}
    show |= {j for i in show for j in (i - 1, i + 1) if 0 <= j < len(shots)}

    def when(s):
        f = full.get(s.get("id"))
        return f" ({f['start']:.2f}–{f['end']:.2f} s)" if f else ""
    rows = [("FIX     " if shots[i].get("id") in want else "CONTEXT ") + f"{shots[i].get('id')}{when(shots[i])} "
            + _compact(shots[i]) for i in sorted(show)]
    return {"base": base, "problems": problems,
            "shots": "The shots to fix (FIX), each with the shots next to it (CONTEXT, kept as they are):\n\n"
                     + "\n".join(rows),
            "ask": f"Return only the shots {', '.join(targets)}, each in full and corrected in the short form, with "
                   "their ids. Keep everything about them the problems don't mention. If a fix needs a CONTEXT shot "
                   "changed too, return it as well; a shot you split in two returns both halves, the new one with a new "
                   "id. Every other shot of your answer is kept as it is."}


# ---- planning per scene
SCENE_CALLS_MAX = 4      # config plan_scene_calls_max: at most this many scene calls at once
SCENE_SLACK = 0.25       # config plan_scene_slack: a group of short scenes may run this much longer than the longest


def scene_windows(ctx: dict) -> list[tuple[str, float, float]]:
    """(scene, start, end) in clip seconds: from the scene's first line (0 for the first) to the next scene's."""
    scs = ctx["scenes"]
    out = []
    for i, sc in enumerate(scs):
        end = float(scs[i + 1]["first_start"]) if i + 1 < len(scs) else float(ctx["duration"])
        out.append((sc["id"], float(sc["first_start"]), end))
    return out


def _partition(d: list[float], k: int) -> tuple[float, list[list[int]]]:
    """Split d (in order) into k runs with the smallest longest run: (that length, the runs as index lists)."""
    n = len(d)
    pre = [0.0]
    for x in d:
        pre.append(pre[-1] + x)
    inf = float("inf")
    best = [[inf] * (n + 1) for _ in range(k + 1)]
    cut = [[0] * (n + 1) for _ in range(k + 1)]
    best[0][0] = 0.0
    for g in range(1, k + 1):
        for i in range(g, n + 1):
            for j in range(g - 1, i):
                v = max(best[g - 1][j], pre[i] - pre[j])
                if v < best[g][i] - 1e-9:
                    best[g][i], cut[g][i] = v, j
    runs, i = [], n
    for g in range(k, 0, -1):
        j = cut[g][i]
        runs.insert(0, list(range(j, i)))
        i = j
    return best[k][n], runs


def group_scenes(ctx: dict, calls_max: int = SCENE_CALLS_MAX, slack: float = SCENE_SLACK) -> list[list[str]]:
    """The scene groups planned by one call each (rule: as few calls as keep every group within the longest scene's
    length plus `slack`, or within an even share of the part when that is longer; never more than `calls_max`). The
    longest group is the critical path; more calls than that would not make the plan sooner."""
    win = scene_windows(ctx)
    if not win:
        return []
    d = [max(0.0, b - a) for _, a, b in win]
    target = max(max(d) * (1 + slack), sum(d) / max(1, calls_max))
    top = max(1, min(calls_max, len(d)))
    runs = None
    for k in range(1, top + 1):
        longest, runs = _partition(d, k)
        if longest <= target + 1e-9:
            break
    return [[win[i][0] for i in run] for run in runs]


# the outline: what the scene calls must agree on
_OUT_CAST = _obj({"id": _S, "set": _S, "x": _N, "pose": _S, "heading": _S}, optional=("set", "pose", "heading"))
OUTLINE_SLIM_SCHEMA = _obj({"scenes": _arr(_obj({
    "scene": _S, "shots": _N, "sets": _arr(_S), "camera": _S, "big_moves": _arr(_S), "start": _arr(_OUT_CAST),
    "end": _arr(_OUT_CAST), "notes": _arr(_S)}, optional=("sets", "big_moves", "notes")))})

OUTLINE_TASK = """## Your job now: the outline

This part is planned by {n} directors at the same time, one share of the scenes each ({shares}). Before they start, decide only what has to agree across scenes, for every scene of the part:
- `shots`: about how many shots it gets; `sets`: the "setting/angle" it uses; `camera`: its camera idea in a few words.
- `big_moves`: the reel's few big moves, given where the story peaks ("crash_zoom on L7", "low camera on L12", "orbit on L9", "whip_pan into L4"); a scene without one gets []. The other directors use only the big moves you give their scenes.
- `start` and `end`: who is on screen when the scene starts and when it ends, each with `x`, `pose`, `heading` and `set`. When the next scene goes on in the same place with the same people (no jump in time), its `start` is the scene before's `end`.
- `notes`: what the creator's notes ask of this scene, in the notes' own words: an instruction about one line or moment goes to that line's scene; a shot list that runs across scenes goes to each scene shot by shot; an instruction for the whole part goes to every scene it touches.
{note}
Return only the JSON object: {{"scenes": [{{"scene": "<id>", "shots": 3, "sets": ["<setting>/<angle>"], "camera": "...", "big_moves": [], "start": [{{"id": "<character id>", "x": 0.4, "pose": "standing", "heading": "camera", "set": "<setting>/<angle>"}}], "end": [...], "notes": []}}, ...]}} with every scene in script order."""

SCENE_TASK = """## Your share of the work: {names} (lines L{first}–L{last}, {t0:.2f}–{t1:.2f} s)

This part is planned by several directors at the same time, one share of the scenes each, from one outline; the shots are joined in script order. Write the shots of your scenes only: they cover lines L{first}–L{last}, each scene's first shot starts on its first line, and no shot starts on another share's line. Emphasis: only caption groups {caps} (at most {cap} of them).

The outline of the whole part (your scenes are marked ◀):
{outline}

Keep to it: start and end each of your scenes with the cast where the outline puts it (who, x, pose, heading, set), so the joins with the scenes before and after match; use the big moves it gives your scenes and no other crash_zoom, orbit or whip_pan, and no other low or high camera.
{notes}{previous}
Return only the JSON object: {{"shots": [...your scenes' shots, in order], "emphasis": [...]}}. {once}"""

# On the subscription backend a short planning call often wrote its JSON out as text and then again as the answer
# (3 of 4 scene calls, 27 Nov): about a third more output.
ONCE = "Write the JSON once, as your answer, with no draft of it before."
# The short form names a shot by the line it starts on, and a call that does not think wrote one shot a line (jhaadu-2,
# 27 Nov: 15 shots, four in the first 20 s, against 20 and eight for the full answer). Said plainly, the pace came back
# in three of four stories without the thinking (16-67 s a call).
PACE = ("Plan the rhythm before you write: from the style's motion notes and the rules above, decide how many pictures "
        "each line needs. A line that runs longer than that pace holds two or three shots; start the later ones inside "
        "the line with `word`, each on a new picture (another angle, framing or subject), not the same picture again.")
WHOLE_TASK = ('## Your answer\n\n' + PACE + '\n\nReturn only the JSON object: {"shots": [every shot of the part, in '
              'script order], "emphasis": [...]}. ' + ONCE)

_QUOTE = re.compile(r"[\"“]([^\"”]{3,}?)[\"”]|(?:^|(?<=[\s(:]))['‘]([^'’\n]{3,}?)['’](?=[\s.,;:!?)]|$)")


def note_items(note: str) -> list[str]:
    """The note's instructions: its lines, and each long line's sentences (never split inside a quote)."""
    out = []
    for ln in (note or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if len(ln) <= 240:
            out.append(ln)
            continue
        hide, show = {".": "\x00", "!": "\x01", "?": "\x02"}, {"\x00": ".", "\x01": "!", "\x02": "?"}
        masked = list(ln)
        for m in _QUOTE.finditer(ln):
            for i in range(m.start(), m.end()):
                masked[i] = hide.get(masked[i], masked[i])
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘(])", "".join(masked))
        out += ["".join(show.get(ch, ch) for ch in p).strip() for p in parts if p.strip()]
    return out


def _words(text: str) -> list[str]:
    return [w for w in (_norm(x) for x in str(text).split()) if w]


def route_note(note: str | None, ctx: dict, previous: dict | None = None) -> dict:
    """{"global": [items for every scene], "scenes": {scene: [items]}}: an item that quotes a line (fuzzy, by its
    words), names a scene id or a shot of the previous plan goes to that scene; the rest are general."""
    out: dict = {"global": [], "scenes": {}}
    if not note or not note.strip():
        return out
    lines = [(e["scene"], _words(e["line"].get("hinglish", ""))) for e in ctx["slim_lines"]]
    scene_ids = [sc["id"] for sc in ctx["scenes"]]
    shot_scene = {s.get("id"): s.get("scene") for s in (previous or {}).get("shots") or []}
    for item in note_items(note):
        hit: list[str] = []
        for m in _QUOTE.finditer(item):
            q = _words(m.group(1) or m.group(2) or "")
            if not q:
                continue
            for sc, lw in lines:
                joined = " ".join(lw)
                if " ".join(q) in joined or (len(q) >= 3 and sum(w in lw for w in q) >= 0.8 * len(q)):
                    hit.append(sc)
        toks = set(re.findall(r"[\w.\-~]+", item))
        hit += [sc for sc in scene_ids if sc in toks]
        hit += [shot_scene[t] for t in toks if t in shot_scene and shot_scene[t]]
        hit = list(dict.fromkeys(hit))
        if hit:
            for sc in hit:
                out["scenes"].setdefault(sc, []).append(item)
        else:
            out["global"].append(item)
    return out


def _outline_rows(outline: dict, mine: set) -> str:
    rows = []
    for e in outline.get("scenes") or []:
        rows.append(("◀ " if e.get("scene") in mine else "  ")
                    + json.dumps({k: v for k, v in e.items() if k != "notes"}, ensure_ascii=False,
                                 separators=(",", ":")))
    return "\n".join(rows)


def scene_task(group: list[str], ctx: dict, outline: dict, routed: dict, caps: list[dict],
               previous_slim: dict | None = None) -> str:
    """The task section of one scene call."""
    idx = [e for e in ctx["slim_lines"] if e["scene"] in group]
    win = {sc: (a, b) for sc, a, b in scene_windows(ctx)}
    t0, t1 = win[group[0]][0], win[group[-1]][1]
    mine = [c for c in caps if t0 - 0.01 <= float(c["start"]) < t1 - 0.01]
    notes = list(routed.get("global") or [])
    for sc in group:
        notes += [x for x in (routed.get("scenes") or {}).get(sc, []) if x not in notes]
    for e in outline.get("scenes") or []:
        if e.get("scene") in group:
            notes += [f"({e['scene']}, from the outline) {x}" for x in e.get("notes") or []]
    note_txt = ("\nThe creator's notes for these scenes (follow them exactly; times are clip seconds):\n"
                + "\n".join(f"- {x}" for x in notes) + "\n") if notes else ""
    prev = ""
    if previous_slim:
        ps = [s for s in previous_slim.get("shots") or [] if s.get("id") and any(
            e["n"] == s.get("line") for e in idx)]
        if ps:
            prev = ("\nThe previous version of these scenes (change what the notes ask for and keep everything else as "
                    "it is):\n" + "\n".join(_compact(s) for s in ps) + "\n")
    caps_txt = f"{mine[0]['id']}–{mine[-1]['id']}" if mine else "(none)"
    return SCENE_TASK.format(names=", ".join(f"scene {sc}" for sc in group), first=idx[0]["n"], last=idx[-1]["n"],
                             t0=t0, t1=t1, caps=caps_txt, cap=int(0.4 * len(mine)), outline=_outline_rows(
                                 outline, set(group)), notes=note_txt, previous=prev, once=ONCE)


def boundary_jumps(shots: list[dict]) -> list[dict]:
    """Where a character jumps at a scene boundary that keeps the setting: the last shot of one scene against the first
    of the next, for each character in both (pose, x past 0.25, heading). A dip or fade may be a jump in time."""
    out = []
    for prev, cur in zip(shots, shots[1:]):
        if prev.get("scene") == cur.get("scene") or prev.get("setting") != cur.get("setting"):
            continue
        before = {c["id"]: c for c in prev.get("characters") or []}
        for c in cur.get("characters") or []:
            p = before.get(c["id"])
            if not p:
                continue
            x_end = p.get("x")
            pose_end = p.get("pose") or "standing"
            for ac in p.get("actions") or []:
                if ac.get("kind") == "walk_to" and isinstance(ac.get("x"), (int, float)):
                    x_end = ac["x"]
                if ac.get("kind") == "pose_to" and ac.get("pose"):
                    pose_end = ac["pose"]
            what = []
            if (c.get("pose") or "standing") != pose_end:
                what.append(f"pose {pose_end}->{c.get('pose') or 'standing'}")
            if (cur.get("angle") == prev.get("angle") and isinstance(x_end, (int, float))
                    and isinstance(c.get("x"), (int, float)) and abs(c["x"] - x_end) > 0.25):
                what.append(f"x {x_end:g}->{c['x']:g}")
            if (c.get("heading") or "camera") != (p.get("heading") or "camera"):
                what.append(f"heading {p.get('heading')}->{c.get('heading')}")
            out.append({"at": cur.get("id"), "character": c["id"], "transition": cur.get("transition_in"),
                        "jumps": what})
    return out


def plan_answer_slim(llm: LLM, inp: dict, ctx: dict, cfg: dict, note: str | None = None,
                     previous: dict | None = None, say=print, split: str = "whole") -> tuple[dict, dict]:
    """The storyboard in the slim shape: one call for the whole part (`split` "whole"), or an outline and one call per
    group of scenes at the same time ("scenes"); joined, expanded and repaired in code, then the targeted retries of
    plan_answer, each failing share asked again alone. Returns (the full answer, as plan_answer returns it; what went
    into it: {"shape", "split", "slim", "outline", "groups", "calls", "continuity"}). Raises LLMError when problems
    that must be fixed are left after the retries."""
    from reelgen.llm import CacheGate, LLMError
    slim_ctx(ctx, inp["bible"])
    slim_schema, fix_schema = slim_schemas(ctx)
    kw = dict(model=cfg.get("model_plan", cfg["model_default"]), effort=cfg.get("plan_effort", "medium"),
              max_tokens=64000, priority="critical")
    variables = series_prompt_vars(inp["select"], inp["bible"], inp["part"], inp["lines"], ctx, cfg, numbered=True)
    shared = llm.render_prompt(SLIM_PROMPT, dict(variables, task=""))
    prev_slim = to_slim(previous, ctx) if previous and previous.get("shots") else None
    groups = group_scenes(ctx, int(cfg.get("plan_scene_calls_max", SCENE_CALLS_MAX)),
                          float(cfg.get("plan_scene_slack", SCENE_SLACK))) if split == "scenes" else []
    if len(groups) <= 1:
        groups, split = [[sc["id"] for sc in ctx["scenes"]]], "whole"
    meta: dict = {"shape": "slim", "split": split, "groups": groups, "outline": None, "calls": []}
    gate = CacheGate()

    def call(task: str, schema: dict, **extra) -> dict | None:
        meta["calls"].append("plan")
        try:
            return llm.ask(SLIM_PROMPT, dict(variables, task=task), schema=schema, retries=0, shared=shared,
                           cache_gate=gate, **kw, **extra)
        except LLMError as e:
            if "failed validation" not in str(e):
                raise
            return None

    caps = caption_groups(ctx["words"], cfg)
    state: dict = {"data": None}
    if split == "whole":
        seen: dict = {}

        def check(d: dict) -> None:
            seen["d"] = d
            errs, _ = slim_problems(d, ctx)
            if errs:
                raise PlanProblems(errs, [])
        d = call(WHOLE_TASK, slim_schema, validate=check, note=note,
                 previous=prev_slim if note and prev_slim else None)
        state["data"] = d if d is not None else seen.get("d")
        base = llm.render_prompt(SLIM_PROMPT, dict(variables, task=WHOLE_TASK))
        if note and note.strip():
            from reelgen.llm import NOTE_SECTION, PREVIOUS_SECTION
            base += (PREVIOUS_SECTION.format(previous=json.dumps(prev_slim, ensure_ascii=False, indent=1),
                                             note=note.strip()) if prev_slim else NOTE_SECTION.format(note=note.strip()))
        bases = {0: base}
    else:
        shares = "; ".join(", ".join(g) for g in groups)
        note_txt = (f"\nThe creator's notes on this storyboard:\n\n{note.strip()}\n") if note and note.strip() else ""
        say(f"storyboard: outline, then {len(groups)} scene calls at once ({shares})")
        outline = call(OUTLINE_TASK.format(n=len(groups), shares=shares, note=note_txt), OUTLINE_SLIM_SCHEMA) or {}
        meta["outline"] = outline
        routed = route_note(note, ctx, previous)
        tasks = [scene_task(g, ctx, outline, routed, caps, prev_slim) for g in groups]
        with ThreadPoolExecutor(max_workers=len(groups)) as pool:
            pieces = list(pool.map(lambda t: call(t, slim_schema), tasks))
        meta["pieces"] = [p is not None for p in pieces]
        # a piece that could not be read is asked again once, alone
        for gi, p in enumerate(pieces):
            if p is None:
                pieces[gi] = call(tasks[gi], slim_schema)
        joined = {"shots": [], "emphasis": []}
        log = meta.setdefault("join", [])
        for g, p in zip(groups, pieces):
            for s in (p or {}).get("shots") or []:
                e = {x["n"]: x for x in ctx["slim_lines"]}.get(int(round(_number(s.get("line"), 0))))
                if e is None or e["scene"] not in g:
                    _note(log, "join", s, f"starts on line {s.get('line')!r}, outside its share {', '.join(g)}; dropped")
                    continue
                joined["shots"].append(s)
            joined["emphasis"] += (p or {}).get("emphasis") or []
        state["data"] = joined
        bases = {gi: llm.render_prompt(SLIM_PROMPT, dict(variables, task=t)) for gi, t in enumerate(tasks)}
    if state["data"] is None:
        raise LLMError("s5_plan_slim: the storyboard answer could not be read")
    group_of = {sc: gi for gi, g in enumerate(groups) for sc in g}
    errs: list[str] = []
    opening_asked: dict | None = None
    for _ in range(FIX_ROUNDS):
        errs, prepared = slim_problems(state["data"], ctx)
        if not errs:
            break
        full = expand_slim(state["data"], ctx)
        targets = fix_targets(errs, full, prepared)
        notes = fix_notes(errs, prepared, ctx)
        if targets is None and split == "scenes":
            # a whole-plan problem: a scene nobody covered is asked for again with its share; anything else whole
            missing = [sc for sc in group_of if sc not in {s.get("scene") for s in full["shots"]}]
            if missing:
                for gi in sorted({group_of[sc] for sc in missing}):
                    p = call(scene_task(groups[gi], ctx, meta["outline"] or {}, route_note(note, ctx, previous),
                                        caps, prev_slim), slim_schema)
                    state["data"]["shots"] += (p or {}).get("shots") or []
                continue
        if opening_asked is None:            # the opening's one ask goes with this call, not in a call of its own
            errs, targets, opening_asked = with_opening(errs, targets, full, ctx, "slim")
        say(f"storyboard: {len(errs)} problem(s) left after the code repairs; asking again for "
            + (f"shots {', '.join(targets)}" if targets else "the whole plan"))
        if targets is None:
            whole = bases[0] if split == "whole" else llm.render_prompt(SLIM_PROMPT, dict(variables, task=WHOLE_TASK))
            d = call_fix(llm, kw, slim_fix_vars(whole, state["data"], errs, None, ctx, notes), slim_schema, meta,
                         shared)
            if d and d.get("shots"):
                state["data"] = d
            continue
        sid_scene = {s["id"]: s.get("scene") for s in full["shots"]}
        by_group: dict = {}
        for t in targets:
            by_group.setdefault(group_of.get(sid_scene.get(t), 0), []).append(t)

        def fix_one(item):
            gi, ts = item
            mine = [e for e in errs if (_SHOT_ERR.match(e) and _SHOT_ERR.match(e).group(1) in ts)
                    or (_SCENE_ERR.match(e) and _SCENE_ERR.match(e).group(1) in groups[gi])
                    or any(t in e for t in ts)] or errs
            return ts, call_fix(llm, kw, slim_fix_vars(bases.get(gi, bases[0]), state["data"], mine, ts, ctx, notes),
                                fix_schema, meta, shared)
        with ThreadPoolExecutor(max_workers=len(by_group)) as pool:
            fixed = list(pool.map(fix_one, sorted(by_group.items())))
        for ts, d in fixed:
            if d and d.get("shots"):
                state["data"] = merge_slim(state["data"], d["shots"], ts)
    else:
        errs, prepared = slim_problems(state["data"], ctx)
    if errs and not all(style_rule(e) for e in errs):
        raise LLMError(f"{SLIM_PROMPT}: the storyboard still has problems after {FIX_ROUNDS} retries: " + "\n".join(errs))
    if errs:
        say(f"storyboard: kept with {len(errs)} style warning(s) after {FIX_ROUNDS} retries")
    if opening_limits(ctx) is not None:          # the opening's one targeted retry (rule storyboard.opening-pace)
        whole_base = bases[0] if split == "whole" else llm.render_prompt(SLIM_PROMPT, dict(variables, task=WHOLE_TASK))

        def again(errs_o, targets):
            d = call_fix(llm, kw, slim_fix_vars(whole_base, state["data"], errs_o, targets, ctx), fix_schema,
                         meta, shared)
            return merge_slim(state["data"], d["shots"], targets) if d and d.get("shots") else None

        def accept(d):
            bad, _ = slim_problems(d, ctx, warnings=[])
            return None if bad else expand_slim(d, ctx)
        state["data"], rec = opening_reask(again, accept, state["data"], expand_slim(state["data"], ctx), ctx,
                                           "slim", say=say, asked=opening_asked or None)
        if rec is not None:
            meta["opening"] = rec
    meta["slim"] = state["data"]
    full = expand_slim(state["data"], ctx, meta.setdefault("expand", []))
    try:
        meta["continuity"] = boundary_jumps(check_series(copy.deepcopy(full), ctx, warnings=[]))
    except PlanProblems:
        meta["continuity"] = None
    return full, meta


def call_fix(llm: LLM, kw: dict, vs: dict, schema: dict, meta: dict, shared: str | None = None) -> dict | None:
    """One targeted retry (prompts/s5_plan_fix.md, which starts with the planning prompt: `shared` lets it read the
    cached start); None when its answer can't be read."""
    from reelgen.llm import LLMError
    meta.setdefault("calls", []).append("fix")
    try:
        return llm.ask("s5_plan_fix", vs, schema=schema, retries=0, shared=shared, **kw)
    except LLMError as e:
        if "failed validation" not in str(e):
            raise
        return None


# ---------------------------------------------------------------- off the drawing path: plan, extras, restage
# The storyboard is three pieces (ADR 0049, round two): `plan_series` asks the planner (it can run on the kit's plan
# before every drawing is there: `add_provisional`) and keeps the answer in plan_raw.json; `plan_extras` draws what the
# plan uses and is missing (sets and characters seen from low or high, prop sides) at once; `restage` runs everything
# code does after the answer again on the saved answer with the drawings as they are now, with no model call.
RAW_FILE = "plan_raw.json"           # the planner's answer, with what it was planned on
EXTRAS_FILE = "plan_extras.json"     # what plan_extras drew (or could not) for that answer
SPEC_FILE = "design_spec.json"       # the kit's plan, beside the story's design bible (story_design.SPEC_FILE)
SET_VIEWBOX = [1296, 2304]
# A pose that is not drawn yet stands in with the front's head where drawn poses put it: medians of the drawn poses of
# the 31 kits in work/ on 2026-11-27 (53 sitting, 19 kneeling, 24 lying), in front figure heights: the top of the figure
# above the ground point, the body's width against the front's, the head centre's offset from the ground point.
POSE_STANDIN = {"sitting": {"top": 0.90, "width": 1.33, "head_dx": 0.0},
                "kneeling": {"top": 0.84, "width": 1.20, "head_dx": 0.0},
                "lying": {"top": 0.45, "width": 2.74, "head_dx": -0.29}}
# A view that is not drawn yet has the front's height, head and ground line (reelgen/views.py keeps a view only when
# they match); only its width differs (medians of the same kits' views).
VIEW_WIDTH = {"three_quarter": 0.985, "side": 0.73, "back": 0.99}
# Restaging: a shot changed enough to matter (animation written for its old staging should be written again) when an
# actor, prop or the camera moved more than RESTAGE_MOVE_PX frame pixels, or anything that isn't a position changed
# (pose, view, height, timing past a frame, an action, the cast...).
RESTAGE_MOVE_PX = 60.0
RESTAGE_TIME_S = 1 / 30
_GEO_PX = {"x": 1080.0, "y": 1920.0, "focus_x": 1080.0, "focus_y": 1920.0, "scale": 900.0, "depth_scale": 900.0}
_ZOOM_PX = 960.0                     # a zoom change of 1.0 moves the frame's edge half a frame height
_TIME_KEYS = {"start", "end", "t", "until", "enter_t", "at"}


def kit_spec(job: Job) -> dict:
    """The kit's plan (design_spec.json beside the story's design bible); {} for a job without one."""
    if not job.bible:
        return {}
    try:
        d = json.loads((prop_angles.kit_bible(job).parent / SPEC_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _have(job: Job, rel: str | None) -> bool:
    return bool(rel) and job.path(rel).is_file()


def add_provisional(job: Job, bible: dict, spec: dict) -> dict:
    """Add to `bible` (in memory) what the kit has planned but is not drawn in the job yet, so the planner and staging
    can run before the drawings exist: set angles and props from the kit's plan (`spec`), poses the plan lists, and
    the other angles (views.VIEWS) of every character whose front is drawn (the cast step always draws them). Each
    gets geometry from the plan's numbers or from the front drawing (POSE_STANDIN, VIEW_WIDTH) and `provisional: True`.
    Call it after the front's head was measured (build_ctx). Returns what was added: {"angles": ["setting/angle"],
    "poses": ["id:pose"], "views": ["id@view"], "props": [id]} (empty lists left out)."""
    from reelgen import poses as posemod
    from reelgen import views as viewmod
    out: dict = {"angles": [], "poses": [], "views": [], "props": []}
    settings = {st["id"]: st for st in bible.get("settings") or []}
    for sid, angs in (spec.get("angles") or {}).items():
        st = settings.get(sid)
        if st is None or not isinstance(angs, dict):
            continue
        for name, a in angs.items():
            cur = (st.get("angles") or {}).get(name)
            if (isinstance(cur, dict) and _have(job, cur.get("svg"))) or not isinstance(a, dict) or a.get("ground_y") is None:
                continue
            e = {"viewbox": list(a.get("viewbox") or SET_VIEWBOX), "ground_y": float(a["ground_y"]),
                 "description": a.get("description") or "", "camera": camera_angles.camera_of(name, a),
                 "heights_planned": list(a.get("heights") or []), "provisional": True}
            for k in ("horizon_y", "depth"):
                if a.get(k) is not None:
                    e[k] = a[k]
            if not isinstance(st.get("angles"), dict):
                st["angles"] = {}
            st["angles"][name] = e
            out["angles"].append(f"{sid}/{name}")
    spec_poses = spec.get("poses") or {}
    for c in bible.get("characters") or []:
        if not _have(job, c.get("svg")):
            continue                      # nothing to stand in from: the cast step draws the front first
        head = _head_bbox(c, "standing")
        body = _body_bbox(c, "standing", None)
        (vw, vh), (gx, gy) = pose_geometry(c, "standing")
        fh = max(1.0, gy - min(float(body[1]), float(head[1])))
        if not isinstance(c.get("views"), dict):
            c["views"] = {}
        for v in viewmod.VIEWS:
            cur = c["views"].get(v)
            if isinstance(cur, dict) and _have(job, cur.get("svg")):
                continue
            w = float(body[2]) * VIEW_WIDTH.get(v, 1.0)
            c["views"][v] = {"viewbox": [vw, vh], "ground": [gx, gy], "provisional": True,
                             "rig": {"head_bbox": [float(x) for x in head],
                                     "bbox": [float(body[0]) + (float(body[2]) - w) / 2, float(body[1]), w, float(body[3])]}}
            out["views"].append(f"{c['id']}@{v}")
        stances = set(rigmod.bible_stances(c))
        for pose in spec_poses.get(c["id"]) or []:
            if pose not in POSE_STANDIN or pose in stances:
                continue
            cur = (c.get("poses") or {}).get(pose)
            if isinstance(cur, dict) and _have(job, cur.get("svg")):
                continue
            cat = posemod.POSES.get(pose) or {}
            (pw, ph), (px, py) = cat.get("viewbox") or (600, 900), cat.get("ground") or (300, 880)
            k = POSE_STANDIN[pose]
            top = float(py) - k["top"] * fh
            hw, hh = (float(head[3]), float(head[2])) if pose == "lying" else (float(head[2]), float(head[3]))
            bw = float(body[2]) * k["width"]
            if not isinstance(c.get("poses"), dict):
                c["poses"] = {}
            c["poses"][pose] = {"viewbox": [float(pw), float(ph)], "ground": [float(px), float(py)], "provisional": True,
                                "rig": {"head_bbox": [float(px) + k["head_dx"] * fh - hw / 2, top, hw, hh],
                                        "bbox": [float(px) - bw / 2, top, bw, float(py) - top]}}
            out["poses"].append(f"{c['id']}:{pose}")
    lib = bible.get("props")
    if lib is None or isinstance(lib, dict):
        for pid, p in (spec.get("props") or {}).items():
            cur = (lib or {}).get(pid)
            if (isinstance(cur, dict) and _have(job, cur.get("svg"))) or not isinstance(p, dict):
                continue
            vb = [float(x) for x in (p.get("viewbox") or [100, 100])]
            e = {"name": p.get("name") or pid, "description": p.get("name") or pid.replace("_", " "), "viewbox": vb,
                 "ground": [float(x) for x in (p.get("ground") or [vb[0] / 2, vb[1]])], "provisional": True}
            if (p.get("anchors") or {}).get("grip"):
                e["grip"] = [vb[0] / 2, vb[1] / 2]        # holdable; the drawing says where
            if lib is None:
                lib = bible["props"] = {}
            lib[pid] = e
            out["props"].append(pid)
    return {k: v for k, v in out.items() if v}


def timing_key(lines: list[dict], duration: float) -> str:
    """A short fingerprint of the line times (and length) a plan was made on."""
    rows = sorted((str(ln.get("scene")), str(ln.get("i")), round(float(ln["start"]), 3), round(float(ln["end"]), 3))
                  for ln in lines)
    return hashlib.sha1(json.dumps([rows, round(float(duration), 3)]).encode()).hexdigest()[:16]


def answer_id(data: dict) -> str:
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _inputs(job: Job) -> dict:
    return {"select": job.read_json("select.json"), "part": job.read_json("part.json"), "lines": series_lines(job),
            "wdata": job.read_json("words.json"), "envelope": job.read_json("envelope.json"),
            "bible": job.read_json("bible.json")}


def _ctx(job: Job, cfg: dict, inp: dict, provisional_on: bool) -> dict:
    try:
        return series_ctx(job, cfg, inp["bible"], inp["wdata"], inp["envelope"], inp["part"], inp["lines"],
                          provisional=kit_spec(job) if provisional_on else None)
    except ValueError as e:
        raise StageError(str(e)) from e


def staged_heights(shots: list[dict], ctx: dict, bible: dict) -> dict:
    """What staging stood each low or high shot on (so a drawing that lands later is not shown on a staging made
    without it): {"sets": ["setting/angle@height" drawn from there], "planned_sets": [... staged on set_spec's lines,
    not drawn], "characters": ["id/view@height" drawn from there], "tilted": [... the eye-level figure tilted]}."""
    sets = {st["id"]: st for st in bible.get("settings") or []}
    out: dict = {"sets": set(), "planned_sets": set(), "characters": set(), "tilted": set()}
    for s in shots:
        h = camera_height.height_of(s)
        if h == "eye":
            continue
        a = ((sets.get(s.get("setting")) or {}).get("angles") or {}).get(s.get("angle"))
        key = f"{s.get('setting')}/{s.get('angle')}@{h}"
        out["sets" if camera_height.set_entry(a if isinstance(a, dict) else None, h) else "planned_sets"].add(key)
        for c in s.get("characters") or []:
            bc = (ctx.get("characters") or {}).get(c.get("id"))
            for v in camera_height.shot_views(s, c["id"]):
                e = camera_height.char_entry(bc, v, h) if ctx.get("height_views_on") else None
                rig = (e or {}).get("rig") or {}
                out["characters" if rig.get("head_bbox") and rig.get("bbox") else "tilted"].add(f"{c['id']}/{v}@{h}")
    return {k: sorted(v) for k, v in out.items() if v}


def stage_answer(job: Job, cfg: dict, answer: dict, ctx: dict, inp: dict, extras: dict | None = None,
                 previous: dict | None = None) -> dict:
    """Everything code does after the planner answers, on `answer`: repairs, checks, staging, camera heights (with
    what `extras` drew or could not: a height whose set failed goes back to eye level), prop sides, captions, cards.
    Returns the plan (not written). When the checks fail on this geometry and there is a `previous` plan, its staging
    is kept with those shots at eye level (as when a height could not be drawn) and the problems are listed in
    `restage_problems`; without one the PlanProblems is raised."""
    select, part, lines, bible = inp["select"], inp["part"], inp["lines"], inp["bible"]
    duration = inp["envelope"]["duration"]
    repairs: list[dict] = []
    warnings: list[dict] = []
    heights = copy.deepcopy((extras or {}).get("heights")) or None
    redrawn = bool(heights and (heights.get("drawn") or heights.get("failed_sets")))
    if heights and heights.get("failed_sets"):
        ctx["height_fallback"] = {tuple(k) for k in heights["failed_sets"]}
    problems = None
    try:
        shots = check_series(copy.deepcopy(answer), ctx, log=repairs, warnings=warnings)
    except ValueError as e:
        if not previous or not previous.get("shots"):
            raise
        shots = copy.deepcopy(previous["shots"])
        camera_height.normalize(shots, bool(ctx.get("height_on")) or bool(heights), ctx.get("height_fallback"))
        repairs, warnings = list(previous.get("repairs") or []), list(previous.get("warnings") or [])
        problems = list(getattr(e, "errs", None) or [str(e)])
        if heights:
            heights["restaged"] = " ".join(f"kept the first staging: {e}".split())[:300]
    if heights and redrawn:
        heights["fallback"] = [s["id"] for s in shots if s.get("camera_height_wanted")]
    data = repair_answer(copy.deepcopy(answer), ctx)          # the repaired emphasis for the captions
    # each placement's side of a prop (decision 0034), from the kit's props as plan_extras left them
    prop_angles.apply(shots, json.loads(prop_angles.kit_bible(job).read_text(encoding="utf-8")).get("props") or {})
    groups = caption_groups(ctx["words"], cfg)
    emph = {e["id"]: e["word"] for e in data["emphasis"] if e["word"].strip()}
    captions = [{"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"],
                 "words": [w["w"] for w in g["words"]], "emphasis": emph.get(g["id"])} for g in groups]
    if ctx.get("touches_on"):            # small extras the shot step draws from the set, not a model (rule storyboard.touches)
        stage_touches(shots, ctx, bible, repairs)
    plan = {"mode": "series", "story": job.extra.get("story"), "part": job.extra.get("part"),
            "scenes": [sc["id"] for sc in ctx["scenes"]],
            "fps": cfg.get("fps", 30), "duration": duration, "part_label": select.get("part_label", "PART 1"),
            "title": select.get("title") or bible["story"]["title"], "shots": shots, "captions": captions,
            "cards": plan_cards(part, lines, duration, read_cfg=read_cfg(cfg, ctx.get("strengths"))),
            "template": part.get("template"),
            "beats": beat_times(part, lines),
            "rulebook_version": (cfg.get("rulebook") or {}).get("version") or rulebook.version(),
            "reel_kind": cfg.get("reel_kind")}
    hud = plan_hud(part, lines, plan["cards"], duration)
    if hud:
        plan["hud"] = hud
    if ctx.get("touches_on"):
        plan["touches"] = {"mode": "set", "rule": touches.RULE, "limit": ctx.get("touches_limit")}
    if repairs:                          # what code changed in the planner's answer, so it can be seen and judged
        plan["repairs"] = repairs
    if warnings:                         # style problems accepted after the retries (shot or scene, rule, problem)
        plan["warnings"] = warnings
    props_rep = (extras or {}).get("props")
    if props_rep and any(props_rep.values()):
        plan["prop_angles"] = props_rep
    if heights and (heights.get("drawn") or heights.get("failed")):
        plan["camera_heights"] = heights
    sh = staged_heights(shots, ctx, bible)
    if sh:
        plan["staged_heights"] = sh
    if ctx.get("provisional"):           # staged on the kit's plan where these were not drawn yet
        plan["provisional"] = ctx["provisional"]
    if problems:
        plan["restage_problems"] = problems
    plan["answer_id"] = answer_id(answer)
    return plan_check.attach(plan, ctx, staging_geo(ctx))     # what the frame shows (rule storyboard.plan-check)


def answer_shape(cfg: dict) -> tuple[str, str]:
    """(answer shape, split) from the config: ("full", "whole") by default; `plan_split: scenes` plans in the slim
    shape (the scene calls only speak it)."""
    shape = "slim" if str(cfg.get("plan_answer") or "full") == "slim" else "full"
    split = "scenes" if str(cfg.get("plan_split") or "whole") == "scenes" else "whole"
    return ("slim" if split == "scenes" else shape), split


def plan_series(job: Job, cfg: dict, provisional: bool = False, say=None) -> dict:
    """Ask the planner (with its retries) and stage its answer on the drawings the job has; with `provisional` also
    on what the kit plans but has not drawn yet (add_provisional). Writes plan_raw.json (the answer) and plan.json,
    and drops plan_extras.json (it belonged to the previous answer). Returns the plan."""
    if say is None:
        con = Console()
        say = lambda m: con.print(m, highlight=False)  # noqa: E731
    inp = _inputs(job)
    ctx = _ctx(job, cfg, inp, provisional)
    llm = LLM(cfg, job.llm_dir)
    # the studio's storyboard redo: a note on the current plan ("in shot s3, ..."); the previous shots go with it
    note = (job.extra.get("plan_note") or "").strip() or None
    previous = None
    if note and job.path("plan.json").exists():
        old = job.read_json("plan.json")
        previous = {"shots": old.get("shots") or [], "emphasis": [{"id": c["id"], "word": c.get("emphasis") or ""}
                                                                for c in old.get("captions") or []]}
    shape, split = answer_shape(cfg)
    if shape == "full" and str(cfg.get("shot_touches") or "model") == "set" \
            and scriptgen.rule_on(ctx["strengths"], touches.RULE):
        say("shot_touches: set needs the short-form storyboard (plan_answer: slim); planning without touches")
    more: dict = {}
    if shape == "full":
        meta: dict = {}
        data = plan_answer(llm, series_prompt_vars(inp["select"], inp["bible"], inp["part"], inp["lines"], ctx, cfg),
                           ctx, cfg, note=note, previous=previous, say=say, meta=meta)
    else:
        data, meta = plan_answer_slim(llm, inp, ctx, cfg, note=note, previous=previous, say=say, split=split)
        more = {"shape": meta["shape"], "split": meta["split"], "slim": meta["slim"], "outline": meta["outline"],
                "groups": meta["groups"], "calls": len(meta["calls"]), "continuity": meta.get("continuity")}
    if meta.get("opening"):              # the opening's retry (rule storyboard.opening-pace)
        more["opening"] = meta["opening"]
    job.path(EXTRAS_FILE).unlink(missing_ok=True)
    job.write_json(RAW_FILE, {"id": answer_id(data), "answer": data, "provisional_on": bool(provisional),
                              "provisional": ctx.get("provisional") or {},
                              "timing": timing_key(inp["lines"], inp["envelope"]["duration"]), "note": note, **more})
    plan = stage_answer(job, cfg, data, ctx, inp)
    if more.get("opening"):              # beside the code's repairs; restage keeps it
        plan["opening_retry"] = more["opening"]
    job.write_json("plan.json", plan)
    return plan


def plan_extras(job: Job, cfg: dict, say=None) -> dict:
    """Draw what the plan uses and is missing, into the story's kit, all at once: set angles seen from low or high,
    (rule cast.height-views) characters drawn from below or above, and the sides of props the shots turn (each prop
    looked at first). Brings them into the part's bible. Never raises for a drawing that fails. Writes and returns
    plan_extras.json: {"for": the answer's id, "heights": {"drawn", "failed", "failed_sets"} or None, "props":
    {"looked_at", "drawn", "failed"}, "waiting": [[setting, angle, height]] (its eye-level angle isn't drawn yet: call
    again once it is), "fallback_shots": shots that go back to eye level, "changed": restage should run}. Characters
    from below or above are drawn for every low or high shot, also one whose set then fails (it runs alongside)."""
    if say is None:
        con = Console()
        say = lambda m: con.print(m, highlight=False)  # noqa: E731
    plan = job.read_json("plan.json")
    raw = job.read_json(RAW_FILE) if job.path(RAW_FILE).is_file() else {}
    shots = copy.deepcopy(plan.get("shots") or [])
    st = scriptgen.strengths_of(cfg)
    height_on = scriptgen.rule_on(st, camera_height.RULE)
    views_on = height_on and scriptgen.rule_on(st, camera_height.VIEWS_RULE)
    high = height_on and any(camera_height.height_of(s) != "eye" for s in shots)
    tasks = {"props": lambda: prop_angles.draw(job, cfg, shots, say=say)}
    if high:
        tasks["sets"] = lambda: camera_height.draw_sets(job, cfg, shots, say=say)
        if views_on:
            tasks["views"] = lambda: camera_height.draw_views(job, cfg, shots, say=say)
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futs = {k: pool.submit(f) for k, f in tasks.items()}
        res = {k: f.result() for k, f in futs.items()}
    props_out, pids, _lib = res["props"]
    heights = None
    if high:
        sets = res["sets"]
        heights = {"drawn": list(sets["drawn"]), "failed": dict(sets["failed"]),
                   "failed_sets": [list(k) for k in sets["failed_sets"]]}
        if "views" in res:
            heights["drawn"] += res["views"]["drawn"]
            heights["failed"].update(res["views"]["failed"])
    src = prop_angles.kit_bible(job)
    if src.resolve() != job.path("bible.json").resolve():
        if high and (res["sets"]["needed"] or heights["drawn"]):
            camera_height.refresh(job, src)
        if pids:
            prop_angles._refresh(job, src, pids)
    failed = {tuple(k) for k in (heights or {}).get("failed_sets") or []}
    rep = {"for": raw.get("id"), "heights": heights, "props": props_out,
           "waiting": [list(k) for k in (res["sets"]["waiting"] if high else [])],
           "fallback_shots": [s["id"] for s in shots
                              if (s.get("setting"), s.get("angle"), camera_height.height_of(s)) in failed],
           "changed": bool(any(props_out.values()) or (heights and (heights["drawn"] or heights["failed"])))}
    job.write_json(EXTRAS_FILE, rep)
    return rep


def _leaves(node, path: str = ""):
    """(path, value) of every leaf; list items with an id are keyed by it."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        seen: dict = {}
        for i, v in enumerate(node):
            key = v.get("id") if isinstance(v, dict) and isinstance(v.get("id"), str) else i
            n = seen[key] = seen.get(key, -1) + 1
            yield from _leaves(v, f"{path}[{key}{f'#{n}' if n else ''}]")
    else:
        yield path, node


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def shot_changes(old: list[dict], new: list[dict]) -> dict[str, dict]:
    """{shot id: {"moved_px", "fields", "matters"}} for every shot that differs between two stagings: how far (frame
    px) its actors, props or camera moved, the fields that changed, and whether that is enough to matter
    (RESTAGE_MOVE_PX, or any change that isn't a position; a shot added or removed always matters)."""
    a = {s.get("id"): s for s in old or []}
    b = {s.get("id"): s for s in new or []}
    out: dict[str, dict] = {}
    for sid in dict.fromkeys([*a, *b]):
        if sid not in a or sid not in b:
            out[sid] = {"moved_px": None, "fields": ["added" if sid not in a else "removed"], "matters": True}
            continue
        la, lb = dict(_leaves(a[sid])), dict(_leaves(b[sid]))
        la = {k: v for k, v in la.items() if not k.startswith("touch_frame")}      # what touches.render places by
        lb = {k: v for k, v in lb.items() if not k.startswith("touch_frame")}
        moved, geo, other = 0.0, [], []
        for p in sorted(set(la) | set(lb)):
            if p in la and p in lb:
                x, y = la[p], lb[p]
                if x == y:
                    continue
            else:
                x = y = None
            key = p.rsplit(".", 1)[-1]
            if _num(x) and _num(y):
                d = abs(float(y) - float(x))
                if key in _GEO_PX or (key in ("from", "to") and p.startswith("camera.")):
                    px = d * (_GEO_PX.get(key) or _ZOOM_PX)
                    moved = max(moved, px)
                    if px >= 0.5:
                        geo.append(p)
                    continue
                if key in _TIME_KEYS and d <= RESTAGE_TIME_S:
                    continue
                if d < 1e-6:
                    continue
            other.append(p)
        if not geo and not other:
            continue
        out[sid] = {"moved_px": round(moved, 1), "fields": (geo + other)[:20],
                    "matters": moved > RESTAGE_MOVE_PX or bool(other)}
    return out


def _extras_left(job: Job, cfg: dict, shots: list[dict], extras: dict | None) -> list[str]:
    """Drawings the restaged shots use that the kit has not got and plan_extras has not tried (or is waiting for)."""
    kit = json.loads(prop_angles.kit_bible(job).read_text(encoding="utf-8"))
    bdir = prop_angles.kit_bible(job).parent
    hrep = (extras or {}).get("heights") or {}
    tried = set((hrep.get("failed") or {})) | set(((extras or {}).get("props") or {}).get("failed") or {})
    left = []
    st = scriptgen.strengths_of(cfg)
    if scriptgen.rule_on(st, camera_height.RULE):
        for (sid, a), hs in camera_height.needed_sets(shots, kit.get("settings") or [], bdir).items():
            left += [f"{sid}/{a}/{h}" for h in hs]
        left += [f"{sid}/{a}/{h} (its angle is not drawn yet)"
                 for sid, a, h in camera_height.waiting_sets(shots, kit.get("settings") or [], bdir)]
        if scriptgen.rule_on(st, camera_height.VIEWS_RULE):
            for cid, vs in camera_height.needed_views(shots, kit.get("characters") or [], bdir).items():
                left += [f"{cid}/{v}@{h}" for v, h in vs]
    lib = kit.get("props") or {}
    left += [pid for pid in prop_angles.candidates(shots, lib) if not prop_angles.known(lib.get(pid))]
    for pid, vs in prop_angles.needed(shots, lib).items():
        left += [f"{pid}/{v}" for v in vs]
    return [k for k in dict.fromkeys(left) if k.split(" ")[0] not in tried]


def restage(job: Job, cfg: dict, sync: bool = True) -> dict:
    """Stage the saved answer (plan_raw.json) again with the drawings the part has now, with no model call: everything
    `stage_answer` does, with plan_extras.json's results. With `sync` the part's copy of the kit is brought up to date
    first (s4_bible.sync_kit). Writes plan.json. Raises StageError when there is no saved answer or the part was
    re-timed since (a new voice: plan it again). Returns {"changed": shot_changes(old, new), "redo": the shots whose
    change matters, "provisional": what is still not drawn, "problems": checks that failed on the real geometry (the
    old staging was kept), "extras_left": drawings the shots use that plan_extras has not made}."""
    if not job.path(RAW_FILE).is_file():
        raise StageError(f"{job.id}: no saved storyboard answer ({RAW_FILE}); plan the storyboard first")
    raw = job.read_json(RAW_FILE)
    if sync and job.bible:
        from reelgen.stages import s4_bible
        s4_bible.sync_kit(job)
    inp = _inputs(job)
    if raw.get("timing") and raw["timing"] != timing_key(inp["lines"], inp["envelope"]["duration"]):
        raise StageError(f"{job.id}: the part was re-timed since its storyboard was planned (a new voice); plan it again")
    previous = job.read_json("plan.json") if job.path("plan.json").is_file() else None
    extras = job.read_json(EXTRAS_FILE) if job.path(EXTRAS_FILE).is_file() else None
    if extras and extras.get("for") != raw.get("id"):
        extras = None                      # drawn for another answer
    ctx = _ctx(job, cfg, inp, bool(raw.get("provisional_on")))
    plan = stage_answer(job, cfg, raw["answer"], ctx, inp, extras=extras, previous=previous)
    if raw.get("opening"):
        plan["opening_retry"] = raw["opening"]
    job.write_json("plan.json", plan)
    changes = shot_changes((previous or {}).get("shots") or [], plan["shots"])
    return {"changed": changes, "redo": [sid for sid, c in changes.items() if c["matters"]],
            "provisional": plan.get("provisional") or {}, "problems": plan.get("restage_problems") or [],
            "extras_left": _extras_left(job, cfg, plan["shots"], extras)}


def run_series(job: Job, cfg: dict) -> None:
    """The storyboard step: plan on the drawings the job has, draw what the plan uses and is missing, then stage it
    again on them (only when something was drawn, looked at or failed)."""
    say = Console().print
    t0 = time.time()
    quiet = lambda m: say(m, highlight=False)  # noqa: E731
    plan_series(job, cfg, provisional=False, say=quiet)
    if plan_extras(job, cfg, say=quiet)["changed"]:
        restage(job, cfg, sync=False)
    shots = job.read_json("plan.json")["shots"]

    table = Table(title=f"plan v2 ({time.time() - t0:.0f}s)")
    for col in ("shot", "time", "scene", "in", "angle", "framing", "camera", "characters"):
        table.add_column(col)
    for s in shots:
        cam = s["camera"]
        table.add_row(s["id"], f"{s['start']:.1f}–{s['end']:.1f}", s["scene"], s["transition_in"], s["angle"],
                      s["framing"], f"{cam['type']} {cam['from']}→{cam['to']}",
                      ", ".join(c["id"] for c in s["characters"]) or "-")
    say(table)


def run(job: Job, cfg: dict) -> None:
    if job.extra.get("story"):
        return run_series(job, cfg)
    say = Console().print
    select = job.read_json("select.json")
    wdata = job.read_json("words.json")
    envelope = job.read_json("envelope.json")
    bible = job.read_json("bible.json")
    duration = envelope["duration"]
    words = wdata["words"]
    groups = caption_groups(words, cfg)
    ctx = build_ctx(job, cfg, bible, words, envelope)
    if duration > cfg.get("plan_act_max", 40):
        return run_long(job, cfg, select, wdata, bible, duration, ctx)

    def check(data: dict) -> None:
        data = dict(data, shots=fit_heads(repair_shots(snap_shots(data["shots"], words, duration)), ctx))
        validate_plan(data, ctx)

    t0 = time.time()
    llm = LLM(cfg, job.llm_dir)
    data = llm.ask("s5_plan", _prompt_vars(select, wdata, bible, duration, groups, cfg), schema=PLAN_SCHEMA,
                   model=cfg.get("model_plan", cfg["model_default"]), effort=cfg.get("plan_effort", "medium"), max_tokens=64000,
                   validate=check, retries=2)
    shots = fit_heads(repair_shots(snap_shots(data["shots"], words, duration)), ctx)
    emph = {e["id"]: e["word"] for e in data["emphasis"] if e["word"].strip()}
    captions = [{"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"],
                 "words": [w["w"] for w in g["words"]], "emphasis": emph.get(g["id"])} for g in groups]
    plan = {"fps": cfg.get("fps", 30), "duration": duration, "part_label": select.get("part_label", "PART 1"),
            "title": bible["story"]["title"], "shots": shots, "captions": captions}
    job.write_json("plan.json", plan)

    table = Table(title=f"plan ({time.time() - t0:.0f}s)")
    for col in ("shot", "time", "setting", "framing", "camera", "characters"):
        table.add_column(col)
    for s in shots:
        cam = s["camera"]
        table.add_row(s["id"], f"{s['start']:.1f}–{s['end']:.1f}", s["setting"], s["framing"],
                      f"{cam['type']} {cam['from']}→{cam['to']}", ", ".join(c["id"] for c in s["characters"]) or "-")
    say(table)
