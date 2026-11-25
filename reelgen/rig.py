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


CYCLE = "~b"     # a repeating gesture's other pose is in the pose table as "<gesture>~b" (wave, clap, a finger wag...)


def gesture_of(name: str) -> dict | None:
    """The library entry of a planner gesture name ("wave_r" -> the "wave" entry), or None."""
    g = library()["gestures"]
    if name in g and not g[name].get("sided"):
        return g[name]
    m = _SIDE.match(name)
    if m and m.group(1) in g and g[m.group(1)].get("sided"):
        return g[m.group(1)]
    return None


def covers_face(name: str) -> bool:
    """Does this gesture (or body spot, for a reach) put a hand over part of the face (decision 0038)?"""
    g = gesture_of(name) or library()["spots"].get(name)
    return bool(g and g.get("covers_face"))


def own_speed(name: str) -> str | None:
    """The speed a gesture has when the moment doesn't set one (a forehead slap snaps, wiping a tear is slow)."""
    g = gesture_of(name)
    return (g or {}).get("speed") or None


def cycle_period(name: str) -> float | None:
    """Seconds one round trip of a repeating gesture takes (a wave, a clap), or None for a held pose."""
    c = (gesture_of(name) or {}).get("cycle")
    return float(c["period"]) if isinstance(c, dict) and c.get("period") else None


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


def _gesture_poses(g: dict, profile: bool) -> list[tuple[str, dict]]:
    """("", the gesture's pose) and, for a repeating gesture, (CYCLE, its other pose), as the library writes them
    (the right arm's version of a sided one). A side-view rig uses the gesture's `profile` numbers on top."""
    base = {**g["pose"], **((g.get("profile") or {}) if profile else {})}
    out = [("", base)]
    c = g.get("cycle")
    if isinstance(c, dict) and isinstance(c.get("pose"), dict):
        out.append((CYCLE, {**base, **c["pose"], **((c.get("profile") or {}) if profile else {})}))
    return out


def poses_for(rig: dict) -> dict[str, dict]:
    s = scale_of(rig)
    prof = is_profile(rig)
    table: dict[str, dict] = {STANCE: dict(PROFILE), "standing": dict(PROFILE)} if prof else {STANCE: {}, "standing": {}}
    for name, g in library()["gestures"].items():
        for suffix, pose in _gesture_poses(g, prof):
            base = _scaled(pose, s)
            if prof:
                if g.get("sided"):
                    table[f"{name}_r{suffix}"] = {"from": STANCE, **profile_pose(base)}
                    table[f"{name}_l{suffix}"] = {"from": STANCE, **profile_pose(_swap_sides(base))}
                else:
                    table[f"{name}{suffix}"] = {"from": STANCE, **profile_pose(base)}
            elif g.get("sided"):
                table[f"{name}_r{suffix}"] = {"from": STANCE, **base}
                table[f"{name}_l{suffix}"] = {"from": STANCE, **mirror(base)}
            else:
                table[f"{name}{suffix}"] = {"from": STANCE, **base}
    if not prof:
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


FRAME = 1 / 30


def track(start: float, items: list[dict], antic: dict | None = None) -> list[dict]:
    """The pose keys of a rigged actor over a group: [{t, pose, dur, ease, part?, size?}], the first key its stance.

    An item is {t, pose, hold} plus, from its acting choices (reelgen/acting.py, decision 0038; all optional):
      in, out      seconds the move takes to arrive and to let go (its `speed`; IN and OUT when not given),
      ease         the arrival's ease ("inOut" for a slow move; "back" for a gesture, "inOut" for a reach otherwise),
      antic        how much longer (or shorter) than the rulebook's its wind-up is (a snap still winds up, 2 frames),
      size         how far it goes: its offset from the stance times this (hose.js `size`; a reached hand still lands),
      accent       seconds a big move holds its extreme (`extreme`: the size there) before it settles into the pose
                   over `settle` seconds,
      cycle        {pose, period}: a repeating gesture goes back and forth to that pose while it holds (a wave).

    `antic` {share, dur} (the rulebook's motion_anticipation and motion_anticipation_dur, decision 0037) puts an
    anticipation key before every move: for `dur` seconds before it the body goes `share` of the move the other way
    (hose.js reads `part: -share`), so the move itself lands at its planned time. A move too close to the start of the
    group to wind up first starts after its wind-up instead."""
    keys = [{"t": round(start, 3), "pose": STANCE}]
    share = float((antic or {}).get("share") or 0.0)
    a_dur = float((antic or {}).get("dur") or 0.0) if share > 0 else 0.0

    def wind(it) -> float:
        return max(2 * FRAME, a_dur * float(it.get("antic") or 1.0)) if a_dur > 0 else 0.0

    evs = sorted(({**it, "t": max(float(it["t"]), start + wind(it))} for it in items), key=lambda it: it["t"])

    def sized(key: dict, m) -> dict:
        if m is not None and abs(float(m) - 1.0) > 1e-6:
            key["size"] = round(float(m), 3)
        return key

    for i, it in enumerate(evs):
        t = it["t"]
        hold = max(float(it.get("hold", 0.8)), 0.2)
        d_in, d_out = float(it.get("in") or IN), float(it.get("out") or OUT)
        size = it.get("size")
        sparse = isinstance(it["pose"], dict)
        pose = {"from": STANCE, **it["pose"]} if sparse else it["pose"]   # a reach keeps the body's stance (seated stays seated)
        aw = wind(it)
        if aw > 0:
            keys.append(sized({"t": round(t - aw, 3), "pose": pose, "dur": round(aw, 3), "ease": "inOut",
                               "part": -round(share, 3)}, size))
        out_t = t + d_in + hold
        nxt = evs[i + 1]["t"] - wind(evs[i + 1]) if i + 1 < len(evs) else None
        end = min(out_t, nxt) if nxt is not None else out_t          # the hold ends here (a cycle stops by then)
        acc = float(it.get("accent") or 0.0)
        if acc > 0 and not sparse:
            # an accent: it hits its extreme, holds it a few frames, then settles into the pose
            settle = max(2 * FRAME, min(float(it.get("settle") or 0.2), end - t - d_in - acc))
            keys.append(sized({"t": round(t, 3), "pose": pose, "dur": round(d_in, 3), "ease": "snap"},
                              it.get("extreme", size)))
            if t + d_in + acc < end - FRAME:
                keys.append(sized({"t": round(t + d_in + acc, 3), "pose": pose, "dur": round(settle, 3),
                                   "ease": "inOut"}, size))
            arrived = t + d_in + acc + settle
        else:
            keys.append(sized({"t": round(t, 3), "pose": pose, "dur": round(d_in, 3),
                               "ease": it.get("ease") or ("inOut" if sparse else "back")}, size))
            arrived = t + d_in
        cyc = it.get("cycle")
        if isinstance(cyc, dict) and cyc.get("pose") and float(cyc.get("period") or 0) > 0:
            half = float(cyc["period"]) / 2
            n = int((end - arrived) / half + 1e-6)
            n -= n % 2                                                   # it ends back on the gesture's own pose
            for k in range(n):
                keys.append(sized({"t": round(arrived + k * half, 3), "pose": cyc["pose"] if k % 2 == 0 else pose,
                                   "dur": round(half, 3), "ease": "inOut"}, size))
        if nxt is not None and nxt < out_t:                              # the next move (its wind-up) comes first
            continue
        keys.append({"t": round(out_t, 3), "pose": STANCE, "dur": round(d_out, 3), "ease": "inOut"})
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
