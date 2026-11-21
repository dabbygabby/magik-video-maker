"""The animation step of a studio story: compose every part's HyperFrames composition, or reanimate one shot.

`run_animation` animates all chosen parts at once (the compose stage, optionally with a note sent with every shot's
call), or re-asks Claude for a single shot and re-checks the composition. `animation_view` lists each part's
composition URL, shots and the compose result counts.
"""
from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import composer, job as jobmod, pipeline, render
from reelgen.config import ROOT
from reelgen.job import Job, StageError
from reelgen.llm import LLM
from reelgen.stages import s6_compose, s7_qa
from reelgen.studio import stories
from reelgen.studio.schemas import AnimationPart, AnimationShot, StoryAnimation
from reelgen.studio.story_storyboard import _pdir, _script_parts, _url

Step = Callable[[str], None]

LATER = ("qa", "render")


def _clear_after(job: Job) -> None:
    for name in LATER:
        try:
            mod = pipeline.stage_module(job, name)
        except StageError:
            continue
        for out in mod.OUTPUTS:
            p = job.path(out)
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()


def _animate_part(story_id: str, part: int, cfg: dict, note: str | None, workers: int) -> None:
    job = Job.load(f"{story_id}-p{part}")
    part_cfg = dict(cfg)
    part_cfg["compose_workers"] = workers
    if note:
        job.extra["compose_note"] = note
    else:
        job.extra.pop("compose_note", None)
    job.save()
    try:
        pipeline.stage_module(job, "compose").run(job, part_cfg)
    finally:
        job.extra.pop("compose_note", None)
        job.save()
    _clear_after(job)


def _reanimate_shot(story_id: str, part: int, shot_id: str, cfg: dict, note: str, step: Step) -> None:
    job = Job.load(f"{story_id}-p{part}")
    step(f"Reanimating shot {shot_id}")
    kit = (ROOT / "docs" / "compose-kit.md").read_text()
    llm = LLM(cfg, job.llm_dir)
    plan, bible = job.read_json("plan.json"), job.read_json("bible.json")
    project = job.path("composition")
    dur = float(plan.get("duration") or 0)
    _, original = s7_qa.latest_creative(job)
    key = f"shot {shot_id}"

    def redo(creative: dict, problems: list[str]) -> dict:
        new, _done, failed = s7_qa.redo_parts(llm, cfg, kit, creative, {key: problems})
        if failed:
            raise StageError(f"Couldn't reanimate shot {shot_id}: {failed[0].get('reason')}")
        return new

    def check(creative: dict) -> tuple[list[dict], list[dict]]:
        composer.assemble(job, cfg, plan, bible, creative, project)
        return render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4)))

    new = redo(original, [f"The creator asks for this change: {note}"])
    errors, warnings = check(new)
    if errors:
        new = redo(new, s6_compose._problem_lines(errors))
        errors, warnings = check(new)
    if errors:
        composer.assemble(job, cfg, plan, bible, original, project)
        lines = s6_compose._problem_lines(errors)[:5]
        raise StageError(f"Shot {shot_id} still fails the HyperFrames check: " + "; ".join(lines))
    job.write_json(f"creative_qa{s7_qa._next_qa_index(job)}.json", new)
    meta = job.read_json("compose.json") if job.path("compose.json").is_file() else {}
    meta = meta if isinstance(meta, dict) else {}
    meta["errors"], meta["warnings"] = s6_compose._brief(errors), s6_compose._brief(warnings)
    meta.setdefault("edits", []).append({"shot": shot_id, "note": note})
    job.write_json("compose.json", meta)
    _clear_after(job)


def run_animation(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    story_id = raw["id"]
    parts = [int(p["part"]) for p in _script_parts(story_id)]
    for n in parts:
        if not (_pdir(story_id, n) / "plan.json").is_file():
            raise ValueError("Plan the storyboard first")
    note = (note or "").strip() or None
    kind = (item or {}).get("kind")
    if kind in ("part", "shot"):
        n = int(item["part"])
        if n not in parts:
            raise KeyError(f"part {n}")
        chosen = [n]
        if kind == "shot":
            plan = stories.read_json(_pdir(story_id, n) / "plan.json") or {}
            if item["id"] not in {s.get("id") for s in plan.get("shots") or []}:
                raise KeyError(f"shot {item['id']}")
            if not note:
                raise ValueError("Say what to change in this shot's animation")
            if not (_pdir(story_id, n) / "composition" / "index.html").is_file():
                raise ValueError("Animate the part first")
            _reanimate_shot(story_id, n, item["id"], cfg, note, step)
            return
    else:
        chosen = parts
    workers = max(2, int(cfg.get("compose_workers", 12)) // len(chosen))
    step(f"Animating {len(chosen)} part(s)")
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        futures = {n: pool.submit(_animate_part, story_id, n, cfg, note, workers) for n in chosen}
        for n, fut in futures.items():
            try:
                fut.result()
                step(f"Animated part {n}")
            except Exception as e:  # noqa: BLE001 - reported together below
                errors.append(f"part {n}: {e}")
    if errors:
        raise StageError("Couldn't animate " + "; ".join(errors))


def animation_view(story_id: str) -> StoryAnimation:
    out = []
    for p in _script_parts(story_id):
        n = int(p["part"])
        pdir = _pdir(story_id, n)
        env = stories.read_json(pdir / "envelope.json")
        plan = stories.read_json(pdir / "plan.json")
        comp = stories.read_json(pdir / "compose.json")
        comp = comp if isinstance(comp, dict) else {}
        shots = []
        if isinstance(plan, dict):
            shots = [AnimationShot(id=s["id"], start=float(s["start"]), end=float(s["end"]),
                                   framing=s.get("framing", ""), beat=s.get("beat", ""))
                     for s in plan.get("shots") or []]
        out.append(AnimationPart(
            part=n, title=p.get("title", ""),
            duration=float(env["duration"]) if isinstance(env, dict) and env.get("duration") is not None else None,
            src=_url(pdir / "composition" / "index.html"),
            audio=_url(pdir / "audio.wav") or _url(pdir / "audio_voice.wav"), shots=shots,
            rounds=int(comp.get("rounds") or 0), errors=len(comp.get("errors") or []),
            warnings=len(comp.get("warnings") or [])))
    return StoryAnimation(parts=out)
