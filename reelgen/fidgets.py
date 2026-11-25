"""Fidgeting (decision 0042, principle 8 of docs/animation-principles.md: secondary action).

A character who is idle for a long stretch of a shot doesn't freeze: now and then it makes a small, self-adjusting
move (shifts its weight, tucks its hair, straightens a dupatta, pushes its glasses up, scratches, fiddles with its
fingers, glances away). Like breathing and blinks they are planned here, deterministically, when the page is composed
(not by the storyboard planner), and played by the machinery that already exists: every fidget is an ordinary acting
entry (`{"t", "do", "dur", "speed": "normal", "size": "small", "fidget": True}`).
- a rigged front character plays them as rig poses (poses.json "fidgets", `rig.fidget_names`); the weight shift is the
  rig's `fidget_shift` pose (the relaxed stance with the weight on the other leg),
- a drawn character shifts its weight with the kit's `shift_weight` (a small lean of the whole actor, held, then back)
  and glances with `look_left` / `look_right`.

A fidget goes only where nothing else happens to that character: `add` builds the intervals each character is busy
in (its own moves, walks, turns, reaches, holds, lines it speaks, the beats its shot is about, a reveal or turn,
another character's big move or gesture: one focus at a time) widened by a margin, and fills the stretches left free
(at least `fidget_idle_min` long). Fidgets are small, so the plan checks (`acting.competing_actions`,
`acting.face_cover_problems`) never see them. A nervous character fidgets more often, a calm one less. The seed is the
shot and character ids: the same plan always gets the same fidgets. The numbers are the rulebook's rule
animation.fidgets (cfg keys of the same name); the composer runs this only while that rule is published.
"""
from __future__ import annotations

import copy
import random
import re
import zlib
from pathlib import Path

from reelgen import acting
from reelgen import rig as rigmod

FIDGET_DEFAULTS: dict = {   # the rulebook's rule animation.fidgets overrides these (cfg keys of the same name)
    "fidget_gap": 3.5,          # s between two fidgets of an ordinary character
    "fidget_nervous": 0.55,     # a nervous character's gap, times fidget_gap (fidgets more)
    "fidget_calm": 1.8,         # a calm character's gap, times fidget_gap (fidgets less)
    "fidget_jitter": 0.3,       # each gap varies by up to this share either way (seeded)
    "fidget_idle_min": 2.5,     # s a character must be free of any planned move before fidgets start
    "fidget_after": 1.2,        # s of stillness before the first fidget of a free stretch
    "fidget_margin": 0.4,       # s kept clear before and after every planned move, line and beat
    "fidget_glance_dur": 0.7,   # s a glance away holds
    "fidget_shift_hold": 1.6,   # s the weight stays on the other leg before it shifts back
    "fidget_hold": 0.8,         # s a hand fidget (hair, glasses, scratch...) stays
    "fidget_in": 0.4,           # s a hand fidget or a weight shift takes to arrive
    "fidget_out": 0.5,          # s it takes to go back
}

TEMPERS = ("nervous", "normal", "calm")
NERVOUS_STEMS = ("nervous", "anxious", "restless", "fidget", "jitter", "jumpy", "twitch", "impatient", "shy",
                 "timid", "scared", "fear", "worried", "uneasy", "excitab", "hyper", "energetic", "eager", "child",
                 "kid", "teen")
CALM_STEMS = ("calm", "patient", "still", "serene", "composed", "stoic", "steady", "wise", "dignified", "controlled",
              "poised", "unflapp", "regal", "gentle", "slow")
HAIR_IDS = ("hair", "ponytail", "braid", "pigtail")
CLOTH_IDS = ("dupatta", "pallu", "scarf", "cloth", "strap")
GLASSES_WORDS = ("glasses", "spectacles", "specs", "chashma")
WEIGHTS = {"shift": 3, "glance": 3, "hair": 2, "cloth": 2, "glasses": 2, "scratch": 2, "fingers": 2}
GLANCE_IN, GLANCE_OUT = 0.25, 0.35       # what a glance takes besides its hold (the kit's pulse)
GLANCE_BACK_PAD = 0.15                   # a planned move's own start is kept clear this much more


def num(cfg: dict | None, key: str) -> float:
    return float((cfg or {}).get(key, FIDGET_DEFAULTS[key]))


# ------------------------------------------------------------------------------------------------ who fidgets how
def _hits(text: str, stems) -> int:
    return sum(1 for w in stems if re.search(r"\b" + re.escape(w), text))


def temper(bchar: dict) -> str:
    """"nervous" | "normal" | "calm": the bible character's own `fidget` field when it is one of those, else the
    personality, acting notes and role read for nervous and calm words."""
    bc = bchar or {}
    if bc.get("fidget") in TEMPERS:
        return bc["fidget"]
    text = " ".join(str(bc.get(k) or "") for k in ("personality", "acting_notes", "role")).lower()
    n, c = _hits(text, NERVOUS_STEMS), _hits(text, CALM_STEMS)
    return "nervous" if n > c else "calm" if c > n else "normal"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def cast_info(bdir: Path, bible: dict, rigged_ok: bool = True) -> dict[str, dict]:
    """Per bible character id: {"temper", "rig", "rig_stances", "stance", "hair", "cloth", "glasses"} (see module doc).
    The drawing and the hose file are read from the job folder `bdir`; a missing one is a "no", never an error."""
    from reelgen import svgkit
    out: dict[str, dict] = {}
    for c in (bible or {}).get("characters", []):
        cid = c.get("id")
        if not cid:
            continue
        rig = None
        rel = rigmod.hose_file(c)
        if rigged_ok and rel:
            rig = rigmod.load(Path(bdir) / rel)
        text = _read(Path(bdir) / c["svg"]) if c.get("svg") else ""
        ids = []
        if text:
            try:
                ids = [str(p.get("id") or "").lower() for p in svgkit.drag_parts(text)]
            except Exception:       # a drawing that doesn't parse has no floppy parts
                ids = []
        about = " ".join(str(c.get(k) or "") for k in ("look", "design", "description")).lower()
        glasses = bool(re.search(r'id="(glasses|specs)', text)) or any(w in about for w in GLASSES_WORDS)
        out[cid] = {"temper": temper(c), "rig": rig is not None,
                    "rig_stances": set(rigmod.stance_names(rig)) if rig else set(),
                    "stance": rigmod.stance_of(c),
                    "hair": any(i.startswith(HAIR_IDS) for i in ids),
                    "cloth": any(i.startswith(CLOTH_IDS) for i in ids),
                    "glasses": glasses}
    return out


# ------------------------------------------------------------------------------------------------ busy intervals
def _merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _kind(a: dict) -> str:
    return a.get("kind") or a.get("do") or ""


def _busy(s: dict, c: dict, beats: list[dict], cfg: dict | None, others: dict[str, list]) -> list[tuple[float, float]]:
    """Where character c of shot s is busy (see the module doc), widened by the margin."""
    mg = num(cfg, "fidget_margin")
    s0, s1 = float(s["start"]), float(s["end"])
    spans: list[tuple[float, float]] = []
    for m in c.get("acting") or []:
        t = m.get("t")
        if m.get("fidget") or not isinstance(t, (int, float)):
            continue
        t = float(t)
        do = m.get("do")
        if do == "freeze":
            spans.append((t - mg - GLANCE_BACK_PAD, s1))
        elif do == "hold":
            spans.append((t - mg, t + float(m.get("dur") or 0.8) + mg))
        elif do in acting.NO_DUR:
            spans.append((t - mg - GLANCE_BACK_PAD, t + 1.0 + mg))
        else:
            end = acting.release_t(m, cfg) + acting.PULSE_OUT * acting.timing(acting.speed_of(m), cfg)["out"]
            spans.append((t - mg - GLANCE_BACK_PAD, end + mg))
    for a in c.get("actions") or []:
        t = a.get("t")
        if not isinstance(t, (int, float)):
            continue
        t, k, d = float(t), _kind(a), float(a.get("dur") or 0)
        if k == "walk_to":
            spans.append((t - mg, t + d + mg + 0.3))
        elif k in ("turn", "pose_to"):
            spans.append((t - mg, t + 0.6 + mg))
        elif k == "reach":
            spans.append((t - mg, t + rigmod.IN + float(a.get("dur") or 1.0) + rigmod.OUT + mg))
    for sp in c.get("speaking") or []:
        spans.append((float(sp["start"]) - mg, float(sp["end"]) + mg))
    main = s["subject"] if "subject" in s else acting.main_subject(s, None)
    for b in beats:
        try:
            b0, b1 = float(b["start"]), float(b["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (b0 < s1 and s0 < b1):
            continue
        if c.get("id") == main or b.get("beat") in ("reveal", "turn"):
            spans.append((b0 - mg, b1 + mg))
    for cid, moves in others.items():
        if cid != c.get("id"):
            spans += [(f0 - mg, f1 + mg) for _w, _z, f0, f1 in moves]
    return _merge([(max(a, s0), min(b, s1)) for a, b in spans if b > s0 and a < s1])


def _free(s: dict, busy: list[tuple[float, float]], least: float) -> list[tuple[float, float]]:
    out, cur = [], float(s["start"])
    for a, b in busy:
        if a - cur >= least:
            out.append((cur, a))
        cur = max(cur, b)
    if float(s["end"]) - cur >= least:
        out.append((cur, float(s["end"])))
    return out


# ------------------------------------------------------------------------------------------------ what and when
def _state_at(c: dict, t: float) -> tuple[str, str]:
    """(pose, view) of a shot character at time t: its entry, changed by the pose_to and turn actions before t."""
    pose, view = c.get("pose") or "standing", c.get("view") or "front"
    for a in sorted((a for a in c.get("actions") or [] if isinstance(a.get("t"), (int, float))), key=lambda a: a["t"]):
        if float(a["t"]) > t:
            break
        if _kind(a) == "pose_to" and a.get("pose"):
            pose = a["pose"]
        elif _kind(a) == "turn" and a.get("view"):
            view = a["view"]
    return pose, view


def _options(inf: dict, pose: str, view: str) -> list[str]:
    if view == "back":
        return []
    out = ["glance"]
    rig_front = inf.get("rig") and view == "front" and pose in inf.get("rig_stances", ())
    if rig_front:
        out += ["hand:fingers", "hand:scratch"]
        if pose == "standing" and rigmod.SHIFT in rigmod.fidget_names():
            out.append("shift")
        if inf.get("hair"):
            out.append("hand:hair")
        if inf.get("cloth"):
            out.append("hand:cloth")
        if inf.get("glasses"):
            out.append("hand:glasses")
    elif not (inf.get("rig") and view == "side") and pose in ("standing", "sitting"):
        out.append("shift")             # a drawn character leans (the kit's shift_weight); a profile rig only glances
    return out


def _pick(rng: random.Random, options: list[str], last: str | None) -> str:
    pool = [o for o in options if o != last] or options
    key = lambda o: WEIGHTS.get(o.split(":")[-1], 2)
    r = rng.random() * sum(key(o) for o in pool)
    for o in pool:
        r -= key(o)
        if r <= 0:
            return o
    return pool[-1]


def _entry(kind: str, t: float, inf: dict, pose: str, view: str, rng: random.Random, cfg: dict | None):
    """(acting entry, the seconds it takes) of one fidget."""
    base = {"t": round(t, 3), "speed": "normal", "size": "small", "fidget": True}
    if kind == "glance":
        d = num(cfg, "fidget_glance_dur")
        return {**base, "do": rng.choice(["look_left", "look_right"]), "dur": round(d, 3)}, GLANCE_IN + d + GLANCE_OUT
    rig_front = inf.get("rig") and view == "front" and pose in inf.get("rig_stances", ())
    if kind == "shift":
        d = num(cfg, "fidget_shift_hold")
        if rig_front:
            return {**base, "do": rigmod.SHIFT, "dur": round(d, 3)}, num(cfg, "fidget_in") + d + num(cfg, "fidget_out")
        side = rng.choice(["l", "r"])
        # the kit plays it with these times (not a pulse's normal ones), so the spacing here is what plays
        return {**base, "do": "shift_weight", "side": side, "dur": round(d, 3), "in": num(cfg, "fidget_in"),
                "out": num(cfg, "fidget_out")}, num(cfg, "fidget_in") + d + num(cfg, "fidget_out")
    name = f"fidget_{kind.split(':')[1]}"
    if rigmod.fidget_library()[name].get("sided"):
        stance = inf.get("stance") or {}
        side = rigmod.twin_side(stance) if stance.get("hand") in ("hip", "pocket") else rng.choice(["l", "r"])
        name = f"{name}_{side}"
    d = num(cfg, "fidget_hold")
    return {**base, "do": name, "dur": round(d, 3)}, num(cfg, "fidget_in") + d + num(cfg, "fidget_out")


def _gap(temper_: str, cfg: dict | None) -> float:
    g = num(cfg, "fidget_gap")
    return g * (num(cfg, "fidget_nervous") if temper_ == "nervous" else num(cfg, "fidget_calm") if temper_ == "calm" else 1.0)


def add(shots: list[dict], beats: list[dict] | None, info: dict[str, dict], cfg: dict | None = None) -> list[dict]:
    """A deep copy of the shots with fidget acting entries appended to each idle character (see the module doc). A
    shot or a character with `fidgets: false`, and a character that already has fidgets, are left alone."""
    out = copy.deepcopy(shots)
    jit, mg = num(cfg, "fidget_jitter"), num(cfg, "fidget_margin")
    for s, orig in zip(out, shots):
        if s.get("fidgets") is False:
            continue
        # everyone's focus-taking moves come from the plan as it was given: fidgets never count as one
        others = {c["id"]: acting.focus_moves(c, cfg) for c in orig.get("characters") or [] if c.get("id")}
        for c in s.get("characters") or []:
            cid = c.get("id")
            if not cid or c.get("fidgets") is False or any(m.get("fidget") for m in c.get("acting") or []):
                continue
            inf = info.get(cid) or {}
            rng = random.Random(zlib.crc32(f"{s['id']}/{cid}".encode()))
            gap = _gap(inf.get("temper", "normal"), cfg)
            added: list[dict] = []
            last = None
            for f0, f1 in _free(s, _busy(s, c, beats or [], cfg, others), num(cfg, "fidget_idle_min")):
                t = f0 + num(cfg, "fidget_after") * (1 + rng.uniform(-jit, jit))
                while True:
                    pose, view = _state_at(c, t)
                    opts = _options(inf, pose, view)
                    if not opts:
                        break
                    kind = _pick(rng, opts, last)
                    e, took = _entry(kind, t, inf, pose, view, rng, cfg)
                    if t + took > f1 - mg and kind != "glance":       # too long for what is left: a glance may still fit
                        kind = "glance"
                        e, took = _entry(kind, t, inf, pose, view, rng, cfg)
                    if t + took > f1 - mg:
                        break
                    added.append(e)
                    last = kind
                    t += took + gap * (1 + rng.uniform(-jit, jit))
            if added:
                c["acting"] = sorted([*(c.get("acting") or []), *added], key=lambda m: float(m.get("t") or 0))
    return out
