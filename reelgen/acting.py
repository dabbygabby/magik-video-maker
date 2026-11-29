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

The eyes lead (principle 2, anticipation; rule storyboard.look-before): just before something happens in a shot (a
free prop arriving, a reveal line's subject), the others there glance its way (`add_look_before`).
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


def thing_subject(shot: dict) -> str | None:
    """The prop a shot is about (`shot.about`, rule storyboard.prop-subjects: named by the planner or inferred by
    staging), when it is a prop of the shot that nobody holds; else None."""
    pid = shot.get("about")
    if not pid:
        return None
    free = {p.get("inst") or p.get("id") for p in shot.get("props") or [] if not p.get("held_by")}
    return pid if pid in free else None


def subject(shot: dict, line: dict | None) -> str | None:
    """Who a moment of the shot is about: its only character, else the shot's main subject when the planner named one
    on screen (`shot.subject`, decision 0039), else the line's speaker when on screen, else the character clearly
    nearest the camera's aim; None when nobody stands out. (26 Nov 2026: a narrated line about Nani was checked
    against Amma, who only sat nearest the aim.) A shot about a prop (`thing_subject`) is about that prop: its id."""
    thing = thing_subject(shot)
    if thing is not None:
        return thing
    cast = [c for c in shot.get("characters") or [] if c.get("id")]
    if not cast:
        return None
    if len(cast) == 1:
        return cast[0]["id"]
    if shot.get("subject") in {c["id"] for c in cast}:
        return shot["subject"]
    if line and line.get("speaker") in {c["id"] for c in cast}:
        return line["speaker"]
    if line and line.get("speaker"):       # a speaker shown as someone else (a disguise) is that figure on screen
        alias = (shot.get("stand_ins") or {}).get(line["speaker"])
        for c in cast:
            if c.get("disguise_of") == line["speaker"] or c["id"] == alias:
                return c["id"]
    fx = float((shot.get("camera") or {}).get("focus_x", 0.5) or 0.5)
    near = sorted(cast, key=lambda c: abs(float(c.get("x", 0.5)) - fx))
    d0, d1 = abs(float(near[0].get("x", 0.5)) - fx), abs(float(near[1].get("x", 0.5)) - fx)
    return near[0]["id"] if d0 + 0.08 < d1 else None


SIZE_WEIGHT = {"small": 0.5, "normal": 1.0, "big": 2.0, "huge": 3.0}


def _busy(c: dict, t0: float, t1: float) -> float:
    """How much a character does between t0 and t1: its acting moves weighed by size (a gesture counts half again),
    its walks and reaches once each. Holds, freezes and blinks don't count."""
    gest = set(rigmod.gesture_names()) | set(rigmod.LEGACY)
    w = 0.0
    for a in c.get("acting") or []:
        t = a.get("t")
        if not isinstance(t, (int, float)) or not t0 - 1e-6 <= t < t1 or a.get("do") in NO_SIZE:
            continue
        w += SIZE_WEIGHT.get(size_of(a), 1.0) * (1.5 if a.get("do") in gest else 1.0)
    for a in c.get("actions") or []:
        t = a.get("t")
        if isinstance(t, (int, float)) and t0 - 1e-6 <= t < t1 and (a.get("kind") or a.get("do")) in ("walk_to", "reach"):
            w += 1.0
    return w


def moment_subject(shot: dict, line: dict | None) -> str | None:
    """Who one moment of a shot is about (decision 0039, staging): the quoted speaker when on screen, else the line's
    subject (`subject`: the only character, else the one clearly nearest the camera's aim), else the actor of the
    moment, the one clearly doing the most while the line plays (the whole shot when there is no line); None when
    nobody stands out. A shot about a prop is about that prop (`thing_subject`)."""
    thing = thing_subject(shot)
    if thing is not None:
        return thing
    cast = [c for c in shot.get("characters") or [] if c.get("id")]
    if not cast:
        return None
    if line and line.get("speaker") in {c["id"] for c in cast}:
        return line["speaker"]
    speaker = (line or {}).get("speaker")
    shown = any(c.get("disguise_of") == speaker for c in cast) or (shot.get("stand_ins") or {}).get(speaker)
    if speaker not in (None, "", "narrator") and not shown and shot.get("subject") not in {c["id"] for c in cast}:
        # a character's voice from off screen: the moment is about who reacts to it, before whoever sits nearest the
        # camera's aim (Do Maa, 29 Nov: the cowshed voice made the still figure on the cot the subject, and the boy
        # who snapped awake was framed as a listener, half off the frame's edge)
        who = _busiest(shot, cast, line)
        if who is not None:
            return who
    who = subject(shot, line)
    if who is not None:
        return who
    return _busiest(shot, cast, line)


def _busiest(shot: dict, cast: list[dict], line: dict | None) -> str | None:
    """The actor clearly doing the most while the line plays (the whole shot when there is no line), or None."""
    t0 = float(line["start"]) if line else float(shot.get("start", 0))
    t1 = float(line["end"]) if line else float(shot.get("end", t0))
    t0, t1 = max(t0, float(shot.get("start", t0))), min(t1, float(shot.get("end", t1)))
    busy = sorted(((_busy(c, t0 - 0.4, t1), c["id"]) for c in cast), reverse=True)
    if len(busy) == 1:
        return busy[0][1] if busy[0][0] >= 1.0 else None
    if busy[0][0] >= 1.0 and busy[0][0] >= 1.5 * busy[1][0]:
        return busy[0][1]
    return None


def main_subject(shot: dict, lines: list[dict] | None) -> str | None:
    """The main subject of a shot: the moment subject that holds the most of its time (each line weighed by how long
    it plays in the shot; a shot with no line is one moment). None when nobody stands out."""
    a, b = float(shot.get("start", 0)), float(shot.get("end", 0))
    held: dict[str, float] = {}
    spoken = False
    for ln in lines or []:
        over = min(b, float(ln["end"])) - max(a, float(ln["start"]))
        if over <= 0.05:
            continue
        spoken = True
        who = moment_subject(shot, ln)
        if who is not None:
            held[who] = held.get(who, 0.0) + over
    if not spoken:
        return moment_subject(shot, None)
    if not held:
        return None
    best = sorted(held.items(), key=lambda kv: -kv[1])
    if len(best) > 1 and best[1][1] > 0.8 * best[0][1]:
        return None                                  # two people share the shot: neither is its main subject
    return best[0][0]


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
            if who is None or who not in {c.get("id") for c in s.get("characters") or []}:
                continue                        # nobody, or a prop: a thing has no move to size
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


# ------------------------------------------------------------------------------------------------ staging (decision 0039)
# principle 3: one focus at a time and a held beat before the cut. The rulebook's settings (rules storyboard.one-focus
# and storyboard.hold-before-cut) override these.
STAGING_DEFAULTS: dict = {
    "focus_overlap_s": 0.15,       # two characters' big moves or gestures may overlap by at most this (s)
    "hold_before_cut_s": 0.4,      # a reaction is held still for this long before its shot cuts away (s)
    "hold_before_cut_max": 1.2,    # a reaction that let go this long before the cut isn't held: the rest pose is (s)
    "look_before_s": 0.35,         # the eyes go to where something is about to happen this long before it does (s)
    "look_before_after_s": 0.5,    # ... and stay there this long after it has (s)
    "look_before_min_dx": 0.05,    # nobody glances at something this close to them across the frame (share of width)
}


def num(cfg: dict | None, key: str) -> float:
    return float((cfg or {}).get(key, STAGING_DEFAULTS[key]))


def _gestures() -> set[str]:
    return set(rigmod.gesture_names()) | set(rigmod.LEGACY)


def focus_moves(c: dict, cfg: dict | None = None) -> list[tuple[str, str, float, float]]:
    """(what, size, from, to) of each move of a character that takes the focus: a big or huge move, a gesture of
    normal size or more, a reach. A small move (a listener's blink, look or brows) never does."""
    gest = _gestures()
    out = []
    for a in c.get("acting") or []:
        t = a.get("t")
        if not isinstance(t, (int, float)) or a.get("do") in NO_SIZE:
            continue
        sz = size_of(a)
        if sz in ("big", "huge") or (a.get("do") in gest and sz != "small"):
            out.append((a["do"], sz, float(t), release_t(a, cfg)))
    for a in c.get("actions") or []:
        if (a.get("kind") or a.get("do")) == "reach" and isinstance(a.get("t"), (int, float)):
            t = float(a["t"])
            out.append((f"reach to the {a.get('to')}", "normal",
                        t, t + rigmod.IN * timing(speed_of(a), cfg)["in"] + float(a.get("dur") or 1.0)))
    return out


def competing_actions(shots: list[dict], cfg: dict | None = None) -> list[dict]:
    """Every pair of moves by two characters of one shot that take the focus at the same moment (overlapping by more
    than focus_overlap_s): {"shot", "a", "b", "what_a", "what_b", "from", "to"}. A staged plan should have none."""
    tol = num(cfg, "focus_overlap_s")
    out = []
    for s in shots:
        cast = [c for c in s.get("characters") or [] if c.get("id")]
        moves = {c["id"]: focus_moves(c, cfg) for c in cast}
        ids = [c["id"] for c in cast]
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                for wa, za, a0, a1 in moves[a]:
                    for wb, zb, b0, b1 in moves[b]:
                        o0, o1 = max(a0, b0), min(a1, b1)
                        if o1 - o0 > tol:
                            out.append({"shot": s.get("id", "?"), "a": a, "b": b, "what_a": f"{wa} ({za})",
                                        "what_b": f"{wb} ({zb})", "from": round(o0, 3), "to": round(o1, 3),
                                        "ends": round(max(a1, b1), 3)})
    return out


def focus_problems(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None) -> list[str]:
    """One focus at a time (rule storyboard.one-focus): each pair of competing moves, as a fix that says who keeps
    the moment (its subject) and what the other does instead."""
    errs = []
    by_id = {s.get("id"): s for s in shots}
    for p in competing_actions(shots, cfg):
        s = by_id.get(p["shot"]) or {}
        keep = moment_subject(s, line_at(lines or [], (p["from"] + p["to"]) / 2))
        if keep in (p["a"], p["b"]):
            other = p["b"] if keep == p["a"] else p["a"]
            what = p["what_b"] if keep == p["a"] else p["what_a"]
            if what.startswith("reach"):                  # a reach has no size: it can only wait its turn
                how = f"{keep} has this moment, so give {other}'s {what.split(' (')[0]} its own beat after {p['ends']:.2f} s"
            else:
                how = (f"{keep} has this moment, so make {other}'s move small (a blink, a look, the brows) or give it "
                       f"its own beat after {p['ends']:.2f} s")
        else:
            how = (f"keep one of them as the moment's action and make the other small (a blink, a look, the brows) or "
                   f"give it its own beat after {p['ends']:.2f} s")
        errs.append(f"{p['shot']}: {p['a']}'s {p['what_a']} and {p['b']}'s {p['what_b']} take the focus at the same "
                    f"time ({p['from']:g}-{p['to']:g} s). One focus at a time: {how}.")
    return errs


def _speaks(cid: str, shot: dict, lines: list[dict] | None, t0: float, t1: float) -> bool:
    c = next((x for x in shot.get("characters") or [] if x.get("id") == cid), {})
    for sp in c.get("speaking") or []:
        if float(sp["start"]) < t1 and t0 < float(sp["end"]):
            return True
    return any(ln.get("speaker") == cid and float(ln["start"]) < t1 and t0 < float(ln["end"]) for ln in lines or [])


def reaction_shots(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None) -> list[tuple[int, str]]:
    """(index, subject) of every reaction shot that cuts away: a close-up whose main subject reacts (it has an acting
    move) and isn't speaking in its last beat, followed by a cut (any transition but `continuous`) or the end."""
    beat = num(cfg, "hold_before_cut_s")
    out = []
    for i, s in enumerate(shots):
        if s.get("framing") != "close_up":
            continue
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        if nxt is not None and nxt.get("transition_in") == "continuous":
            continue
        a, b = float(s["start"]), float(s["end"])
        if b - a < beat + 0.5:
            continue
        who = s["subject"] if "subject" in s else main_subject(s, lines)
        c = next((x for x in s.get("characters") or [] if x.get("id") == who), None)
        if c is None or not any(m.get("do") not in NO_SIZE for m in c.get("acting") or []):
            continue
        if _speaks(who, s, lines, b - beat, b):
            continue
        out.append((i, who))
    return out


HOLD_SLACK = 0.05      # a hold a hair shorter than the beat still holds to the cut (as `_held_to_cut` counts it)


def add_cut_holds(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None) -> list[dict]:
    """A held beat before the cut (rule storyboard.hold-before-cut): every reaction shot's subject gets a `hold` that
    ends at the cut, from where its last reaction is in its pose (so the pose is kept), or the last
    hold_before_cut_s when it let go long before. A shot whose subject starts a move inside that beat, or that already
    holds to the cut, is left as it is (`hold_problems` reports the first)."""
    beat, longest = num(cfg, "hold_before_cut_s"), num(cfg, "hold_before_cut_max")
    out = copy.deepcopy(shots)
    for i, who in reaction_shots(out, lines, cfg):
        s = out[i]
        end = float(s["end"])
        c = next(x for x in s["characters"] if x.get("id") == who)
        acts = c.setdefault("acting", [])
        if _held_to_cut(acts, end, beat):
            continue
        moves = [m for m in acts if m.get("do") not in NO_SIZE and isinstance(m.get("t"), (int, float))]
        if not moves or any(float(m["t"]) > end - beat + 1e-6 for m in moves):
            continue
        last = max(moves, key=lambda m: float(m["t"]))
        landed = float(last["t"]) + arrive_s(last, cfg)
        rel = release_t(last, cfg)
        h0 = end - beat
        if rel < h0 and end - rel <= longest:
            h0 = rel - 0.02                       # keep the reaction itself, not the rest pose after it
        h0 = max(h0, landed)
        if end - h0 < beat - HOLD_SLACK:
            continue
        acts.append({"t": round(h0, 3), "do": "hold", "dur": round(end - h0, 3), "speed": "normal",
                     "size": "normal"})
    return out


# ------------------------------------------------------------------------------------------------ the eyes lead
def x_at(c: dict, t: float) -> float:
    """Where a character stands across the frame at t: its first x, moved by every walk that has ended by then."""
    x = float(c.get("x", 0.5) if c.get("x") is not None else 0.5)
    for a in sorted(c.get("actions") or [], key=lambda a: float(a.get("t") or 0)):
        if (a.get("kind") or a.get("do")) == "walk_to" and a.get("x") is not None \
                and float(a.get("t") or 0) + float(a.get("dur") or 0) <= t + 1e-6:
            x = float(a["x"])
    return x


def coming(shot: dict, lines: list[dict] | None, beats: list[dict] | None = None) -> list[tuple[float, float, str]]:
    """(when, where across the frame, what) of each thing about to happen in a shot that the others in it should see
    coming: a prop arriving after the shot has started (a free one, where it lands) and a reveal line's subject when
    it is on screen (at the line's start). Sorted by time."""
    a, b = float(shot.get("start", 0)), float(shot.get("end", 0))
    out = []
    for p in shot.get("props") or []:
        t = p.get("enter_t")
        if p.get("held_by") or not isinstance(t, (int, float)) or p.get("x") is None or not a < float(t) < b:
            continue
        out.append((float(t), float(p["x"]), f"prop:{p.get('id')}"))
    cast = {c["id"]: c for c in shot.get("characters") or [] if c.get("id")}
    for ln in lines or []:
        t = float(ln["start"])
        if not a < t < b or beat_of(ln, beats) != "reveal":
            continue
        who = moment_subject(shot, ln)
        if who in cast:
            out.append((t, x_at(cast[who], t), who))
    return sorted(out)


def add_look_before(shots: list[dict], lines: list[dict] | None, beats: list[dict] | None = None,
                    cfg: dict | None = None) -> list[dict]:
    """The eyes lead (principle 2, anticipation; rule storyboard.look-before): just before something happens in a
    shot (`coming`), every other character there who can see it glances its way, a small quick look that lands as it
    happens and stays a moment after. Nobody glances who is the thing itself, has its back to the camera, is speaking
    or holding still then, already has a move of the planner's round that moment, or stands right at it; and no
    glance starts too early in the shot or inside the held beat before a cut."""
    lead, after = num(cfg, "look_before_s"), num(cfg, "look_before_after_s")
    near, beat = num(cfg, "look_before_min_dx"), num(cfg, "hold_before_cut_s")
    out = copy.deepcopy(shots)
    for s in out:
        a, b = float(s.get("start", 0)), float(s.get("end", 0))
        for t, x, what in coming(s, lines, beats):
            t0 = t - lead
            if t0 < a + 0.1 or t0 > b - beat - 0.05:
                continue
            for c in s.get("characters") or []:
                if c.get("id") == what or c.get("view") == "back":
                    continue
                acts = c.setdefault("acting", [])
                if any(h0 - 1e-6 <= t <= h1 + 1e-6 or h0 <= t0 <= h1 for h0, h1 in hold_windows(c)):
                    continue
                if any(m.get("do") == "freeze" and isinstance(m.get("t"), (int, float)) and float(m["t"]) <= t
                       for m in acts):
                    continue                      # frozen (to the shot's end): it stays frozen
                if any(isinstance(m.get("t"), (int, float)) and t0 - 0.4 <= float(m["t"]) <= t + 0.2
                       and m.get("do") not in ("blink",) for m in acts):
                    continue
                if _speaks(c["id"], s, lines, t0, t):
                    continue
                dx = x - x_at(c, t0)
                if abs(dx) < near:
                    continue
                acts.append({"t": round(t0, 3), "do": "look_right" if dx > 0 else "look_left",
                             "dur": round(min(lead + after, b - t0), 3), "speed": "quick", "size": "small"})
    return out


def _held_to_cut(acts: list[dict], end: float, beat: float) -> bool:
    return any(m.get("do") == "hold" and isinstance(m.get("t"), (int, float)) and float(m["t"]) <= end - beat + 0.05
               and float(m["t"]) + float(m.get("dur") or 0.8) >= end - 0.1 for m in acts)


def hold_problems(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None) -> list[str]:
    """Every reaction shot holds its subject still for a beat before the cut (rule storyboard.hold-before-cut): a
    shot without that hold, or with a move starting inside it, as a fix."""
    beat = num(cfg, "hold_before_cut_s")
    errs = []
    for i, who in reaction_shots(shots, lines, cfg):
        s = shots[i]
        sid, end = s.get("id", "?"), float(s["end"])
        c = next(x for x in s["characters"] if x.get("id") == who)
        acts = c.get("acting") or []
        late = [m for m in acts if m.get("do") not in NO_SIZE and isinstance(m.get("t"), (int, float))
                and float(m["t"]) > end - beat + 1e-6]
        if late:
            m = min(late, key=lambda x: float(x["t"]))
            errs.append(f"{sid}: {who}'s {m['do']} starts at {float(m['t']):g} s, inside the last {beat:g} s before "
                        f"the cut, so the reaction never lands. Start it by {end - beat - arrive_s(m, cfg):.2f} s and "
                        f"hold {who} still to the cut with `hold` (from {end - beat:.2f} s, dur {beat:g}).")
        elif not _held_to_cut(acts, end, beat):
            errs.append(f"{sid}: a reaction shot cuts away at {end:g} s without a held beat. Give {who} a `hold` from "
                        f"{end - beat:.2f} s for {beat:g} s (after its last move), so the reaction lands before the cut.")
    return errs


# ------------------------------------------------------------------------------------------------ what a drawing can play
# A rig gesture plays only on a drawing that is rigged in that shot (first-pass-right §8): the front drawing in a stance
# the rig has, or a turned view with its own rig (the side rig, decision 0033) made from that very drawing. Anything
# else plays as a drawing, where the kit has no such move: the planner's gesture would fail the animation step or be
# dropped without a word. The composer decides the same way (composer.pose_asset).
GESTURE_FALLBACK: dict[str, tuple[str, ...]] = {
    # sided gestures keep their side; the drawn-arm moves (arm_raise, point) work on every drawing with arms
    "explain": ("point",), "fist_pump": ("arm_raise",), "phone": ("head_tilt",), "hold_up": ("arm_raise",),
    "hand_to_chin": ("eyes_narrow",), "hand_over_mouth": ("eyes_wide",), "wipe_tear": ("look_down",),
    "scratch_head": ("head_tilt",), "facepalm": ("head_shake",), "shh": ("brows_raise",), "beckon": ("point",),
    "wave": ("arm_raise",), "hand_on_heart": ("nod",), "finger_wag": ("point",), "forehead_slap": ("head_shake",),
    # both-arm gestures: the face carries the feeling
    "shrug": ("brows_raise",), "count": ("nod",), "hands_on_head": ("eyes_wide",), "slump": ("look_down",),
    "rub_hands": ("eyes_narrow",), "clenched_fists": ("brows_furrow",), "hug_self": ("shiver",),
    "cover_ears": ("flinch",), "arms_crossed": ("brows_furrow",), "hands_on_hips": ("brows_furrow",),
    "clap": ("nod",), "namaste": ("nod",), "pleading": ("brows_raise",), "tauba": ("head_shake",),
}
SIDED_FALLBACK = frozenset({"point", "arm_raise"})     # these take the gesture's side: point_r, arm_raise_l
TILTS = {"head_tilt": "head_tilt_right"}               # the kit's head tilt is sided too


def rig_key(bible_char: dict | None, pose: str = "standing", view: str | None = "front") -> str | None:
    """The rig that plays this character in this pose and view ("<id>" for the front rig, "<id>/<view>" for a view's
    own rig), or None when the drawing plays as it is."""
    bc = bible_char or {}
    if not rigmod.hose_file(bc):
        return None
    pose = pose or "standing"
    turned = ((bc.get("views") or {}).get(view)) if (view and view != "front" and pose == "standing") else None
    if isinstance(turned, dict) and turned:
        return f"{bc.get('id')}/{view}" if rigmod.hose_file(turned) else None
    return bc.get("id") if pose == "standing" or pose in rigmod.bible_stances(bc) else None


def is_rig_gesture(do: str) -> bool:
    return do in set(rigmod.gesture_names())


def playable(bible_char: dict | None, do: str, pose: str = "standing", view: str | None = "front",
             fits: dict | None = None) -> bool:
    """Can this character play the acting move `do` in this pose and view? Kit moves always can; a rig gesture needs a
    rigged drawing (`rig_key`), and a view's rig must have been made from the drawing it shows (`fits`: {rig key:
    bool}, from rig.fits; a key it doesn't list is taken as fitting)."""
    if not is_rig_gesture(do):
        return True
    key = rig_key(bible_char, pose, view)
    return key is not None and (fits or {}).get(key, True)


def fallback_for(do: str, bible_char: dict | None, pose: str, view: str | None, fits: dict | None = None) -> str | None:
    """The nearest move this drawing can play instead of the gesture `do` (GESTURE_FALLBACK), else None."""
    g = rigmod.gesture_of(do)
    m = rigmod._SIDE.match(do)
    base, side = (m.group(1), m.group(2)) if (m and g and g.get("sided")) else (do, None)
    for cand in GESTURE_FALLBACK.get(base, ()):
        name = f"{cand}_{side or 'r'}" if cand in SIDED_FALLBACK else TILTS.get(cand, cand)
        if playable(bible_char, name, pose, view, fits):
            return name
    return None


def state_at(c: dict, t: float) -> tuple[str, str]:
    """(pose, view) of a character at time t of its shot: its own, changed by every pose_to and turn before t."""
    pose, view = c.get("pose") or "standing", c.get("view") or "front"
    for a in sorted(c.get("actions") or [], key=lambda a: float(a.get("t") or 0)):
        if not isinstance(a.get("t"), (int, float)) or float(a["t"]) > t + 1e-6:
            continue
        if a.get("kind") == "pose_to" and a.get("pose"):
            pose = a["pose"]
        elif a.get("kind") == "turn" and a.get("view"):
            view = a["view"]
    return pose, view


def repair_unplayable(shots: list[dict], characters: dict, fits: dict | None = None,
                      log: list | None = None) -> list[dict]:
    """Every rig gesture a character can't play where it is (see `playable`) becomes the nearest move it can play, or
    is dropped when there is none; each swap is kept on the move (`repaired`) and in `log`. In place; returns shots."""
    for s in shots:
        for c in s.get("characters") or []:
            bc = characters.get(c.get("id"))
            if bc is None:
                continue                          # an unknown character is the planner's to fix
            keep = []
            for a in c.get("acting") or []:
                do = a.get("do", "")
                t = float(a["t"]) if isinstance(a.get("t"), (int, float)) else float(s.get("start", 0))
                pose, view = state_at(c, t)
                if playable(bc, do, pose, view, fits):
                    keep.append(a)
                    continue
                why = f"{c.get('id')} {pose}, {view} view, has no rig for it"
                new = fallback_for(do, bc, pose, view, fits)
                if new is None:
                    _note(log, "gesture", s, f"dropped {do} at {t:g} s ({why})")
                    continue
                a["repaired"] = f"{do} -> {new} ({why})"
                a["do"] = new
                _note(log, "gesture", s, a["repaired"])
                keep.append(a)
            if "acting" in c:
                c["acting"] = keep
    return shots


def _note(log: list | None, kind: str, shot: dict | None, what: str) -> None:
    if log is not None:
        log.append({"kind": kind, "shot": (shot or {}).get("id"), "what": what})


# ------------------------------------------------------------------------------------------------ repairs of the checks
# The plan checks above used to send the whole plan back to the planner for a handful of fields. Where the fix is
# clear and keeps what the planner chose, code makes it instead, and logs it.
def repair_beat_moves(shots: list[dict], lines: list[dict] | None, beats: list[dict] | None,
                      log: list | None = None) -> list[dict]:
    """Every reveal and turn gets its big move on its subject (`beat_move_problems`): the subject's own move during the
    line is raised to big; without one, the subject gets eyes_wide (big) as the line starts. In place."""
    for b in beats or []:
        if b.get("beat") not in CHECK_BEATS:
            continue
        b0, b1 = float(b["start"]), float(b["end"])
        ln = line_at(lines or [], b0) or {"speaker": None}
        first, moves, ok = None, [], False
        for s in shots:
            if not (float(s["start"]) < b1 and b0 < float(s["end"])):
                continue
            who = subject(s, ln)
            c = next((x for x in s.get("characters") or [] if who and x.get("id") == who), None)
            if c is None:
                continue
            first = first or (s, c)
            for a in c.get("acting") or []:
                t = a.get("t")
                if isinstance(t, (int, float)) and b0 - 0.4 <= t <= b1 and a.get("do") not in NO_SIZE:
                    ok = ok or size_of(a) in ("big", "huge")
                    moves.append((s, c, a))
        if ok or first is None:
            continue
        tag = b["beat"].upper()
        if moves:
            # a glance is the weakest carrier of a beat: raise any other move first
            s, c, a = min(moves, key=lambda m: str(m[2].get("do", "")).startswith("look_"))
            was = size_of(a)
            a["size"] = "big"
            _note(log, "beat_move", s, f"[{tag}] at {b0:g} s: {c['id']}'s {a.get('do')} {was} -> big")
            continue
        s, c = first
        t = round(max(b0, float(s["start"])), 3)
        if t > float(s["end"]) - 0.2:
            continue
        c.setdefault("acting", []).append({"t": t, "do": "eyes_wide", "dur": round(min(0.8, float(s["end"]) - t), 3),
                                           "speed": default_speed("eyes_wide", ln), "size": "big"})
        _note(log, "beat_move", s, f"[{tag}] at {b0:g} s: added eyes_wide (big) on {c['id']}")
    return shots


def _focus_spans(c: dict, cfg: dict | None) -> list[tuple[dict | None, float, float]]:
    """(acting move or None for a reach, from, to) of each of a character's moves that take the focus (`focus_moves`)."""
    gest = _gestures()
    out: list[tuple[dict | None, float, float]] = []
    for a in c.get("acting") or []:
        if not isinstance(a.get("t"), (int, float)) or a.get("do") in NO_SIZE:
            continue
        sz = size_of(a)
        if sz in ("big", "huge") or (a.get("do") in gest and sz != "small"):
            out.append((a, float(a["t"]), release_t(a, cfg)))
    for a in c.get("actions") or []:
        if (a.get("kind") or a.get("do")) == "reach" and isinstance(a.get("t"), (int, float)):
            t = float(a["t"])
            out.append((None, t, t + rigmod.IN * timing(speed_of(a), cfg)["in"] + float(a.get("dur") or 1.0)))
    return out


def _beat_carriers(shots: list[dict], lines: list[dict] | None, beats: list[dict] | None) -> set[int]:
    """id() of every big or huge move that carries a [TURN] or [REVEAL] on its subject (`beat_move_problems` wants
    one there): making it small would trade one problem for another."""
    out: set[int] = set()
    for b in beats or []:
        if b.get("beat") not in CHECK_BEATS:
            continue
        b0, b1 = float(b["start"]), float(b["end"])
        ln = line_at(lines or [], b0) or {"speaker": None}
        for s in shots:
            if not (float(s["start"]) < b1 and b0 < float(s["end"])):
                continue
            who = subject(s, ln)
            for c in s.get("characters") or []:
                if not who or c.get("id") != who:
                    continue
                for a in c.get("acting") or []:
                    t = a.get("t")
                    if isinstance(t, (int, float)) and b0 - 0.4 <= t <= b1 and size_of(a) in ("big", "huge"):
                        out.add(id(a))
    return out


def repair_focus(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None,
                 log: list | None = None, beats: list[dict] | None = None) -> list[dict]:
    """One focus at a time (`focus_problems`): of two competing moves, the moment's subject keeps its move and the
    other's acting move becomes small (a reach, which has no size, is left to the planner). When neither is the
    moment's subject (nobody stands out, or a third character is), the shot's main subject keeps it, else the line's
    speaker, else the move that starts first (the bigger one on a tie, else the first in the cast); a move that
    carries a [TURN] or [REVEAL] on its subject is never the one made small. In place."""
    tol = num(cfg, "focus_overlap_s")
    carriers = None
    for s in shots:
        cast = [c for c in s.get("characters") or [] if c.get("id")]
        for i, ca in enumerate(cast):
            for cb in cast[i + 1:]:
                for ma, a0, a1 in _focus_spans(ca, cfg):
                    for mb, b0, b1 in _focus_spans(cb, cfg):
                        o0, o1 = max(a0, b0), min(a1, b1)
                        if o1 - o0 <= tol or (ma is not None and size_of(ma) == "small") \
                                or (mb is not None and size_of(mb) == "small"):
                            continue
                        ln = line_at(lines or [], (o0 + o1) / 2)
                        keep = moment_subject(s, ln)
                        if keep in (ca["id"], cb["id"]):
                            other, m = (cb, mb) if keep == ca["id"] else (ca, ma)
                            if m is None:
                                continue
                            was = size_of(m)
                            m["size"] = "small"
                            _note(log, "focus", s, f"{keep} has the moment: {other['id']}'s {m.get('do')} {was} -> small")
                            continue
                        # nobody of the two is the moment's subject: a fixed order decides, no creative choice
                        if carriers is None:
                            carriers = _beat_carriers(shots, lines, beats)
                        ids = (ca["id"], cb["id"])
                        if s.get("subject") in ids:
                            first, why = s["subject"], "is the shot's subject"
                        elif (ln or {}).get("speaker") in ids:
                            first, why = ln["speaker"], "speaks the line"
                        else:
                            rank = lambda m, t: (t, -SIZE_WEIGHT.get(size_of(m), 1.0) if m is not None else 0.0)  # noqa: E731
                            first = ca["id"] if rank(ma, a0) <= rank(mb, b0) else cb["id"]
                            why = "moves first"
                        order = [(ca, cb, mb), (cb, ca, ma)] if first == ca["id"] else [(cb, ca, ma), (ca, cb, mb)]
                        for kc, oc, m in order:          # the other's move, else (when it can't be) the first's
                            if m is None or id(m) in carriers:
                                continue
                            was = size_of(m)
                            m["size"] = "small"
                            note_why = why if kc["id"] == first else "the other move can't be made small"
                            _note(log, "focus", s, f"{kc['id']} has the moment ({note_why}): {oc['id']}'s "
                                                   f"{m.get('do')} {was} -> small")
                            break
    return shots


def repair_face_cover(shots: list[dict], cfg: dict | None = None, log: list | None = None) -> list[dict]:
    """A covering gesture that hides the face while a held expression is the point (`face_cover_problems`) waits until
    that expression lets go, when it still fits in the shot. In place."""
    for s in shots:
        end = float(s.get("end", 0))
        for c in s.get("characters") or []:
            faces = [f for f in c.get("acting") or [] if f.get("do") in FACE_MOVES
                     and isinstance(f.get("t"), (int, float)) and _the_point(f, c, s)]
            for a in c.get("acting") or []:
                if not rigmod.covers_face(a.get("do", "")) or not isinstance(a.get("t"), (int, float)):
                    continue
                for f in faces:
                    f0, f1 = float(f["t"]), release_t(f, cfg)
                    c0 = float(a["t"])
                    c1 = release_t(a, cfg) + 0.5 * rigmod.OUT * timing(speed_of(a), cfg)["out"]
                    if not (c0 < f1 - 0.05 and f0 < c1 - 0.05):
                        continue
                    t = round(f1 + 0.02, 3)
                    if t + arrive_s(a, cfg) + 0.3 > end:
                        continue
                    a["t"] = t
                    _note(log, "face_cover", s, f"{c['id']}'s {a.get('do')} moved to {t:g} s, after the {f.get('do')}")
    return shots


def repair_late_moves(shots: list[dict], lines: list[dict] | None, cfg: dict | None = None,
                      log: list | None = None) -> list[dict]:
    """A reaction shot's move that would still be arriving in the held beat before the cut (`hold_problems`, or no
    room for `add_cut_holds`' hold) starts early enough to arrive before it, so the hold can keep it to the cut. In
    place."""
    beat = num(cfg, "hold_before_cut_s")
    for i, who in reaction_shots(shots, lines, cfg):
        s = shots[i]
        a0, end = float(s["start"]), float(s["end"])
        c = next(x for x in s["characters"] if x.get("id") == who)
        # already held to the cut: only a move that starts inside the held beat is late (as `hold_problems` sees it)
        held = _held_to_cut(c.get("acting") or [], end, beat)
        for m in c.get("acting") or []:
            if m.get("do") in NO_SIZE or not isinstance(m.get("t"), (int, float)):
                continue
            if (float(m["t"]) <= end - beat + 1e-6) if held else (float(m["t"]) + arrive_s(m, cfg) <= end - beat + 1e-6):
                continue
            t = round(end - beat - arrive_s(m, cfg), 3)
            if t < a0 + 0.05:
                continue
            _note(log, "hold_before_cut", s, f"{who}'s {m.get('do')} moved from {float(m['t']):g} to {t:g} s")
            m["t"] = t
    return shots
