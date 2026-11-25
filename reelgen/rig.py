"""Pose library for the rubber-hose rig (assets/kit/hose.js): gestures, body spots and tracks."""
from __future__ import annotations

import json
import math
import re
import zlib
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


def fidget_library() -> dict:
    """The small idle moves (decision 0042, reelgen/fidgets.py): poses.json "fidgets", written like gestures, for the
    right hand. They are not in the planner's gesture list: code adds them to idle characters."""
    return library().get("fidgets") or {}


SHIFT = "fidget_shift"     # the weight goes to the other leg (a pose of its own: needs the relaxed stance)


def fidget_names(rig: dict | None = None) -> list[str]:
    """Every pose-table name the fidgets add to a front rig: a sided one as `_r` and `_l`, a repeating one's other pose
    (`~b`), and `fidget_shift`."""
    out = []
    for name, g in fidget_library().items():
        sides = [f"{name}_r", f"{name}_l"] if g.get("sided") else [name]
        for n in sides:
            out.append(n)
            if isinstance(g.get("cycle"), dict) and g["cycle"].get("pose"):
                out.append(n + CYCLE)
    out.append(SHIFT)
    return out


def fidget_of(name: str) -> dict | None:
    """The library entry of a fidget pose name ("fidget_hair_l~b" -> the "fidget_hair" entry), or None."""
    name = name[:-len(CYCLE)] if name.endswith(CYCLE) else name
    g = fidget_library()
    if name in g and not g[name].get("sided"):
        return g[name]
    m = _SIDE.match(name)
    if m and m.group(1) in g and g[m.group(1)].get("sided"):
        return g[m.group(1)]
    return None


def covers_face(name: str) -> bool:
    """Does this gesture (or body spot, for a reach) put a hand over part of the face (decision 0038)?"""
    g = gesture_of(name) or library()["spots"].get(name) or fidget_of(name)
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


def poses_for(rig: dict, stance: dict | None = None, settings: dict | None = None) -> dict[str, dict]:
    """The pose table of a rig. With a `stance` ({weight, hand}, see stance_of) a front rig stands relaxed (weight on
    one leg, decision 0040): "standing" and "rest" are `relaxed_pose`, every gesture is layered on it and returns to it.
    Without one (and for side rigs) the character stands exactly as drawn."""
    s = scale_of(rig)
    prof = is_profile(rig)
    table: dict[str, dict] = {STANCE: dict(PROFILE), "standing": dict(PROFILE)} if prof else {STANCE: {}, "standing": {}}
    relaxed = relaxed_pose(rig, stance, settings) if stance and not prof else {}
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
    # the small idle moves (decision 0042): added like gestures, so the relaxed stance's tilt adds to them below. A side
    # rig gets them too (in profile): one pose track plays on every rig of a character, so every rig knows every pose
    for name, g in fidget_library().items():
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
    table[SHIFT] = {"from": STANCE}         # the weight shift: the stance itself, unless it is a relaxed one (below)
    if relaxed:
        # a gesture's body tilts are written for a stance with the weight on both legs: on the relaxed one they add to it
        for name, pose in table.items():
            if pose.get("from") == STANCE:
                for ch in _RELAXED_ADD:
                    if isinstance(pose.get(ch), (int, float)) and isinstance(relaxed.get(ch), (int, float)):
                        pose[ch] = round(pose[ch] + relaxed[ch], 3)
        if stance.get("hand") in ("hip", "pocket"):
            # The hand on the hip belongs to the stance. A gesture that leaves that arm alone (or only lets it hang, a
            # sided gesture's idle arm) sends it there again, so it follows the body the gesture tilts; one that
            # moves the arm takes it over (hose.js full()).
            w = stance.get("weight") if stance.get("weight") in ("l", "r") else "r"
            keep = {k: v for k, v in relaxed.items() if k.endswith(f"_{w}") and (k.startswith(("reach_", "hand_", "layer_arm_", "elbow_side_")))}
            for name, pose in table.items():
                g = gesture_of(name)
                if pose.get("from") != STANCE or not g:
                    continue
                own = [k for k in pose if k.endswith(f"_{w}") and k.startswith(("reach_", "hand_", "shoulder_", "elbow_", "wrist_"))]
                idle = g.get("sided") and f"reach_{w}" not in pose and f"hand_{w}" not in pose \
                    and abs(float(pose.get(f"shoulder_{w}", 99))) <= 15
                if own and not idle:
                    continue
                for j in _ARM_ANGLES:
                    pose.pop(f"{j}_{w}", None)
                pose.update(keep)
        table["standing"] = dict(relaxed)
        table[STANCE] = dict(relaxed)
        # the weight goes to the other leg, the arms stay as the stance has them (decision 0042)
        w0 = stance.get("weight") if stance.get("weight") in ("l", "r") else "r"
        other = relaxed_pose(rig, {**stance, "weight": "l" if w0 == "r" else "r"}, settings)
        arm = ("reach_", "hand_", "layer_arm_", "elbow_side_", "shoulder_", "elbow_", "wrist_")
        shift = {k: v for k, v in other.items() if not k.startswith(arm)}
        shift.update({k: v for k, v in relaxed.items() if k.startswith(arm)})
        table[SHIFT] = shift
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


# ---------------------------------------------------------------- the relaxed stance (decision 0040, principle 11)
STANCE_HANDS = ("hip", "pocket", "loose")
STANCE_DEFAULTS: dict = {
    "stance_amount": 1.0,    # 0 = the drawn stance (both legs under the body), 1 = the full relaxed one
    "stance_shift": 0.04,    # the pelvis moves over the weight leg: share of the leg length
    "stance_tilt": 3.0,      # degrees the pelvis tilts: the weight leg's hip goes up
    "stance_counter": 4.5,   # degrees the chest tilts back the other way (the shoulders counter the hips)
    "stance_head": 1.5,      # degrees the head tilts to bring itself level again
    "stance_knee": 0.4,      # splay of the free leg's knee, so the soft knee shows
    "stance_foot": 0.035,    # how far the free foot steps out: share of the leg length
    "stance_arm": 5.0,       # degrees the free-side arm hangs forward/out in the "loose" style
    "stance_elbow": 8.0,     # degrees that arm's elbow softens
}
_RELAXED_ADD = ("lean", "spine", "head_tilt")
_HIP_WORDS = ("confident", "bossy", "proud", "strict", "sassy", "stern", "authoritative", "impatient")
_POCKET_WORDS = ("casual", "cool", "laid-back", "laid back", "lazy", "relaxed", "cocky", "teenager", "young")


def _words_in(text: str, words) -> bool:
    return any(re.search(r"\b" + re.escape(w), text) for w in words)


def stance_of(bible_char: dict | None) -> dict:
    """{"weight": "l" | "r", "hand": "hip" | "pocket" | "loose"} for a bible character: its own `stance` when it has
    one (a dict, or just a hand), else the hand from its personality and acting notes and the weight side from a
    stable hash of its id."""
    bc = bible_char or {}
    given = bc.get("stance")
    if isinstance(given, str):
        given = {"hand": given}
    given = given if isinstance(given, dict) else {}
    weight = given.get("weight")
    if weight not in ("l", "r"):
        cid = bc.get("id")
        weight = ("r", "l")[zlib.crc32(str(cid).encode()) % 2] if cid else "r"
    hand = given.get("hand")
    if hand not in STANCE_HANDS:
        text = " ".join(str(bc.get(k) or "") for k in ("personality", "acting_notes")).lower()
        hand = "hip" if _words_in(text, _HIP_WORDS) else "pocket" if _words_in(text, _POCKET_WORDS) else "loose"
    return {"weight": weight, "hand": hand}


def twin_side(stance: dict) -> str:
    """The arm that trails in a symmetric gesture: the free side, opposite the weight leg."""
    return "r" if (stance or {}).get("weight") == "l" else "l"


def _rot(p, deg, c):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return [c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a)]


def _drop_needed(rig: dict, body_x: float, lean: float, feet: dict, reserve: float = 0.996) -> float:
    """How far (units) the pelvis must sink so both planted feet are within reach of the tilted, shifted hips."""
    p0 = rig["pelvis"]
    need = 0.0
    for k in "lr":
        lg = rig["legs"][k]
        length = (lg["thigh"] + lg["shin"]) * reserve
        h = _rot(lg["hip"], lean, p0)
        hx, hy = h[0] + body_x, h[1]
        tx, ty = lg["ankle"][0] + feet.get(k, 0.0), lg["ankle"][1]
        dx = tx - hx
        reach_y = math.sqrt(max(length * length - dx * dx, 0.0))
        need = max(need, (ty - hy) - reach_y) if dx * dx <= length * length else max(need, 0.0)
    return max(need, 0.0)


def relaxed_pose(rig: dict, stance: dict, settings: dict | None = None) -> dict:
    """The standing stance with the weight on one leg (contrapposto), as a sparse pose in this rig's units: the pelvis
    over the weight leg and tilted (that hip up), the chest countering, the head level again, the free leg soft with
    its foot a little out, and one hand on the hip, tucked in a pocket or the free arm hanging loose. It is the rest
    stance itself (no "from"), an offset from the drawn one. Empty for a side rig (it walks from its drawn stance) or
    when `stance_amount` is 0."""
    cfg = {**STANCE_DEFAULTS, **{k: v for k, v in (settings or {}).items() if k in STANCE_DEFAULTS}}
    amt = float(cfg["stance_amount"])
    if amt <= 0 or is_profile(rig):
        return {}
    w = stance.get("weight") if stance.get("weight") in ("l", "r") else "r"
    hand = stance.get("hand") if stance.get("hand") in STANCE_HANDS else "loose"
    free = "r" if w == "l" else "l"
    sgn = 1 if w == "l" else -1                    # lean +: the viewer's left hip goes up; the weight hip is the high one
    out_sign = {"l": -1, "r": 1}                   # a foot's offset +x is out for the right foot
    s = scale_of(rig)
    length = rig["legs"]["l"]["thigh"] + rig["legs"]["l"]["shin"]
    tilt, counter = float(cfg["stance_tilt"]) * amt, float(cfg["stance_counter"]) * amt
    pose: dict = {"lean": round(sgn * tilt, 3), "spine": round(-sgn * counter, 3)}
    net = sgn * (tilt - counter)
    if abs(net) > 1e-9:
        pose["head_tilt"] = round(-math.copysign(float(cfg["stance_head"]) * amt, net), 3)
    if not rig.get("legless"):
        body_x = sgn * -1 * float(cfg["stance_shift"]) * length * amt      # + is to the viewer's right: weight l = left
        foot = out_sign[free] * float(cfg["stance_foot"]) * length * amt
        drop = _drop_needed(rig, body_x, pose["lean"], {free: foot})
        pose["body_x"] = round(body_x, 2)
        if drop > 0:
            pose["body_y"] = round(drop + 0.4, 2)
        pose[f"foot_x_{free}"] = round(foot, 2)
        pose[f"splay_{free}"] = round(float(cfg["stance_knee"]) * amt + 0.08 * (1 - amt), 3)
    if hand == "hip":
        pose.update(spot_reach("hip", w, rig))
        pose[f"elbow_side_{w}"] = "out"
    elif hand == "pocket":
        r = {"reach_r": [f"hip_r", round(-14 * s, 2), round(2 * s, 2)], "hand_r": "rest", "layer_arm_r": "back",
             "elbow_side_r": "out"}
        pose.update(r if w == "r" else mirror(r))
    else:
        rest = (rig["arms"][free].get("rest") or {})
        pose[f"shoulder_{free}"] = round(float(rest.get("shoulder", 0)) + float(cfg["stance_arm"]) * amt, 3)
        pose[f"elbow_{free}"] = round(float(rest.get("elbow", 0)) + float(cfg["stance_elbow"]) * amt, 3)
    return pose


# ---------------------------------------------------------------- anti-twinning: symmetric gestures
TWIN_DEFAULTS = {"twin_lag": 0.067, "twin_share": 0.08}


def _anchor_pair(a: str, b: str) -> bool:
    ma, mb = _SIDE.match(a), _SIDE.match(b)
    return a == b or bool(ma and mb and ma.group(1) == mb.group(1) and ma.group(2) != mb.group(2))


def _pose_symmetric(pose: dict) -> bool:
    rl, rr = pose.get("reach_l"), pose.get("reach_r")
    if rl or rr:
        if not (isinstance(rl, (list, tuple)) and isinstance(rr, (list, tuple)) and rl and rr
                and isinstance(rl[0], str) and isinstance(rr[0], str)):
            return False
        if not _anchor_pair(rl[0], rr[0]):
            return False
        dxl, dxr = (rl[1] if len(rl) > 1 else 0), (rr[1] if len(rr) > 1 else 0)
        dyl, dyr = (rl[2] if len(rl) > 2 else 0), (rr[2] if len(rr) > 2 else 0)
        opposite = dxl * dxr < 0 or (abs(dxl) <= 6 and abs(dxr) <= 6)
        return opposite and abs(dyl - dyr) <= 10
    return all(abs(float(pose.get(f"{j}_l", 0) or 0) - float(pose.get(f"{j}_r", 0) or 0)) <= 15 for j in _ARM_ANGLES)


def symmetric(name: str) -> bool:
    """Do a library gesture's two arms mirror each other (a shrug, a clap, hands on the head)? Those get a twin
    (decision 0040): the free arm trails a few frames and stops a little short, so they are never a mirror image.
    A gesture one arm does (sided) is never symmetric."""
    g = library()["gestures"].get(name)
    if not g or g.get("sided") or g.get("legacy"):
        return False
    return _pose_symmetric(g["pose"])


FRAME = 1 / 30


def track(start: float, items: list[dict], antic: dict | None = None, twin: dict | None = None) -> list[dict]:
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
    group to wind up first starts after its wind-up instead.

    `twin` {side, lag, share} (decision 0040, anti-twinning): an item marked `symmetric` (both arms do the same thing)
    puts it on every key it adds, so hose.js plays that side's arm `lag` seconds later and `share` short of the pose.
    A reach (a sparse pose) never gets one: its hands must still land."""
    keys = [{"t": round(start, 3), "pose": STANCE}]
    share = float((antic or {}).get("share") or 0.0)
    a_dur = float((antic or {}).get("dur") or 0.0) if share > 0 else 0.0

    def wind(it) -> float:
        return max(2 * FRAME, a_dur * float(it.get("antic") or 1.0)) if a_dur > 0 else 0.0

    evs = sorted(({**it, "t": max(float(it["t"]), start + wind(it))} for it in items), key=lambda it: it["t"])

    def sized(key: dict, m, tw=None) -> dict:
        if m is not None and abs(float(m) - 1.0) > 1e-6:
            key["size"] = round(float(m), 3)
        if tw:
            key["twin"] = dict(tw)
        return key

    for i, it in enumerate(evs):
        t = it["t"]
        hold = max(float(it.get("hold", 0.8)), 0.2)
        d_in, d_out = float(it.get("in") or IN), float(it.get("out") or OUT)
        size = it.get("size")
        sparse = isinstance(it["pose"], dict)
        tw = twin if twin and it.get("symmetric") and not sparse else None
        pose = {"from": STANCE, **it["pose"]} if sparse else it["pose"]   # a reach keeps the body's stance (seated stays seated)
        aw = wind(it)
        if aw > 0:
            keys.append(sized({"t": round(t - aw, 3), "pose": pose, "dur": round(aw, 3), "ease": "inOut",
                               "part": -round(share, 3)}, size, tw))
        out_t = t + d_in + hold
        nxt = evs[i + 1]["t"] - wind(evs[i + 1]) if i + 1 < len(evs) else None
        end = min(out_t, nxt) if nxt is not None else out_t          # the hold ends here (a cycle stops by then)
        acc = float(it.get("accent") or 0.0)
        if acc > 0 and not sparse:
            # an accent: it hits its extreme, holds it a few frames, then settles into the pose
            settle = max(2 * FRAME, min(float(it.get("settle") or 0.2), end - t - d_in - acc))
            keys.append(sized({"t": round(t, 3), "pose": pose, "dur": round(d_in, 3), "ease": "snap"},
                              it.get("extreme", size), tw))
            if t + d_in + acc < end - FRAME:
                keys.append(sized({"t": round(t + d_in + acc, 3), "pose": pose, "dur": round(settle, 3),
                                   "ease": "inOut"}, size, tw))
            arrived = t + d_in + acc + settle
        else:
            keys.append(sized({"t": round(t, 3), "pose": pose, "dur": round(d_in, 3),
                               "ease": it.get("ease") or ("inOut" if sparse else "back")}, size, tw))
            arrived = t + d_in
        cyc = it.get("cycle")
        if isinstance(cyc, dict) and cyc.get("pose") and float(cyc.get("period") or 0) > 0:
            half = float(cyc["period"]) / 2
            n = int((end - arrived) / half + 1e-6)
            n -= n % 2                                                   # it ends back on the gesture's own pose
            for k in range(n):
                keys.append(sized({"t": round(arrived + k * half, 3), "pose": cyc["pose"] if k % 2 == 0 else pose,
                                   "dur": round(half, 3), "ease": "inOut"}, size, tw))
        if nxt is not None and nxt < out_t:                              # the next move (its wind-up) comes first
            continue
        keys.append({"t": round(out_t, 3), "pose": STANCE, "dur": round(d_out, 3), "ease": "inOut",
                     **({"twin": dict(tw)} if tw else {})})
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
