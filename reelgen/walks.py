"""Walks turn the character the way it goes (decision 0032, angles phase 3a).

A `walk_to` used to slide the character across the frame while it kept facing the camera, its legs swinging sideways
(a crabwalk). Now, before every walk, code adds a `turn` to the drawing that fits the direction in this shot's camera
frame (reelgen/views.py drawings; the nearest one the character has, camera_angles.drawn):

- across the frame: the side view, facing the way it walks (the kit's walk cycle swings its legs forward and back
  round the hips and its arms the other way, steps matched to the distance: assets/kit/kit.js walkTo);
- towards the camera (down the frame): the front view; away (up the frame): the back view.

When it arrives it turns back to the drawing it had before, a beat later, unless the shot ends first or another
action starts right then. A planner's own turns and poses are kept; a seated or kneeling character is left alone.
"""
from __future__ import annotations

from reelgen.camera_angles import drawn

MIN_MOVE = 0.03        # frame fractions: a smaller move is a shuffle, not a walk, and keeps its drawing
ACROSS = 0.8           # a walk is "across" when its sideways move is at least this share of its up/down move
SETTLE = 0.12          # seconds after arriving before the character turns back
TAIL = 0.15            # ... and the turn back needs this much shot left


def walk_view(dx: float, dy: float, have: list[str]) -> tuple[str, str | None] | None:
    """(view, facing) for a walk that moves (dx, dy) in frame fractions; None for a move too small to turn for."""
    if max(abs(dx), abs(dy)) < MIN_MOVE:
        return None
    if abs(dx) >= ACROSS * abs(dy):
        return drawn("side", have), ("right" if dx > 0 else "left")
    return ("front", None) if dy > 0 else (drawn("back", have), None)


def add_walk_turns(shots: list[dict], views_of: dict[str, list[str]]) -> list[dict]:
    """Add the turns around every walk (in place); returns the shots. Walks in a row stay turned between them and
    the character turns back, after the last, to the drawing it had before it started walking."""
    for s in shots:
        end_of_shot = float(s.get("end") or 0.0)
        for c in s.get("characters", []):
            have = views_of.get(c["id"], ["front"])
            x, y = c.get("x"), c.get("y")
            rest = (c.get("view") or "front", c.get("facing") or "right")     # the drawing it has when not walking
            cur = rest
            seated = (c.get("pose") or "standing") != "standing"
            acts = sorted(c.get("actions") or [], key=lambda a: float(a.get("t") or 0.0))
            starts = [float(a.get("t") or 0.0) for a in acts]
            out: list[dict] = []
            for a in acts:
                out.append(a)
                kind = a.get("kind")
                if kind == "turn":
                    rest = cur = (a.get("view") or cur[0], a.get("facing") or cur[1])
                elif kind == "pose_to":
                    seated = (a.get("pose") or "standing") != "standing"
                if kind != "walk_to" or seated or None in (a.get("x"), a.get("y"), x, y):
                    continue
                t, dur = float(a["t"]), float(a.get("dur") or 0.0)
                turn = walk_view(float(a["x"]) - float(x), float(a["y"]) - float(y), have)
                x, y = a["x"], a["y"]
                if turn is None:
                    continue
                walking = (turn[0], turn[1] or cur[1])
                if walking != cur:
                    out.insert(len(out) - 1, _turn(t, *walking))
                cur = walking
                back = round(t + dur + SETTLE, 3)
                busy = any(t + dur - 0.01 <= st <= back + 0.3 for st in starts if st > t)
                if cur != rest and back < end_of_shot - TAIL and not busy:
                    out.append(_turn(back, *rest))
                    cur = rest
            c["actions"] = sorted(out, key=lambda a: float(a.get("t") or 0.0))
    return shots


def _turn(t: float, view: str, facing: str) -> dict:
    return {"kind": "turn", "t": round(t, 3), "dur": None, "x": None, "y": None, "view": view, "facing": facing,
            "heading": None, "pose": None, "hand": None, "to": None, "auto": "walk"}
