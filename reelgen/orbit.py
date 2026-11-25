"""Orbit shots: the camera circles round the subject and the drawings follow it (decision 0035, camera playbook).

`orbit_left` / `orbit_right` move the camera round the place (reelgen/camera_angles.py: `orbit_right` increases its
angle, 0 front -> 45 three-quarter -> 90 side, `orbit_left` decreases it). The kit slides the set's layers with parallax
and, when the setting has another drawn angle that far round, crossfades to it (`to_angle`). Characters keep their place
but are seen from a new side, so as the camera passes the thresholds of camera_angles.view_for their drawing changes:
this module finds those moments and writes them into the plan as `turn` actions (`auto: "orbit"`) that the kit's
existing variant swap plays. Free props do the same through prop_angles (`orbit_views`).

    plan(shots, cameras, views_of)  adds `orbit` to each orbit shot and the auto turns; later continuous shots of the
                                    group get `camera_deg` and drawings picked for where the camera ended up
    prune(shots)                    after staging: a shot that is no longer an orbit loses all of that

Pure functions, no I/O. A character that walks or changes pose in an orbit shot is left alone (its drawing already
follows the walk), as is one without a heading or not standing.
"""
from __future__ import annotations

from reelgen import staging
from reelgen.camera_angles import CAMERAS, HEADINGS, drawn

TYPES = ("orbit_left", "orbit_right")
ORBIT_DEG = 30        # how far round the camera goes when the place has no drawing that far round
MAX_DEG = 90          # a second drawing of the place is a target only up to this far round
MIN_STEP = 20         # ... and at least this far
SAMPLES = 120         # the camera's angle is sampled this often to find where a drawing changes
BISECT = 20
NEAR_END = 0.08       # an auto turn this close to the shot's end is not worth playing
AFTER_OWN = 0.15      # ... nor one this soon after the character's own turn
TURNED = ("three_quarter", "side")


def _norm(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def ease(p: float) -> float:
    """power2.inOut, as the kit eases the camera (motion_cam_ease)."""
    p = min(1.0, max(0.0, p))
    return 2 * p * p if p < 0.5 else 1 - (-2 * p + 2) ** 2 / 2


def target(setting: str, angle: str, direction: int, cameras: dict, default_deg: float = ORBIT_DEG) -> tuple[float, str | None]:
    """(degrees to go round, the angle of the same setting that ends there). The nearest other angle of the setting
    that lies MIN_STEP-MAX_DEG round in `direction` (+1 right, -1 left); else `default_deg` and no second drawing."""
    c0 = CAMERAS[cameras.get((setting, angle), "front")]
    best: tuple[float, str] | None = None
    for (st, name), cam in cameras.items():
        if st != setting or name == angle:
            continue
        delta = _norm(CAMERAS[cam] - c0) * direction
        if MIN_STEP <= delta <= MAX_DEG and (best is None or delta < best[0]):
            best = (float(delta), name)
    return best if best else (float(default_deg), None)


def cam_deg(shot: dict, t: float) -> float:
    """The camera's angle in degrees at time t: eased along the orbit in an orbit shot, else where the shot sits."""
    o = shot.get("orbit")
    if o and shot.get("camera", {}).get("type") in TYPES:
        d = max(1e-6, float(shot["end"]) - float(shot["start"]))
        return float(o["from_camera"]) + o["dir"] * float(o["deg"]) * ease((t - float(shot["start"])) / d)
    if shot.get("camera_deg") is not None:
        return float(shot["camera_deg"])
    return float(CAMERAS[shot.get("camera_angle") or "front"])


def view_at(heading_deg: float, cam: float) -> tuple[str, str | None]:
    """camera_angles.view_for on numbers: (view, facing) of something facing `heading_deg` seen from `cam`."""
    r = _norm(heading_deg - cam)
    a = abs(r)
    view = "front" if a < 22.5 else "three_quarter" if a < 67.5 else "side" if a < 112.5 else "back"
    return view, (None if view in ("front", "back") else ("right" if r > 0 else "left"))


def _state(h: float, cam: float, have: list[str], carry: str) -> tuple[str, str]:
    """(drawing, facing) for a heading and camera; a front or back drawing keeps the facing it had."""
    v, f = view_at(h, cam)
    d = drawn(v, have)
    return d, (f or carry) if d in TURNED else carry


def changes(t0: float, t1: float, state, start: tuple[str, str], own: set[float]) -> list[tuple[float, tuple[str, str]]]:
    """[(t, new state)]: where `state(t, carry)` -> (drawing, facing) changes after `start` over t0-t1, sampled and
    bisected; the character's own turn times are sampled too so a step there is found exactly."""
    times = sorted({round(t0 + (t1 - t0) * i / SAMPLES, 6) for i in range(SAMPLES + 1)} | own)
    out: list[tuple[float, tuple[str, str]]] = []
    cur = start
    for a, b in zip(times, times[1:]):
        nxt = state(b, cur[1])
        if nxt == cur:
            continue
        lo, hi = a, b
        for _ in range(BISECT):
            mid = (lo + hi) / 2
            if state(mid, cur[1]) == cur:
                lo = mid
            else:
                hi = mid
        out.append((hi, state(hi, cur[1])))
        cur = state(b, cur[1])
    return out


def _headings(c: dict) -> list[tuple[float, float]]:
    """[(t, heading degrees)]: where the character faces when the shot starts (t = -inf) and after each of its turns."""
    out = [(float("-inf"), float(HEADINGS[c["heading"]]))]
    for a in sorted((a for a in c.get("actions") or [] if a.get("kind") == "turn" and a.get("heading") in HEADINGS),
                    key=lambda a: float(a["t"])):
        out.append((float(a["t"]), float(HEADINGS[a["heading"]])))
    return out


def _heading_at(tl: list[tuple[float, float]], t: float) -> float:
    return next(h for ts, h in reversed(tl) if ts <= t + 1e-9)


def _eligible(c: dict) -> bool:
    return (c.get("heading") in HEADINGS and (c.get("pose") or "standing") == "standing"
            and not any(a.get("kind") in ("walk_to", "pose_to") for a in c.get("actions") or []))


def _repick(shot: dict, cam: float, views_of: dict) -> None:
    """Drawings of every eligible character at the start of the shot and at each of its own turns, for camera `cam`."""
    for c in shot.get("characters") or []:
        if not _eligible(c):
            continue
        have = views_of.get(c["id"], ["front"])
        v, f = view_at(HEADINGS[c["heading"]], cam)
        c["view"] = drawn(v, have)
        if f:
            c["facing"] = f
        for a in c.get("actions") or []:
            if a.get("kind") == "turn" and a.get("heading") in HEADINGS and a.get("auto") != "orbit":
                v, f = view_at(HEADINGS[a["heading"]], cam_deg(shot, float(a["t"])) if shot.get("orbit") else cam)
                a["view"] = drawn(v, have)
                if f:
                    a["facing"] = f


def _auto_turn(t: float, view: str, facing: str, heading: str | None) -> dict:
    return {"kind": "turn", "t": round(t, 3), "dur": None, "x": None, "y": None, "view": view, "facing": facing,
            "heading": heading, "pose": None, "hand": None, "to": None, "auto": "orbit"}


def _swaps(shot: dict, c: dict, have: list[str]) -> list[dict]:
    """The auto turns a character needs as the camera moves through an orbit shot."""
    a0, a1 = float(shot["start"]), float(shot["end"])
    tl = _headings(c)
    own = [float(a["t"]) for a in c.get("actions") or [] if a.get("kind") == "turn" and a.get("heading") in HEADINGS]
    start = _state(HEADINGS[c["heading"]], cam_deg(shot, a0), have, c.get("facing") or "right")
    out = []
    for t, now in changes(a0, a1, lambda t, carry: _state(_heading_at(tl, t), cam_deg(shot, t), have, carry), start,
                           {x for x in own if a0 < x < a1}):
        near_own = any(0.0 <= t - o < AFTER_OWN for o in own)
        if t <= a1 - NEAR_END and not near_own:
            h = _heading_at(tl, t)
            out.append(_auto_turn(t, now[0], now[1], next((k for k, d in HEADINGS.items() if d == h), None)))
    return out


def plan(shots: list[dict], cameras: dict, views_of: dict, default_deg: float = ORBIT_DEG) -> list[dict]:
    """Add `orbit` to every orbit shot and the auto turns of its characters, and re-pick the drawings of the shots
    that follow an orbit inside the same DOM group (in place; returns the shots)."""
    for group in staging.groups_of(shots):
        if not any((s.get("camera") or {}).get("type") in TYPES for s in group):
            continue
        host = group[0]
        cur = float(CAMERAS[host.get("camera_angle") or cameras.get((host.get("setting"), host.get("angle")), "front")])
        first_orbit, moved = True, False
        for s in group:
            typ = (s.get("camera") or {}).get("type")
            if typ in TYPES:
                d = 1 if typ == "orbit_right" else -1
                if first_orbit:
                    deg, to_angle = target(s.get("setting"), s.get("angle"), d, cameras, default_deg)
                else:                       # one second drawing per group: later orbits are parallax only
                    deg, to_angle = float(default_deg), None
                first_orbit = False
                s["orbit"] = {"dir": d, "deg": deg, "from_camera": cur, "to_camera": cur + d * deg, "to_angle": to_angle}
                _repick(s, cur, views_of)
                for c in s.get("characters") or []:
                    if _eligible(c):
                        c["actions"] = sorted((c.get("actions") or []) + _swaps(s, c, views_of.get(c["id"], ["front"])),
                                              key=lambda a: float(a.get("t") or 0.0))
                cur += d * deg
                moved = True
            elif moved:
                s["camera_deg"] = cur
                _repick(s, cur, views_of)
    return shots


def prune(shots: list[dict], views_of: dict | None = None) -> list[dict]:
    """After staging (which may calm a camera to static): a shot that is no longer an orbit loses its orbit info and
    auto turns; a continuous shot after it loses `camera_deg` (and, given `views_of`, gets its drawings back)."""
    for group in staging.groups_of(shots):
        undone = False
        for s in group:
            if s.get("orbit") and (s.get("camera") or {}).get("type") not in TYPES:
                del s["orbit"]
                for c in s.get("characters") or []:
                    c["actions"] = [a for a in c.get("actions") or [] if a.get("auto") != "orbit"]
                undone = True
            if undone and "camera_deg" in s and not s.get("orbit"):
                del s["camera_deg"]
                if views_of is not None:
                    _repick(s, float(CAMERAS[s.get("camera_angle") or "front"]), views_of)
    return shots
