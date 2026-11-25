"""Animation test: a short clip of one character doing everything the kit can make it do, each move labelled on screen.

The clip is made exactly like a reel (composer.assemble + the HyperFrames render), on a plain stage in the story's own
colours, so what the creator sees is what the reels will do: breathing and blinks, looking around, the face acting, the
mouth talking, the motion grammar every move follows (anticipation, follow-through, squash and stretch, arcs: decision
0037), the acting choices (one move at each speed and each size, a hold, every walk mood: decision 0038), the drawings
(floppy parts swinging, the relaxed stance, symmetric gestures with one arm trailing: decision 0040), a rigged
character's gestures (docs/rig.md), walking, turning, the other views and stances it has.
The clip is saved next to the character's drawing as `characters/<id>_test.mp4` in the story's design folder.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Callable

import numpy as np

from reelgen import acting, composer, render
from reelgen import rig as rigmod
from reelgen import views as vw
from reelgen import walks
from reelgen.job import WORK, Job
from reelgen.voice import SR, write_wav

FPS = 30
SET_ID = "test_stage"
SET_W, SET_H, GROUND_Y = 1296, 2304, 1500     # the set's viewBox; the ground line puts the feet at y = 0.681
FEET_Y = 0.681
END_HOLD = 0.6
ZOOM, FOCUS_Y = 1.3, 0.47                      # the whole figure, larger, with room to walk
WALK_X = 0.72                                  # where the walk turns back: inside the zoomed frame
# the labels sit low, below the feet, so they never cover the body (the reels' captions sit mid-frame)
LABELS = {"caption_band_y": 1340, "caption_width": 900, "caption_font_size": 60}
SHOT = "t1"

Step = Callable[[str], None]


def clip_file(cid: str) -> str:
    """The clip's path, relative to the bible's folder."""
    return f"characters/{cid}_test.mp4"


def _hum(name: str) -> str:
    """"fist_pump_l" -> "Fist pump (left)", "arm_raise_r" -> "Arm raise (right)", "shrug" -> "Shrug"."""
    side = {"_l": " (left)", "_r": " (right)"}.get(name[-2:], "")
    base = name[:-2] if side else name
    return base.replace("_", " ").capitalize() + side


def grammar_segments(rigged: bool) -> list[dict]:
    """The motion grammar every move follows (decision 0037), one principle a segment, on moves reels use: a
    gesture and a head tilt wind up (the eyes go first); a big swing's hand trails and a lean's head lags and settles;
    a flinch squashes and the face squashes and stretches on surprise (the area kept); steps lift on an arc and a look
    curves."""
    swing = "fist_pump_r" if rigged else "arm_raise_r"
    return [
        {"label": "Anticipation: a wind-up first", "dur": 2.6,
         "acting": [("point_r", 0.3, 0.6), ("head_tilt_left", 1.6, 0.6)]},
        {"label": "Follow-through: tips trail, stops settle", "dur": 2.6,
         "acting": [(swing, 0.3, 0.5), ("lean_in", 1.5, 0.5)]},
        {"label": "Squash and stretch", "dur": 2.4,
         "acting": [("flinch", 0.3, 0.5), ("brows_raise", 1.4, 0.6), ("eyes_wide", 1.4, 0.6)]},
        {"label": "Arcs: steps lift, eyes curve", "dur": 2.6,
         "acting": [("step_back", 0.2, 0.7), ("step_forward", 1.0, 0.7), ("look_left", 1.8, 0.4)]},
    ]


# a walk's pace in each mood (decision 0038): an angry walk is quicker, a tired or sneaky one slower
MOOD_WALK = {"angry": 1.0, "scared": 1.2, "tired": 1.6, "happy": 1.2, "sneaky": 1.6}


def acting_segments(rigged: bool) -> list[dict]:
    """The acting choices (decision 0038): one move at each speed, then at each size (big and huge hold their extreme a
    few frames, an accent), then a hold that keeps a gesture still for a beat. `choice` is the speed or size every
    move of the segment has."""
    move = "point_r" if rigged else "arm_raise_r"
    big = "shrug" if rigged else "arm_raise_r"
    segs = [{"label": f"Speed: {sp}", "dur": 2.4 if sp == "slow" else 1.6, "choice": {"speed": sp},
             "acting": [(move, 0.3, 0.5)]} for sp in acting.SPEEDS]
    segs += [{"label": f"Size: {sz}" + (" (an accent)" if sz in ("big", "huge") else ""), "dur": 1.7,
              "choice": {"size": sz}, "acting": [(big, 0.3, 0.7), ("brows_raise", 0.3, 0.7), ("head_tilt_right", 0.3, 0.7)]}
             for sz in acting.SIZES]
    segs.append({"label": "Hold: a still beat", "dur": 2.6,
                 "acting": [("fist_pump_r" if rigged else "arm_raise_r", 0.2, 0.3), ("hold", 0.6, 1.2)]})
    return segs


def mood_segments() -> list[dict]:
    """Every walk mood (decision 0038): out to the right and back, at that mood's pace."""
    out = []
    for mood in acting.MOODS:
        w = MOOD_WALK[mood]
        out.append({"label": f"Walking {mood}", "dur": round(0.3 + w + 0.7 + w + 0.4, 2), "actions": [
            {"kind": "walk_to", "t": 0.3, "dur": w, "x": WALK_X, "y": FEET_Y, "mood": mood},
            {"kind": "walk_to", "t": round(1.0 + w, 2), "dur": w, "x": 0.5, "y": FEET_Y, "mood": mood}]})
    return out


def drawing_segments(bchar: dict, rigged: bool, floppy: bool) -> list[dict]:
    """The drawings (decision 0040): floppy parts swinging on their own as the character walks, stops and shakes its
    head (when it has any); a rigged character's relaxed stance (weight on one leg) held still; symmetric gestures,
    one arm a few frames behind and short of the other."""
    segs = []
    if floppy:
        segs.append({"label": "Drag: hair and cloth follow (walk, stop, turn)", "dur": 5.2, "actions": [
            {"kind": "walk_to", "t": 0.3, "dur": 1.0, "x": WALK_X, "y": FEET_Y},
            {"kind": "walk_to", "t": 2.1, "dur": 1.0, "x": 0.5, "y": FEET_Y}],
            "acting": [("head_shake", 4.0, 0.8)]})
    if rigged:
        hand = {"hip": "a hand on the hip", "pocket": "a hand in a pocket"}.get(rigmod.stance_of(bchar)["hand"],
                                                                                "the arms hanging loose")
        segs.append({"label": f"Relaxed stance: weight on one leg, {hand}", "dur": 2.2})
        segs.append({"label": "Symmetric gestures: one arm trails", "dur": 4.4,
                     "acting": [("shrug", 0.2, 0.7), ("clap", 1.4, 1.0), ("namaste", 3.0, 0.8)]})
    return segs


def secondary_segments(rigged: bool, smears: bool, fidgets: bool) -> list[dict]:
    """Smears and fidgets (decision 0042), each only while its rule is published: snap gestures, a flinch, a dash and
    fast turns (a smear on the frames that move faster than the look's threshold), then a long idle stretch in which the
    character fidgets on its own (the composer plans those, as in a reel)."""
    segs = []
    if smears:
        snap = "point_r" if rigged else "arm_raise_r"
        segs.append({"label": "Smears: snap gestures, a dash, fast turns", "dur": 5.0, "choice": {"speed": "snap"},
                     "acting": [(snap, 0.2, 0.4), ("fist_pump_r" if rigged else "arm_raise_l", 0.9, 0.4), ("flinch", 1.7, 0.3)],
                     "actions": [{"kind": "walk_to", "t": 2.4, "dur": 0.25, "x": WALK_X, "y": FEET_Y},
                                 {"kind": "turn", "t": 3.3, "facing": "left"}, {"kind": "turn", "t": 3.6, "facing": "right"},
                                 {"kind": "walk_to", "t": 4.0, "dur": 0.25, "x": 0.5, "y": FEET_Y}]})
    if fidgets:
        segs.append({"label": "Fidgets: idle, it adjusts itself now and then", "dur": 12.0})
    return segs


def has_floppy_parts(bdir: Path, bchar: dict) -> bool:
    """Does any drawing of the character name a floppy part (`data-drag`)?"""
    rels = [bchar.get("svg"), *[(v or {}).get("svg") for v in (bchar.get("views") or {}).values()]]
    for rel in filter(None, rels):
        try:
            if "data-drag" in (bdir / rel).read_text(encoding="utf-8"):
                return True
        except OSError:
            continue
    return False


def gestures_shown(rigged: bool) -> list[str]:
    """Every gesture the character can play: a sided one once, with the right arm (the left is its mirror)."""
    if not rigged:
        return ["arm_raise_r", "arm_raise_l", "point_r", "point_l"]
    return [g for g in rigmod.gesture_names() if not g.endswith("_l")]


def segments(bchar: dict, rigged: bool, floppy: bool = False, smears: bool = False, fidgets: bool = False) -> list[dict]:
    """The moves, in order: {label, dur, acting: [(do, at, dur)], actions: [dict], talk: [(a, b)], choice: {speed,
    size}}, times local. `floppy`: the character has floppy parts (the "Drag" segment); `smears` / `fidgets`: their
    rules are published (the "Smears" and "Fidgets" segments)."""
    segs = [
        {"label": "Breathing and blinking", "dur": 2.0},
        {"label": "Looking around", "dur": 2.0, "acting": [("look_left", 0.1, 0.8), ("look_right", 1.0, 0.8)]},
        {"label": "Looking up and down", "dur": 1.8, "acting": [("look_up", 0.1, 0.7), ("look_down", 0.9, 0.7)]},
        {"label": "Surprised", "dur": 1.6, "acting": [("brows_raise", 0.1, 1.3), ("eyes_wide", 0.1, 1.3)]},
        {"label": "Suspicious", "dur": 1.6, "acting": [("brows_furrow", 0.1, 1.3), ("eyes_narrow", 0.1, 1.3)]},
        {"label": "Talking", "dur": 2.4, "talk": [(0.1, 2.3)]},
        {"label": "Scared", "dur": 2.0, "acting": [("scared", 0.1, 1.8), ("shiver", 0.6, 1.0)]},
        {"label": "Scared, talking", "dur": 2.0, "acting": [("scared", 0.1, 1.8)], "talk": [(0.2, 1.9)]},
        {"label": "Nod, shake", "dur": 2.0, "acting": [("nod", 0.1, 0.8), ("head_shake", 1.0, 0.9)]},
        {"label": "Head tilt, lean in", "dur": 2.0, "acting": [("head_tilt_right", 0.1, 0.8), ("lean_in", 1.0, 0.9)]},
        {"label": "Step back, step forward", "dur": 1.8,
         "acting": [("step_back", 0.1, 0.7), ("step_forward", 0.9, 0.7)]},
    ]
    segs += grammar_segments(rigged)
    segs += acting_segments(rigged)
    segs += drawing_segments(bchar, rigged, floppy)
    segs += secondary_segments(rigged, smears, fidgets)
    # a repeating gesture (a wave, a clap) holds long enough to go round a few times
    segs += [{"label": _hum(g), "dur": 2.0 if rigmod.cycle_period(g) else 1.5,
              "acting": [(g, 0.1, 1.4 if rigmod.cycle_period(g) else 0.9)]} for g in gestures_shown(rigged)]
    segs += [
        # a walk turns the character the way it goes and back when it stops (reelgen/walks.py, decision 0032)
        # (a walk's pace, not a shuffle: about two strides each way, decision 0033)
        # (it starts once the last gesture has let go: a walk winds up for a few frames first, decision 0037)
        {"label": "Walking right and back", "dur": 3.6, "actions": [
            {"kind": "walk_to", "t": 0.3, "dur": 1.2, "x": WALK_X, "y": FEET_Y},
            {"kind": "walk_to", "t": 2.1, "dur": 1.2, "x": 0.5, "y": FEET_Y}]},
        {"label": "Turning", "dur": 1.6, "actions": [{"kind": "turn", "t": 0.2, "facing": "right"},
                                                     {"kind": "turn", "t": 0.9, "facing": "left"}]},
    ]
    segs += mood_segments()
    turned = [v for v in vw.VIEWS if (bchar.get("views") or {}).get(v)]
    if turned:      # the turnaround (decision 0030): every drawn angle, held, then back to the front
        hold = 0.9
        acts = [{"kind": "turn", "t": round(0.1 + i * hold, 2), "view": v} for i, v in enumerate(turned)]
        acts.append({"kind": "turn", "t": round(0.1 + len(turned) * hold, 2), "view": "front"})
        segs.append({"label": "Turnaround: " + ", ".join(vw.LABELS[v].lower() for v in turned),
                     "dur": round(0.5 + (len(turned) + 1) * hold, 2), "actions": acts})
    for pose in (bchar.get("poses") or {}):
        if pose != "standing":
            segs.append({"label": pose.capitalize(), "dur": 2.4, "actions": [
                {"kind": "pose_to", "t": 0.1, "pose": pose}, {"kind": "pose_to", "t": 1.8, "pose": "standing"}]})
    # last: a freeze stops the character's idle life (breathing, fidgets) for the rest of the shot
    segs.append({"label": "Flinch, freeze", "dur": 1.6, "acting": [("flinch", 0.1, 0.5), ("freeze", 0.7, 0.8)]})
    return segs


def _action(a: dict, t0: float) -> dict:
    base = {"kind": a["kind"], "t": round(t0 + a["t"], 3), "dur": a.get("dur"), "x": a.get("x"), "y": a.get("y"),
            "view": a.get("view"), "facing": a.get("facing"), "pose": a.get("pose"), "hand": None, "to": None,
            "mood": a.get("mood")}
    if base["dur"] is not None:
        base["dur"] = round(base["dur"], 3)
    return base


def rules_on(cfg: dict | None) -> dict[str, bool]:
    """Which of the animation test's optional segments their published rules allow: {"smears", "fidgets"}."""
    from reelgen import scriptgen
    st = scriptgen.strengths_of(cfg or {})
    return {"smears": scriptgen.rule_on(st, "animation.smears"), "fidgets": scriptgen.rule_on(st, "animation.fidgets")}


def build_plan(bchar: dict, rigged: bool, story: str, floppy: bool = False, cfg: dict | None = None,
               segs: list[dict] | None = None) -> tuple[dict, list[tuple[float, float]]]:
    """(the one-shot plan, the talking windows in absolute seconds). `segs` replaces the test's own segments."""
    moves, actions, talk, caps = [], [], [], []
    t = 0.0
    if segs is None:
        segs = segments(bchar, rigged, floppy, **(rules_on(cfg) if cfg is not None else {}))
    for i, s in enumerate(segs):
        for do, at, dur in s.get("acting") or []:
            moves.append({"t": round(t + at, 3), "do": do, "dur": round(dur, 3), "speed": "normal", "size": "normal",
                          **(s.get("choice") or {})})
        actions += [_action(a, t) for a in s.get("actions") or []]
        talk += [(round(t + a, 3), round(t + b, 3)) for a, b in s.get("talk") or []]
        caps.append({"id": f"cap-{i}", "text": s["label"], "start": round(t + 0.05, 3),
                     "end": round(t + s["dur"] - 0.1, 3), "words": s["label"].split(), "emphasis": None})
        t += s["dur"]
    dur = round(t + END_HOLD, 3)
    shot = {"id": SHOT, "start": 0.0, "end": dur, "scene": "t", "angle": "wide", "setting": SET_ID,
            "beat": "animation test", "framing": "wide", "transition_in": "cut",
            "camera": {"type": "static", "from": ZOOM, "to": ZOOM, "focus_x": 0.5, "focus_y": FOCUS_Y},
            "characters": [{"id": bchar["id"], "pose": "standing", "view": "front", "x": 0.5, "y": FEET_Y, "scale": 1,
                            "facing": "right", "acting": moves, "actions": actions,
                            "speaking": [{"start": a, "end": b} for a, b in talk]}],
            "props": [], "fx": [], "transition_out": "cut"}
    have = ["front", *[v for v in vw.VIEWS if (bchar.get("views") or {}).get(v)]]
    walks.add_walk_turns([shot], {bchar["id"]: have})
    plan = {"mode": "series", "story": story, "part": 1, "fps": FPS, "duration": dur, "part_label": "",
            "title": bchar.get("name") or bchar["id"], "scenes": ["t"], "shots": [shot], "captions": caps,
            "cards": [], "beats": []}
    return plan, talk


def envelope(dur: float, talk: list[tuple[float, float]]) -> dict:
    """A speech-like loudness curve inside the talking windows (syllables at ~4.5 a second), silence elsewhere."""
    n = int(math.ceil(dur * FPS))
    t = np.arange(n) / FPS
    v = np.zeros(n)
    for a, b in talk:
        m = (t >= a) & (t <= b)
        v[m] = np.clip(0.55 + 0.45 * np.sin(2 * math.pi * 4.5 * t[m]) * np.sin(2 * math.pi * 0.9 * t[m] + 0.6), 0, 1)
    return {"fps": FPS, "frames": n, "duration": round(dur, 3), "sample_rate": SR,
            "speech_ratio": round(float((v > 0.15).mean()), 3), "method": "synthetic (animation test)",
            "values": [round(float(x), 3) for x in v]}


def stage_svg(style: dict) -> str:
    """A plain stage in the story's colours: a wall, a floor from the ground line down, a soft light behind."""
    ground = style.get("ground") or "#2a2420"
    shadow = style.get("shadow") or "#120e0b"
    ink = style.get("ink") or "#f2e6d0"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SET_W} {SET_H}" '
            'preserveAspectRatio="xMidYMid slice">'
            f'<defs><linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{shadow}"/>'
            f'<stop offset="1" stop-color="{ground}"/></linearGradient>'
            f'<radialGradient id="l" cx="0.5" cy="0.5" r="0.5">'
            f'<stop offset="0" stop-color="{ink}" stop-opacity="0.16"/>'
            f'<stop offset="1" stop-color="{ink}" stop-opacity="0"/></radialGradient></defs>'
            # named layers: the kit paints a copy of the set in front of the actors with these hidden
            f'<g id="sky"><rect width="{SET_W}" height="{GROUND_Y}" fill="url(#w)"/>'
            f'<ellipse cx="{SET_W / 2}" cy="{GROUND_Y - 420}" rx="560" ry="640" fill="url(#l)"/></g>'
            f'<g id="ground"><rect y="{GROUND_Y}" width="{SET_W}" height="{SET_H - GROUND_Y}" fill="{shadow}"/>'
            f'<rect y="{GROUND_Y}" width="{SET_W}" height="6" fill="{ink}" opacity="0.12"/></g></svg>')


def _character(bible: dict, cid: str) -> dict:
    bchar = next((c for c in bible.get("characters") or [] if c["id"] == cid), None)
    if bchar is None:
        raise KeyError(f"no character {cid!r} in this story")
    if not bchar.get("svg"):
        raise ValueError(f"{bchar.get('name') or cid} isn't drawn yet")
    return bchar


def page(bible_path: Path, cid: str, cfg: dict, plan: dict | None = None, talk: list | None = None,
         job_id: str | None = None) -> tuple[Job, Path]:
    """Build the animation test's page for character `cid` exactly like a reel's (composer.assemble on a plain stage),
    without rendering it: (the scratch job, the HyperFrames project folder). `plan` (a one-shot plan on the test stage,
    with `talk` windows) replaces the animation test's own. The caller removes `job.dir` when done."""
    bible_path = Path(bible_path)
    bdir = bible_path.parent
    cfg = {**cfg, **LABELS}
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    bchar = _character(bible, cid)
    if plan is None:
        rig = rigmod.load(bdir / rigmod.hose_file(bchar)) if rigmod.hose_file(bchar) else None
        plan, talk = build_plan(bchar, bool(rig), bdir.name, has_floppy_parts(bdir, bchar), cfg)
    job = Job(id=job_id or f"{bdir.name}-test-{cid}")
    shutil.rmtree(job.dir, ignore_errors=True)
    job.dir.mkdir(parents=True)
    for sub in ("characters", "props"):
        if (bdir / sub).is_dir():
            (job.dir / sub).symlink_to((bdir / sub).resolve(), target_is_directory=True)
    (job.dir / "sets").mkdir()
    (job.dir / "sets" / f"{SET_ID}_wide.svg").write_text(stage_svg(bible.get("style") or {}), encoding="utf-8")
    tb = {**bible, "characters": [bchar],
          "settings": [{"id": SET_ID, "name": "Stage", "description": "a plain stage",
                        "angles": {"wide": {"svg": f"sets/{SET_ID}_wide.svg", "ground_y": float(GROUND_Y)}}}]}
    job.write_json("bible.json", tb)
    job.write_json("plan.json", plan)
    job.write_json("envelope.json", envelope(plan["duration"], talk or []))
    write_wav(job.path("audio.wav"), np.zeros(int(round(plan["duration"] * SR)), dtype=np.float32))
    creative = {"settings": [{"id": SET_ID, "css": "", "html": ""}],
                "shots": [{"id": SHOT, "props": "", "fg": "", "fx": "", "js": ""}], "css": "", "notes": ""}
    return job, composer.assemble(job, cfg, plan, tb, creative, job.path("composition"))


def make(bible_path: Path, cid: str, cfg: dict, step: Step = lambda s: None) -> Path:
    """Render the animation test of character `cid` of the bible at `bible_path`; returns the MP4's path."""
    bible_path = Path(bible_path)
    bdir = bible_path.parent
    bchar = _character(json.loads(bible_path.read_text(encoding="utf-8")), cid)
    step(f"Building {bchar.get('name') or cid}'s test")
    job, project = page(bible_path, cid, cfg)
    plan = job.read_json("plan.json")
    cfg = {**cfg, **LABELS}
    try:
        step(f"Rendering {bchar.get('name') or cid}'s test ({plan['duration']:.0f} s)")
        out = bdir / clip_file(cid)
        tmp = job.path("test.mp4")
        render.render(cfg, project, tmp, timeout=render.scaled_timeout(900, plan["duration"], 10))
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), out)
        return out
    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
