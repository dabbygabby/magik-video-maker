"""The animation step of a studio story: compose every part's HyperFrames composition, or reanimate one shot.

`run_animation` animates all chosen parts at once (the compose stage, optionally with a note sent with every shot's
call), or re-asks Claude for a single shot and re-checks the composition. `animation_view` lists each part's
composition URL, shots and the compose result counts.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import composer, job as jobmod, pipeline, render, rule_checks
from reelgen.config import ROOT, load_config
from reelgen.job import Job, StageError
from reelgen.llm import LLM
from reelgen.stages import s6_compose, s7_qa
from reelgen.studio import stories
from reelgen.studio.schemas import AnimationPart, AnimationShot, RetentionCheck, StoryAnimation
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


def _frame_index(path: Path) -> int:
    m = re.search(r"frame-(\d+)", path.name)   # hyperframes snapshot names: frame-07-at-7s.png
    return int(m.group(1)) if m else 0


def video_frames(video: Path, times: list[float], fps: float, out_dir: Path) -> list[Path]:
    """The frames of `video` at whole-frame `times` (exact frame numbers, so the same pictures the page shows at
    those times), as PNGs in `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    nums = "+".join(f"eq(n\\,{round(t * fps)})" for t in times)
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", f"select='{nums}'", "-fps_mode", "vfr",
                        "-start_number", "0", str(out_dir / "frame-%02d.png")], capture_output=True, text=True,
                       timeout=300)
    frames = sorted(out_dir.glob("frame-*.png"), key=_frame_index)
    if p.returncode != 0 or len(frames) != len(times):
        raise StageError(f"ffmpeg gave {len(frames)} of {len(times)} frames: " + " ".join((p.stderr or "").split())[-300:])
    return frames


def measure_picture(job: Job, cfg: dict, video: Path | None = None) -> dict | None:
    """One frame a second of the part's animation, measured the way the reel study measures a winning reel
    (`rule_checks.frame_changes`), saved as picture.json with the composition it was measured on. With `video` (an
    MP4 of the current page) the frames are read from it with ffmpeg, else the page is snapshotted. Advice for the
    Animation step: a failure here never fails the animation (None, and no picture.json)."""
    index = job.path("composition") / "index.html"
    plan = job.read_json("plan.json") if job.path("plan.json").is_file() else {}
    dur = float(plan.get("duration") or 0)
    if not index.is_file() or dur <= 0:
        return None
    frames_dir = job.path("picture_frames")
    shutil.rmtree(frames_dir, ignore_errors=True)
    times = [float(t) for t in range(int(dur - 0.05) + 1)]
    try:
        frames = None
        if video is not None and Path(video).is_file():
            try:
                frames = video_frames(Path(video), times, float(cfg.get("fps") or 30), frames_dir)
            except (StageError, OSError, subprocess.SubprocessError) as e:
                print(f"[animation] reading frames from {Path(video).name} failed, snapshotting the page: {e}")
                shutil.rmtree(frames_dir, ignore_errors=True)
        if frames is None:
            frames = render.snapshot(cfg, job.path("composition"), times, frames_dir,
                                     timeout=render.scaled_timeout(300, dur, 4))
        m = rule_checks.frame_changes(sorted(frames, key=_frame_index))
    except Exception as e:  # noqa: BLE001 - advice only
        job.path("picture.json").unlink(missing_ok=True)
        print(f"[animation] couldn't measure the picture of {job.id}: {e}")
        return None
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)
    m["composition_mtime"] = index.stat().st_mtime
    job.write_json("picture.json", m)
    return m


def _measured(pdir: Path) -> dict | None:
    """picture.json when it was measured on the current composition, else None (re-animated since)."""
    m = stories.read_json(pdir / "picture.json")
    index = pdir / "composition" / "index.html"
    if not isinstance(m, dict) or not index.is_file() or m.get("composition_mtime") != index.stat().st_mtime:
        return None
    return m


def _animate_part(story_id: str, part: int, cfg: dict, note: str | None, workers: int) -> None:
    job = Job.load(f"{story_id}-p{part}")
    part_cfg = dict(cfg)
    part_cfg["compose_workers"] = workers
    if note:
        job.extra["compose_note"] = note
    else:
        job.extra.pop("compose_note", None)
    # the page half syncs the drawings too; doing it here first means a drawing whose size or ground line changed
    # since the storyboard (the shots were staged on the old one) is refused before any animation is paid for
    try:
        s6_compose.sync_drawings(job)
    except StageError as e:
        raise ValueError(str(e)) from e
    # shots whose prompt is unchanged keep their animation; pressing Animate with nothing changed still redoes all
    job.extra["compose_reuse"] = "auto"
    job.save()
    mod = pipeline.stage_module(job, "compose")
    video = None
    try:
        if hasattr(mod, "write_shots") and hasattr(mod, "assemble_and_check"):
            mod.write_shots(job, part_cfg)
            # the MP4 is rendered alongside the page check, so the picture is measured from it and Render reuses it
            want = job.dir / f"{job.id}.mp4" if cfg.get("animate_renders", True) else None
            video = mod.assemble_and_check(job, part_cfg, video=want).get("video")
        else:
            mod.run(job, part_cfg)
    finally:
        job.extra.pop("compose_note", None)
        job.extra.pop("compose_reuse", None)
        job.save()
    _clear_after(job)
    if video is not None:
        measure_picture(job, cfg, video=video)
    else:
        measure_picture(job, cfg)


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
    step(f"Measuring the picture of part {part}")
    measure_picture(job, cfg)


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


def fallback_checks(comp: dict) -> list[RetentionCheck]:
    """The parts the animation step had to play on a fallback (compose.json `part_warnings`), as warnings on the
    Animation step: which shot or setting, what it plays instead, and why."""
    out = []
    for w in comp.get("part_warnings") or []:
        if not isinstance(w, dict) or not w.get("part"):
            continue
        part = str(w["part"])
        if w.get("fallback") == "mended":      # plays as written, with elements added: a note, not a warning
            out.append(RetentionCheck(
                id=f"compose.mended.{part.replace(' ', '.')}", title=f"{part.capitalize()} mended", status="pass",
                detail=str(w.get("reason") or "")[:600],
                why="The animation code looked up an element its markup lacked, so the element was added in code "
                    "and the shot plays as the model wrote it."))
            continue
        out.append(RetentionCheck(
            id=f"compose.fallback.{part.replace(' ', '.')}", title=f"{part.capitalize()} {w.get('fallback') or 'played plain'}",
            status="warn", detail=str(w.get("reason") or "")[:600],
            why="Its animation code kept failing the check, so the shot plays without it (characters, captions and "
                "camera still play). Redo the shot to try again."))
    return out


def animation_view(story_id: str) -> StoryAnimation:
    out = []
    for p in _script_parts(story_id):
        n = int(p["part"])
        pdir = _pdir(story_id, n)
        env = stories.read_json(pdir / "envelope.json")
        plan = stories.read_json(pdir / "plan.json")
        comp = stories.read_json(pdir / "compose.json")
        comp = comp if isinstance(comp, dict) else {}
        shots, checks = [], []
        if isinstance(plan, dict):
            shots = [AnimationShot(id=s["id"], start=float(s["start"]), end=float(s["end"]),
                                   framing=s.get("framing", ""), beat=s.get("beat", ""))
                     for s in plan.get("shots") or []]
            checks = rule_checks.animation_checks(plan, _measured(pdir), plan.get("reel_kind"),
                                                  plan.get("rulebook_version"), cfg=load_config())
        checks = fallback_checks(comp) + list(checks)
        out.append(AnimationPart(
            part=n, title=p.get("title", ""),
            duration=float(env["duration"]) if isinstance(env, dict) and env.get("duration") is not None else None,
            src=_url(pdir / "composition" / "index.html"),
            audio=_url(pdir / "audio.wav") or _url(pdir / "audio_voice.wav"), shots=shots,
            rounds=int(comp.get("rounds") or 0), errors=len(comp.get("errors") or []),
            warnings=len(comp.get("warnings") or []), checks=checks))
    return StoryAnimation(parts=out)
