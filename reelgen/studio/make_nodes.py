"""The pieces the unattended run calls (make_run), one function per node, and nothing else: the only place that knows
which step function does each node's work.

Every node function takes a `Ctx` and returns {"warnings": [...]} (style problems and drawings that fell back; they
never fail the run). `outputs(name, ctx)` lists the files a node makes, without running it: the run fingerprints them
to tell whether a node is still valid, and a step made by hand is taken over when they exist.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from reelgen.studio import stories

Step = Callable[[str], None]
SHOTS_PLAN = "run_shots_plan.json"   # the plan the shots were last written on (the run's own file, per part)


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


def plan_needs(ctx: Ctx) -> dict[str, list]:
    """What the parts' plans show of each character: (id, pose, view) of every actor and of every turn or pose
    change its actions make (walk turns and orbit swaps are turn actions in a staged plan). Only characters: the
    planned set angles and props are drawn by their own nodes."""
    seen: dict[tuple[str, str, str], None] = {}
    for n in ctx.parts():
        plan = stories.read_json(ctx.pdir(n) / "plan.json") or {}
        for shot in plan.get("shots") or []:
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
    return {"characters": [list(k) for k in seen], "props": [], "sets": []}


def _need_files(ctx: Ctx) -> list[Path]:
    bdir, chars = ctx.bible_path().parent, {c.get("id"): c for c in ctx.bible().get("characters") or []}
    out: list[Path] = []
    for cid, pose, view in plan_needs(ctx)["characters"]:
        c = chars.get(cid) or {}
        entry = (c.get("poses") or {}).get(pose) if pose != "standing" else (c.get("views") or {}).get(view)
        if pose == "standing" and view == "front":
            continue                         # the front is the cast node's
        out += _svg(bdir, (entry or {}).get("svg"))
    return sorted(set(out))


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
    "plan_extras": lambda ctx: [ctx.pdir(n) / "plan_extras.json" for n in _answered(ctx)],
    "restage": lambda ctx: [ctx.pdir(n) / "plan.json" for n in _answered(ctx)],
    "shots": lambda ctx: _part_files(ctx, "compose_shots.json", SHOTS_PLAN),
    "shots_redo": lambda ctx: _part_files(ctx, "compose_shots.json", SHOTS_PLAN),
    "sound_mix": lambda ctx: _part_files(ctx, "audio.wav", "sound.json") + [_story_file(ctx, "sound_plan.json")],
    "assemble": lambda ctx: _part_files(ctx, "composition/index.html", "compose.json"),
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
    """The fronts only; the other angles are drawn when a plan uses them (plan_drawings)."""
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


def plan_storyboard(ctx: Ctx) -> Any:
    from reelgen.studio import story_storyboard
    story_storyboard.plan(ctx.raw(), ctx.cfg, None, ctx.step)
    warnings: list[str] = []
    for n in ctx.parts():
        plan = stories.read_json(ctx.pdir(n) / "plan.json") or {}
        warnings += _texts(plan.get("warnings"), f"part {n}: ")
    return {"warnings": warnings}


def draw_for_plan(ctx: Ctx) -> Any:
    """Only the poses and turned views the plan shows and the kit lacks (never raises for a picture)."""
    from reelgen.studio import story_design
    res = story_design.ensure_for_plan(ctx.raw(), ctx.cfg, plan_needs(ctx), ctx.step) or {}
    return {"warnings": [f"{label} not drawn, falls back: {err}" for label, err in (res.get("failed") or {}).items()]}


def plan_extras(ctx: Ctx) -> Any:
    from reelgen.studio import story_storyboard
    if not _answered(ctx):
        return {"warnings": [OLD_PLAN]}
    reports = story_storyboard.extras(ctx.raw(), ctx.cfg, ctx.step) or {}
    warnings: list[str] = []
    for n, rep in sorted(reports.items()):
        rep = rep or {}
        if rep.get("fallback_shots"):
            warnings.append(f"part {n}: back to eye level: {', '.join(map(str, rep['fallback_shots']))}")
        for label, err in (((rep.get("heights") or {}).get("failed") or {}) | ((rep.get("props") or {}).get("failed") or {})).items():
            warnings.append(f"part {n}: {label} not drawn: {err}")
        if rep.get("waiting"):
            warnings.append(f"part {n}: heights waiting for their eye-level angle: "
                            + ", ".join("/".join(map(str, w)) for w in rep["waiting"]))
    return {"warnings": warnings}


def restage(ctx: Ctx) -> Any:
    from reelgen.studio import story_storyboard
    if not _answered(ctx):
        return {"warnings": [OLD_PLAN]}
    reports = story_storyboard.restage(ctx.raw(), ctx.cfg, ctx.step) or {}
    warnings: list[str] = []
    for n, rep in sorted(reports.items()):
        rep = rep or {}
        warnings += _texts(rep.get("problems"), f"part {n}: restaging kept the old staging: ")
        if rep.get("extras_left"):
            warnings.append(f"part {n}: still not drawn: {', '.join(map(str, rep['extras_left'][:12]))}")
    return {"warnings": warnings}


def _write(ctx: Ctx, n: int) -> list[str]:
    from reelgen.stages import s6_compose
    job = ctx.job(n)
    job.extra["compose_reuse"] = "all"        # a shot whose prompt is unchanged keeps its animation
    job.save()
    try:
        res = s6_compose.write_shots(job, ctx.cfg) or {}
    finally:
        job.extra.pop("compose_reuse", None)
        job.save()
    stories.write_json(ctx.pdir(n) / SHOTS_PLAN, stories.read_json(ctx.pdir(n) / "plan.json"))
    return _texts(res.get("part_warnings") if isinstance(res, dict) else None, f"part {n}: ")


def write_shots(ctx: Ctx) -> Any:
    """Every shot, on the plan as the storyboard staged it (no drawing or sound needed)."""
    return {"warnings": [w for n in ctx.parts() for w in _write(ctx, n)]}


def rewrite_stale_shots(ctx: Ctx) -> Any:
    """Write again the shots whose code no longer fits the restaged plan (stale_shots names them; compose_reuse
    "all" re-asks exactly those)."""
    from reelgen.stages import s6_compose
    warnings: list[str] = []
    for n in ctx.parts():
        before = stories.read_json(ctx.pdir(n) / SHOTS_PLAN)
        after = stories.read_json(ctx.pdir(n) / "plan.json")
        if not isinstance(before, dict) or not isinstance(after, dict):
            continue
        stale = s6_compose.stale_shots(ctx.job(n), before, after, ctx.cfg)
        if stale:
            ctx.step(f"Part {n}: writing again {', '.join(stale[:10])}")
            warnings += _write(ctx, n)
    return {"warnings": warnings}


def assemble_and_check(ctx: Ctx) -> Any:
    """Build the page, check it and render the MP4 in the same pass."""
    from reelgen.stages import s6_compose
    from reelgen.studio import story_animation
    warnings: list[str] = []
    for n in ctx.parts():
        job = ctx.job(n)
        s6_compose.assemble_and_check(job, ctx.cfg, video=job.dir / f"{job.id}.mp4", sync=True)
        story_animation._clear_after(job)        # the qa and render records of the old page
        comp = stories.read_json(ctx.pdir(n) / "compose.json") or {}
        warnings += _texts(comp.get("part_warnings"), f"part {n}: ")
    return {"warnings": warnings}


def render(ctx: Ctx) -> Any:
    """The MP4 the check made is reused while the page is unchanged; then the platform cuts and the picture measure."""
    from reelgen.studio import story_animation, story_variants
    warnings: list[str] = []
    for n in ctx.parts():
        out = story_variants.render_video(ctx.story_id, n, None, ctx.cfg, ctx.step)
        try:
            story_animation.measure_picture(ctx.job(n), ctx.cfg, video=out)
        except Exception as exc:  # noqa: BLE001 - advice only
            warnings.append(f"part {n}: the picture couldn't be measured: {exc}")
    return {"warnings": warnings}


RUN: dict[str, Callable[[Ctx], Any]] = {
    "cast": draw_cast, "hooks": hooks, "voices": voices, "kit_plan": plan_kit, "sets": draw_sets,
    "props": draw_props, "sound_prep": prepare_sound, "storyboard": plan_storyboard,
    "plan_drawings": draw_for_plan, "plan_extras": plan_extras, "restage": restage, "shots": write_shots,
    "shots_redo": rewrite_stale_shots, "sound_mix": mix_sound, "assemble": assemble_and_check, "render": render,
}

# the model calls each node makes (prompt names in the call logs), to put each call on its node in the timeline
CALLS: dict[str, tuple[str, ...]] = {
    "cast": ("s4_character_svg", "studio_kit_character", "studio_character_spec", "s4_rig_upgrade", "s4_drag_parts"),
    "hooks": ("s0_hooks",), "kit_plan": ("studio_design_plan",), "sets": ("s4_set_angle",), "props": ("s4_prop_svg",),
    "sound_prep": ("studio_sound_plan", "s_sound_pick"), "storyboard": ("s5_plan",),
    "plan_drawings": ("s4_pose_svg", "s4_view_svg"),
    "plan_extras": ("s4_set_height", "s4_height_svg", "s4_prop_side", "s4_prop_view_svg"),
    "shots": ("s6_shot", "s6_setting"), "shots_redo": ("s6_shot", "s6_setting"), "assemble": ("s6_fix",),
}


def log_dirs(ctx: Ctx) -> list[Path]:
    """Where the story's model calls are logged: the story's, the kit's and each part's llm/ folders."""
    return [stories.story_dir(ctx.story_id) / "llm", ctx.bible_path().parent / "llm",
            *[ctx.pdir(n) / "llm" for n in ctx.parts()]]


def run(name: str, ctx: Ctx) -> dict[str, Any]:
    res = RUN[name.split(":")[0]](ctx)
    return {"warnings": list(res.get("warnings") or []) if isinstance(res, dict) else []}
