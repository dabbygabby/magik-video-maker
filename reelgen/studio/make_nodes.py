"""The pieces the unattended run calls (make_run), one function per node, and nothing else.

The steps are being split into these pieces. Where a piece exists it is called; where it does not yet, the whole
existing step runs in its place and the comment names the function that will replace it. `extra_waits` says which
nodes a whole-step stand-in must also wait for, so the run's graph stays right with either shape.

Every node function takes a `Ctx` and returns a dict: `outputs` (the files it made, fingerprinted by the run) and
`warnings` (style problems; they never fail the run). `outputs(name, ctx)` lists the same files without running,
so a step made by hand can be taken over as done.
"""
from __future__ import annotations

import importlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from reelgen.studio import stories

Step = Callable[[str], None]


@dataclass
class Ctx:
    story_id: str
    cfg: dict
    step: Step = lambda text: None
    cid: str | None = None                  # the character, for a character's extra drawings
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
        from reelgen.studio import story_audio
        return story_audio._job_for(self.story_id, n, self.raw().get("bible"))


def _mod(name: str):
    return importlib.import_module(name)


def _piece(module: str, name: str):
    """The split-out piece when it exists, else None (the whole step stands in)."""
    try:
        return getattr(_mod(module), name, None)
    except ImportError:
        return None


def has(module: str, name: str) -> bool:
    return _piece(module, name) is not None


def _warnings(res: Any) -> list[str]:
    if isinstance(res, dict):
        res = res.get("warnings")
    if isinstance(res, (list, tuple)):
        return [str(w) for w in res if w]
    return []


DESIGN = "reelgen.studio.story_design"
BOARD = "reelgen.studio.story_storyboard"
AUDIO = "reelgen.studio.story_audio"
COMPOSE = "reelgen.stages.s6_compose"


# ------------------------------------------------------------------------------------------------------ outputs


def _svg(bdir: Path, rel: Any) -> list[Path]:
    return [bdir / rel] if isinstance(rel, str) and rel else []


def _front_files(ctx: Ctx) -> list[Path]:
    bdir = ctx.bible_path().parent
    return [p for c in ctx.bible().get("characters") or [] for p in _svg(bdir, c.get("svg"))]


def _extra_files(ctx: Ctx, cid: str) -> list[Path]:
    """A character's other angles and poses (not the heights a storyboard asks for)."""
    bdir = ctx.bible_path().parent
    c = next((c for c in ctx.bible().get("characters") or [] if c.get("id") == cid), {})
    out: list[Path] = []
    for group, skip in (("views", "front"), ("poses", "standing")):
        for name, entry in sorted((c.get(group) or {}).items()):
            if name != skip and isinstance(entry, dict):
                out += _svg(bdir, entry.get("svg"))
    return out


def _set_prop_files(ctx: Ctx) -> list[Path]:
    bdir, bible = ctx.bible_path().parent, ctx.bible()
    out = [p for st in bible.get("settings") or [] for _, a in sorted((st.get("angles") or {}).items())
           if isinstance(a, dict) for p in _svg(bdir, a.get("svg"))]
    return out + [p for _, pr in sorted((bible.get("props") or {}).items()) if isinstance(pr, dict)
                  for p in _svg(bdir, pr.get("svg"))]


def _part_files(ctx: Ctx, *names: str) -> list[Path]:
    return [ctx.pdir(n) / name for n in ctx.parts() for name in names]


def _story_file(ctx: Ctx, name: str) -> Path:
    return stories.story_dir(ctx.story_id) / name


def _plan_files(ctx: Ctx) -> list[Path]:
    # the model's own answer once the storyboard is split (C1); restaging then owns plan.json
    raw_answers = _part_files(ctx, "plan_raw.json")
    return raw_answers if raw_answers and all(p.is_file() for p in raw_answers) else _part_files(ctx, "plan.json")


def _shot_files(ctx: Ctx) -> list[Path]:
    parts = _part_files(ctx, "compose_parts")
    return parts if has(COMPOSE, "write_shots") else _part_files(ctx, "composition/index.html", "compose.json")


def _render_files(ctx: Ctx) -> list[Path]:
    return ([ctx.pdir(n) / f"{ctx.pdir(n).name}.mp4" for n in ctx.parts()]
            + _part_files(ctx, "render.json", "composition/index.html"))


OUTPUTS: dict[str, Callable[[Ctx], list[Path]]] = {
    "cast": _front_files,
    "extras": lambda ctx: _extra_files(ctx, ctx.cid or ""),
    "hooks": lambda ctx: [_story_file(ctx, "hooks.json"), _story_file(ctx, "script.json")],
    "voices": lambda ctx: _part_files(ctx, "audio_voice.wav", "lines.json", "words.json", "envelope.json"),
    "kit_plan": lambda ctx: [ctx.bible_path().parent / "design_plan.json", ctx.bible_path().parent / "design_spec.json"],
    "sets_props": _set_prop_files,
    "sound_prep": lambda ctx: [_story_file(ctx, "sound_plan.json")] if has(AUDIO, "prepare_sound") else [],
    "storyboard": _plan_files,
    "plan_extras": lambda ctx: [],
    "restage": lambda ctx: _part_files(ctx, "plan.json", "restage_stale.json") if has(BOARD, "restage") else [],
    "shots": _shot_files,
    "shots_redo": lambda ctx: _part_files(ctx, "compose_parts") if has(COMPOSE, "write_shots") else [],
    "sound_mix": lambda ctx: _part_files(ctx, "audio.wav", "sound.json") + [_story_file(ctx, "sound_plan.json")],
    "assemble": lambda ctx: _part_files(ctx, "composition/index.html", "compose.json"),
    "render": _render_files,
}


def outputs(name: str, ctx: Ctx) -> list[Path]:
    return OUTPUTS[name.split(":")[0]](ctx)


# --------------------------------------------------------------------------------------------------------- nodes


def cast_drawn(ctx: Ctx) -> bool:
    """Every character has its front drawing (the cast node then has nothing to do)."""
    chars = ctx.bible().get("characters") or []
    bdir = ctx.bible_path().parent
    return bool(chars) and all(c.get("svg") and (bdir / c["svg"]).is_file() for c in chars)


def character_ids(ctx: Ctx) -> list[str]:
    return [c["id"] for c in ctx.bible().get("characters") or [] if c.get("id")]


def draw_cast(ctx: Ctx) -> Any:
    fn = _piece(DESIGN, "draw_cast")
    if fn:
        return fn(ctx.raw(), ctx.cfg, ctx.step)
    # story_design.draw_cast(raw, cfg, step) replaces this: today the whole Cast step (fronts, other angles, rigs)
    return _mod(DESIGN).run_cast(ctx.raw(), ctx.cfg, None, None, ctx.step)


def draw_character_extras(ctx: Ctx) -> Any:
    fn = _piece(DESIGN, "draw_character_extras")
    if fn:
        return fn(ctx.raw(), ctx.cfg, ctx.cid, ctx.step)
    # story_design.draw_character_extras(raw, cfg, cid, step) replaces this: today the other angles come with the
    # whole Cast step and the poses with the whole Sets and props step, so nothing is left to do here
    return None


def hooks(ctx: Ctx) -> Any:
    from reelgen.studio import story_room, story_steps
    raw = ctx.raw()
    if story_room.is_room(raw):     # the openings came with the words: this only checks they are there
        return story_steps.ROOM_RUNNERS["story_hooks"](raw, ctx.cfg, None, None, ctx.step)
    ctx.step("Asking Claude")
    return story_steps.RUNNERS["story_hooks"](raw, ctx.cfg, None)


def voices(ctx: Ctx) -> Any:
    return _mod(AUDIO).run_voices(ctx.raw(), ctx.cfg, None, None, ctx.step)


def plan_kit(ctx: Ctx) -> Any:
    fn = _piece(DESIGN, "plan_kit")
    if fn:
        return fn(ctx.raw(), ctx.cfg, None, ctx.step)
    # story_design.plan_kit(raw, cfg, note, step) replaces this: today the whole Sets and props step (the plan and
    # every set, prop, pose and view it asks for; it needs the cast drawn, see extra_waits)
    return _mod(DESIGN).run_kit(ctx.raw(), ctx.cfg, None, None, ctx.step)


def draw_sets_props(ctx: Ctx) -> Any:
    fn = _piece(DESIGN, "draw_sets_props")
    if fn:
        return fn(ctx.raw(), ctx.cfg, ctx.step)
    # story_design.draw_sets_props(raw, cfg, step) replaces this: today the kit plan node draws them
    return None


def prepare_sound(ctx: Ctx) -> Any:
    fn = _piece(AUDIO, "prepare_sound")
    if fn:
        return fn(ctx.raw(), ctx.cfg, ctx.step)
    # story_audio.prepare_sound(raw, cfg, step) replaces this: today the whole Sound step runs in the mix node
    return None


def mix_sound(ctx: Ctx) -> Any:
    fn = _piece(AUDIO, "mix_sound")
    if fn:
        return fn(ctx.raw(), ctx.cfg, ctx.step)
    # story_audio.mix_sound(raw, cfg, step) replaces this: today the whole Sound step
    return _mod(AUDIO).run_sound(ctx.raw(), ctx.cfg, None, None, ctx.step)


def plan_storyboard(ctx: Ctx) -> Any:
    fn = _piece(BOARD, "plan")
    if fn:
        return fn(ctx.raw(), ctx.cfg, None, ctx.step)
    # story_storyboard.plan(raw, cfg, note, step) replaces this: today the whole Storyboard step (plan, heights and
    # prop sides, staged on the drawings as they are)
    return _mod(BOARD).run_storyboard(ctx.raw(), ctx.cfg, None, None, ctx.step)


def plan_extras(ctx: Ctx) -> Any:
    fn = _piece(BOARD, "extras")
    if fn:     # it asks story_design.ensure_for_plan for the heights and prop sides the plan uses
        return fn(ctx.raw(), ctx.cfg, ctx.step)
    # story_storyboard.extras(raw, cfg, step) replaces this: today the whole Storyboard step draws them
    return None


def restage(ctx: Ctx) -> Any:
    fn = _piece(BOARD, "restage")
    if not fn:
        # story_storyboard.restage(raw, cfg, step) replaces this: today the storyboard is staged on the finished
        # drawings, so there is nothing to restage
        return None
    before = {n: stories.read_json(ctx.pdir(n) / "plan.json") for n in ctx.parts()}
    res = fn(ctx.raw(), ctx.cfg, ctx.step)
    stale_fn = _piece(COMPOSE, "stale_shots")
    for n in ctx.parts():
        after = stories.read_json(ctx.pdir(n) / "plan.json")
        stale = list(stale_fn(ctx.job(n), before[n], after) or []) if stale_fn else []
        stories.write_json(ctx.pdir(n) / "restage_stale.json", {"shots": stale})
    return res


def _write_shots_parts(ctx: Ctx, fn) -> list[str]:
    warnings: list[str] = []
    for n in ctx.parts():
        job = ctx.job(n)
        job.extra["compose_reuse"] = "auto"     # a shot whose prompt is unchanged keeps its animation
        job.save()
        try:
            warnings += _warnings(fn(job, ctx.cfg))
        finally:
            job.extra.pop("compose_reuse", None)
            job.save()
    return warnings


def write_shots(ctx: Ctx) -> Any:
    fn = _piece(COMPOSE, "write_shots")
    if fn:
        return {"warnings": _write_shots_parts(ctx, fn)}
    # s6_compose.write_shots(job, cfg) replaces this: today the whole Animation step (shots, page, check), so it
    # waits for every drawing and the mixed sound (extra_waits)
    return _mod("reelgen.studio.story_animation").run_animation(ctx.raw(), ctx.cfg, None, None, ctx.step)


def rewrite_stale_shots(ctx: Ctx) -> Any:
    fn = _piece(COMPOSE, "write_shots")
    if not fn:
        return None     # with the whole Animation step there is no restaging, so nothing went stale
    stale = {n: (stories.read_json(ctx.pdir(n) / "restage_stale.json") or {}).get("shots") or [] for n in ctx.parts()}
    if not any(stale.values()):
        return None
    ctx.step("Writing again: " + ", ".join(s for ids in stale.values() for s in ids)[:200])
    return {"warnings": _write_shots_parts(ctx, fn)}


def assemble_and_check(ctx: Ctx) -> Any:
    fn = _piece(COMPOSE, "assemble_and_check")
    if not fn:
        return None     # s6_compose.assemble_and_check(job, cfg) replaces this: today the shots node does it
    warnings: list[str] = []
    for n in ctx.parts():
        warnings += _warnings(fn(ctx.job(n), ctx.cfg))
    return {"warnings": warnings}


def render(ctx: Ctx) -> Any:
    from reelgen.studio import story_variants
    for n in ctx.parts():
        story_variants.render_video(ctx.story_id, n, None, ctx.cfg, ctx.step)
    return None


RUN: dict[str, Callable[[Ctx], Any]] = {
    "cast": draw_cast, "extras": draw_character_extras, "hooks": hooks, "voices": voices, "kit_plan": plan_kit,
    "sets_props": draw_sets_props, "sound_prep": prepare_sound, "storyboard": plan_storyboard,
    "plan_extras": plan_extras, "restage": restage, "shots": write_shots, "shots_redo": rewrite_stale_shots,
    "sound_mix": mix_sound, "assemble": assemble_and_check, "render": render,
}


def run(name: str, ctx: Ctx) -> dict[str, Any]:
    res = RUN[name.split(":")[0]](ctx)
    return {"warnings": _warnings(res)}


def shapes() -> dict[str, str]:
    """For each node, whether its own piece is called ("piece") or a whole step stands in ("whole step")."""
    pieces = {"cast": (DESIGN, "draw_cast"), "extras": (DESIGN, "draw_character_extras"),
              "kit_plan": (DESIGN, "plan_kit"), "sets_props": (DESIGN, "draw_sets_props"),
              "sound_prep": (AUDIO, "prepare_sound"), "sound_mix": (AUDIO, "mix_sound"),
              "storyboard": (BOARD, "plan"), "plan_extras": (BOARD, "extras"), "restage": (BOARD, "restage"),
              "shots": (COMPOSE, "write_shots"), "shots_redo": (COMPOSE, "write_shots"),
              "assemble": (COMPOSE, "assemble_and_check")}
    return {n: "piece" if has(*mp) else "whole step" for n, mp in pieces.items()}


def extra_waits() -> dict[str, list[str]]:
    """What a whole-step stand-in needs beyond the graph ("extras:*" means every character's extras)."""
    out: dict[str, list[str]] = {}
    if not has(DESIGN, "plan_kit"):
        out["kit_plan"] = ["cast"]          # the whole kit step refuses to run before the cast is drawn
    if not has(COMPOSE, "write_shots"):     # the whole animation step builds the page: every drawing and the sound
        out["shots"] = ["sets_props", "extras:*", "plan_extras", "restage", "sound_mix", "cast"]
    return out


def describe() -> str:
    return json.dumps(shapes(), indent=2)
