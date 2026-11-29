"""Series-mode staging: simulate where every actor really is over each DOM group (a host shot plus the `continuous`
shots merged into it, as composer.shot_groups merges them) and fix the plan deterministically.

Why: the renderer places an actor once per group (from its first entry) and then only plays walks, turns and pose
changes, so a continuous shot's own x/y are ignored; the old per-shot head fit checked those ignored positions and
never where a walk ends. On the lucknow slice that left a kneeling Mohit at Kavita's feet under the captions, a body
cut by the frame edge, and a "close-up" at 1.1x of two small far-apart figures.

What it does, per group:
1. a character who kneels while another lies in the same shot kneels at her head, facing her (its walk ends there,
   or it starts there);
2. every head stays inside the head band and inside the frame, and at least BODY_VISIBLE of every body stays in the
   frame, at every key moment (each shot start, after each walk, turn and pose change) under the shot's real camera
   states (mirrors kit.js camState), by moving the group up/down, sliding one character or one walk end sideways,
   or shrinking;
3. close-ups and mediums aim the camera at the shot's characters and zoom as far as the band and frame allow
   (close-ups up to 1.8x, mediums no further than planned);
4. continuous shots' entries are rewritten to the simulated positions, so the validators check what will be on screen.

Staging (principle 3 of docs/animation-principles.md, decision 0039), switched on by `opts` (rules
storyboard.looking-room and storyboard.depth-scale):
- each shot gets its main subject (`shot["subject"]`, `acting.main_subject`: the quoted speaker, else the line's
  subject, else the shot's actor);
- composition: the cast of a group's first framed shot slides sideways together (keeping the planner's blocking) so
  its main subject's face lands on a third, or on the centre when it is alone and faces the camera; a face turned to a
  side sits on the third behind its gaze, so the space opens ahead of it (looking room), unless the shot marks
  `looking_room: "behind"` (something comes from behind); anyone else facing a near edge slides in when there is
  room; close-ups and mediums aim the camera so the subject lands there too;
- depth: on a deep set (an angle with a ground line or a horizon) a character standing further back than the front one
  is no bigger than the ground's perspective allows (with no horizon drawn, an eye-level camera); flat sets unchanged.

Geometry comes from a callback geo(cid, pose, view) -> {"ground": (gx, gy), "head": [x, y, w, h], "body": [x, y, w, h]}
in the drawing's viewBox units (scale 1 = 1 unit per frame px).
"""
from __future__ import annotations

import copy
import itertools
import re
from typing import Callable

from reelgen import acting as actmod
from reelgen import camera_height

W, H = 1080.0, 1920.0
HEAD_TOP, HEAD_BOT = 260.0, 990.0
SIDE_MARGIN = 16.0
BODY_VISIBLE = 0.85
SCALE_MIN = 0.4        # the smallest scale a plan may use (s5_plan checks 0.4-3.0): staging never shrinks below it
CLASH_REPORT = 0.2     # two upright bodies still overlapping by more than this share of the narrower one: a problem
ZOOM_LIMIT = {"close_up": 1.8, "medium": 1.35,
              # the framing pass's ceiling (rule storyboard.framing-sizes, framing_zoom_max); listed here so the plan
              # check's zoom range (max of these values) admits it. No framing word is called "framing".
              "framing": 3.0}
PUSH = 0.15                      # a framed push-in starts this much wider than it ends
CRASH = 0.35                     # a crash zoom with no real range punches in by this much (kit motion_crash_amount)
ORBIT_ZOOM = 1.12                # an orbit zooms at least to this (kit motion_orbit_zoom)
ORBITS = ("orbit_left", "orbit_right")
FRAMED = ("push_in", "pull_out", "drift", "static", "crash_zoom", "whip_pan", *ORBITS)   # types _frame_subjects re-aims
EPS = 1e-3
IDENTITY = (1.0, W / 2, H / 2, 0.0, 0.0)

# principle 3 (decision 0039): the rulebook's settings (rules storyboard.looking-room, storyboard.depth-scale) override
COMPOSE_DEFAULTS: dict = {
    "staging_third": 0.333,         # where the thirds lie, as a share of the frame width from each side
    "staging_compose_shift": 0.18,  # the furthest staging slides a shot's cast sideways to compose it (share of W)
    "staging_look_room": 0.4,       # a face turned to a side keeps at least this share of the frame ahead of it
    "staging_depth_tol": 0.02,      # a ground point this far (share of H) behind the front one is further back
    "staging_horizon_eye": 1.0,     # no horizon drawn: it sits at this share of the front actor's eye height (eye level)
}
LOOKING = ("three_quarter", "side")     # drawings that look to the side they face

# closer framing (rule storyboard.framing-sizes): the size a close-up or medium shot gives its main subject. Faces are
# measured brows-top to mouth-bottom (`geo(...)["face"]`, else estimated from the head box), as a share of H.
FRAMING_RULE = "storyboard.framing-sizes"
FRAMING_DEFAULTS: dict = {
    "framing_close_face": 0.20,      # close-up: the subject's face (brows to mouth) as a share of the frame height
    "framing_medium_face": 0.10,     # medium with one person
    "framing_medium_face_2": 0.085,  # medium with two people
    "framing_medium_face_3": 0.075,  # medium with three or more
    "framing_medium_cut": 0.8,       # medium: the frame's lower edge cuts a standing subject at this share of its height
    "framing_floor_max": 0.03,       # medium: at most this much floor (share of H) left under the subject's feet
    "framing_zoom_max": 3.0,         # the most the camera zooms into a set angle for a framed shot
    "framing_face_top": 0.07,        # no face above this line (share of H): the platform's top band
    "framing_face_bottom": 0.515,    # no face below this line (share of H): the caption band starts under it
    "framing_eye_close": 0.33,       # close-up: where the subject's face centre lands (share of H)
    "framing_eye_medium": 0.30,      # medium: the same
    "framing_listener_in": 0.67,     # a listener's head counts as in the frame with this share of its width inside
    "framing_lying_in": 0.85,        # a lying listener counts as in with this share of its BODY's width inside: its
                                     # head is one end of a long shape and alone doesn't read as a person (Do Maa, 29 Nov)
    "framing_listener_out": 0.12,    # ... and as out of it with at most this share inside (anything between is a half face)
    "framing_listener_slide": 0.12,  # a still listener in a medium may slide this far (share of W) towards the subject
}
# a prop as a shot's subject (rule storyboard.prop-subjects): framed by its drawn box, kept clear of people, and a prop
# too big for a hand standing beside its holder instead (reelgen/prop_staging.py)
PROPS_RULE = "storyboard.prop-subjects"
PROP_DEFAULTS: dict = {
    "prop_close_height": 0.40,       # a close-up of a prop: its drawn height as a share of the frame height
    "prop_medium_height": 0.22,      # a medium shot about a prop: the same
    "prop_centre_y": 0.32,           # where a subject prop's middle lands (share of H), clear of the captions
    "prop_clear_slide": 0.15,        # people may step this far (share of W) off a subject prop to keep it in view
    "prop_hand_max_area": 0.8,       # a held prop drawn bigger than this share of its holder's body box stands on the ground
    "prop_beside_overlap": 0.2,      # ... beside the holder, overlapping the holder's body box by this share of its width
}
# a close insert on a part of a character (`shot.about` = "<character id>:<feet|hands|eyes>"): the camera, never the
# people, is aimed so the part's measured box fills this share of the frame height (settings override, like the others)
INSERT_PARTS = ("feet", "hands", "eyes")
INSERT_DEFAULTS: dict = {
    "insert_part_share": 0.30,       # feet and hands as a share of the frame height
    "insert_eyes_share": 0.22,       # the eyes
}
PROP_BOTTOM = 0.85                   # a subject prop's drawing stays above the platform's bottom band (share of H)
FACE_EST = (0.40, 0.82)              # no measured face: brows top and mouth bottom as shares of the head box, from the top
FACE_ABOVE, FACE_BELOW = 0.30, 0.35  # the forehead and the chin round the brows-to-mouth box (shares of its height)

Geo = Callable[[str, str, str], dict]


def options(cfg: dict | None = None, compose: bool = True, depth: bool = True, height: bool = False,
            walk_depth: bool = False, framing: bool | None = None, prop_subjects: bool | None = None) -> dict:
    """The staging options for `stage`: the composition and depth numbers (the config's, else the defaults), the camera
    height and walk depth numbers (decision 0041), the framing sizes, and which of the five run. `framing` None: on
    while the config's rulebook has storyboard.framing-sizes in force for its kind of reel (a config without a reel
    kind, as tests pass, leaves it off)."""
    o = {k: float((cfg or {}).get(k, v)) for k, v in COMPOSE_DEFAULTS.items()}
    o.update(camera_height.numbers(cfg))
    o.update({k: float((cfg or {}).get(k, v)) for k, v in FRAMING_DEFAULTS.items()})
    o.update({k: float((cfg or {}).get(k, v)) for k, v in PROP_DEFAULTS.items()})
    o.update({k: float((cfg or {}).get(k, v)) for k, v in INSERT_DEFAULTS.items()})
    o.update(compose=bool(compose), depth=bool(depth), height=bool(height), walk_depth=bool(walk_depth),
             framing=framing_on(cfg) if framing is None else bool(framing),
             prop_subjects=rule_in_force(cfg, PROPS_RULE) if prop_subjects is None else bool(prop_subjects))
    return o


def framing_on(cfg: dict | None) -> bool:
    """Whether the closer framing runs for this config: its rule is in force in the config's rulebook (the newest
    published one when the config carries none) for the config's kind of reel."""
    return rule_in_force(cfg, FRAMING_RULE)


def rule_in_force(cfg: dict | None, rid: str) -> bool:
    """Whether a staging rule is in force in the config's rulebook for its kind of reel (a config without a reel kind,
    as tests pass, has none)."""
    if not cfg or "reel_kind" not in cfg:
        return False
    from reelgen import scriptgen                 # late: scriptgen pulls in the LLM wrapper
    return scriptgen.rule_on(scriptgen.strengths_of(cfg), rid)


# ---------------------------------------------------------------- camera (mirror of kit.js camState)
def cam_states(cam: dict | None) -> list[tuple[float, float, float, float, float]]:
    """[(scale, origin_x, origin_y, tx, ty)] for the a and b ends of a shot's camera move, in frame px.
    screen = origin + (p - origin) * scale + (tx, ty)."""
    c = cam or {}
    typ = c.get("type") or "static"
    fr = float(c.get("from", 1.0))
    to = float(c.get("to", fr))
    fx, fy = float(c.get("focus_x", 0.5)) * W, float(c.get("focus_y", 0.5)) * H
    lo, hi = min(fr, to), max(fr, to)
    if typ == "push_in":
        hi = lo + 0.08 if hi - lo < 0.01 else hi
        return [(lo, fx, fy, 0, 0), (hi, fx, fy, 0, 0)]
    if typ == "pull_out":
        hi = lo + 0.08 if hi - lo < 0.01 else hi
        return [(hi, fx, fy, 0, 0), (lo, fx, fy, 0, 0)]
    if typ in ("pan_left", "pan_right"):
        s = max(hi, 1.1)
        amt = (s - 1) * W / 2 * 0.8
        a = -amt if typ == "pan_left" else amt
        return [(s, W / 2, H / 2, a, 0), (s, W / 2, H / 2, -a, 0)]
    if typ in ("tilt_up", "tilt_down"):
        s = max(hi, 1.1)
        amt = (s - 1) * H / 2 * 0.8
        a = -amt if typ == "tilt_up" else amt
        return [(s, W / 2, H / 2, 0, a), (s, W / 2, H / 2, 0, -a)]
    if typ in ("drift", "whip_pan"):               # a whip_pan drifts once it has landed
        if hi - lo < 0.01:
            lo, hi = 1.04, 1.06
        return [(lo, fx, fy, -14, 6), (hi, fx, fy, 14, -6)]
    if typ == "crash_zoom":
        hi = lo + CRASH if hi - lo < 0.1 else hi
        return [(lo, fx, fy, 0, 0), (hi, fx, fy, 0, 0)]
    if typ in ORBITS:
        return [(max(lo, ORBIT_ZOOM), fx, fy, 0, 0), (max(hi, ORBIT_ZOOM), fx, fy, 0, 0)]
    return [(fr, fx, fy, -4, 0), (fr * 1.01, fx, fy, 4, 0)]          # static: 1% drift


def cam_at(shot: dict, t: float) -> tuple:
    """The camera state at time t in a shot: a -> b eased power2.inOut over the shot, as the kit tweens it."""
    a, b = cam_states(shot.get("camera"))
    dur = max(EPS, shot["end"] - shot["start"])
    p = min(1.0, max(0.0, (t - shot["start"]) / dur))
    e = 2 * p * p if p < 0.5 else 1 - (-2 * p + 2) ** 2 / 2
    return tuple(x + (y - x) * e for x, y in zip(a, b))


def on_screen(box: list[float], cs: tuple) -> list[float]:
    s, ox, oy, tx, ty = cs
    return [ox + (box[0] - ox) * s + tx, oy + (box[1] - oy) * s + ty,
            ox + (box[2] - ox) * s + tx, oy + (box[3] - oy) * s + ty]


# ---------------------------------------------------------------- boxes
def frame_box(part: list[float], ground: tuple, st: dict) -> list[float]:
    """[left, top, right, bottom] in frame px (before the camera) of a viewBox box [x, y, w, h] for an actor whose
    ground point sits at (x*W, y*H); facing left mirrors the drawing about its ground point (composer .flip)."""
    gx, gy = float(ground[0]), float(ground[1])
    X, Y, sc = st["x"] * W, st["y"] * H, st["scale"]
    if st.get("facing") == "left":
        left = X - (part[0] + part[2] - gx) * sc
    else:
        left = X - (gx - part[0]) * sc
    top = Y - (gy - part[1]) * sc
    return [left, top, left + part[2] * sc, top + part[3] * sc]


# ---------------------------------------------------------------- groups and simulation
def groups_of(shots: list[dict]) -> list[list[dict]]:
    """Same grouping as composer.shot_groups: a continuous shot with the previous shot's setting, angle and camera
    height joins it (a new height is a new drawing of the place, so it starts a group)."""
    out: list[list[dict]] = []
    for s in shots:
        prev = out[-1][-1] if out else None
        if (s.get("transition_in") == "continuous" and prev is not None and prev.get("setting") == s.get("setting")
                and prev.get("angle") == s.get("angle")
                and camera_height.height_of(s) == camera_height.height_of(prev)):
            out[-1].append(s)
        else:
            out.append([s])
    return out


def _kind(a: dict) -> str | None:
    return a.get("kind") or a.get("do")


def _norm(entry: dict) -> tuple[str, str, str]:
    return (entry.get("view") or "front", entry.get("pose") or "standing",
            "left" if entry.get("facing") == "left" else "right")


def simulate(group: list[dict], cid: str) -> list[dict]:
    """Key states of one actor over a group: [{"t", "shot" (index in group), "x", "y", "scale", "view", "pose",
    "facing", "src": ("start", None) | ("walk", action dict)}] at each shot start and after each action."""
    states: list[dict] = []
    cur = None
    first_scale = 1.0
    for si, s in enumerate(group):
        entry = next((c for c in s.get("characters", []) if c.get("id") == cid), None)
        if entry is None:
            continue
        view, pose, facing = _norm(entry)
        if cur is None:
            first_scale = float(entry["scale"])
            cur = {"x": float(entry["x"]), "y": float(entry["y"]), "scale": float(entry["scale"]), "view": view,
                   "pose": pose, "facing": facing, "src": ("start", entry)}
        else:
            cur = dict(cur, view=view, pose=pose, facing=facing)      # an entry that differs is an implicit change
        mine = [dict(cur, t=s["start"], shot=si)]
        # by the time the state is reached (a walk: when it arrives); a walk first when things coincide, so a
        # turn or kneel at the arrival time happens where he arrived (15.661 vs 15.661000000000001 once didn't)
        acts = sorted((a for a in entry.get("actions") or [] if isinstance(a.get("t"), (int, float))),
                      key=lambda a: (round(a["t"] + (a.get("dur") or 0) if _kind(a) == "walk_to" else a["t"], 3),
                                     0 if _kind(a) == "walk_to" else 1))
        begins = []
        for a in acts:
            k = _kind(a)
            if k == "walk_to" and a.get("x") is not None and a.get("y") is not None:
                ds = a.get("depth_scale")
                # a walk into the distance (or towards us) ends at a new size; a walk without one is the base size
                cur = dict(cur, x=float(a["x"]), y=float(a["y"]), src=("walk", a),
                           scale=first_scale * float(ds) if isinstance(ds, (int, float)) and not isinstance(ds, bool)
                           else first_scale)
                t = round(a["t"] + float(a.get("dur") or 0), 3)
            elif k == "turn":
                cur = dict(cur, view=a.get("view") or cur["view"],
                           facing=a.get("facing") if a.get("facing") in ("left", "right") else cur["facing"])
                t = a["t"]
            elif k == "pose_to" and a.get("pose"):
                cur = dict(cur, pose=a["pose"])
                t = a["t"]
            else:
                continue
            begins.append(a["t"])
            mine.append(dict(cur, t=t, shot=si))
        # each state lasts until the next change starts (a walk starts moving at its t, not at its end)
        for i, stt in enumerate(mine):
            nxt = begins[i] if i < len(begins) else s["end"]
            stt["until"] = max(stt["t"], min(nxt, s["end"]))
        states += mine
    return states


def _cast(group: list[dict]) -> list[str]:
    seen: list[str] = []
    for s in group:
        for c in s.get("characters", []):
            if c.get("id") not in seen:
                seen.append(c["id"])
    return seen


def _sources(group: list[dict], cid: str) -> list[dict]:
    """Every dict that holds a position of this actor: its first entry and its walk_to actions."""
    out = []
    first = True
    for s in group:
        for c in s.get("characters", []):
            if c.get("id") != cid:
                continue
            if first:
                out.append(c)
                first = False
            out += [a for a in c.get("actions") or [] if _kind(a) == "walk_to" and a.get("x") is not None]
    return out


# ---------------------------------------------------------------- 0. walk upright
def _walk_upright(group: list[dict]) -> None:
    """A walk while kneeling or sitting slides the drawing along the ground. Stand up for it and take the pose
    when the walk ends (the plan often writes the end pose in the entry and a walk in the same shot)."""
    prev_pose: dict[str, str] = {}
    for s in group:
        for e in s.get("characters", []):
            cid = e["id"]
            acts = e.setdefault("actions", [])
            walks = sorted((a for a in acts if _kind(a) == "walk_to" and a.get("x") is not None), key=lambda a: a["t"])
            pose = e.get("pose") or "standing"
            if walks and pose in ("kneeling", "sitting") and prev_pose.get(cid, "standing") == "standing":
                last = walks[-1]
                arrive = round(min(s["end"] - 0.05, last["t"] + float(last.get("dur") or 0)), 3)
                e["pose"] = "standing"
                if not any(_kind(a) == "pose_to" and a.get("pose") == pose and a["t"] >= last["t"] for a in acts):
                    acts.append({"kind": "pose_to", "t": arrive, "dur": None, "x": None, "y": None, "view": None,
                                 "facing": None, "pose": pose})
            for a in acts:                    # a pose change that lands mid-walk waits for the walk to end
                if _kind(a) == "pose_to" and a.get("pose") in ("kneeling", "sitting"):
                    for w in walks:
                        end = w["t"] + float(w.get("dur") or 0)
                        if w["t"] - EPS <= a["t"] < end - EPS:
                            a["t"] = round(min(s["end"] - 0.05, end), 3)
            poses = [a["pose"] for a in sorted(acts, key=lambda a: a["t"]) if _kind(a) == "pose_to" and a.get("pose")]
            prev_pose[cid] = poses[-1] if poses else (e.get("pose") or "standing")


# ---------------------------------------------------------------- 1. kneel at the head of someone lying
def _kneel_pairs(s: dict, sims: dict, geo: Geo) -> list[tuple[str, dict, str, dict, list[float]]]:
    """(kneeler, its kneeling state, the one lying, her lying state, her head's frame box) for each person lying in
    shot `s` and the one who kneels at her head: of those kneeling in the shot and not taken yet, the one nearest her
    head. One kneeler a head: two kneelers sent to one head stood on each other (namak p1s2_c, 2026-11-27, asked
    twice)."""
    ids = [c["id"] for c in s.get("characters", [])]
    kneels = {}
    for a_id in ids:
        kneel = next((st for st in sims[a_id] if st["pose"] == "kneeling"), None)
        if kneel is not None:
            kneels[a_id] = [st for st in sims[a_id] if abs(st["t"] - kneel["t"]) < EPS][-1]
    out = []
    for b_id in ids:
        b = next((st for st in sims[b_id] if st["pose"] == "lying"), None)
        free = [a for a in kneels if a != b_id and a not in {p[0] for p in out}]
        if b is None or not free:
            continue
        gb = geo(b_id, "lying", b["view"])
        hb = frame_box(gb["head"], gb["ground"], b)
        hx = (hb[0] + hb[2]) / 2
        a_id = min(free, key=lambda a: abs(kneels[a]["x"] * W - hx)) if len(free) > 1 else free[0]
        out.append((a_id, kneels[a_id], b_id, b, hb))
    return out


def _anchored(group: list[dict], geo: Geo) -> set[str]:
    """Who kneels at someone's head somewhere in the group (`_kneel_pairs`)."""
    out: set[str] = set()
    for s in group:
        ids = [c["id"] for c in s.get("characters", [])]
        if len(ids) < 2:
            continue
        sims = {cid: [st for st in simulate(group, cid) if group[st["shot"]] is s] for cid in ids}
        out |= {p[0] for p in _kneel_pairs(s, sims, geo)}
    return out


def _place_kneelers(group: list[dict], geo: Geo) -> None:
    for s in group:
        ids = [c["id"] for c in s.get("characters", [])]
        if len(ids) < 2:
            continue
        sims = {cid: [st for st in simulate(group, cid) if group[st["shot"]] is s] for cid in ids}
        for a_id, kneel, b_id, b, hb in _kneel_pairs(s, sims, geo):
            hx = (hb[0] + hb[2]) / 2
            side = 1.0 if hx >= b["x"] * W else -1.0               # which end of her body the head is at
            ga = geo(a_id, "kneeling", kneel["view"])
            body_w = ga["body"][2] * kneel["scale"]
            # kneel at her shoulder (just on the body side of the head), facing her head, his reaching arm over
            # her face; a spot past the head put a wide kneeling drawing off-frame and fought the frame fit
            facing = "right" if side > 0 else "left"
            ty = round(b["y"] - 0.004, 4)                       # just behind her, on her ground line
            tx_px = hx - side * 0.12 * body_w
            box = frame_box(ga["body"], ga["ground"], {"x": tx_px / W, "y": ty, "scale": kneel["scale"],
                                                      "facing": facing})
            if box[0] < 0:
                tx_px -= box[0]
            elif box[2] > W:
                tx_px -= box[2] - W
            tx = min(0.98, max(0.02, tx_px / W))
            if abs(tx - kneel["x"]) < 0.02 and abs(ty - kneel["y"]) < 0.01 and kneel["facing"] == facing:
                continue
            _move_kneel(group, s, a_id, kneel, round(tx, 4), ty, facing)


def _move_kneel(group, s, a_id, kneel, tx, ty, facing):
    entry = next(c for c in s["characters"] if c["id"] == a_id)
    acts = entry.setdefault("actions", [])
    pose_act = next((a for a in acts if _kind(a) == "pose_to" and a.get("pose") == "kneeling"), None)
    tk = pose_act["t"] if pose_act else s["start"]
    walk = None
    for a in acts:
        if _kind(a) == "walk_to" and a.get("x") is not None and a["t"] <= tk + EPS:
            walk = a
    src = kneel["src"]
    if walk is not None:
        walk["x"], walk["y"] = tx, ty
        arrive = round(walk["t"] + float(walk.get("dur") or 0), 3)
        if pose_act is not None and pose_act["t"] < arrive:
            tk = pose_act["t"] = min(arrive, round(s["end"] - 0.05, 3))   # kneel once he gets there
    elif pose_act is None and src[0] == "start" and src[1] is entry:
        entry["x"], entry["y"] = tx, ty                       # kneeling from the start: start there
    elif pose_act is None and src[0] == "walk":
        src[1]["x"], src[1]["y"] = tx, ty
    else:
        # walk there first (about 450 px/s), then kneel; _walk_upright stands him up for the walk
        dist = abs(tx - kneel["x"]) * W
        dur = min(max(0.6, dist / 450.0), max(0.3, s["end"] - s["start"] - 0.4))
        t0 = max(s["start"], tk - dur)
        tk = min(s["end"] - 0.05, t0 + dur)
        if pose_act is not None:
            pose_act["t"] = round(tk, 3)
        acts.append({"kind": "walk_to", "t": round(t0, 3), "dur": round(tk - t0, 3), "x": tx, "y": ty,
                     "view": None, "facing": None, "pose": None})
    for a in acts:                       # a turn placed at the old kneel time moves with it
        if _kind(a) == "turn" and a.get("facing") == facing and walk is not None and a["t"] < tk - EPS \
                and a["t"] >= walk["t"]:
            a["t"] = tk
    if kneel["facing"] != facing:
        if pose_act is None and src[1] is entry:
            entry["facing"] = facing
        elif not any(_kind(a) == "turn" and a.get("facing") == facing and abs(a["t"] - tk) < EPS for a in acts):
            acts.append({"kind": "turn", "t": round(tk, 3), "dur": None, "x": None, "y": None, "view": None,
                         "facing": facing, "pose": None})


def _same_depth(group: list[dict], geo: Geo, tol: float = 0.04, margin: float = 8.0,
                min_shrink: float = 0.6) -> None:
    """In a shot with someone lying down, the upright people in it stand at her depth, just behind her. If a head
    wouldn't clear the top of the frame there (under that shot's camera), the whole cast of the group shrinks
    together (they are further back, so smaller), down to `min_shrink`; past that he stands as close to her depth
    as his head allows. One standing on the front ground line while the head fit had lifted her far back read as
    her floating at his chest (lucknow Part 1, the reveal)."""
    for si, s in enumerate(group):
        ids = [c["id"] for c in s.get("characters", [])]
        sims = {cid: [x for x in simulate(group, cid) if x["shot"] == si] for cid in ids}
        lying = [x for cid in ids for x in sims[cid] if x["pose"] == "lying"]
        if not lying:
            continue
        ly = lying[0]["y"]
        target = round(ly - 0.01, 4)
        for cid in ids:
            for x in sims[cid]:
                if x["pose"] == "lying" or abs(x["y"] - target) <= tol:
                    continue
                g = geo(cid, x["pose"], x["view"])
                up = g["ground"][1] - g["head"][1]            # ground to head top, viewBox units
                cams = {cam_at(s, x["t"]), cam_at(s, x["until"]), IDENTITY}
                Y = target * H
                # largest scale whose head top stays >= HEAD_TOP + margin under every camera of the shot
                s_max = min((Y - oy - (HEAD_TOP + margin - oy - ty) / z) / up for z, _, oy, _, ty in cams)
                if x["scale"] <= s_max:
                    x["src"][1]["y"] = target
                    continue
                f = s_max / x["scale"]
                if f >= min_shrink and all(_sources(group, c)[0]["scale"] * f >= SCALE_MIN for c in _cast(group)):
                    for c in _cast(group):
                        first = _sources(group, c)[0]
                        first["scale"] = round(first["scale"] * f, 3)
                    x["src"][1]["y"] = target
                    return _same_depth(group, geo, tol, margin, min_shrink)   # everyone is smaller now
                y_min = max(oy + (HEAD_TOP + margin - oy - ty) / z for z, _, oy, _, ty in cams) + up * x["scale"]
                x["src"][1]["y"] = round(max(target, y_min / H), 4)


def _clear_lying(group: list[dict], geo: Geo, gap: float = 12.0) -> None:
    """Someone upright standing at or in front of a person lying down must not cover her head: slide them
    sideways, away from her head; if the frame edge stops that, step them just behind her."""
    for _ in range(8):
        hit = None
        for si, s in enumerate(group):
            ids = [c["id"] for c in s.get("characters", [])]
            sims = {cid: [x for x in simulate(group, cid) if x["shot"] == si] for cid in ids}
            for lid in ids:
                for ls in (x for x in sims[lid] if x["pose"] == "lying"):
                    gl = geo(lid, "lying", ls["view"])
                    hb = frame_box(gl["head"], gl["ground"], ls)
                    for uid in ids:
                        for us in sims[uid]:
                            if uid == lid or us["pose"] == "lying" or us["y"] < ls["y"] - 0.002:
                                continue
                            gu = geo(uid, us["pose"], us["view"])
                            ub = frame_box(gu["body"], gu["ground"], us)
                            over = min(ub[2], hb[2]) - max(ub[0], hb[0])
                            if over > 0.2 * (hb[2] - hb[0]):
                                hit = (us, ub, hb, ls)
                                break
                        if hit:
                            break
                    if hit:
                        break
                if hit:
                    break
            if hit:
                break
        if hit is None:
            return
        us, ub, hb, ls = hit
        src = us["src"][1]
        hc = (hb[0] + hb[2]) / 2
        if (ub[0] + ub[2]) / 2 >= hc:
            dx = hb[2] + gap - ub[0]
        else:
            dx = -(ub[2] - (hb[0] - gap))
        if 0 <= ub[0] + dx and ub[2] + dx <= W:
            src["x"] = round(min(1.0, max(0.0, src["x"] + dx / W)), 4)
        else:
            src["y"] = round(ls["y"] - 0.012, 4)


def _clashes(group: list[dict], geo: Geo, keep: float):
    """Yield ((a, state_a, body_a), (b, state_b, body_b), shot index) for two upright actors whose bodies overlap by
    more than `keep` of the narrower one at the same moment."""
    for si, s in enumerate(group):
        ids = [c["id"] for c in s.get("characters", [])]
        sims = {cid: [x for x in simulate(group, cid) if x["shot"] == si] for cid in ids}
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                for sa in sims[a]:
                    sb = next((x for x in reversed(sims[b]) if x["t"] <= sa["t"] + EPS), sims[b][0] if sims[b] else None)
                    if sb is None or "lying" in (sa["pose"], sb["pose"]):
                        continue
                    ga, gb = geo(a, sa["pose"], sa["view"]), geo(b, sb["pose"], sb["view"])
                    ba, bb = frame_box(ga["body"], ga["ground"], sa), frame_box(gb["body"], gb["ground"], sb)
                    over = min(ba[2], bb[2]) - max(ba[0], bb[0])
                    narrow = min(ba[2] - ba[0], bb[2] - bb[0])
                    if narrow > 0 and over > keep * narrow:
                        yield (a, sa, ba), (b, sb, bb), si
                        break


def _separate(group: list[dict], geo: Geo, keep: float = 0.05) -> None:
    """Two upright actors (standing, kneeling, sitting) whose bodies overlap by more than `keep` of the narrower
    one at the same moment: slide one of them clear, to the side that has room. Someone kneeling (placed at a head)
    never moves; someone arriving from a walk moves their walk's end, so a later walk can't bring the overlap back;
    when the two can't stand side by side in the frame, the wider one shrinks (never below SCALE_MIN: past that the
    clash stays, and `problems` tells the planner)."""
    kneelers = {cid for cid in _cast(group) if any(x["pose"] == "kneeling" for x in simulate(group, cid))}
    anchored = None
    for _ in range(24):
        clash = next(_clashes(group, geo, keep), None)
        if clash is None:
            return
        (a, sa, ba), (b, sb, bb), si = clash
        # everyone's body in this shot at the clash moment: a move must not land on a third actor either
        t_c = max(sa["t"], sb["t"])
        boxes = {}
        for cid in [c["id"] for c in group[si].get("characters", [])]:
            sts = [x for x in simulate(group, cid) if x["shot"] == si]
            x = next((y for y in reversed(sts) if y["t"] <= t_c + EPS), sts[0] if sts else None)
            if x is not None and x["pose"] != "lying":
                g = geo(cid, x["pose"], x["view"])
                boxes[cid] = frame_box(g["body"], g["ground"], x)
        # who moves: never a kneeler; a walker before someone standing where they started; else the first one. If
        # that one has no room on either side, the other one tries.
        order = sorted([(a, sa, ba, bb), (b, sb, bb, ba)],
                       key=lambda m: (m[0] in kneelers, m[1]["src"][0] != "walk"))
        shot = group[si]
        cams = [IDENTITY] if _reaimed(shot) else [IDENTITY, cam_at(shot, t_c), cam_at(shot, shot["end"])]

        def room(mover, mb, other):
            w = mb[2] - mb[0]
            slack = (1 - BODY_VISIBLE) * w * 0.9         # a body may hang off the frame edge by this much
            margin = 0.5 * keep * min(w, other[2] - other[0])
            left = mb[2] - other[0] + margin             # move left until its right edge clears the other's left
            right = other[2] - mb[0] + margin

            def clear(d, n):
                x0, x1 = mb[0] + d * n, mb[2] + d * n
                for cs in cams:                          # inside the frame as the camera shows it
                    sb = on_screen([x0, mb[1], x1, mb[3]], cs)
                    if sb[0] < -slack * cs[0] or sb[2] > W + slack * cs[0]:
                        return False
                return all(min(x1, o[2]) - max(x0, o[0]) <= keep * min(w, o[2] - o[0])
                           for cid, o in boxes.items() if cid != mover)
            return [(d, n) for d, n in ((-1.0, left), (1.0, right)) if clear(d, n)]

        pick = None
        for mover, stm, mb, other in order:
            if mover in kneelers:
                continue
            fits = room(mover, mb, other)
            if fits:
                pick = (stm, fits)
                break
        if pick is None and all(m[0] in kneelers for m in order):
            # both kneel: when they overlap enough to be a problem (`problems`), one that kneels at nobody's head is
            # free to slide clear (before, the clash was left to the planner, with a message about the frame's width
            # that did not apply); a smaller overlap stays as it always has
            if min(ba[2], bb[2]) - max(ba[0], bb[0]) <= CLASH_REPORT * min(ba[2] - ba[0], bb[2] - bb[0]):
                return
            if anchored is None:
                anchored = _anchored(group, geo)
            for mover, stm, mb, other in order:
                if mover not in anchored:
                    fits = room(mover, mb, other)
                    if fits:
                        pick = (stm, fits)
                        break
            if pick is None:
                return
        if pick is None:
            # no room beside the others: shrink the widest actor in the shot (all its entries in the group)
            wide = max(boxes, key=lambda c: boxes[c][2] - boxes[c][0])
            changed = False
            for s in group:
                e = next((c for c in s.get("characters", []) if c["id"] == wide), None)
                if e is not None and float(e["scale"]) > SCALE_MIN:
                    e["scale"] = round(max(SCALE_MIN, float(e["scale"]) * 0.88), 3)
                    changed = True
            if not changed:
                return
            _sync_entries(group)
            continue
        stm, fits = pick
        d, n = min(fits, key=lambda f: f[1])
        src = stm["src"][1]
        src["x"] = round(min(1.0, max(0.0, src["x"] + d * n / W)), 4)


# ---------------------------------------------------------------- 2. band and frame
def _checks(group: list[dict], geo: Geo, only: dict | None = None):
    """Yield (cid, state, camera_state, head_on_screen, body_on_screen) for every key state under both ends of the
    camera of the shot it is in. `only` = {shot index: set of cids} restricts a shot's checked actors."""
    for cid in _cast(group):
        for st in simulate(group, cid):
            if only is not None and st["shot"] in only and cid not in only[st["shot"]]:
                continue
            if st["until"] - st["t"] < EPS and st["until"] < group[st["shot"]]["end"] - EPS:
                continue                      # an instant (arrives, then kneels at the same moment)
            g = geo(cid, st["pose"], st["view"])
            hb, bb = frame_box(g["head"], g["ground"], st), frame_box(g["body"], g["ground"], st)
            shot = group[st["shot"]]
            # also with no zoom at all: a planned camera can hide a head in the captions (zooming about a low
            # point lifts it) and then any re-aimed camera fails. A shot _frame_subjects re-aims is checked with
            # no zoom only: its final camera keeps the heads in band itself, and a close-up crops bodies on purpose
            # (checking the stale planned zoom made the fixers undo each other)
            cams = {IDENTITY} if _reaimed(shot) else {cam_at(shot, st["t"]), cam_at(shot, st["until"]), IDENTITY}
            for cs in cams:
                yield cid, st, cs, on_screen(hb, cs), on_screen(bb, cs)


def _visible(b: list[float]) -> float:
    w = b[2] - b[0]
    return 1.0 if w <= 0 else max(0.0, min(b[2], W) - max(b[0], 0.0)) / w


def problems(group: list[dict], geo: Geo, opts: dict | None = None) -> list[str]:
    """What still doesn't fit in a group. With `opts` (stage's) and the camera-height rule on, a low or high group is
    judged on the figure as that camera shows it; stage's own calls pass no opts (their geo is already wrapped)."""
    if opts and opts.get("height"):
        geo = _height_geo(geo, camera_height.height_of(group[0]), opts)
    out = []
    for cid, st, cs, h, b in _checks(group, geo):
        sid = group[st["shot"]].get("id")
        if h[1] < HEAD_TOP - 1 or h[3] > HEAD_BOT + 1:
            out.append(f"{sid}: {cid} head at y {h[1]:.0f}-{h[3]:.0f} (t={st['t']:g}, zoom {cs[0]:.2f})")
        if h[0] < SIDE_MARGIN - 1 or h[2] > W - SIDE_MARGIN + 1:
            out.append(f"{sid}: {cid} head at x {h[0]:.0f}-{h[2]:.0f} (t={st['t']:g}, zoom {cs[0]:.2f})")
        if _visible(b) < BODY_VISIBLE - 0.01:
            out.append(f"{sid}: {cid} body {100 * _visible(b):.0f}% in frame (t={st['t']:g})")
    for (a, sa, ba), (b, sb, bb), si in _clashes(group, geo, CLASH_REPORT):
        sid, t = group[si].get("id"), max(sa["t"], sb["t"])
        wa, wb = ba[2] - ba[0], bb[2] - bb[0]
        if sa["pose"] == sb["pose"] == "kneeling" and wa + wb <= W - 2 * SIDE_MARGIN:
            # two kneelers who would fit side by side: the frame's width is not why (namak p1s2_c was told it was,
            # twice); kneelers are moved only when one is free (`_separate`)
            why = ("they fit side by side, but neither could be moved apart: let one stand somewhere else in the shot, "
                   "use fewer characters, or put one further back")
        else:
            why = (f"side by side they need more than the {W:.0f} px frame: use smaller scales, fewer characters in "
                   f"the shot, or put one further back")
        out.append(f"{sid}: {a} and {b} overlap at t={t:g} ({wa:.0f} and {wb:.0f} px wide at "
                   f"scales {sa['scale']:g} and {sb['scale']:g}; {why})")
    return out


def _fit_band(group: list[dict], geo: Geo, margin: float = 6.0) -> None:
    """Move the whole group (every start and walk end) up or down so all heads sit in the band; shrink everyone
    5% at a time if the heads span more than the band."""
    cast = _cast(group)
    for _ in range(40):
        rows = list(_checks(group, geo))
        if not rows:
            return
        top = min(h[1] for *_, h, _ in rows)
        bot = max(h[3] for *_, h, _ in rows)
        if top >= HEAD_TOP and bot <= HEAD_BOT:
            return
        if bot - top > HEAD_BOT - HEAD_TOP - 2 * margin:
            # spread too wide for one shift: one position (a start or a walk end) is the outlier; move it alone,
            # or shrink its actor if its own head is taller than the band
            def miss(r):
                h = r[3]
                return max(HEAD_TOP - h[1], h[3] - HEAD_BOT, 0.0)
            cid, stt, cs, h, _ = max(rows, key=miss)
            if h[3] - h[1] > HEAD_BOT - HEAD_TOP - 2 * margin:
                first = _sources(group, cid)[0]
                first["scale"] = round(max(0.4, first["scale"] * 0.95), 3)
                continue
            dy = (HEAD_TOP + margin - h[1]) if h[1] < HEAD_TOP else -(h[3] - (HEAD_BOT - margin))
            src = stt["src"][1]
            src["y"] = round(min(2.2, max(0.3, src["y"] + dy / cs[0] / H)), 4)
            continue
        zmin = min(cs[0] for _, _, cs, _, _ in rows)
        dy = (HEAD_TOP + margin - top) if top < HEAD_TOP else -(bot - (HEAD_BOT - margin))
        for cid in cast:
            for src in _sources(group, cid):
                src["y"] = round(min(2.2, max(0.3, src["y"] + dy / zmin / H)), 4)


def _fit_sides(group: list[dict], geo: Geo, margin: float = 6.0) -> None:
    """Slide the one position (a start or a walk end) behind each sideways problem; shrink that actor if it
    can't fit at all."""
    for _ in range(30):
        worst = None
        for cid, st, cs, h, b in _checks(group, geo):
            need = 0.0
            if h[0] < SIDE_MARGIN:
                need = SIDE_MARGIN + margin - h[0]
            elif h[2] > W - SIDE_MARGIN:
                need = -(h[2] - (W - SIDE_MARGIN - margin))
            vis = _visible(b)
            if vis < BODY_VISIBLE:
                bw = b[2] - b[0]
                if bw * BODY_VISIBLE > W:
                    worst = (cid, st, None)
                    break
                out_px = bw * (BODY_VISIBLE - vis) + margin
                need = need or (out_px if b[0] < 0 else -out_px)
            if need and (worst is None or abs(need) > abs(worst[2] or 0)):
                worst = (cid, st, need / cs[0])
        if worst is None:
            return
        cid, st, dx = worst
        src = st["src"][1]
        if dx is None:
            first = _sources(group, cid)[0]
            first["scale"] = round(max(0.4, first["scale"] * 0.95), 3)
            continue
        src["x"] = round(min(1.0, max(0.0, src["x"] + dx / W)), 4)


# ---------------------------------------------------------------- principle 3: composition and depth (decision 0039)
def looks(st: dict) -> str | None:
    """The side a character looks to: its facing when its drawing is turned (a three-quarter or side view), else None
    (it faces the camera, looks away, or lies down). A pose drawing (sitting, kneeling) says nothing: a cast may draw
    its kneeling pose facing the camera (the chalawa crawling at the camera did)."""
    if st.get("pose") == "lying":
        return None
    if st.get("view") in LOOKING:
        return "left" if st.get("facing") == "left" else "right"
    return None


def target_x(shot: dict, look: str | None, alone: bool, hx: float, others_x: float | None, o: dict) -> float:
    """Where the main subject's face goes across the frame (px): the centre when it is alone and faces the camera; else
    a third: the one behind its gaze when it looks to a side (the space opens ahead of it; ahead of its gaze when the
    shot marks looking_room "behind"), the nearest one when it faces the camera (away from the others on a tie)."""
    third = o["staging_third"] * W
    if look is None:
        if alone:
            return W / 2
        if abs(hx - W / 2) < 1.0 and others_x is not None:
            return third if others_x > W / 2 else W - third
        return third if hx <= W / 2 else W - third
    on_left = (look == "right") != (shot.get("looking_room") == "behind")
    return third if on_left else W - third


def _start_states(group: list[dict], si: int) -> dict[str, dict]:
    """Each actor's state when shot `si` of the group starts."""
    out = {}
    s = group[si]
    for c in s.get("characters", []):
        sts = [x for x in simulate(group, c["id"]) if x["shot"] == si]
        if sts:
            out[c["id"]] = sts[0]
    return out


def _head_cx(cid: str, st: dict, geo: Geo) -> float:
    g = geo(cid, st["pose"], st["view"])
    h = frame_box(g["head"], g["ground"], st)
    return (h[0] + h[2]) / 2


def _shift_room(group: list[dict], geo: Geo, ids: set[str], margin: float = 6.0) -> tuple[float, float]:
    """(lowest, highest) dx that keeps every head of these actors inside the frame's sides and enough of every body in
    the frame, over every state that comes from their start entries (they all move with a shift of the starts)."""
    lo, hi = -W, W
    for cid in ids:
        for st in simulate(group, cid):
            if st["src"][0] != "start":
                continue
            g = geo(cid, st["pose"], st["view"])
            h, b = frame_box(g["head"], g["ground"], st), frame_box(g["body"], g["ground"], st)
            slack = (1 - BODY_VISIBLE) * (b[2] - b[0]) * 0.9
            lo = max(lo, SIDE_MARGIN + margin - h[0], -slack - b[0])
            hi = min(hi, W - SIDE_MARGIN - margin - h[2], W + slack - b[2])
    return lo, hi


def _compose(group: list[dict], geo: Geo, o: dict, spent: float = 0.0) -> float:
    """Thirds and looking room for a group's placement (see the module doc). The group's first shot that is not a
    close-up, whose actors all still stand where they started, is composed by sliding the whole cast's starts
    together; later states (after walks) and close-ups are left to the camera's aim. `spent` is the slide an earlier
    pass made: the slides together stay within staging_compose_shift. Returns the slides so far."""
    comp = None
    for si, s in enumerate(group):
        if s.get("framing") == "close_up" or not s.get("characters"):
            continue
        sts = _start_states(group, si)
        if sts and all(x["src"][0] == "start" for x in sts.values()):
            comp = si
            break
    if comp is None:
        return spent
    shot = group[comp]
    sts = _start_states(group, comp)
    sub = shot.get("subject")
    cast = set(_cast(group))
    if sub in sts:
        st = sts[sub]
        hx = _head_cx(sub, st, geo)
        others = [_head_cx(c, x, geo) for c, x in sts.items() if c != sub]
        tx = target_x(shot, looks(st), len(sts) == 1, hx, sum(others) / len(others) if others else None, o)
        lim = o["staging_compose_shift"] * W
        dx = max(-lim - spent, min(lim - spent, tx - hx))
        lo, hi = _shift_room(group, geo, cast)
        if lo <= hi and abs(dx) > 2.0:
            dx = max(lo, min(hi, dx))
            for cid in cast:
                src = _sources(group, cid)[0]
                src["x"] = round(min(1.0, max(0.0, src["x"] + dx / W)), 4)
            _sync_entries(group)
            spent += dx
    if shot.get("looking_room") != "behind":
        _looking_room(group, geo, comp, sub, o)
    return spent


def _looking_room(group: list[dict], geo: Geo, si: int, sub: str | None, o: dict, keep: float = 0.05) -> None:
    """Anyone but the main subject who looks to a side with less than `staging_look_room` of the frame ahead of its
    face slides back towards the room it needs, as far as it can without landing on someone or leaving the frame.
    Someone kneeling (placed at a head) never moves."""
    need = o["staging_look_room"] * W
    for cid, st in _start_states(group, si).items():
        side = looks(st)
        if cid == sub or side is None or st["pose"] == "kneeling" or st["src"][0] != "start":
            continue
        hx = _head_cx(cid, st, geo)
        ahead = W - hx if side == "right" else hx
        if ahead >= need - 1.0:
            continue
        want = -(need - ahead) if side == "right" else (need - ahead)
        lo, hi = _shift_room(group, geo, {cid})
        if lo > hi:
            continue
        for d in (want, want / 2):
            d = max(lo, min(hi, d))
            if abs(d) < 2.0:
                break
            src = _sources(group, cid)[0]
            old = src["x"]
            src["x"] = round(min(1.0, max(0.0, old + d / W)), 4)
            if next(_clashes(group, geo, keep), None) is None:
                break
            src["x"] = old
    _sync_entries(group)


def _group_height(group: list[dict], o: dict) -> str:
    """The camera height a group is staged for: its first shot's, when the camera-height rule is on, else eye level."""
    return camera_height.height_of(group[0]) if o.get("height") else "eye"


def _height_geo(geo: Geo, h: str, o: dict) -> Geo:
    """The geometry callback as the camera at height `h` shows each figure. Eye level: the callback itself. Else a
    standing figure uses its own drawing from that height when the callback has one (`geo.height_drawing(cid, pose,
    view, height)`), otherwise the deterministic tilt (camera_height.tilt_geo); every other pose is tilted."""
    if h == "eye":
        return geo
    cache: dict = {}
    drawn = getattr(geo, "height_drawing", None)

    def tall(cid: str, pose: str, view: str) -> dict:
        key = (cid, pose, view)
        if key not in cache:
            g = drawn(cid, pose, view, h) if drawn is not None and pose == "standing" else None
            cache[key] = g if isinstance(g, dict) else camera_height.tilt_geo(geo(cid, pose, view), h, o)
        return cache[key]

    tall.eye_geo = geo                         # the untilted callback: eye heights are measured on the plain figure
    return tall


def _height_ground(group: list[dict], depth: dict | None, h: str, o: dict) -> None:
    """On a low or high shot the cast stands on that height's own ground line: the whole group (every start and walk
    end) moves up or down so its front character's feet are on it, keeping everyone's depth behind it. The ground lines
    differ between heights, and someone left on the eye-level line of a low angle stands in the far strip just under its
    horizon, where the depth scale would shrink everyone behind it to nothing. Within staging_depth_tol it stays."""
    info = (depth or {}).get((group[0].get("setting"), group[0].get("angle"), h))
    sts = _start_states(group, 0)
    if not info or info.get("ground") is None or not sts:
        return
    ref = max(sts.values(), key=lambda x: x["y"])
    dy = float(info["ground"]) / H - ref["y"]
    if abs(dy) * H < o.get("staging_depth_tol", COMPOSE_DEFAULTS["staging_depth_tol"]) * H:
        return
    for cid in _cast(group):
        for src in _sources(group, cid):
            src["y"] = round(min(2.2, max(0.3, float(src["y"]) + dy)), 4)
    _sync_entries(group)


def _height_scale(group: list[dict], h: str, o: dict) -> None:
    """From below the cast stands bigger, from above smaller, about its feet; the fits that follow keep every head in
    the band (they may move or shrink the group again)."""
    mult = o["camera_low_grow"] if h == "low" else o["camera_high_shrink"]
    for cid in _cast(group):
        src = _sources(group, cid)[0]
        src["scale"] = round(min(3.0, max(SCALE_MIN, float(src["scale"]) * mult)), 3)
    _sync_entries(group)


def _horizon(group: list[dict], geo: Geo, depth: dict | None, o: dict, sts: dict, ref_id: str) -> float | None:
    """The horizon (frame px) a group's depth is measured against, or None on a flat set. Eye level: the angle's own
    (`horizon`) or, with none drawn, the front actor's eye height times staging_horizon_eye. A low or high camera:
    the height angle's own, else the front actor's eye height times camera_low_horizon / camera_high_horizon; a height
    angle is always deep."""
    h = _group_height(group, o)
    ref = sts[ref_id]
    y_r, s_r = ref["y"] * H, ref["scale"]
    if h == "eye":
        info = (depth or {}).get((group[0].get("setting"), group[0].get("angle")))
        if not info or (info.get("ground") is None and info.get("horizon") is None):
            return None
        if info.get("horizon") is not None:
            return float(info["horizon"])
        g = geo(ref_id, "standing", "front")
        eye = g["ground"][1] - (g["head"][1] + g["head"][3] / 2)
        return y_r - o["staging_horizon_eye"] * eye * s_r
    info = (depth or {}).get((group[0].get("setting"), group[0].get("angle"), h))
    if info and info.get("horizon") is not None:
        return float(info["horizon"])
    plain = getattr(geo, "eye_geo", geo)
    g = plain(ref_id, "standing", "front")
    eye = g["ground"][1] - (g["head"][1] + g["head"][3] / 2)
    return y_r - o["camera_low_horizon" if h == "low" else "camera_high_horizon"] * eye * s_r


def _depth(group: list[dict], geo: Geo, depth: dict | None, o: dict) -> None:
    """Ground perspective on a deep set: in a group's opening placement, a character whose ground point is further back
    than the front one (by more than staging_depth_tol) is no bigger than the ground allows, s_ref * (y - horizon) /
    (y_ref - horizon); the horizon is `_horizon`'s (the angle's own, one drawn from the camera's height, or an eye
    level estimate). Never below SCALE_MIN: someone that far back steps
    forward to where that size stands. Only shrinks: a planner's smaller figure (a child, someone further off) stays.
    Flat sets (no ground line, no horizon) are left as they are."""
    sts = _start_states(group, 0)
    if len(sts) < 2:
        return
    ref_id = max(sts, key=lambda c: sts[c]["y"])
    y_h = _horizon(group, geo, depth, o, sts, ref_id)
    if y_h is None:
        return
    ref = sts[ref_id]
    y_r, s_r = ref["y"] * H, ref["scale"]
    if y_r - y_h < 40.0:
        return                                   # a horizon at the front feet: no room for depth
    changed = False
    for cid, st in sts.items():
        y = st["y"] * H
        if cid == ref_id or y_r - y < o["staging_depth_tol"] * H:
            continue
        cap = s_r * (y - y_h) / (y_r - y_h)
        if st["scale"] <= cap + 0.005:
            continue
        src = _sources(group, cid)[0]
        new = max(SCALE_MIN, cap)
        src["scale"] = round(new, 3)
        if cap < SCALE_MIN:
            src["y"] = round((y_h + (y_r - y_h) * new / s_r) / H, 4)
        changed = True
    if changed:
        _sync_entries(group)


def _walk_depth(group: list[dict], geo: Geo, depth: dict | None, o: dict) -> None:
    """A walk into the distance shrinks the walker and one towards the camera grows it, by the ground's perspective:
    its size at the walk's end is its first size times (walk y - horizon) / (start y - horizon), written as the walk's
    `depth_scale` (towards the camera at most walk_depth_grow_max, never below SCALE_MIN; a change under
    walk_depth_tol is not animated). A flat set has no horizon, so no walk gets one."""
    sts = _start_states(group, 0)
    if not sts:
        return
    ref_id = max(sts, key=lambda c: sts[c]["y"])
    y_h = _horizon(group, geo, depth, o, sts, ref_id)
    for cid in _cast(group):
        srcs = _sources(group, cid)
        base = srcs[0]
        y0 = float(base["y"]) * H
        walks = sorted(srcs[1:], key=lambda a: a.get("t") or 0)
        if y_h is None or y0 - y_h < 40.0:
            for a in walks:
                a.pop("depth_scale", None)
            continue
        for a in walks:
            if a.get("y") is None:
                continue
            f = (float(a["y"]) * H - y_h) / (y0 - y_h)
            f = min(f, o["walk_depth_grow_max"])
            f = max(f, SCALE_MIN / float(base["scale"]))
            if abs(f - 1.0) < o["walk_depth_tol"]:
                a.pop("depth_scale", None)
            else:
                a["depth_scale"] = round(f, 3)
    _sync_entries(group)


# ---------------------------------------------------------------- 3. aim close-ups and mediums
def _relax(group: list[dict], geo: Geo) -> None:
    """Last resort when people still don't fit a shot (three people side by side under a pan/tilt, which the kit runs
    at >= 1.1x): first turn that shot's move into a near-static one at 1.0x, then shrink the whole cast of the group
    by 8% at a time (at most 3 times), refitting each time."""
    def bad_shots():
        ids = {s["id"] for s in group}
        return {p.split(":")[0] for p in problems(group, geo)} & ids
    bad = bad_shots()
    if not bad:
        return
    for s in group:
        cam = s.get("camera") or {}
        if s["id"] in bad and not _reaimed(s) and (cam.get("type") in ("pan_left", "pan_right", "tilt_up", "tilt_down", "crash_zoom", *ORBITS)
                                                   or max(float(cam.get("from", 1) or 1), float(cam.get("to", 1) or 1)) > 1.0):
            s["camera"] = dict(cam, type="static", **{"from": 1.0, "to": 1.0})
    for _ in range(3):
        if not bad_shots():
            return
        for s in group:
            for c in s.get("characters", []):
                c["scale"] = round(max(SCALE_MIN, float(c["scale"]) * 0.92), 3)
        _sync_entries(group)
        _fit_band(group, geo)
        _fit_sides(group, geo)
        _separate(group, geo)


def _reaimed(shot: dict) -> bool:
    """Whether _frame_subjects sets this shot's camera (close-ups always; mediums unless they pan or tilt)."""
    framing = shot.get("framing")
    if framing not in ZOOM_LIMIT or not shot.get("camera") or not shot.get("characters"):
        return False
    return framing == "close_up" or (shot["camera"].get("type") or "static") in FRAMED


def _frame_subjects(group: list[dict], geo: Geo, o: dict | None = None, only: set[int] | None = None) -> None:
    """Aim close-ups and mediums at the shot's heads. With composition on (`o["compose"]`), the zoom's fixed point is
    the one that puts the main subject's face on its third or the centre (target_x), as near as the heads allow.
    `only`: the indices of the shots to aim (all when None)."""
    for si, s in enumerate(group):
        if only is not None and si not in only:
            continue
        framing = s.get("framing")
        limit = ZOOM_LIMIT.get(framing)
        cam = s.get("camera")
        ids = [c["id"] for c in s.get("characters", [])]
        if limit is None or not cam or not ids:
            continue
        first, last = [], []                # heads when the shot starts / once its actions are done
        fst, lst = {}, {}                   # the same states by actor
        for cid in ids:
            sts = [x for x in simulate(group, cid) if x["shot"] == si]
            if not sts:
                continue
            fst[cid], lst[cid] = sts[0], sts[-1]
            for bucket, x in ((first, sts[0]), (last, sts[-1])):
                g = geo(cid, x["pose"], x["view"])
                bucket.append(frame_box(g["head"], g["ground"], x))
        if not last:
            continue
        typ = cam.get("type") or "static"
        if framing == "close_up" and typ not in FRAMED:
            typ = "push_in"
        if typ not in FRAMED:
            continue                        # pans and tilts of a medium keep their planned move
        tight = first if typ == "pull_out" else last          # the heads seen at the closest end of the move
        u = _union(tight)
        aim = None                          # (the subject's face x at the tight end, where it should land)
        sub = s.get("subject")
        if o and o.get("compose") and sub in fst:
            x = (fst if typ == "pull_out" else lst)[sub]
            hx = _head_cx(sub, x, geo)
            others = [_head_cx(c, (fst if typ == "pull_out" else lst)[c], geo) for c in fst if c != sub]
            aim = (hx, target_x(s, looks(x), len(fst) == 1, hx, sum(others) / len(others) if others else None, o))
        want = limit if framing == "close_up" else min(limit, max(float(cam.get("from", 1)), float(cam.get("to", 1))))
        z, done = max(1.0, want), None
        while done is None:
            # the zoom's fixed point: any point in this range keeps the heads in band and frame; take the one
            # nearest the faces (zooming about the faces' centre pushes a low head, e.g. someone lying, into
            # the captions), or the one that lands the main subject on its third
            pref = (u[0] + u[2]) / 2
            if aim is not None and z > 1.0 + EPS:
                pref = (aim[0] * z - aim[1]) / (z - 1)        # O + (hx - O) z = target
            ox = _anchor(SIDE_MARGIN + 24, W - SIDE_MARGIN - 24, u[0], u[2], z, pref, W)
            oy = _anchor(HEAD_TOP + 10, HEAD_BOT - 10, u[1], u[3], z, (u[1] + u[3]) / 2, H)
            if ox is not None and oy is not None:
                trial = dict(cam, type=typ, focus_x=round(ox / W, 4), focus_y=round(oy / H, 4))
                lo = max(1.0, round(z - PUSH, 3))
                trial.update({"crash_zoom": {"from": max(1.0, round(z - CRASH, 3)), "to": round(z, 3)},
                              "push_in": {"from": lo, "to": round(z, 3)},
                              "pull_out": {"from": round(z, 3), "to": lo},
                              "drift": {"from": max(1.0, round(z - 0.02, 3)), "to": round(z, 3)},
                              "whip_pan": {"from": max(1.0, round(z - 0.02, 3)), "to": round(z, 3)},
                              "orbit_left": {"from": max(1.0, round(z - 0.02, 3)), "to": round(z, 3)},
                              "orbit_right": {"from": max(1.0, round(z - 0.02, 3)), "to": round(z, 3)},
                              # never under 1.0: at z = 1.0 the plan check rejected 0.99, a zoom only staging set
                              "static": {"from": max(1.0, round(z / 1.01, 3)), "to": max(1.0, round(z / 1.01, 3))}}[typ])
                ca, cb = cam_states(trial)
                # a crash zoom needs a real punch (cam_states widens a smaller range by CRASH, which would overshoot z)
                punch = typ != "crash_zoom" or trial["to"] - trial["from"] >= 0.1
                if punch and all(_inside(on_screen(b, cb)) for b in last) and all(_inside(on_screen(b, ca)) for b in first):
                    done = trial
                elif typ in ("push_in", "crash_zoom") and all(_inside(on_screen(b, cb)) for b in last):
                    # open wider or tighter than z - PUSH: whichever nearest still shows the opening heads
                    steps = [round(lo + d * 0.05, 3) for d in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6)]
                    for f in [x for x in steps if 1.0 <= x <= z - (0.1 if typ == "crash_zoom" else 0.02)]:
                        trial["from"] = f
                        if all(_inside(on_screen(b, cam_states(trial)[0])) for b in first):
                            done = trial
                            break
            if done is None:
                if z <= 1.0 + EPS:
                    break
                z = max(1.0, round(z - 0.05, 3))
        if done is not None:
            cam.clear()
            cam.update(done)


# ---------------------------------------------------------------- 3b. closer framing (rule storyboard.framing-sizes)
# A close-up or a medium is framed for the size of its main subject: the zoom that gives the subject's face the rule's
# share of the frame height (a medium also cuts a standing subject at framing_medium_cut of its height), aimed so the
# face lands on its third or the centre (target_x) and on an eye line, inside hard limits: no face in the platform's
# top band or the caption band, the subject's head inside the frame's sides (its whole head in a medium), and every
# listener either mostly in the frame or out of it, never a half face at the edge. What can't be met is met as far as
# it goes (a smaller zoom), and the shot says why in `framing_note`. The thing framed is a box (`_Target`): a
# character's face today; a prop or a detail of the place can be one later.

def _face_vb(g: dict) -> list[float]:
    """The face (brows top to mouth bottom) in the drawing's viewBox [x, y, w, h]: measured (`g["face"]`) on an upright
    drawing, else estimated from the head box (a tilted figure, a drawing with no measurement)."""
    f = g.get("face")
    if isinstance(f, (list, tuple)) and len(f) == 4 and f[3] > 0 and not g.get("tilted"):
        return [float(v) for v in f]
    h = g["head"]
    return [h[0], h[1] + FACE_EST[0] * h[3], h[2], (FACE_EST[1] - FACE_EST[0]) * h[3]]


class _Target:
    """What a framed shot sizes and keeps in its limits, for one state of one actor, in frame px before the camera."""

    def __init__(self, cid: str, st: dict, geo: Geo):
        g = geo(cid, st["pose"], st["view"])
        self.cid, self.st = cid, st
        self.head = frame_box(g["head"], g["ground"], st)
        self.body = frame_box(g["body"], g["ground"], st)
        f = frame_box(_face_vb(g), g["ground"], st)
        self.size = f[3] - f[1]                              # what the target share is measured on
        # the face with its forehead and chin, inside the head: what must stay out of the top band and the captions
        self.face = [f[0], max(self.head[1], f[1] - FACE_ABOVE * self.size), f[2],
                     min(self.head[3], f[3] + FACE_BELOW * self.size)]


class _PropBox:
    """A prop as the thing a shot frames: its drawn box (frame px before the camera) stands for head, face and body."""

    def __init__(self, inst: str, box: list[float]):
        self.cid, self.st = inst, {"pose": "prop", "view": None}
        self.head = self.face = self.body = box
        self.size = box[3] - box[1]


def _prop_entry(shot: dict, inst: str) -> dict | None:
    return next((p for p in shot.get("props") or [] if (p.get("inst") or p.get("id")) == inst and not p.get("held_by")),
                None)


def prop_box(p: dict, props: dict | None) -> list[float] | None:
    """A free prop's drawn box [left, top, right, bottom] in frame px (before the camera), from its library geometry
    (`props[id]`: {"ground", "box"} in its viewBox) and its place; None without geometry or a place."""
    g = (props or {}).get(p.get("id"))
    if not g or not isinstance(p.get("x"), (int, float)) or not isinstance(p.get("y"), (int, float)):
        return None
    st = {"x": float(p["x"]), "y": float(p["y"]), "scale": float(p.get("scale") or 1.0), "facing": p.get("facing")}
    return frame_box(list(g["box"]), tuple(g["ground"]), st)


def _prop_target(shot: dict, props: dict | None) -> "_PropBox | None":
    inst = actmod.thing_subject(shot)
    p = _prop_entry(shot, inst) if inst else None
    box = prop_box(p, props) if p else None
    return _PropBox(inst, box) if box else None


def infer_about(shot: dict, props: dict | None = None, names: dict | None = None) -> str | None:
    """The prop a shot is plainly about when the planner named none: the only free prop of a shot with nobody in it.
    None otherwise. (Guessing from the beat's words was tried and dropped, 27 Nov: on teen-seeti p1s7_b it took a
    close-up off the person it was about. With people in the shot only the planner's `about` makes a prop the subject.)"""
    free = [p for p in shot.get("props") or [] if not p.get("held_by") and (p.get("inst") or p.get("id"))]
    if len(free) != 1 or shot.get("characters"):
        return None
    return free[0].get("inst") or free[0]["id"]


def _clear_props(group: list[dict], geo: Geo, props: dict | None, o: dict) -> None:
    """Keep each shot's subject prop in view: the people standing over it at its depth or nearer step off it sideways,
    each at most prop_clear_slide of the width, keeping their order and staying in frame (start places; someone who
    walks in the group stays put). Undone if it makes a clash or any staging problem. The shot says what moved
    (`prop_note`)."""
    lim, tol = o["prop_clear_slide"] * W, o.get("staging_depth_tol", COMPOSE_DEFAULTS["staging_depth_tol"])
    for si, s in enumerate(group):
        thing = _prop_target(s, props)
        if thing is None or not s.get("characters"):
            continue
        p = _prop_entry(s, thing.cid)
        box = thing.body
        sts = _start_states(group, si)
        saved = copy.deepcopy([x.get("characters") for x in group])
        moved, still = [], []
        cx = (box[0] + box[2]) / 2
        for side in (-1, 1):
            # the people on this side of the prop's middle, nearest first: each clears the prop (or the one before it)
            edge = box[0] if side < 0 else box[2]
            near = sorted((c for c in sts if (_head_cx(c, sts[c], geo) - cx > 0) == (side > 0)),
                          key=lambda c: side * _head_cx(c, sts[c], geo))
            for cid in near:
                st = sts[cid]
                if float(st["y"]) < float(p["y"]) - tol:
                    continue                             # further back: the prop is drawn over it
                g = geo(cid, st["pose"], st["view"])
                b = frame_box(g["body"], g["ground"], st)
                cover = min(b[2], box[2]) - max(b[0], box[0])       # how much of the prop this body hides
                # how far it must step (this side) to clear the prop, or the one before it on this side
                over = (b[2] - edge) if side < 0 else (edge - b[0])
                if cover <= 0.08 * (box[2] - box[0]) or over <= 0:
                    edge = min(edge, b[0]) if side < 0 else max(edge, b[2])
                    continue
                srcs = _sources(group, cid)
                if len(srcs) > 1:
                    still.append(cid)
                    continue
                dx = side * min(over, lim)
                h = frame_box(g["head"], g["ground"], st)
                dx = max(SIDE_MARGIN - h[0], min(W - SIDE_MARGIN - h[2], dx)) if side else dx
                if abs(dx) < 2:
                    still.append(cid)
                    continue
                srcs[0]["x"] = round(min(1.0, max(0.0, float(srcs[0]["x"]) + dx / W)), 4)
                moved.append(cid)
                if abs(dx) < over - 1:
                    still.append(cid)                    # stepped as far as allowed, still over part of it
                edge = (b[0] + dx) if side < 0 else (b[2] + dx)
        if moved:
            _sync_entries(group)
            if any(True for _ in _clashes(group, geo, 0.05)) or problems(group, geo):
                for x, chars in zip(group, saved):
                    x["characters"] = chars
                still, moved = still + moved, []
        words = []
        if moved:
            who = list(dict.fromkeys(moved))
            words.append(f"{' and '.join(_say(c) for c in who)} {'steps' if len(who) == 1 else 'step'} aside so the "
                         f"{_say(thing.cid).lower()} shows")
        if still:
            words.append(f"the {_say(thing.cid).lower()} is still partly behind "
                         f"{', '.join(_say(c) for c in dict.fromkeys(still))}")
        if words:
            s["prop_note"] = "; ".join(words)


def _axis(lo_edge: float, hi_edge: float, a: float, b: float, z: float) -> tuple[float, float] | None:
    """The zoom fixed points O (one axis) for which [a, b] zoomed by z about O lies inside [lo_edge, hi_edge]."""
    if z <= 1.0 + 1e-9:
        return (-1e9, 1e9) if a >= lo_edge - 1e-6 and b <= hi_edge + 1e-6 else None
    lo, hi = (b * z - hi_edge) / (z - 1), (a * z - lo_edge) / (z - 1)
    return (lo, hi) if lo <= hi else None


def _meet(ivs: list) -> tuple[float, float] | None:
    if any(i is None for i in ivs):
        return None
    lo, hi = max(i[0] for i in ivs), min(i[1] for i in ivs)
    return (lo, hi) if lo <= hi + 1e-9 else None


def _framing_target(shot: dict, n: int, o: dict) -> tuple[float, float]:
    """(face share, eye line) for a framed shot with n people."""
    if shot.get("framing") == "close_up":
        return o["framing_close_face"], o["framing_eye_close"]
    key = "framing_medium_face" if n <= 1 else "framing_medium_face_2" if n == 2 else "framing_medium_face_3"
    return o[key], o["framing_eye_medium"]


def _move(cam: dict, typ: str, z: float, k: float = 1.0) -> dict:
    """The planner's move with its settled end at zoom z: push in / pull out / crash zoom keep their planned ratio
    (wide end = z × lo/hi, pulled towards z by k in [0, 1]: 1 the planned strength, 0 none), the others as
    _frame_subjects sets them."""
    fr = float(cam.get("from", 1) or 1)
    to = float(cam.get("to", fr) or fr)
    lo, hi = min(fr, to), max(fr, to)
    if typ in ("push_in", "pull_out", "crash_zoom"):
        ratio = lo / hi if hi > 0 and hi - lo >= (0.1 if typ == "crash_zoom" else 0.01) else \
            (max(1.0, z - CRASH) / z if typ == "crash_zoom" else max(1.0, z - PUSH) / z)
        wide = max(1.0, round(z * ratio ** k, 3))
        if typ == "crash_zoom" and z - wide < 0.1:
            wide = max(1.0, round(z - 0.1, 3))
        z = round(z, 3)
        return {"from": z, "to": wide} if typ == "pull_out" else {"from": wide, "to": z}
    if typ == "static":
        return {"from": max(1.0, round(z / 1.01, 3)), "to": max(1.0, round(z / 1.01, 3))}
    return {"from": max(1.0, round(z - 0.02, 3)), "to": round(z, 3)}        # drift, whip_pan, orbits


def _bring_listener(group: list[dict], geo: Geo, o: dict) -> None:
    """In a group framed only in mediums and close-ups (no wide shot, nobody walks), the still listener nearest the
    first framed shot's subject slides towards it, at most framing_listener_slide of the width, until their bodies
    touch, so the two can share a closer frame. Undone if it makes a clash or any staging problem."""
    cast_shots = [s for s in group if s.get("characters")]
    if not cast_shots or any(s.get("framing") not in ("close_up", "medium") for s in cast_shots):
        return
    si = group.index(cast_shots[0])
    sub = cast_shots[0].get("subject")
    sts = _start_states(group, si)
    if sub not in sts or len(sts) < 2:
        return
    if any(len(_sources(group, c)) > 1 for c in _cast(group)):
        return                                           # a walk: the gap may be where someone goes
    upright = [c for c in sts if c != sub and sts[c]["pose"] in ("standing", "sitting")]
    if not upright:
        return
    near = min(upright, key=lambda c: abs(sts[c]["x"] - sts[sub]["x"]))
    gs, gn = geo(sub, sts[sub]["pose"], sts[sub]["view"]), geo(near, sts[near]["pose"], sts[near]["view"])
    sb = frame_box(gs["body"], gs["ground"], sts[sub])
    nb = frame_box(gn["body"], gn["ground"], sts[near])
    if nb[0] >= sb[2]:
        dx = sb[2] - nb[0]                               # to the subject's right: move left
    elif nb[2] <= sb[0]:
        dx = sb[0] - nb[2]
    else:
        return
    lim = o["framing_listener_slide"] * W
    dx = max(-lim, min(lim, dx))
    if abs(dx) < 2.0:
        return
    saved = copy.deepcopy([s.get("characters") for s in group])
    src = _sources(group, near)[0]
    src["x"] = round(min(1.0, max(0.0, src["x"] + dx / W)), 4)
    _sync_entries(group)
    if any(True for _ in _clashes(group, geo, 0.05)) or problems(group, geo):
        for s, chars in zip(group, saved):
            s["characters"] = chars


def _frame_sizes(group: list[dict], geo: Geo, o: dict, props: dict | None = None) -> None:
    """The closer framing of a group (see the section's comment). Wide shots, insert angles, shots without a cast and
    pans or tilts of a medium are aimed as before (_frame_subjects). With the prop rule on, a shot about a prop is framed
    for the prop's drawn box (with or without people); a character shot only while the framing rule is on."""
    if o.get("framing"):
        _bring_listener(group, geo, o)
    old = set()
    for si, s in enumerate(group):
        if not _frame_shot(group, si, geo, o, props):
            old.add(si)
    if old:
        _frame_subjects(group, geo, o, only=old)


def _say(cid: str) -> str:
    return cid.replace("_", " ").title()


# ---------------------------------------------------------------- inserts on a part of a character
def parse_part_about(about) -> tuple[str, str] | None:
    """("<id>", "<part>") from an `about` of the form "<character id>:<part>" with a known part; None otherwise
    (a plain id is a prop)."""
    if not isinstance(about, str) or ":" not in about:
        return None
    cid, _, part = about.partition(":")
    cid, part = cid.strip(), part.strip().lower()
    return (cid, part) if cid and part in INSERT_PARTS else None


def part_about(shot: dict) -> tuple[str, str] | None:
    """(character id, part) when the shot's `about` names a part of a character that is in the shot; else None."""
    pa = parse_part_about(shot.get("about"))
    if pa and any(c.get("id") == pa[0] for c in shot.get("characters", [])):
        return pa
    return None


def _union_xywh(boxes: list) -> list[float] | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    return [x0, y0, x1 - x0, y1 - y0]


def part_boxes(parts: dict, body: list | None = None) -> dict[str, list[float]]:
    """The boxes an insert aims at, [x, y, w, h] in drawing units like the head box, from a measured drawing's parts
    (measure_svgs' "parts"). hands: the lower 30 % of the two arms' union (forearms and hands). feet: the lower 25 % of
    the legs' union (`leg-l`, `leg-r`, optional ids) when it has legs, else the bottom 14 % of the body box at its
    full width. eyes: the `eyes` group. A part the drawing lacks is left out."""
    parts = parts or {}
    body = body or parts.get("body")
    out: dict[str, list[float]] = {}
    arms = _union_xywh([parts.get("arm-l"), parts.get("arm-r")])
    if arms:
        out["hands"] = [arms[0], arms[1] + 0.7 * arms[3], arms[2], 0.3 * arms[3]]
    legs = _union_xywh([parts.get("leg-l"), parts.get("leg-r")])
    if legs:
        out["feet"] = [legs[0], legs[1] + 0.75 * legs[3], legs[2], 0.25 * legs[3]]
    elif body:
        out["feet"] = [body[0], body[1] + 0.86 * body[3], body[2], 0.14 * body[3]]
    if parts.get("eyes"):
        out["eyes"] = list(parts["eyes"])
    return out


def _frame_insert(group: list[dict], si: int, geo: Geo, o: dict) -> bool:
    """A close insert on a part of a character (`about` "<id>:<part>"): the camera is aimed so the part's box is
    centred (horizontally; vertically on the close-up eye line) and fills insert_part_share of the frame height,
    zoomed at most framing_zoom_max. The people never move. False when the shot isn't one or the part's box is
    unknown (the shot is then framed as before)."""
    s = group[si]
    pa, cam = part_about(s), s.get("camera")
    if not pa or not cam or not (s.get("framing") in ("close_up", "medium") or s.get("angle") == "insert"):
        return False
    cid, part = pa
    sts = [x for x in simulate(group, cid) if x["shot"] == si]
    if not sts:
        return False
    typ = cam.get("type") or "static"
    if typ not in FRAMED:
        typ = "push_in"
    st = sts[0 if typ == "pull_out" else -1]
    g = geo(cid, st["pose"], st["view"])
    pb = (g.get("parts") or {}).get(part)
    if not pb or pb[2] <= 0 or pb[3] <= 0:
        return False
    b = frame_box(pb, g["ground"], st)
    bw, bh = max(1.0, b[2] - b[0]), max(1.0, b[3] - b[1])
    share = o.get("insert_eyes_share", INSERT_DEFAULTS["insert_eyes_share"]) if part == "eyes" else \
        o.get("insert_part_share", INSERT_DEFAULTS["insert_part_share"])
    zmax = max(1.0, o.get("framing_zoom_max", FRAMING_DEFAULTS["framing_zoom_max"]))
    z = min(zmax, max(1.0, min(share * H / bh, (W - 2 * SIDE_MARGIN) * 0.92 / bw)))
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    eye = o.get("framing_eye_close", FRAMING_DEFAULTS["framing_eye_close"])
    if z > 1.0 + 1e-9:
        ox, oy = (cx * z - W / 2) / (z - 1), (cy * z - eye * H) / (z - 1)
        ox, oy = min(max(ox, 0.0), W), min(max(oy, 0.0), H)
    else:
        ox, oy = W / 2, H / 2
    done = dict(cam, type=typ, focus_x=round(ox / W, 4), focus_y=round(oy / H, 4), **_move(cam, typ, z, 1.0))
    cam.clear()
    cam.update(done)
    s["subject"] = cid
    s["framed"] = round(z, 3)
    s["framing_note"] = f"insert on {cid}'s {part}" + ("" if round(bh * z / H, 3) >= share - 0.005 else
                                                       f": the zoom stops at {zmax:g}x")
    return True


def _frame_shot(group: list[dict], si: int, geo: Geo, o: dict, props: dict | None = None) -> bool:
    """Frame one shot for its subject's size. False when the shot isn't one this pass frames."""
    s = group[si]
    if _frame_insert(group, si, geo, o):
        return True
    framing, cam = s.get("framing"), s.get("camera")
    ids = [c["id"] for c in s.get("characters", [])]
    thing = _prop_target(s, props) if o.get("prop_subjects") else None
    if framing not in ("close_up", "medium") or not cam or not (ids or thing) or s.get("angle") == "insert":
        return False
    if thing is None and not o.get("framing"):
        return False
    typ = cam.get("type") or "static"
    if framing == "close_up" and typ not in FRAMED:
        typ = "push_in"
    if typ not in FRAMED:
        return False                                     # pans and tilts of a medium keep their planned move
    sims = {cid: [x for x in simulate(group, cid) if x["shot"] == si] for cid in ids}
    sims = {c: v for c, v in sims.items() if v}
    if not sims and thing is None:
        return False
    tight_i = 0 if typ == "pull_out" else -1            # the state seen at the move's closest end
    tight = {c: _Target(c, v[tight_i], geo) for c, v in sims.items()}
    wide = {c: _Target(c, v[-1 - tight_i], geo) for c, v in sims.items()}
    if thing is not None:                               # a prop: the box to frame, standing still in the shot
        tight[thing.cid] = wide[thing.cid] = thing
        sub, named, sub_all = thing.cid, True, [thing]
    else:
        named = s.get("subject") in tight
        sub = s.get("subject") if named else max(tight, key=lambda c: tight[c].size)
        # the subject's every state in the shot (a walk, a turn, a pose change): its whole move stays in frame
        sub_all = [_Target(sub, x, geo) for x in sims[sub]]
    n = len(tight)
    share, eye = _framing_target(s, n, o)
    if thing is not None:
        share = o["prop_close_height"] if framing == "close_up" else o["prop_medium_height"]
        eye = o["prop_centre_y"]
    T = tight[sub]
    z_want = share * H / max(1.0, T.size)
    if thing is not None:                               # a wide prop: as much as fits across the frame
        z_want = min(z_want, (W - 2 * SIDE_MARGIN) * 0.92 / max(1.0, T.head[2] - T.head[0]))
    fr0 = float(cam.get("from", 1) or 1)
    z_want = max(z_want, fr0, float(cam.get("to", fr0) or fr0))     # never wider than the planner asked
    stand = T.st["pose"] == "standing"
    if framing == "medium" and stand:
        span = T.body[3] - T.head[1]
        z_want = max(z_want, (1 - o["framing_face_top"] - o["framing_floor_max"]) * H / max(1.0, o["framing_medium_cut"] * span))
    zmax = max(1.0, o["framing_zoom_max"])
    top, bot = o["framing_face_top"] * H, o["framing_face_bottom"] * H
    f_in, f_out = o["framing_listener_in"], o["framing_listener_out"]
    listeners = sorted((c for c in tight if c != sub), key=lambda c: abs(
        (tight[c].head[0] + tight[c].head[2]) / 2 - (T.head[0] + T.head[2]) / 2))

    def limits(z: float, targets: dict, subs: list, ways: tuple) -> tuple | None:
        """The window of fixed points (x range, y range) at zoom z, each listener in or out as `ways` says."""
        xs, ys = [(0.0, W)], [(0.0, H)]
        for t in subs:                      # a medium keeps the whole head inside the sides, a close-up the face;
            # a medium of someone lying keeps their whole body: the head is one end of a long shape (Do Maa, 29 Nov)
            bx = (t.body if t.st.get("pose") == "lying" else t.head) if framing == "medium" else t.face
            xs.append(_axis(SIDE_MARGIN, W - SIDE_MARGIN, bx[0], bx[2], z))
            if isinstance(t, _PropBox):     # a prop may pass under the captions, never off the frame
                ys.append(_axis(top, PROP_BOTTOM * H, t.face[1], t.face[3], z))
            else:
                ys.append(_axis(top, bot, t.head[1] if framing == "medium" else t.face[1], t.face[3], z))
        for c, way in zip(listeners, ways):
            t = targets[c]
            w = (t.head[2] - t.head[0]) * z
            if way == "in" and t.st.get("pose") == "lying":
                bw, f_lie = (t.body[2] - t.body[0]) * z, o.get("framing_lying_in", 0.85)
                xs.append(_axis(-(1 - f_lie) * bw, W + (1 - f_lie) * bw, t.body[0], t.body[2], z))
                ys.append(_axis(top, bot, t.face[1], t.face[3], z))
            elif way == "in":
                xs.append(_axis(-(1 - f_in) * w, W + (1 - f_in) * w, t.head[0], t.head[2], z))
                ys.append(_axis(top, bot, t.face[1], t.face[3], z))
            elif way == "left":
                xs.append(_axis(-1e9, f_out * w, t.head[0], t.head[2], z))
            elif way == "right":
                xs.append(_axis(W - f_out * w, 1e9, t.head[0], t.head[2], z))
            # "any": the last resort, no limit on this listener
        mx, my = _meet(xs), _meet(ys)
        return (mx, my) if mx and my else None

    # listeners' ways, best first: everyone in; then the farthest out first; in a medium the nearest stays in if it can
    combos = sorted(itertools.product(("in", "left", "right"), repeat=len(listeners)),
                    key=lambda w: (sum(x != "in" for x in w), -sum(i for i, x in enumerate(w) if x != "in")))
    hx = (T.head[0] + T.head[2]) / 2
    others = [(tight[c].head[0] + tight[c].head[2]) / 2 for c in listeners]
    tx = target_x(s, looks(T.st), n == 1, hx, sum(others) / len(others) if others else None, o) \
        if o.get("compose") and thing is None else (W / 2 if thing is not None and n == 1 else hx)
    fy = (T.face[1] + T.face[3]) / 2

    def try_at(z: float, pool: list):
        for ways in pool:
            win = limits(z, tight, sub_all, ways)
            if not win:
                continue
            (xlo, xhi), (ylo, yhi) = win
            if z > 1.0 + 1e-9:
                px, py = (hx * z - tx) / (z - 1), (fy * z - eye * H) / (z - 1)
                if framing == "medium" and stand:
                    py = min(py, (T.body[3] * z - H * (1 - o["framing_floor_max"])) / (z - 1))
            else:
                px, py = W / 2, H / 2
            ox, oy = min(max(px, xlo), xhi), min(max(py, ylo), yhi)
            for k in (1.0, 0.66, 0.33, 0.0):            # the planned strength, then a gentler move
                mv = _move(cam, typ, z, k)
                zw = mv["to"] if typ == "pull_out" else mv["from"]
                ww = limits(zw, wide, [wide[sub]], ways)
                if ww and ww[0][0] - 1e-6 <= ox <= ww[0][1] + 1e-6 and ww[1][0] - 1e-6 <= oy <= ww[1][1] + 1e-6:
                    return ox, oy, mv, ways, k
        return None

    # a medium shares its frame with the nearest listener when it can (the zoom gives way); a close-up may leave
    # listeners out to keep its subject close
    pools = [combos]
    if listeners and not named:
        pools = [[w for w in combos if all(x == "in" for x in w)], combos]      # no subject: frame them all
    elif framing == "medium" and listeners:
        pools = [[w for w in combos if w[0] == "in"], combos]
    found = None
    for pool in pools:
        z = min(max(1.0, z_want), zmax)
        while found is None:
            found = try_at(z, pool)
            if found is not None or z <= 1.0 + 1e-9:
                break
            z = max(1.0, round(z - 0.05, 3))
        if found is not None:
            break
    if found is None and listeners:
        # no zoom keeps every listener wholly in or out (someone lying across the frame is neither): frame the subject
        # alone rather than keep a planned move that may push its own head off the edge (Do Maa, 29 Nov: a crash zoom
        # on the boy ended with a quarter of his face past the frame because the woman beside him fitted no way)
        z = min(max(1.0, z_want), zmax)
        while found is None:
            found = try_at(z, [("any",) * len(listeners)])
            if found is not None or z <= 1.0 + 1e-9:
                break
            z = max(1.0, round(z - 0.05, 3))
    if found is None:
        _frame_subjects(group, geo, o, only={si})
        s["framing_note"] = (f"{s.get('framing').replace('_', '-')} of {_say(sub)}: framed as before; at any zoom "
                             + ("it would leave the frame or a face would reach the captions" if thing is not None else
                                "a face would reach the captions or the top band, or a head would leave the frame"))
        return True
    ox, oy, mv, ways, k = found
    done = dict(cam, type=typ, focus_x=round(ox / W, 4), focus_y=round(oy / H, 4), **mv)
    cam.clear()
    cam.update(done)
    s["framed"] = round(z, 3)                            # the settled zoom: the shot's animator is told (s6_compose)
    got = round(T.size * z / H, 3)
    notes = []
    if z < min(z_want, zmax) - 0.01 or z_want > zmax + 0.01:
        why = (f"the zoom stops at {zmax:g}x" if z_want > zmax + 0.01 and z >= zmax - 0.01 else
               _why(min(z_want, zmax), listeners, tight, T, o, framing, [w for w in found[3]]))
        if got < share - 0.005:
            what = "drawing is" if thing is not None else "face is"
            notes.append(f"{_say(sub)}'s {what} {got:.2f} of the frame height (aim {share:.2f}): {why}")
        elif framing == "medium" and stand:
            notes.append(f"the frame shows {_say(sub)} lower down than a medium shot should: {why}")
    out = [c for c, w in zip(listeners, ways) if w != "in"]
    if out:
        notes.append(f"{', '.join(_say(c) for c in out)} {'is' if len(out) == 1 else 'are'} left out of the frame "
                     f"to keep {_say(sub)} close")
    if k < 1.0:
        notes.append("the camera move is gentler than planned, so both its ends stay in frame")
    if notes:
        s["framing_note"] = "; ".join(notes)
    else:
        s.pop("framing_note", None)
    return True


def _why(z: float, listeners: list, tight: dict, T: "_Target", o: dict, framing: str, ways: list) -> str:
    """Words for what stops the zoom at z (a creator reads them on the storyboard)."""
    top, bot = o["framing_face_top"] * H, o["framing_face_bottom"] * H
    span = (T.head[3] if framing == "medium" else T.face[3]) - (T.head[1] if framing == "medium" else T.face[1])
    if isinstance(T, _PropBox):
        if span * z > PROP_BOTTOM * H - top:
            return "the drawing would not fit between the top band and the bottom of the frame"
    elif span * z > bot - top:
        return "the head would not fit between the top band and the captions" if framing == "medium" else \
            "the face would not fit between the top band and the captions"
    bx = T.head if framing == "medium" else T.face
    if (bx[2] - bx[0]) * z > W - 2 * SIDE_MARGIN:
        return "it would be wider than the frame"
    kept = [c for c, w in zip(listeners, ways) if w == "in"]
    low = [c for c in kept if tight[c].face[3] > T.face[3] + 0.25 * (T.face[3] - T.face[1])]
    if low:
        return f"{_say(low[0])}'s face would reach the captions"
    if kept:
        return f"{_say(kept[0])} has to stay in the frame with them"
    return "its move in the shot would leave the frame"


def _union(boxes: list[list[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _anchor(lo_edge: float, hi_edge: float, a: float, b: float, z: float, pref: float, size: float) -> float | None:
    """On one axis, the zoom fixed point O nearest `pref` (and inside the frame) for which [a, b] zoomed by z about
    O stays inside [lo_edge, hi_edge]: O + (b - O) z <= hi and O + (a - O) z >= lo. None if impossible."""
    if z <= 1.0 + EPS:
        return min(max(pref, 0.0), size) if lo_edge <= a and b <= hi_edge else None
    o_min = max((b * z - hi_edge) / (z - 1), 0.0)
    o_max = min((a * z - lo_edge) / (z - 1), size)
    if o_min > o_max:
        return None
    return min(max(pref, o_min), o_max)


def _inside(h: list[float]) -> bool:
    return HEAD_TOP <= h[1] and h[3] <= HEAD_BOT and SIDE_MARGIN <= h[0] and h[2] <= W - SIDE_MARGIN


def _sync_entries(group: list[dict]) -> None:
    """Continuous shots' entries = where the actor really is when the shot starts (the renderer ignores them)."""
    for cid in _cast(group):
        first = _sources(group, cid)[0]
        for st in simulate(group, cid):
            s = group[st["shot"]]
            entry = next((c for c in s.get("characters", []) if c.get("id") == cid), None)
            if entry is None or entry is first or abs(st["t"] - s["start"]) > EPS:
                continue
            same = abs(st["scale"] - float(first["scale"])) < 1e-9      # a walked size is carried on (old plans: same)
            entry["x"], entry["y"], entry["scale"] = (round(st["x"], 4), round(st["y"], 4),
                                                      first["scale"] if same else round(st["scale"], 3))


def stage(shots: list[dict], geo: Geo, lines: list[dict] | None = None, depth: dict | None = None,
          opts: dict | None = None, props: dict | None = None, names: dict | None = None) -> list[dict]:
    """Deterministic staging for a series plan (see the module docstring). Returns new shots.

    With `lines` (the part's timed lines) each shot gets its main subject (`subject`). `opts` (see `options`) switches
    on the composition (thirds and looking room) and the depth scale; `depth` is {(setting, angle): {"ground",
    "horizon"}} in frame px for the deep set angles. Without `opts` staging works as it did before decision 0039."""
    out = copy.deepcopy(shots)
    o = opts or {}
    for s in out:                           # a shot about a prop (rule storyboard.prop-subjects): named or plain
        if part_about(s):                   # ... or a part of a character in it (an insert): kept as it is
            continue
        if not o.get("prop_subjects"):
            s.pop("about", None)
        elif not actmod.thing_subject(s):
            s.pop("about", None)
            thing = infer_about(s, props, names)
            if thing:
                s["about"] = thing
    if lines is not None:
        for s in out:
            s["subject"] = actmod.main_subject(s, lines)
    geo0 = geo
    for group in groups_of(out):
        h = _group_height(group, o)
        geo = _height_geo(geo0, h, o)       # every fit below measures the figure as this camera shows it
        _walk_upright(group)
        _place_kneelers(group, geo)
        _walk_upright(group)
        if h != "eye":
            _height_ground(group, depth, h, o)
            _height_scale(group, h, o)
        spent = _compose(group, geo, o) if o.get("compose") else 0.0
        if o.get("depth"):
            _depth(group, geo, depth, o)
        if o.get("walk_depth"):
            _walk_depth(group, geo, depth, o)
        for _ in range(3):
            _fit_band(group, geo)
            _same_depth(group, geo)
            _fit_sides(group, geo)
            _place_kneelers(group, geo)
            _walk_upright(group)
            _clear_lying(group, geo)
            _separate(group, geo)
            if o.get("depth"):
                _depth(group, geo, depth, o)
            if o.get("walk_depth"):
                _walk_depth(group, geo, depth, o)
            if not problems(group, geo):
                break
        if o.get("compose"):
            _compose(group, geo, o, spent)  # again on the fitted cast: the shift keeps everyone apart and in frame
        _fit_band(group, geo)
        _fit_sides(group, geo)
        _separate(group, geo)              # the side fit can push someone back onto a neighbour; _separate keeps frames
        if o.get("walk_depth"):            # the group may have moved: the walks' sizes follow the final places
            _walk_depth(group, geo, depth, o)
            _fit_band(group, geo)
            _fit_sides(group, geo)
        _relax(group, geo)                 # still no fit: calm the camera, then shrink the cast a little
        if o.get("prop_subjects"):
            _clear_props(group, geo, props, o)     # a shot's subject prop is not hidden behind people
        if o.get("framing") or o.get("prop_subjects") or any(part_about(x) for x in group):
            _frame_sizes(group, geo, o, props)     # closer framing: sizes from the rules; other shots as before
        else:
            _frame_subjects(group, geo, o)
        _sync_entries(group)
    return out
