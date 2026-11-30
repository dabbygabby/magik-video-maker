"""The pieces the unattended run calls (make_run), one function per node, and nothing else: the only place that knows
which step function does each node's work.

Every node function takes a `Ctx` and returns {"warnings": [...]} (style problems and drawings that fell back; they
never fail the run). `outputs(name, ctx)` lists the files a node makes, without running it: the run fingerprints them
to tell whether a node is still valid, and a step made by hand is taken over when they exist.
"""
from __future__ import annotations

import json

import fcntl
import inspect
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from reelgen import plan_check
from reelgen.studio import stories

Step = Callable[[str], None]
SHOTS_PLAN = "run_shots_plan.json"   # the plan the shots were last written on (the run's own file, per part)
# what the extras nodes drew, in the story's folder; restage merges them into each part's plan_extras.json
PROP_SIDES = "run_prop_sides.json"
SET_HEIGHTS = "run_set_heights.json"
SET_HEIGHTS_LATE = "run_set_heights_late.json"   # the heights of angles the sets node was still drawing
HEIGHT_VIEWS = "run_heights_{cid}.json"
_PART_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_LOCK = threading.Lock()


def part_lock(folder: Path) -> threading.Lock:
    """One lock per part folder, so the run's own writes to a part's bible (a kit sync) never overlap."""
    with _LOCKS_LOCK:
        return _PART_LOCKS.setdefault(str(folder), threading.Lock())


@dataclass
class Ctx:
    story_id: str
    cfg: dict
    step: Step = lambda text: None
    cid: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def raw(self) -> dict[str, Any]:
        return stories.load_raw(self.story_id)

    def bible_path(self) -> Path:
        return stories.abs_path(self.raw()["bible"])

    def bible(self) -> dict[str, Any]:
        data = stories.read_json(self.bible_path())
        return data if isinstance(data, dict) else {}

    def parts(self) -> list[int]:
        script = stories.read_json(stories.story_dir(self.story_id) / "script.json") or {}
        return [int(p["part"]) for p in script.get("parts") or []]

    def pdir(self, n: int) -> Path:
        return stories.WORK / f"{self.story_id}-p{n}"

    def job(self, n: int):
        from reelgen.job import Job
        return Job.load(self.pdir(n).name)


@contextmanager
def render_lock(step: Step = lambda text: None):
    """One video renders at a time across the whole studio: an exclusive file lock, waited for (and said so)."""
    from reelgen.studio import library
    path = library.LIB / ".render.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            step("Waiting for another video to finish rendering")
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _texts(items: Any, prefix: str = "") -> list[str]:
    out = []
    for w in items or []:
        if isinstance(w, dict):
            w = "; ".join(f"{k} {v}" for k, v in w.items() if v not in (None, "", [], {}) and k != "rejected")
        if w:
            out.append(f"{prefix}{w}")
    return out


# ------------------------------------------------------------------------------------------------------ outputs


def _svg(bdir: Path, rel: Any) -> list[Path]:
    return [bdir / rel] if isinstance(rel, str) and rel else []


def _front_files(ctx: Ctx) -> list[Path]:
    bdir = ctx.bible_path().parent
    return [p for c in ctx.bible().get("characters") or [] for p in _svg(bdir, c.get("svg"))]


def _set_files(ctx: Ctx) -> list[Path]:
    bdir = ctx.bible_path().parent
    return [p for st in ctx.bible().get("settings") or [] for _, a in sorted((st.get("angles") or {}).items())
            if isinstance(a, dict) for p in _svg(bdir, a.get("svg"))]


def _prop_files(ctx: Ctx) -> list[Path]:
    bdir = ctx.bible_path().parent
    return [p for _, pr in sorted((ctx.bible().get("props") or {}).items()) if isinstance(pr, dict)
            for p in _svg(bdir, pr.get("svg"))]


def _part_files(ctx: Ctx, *names: str) -> list[Path]:
    return [ctx.pdir(n) / name for n in ctx.parts() for name in names]


def _story_file(ctx: Ctx, name: str) -> Path:
    return stories.story_dir(ctx.story_id) / name


def _plan_files(ctx: Ctx) -> list[Path]:
    """The planner's answer; a part planned before the answer was kept (an older storyboard) has only plan.json."""
    return [ctx.pdir(n) / ("plan_raw.json" if (ctx.pdir(n) / "plan_raw.json").is_file() else "plan.json")
            for n in ctx.parts()]


def _answered(ctx: Ctx) -> list[int]:
    """The parts whose planner's answer is kept (plan_raw.json): only those can have extras drawn and be restaged."""
    return [n for n in ctx.parts() if (ctx.pdir(n) / "plan_raw.json").is_file()]


OLD_PLAN = "planned before the storyboard kept its answer: staged on the drawings it had, nothing to restage"


def shot_drawings(shot: dict) -> list[tuple[str, str, str]]:
    """(id, pose, view) of every actor of a shot and of every turn or pose change its actions make (walk turns and
    orbit swaps are turn actions in a staged plan)."""
    seen: dict[tuple[str, str, str], None] = {}
    for c in shot.get("characters") or []:
        cid = c.get("id")
        if not cid:
            continue
        pose, view = c.get("pose") or "standing", c.get("view") or "front"
        seen[(cid, pose, view)] = None
        for a in sorted(c.get("actions") or [], key=lambda a: float(a.get("t") or 0)):
            if a.get("kind") == "pose_to" and a.get("pose"):
                pose = a["pose"]
            if a.get("kind") == "turn" and a.get("view"):
                view = a["view"]
            seen[(cid, pose, view if pose == "standing" else "front")] = None
    return list(seen)


def plan_needs(ctx: Ctx, cid: str | None = None) -> dict[str, list]:
    """What the parts' plans show of each character (of `cid` alone when given). Only characters: the planned set
    angles and props are drawn by their own nodes."""
    seen: dict[tuple[str, str, str], None] = {}
    for n in ctx.parts():
        plan = stories.read_json(ctx.pdir(n) / "plan.json") or {}
        for shot in plan.get("shots") or []:
            for k in shot_drawings(shot):
                if cid is None or k[0] == cid:
                    seen[k] = None
    return {"characters": [list(k) for k in seen], "props": [], "sets": []}


def _need_files(ctx: Ctx) -> list[Path]:
    bdir, chars = ctx.bible_path().parent, {c.get("id"): c for c in ctx.bible().get("characters") or []}
    out: list[Path] = []
    for cid, pose, view in plan_needs(ctx, ctx.cid)["characters"]:
        c = chars.get(cid) or {}
        entry = (c.get("poses") or {}).get(pose) if pose != "standing" else (c.get("views") or {}).get(view)
        if pose == "standing" and view == "front":
            continue                         # the front is the cast node's
        out += _svg(bdir, (entry or {}).get("svg"))
    return sorted(set(out))


def _line_check_on(ctx: Ctx) -> bool:
    from reelgen.scriptgen import strengths_of
    return "craft.picture-show-the-line" in strengths_of(ctx.cfg)


OUTPUTS: dict[str, Callable[[Ctx], list[Path]]] = {
    "cast": _front_files,
    "hooks": lambda ctx: [_story_file(ctx, "hooks.json"), _story_file(ctx, "script.json")],
    "voices": lambda ctx: _part_files(ctx, "audio_voice.wav", "lines.json", "words.json", "envelope.json"),
    "kit_plan": lambda ctx: [ctx.bible_path().parent / "design_plan.json", ctx.bible_path().parent / "design_spec.json"],
    "sets": _set_files,
    "props": _prop_files,
    "sound_prep": lambda ctx: [_story_file(ctx, "sound_plan.json")],
    "storyboard": lambda ctx: _plan_files(ctx),
    "plan_drawings": _need_files,
    "prop_sides": lambda ctx: [_story_file(ctx, PROP_SIDES)],
    "set_heights": lambda ctx: [_story_file(ctx, SET_HEIGHTS)],
    "set_heights_late": lambda ctx: [_story_file(ctx, SET_HEIGHTS_LATE)],
    "heights": lambda ctx: [_story_file(ctx, HEIGHT_VIEWS.format(cid=ctx.cid))],
    # restage also writes plan_extras.json (it merges the extras into it), so it is that file's owner
    "restage": lambda ctx: [ctx.pdir(n) / name for n in _answered(ctx) for name in ("plan.json", "plan_extras.json")],
    "shots": lambda ctx: _part_files(ctx, "compose_shots.json", SHOTS_PLAN),
    "shots_redo": lambda ctx: _part_files(ctx, "compose_shots.json", SHOTS_PLAN),
    "sound_mix": lambda ctx: _part_files(ctx, "audio.wav", "sound.json") + [_story_file(ctx, "sound_plan.json")],
    "assemble": lambda ctx: _part_files(ctx, "composition/index.html", "compose.json"),
    "line_check": lambda ctx: _part_files(ctx, "line_check.json") if _line_check_on(ctx) else [],
    "render": lambda ctx: ([ctx.pdir(n) / f"{ctx.pdir(n).name}.mp4" for n in ctx.parts()]
                           + _part_files(ctx, "render.json", "composition/index.html")),
}


def outputs(name: str, ctx: Ctx) -> list[Path]:
    return OUTPUTS[name.split(":")[0]](ctx)


def cast_drawn(ctx: Ctx) -> bool:
    """Every character has its front drawing (the cast node then has nothing to do)."""
    chars = ctx.bible().get("characters") or []
    bdir = ctx.bible_path().parent
    return bool(chars) and all(c.get("svg") and (bdir / c["svg"]).is_file() for c in chars)


# --------------------------------------------------------------------------------------------------------- nodes


def draw_cast(ctx: Ctx) -> Any:
    """The fronts only (each character without one); the other angles are drawn when a plan uses them
    (plan_drawings)."""
    from reelgen.studio import story_design
    return story_design.draw_cast(ctx.raw(), ctx.cfg, ctx.step)


def hooks(ctx: Ctx) -> Any:
    from reelgen.studio import story_room, story_steps
    raw = ctx.raw()
    if story_room.is_room(raw):     # the openings came with the words: this only checks they are there
        return story_steps.ROOM_RUNNERS["story_hooks"](raw, ctx.cfg, None, None, ctx.step)
    ctx.step("Asking Claude")
    return story_steps.RUNNERS["story_hooks"](raw, ctx.cfg, None)


def voices(ctx: Ctx) -> Any:
    from reelgen.studio import story_audio
    return story_audio.run_voices(ctx.raw(), ctx.cfg, None, None, ctx.step)


def plan_kit(ctx: Ctx) -> Any:
    from reelgen.studio import story_design
    story_design.plan_kit(ctx.raw(), ctx.cfg, None, ctx.step)


def draw_sets(ctx: Ctx) -> Any:
    from reelgen.studio import story_design
    return story_design.draw_sets_props(ctx.raw(), ctx.cfg, ctx.step, only=("sets",))


def draw_props(ctx: Ctx) -> Any:
    """After the fronts: a prop is drawn beside the first drawn character."""
    from reelgen.studio import story_design
    return story_design.draw_sets_props(ctx.raw(), ctx.cfg, ctx.step, only=("props",))


def prepare_sound(ctx: Ctx) -> Any:
    from reelgen.studio import story_audio
    story_audio.prepare_sound(ctx.raw(), ctx.cfg, ctx.step)


CUT_TOL = 0.05     # seconds: a cut hit this far from every shot start was placed on another plan's cuts


def stale_cut_hits(ctx: Ctx, plan: dict[str, Any]) -> list[str]:
    """Hits prepare_sound placed on picture cuts (with a reference and the voice already there) that no longer sit on
    a cut of the parts' plans: placed on an older storyboard or voice."""
    out = []
    for n, pp in (plan.get("parts") or {}).items():
        shots = (stories.read_json(ctx.pdir(int(n)) / "plan.json") or {}).get("shots") or []
        starts = [float(s.get("start") or 0) for s in shots]
        for h in pp.get("hits") or []:
            if h.get("at") == "cut" and not any(abs(float(h.get("t") or 0) - t) <= CUT_TOL for t in starts):
                out.append(f"part {n} {h.get('t')} s")
    return out


def mix_sound(ctx: Ctx) -> Any:
    """The mix. Cut hits placed on another plan's cuts are placed again first: marked as planned on the script, which
    mix_sound places on the voiced lines and this storyboard's cuts."""
    from reelgen.studio import story_audio
    plan = stories.read_json(_story_file(ctx, "sound_plan.json")) or {}
    warnings = []
    if plan.get("reference") and plan.get("hits_on") == "voice":
        stale = stale_cut_hits(ctx, plan)
        if stale:
            story_audio._update_plan(ctx.story_id, lambda p: p.update(hits_on="script"))
            warnings.append(f"cut hits placed again on this storyboard's cuts ({len(stale)} were off)")
    story_audio.mix_sound(ctx.raw(), ctx.cfg, ctx.step)
    return {"warnings": warnings}


def quick(ctx: Ctx) -> bool:
    """The quick run (a story from a ready world, stories.quick_settings): planned on what is drawn, nothing drawn
    after the plan."""
    return bool(ctx.cfg.get("run_quick"))


def plan_storyboard(ctx: Ctx) -> Any:
    from reelgen.studio import story_storyboard
    if quick(ctx):          # only what is drawn: nothing is drawn after the plan (make_run.quick_graph)
        story_storyboard.plan(ctx.raw(), ctx.cfg, None, ctx.step, provisional=False)
    else:
        story_storyboard.plan(ctx.raw(), ctx.cfg, None, ctx.step)
    warnings: list[str] = []
    for n in ctx.parts():
        plan = stories.read_json(ctx.pdir(n) / "plan.json") or {}
        warnings += _texts(plan.get("warnings"), f"part {n}: ")
        warnings += plan_check.warning_lines(plan, f"part {n}: plan check: ")
    return {"warnings": warnings}


def draw_for_plan(ctx: Ctx) -> Any:
    """Only the poses and turned views the plan shows and the kit lacks, of one character when the node has one
    (never raises for a picture)."""
    from reelgen.studio import story_design
    res = story_design.ensure_for_plan(ctx.raw(), ctx.cfg, plan_needs(ctx, ctx.cid), ctx.step) or {}
    return {"warnings": [f"{label} not drawn, falls back: {err}" for label, err in (res.get("failed") or {}).items()]}


# ---- the extras: each waits only for what it is drawn from (decision: a set from below needs its eye-level angle,
# a prop's side the prop, a character from below that character's view). restage merges what they drew into each
# part's plan_extras.json, the file s5_plan.plan_extras writes for the step-by-step storyboard.


def _answers(ctx: Ctx) -> dict[str, str | None]:
    """{part: the id of the answer its first staging was made from}."""
    return {str(n): (stories.read_json(ctx.pdir(n) / "plan_raw.json") or {}).get("id") for n in _answered(ctx)}


def _plan_shots(ctx: Ctx) -> dict[int, list[dict]]:
    return {n: list((stories.read_json(ctx.pdir(n) / "plan.json") or {}).get("shots") or []) for n in _answered(ctx)}


def _rules(cfg: dict) -> tuple[bool, bool]:
    """(camera heights on, characters drawn from below and above on)."""
    from reelgen import camera_height, scriptgen
    st = scriptgen.strengths_of(cfg)
    on = scriptgen.rule_on(st, camera_height.RULE)
    return on, on and scriptgen.rule_on(st, camera_height.VIEWS_RULE)


def draw_prop_sides(ctx: Ctx) -> Any:
    """Look at the props the shots could turn and draw the sides they show (into the kit, every part at once)."""
    from reelgen import prop_angles
    shots = _plan_shots(ctx)
    if not shots:
        return {"warnings": [OLD_PLAN]}
    job = ctx.job(min(shots))
    out, _pids, _lib = prop_angles.draw(job, ctx.cfg, [s for ss in shots.values() for s in ss], say=ctx.step)
    stories.write_json(_story_file(ctx, PROP_SIDES), {"for": _answers(ctx), "props": out})
    return {"warnings": [f"{label} not drawn: {err}" for label, err in (out.get("failed") or {}).items()]}


def _set_heights(ctx: Ctx, flat: list[dict], rep: dict[str, Any]) -> list[str]:
    """Draw the low and high set angles that can be drawn now into `rep`; the warnings for the ones that failed."""
    from reelgen import camera_height
    res = camera_height.draw_sets(ctx.job(min(_plan_shots(ctx))), ctx.cfg, flat, say=ctx.step)
    rep.update(drawn=list(res["drawn"]), failed=dict(res["failed"]),
               failed_sets=[list(k) for k in res["failed_sets"]], waiting=[list(k) for k in res["waiting"]])
    return [f"{k} not drawn: {v}" for k, v in (rep.get("failed") or {}).items()]


def draw_set_heights(ctx: Ctx) -> Any:
    """The set angles the low and high shots see, drawn from their eye-level angle, for every angle that is drawn
    already. It does not wait for the sets node: a place drawn long ago is repainted while a new place is still being
    drawn (jhaadu-2, 27 Nov: an old place's low angle waited 4 minutes for a new place it did not need). The angles
    the sets node is still drawing are left `waiting` for set_heights_late."""
    from reelgen import camera_height
    shots = _plan_shots(ctx)
    if not shots:
        return {"warnings": [OLD_PLAN]}
    on, _views = _rules(ctx.cfg)
    flat = [s for ss in shots.values() for s in ss]
    rep: dict[str, Any] = {"for": _answers(ctx), "high": on and any(camera_height.height_of(s) != "eye" for s in flat)}
    warnings = _set_heights(ctx, flat, rep) if rep["high"] else []
    stories.write_json(_story_file(ctx, SET_HEIGHTS), rep)
    return {"warnings": warnings}


def draw_late_set_heights(ctx: Ctx) -> Any:
    """The low and high angles set_heights left waiting, now that the sets node has drawn their eye-level angles.
    Nothing to do (and no model call) when none waited."""
    shots = _plan_shots(ctx)
    if not shots:
        return {"warnings": [OLD_PLAN]}
    first = stories.read_json(_story_file(ctx, SET_HEIGHTS)) or {}
    rep: dict[str, Any] = {"for": _answers(ctx), "ran": False}
    warnings: list[str] = []
    if first.get("for") == rep["for"] and first.get("waiting"):
        rep["ran"] = True
        warnings = _set_heights(ctx, [s for ss in shots.values() for s in ss], rep)
        if rep.get("waiting"):
            warnings.append("heights whose eye-level angle isn't drawn: " + ", ".join("/".join(map(str, w))
                                                                                     for w in rep["waiting"]))
    stories.write_json(_story_file(ctx, SET_HEIGHTS_LATE), rep)
    return {"warnings": warnings}


def draw_height_views(ctx: Ctx) -> Any:
    """One character's drawings from below and above the low and high shots show, once its turned views are drawn
    (rule cast.height-views). Shots whose set height then fails are drawn too, as s5_plan.plan_extras does."""
    from reelgen import camera_height
    shots = _plan_shots(ctx)
    if not shots:
        return {"warnings": [OLD_PLAN]}
    _on, views_on = _rules(ctx.cfg)
    mine = [dict(s, characters=[c for c in s.get("characters") or [] if c.get("id") == ctx.cid])
            for ss in shots.values() for s in ss if camera_height.height_of(s) != "eye"]
    mine = [s for s in mine if s["characters"]]
    res = {"drawn": [], "failed": {}}
    if views_on and mine:
        res = camera_height.draw_views(ctx.job(min(shots)), ctx.cfg, mine, say=ctx.step)
    stories.write_json(_story_file(ctx, HEIGHT_VIEWS.format(cid=ctx.cid)),
                       {"for": _answers(ctx), "drawn": list(res["drawn"]), "failed": dict(res["failed"])})
    return {"warnings": [f"{k} not drawn: {v}" for k, v in (res.get("failed") or {}).items()]}


def extras_report(ctx: Ctx, n: int, shots: list[dict]) -> dict | None:
    """Part n's plan_extras.json, as s5_plan.plan_extras writes it, from what the extras nodes drew for its answer;
    None when none of them did (an older run: the file is left as it is)."""
    answer = _answers(ctx).get(str(n))
    mine = lambda d: isinstance(d, dict) and (d.get("for") or {}).get(str(n)) == answer   # noqa: E731
    props = stories.read_json(_story_file(ctx, PROP_SIDES))
    sets = stories.read_json(_story_file(ctx, SET_HEIGHTS))
    late = stories.read_json(_story_file(ctx, SET_HEIGHTS_LATE))
    if mine(sets) and mine(late) and late.get("ran"):      # the second pass saw everything: its lists are the last word
        failed = {**(sets.get("failed") or {}), **(late.get("failed") or {})}
        drawn = sorted(set(sets.get("drawn") or []) | set(late.get("drawn") or []))
        sets = dict(sets, drawn=drawn, failed={k: v for k, v in failed.items() if k not in drawn},
                    failed_sets=late.get("failed_sets") or [], waiting=late.get("waiting") or [])
    views = [stories.read_json(f) for f in sorted(stories.story_dir(ctx.story_id).glob(HEIGHT_VIEWS.format(cid="*")))]
    views = [v for v in views if mine(v)]
    if not mine(props) and not mine(sets) and not views:
        return None
    heights = None
    if mine(sets) and sets.get("high"):
        heights = {"drawn": list(sets.get("drawn") or []), "failed": dict(sets.get("failed") or {}),
                   "failed_sets": [list(k) for k in sets.get("failed_sets") or []]}
    for v in views:
        if v.get("drawn") or v.get("failed"):
            heights = heights or {"drawn": [], "failed": {}, "failed_sets": []}
            heights["drawn"] += list(v.get("drawn") or [])
            heights["failed"].update(v.get("failed") or {})
    if heights:
        heights["drawn"] = sorted(set(heights["drawn"]))
    from reelgen import camera_height
    failed = {tuple(k) for k in (heights or {}).get("failed_sets") or []}
    p_out = (props or {}).get("props") if mine(props) else None
    p_out = p_out or {"looked_at": [], "drawn": [], "failed": {}}
    return {"for": answer, "heights": heights, "props": p_out,
            "waiting": [list(k) for k in (sets.get("waiting") or [])] if mine(sets) else [],
            "fallback_shots": [s["id"] for s in shots
                               if (s.get("setting"), s.get("angle"), camera_height.height_of(s)) in failed],
            "changed": bool(any(p_out.values()) or (heights and (heights["drawn"] or heights["failed"])))}


def merge_extras(ctx: Ctx) -> None:
    for n, shots in _plan_shots(ctx).items():
        rep = extras_report(ctx, n, shots)
        if rep is not None:
            stories.write_json(ctx.pdir(n) / "plan_extras.json", rep)


QUICK_NOT_DRAWN = "not drawn: the quick run draws nothing after the storyboard"
_FROM = {"low": "below", "high": "above"}


def _ids(items: list[str]) -> str:
    return ", ".join(items[:8]) + (f" and {len(items) - 8} more" if len(items) > 8 else "")


def quick_extras(ctx: Ctx, n: int, shots: list[dict]) -> tuple[dict, list[str]]:
    """The quick run's plan_extras.json for part n, with no drawing: every low or high set angle, drawing from below
    or above and prop side the shots use that the kit has not got counts as failed, so restaging takes the path a
    failed drawing takes (s5_plan.stage_answer: the shot goes back to eye level; a figure with no drawing from that
    height is tilted; a prop shows its own drawing). Judged on the height each shot asked for (`camera_height_wanted`
    once restaged), so restaging again gives the same plan. Returns (the report, the changes in plain words)."""
    from reelgen import camera_height, prop_angles
    kit, bdir = ctx.bible(), ctx.bible_path().parent
    on, views_on = _rules(ctx.cfg)
    asked = [dict(s, camera_height=s.get("camera_height_wanted") or s.get("camera_height")) for s in shots]
    names = {c.get("id"): c.get("name") or c.get("id") for c in kit.get("characters") or []}
    places = {st.get("id"): st.get("name") or st.get("id") for st in kit.get("settings") or []}
    failed: dict[str, str] = {}
    failed_sets: list[list[str]] = []
    warnings: list[str] = []
    if on:
        settings = kit.get("settings") or []
        missing = {(sid, a, h) for (sid, a), hs in camera_height.needed_sets(asked, settings, bdir).items() for h in hs}
        missing |= set(camera_height.waiting_sets(asked, settings, bdir))
        for sid, a, h in sorted(missing):
            failed[f"{sid}/{a}/{h}"] = QUICK_NOT_DRAWN
            failed_sets.append([sid, a, h])
        for s in asked:
            h = camera_height.height_of(s)
            if (s.get("setting"), s.get("angle"), h) in missing:
                warnings.append(f"part {n}: shot {s['id']} was planned from {_FROM[h]}, but "
                                f"{places.get(s.get('setting')) or s.get('setting')} has no drawing from {_FROM[h]}: "
                                "it is shot at eye level instead")
        live = [s for s in asked if (s.get("setting"), s.get("angle"), camera_height.height_of(s)) not in missing]
        if views_on:
            for cid, vs in camera_height.needed_views(live, kit.get("characters") or [], bdir).items():
                for v, h in vs:
                    failed[f"{cid}/{v}@{h}"] = QUICK_NOT_DRAWN
                    where = [s["id"] for s in live if camera_height.height_of(s) == h
                             and v in camera_height.shot_views(s, cid)]
                    warnings.append(f"part {n}: {names.get(cid) or cid} has no drawing from {_FROM[h]} "
                                    f"({v.replace('_', '-')} view), so the eye-level drawing is tilted in shot "
                                    f"{_ids(where)}")
    lib = kit.get("props") or {}
    pname = lambda pid: (lib.get(pid) or {}).get("name") or pid   # noqa: E731
    p_failed: dict[str, str] = {}
    for pid in prop_angles.candidates(shots, lib):
        if not prop_angles.known(lib.get(pid)):
            p_failed[pid] = "not looked at: the quick run draws nothing after the storyboard"
            warnings.append(f"part {n}: which side the {pname(pid)} drawing shows isn't known, so it is never turned")
    for pid, vs in prop_angles.needed(shots, lib).items():
        for v in vs:
            p_failed[f"{pid}/{v}"] = QUICK_NOT_DRAWN
        warnings.append(f"part {n}: the {pname(pid)} has no drawing from the {', '.join(v.replace('_', '-') for v in vs)}"
                        ": its own drawing is shown")
    heights = {"drawn": [], "failed": failed, "failed_sets": failed_sets} if failed else None
    answer = _answers(ctx).get(str(n))
    rep = {"for": answer, "heights": heights, "props": {"looked_at": [], "drawn": [], "failed": p_failed},
           "waiting": [], "fallback_shots": [s["id"] for s in asked if (s.get("setting"), s.get("angle"),
                                                                        camera_height.height_of(s)) in
                                             {tuple(k) for k in failed_sets}],
           "changed": bool(failed or p_failed), "quick": True}
    return rep, warnings


def write_quick_extras(ctx: Ctx) -> list[str]:
    out: list[str] = []
    for n, shots in _plan_shots(ctx).items():
        rep, warnings = quick_extras(ctx, n, shots)
        stories.write_json(ctx.pdir(n) / "plan_extras.json", rep)
        out += warnings
    return out


def restage(ctx: Ctx) -> Any:
    from reelgen.studio import story_storyboard
    if not _answered(ctx):
        return {"warnings": [OLD_PLAN]}
    warnings: list[str] = []
    if quick(ctx):            # nothing was drawn after the plan: what it lacks takes a failed drawing's path
        warnings += write_quick_extras(ctx)
    else:
        merge_extras(ctx)
    locks = [part_lock(ctx.pdir(n)) for n in ctx.parts()]
    for lk in locks:
        lk.acquire()
    try:
        reports = story_storyboard.restage(ctx.raw(), ctx.cfg, ctx.step) or {}
    finally:
        for lk in locks:
            lk.release()
    for n, rep in sorted(reports.items()):
        rep = rep or {}
        warnings += _texts(rep.get("problems"), f"part {n}: restaging kept the old staging: ")
        if rep.get("extras_left"):
            warnings.append(f"part {n}: still not drawn: {', '.join(map(str, rep['extras_left'][:12]))}")
        warnings += plan_check.warning_lines(stories.read_json(ctx.pdir(n) / "plan.json") or {},
                                             f"part {n}: plan check: ")
    return {"warnings": warnings}


# ---- the shots


def _continuous_groups(shots: list[dict]) -> list[list[str]]:
    from reelgen.stages import s6_compose
    groups: list[list[str]] = []
    for i, s in enumerate(shots):
        if groups and s6_compose.continues_of(shots, i):
            groups[-1].append(s["id"])
        else:
            groups.append([s["id"]])
    return groups


def held_shots(plan: dict, props_lib: dict | None = None) -> list[str]:
    """The shots whose staging can still change once the drawings land, judged on the storyboard's first staging:
    a low or high camera, an actor (at any moment) in a pose or view that wasn't drawn when it was planned
    (`provisional`), a provisional set angle with someone or something on it, a prop that was provisional or that may
    still be turned (not looked at yet, or a side to draw). A continuous group goes together. The others are final:
    their animation can be written at once."""
    from reelgen import camera_height, prop_angles
    prov = plan.get("provisional") or {}
    poses, views = set(prov.get("poses") or []), set(prov.get("views") or [])
    angles, props = set(prov.get("angles") or []), set(prov.get("props") or [])
    lib = props_lib or {}
    shots = plan.get("shots") or []
    held: set[str] = set()
    for s in shots:
        why = camera_height.height_of(s) != "eye"
        for cid, pose, view in shot_drawings(s):
            why = why or (pose != "standing" and f"{cid}:{pose}" in poses) \
                or (pose == "standing" and view != "front" and f"{cid}@{view}" in views)
        if f"{s.get('setting')}/{s.get('angle')}" in angles and (s.get("characters") or s.get("props")):
            why = True
        pids = [p.get("id") for p in s.get("props") or []]
        if any(pid in props for pid in pids):
            why = True
        if pids and lib:
            turnable = [pid for pid in prop_angles.candidates([s], lib) if not prop_angles.known(lib.get(pid))]
            why = why or bool(turnable) or bool(prop_angles.needed([s], lib))
        if why:
            held.add(s["id"])
    out: list[str] = []
    for g in _continuous_groups(shots):
        if held & set(g):
            out += g
    return out


def _takes_only() -> bool:
    """s6_compose.write_shots can write some of the shots (an `only` argument)."""
    from reelgen.stages import s6_compose
    try:
        return "only" in inspect.signature(s6_compose.write_shots).parameters
    except (TypeError, ValueError):
        return False


def _sync(ctx: Ctx, n: int) -> list[str]:
    """The part's copy of the kit brought up to date before shots are written: the storyboard copied it when it
    started, before the props it plans with were drawn, and a shot's prompt lists its props' anchors."""
    from reelgen.stages import s4_bible
    try:
        with part_lock(ctx.pdir(n)):
            s4_bible.sync_kit(ctx.job(n))
    except Exception as exc:  # noqa: BLE001 - restage syncs again; the shots are then judged on that copy
        return [f"part {n}: the kit couldn't be synced before writing the shots: {exc}"]
    return []


def _write(ctx: Ctx, n: int, only: list[str] | None = None, cfg: dict | None = None) -> list[str]:
    from reelgen.stages import s6_compose
    cfg = cfg or ctx.cfg
    warnings = _sync(ctx, n)
    job = ctx.job(n)
    job.extra["compose_reuse"] = "all"        # a shot whose prompt is unchanged keeps its animation
    job.save()
    try:
        res = s6_compose.write_shots(job, cfg, only=only) if only is not None else s6_compose.write_shots(job, cfg)
        res = res or {}
    finally:
        job.extra.pop("compose_reuse", None)
        job.save()
    plan = stories.read_json(ctx.pdir(n) / "plan.json") or {}
    if only is not None:
        plan["run_held"] = [s["id"] for s in plan.get("shots") or [] if s["id"] not in set(only)]
    stories.write_json(ctx.pdir(n) / SHOTS_PLAN, plan)
    return warnings + _texts(res.get("part_warnings") if isinstance(res, dict) else None, f"part {n}: ")


def write_shots(ctx: Ctx) -> Any:
    """The shots that are final on the storyboard's first staging (held_shots); the others wait for restaging, so
    they are written once. While some wait, the drawings they wait for set the total: these calls go in the
    background. (With an s6_compose that can't write some of the shots, every shot is written.)"""
    warnings: list[str] = []
    plans = {n: stories.read_json(ctx.pdir(n) / "plan.json") or {} for n in ctx.parts()}
    lib = ctx.bible().get("props") or {}
    held = {n: held_shots(p, lib) if (ctx.pdir(n) / "plan_raw.json").is_file() else [] for n, p in plans.items()}
    if quick(ctx):            # written after restaging, on what is drawn: every shot is final
        held = {n: [] for n in plans}
    cfg = {**ctx.cfg, "llm_priority": "background"} if any(held.values()) else ctx.cfg
    split = _takes_only()
    for n in ctx.parts():
        only = [s["id"] for s in plans[n].get("shots") or [] if s["id"] not in set(held[n])] if split else None
        if only is not None and not held[n]:
            only = None
        if held[n]:
            ctx.step(f"Part {n}: {len(held[n])} shot(s) wait for their drawings")
        warnings += _write(ctx, n, only, cfg)
    return {"warnings": warnings}


def rewrite_stale_shots(ctx: Ctx) -> Any:
    """Write the shots that waited (run_held) and again those whose code no longer fits the restaged plan
    (stale_shots names them; compose_reuse "all" re-asks exactly those and the ones never written)."""
    from reelgen.stages import s6_compose
    warnings: list[str] = []
    for n in ctx.parts():
        before = stories.read_json(ctx.pdir(n) / SHOTS_PLAN)
        after = stories.read_json(ctx.pdir(n) / "plan.json")
        if not isinstance(before, dict) or not isinstance(after, dict):
            continue
        held = list(before.get("run_held") or [])
        stale = s6_compose.stale_shots(ctx.job(n), before, after, ctx.cfg)
        todo = list(dict.fromkeys([*held, *stale]))
        if todo:
            ctx.step(f"Part {n}: writing {', '.join(todo[:10])}")
            warnings += _write(ctx, n)
    return {"warnings": warnings}


def assemble_and_check(ctx: Ctx) -> Any:
    """Build the page, check it and render the MP4 in the same pass."""
    from reelgen.stages import s6_compose
    from reelgen.studio import story_animation
    warnings: list[str] = []
    for n in ctx.parts():
        job = ctx.job(n)
        with render_lock(ctx.step):
            s6_compose.assemble_and_check(job, ctx.cfg, video=job.dir / f"{job.id}.mp4", sync=True)
        story_animation._clear_after(job)        # the qa and render records of the old page
        comp = stories.read_json(ctx.pdir(n) / "compose.json") or {}
        warnings += _texts(comp.get("part_warnings"), f"part {n}: ")
    return {"warnings": warnings}


def check_lines(ctx: Ctx) -> Any:
    """A teacher's "show the line" (craft.picture-show-the-line, docs/kallaway-methods.md phase 3), while that rule is
    in force: one still per spoken line of the MP4 the page check made, judged against its words (reelgen/line_check.py,
    line_check.json, shown on the storyboard step). A key line whose drawing misses what it names gets its shot
    reanimated once with the note (`line_check_fix_rounds`), then the video is rendered and checked again. A wrong
    place, cast or framing is left for the storyboard step: replanning here would redo the drawings' path."""
    from reelgen import line_check
    from reelgen.scriptgen import strengths_of
    from reelgen.studio import story_animation, story_variants
    if "craft.picture-show-the-line" not in strengths_of(ctx.cfg):
        return {"warnings": [], "skipped": "the line check's rule is not in force"}
    warnings: list[str] = []
    for n in ctx.parts():
        job = ctx.job(n)
        video = job.dir / f"{job.id}.mp4"
        if not video.is_file():
            warnings.append(f"part {n}: no video to check")
            continue
        ctx.step(f"Part {n}: checking each line's picture")
        res = line_check.check(job.dir, ctx.cfg, video=video, step=ctx.step)
        todo = [r for r in line_check.failing(res) if r.get("fix") == "drawing" and r.get("shot")]
        if todo and int(ctx.cfg.get("line_check_fix_rounds", 1)) > 0:
            fixed = []
            for shot, note in line_check.notes_by_shot(todo).items():
                try:
                    story_animation._reanimate_shot(ctx.story_id, n, shot, ctx.cfg, note, ctx.step)
                    fixed.append(shot)
                except Exception as exc:  # noqa: BLE001 - the shot stays as it was
                    warnings.append(f"part {n}: shot {shot} couldn't be redrawn for its line: {exc}")
            if fixed:
                with render_lock(ctx.step):
                    video = story_variants.render_video(ctx.story_id, n, None, ctx.cfg, ctx.step)
                res = line_check.check(job.dir, ctx.cfg, video=video, step=ctx.step)
                res["fixed_shots"] = fixed
                (job.dir / "line_check.json").write_text(json.dumps(res, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
        left = line_check.failing(res)
        warnings += [f"part {n}: line \"{r['text'][:50]}\" doesn't show {r.get('missing') or 'what it says'}"
                     for r in left]
    return {"warnings": warnings}


def render(ctx: Ctx) -> Any:
    """The MP4 the check made is reused while the page is unchanged; then the platform cuts and the picture measure."""
    from reelgen.studio import story_animation, story_variants
    warnings: list[str] = []
    for n in ctx.parts():
        with render_lock(ctx.step):
            out = story_variants.render_video(ctx.story_id, n, None, ctx.cfg, ctx.step)
        try:
            story_animation.measure_picture(ctx.job(n), ctx.cfg, video=out)
        except Exception as exc:  # noqa: BLE001 - advice only
            warnings.append(f"part {n}: the picture couldn't be measured: {exc}")
    return {"warnings": warnings}


RUN: dict[str, Callable[[Ctx], Any]] = {
    "cast": draw_cast, "hooks": hooks, "voices": voices, "kit_plan": plan_kit, "sets": draw_sets,
    "props": draw_props, "sound_prep": prepare_sound, "storyboard": plan_storyboard,
    "plan_drawings": draw_for_plan, "prop_sides": draw_prop_sides, "set_heights": draw_set_heights,
    "set_heights_late": draw_late_set_heights,
    "heights": draw_height_views, "restage": restage, "shots": write_shots,
    "shots_redo": rewrite_stale_shots, "sound_mix": mix_sound, "assemble": assemble_and_check,
    "line_check": check_lines, "render": render,
}

# the model calls each node makes (prompt names in the call logs), to put each call on its node in the timeline; a
# node of one character counts only the calls whose prompt names it
CALLS: dict[str, tuple[str, ...]] = {
    "cast": ("s4_character_svg", "studio_kit_character", "studio_character_spec", "s4_rig_upgrade", "s4_drag_parts"),
    "hooks": ("s0_hooks",), "kit_plan": ("studio_design_plan",), "sets": ("s4_set_angle",), "props": ("s4_prop_svg",),
    "sound_prep": ("studio_sound_plan", "s_sound_pick"), "storyboard": ("s5_plan",),
    "plan_drawings": ("s4_pose_svg", "s4_view_svg"),
    "prop_sides": ("s4_prop_side", "s4_prop_view_svg"), "set_heights": ("s4_set_height",),
    "set_heights_late": ("s4_set_height",),
    "heights": ("s4_height_svg",),
    "shots": ("s6_shot", "s6_setting"), "shots_redo": ("s6_shot", "s6_setting"), "assemble": ("s6_fix",),
    "line_check": ("line_check", "s6_fix_part"),
}


def log_dirs(ctx: Ctx) -> list[Path]:
    """Where the story's model calls are logged: the story's, the kit's and each part's llm/ folders."""
    return [stories.story_dir(ctx.story_id) / "llm", ctx.bible_path().parent / "llm",
            *[ctx.pdir(n) / "llm" for n in ctx.parts()]]


def run(name: str, ctx: Ctx) -> dict[str, Any]:
    res = RUN[name.split(":")[0]](ctx)
    return {"warnings": list(res.get("warnings") or []) if isinstance(res, dict) else []}
