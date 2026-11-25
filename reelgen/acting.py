"""Acting choices (decision 0038, phase B of docs/animation-principles.md): timing (principle 9), exaggeration (10)
and secondary action (8).

Every acting move and rig gesture in the storyboard has a `speed` (snap, quick, normal, slow) and a `size` (small,
normal, big, huge):
- speed sets how long the move takes to arrive (a share of its normal time: the rulebook's acting_speed_*), how long
  it takes to let go (the square root of that share) and how long its wind-up and settle last (the same root: a snap
  still winds up, for at least two frames);
- size multiplies how far it goes (acting_size_*), a snap or a quick move pushes its extreme a little further
  (acting_push), the look's cartoony dial scales every size (acting_dial, kitsettings.with_dial), and nothing goes past
  acting_size_max; the kit and the rig clamp each part on top, so a face never breaks;
- a big or huge move holds its extreme for a few frames (an accent, acting_accent_*) before it settles into the pose.

The planner may leave either as "auto": `apply_defaults` then takes it from the script. The subject of a line
(the one character in the shot, else the speaker, else the one the camera is on) gets a big move on the hook, a turn,
a proof or a reveal; the others in the shot are listeners and react small; a shock or a scare snaps and a thoughtful
or sad moment (the line's delivery) is slow; a gesture may have its own speed (poses.json).

`hold` keeps a character still for a beat: a move it is in holds its pose until the hold ends (`apply_holds`), and the
kit pauses its breathing, sway and blinks. Two plan checks keep secondary actions in their place: a hand never covers
the face while a held expression is the point of the moment (`face_cover_problems`), and every reveal and turn has a
big move on its subject (`beat_move_problems`).
"""
from __future__ import annotations

import copy
import math

from reelgen import kitsettings as ks
from reelgen import rig as rigmod

SPEEDS = ("snap", "quick", "normal", "slow")
SIZES = ("small", "normal", "big", "huge")
AUTO = "auto"
MOODS = ("angry", "scared", "tired", "happy", "sneaky")
FPS = 30

# the kit's normal times (kit.js pulse; reelgen/rig.py IN/OUT for rig gestures)
PULSE_IN, PULSE_OUT = 0.25, 0.35
# a held expression: what the face shows for `dur`
FACE_MOVES = frozenset({"scared", "eyes_wide", "brows_raise", "brows_furrow", "eyes_narrow"})
SHOCK_MOVES = frozenset({"flinch", "scared"})       # they snap unless the planner says otherwise
NO_SIZE = frozenset({"freeze", "hold"})             # moves with no extreme to scale
NO_DUR = frozenset({"freeze", "step_back", "step_forward"})   # moves that last to the shot's end (dur ignored)
BIG_BEATS = ("hook", "rehook", "turn", "proof", "reveal")
CHECK_BEATS = ("reveal", "turn")
SNAP_WORDS = ("shock", "scare", "scream", "gasp", "startl", "fright", "terrif", "panic", "sudden", "jump", "alarm",
              "horrif", "afraid", "fear", "jolt", "yell", "shout", "explod", "burst", "aghast")
SLOW_WORDS = ("sad", "sorrow", "grief", "griev", "mourn", "tear", "weep", "thought", "think", "wonder", "reflect",
              "ponder", "wistful", "pensive", "tired", "weary", "exhaust", "slow", "soft", "gentle", "tender", "calm",
              "regret", "melanchol", "nostalg", "dream", "lonely", "hurt", "defeat", "resign", "heavy")


# ------------------------------------------------------------------------------------------------ the numbers
def speed_of(a: dict) -> str:
    v = (a or {}).get("speed")
    return v if v in SPEEDS else "normal"


def size_of(a: dict) -> str:
    v = (a or {}).get("size")
    return v if v in SIZES else "normal"


def speed_share(speed: str, cfg: dict | None = None) -> float:
    """The share of a normal move's time a move of this speed takes to arrive (1 for normal)."""
    return 1.0 if speed not in ("snap", "quick", "slow") else float(ks.get(cfg, f"acting_speed_{speed}"))


def timing(speed: str, cfg: dict | None = None) -> dict:
    """{"in", "out", "wind"}: how much longer than normal a move of this speed takes to arrive, to let go and to wind
    up and settle (1 each for normal)."""
    f = speed_share(speed, cfg)
    r = math.sqrt(f)
    return {"in": f, "out": r, "wind": r}


def amplitude(speed: str, size: str, cfg: dict | None = None) -> float:
    """How far a move goes, times its normal amount: its size, a snap's push and the look's dial, within the limit."""
    m = 1.0 if size not in ("small", "big", "huge") else float(ks.get(cfg, f"acting_size_{size}"))
    push = float(ks.get(cfg, "acting_push"))
    m *= 1 + (push if speed == "snap" else push / 2 if speed == "quick" else 0.0)
    m *= float(ks.get(cfg, "acting_dial"))
    return round(max(0.2, min(float(ks.get(cfg, "acting_size_max")), m)), 4)


def accent(size: str, cfg: dict | None = None) -> float:
    """Seconds a move of this size holds its extreme (0 below big)."""
    if size not in ("big", "huge"):
        return 0.0
    return round(float(ks.get(cfg, f"acting_accent_{size}")) / FPS, 4)


def base_in(do: str) -> float:
    return rigmod.IN if do in set(rigmod.gesture_names()) | set(rigmod.LEGACY) else PULSE_IN


def arrive_s(a: dict, cfg: dict | None = None) -> float:
    """Seconds an acting move takes to arrive, at its speed."""
    return base_in(a.get("do", "")) * timing(speed_of(a), cfg)["in"]


def release_t(a: dict, cfg: dict | None = None) -> float:
    """When an acting move starts to let go: it arrives, then holds for `dur`."""
    return float(a["t"]) + arrive_s(a, cfg) + float(a.get("dur") or 0.8)


def rig_move(a: dict, cfg: dict | None = None, reach: bool = False) -> dict:
    """The rig.track fields of a move's acting choices (decision 0038): in/out/antic/size/accent/extreme/settle and, for
    a repeating gesture, nothing here (the composer adds the cycle). A reach takes only the speed: its hand must land
    where it is sent."""
    sp, sz = speed_of(a), size_of(a)
    tm = timing(sp, cfg)
    out: dict = {}
    if sp != "normal":
        out.update({"in": round(rigmod.IN * tm["in"], 4), "out": round(rigmod.OUT * tm["out"], 4),
                    "antic": round(tm["wind"], 4)})
    if sp == "slow":
        out["ease"] = "inOut"            # a slow move eases in as well as out (the tips still go a little past)
    if reach:
        return out
    m = amplitude(sp, sz, cfg)
    if abs(m - 1.0) > 1e-6:
        out["size"] = m
    acc = accent(sz, cfg)
    if acc > 0:
        over = float(ks.get(cfg, "motion_overshoot"))
        out.update({"accent": acc, "extreme": round(m * (1 + over), 4),
                    "settle": round(float(ks.get(cfg, "motion_settle")) * tm["wind"] * 0.6, 4)})
    return out


# ------------------------------------------------------------------------------------------------ the subject of a line
def line_at(lines: list[dict], t: float, lead: float = 0.4) -> dict | None:
    """The line being spoken at t, else the one starting within `lead` s after it (a move just before its line)."""
    best = None
    for ln in lines or []:
        a, b = float(ln["start"]), float(ln["end"])
        if a - 1e-6 <= t < b:
            return ln
        if 0 <= a - t <= lead and (best is None or a < float(best["start"])):
            best = ln
    return best


def subject(shot: dict, line: dict | None) -> str | None:
    """Who a moment of the shot is about: its only character, else the line's speaker when on screen, else the
    character clearly nearest the camera's aim; None when nobody stands out."""
    cast = [c for c in shot.get("characters") or [] if c.get("id")]
    if not cast:
        return None
    if len(cast) == 1:
        return cast[0]["id"]
    if line and line.get("speaker") in {c["id"] for c in cast}:
        return line["speaker"]
    fx = float((shot.get("camera") or {}).get("focus_x", 0.5) or 0.5)
    near = sorted(cast, key=lambda c: abs(float(c.get("x", 0.5)) - fx))
    d0, d1 = abs(float(near[0].get("x", 0.5)) - fx), abs(float(near[1].get("x", 0.5)) - fx)
    return near[0]["id"] if d0 + 0.08 < d1 else None


def moment_speed(line: dict | None) -> str | None:
    """"snap" for a shocked or scared moment, "slow" for a thoughtful or sad one (the line's delivery), else None."""
    d = str((line or {}).get("delivery") or "").lower()
    if not d:
        return None
    snap = sum(d.count(w) for w in SNAP_WORDS)
    slow = sum(d.count(w) for w in SLOW_WORDS)
    return "snap" if snap > slow else "slow" if slow > snap else None


def beat_of(line: dict | None, beats: list[dict] | None) -> str:
    """The script's beat tag of a line ("" when it has none)."""
    if not line:
        return ""
    if line.get("beat"):
        return str(line["beat"])
    for b in beats or []:
        if b.get("scene") == line.get("scene") and str(b.get("i")) == str(line.get("i")):
            return str(b.get("beat") or "")
    return ""


def _hook_line(lines: list[dict], beats: list[dict] | None) -> dict | None:
    """The opening line when no line is tagged as the hook (a reel's first line is its hook)."""
    if any(beat_of(ln, beats) in ("hook", "rehook") for ln in lines or []):
        return None
    return min(lines, key=lambda ln: float(ln["start"])) if lines else None


def default_size(cid: str, shot: dict, line: dict | None, beat: str) -> str:
    who = subject(shot, line)
    if who is None:
        return "normal"
    if who != cid:
        return "small"                          # a listener reacts small
    return "big" if beat in BIG_BEATS else "normal"


def default_speed(do: str, line: dict | None) -> str:
    if do in SHOCK_MOVES:
        return "snap"
    return moment_speed(line) or rigmod.own_speed(do) or "normal"


def apply_defaults(shots: list[dict], lines: list[dict] | None, beats: list[dict] | None = None) -> list[dict]:
    """The shots with every acting move's `speed` and `size` (and a reach's speed) settled: what the planner chose,
    else the default from the script (see the module doc). A walk keeps a known `mood` (None otherwise)."""
    out = copy.deepcopy(shots)
    lines = list(lines or [])
    hook = _hook_line(lines, beats)
    for s in out:
        for c in s.get("characters") or []:
            for a in c.get("acting") or []:
                ln = line_at(lines, float(a.get("t") or 0))
                beat = "hook" if (ln is not None and ln is hook) else beat_of(ln, beats)
                if a.get("speed") not in SPEEDS:
                    a["speed"] = "normal" if a.get("do") in NO_SIZE else default_speed(a.get("do", ""), ln)
                if a.get("size") not in SIZES:
                    a["size"] = "normal" if a.get("do") in NO_SIZE else default_size(c["id"], s, ln, beat)
            for a in c.get("actions") or []:
                kind = a.get("kind") or a.get("do")
                if kind == "reach":
                    if a.get("speed") not in SPEEDS:
                        a["speed"] = default_speed("", line_at(lines, float(a.get("t") or 0)))
                elif "speed" in a:
                    a["speed"] = None
                if kind == "walk_to":
                    a["mood"] = a.get("mood") if a.get("mood") in MOODS else None
                elif "mood" in a:
                    a["mood"] = None
    return out


# ------------------------------------------------------------------------------------------------ holds
def hold_windows(ch: dict) -> list[tuple[float, float]]:
    return sorted((float(a["t"]), float(a["t"]) + float(a.get("dur") or 0.8))
                  for a in ch.get("acting") or [] if a.get("do") == "hold" and isinstance(a.get("t"), (int, float)))


def apply_holds(shots: list[dict], cfg: dict | None = None) -> list[dict]:
    """The shots with every move that would let go during one of its character's holds held until the hold ends
    (its `dur` grows), so a pose is kept still for the beat; a reach does the same. Shots without holds are returned
    as they are."""
    if not any(a.get("do") == "hold" for s in shots for c in s.get("characters") or [] for a in c.get("acting") or []):
        return shots
    out = copy.deepcopy(shots)
    for s in out:
        for c in s.get("characters") or []:
            wins = hold_windows(c)
            if not wins:
                continue
            for a in c.get("acting") or []:
                if a.get("do") in NO_DUR or a.get("do") == "hold" or not isinstance(a.get("t"), (int, float)):
                    continue
                rel = release_t(a, cfg)
                for h0, h1 in wins:
                    if h0 - 1e-6 <= rel < h1 and float(a["t"]) < h1:
                        a["dur"] = round(float(a.get("dur") or 0.8) + (h1 - rel), 3)
                        break
            for a in c.get("actions") or []:
                if (a.get("kind") or a.get("do")) != "reach" or not isinstance(a.get("t"), (int, float)):
                    continue
                rel = float(a["t"]) + rigmod.IN * timing(speed_of(a), cfg)["in"] + float(a.get("dur") or 1.0)
                for h0, h1 in wins:
                    if h0 - 1e-6 <= rel < h1 and float(a["t"]) < h1:
                        a["dur"] = round(float(a.get("dur") or 1.0) + (h1 - rel), 3)
                        break
    return out


# ------------------------------------------------------------------------------------------------ the plan checks
def _covering(c: dict, cfg: dict | None) -> list[tuple[str, float, float]]:
    """(what, from, to) of each hand this character puts over its face: covering gestures and reaches to a face spot."""
    out = []
    for a in c.get("acting") or []:
        if rigmod.covers_face(a.get("do", "")) and isinstance(a.get("t"), (int, float)):
            t = float(a["t"])
            out.append((a["do"], t, release_t(a, cfg) + 0.5 * rigmod.OUT * timing(speed_of(a), cfg)["out"]))
    for a in c.get("actions") or []:
        if (a.get("kind") or a.get("do")) == "reach" and rigmod.covers_face(str(a.get("to") or "")) \
                and isinstance(a.get("t"), (int, float)):
            t = float(a["t"])
            out.append((f"reach to the {a['to']}", t, t + rigmod.IN + float(a.get("dur") or 1.0)))
    return out


def _the_point(a: dict, c: dict, shot: dict) -> bool:
    """Is this held expression the point of its moment: a big or huge one, or the face of a close-up's one subject?"""
    if size_of(a) in ("big", "huge"):
        return True
    return shot.get("framing") == "close_up" and len(shot.get("characters") or []) == 1


def face_cover_problems(shots: list[dict], cfg: dict | None = None) -> list[str]:
    """A hand never covers the face while a held expression is the point of the moment (rule
    storyboard.secondary-action): every overlap of a covering gesture or reach with such an expression, as a fix."""
    errs = []
    for s in shots:
        sid = s.get("id", "?")
        for c in s.get("characters") or []:
            covers = _covering(c, cfg)
            if not covers:
                continue
            for f in c.get("acting") or []:
                if f.get("do") not in FACE_MOVES or not isinstance(f.get("t"), (int, float)) or not _the_point(f, c, s):
                    continue
                f0, f1 = float(f["t"]), release_t(f, cfg)
                for what, c0, c1 in covers:
                    if c0 < f1 - 0.05 and f0 < c1 - 0.05:
                        errs.append(f"{sid}: {c['id']}'s {what} at {c0:g} s covers the face while the {f['do']} "
                                    f"({size_of(f)}, {f0:g}-{f1:.2f} s) is the point of the moment. A hand never hides "
                                    f"the expression a moment is about: give the {what} its own beat after it (from "
                                    f"{f1:.2f} s) or before it, or use a gesture that keeps the face clear.")
    return errs


def beat_move_problems(shots: list[dict], lines: list[dict] | None, beats: list[dict] | None) -> list[str]:
    """Every reveal and turn has at least one big (or huge) move on its subject while its line plays (rule
    storyboard.acting-timing): each one without, as a fix. A beat whose shots show nobody in particular is skipped."""
    errs = []
    for b in beats or []:
        if b.get("beat") not in CHECK_BEATS:
            continue
        b0, b1 = float(b["start"]), float(b["end"])
        ln = line_at(lines or [], b0) or {"speaker": None}
        whom, ok = [], False
        for s in shots:
            if not (float(s["start"]) < b1 and b0 < float(s["end"])):
                continue
            who = subject(s, ln)
            if who is None:
                continue
            whom.append((who, s.get("id", "?")))
            for c in s.get("characters") or []:
                if c.get("id") != who:
                    continue
                for a in c.get("acting") or []:
                    t = a.get("t")
                    if isinstance(t, (int, float)) and b0 - 0.4 <= t <= b1 and a.get("do") not in NO_SIZE \
                            and size_of(a) in ("big", "huge"):
                        ok = True
        if whom and not ok:
            who, sid = whom[0]
            text = str(b.get("text") or "")[:50]
            errs.append(f"{sid}: the [{b['beat'].upper()}] at {b0:g}-{b1:g} s (\"{text}\") has no big move on its "
                        f"subject {who}. Give {who} one acting move during that line sized big or huge (a gesture, "
                        f"eyes_wide, a step) so the beat lands.")
    return errs
