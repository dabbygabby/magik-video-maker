"""Pose library for the rubber-hose rig (assets/kit/hose.js): gestures, body spots and tracks."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB_PATH = ROOT / "assets/kit/poses.json"
STANCE = "rest"      # "whatever stance this drawing is in"; the kit points it at the right stance per drawing
LEGACY = ("arm_raise_l", "arm_raise_r", "point_l", "point_r")
IN, OUT = 0.3, 0.4

_NEG = {"lean", "spine", "head_tilt", "body_x", "foot_x_l", "foot_x_r"}
_PX = {"body_x", "body_y", "shrug", "head_nod", "crunch", "foot_x_l", "foot_x_r", "foot_y_l", "foot_y_r"}
_SIDE = re.compile(r"^(.*)_([lr])$")


@lru_cache(maxsize=1)
def library() -> dict:
    return json.loads(LIB_PATH.read_text(encoding="utf-8"))


def gesture_help() -> dict[str, str]:
    out = {}
    for name, g in library()["gestures"].items():
        if g.get("legacy"):
            continue
        if g.get("sided"):
            out[f"{name}_l"] = f"{g['help']} (left arm)"
            out[f"{name}_r"] = f"{g['help']} (right arm)"
        else:
            out[name] = g["help"]
    return out


def gesture_names() -> list[str]:
    return list(gesture_help())


def spot_names() -> list[str]:
    return list(library()["spots"])


def load(path) -> dict | None:
    try:
        if not path:
            return None
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if isinstance(d, dict) and all(k in d for k in ("arms", "legs", "parts")):
        return d
    return None


def scale_of(rig: dict) -> float:
    l = rig["legs"]["l"]
    return (l["thigh"] + l["shin"]) / library()["authored"]["leg"]


def _swap(name: str) -> str:
    m = _SIDE.match(name)
    return f"{m.group(1)}_{'r' if m.group(2) == 'l' else 'l'}" if m else name


def mirror(pose: dict) -> dict:
    out = {}
    for k, v in pose.items():
        if k.startswith("reach_") and isinstance(v, (list, tuple)):
            if v and isinstance(v[0], str):
                v = [_swap(v[0]), -(v[1] if len(v) > 1 else 0) or 0, v[2] if len(v) > 2 else 0]
            else:
                v = list(v)
        elif k in _NEG and isinstance(v, (int, float)):
            v = -v
        out[_swap(k)] = v
    return out


def _scaled(pose: dict, s: float) -> dict:
    out = {}
    for k, v in pose.items():
        if k in _PX and isinstance(v, (int, float)):
            v = round(v * s, 2)
        elif k.startswith("reach_") and isinstance(v, (list, tuple)) and v and isinstance(v[0], str):
            v = [v[0], round(v[1] * s, 2), round(v[2] * s, 2)]
        out[k] = v
    return out


PROFILE = {"facing": "right"}   # a side-view rig is drawn facing the viewer's right (decision 0033)
_ARM_ANGLES = ("shoulder", "elbow", "wrist")


def is_profile(rig: dict | None) -> bool:
    return bool(rig) and rig.get("view") == "side"


def _swap_sides(pose: dict) -> dict:
    """The same pose done by the other arm, nothing mirrored (seen from the side, left and right are near and far)."""
    out = {}
    for k, v in pose.items():
        if k.startswith("reach_") and isinstance(v, (list, tuple)) and v and isinstance(v[0], str):
            v = [_swap(v[0]), *v[1:]]
        out[_swap(k)] = v
    return out


def profile_pose(pose: dict) -> dict:
    """A front gesture as a profile pose facing right. The library counts an arm's angles outward from the body; in a
    right-facing profile "outward" is forward for the right arm and backward for the left one, so the left arm's
    angles change sign and both arms do the gesture forward. Body numbers (lean, nod, shrug...) keep their meaning:
    a lean is a bow forward, a head tilt a nod."""
    out = {}
    for k, v in pose.items():
        m = _SIDE.match(k)
        if m and m.group(2) == "l" and m.group(1) in _ARM_ANGLES and isinstance(v, (int, float)):
            v = -v
        out[k] = v
    return out


def poses_for(rig: dict) -> dict[str, dict]:
    s = scale_of(rig)
    if is_profile(rig):
        table: dict[str, dict] = {STANCE: dict(PROFILE), "standing": dict(PROFILE)}
        for name, g in library()["gestures"].items():
            base = _scaled(g["pose"], s)
            if g.get("sided"):
                table[f"{name}_r"] = {"from": STANCE, **profile_pose(base)}
                table[f"{name}_l"] = {"from": STANCE, **profile_pose(_swap_sides(base))}
            else:
                table[name] = {"from": STANCE, **profile_pose(base)}
        return table
    table = {STANCE: {}, "standing": {}}
    for name, g in library()["gestures"].items():
        base = _scaled(g["pose"], s)
        if g.get("sided"):
            table[f"{name}_r"] = {"from": STANCE, **base}
            table[f"{name}_l"] = {"from": STANCE, **mirror(base)}
        else:
            table[name] = {"from": STANCE, **base}
    for name, st in (rig.get("stances") or {}).items():
        table[name] = st["pose"]
    return table


def stance_names(rig: dict) -> list[str]:
    return ["standing", *(rig.get("stances") or {})]


def spot_reach(spot: str, hand: str, rig: dict) -> dict:
    spots = library()["spots"]
    if spot not in spots:
        raise ValueError(f"unknown spot {spot!r}; known: {', '.join(spots)}")
    if hand not in ("l", "r"):
        raise ValueError(f"unknown hand {hand!r}; use 'l' or 'r'")
    sp, s = spots[spot], scale_of(rig)
    pose = {"reach_r": [sp["anchor"].replace("{s}", "r"), round(sp["dx"] * s, 2), round(sp["dy"] * s, 2)],
            "hand_r": sp["hand"]}
    return pose if hand == "r" else mirror(pose)


def point_reach(x: float, y: float, hand: str, shape: str = "open") -> dict:
    if hand not in ("l", "r"):
        raise ValueError(f"unknown hand {hand!r}; use 'l' or 'r'")
    return {f"reach_{hand}": [round(x, 1), round(y, 1)], f"hand_{hand}": shape}


def track(start: float, items: list[dict], antic: dict | None = None) -> list[dict]:
    """The pose keys of a rigged actor over a group: [{t, pose, dur, ease, part?}], the first key its stance.

    `antic` {share, dur} (the rulebook's motion_anticipation and motion_anticipation_dur, decision 0037) puts an
    anticipation key before every move: for `dur` seconds before it the body goes `share` of the move the other way
    (hose.js reads `part: -share`), so the move itself lands at its planned time. A move too close to the start of the
    group to wind up first starts after its wind-up instead."""
    keys = [{"t": round(start, 3), "pose": STANCE}]
    share = float((antic or {}).get("share") or 0.0)
    a_dur = float((antic or {}).get("dur") or 0.0) if share > 0 else 0.0
    evs = sorted(({**it, "t": max(float(it["t"]), start + a_dur)} for it in items), key=lambda it: it["t"])
    for i, it in enumerate(evs):
        t = it["t"]
        hold = max(float(it.get("hold", 0.8)), 0.2)
        sparse = isinstance(it["pose"], dict)
        pose = {"from": STANCE, **it["pose"]} if sparse else it["pose"]   # a reach keeps the body's stance (seated stays seated)
        if a_dur > 0:
            keys.append({"t": round(t - a_dur, 3), "pose": pose, "dur": round(a_dur, 3), "ease": "inOut",
                         "part": -round(share, 3)})
        keys.append({"t": round(t, 3), "pose": pose, "dur": IN, "ease": "inOut" if sparse else "back"})
        out_t = t + IN + hold
        if i + 1 < len(evs) and evs[i + 1]["t"] - a_dur < out_t:      # the next move (its wind-up) comes first
            continue
        keys.append({"t": round(out_t, 3), "pose": STANCE, "dur": OUT, "ease": "inOut"})
    keys.sort(key=lambda k: k["t"])
    return keys


# ---------------------------------------------------------------- the bible side
def hose_file(bible_char: dict | None) -> str | None:
    """Where a character's hose file is, relative to the job folder (bible `hose.file`); None when it has no rig."""
    h = (bible_char or {}).get("hose")
    return (h.get("file") if isinstance(h, dict) else h) or None


def bible_stances(bible_char: dict | None) -> list[str]:
    """Stances other than standing that the character's rig can take (bible `hose.stances`)."""
    h = (bible_char or {}).get("hose")
    return list(h.get("stances") or []) if isinstance(h, dict) else []


def attach(bible_char: dict, rel: str, rig: dict) -> None:
    """Record a hose file on a bible character. For every stance the rig has, the pose entry's head box becomes the
    standing head moved by the stance's body offset, because the rig (not a pose drawing) is what the video shows;
    a stance with no drawing gets an entry without `svg`, so the planner can still use and stage it."""
    stances = stance_names(rig)[1:]
    bible_char["hose"] = {"file": rel, "stances": stances}
    front = ((bible_char.get("poses") or {}).get("standing") or {}).get("rig") or bible_char.get("rig") or {}
    vb, ground = list(rig.get("viewbox") or [600, 900]), list(rig.get("ground") or [300, 880])
    for name in stances:
        pose = (rig["stances"][name] or {}).get("pose") or {}
        dx, dy = float(pose.get("body_x") or 0), float(pose.get("body_y") or 0)
        entry = bible_char.setdefault("poses", {}).setdefault(name, {"viewbox": vb, "ground": ground, "rig": {}})
        entry["hose"] = True
        measured = entry.setdefault("rig", {})
        hb, bb = front.get("head_bbox"), front.get("bbox")
        if hb:
            measured["head_bbox"] = [round(hb[0] + dx, 1), round(hb[1] + dy, 1), hb[2], hb[3]]
        if bb and not measured.get("bbox"):
            measured["bbox"] = [round(bb[0] + dx, 1), round(bb[1] + dy, 1), bb[2], round(bb[3] - dy, 1)]
        measured.setdefault("pivots", front.get("pivots"))


def _sha(svg_text: str) -> str:
    import hashlib
    return hashlib.sha1(svg_text.strip().encode("utf-8")).hexdigest()


def stamp(rig: dict, svg_text: str) -> dict:
    """Record which drawing a rig was made from. A rig redraws the character from that drawing's parts, so on any
    other drawing it would show the old character."""
    rig["drawing_sha1"] = _sha(svg_text)
    return rig


def fits(rig: dict | None, svg_text: str | None) -> bool:
    """True when the rig was made from this drawing (or carries no stamp, like the first hand-made one)."""
    if not rig or svg_text is None:
        return False
    return not rig.get("drawing_sha1") or rig["drawing_sha1"] == _sha(svg_text)
