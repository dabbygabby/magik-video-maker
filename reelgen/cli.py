from __future__ import annotations

import json
import os
import shutil
import time
import traceback
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from reelgen import render as render_mod
from reelgen.config import load_config, load_env
from reelgen.costs import format_cost, run_cost
from reelgen.doctor import run_doctor
from reelgen.job import OUT, STAGES, Job, StageError, rel, slug
from reelgen.pipeline import StageFailure, StageInterrupted, plan_run, run_pipeline
from reelgen.transcript import parse_time

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="ReelGen — YouTube voiceover → animated vertical reel",
)


@app.command()
def doctor(
    online: bool = typer.Option(False, "--online", help="Verify API key and models over the network."),
    json_out: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Check the environment."""
    raise typer.Exit(run_doctor(online, json_out))


@app.command()
def make(
    video: Optional[Path] = typer.Option(None, "--video", help="Source video (.mp4 ...)."),
    transcript: Optional[Path] = typer.Option(None, "--transcript", help=".srt, .vtt or .json transcript."),
    start: Optional[str] = typer.Option(None, "--start", help="Segment start, e.g. 00:04:12 or 252.3."),
    duration: Optional[float] = typer.Option(None, "--duration", help="Segment length in seconds (default 30)."),
    auto: bool = typer.Option(False, "--auto", help="Let Claude pick the segment (M6)."),
    job: Optional[str] = typer.Option(None, "--job", help="Job id (resume if it exists)."),
    from_stage: Optional[str] = typer.Option(None, "--from-stage", help="Redo from this stage onward."),
    bible: Optional[Path] = typer.Option(None, "--bible", help="Reuse an existing bible.json."),
    verbose: bool = typer.Option(False, "--verbose", help="Print the full traceback when a stage fails."),
    show_words: bool = typer.Option(False, "--show-words", help="Also print the per-word timing table."),
    model: Optional[str] = typer.Option(
        None, "--model", help="One model for every LLM call of this job: haiku | sonnet | opus | <model id> | "
                              "default (back to config.yaml). Remembered for resumed runs."),
    story: Optional[str] = typer.Option(None, "--story", help="Series mode: story id (work/<story>/script.json)."),
    part: Optional[int] = typer.Option(None, "--part", help="Series mode: which part of the script (1, 2, 3)."),
    scenes: Optional[str] = typer.Option(None, "--scenes", help="Series mode: only these scene ids, comma-separated "
                                                                "(a slice, e.g. p1s4,p1s5)."),
) -> None:
    """Make a reel from a video + transcript (or, with --story/--part, from an approved series script)."""
    load_env()
    cfg = load_config()
    console = Console()
    t_start = time.time()
    try:
        j, from_stage = _prepare_job(video, transcript, start, duration, auto, job, from_stage, bible, console,
                                     story=story, part=part, scenes=scenes)
        if from_stage is not None and from_stage not in STAGES:
            raise StageError(f"unknown stage {from_stage!r}; valid stages: {', '.join(STAGES)}")
        if model is not None:
            if model == "default":
                j.extra.pop("model", None)
            else:
                j.extra["model"] = resolve_model(model)
        if j.extra.get("model"):
            cfg = apply_model_override(cfg, j.extra["model"])
            console.print(f"models: every LLM call uses [bold]{j.extra['model']}[/bold] for this job")
        j.save()
        console.print(f"job [bold]{j.id}[/bold] → work/{j.id}/")
        problems = preflight(j, cfg, plan_run(j, from_stage))
        if problems:
            lines = "\n".join(f"  • {p}" for p in problems)
            console.print(f"[red]cannot start: {len(problems)} problem(s), nothing was run[/red]\n[red]{lines}[/red]",
                          highlight=False, markup=True)
            raise typer.Exit(1)
        results = run_pipeline(j, cfg, from_stage, console)
        wall = time.time() - t_start
        _print_words(j, console, show_words)
        _print_bible(j, console)
        _print_plan(j, console)
        _print_qa(j, console)
        console.print(_summary_panel(j, results, wall, t_start - 1.0))
    except StageInterrupted as e:
        console.print(f"\n[yellow]interrupted during {e.stage}; resume with: "
                      f"reelgen make --job {e.job_id} --from-stage {e.stage}[/yellow]", highlight=False)
        raise typer.Exit(130)
    except KeyboardInterrupt:
        console.print("\n[yellow]interrupted[/yellow]")
        raise typer.Exit(130)
    except StageFailure as e:
        console.print(f"[red]error:[/red] stage {e.stage} failed: {_first_line(e)}", highlight=False)
        console.print(f"[yellow]{e.hint}[/yellow]", highlight=False)
        console.print(f"traceback: {rel(Path(j.path('error.log')))}", highlight=False)
        if verbose and e.__cause__ is not None:
            console.print("".join(traceback.format_exception(type(e.__cause__), e.__cause__,
                                                              e.__cause__.__traceback__)), highlight=False, markup=False)
        raise typer.Exit(1)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command("make-it")
def make_it(
    story: str = typer.Argument(..., help="Studio story id (work/<story>/story.json) with an approved script."),
    from_scratch: bool = typer.Option(False, "--from-scratch", help="Ignore what is done and make every node again."),
    until: Optional[str] = typer.Option(None, "--until", help="Stop after this node (and what it waits for)."),
    only: Optional[list[str]] = typer.Option(None, "--only", help="Run only this node (repeatable), e.g. cast."),
) -> None:
    """The unattended run: approved script to rendered reel, every piece started as soon as its inputs exist."""
    from reelgen.studio import make_run, stories, tasks
    load_env()
    console = Console()
    t0 = time.monotonic()

    def show(event: str, name: str, rec: dict) -> None:
        console.print(make_run.event_line(event, name, rec, time.monotonic() - t0), highlight=False)

    try:
        stories.load_raw(story)
    except KeyError:
        console.print(f"[red]There is no story {story!r}[/red]")
        raise typer.Exit(1)
    task = tasks.register("story_make", f"Make it · {story} (terminal)",
                          {"story": story, "from_scratch": from_scratch, "until": until, "only": only})
    try:
        record = make_run.run(story, load_config(), task_id=task.id, from_scratch=from_scratch, until=until,
                              only=list(only) if only else None, on_event=show)
    except (stories.Conflict, ValueError, KeyError) as exc:
        tasks.update(task.id, status="failed", error=str(exc), finished_at=_now_iso())
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    except KeyboardInterrupt:
        tasks.update(task.id, status="failed", error="Interrupted", finished_at=_now_iso())
        console.print("[yellow]Interrupted[/yellow]")
        raise typer.Exit(130)
    ok = record["status"] == "done"
    tasks.update(task.id, status="done" if ok else "failed", error=None if ok else record.get("error"),
                 step="Done" if ok else "Failed", finished_at=_now_iso())
    console.print()
    console.print(make_run.timeline(record), highlight=False, markup=False)
    raise typer.Exit(0 if ok else 1)


@app.command("cast-early")
def cast_early(story: str = typer.Argument(..., help="Studio story id with an approved story bible.")) -> None:
    """Draw the story's missing cast fronts now, before its script exists (what approving the bible starts in the
    studio). Marks no step: the other steps can run meanwhile, and a run started meanwhile waits for it."""
    from reelgen.studio import make_run, stories
    load_env()
    console = Console()
    try:
        why = make_run._cast_early_target(story, {**load_config(), make_run.CAST_EARLY: True})
    except KeyError:
        console.print(f"[red]There is no story {story!r}[/red]")
        raise typer.Exit(1)
    if why:
        console.print(f"Nothing to draw: {why}")
        raise typer.Exit(0)
    try:
        record = make_run.run_cast_early(story, load_config())
    except stories.Conflict as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(make_run.timeline(record), highlight=False, markup=False)
    raise typer.Exit(0 if record["status"] == "done" else 1)


@app.command("prepare")
def prepare(story: str = typer.Argument(..., help="Studio story id of a quick story (from a ready world) with an approved script.")) -> None:
    """Prepare a quick story now (what approving its script starts in the studio): hooks, voices, kit plan, sets,
    props, sound preparation and the cast when it isn't drawn. A make-it started meanwhile waits for it and keeps
    what it made."""
    from reelgen.studio import make_run, stories, tasks
    load_env()
    console = Console()
    t0 = time.monotonic()
    try:
        why = make_run._prep_target(story, load_config())
    except KeyError:
        console.print(f"[red]There is no story {story!r}[/red]")
        raise typer.Exit(1)
    if why:
        console.print(f"Nothing to prepare: {why}")
        raise typer.Exit(0)

    def show(event: str, name: str, rec: dict) -> None:
        console.print(make_run.event_line(event, name, rec, time.monotonic() - t0), highlight=False)

    task = tasks.register("story_prepare", f"Getting ready · {story} (terminal)", {"story": story})
    try:
        record = make_run.run_prep(story, load_config(), task_id=task.id, on_event=show)
    except (stories.Conflict, ValueError, KeyError) as exc:
        tasks.update(task.id, status="failed", error=str(exc), finished_at=_now_iso())
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    except KeyboardInterrupt:
        tasks.update(task.id, status="failed", error="Interrupted", finished_at=_now_iso())
        console.print("[yellow]Interrupted[/yellow]")
        raise typer.Exit(130)
    ok = record["status"] == "done"
    tasks.update(task.id, status="done" if ok else "failed", error=None if ok else record.get("error"),
                 step="Done" if ok else "Failed", finished_at=_now_iso())
    if record.get("skipped"):
        console.print(f"Nothing prepared: {record['skipped']}")
    else:
        console.print()
        console.print(make_run.timeline(record), highlight=False, markup=False)
    raise typer.Exit(0 if ok else 1)


def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().isoformat(timespec="seconds")


def _first_line(e: StageFailure) -> str:
    return str(e).split("\n", 1)[0].split(": ", 1)[1] if ": " in str(e).split("\n", 1)[0] else str(e)


def preflight(job: Job, cfg: dict, stages: list[str]) -> list[str]:
    """Problems (each with its fix) that would make a stage in `stages` fail; checked before anything runs."""
    run = set(stages)
    out: list[str] = []
    series = bool(job.extra.get("story"))
    if series:
        needs_llm = bool(run & {"plan", "compose", "qa"}) or ("bible" in run and not job.bible)
    else:
        needs_llm = (("select" in run and job.auto) or bool(run & {"words", "plan", "compose", "qa"})
                     or ("bible" in run and not job.bible))
    if needs_llm:
        from reelgen.llm import LLMError, backends
        try:
            if not backends(cfg):
                out.append("no Claude access: set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN in .env")
        except LLMError as e:
            out.append(str(e))
    if series:
        if "audio" in run:
            for key in ("ELEVENLABS_API_KEY", "FREESOUND_API_KEY"):
                if not os.environ.get(key, "").strip():
                    out.append(f"{key} is not set; add {key}=... to .env (the audio stage needs it)")
        if "select" in run:
            from reelgen.job import WORK
            sp = WORK / job.extra["story"] / "script.json"
            if not sp.exists():
                out.append(f"script not found: {rel(sp)}; write it first with: reelgen script --story "
                           f"{job.extra['story']} --transcript ... --bible ...")
        if "bible" in run and not job.bible:
            out.append("series jobs reuse a story bible; pass --bible work/<bible job>/bible.json")
        tools_stages = {"audio", "render"}
    else:
        if "words" in run and cfg.get("words_engine") == "elevenlabs" and not os.environ.get("ELEVENLABS_API_KEY", "").strip():
            out.append("ELEVENLABS_API_KEY is not set; add ELEVENLABS_API_KEY=... to .env, or set words_engine: whisper in config.yaml")
        tools_stages = {"select", "audio", "render"}
    for tool in ("ffmpeg", "ffprobe"):
        if run & tools_stages and shutil.which(tool) is None:
            out.append(f"{tool} not found on PATH; install with: brew install ffmpeg")
    if not series:
        if run & {"select", "audio"}:
            if not job.video or not job.video_path.exists():
                out.append(f"video not found: {job.video or '(none)'}; pass --video <file>")
        if run & {"select", "words"}:
            if not job.transcript or not job.transcript_path.exists():
                out.append(f"transcript not found: {job.transcript or '(none)'}; pass --transcript <file>")
    if run & {"compose", "qa", "render"} and not Path(render_mod.LAUNCHER).exists():
        out.append(f"HyperFrames launcher missing: {render_mod.LAUNCHER}; install the skills with: "
                   "npx skills add heygen-com/hyperframes --agent claude-code -y --copy")
    if "bible" in run and job.bible:
        from reelgen.job import _abs
        src = _abs(job.bible)
        if not src.exists():
            out.append(f"--bible file not found: {src}")
        else:
            try:
                ids = [c["id"] for c in json.loads(src.read_text()).get("characters", [])]
            except (ValueError, KeyError, TypeError):
                ids = None
                out.append(f"--bible file is not a valid bible.json: {src}")
            if ids is not None:
                miss = [i for i in ids if not (src.parent / "characters" / f"{i}.svg").exists()]
                if miss:
                    out.append(f"--bible is missing characters/{{{','.join(miss)}}}.svg next to {src.name}")
    return out


def _fmt_t(sec: float) -> str:
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


def _clip_duration(j: Job, sel: dict) -> float | None:
    """Clip length: select.json's duration or end-start when known, else the audio's (envelope.json)."""
    if sel.get("duration"):
        return float(sel["duration"])
    if sel.get("end") is not None and sel.get("start") is not None:
        return float(sel["end"]) - float(sel["start"])
    p = j.path("envelope.json")
    if p.exists():
        try:
            return float(json.loads(p.read_text()).get("duration") or 0) or None
        except (ValueError, TypeError):
            return None
    return None


def _summary_panel(j: Job, results, wall: float, since: float) -> Panel:
    t = Table.grid(padding=(0, 2))
    t.add_column(style="bold")
    t.add_column()
    t.add_row("job", j.id)
    sel = json.loads(j.path("select.json").read_text()) if j.path("select.json").exists() else {}
    if sel and sel.get("mode") == "series":
        dur = _clip_duration(j, sel)
        t.add_row("segment", f"{sel.get('title', '')} · {sel.get('part_label', '')}"
                  + (f" ({dur:.1f}s)" if dur else "") + ", series"
                  + (f"\nscenes: {', '.join(j.extra['scenes'])}" if j.extra.get("scenes") else ""))
    elif sel:
        seg = f"{_fmt_t(sel['start'])}–{_fmt_t(sel['end'])} ({sel['end'] - sel['start']:.1f}s), {sel.get('mode', 'manual')}"
        if sel.get("mode") == "auto" and sel.get("hook"):
            seg += f"\nhook: {sel['hook']}"
        t.add_row("segment", seg)
    if j.path("bible.json").exists():
        chars = json.loads(j.path("bible.json").read_text()).get("characters", [])
        t.add_row("characters", ", ".join(c.get("name", c.get("id", "?")) for c in chars) or "-")
    if j.path("plan.json").exists():
        shots = json.loads(j.path("plan.json").read_text()).get("shots", [])
        fr = sorted({str(s.get("framing")) for s in shots if s.get("framing")})
        t.add_row("shots", f"{len(shots)}" + (f" ({', '.join(fr)})" if fr else ""))
    if j.path("qa/qa.json").exists():
        qa = json.loads(j.path("qa/qa.json").read_text())
        n = len(qa.get("remaining", []))
        verdict = "[green]pass[/green]" if qa.get("pass") else "[yellow]not clean[/yellow]"
        t.add_row("QA", f"{len(qa.get('rounds', []))} round(s), {verdict}, {n} major(s) remaining")
    stage_lines = []
    for name, status, dt in results:
        stage_lines.append(f"{name} {dt:.0f}s" if status == "ran" else f"[dim]{name} cached[/dim]")
    t.add_row("stages", ", ".join(stage_lines))
    t.add_row("wall time", f"{wall:.0f}s")
    total, lines = format_cost(run_cost(j, since))
    t.add_row("API cost", total + (" (this run)" if not lines else ""))
    for ln in lines:
        t.add_row("", f"[dim]{ln}[/dim]")
    rp = j.path("render.json")
    if rp.exists():
        r = json.loads(rp.read_text())
        outp = Path(r["output"])
        outp = outp if outp.is_absolute() else Path(OUT).parent / outp
        size = outp.stat().st_size if outp.exists() else (r.get("verify") or {}).get("size_bytes", 0)
        t.add_row("output", f"{r['output']} ({size / 1e6:.1f} MB)")
        t.add_row("open", f"open {r['output']}")
    return Panel(t, title="Summary", border_style="green", expand=False)


@app.command()
def poses(
    bible: Path = typer.Option(..., "--bible", help="bible.json to add pose drawings to."),
    character: Optional[list[str]] = typer.Option(None, "--character", help="Only this character id (repeatable)."),
    pose: Optional[list[str]] = typer.Option(None, "--pose", help="Only this pose: sitting | kneeling | lying (repeatable)."),
    force: bool = typer.Option(False, "--force", help="Redraw poses that already exist."),
    model: Optional[str] = typer.Option(None, "--model", help="haiku | sonnet | opus | <model id> (default: model_bible)."),
) -> None:
    """Draw sitting / kneeling / lying versions of each character and render a pose sheet per character."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen.poses import DEFAULT_POSES, ensure_poses

        if model:
            cfg = apply_model_override(cfg, resolve_model(model))
        if not bible.exists():
            raise StageError(f"bible not found: {bible}")
        try:
            res = ensure_poses(bible, cfg, poses=tuple(pose) if pose else DEFAULT_POSES,
                               characters=list(character) if character else None, force=force)
        except ValueError as e:
            raise StageError(str(e)) from e
        for cid, path in res["sheets"].items():
            console.print(f"pose sheet {cid}: {path}", highlight=False)
        if res["failed"]:
            console.print(f"[red]{len(res['failed'])} pose(s) failed[/red]")
            raise typer.Exit(1)
    except KeyboardInterrupt:
        console.print("\n[yellow]interrupted[/yellow]")
        raise typer.Exit(130)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def script(
    transcript: Path = typer.Option(..., "--transcript", help="The full story's transcript (.srt/.vtt/.json)."),
    bible: Path = typer.Option(..., "--bible", help="bible.json whose characters the script should use."),
    story: str = typer.Option(..., "--story", help="Story id: output goes to work/<story>/script.json + script.md."),
    model: Optional[str] = typer.Option(None, "--model", help="haiku | sonnet | opus | <model id> (default: model_script/model_compose)."),
    parts: int = typer.Option(3, "--parts", min=1, max=5, help="How many parts: 3 = a series, 1 = one standalone reel."),
) -> None:
    """Script-first mode: adapt the whole story into a 3-part series script (easy Hinglish + storyboard), or one
    standalone reel with --parts 1."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen.scriptgen import make_script, part_words
        if model:
            cfg = apply_model_override(cfg, resolve_model(model))
        for p in (transcript, bible):
            if not p.exists():
                raise StageError(f"not found: {p}")
        t0 = time.time()
        out = make_script(transcript, bible, story, cfg, parts)
        data = __import__("json").loads(out.read_text())
        for p in data["parts"]:
            console.print(f"Part {p['part']}: {p['title']} · {len(p['scenes'])} scenes · {part_words(p)} words",
                          highlight=False)
        console.print(f"script: {out}  (readable: {out.with_name('script.md')})  {time.time() - t0:.0f}s",
                      highlight=False)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def condense(
    src: str = typer.Option(..., "--from", help="Finished story id to shorten (work/<id>/script.json)."),
    story: str = typer.Option(..., "--story", help="New story id for the shortened parts (work/<story>/script.json)."),
    parts: str = typer.Option(..., "--parts", help="Part numbers to rewrite, e.g. 2,3."),
    bible: Path = typer.Option(..., "--bible", help="The story's bible.json."),
    model: Optional[str] = typer.Option(None, "--model", help="haiku | sonnet | opus | <model id> (default: model_script)."),
) -> None:
    """Rewrite parts of a finished long series to today's part length (part_seconds), keeping their story beats. Then
    run `reelgen hooks` and `reelgen polish` on the new story id and `reelgen make --story <story> --part N`."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen.scriptgen import condense_parts, part_words
        if model:
            cfg = apply_model_override(cfg, resolve_model(model))
        nos = [int(x) for x in parts.replace(" ", "").split(",") if x]
        out = condense_parts(src, story, nos, bible, cfg)
        data = __import__("json").loads(out.read_text())
        for p in data["parts"]:
            console.print(f"Part {p['part']}: {p['title']} · {len(p['scenes'])} scenes · {part_words(p)} words",
                          highlight=False)
        console.print(f"script: {out}", highlight=False)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def hooks(
    story: str = typer.Option(..., "--story", help="Story id (work/<story>/script.json)."),
    bible: Path = typer.Option(..., "--bible", help="The story's bible.json."),
    model: Optional[str] = typer.Option(None, "--model", help="haiku | sonnet | opus | <model id> (default: model_script)."),
) -> None:
    """Punch up an approved series script for Reels: a scroll-stopping opening + an on-screen hook card, and a CTA
    line + card at the end of each part. Re-running redoes it from the original script."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen.scriptgen import punch_up
        if model:
            cfg = apply_model_override(cfg, resolve_model(model))
        out = punch_up(story, bible, cfg)
        data = __import__("json").loads(out.read_text())
        for p in data["parts"]:
            console.print(f"Part {p['part']}: hook card \"{p['hook_text']}\" · opens \"{p['scenes'][0]['lines'][0]['hinglish']}\" "
                          f"· CTA card \"{p['cta_text']}\"", highlight=False)
        console.print(f"script: {out}", highlight=False)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def room(
    story: str = typer.Option(..., "--story", help="Story id: files go to work/<story>/ (the room's in room/)."),
    brief: Optional[str] = typer.Option(None, "--brief", help="What the reel is about, in a line or a paragraph."),
    transcript: Optional[Path] = typer.Option(None, "--transcript", help="A transcript to make the reel from (.srt/.vtt/.json)."),
    telling: str = typer.Option("", "--telling", help="Your rough telling of the story (optional)."),
    format: str = typer.Option("story", "--format", help="list | story | explainer | demo | skit | opinion | news | other"),
    language: str = typer.Option("hinglish", "--language", help="hinglish | english | hindi"),
    length: Optional[int] = typer.Option(None, "--length", help="Seconds; leave out to let the story decide."),
    take: Optional[int] = typer.Option(None, "--take", help="Which take to write (1-3); default: the recommended one."),
    stage: str = typer.Option("all", "--stage", help="plan (research, model reel, takes) | write | all"),
    channel: Optional[str] = typer.Option(None, "--channel", help="A channel id: its audience, genre and templates (decision 0048)."),
    template: Optional[str] = typer.Option(None, "--template", help="Write on this template (every take); needs --channel."),
    no_templates: bool = typer.Option(False, "--no-templates", help="Model on the reel study even when the channel has templates."),
) -> None:
    """The writers' room (decision 0024): research, a winning reel to model on, three takes, then the words written
    alone, judged like a viewer and next to the winner, rewritten from their notes and directed. See docs/writers-room.md."""
    import json
    load_env()
    cfg = load_config()
    console = Console()
    from reelgen import rulebook
    from reelgen.room import common, run as room_run, takes as room_takes
    from reelgen.transcript import load_transcript
    ch = None
    tids: list[str] = []
    if channel:
        from reelgen import channels, templates
        ch = channels.get_channel(channel)
        if not no_templates:
            tids = [t["id"] for t in templates.for_story(channel, ch.get("genre"))]
            if template and template not in tids:
                raise typer.BadParameter(f"{template} is not one of the channel's templates: {', '.join(tids) or 'none'}")
    elif template:
        raise typer.BadParameter("--template needs --channel")
    kind = rulebook.kind_of(format, "animation", language, (ch or {}).get("genre"), "template" if tids else "room")
    cfg = rulebook.for_kind(cfg, kind)
    say = lambda m: console.print(f"[dim]room[/dim] {m}", highlight=False)  # noqa: E731
    try:
        inp = common.read(story, "input.json")
        if stage in ("plan", "all"):
            if not (brief or transcript):
                raise StageError("give --brief or --transcript")
            source = brief or " ".join(s["text"] for s in load_transcript(transcript))
            inp = room_run.room_input(story, source, "brief" if brief else "transcript", kind, telling,
                                      (ch or {}).get("audience") or None, length, templates=tids, template=template)
            out = room_run.plan_story(story, cfg, inp, say)
            for n, tk in enumerate(out["takes"]["takes"], 1):
                mark = " (recommended)" if n - 1 == out["takes"]["recommended"] else ""
                console.print(f"[bold]Take {n}{mark}: {tk['title']}[/bold]\n{tk['story']}\n", highlight=False)
        if stage in ("write", "all"):
            if not inp:
                raise StageError("plan the story first (--stage plan)")
            if take:
                room_takes.choose(story, take - 1)
            res = room_run.write_script(story, cfg, inp, None, say)
            console.print("\n" + common.lines_text(res["words"], beats=True), highlight=False)
            console.print(f"\nrounds: {json.dumps(res['summary']['rounds'])}\nscript: work/{story}/script.json", highlight=False)
    except (StageError, ValueError) as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def polish(
    story: str = typer.Option(..., "--story", help="Story id (work/<story>/script.json)."),
    bible: Path = typer.Option(..., "--bible", help="The story's bible.json."),
    model: Optional[str] = typer.Option(None, "--model", help="haiku | sonnet | opus | <model id> (default: model_script)."),
) -> None:
    """Rewrite every line's wording for natural spoken storytelling (same scenes, lines and pictures). Run after
    `reelgen hooks`; re-running starts again from the version before the first polish."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen.scriptgen import polish_flow
        if model:
            cfg = apply_model_override(cfg, resolve_model(model))
        out = polish_flow(story, bible, cfg)
        console.print(f"script: {out}  (readable: {out.with_name('script.md')})", highlight=False)
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


@app.command()
def hello(
    job: str = typer.Option(..., "--job", help="Job id (needs audio.wav, envelope.json, words.json, select.json)."),
    no_render: bool = typer.Option(False, "--no-render", help="Only build, check and snapshot; skip the MP4."),
) -> None:
    """M2: build the hand-written hello composition, check it, snapshot it and render it."""
    load_env()
    cfg = load_config()
    console = Console()
    try:
        from reelgen import render as rd

        if not Job.exists(job):
            raise StageError(f"job {job} not found; run `reelgen make` first")
        j = Job.load(job)
        for name in ("words.json", "envelope.json", "audio.wav", "select.json"):
            if not j.path(name).exists():
                raise StageError(f"work/{j.id}/{name} is missing; run `reelgen make` first")
        env = json.loads(j.path("envelope.json").read_text())
        dur = float(env.get("duration") or 0)
        if dur <= 0:
            n = len(env.get("values") or env.get("envelope") or [])
            dur = n / float(env.get("fps") or cfg["fps"])
        if dur <= 0:
            raise StageError("could not determine the audio duration from envelope.json")

        from reelgen.hello import build_hello  # lazy: written separately

        project = build_hello(j, cfg)
        console.print(f"composition → {rel(project)}")

        report = rd.check(cfg, project)
        errors, warnings = rd.findings(report)
        console.print(f"check: [bold]{len(errors)}[/bold] errors, [bold]{len(warnings)}[/bold] warnings")
        for f in errors:
            console.print(f"  [red]error[/red] {f['code']} {f.get('selector', '')} "
                          f"{('@' + format(f['time'], '.2f') + 's') if 'time' in f else ''}: {f['message']}",
                          highlight=False)
        for f in warnings[:10]:
            console.print(f"  [yellow]warn[/yellow] {f['code']} {f.get('selector', '')}: {f['message']}",
                          highlight=False)
        if len(warnings) > 10:
            console.print(f"  [dim]... {len(warnings) - 10} more warnings[/dim]")
        if errors:
            raise StageError(f"composition failed HyperFrames check ({len(errors)} errors) — see above")

        times = [0.3, dur * 0.25, dur * 0.5, dur * 0.75, max(dur - 0.5, 0.3)]
        for p in rd.snapshot(cfg, project, times, project / "qa"):
            console.print(f"snapshot {rel(p)}")

        if no_render:
            return
        res = rd.render(cfg, project, OUT / f"{j.id}_hello.mp4")
        m = rd.verify_output(res["path"], dur, cfg)
        t = Table(title="Render")
        t.add_column("check")
        t.add_column("value")
        t.add_row("resolution", f"{m['width']}x{m['height']}")
        t.add_row("fps", f"{m['fps']:g}")
        t.add_row("duration", f"{m['duration']:.2f}s (audio {dur:.2f}s)")
        t.add_row("codecs", f"{m['vcodec']} {m['pix_fmt']} / {m['acodec']}")
        t.add_row("size", f"{m['size_bytes'] / 1e6:.2f} MB")
        t.add_row("render time", f"{res['seconds']:.0f}s")
        console.print(t)
        console.print(f"output: [bold]{rel(res['path'])}[/bold]")
    except StageError as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=True)
        raise typer.Exit(1)


def _check_files(video, transcript) -> None:
    if video is None or transcript is None:
        raise StageError("both --video and --transcript are required")
    if not Path(video).exists():
        raise StageError(f"video not found: {video}")
    if not Path(transcript).exists():
        raise StageError(f"transcript not found: {transcript}")
    if Path(transcript).suffix.lower() not in (".srt", ".vtt", ".json"):
        raise StageError(f"unsupported transcript format: {Path(transcript).suffix} (use .srt, .vtt or .json)")


def _parse_start(start: str) -> float:
    try:
        return parse_time(start)
    except ValueError as e:
        raise StageError(str(e)) from e


def auto_job_id(stem: str, target: float, default_target: float = 30) -> str:
    """-auto for the default target, -auto<N>s otherwise, so long jobs never collide with the 30 s one."""
    return f"{stem}-auto" if target == default_target else f"{stem}-auto{int(target)}s"


MODEL_ALIASES = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
MODEL_KEYS = ("model_default", "model_compose", "model_plan", "model_qa", "model_bible")


def resolve_model(name: str) -> str:
    return MODEL_ALIASES.get(name.strip().lower(), name.strip())


def apply_model_override(cfg: dict, model: str) -> dict:
    """Copy of cfg with every model_* key pointing at one model (e.g. a cheap all-Haiku run)."""
    out = dict(cfg)
    for k in MODEL_KEYS:
        out[k] = model
    return out


def series_job_id(story: str, part: int, scenes: list[str] | None) -> str:
    return f"{story}-p{part}" + (f"-{'-'.join(scenes)}" if scenes else "")


def _prepare_series_job(job_id, from_stage, bible, console, story, part, scenes):
    if part is None:
        raise StageError("series mode needs --part <n> together with --story")
    scene_list = [x.strip() for x in scenes.split(",") if x.strip()] if scenes else None
    extra = {"story": story, "part": int(part), "scenes": scene_list}
    jid = job_id or series_job_id(story, int(part), scene_list)
    if Job.exists(jid):
        j = Job.load(jid)
        changed = False
        old = {k: j.extra.get(k) for k in extra}
        if old != extra:
            j.extra.update(extra)
            changed = True
        if bible is not None and rel(bible) != j.bible:
            j.bible, changed = rel(bible), True
        if changed:
            console.print(f"[yellow]note:[/yellow] job {j.id} parameters changed; redoing from select")
            from_stage = from_stage or "select"
        return j, from_stage
    return Job(id=jid, bible=rel(bible) if bible else None, extra=extra), from_stage


def _prepare_job(video, transcript, start, duration, auto, job_id, from_stage, bible, console,
                 *, story=None, part=None, scenes=None):
    if story:
        return _prepare_series_job(job_id, from_stage, bible, console, story, part, scenes)
    if part is not None or scenes:
        raise StageError("--part and --scenes need --story")
    if job_id and Job.exists(job_id):
        j = Job.load(job_id)
        changed = False
        if video is not None and rel(video) != j.video:
            _check_files(video, transcript or j.transcript_path)
            j.video, changed = rel(video), True
        if transcript is not None and rel(transcript) != j.transcript:
            _check_files(video or j.video_path, transcript)
            j.transcript, changed = rel(transcript), True
        if start is not None:
            s = _parse_start(start)
            if s != j.start or j.auto:
                j.start, j.auto, changed = s, False, True
        if duration is not None and duration != j.duration:
            j.duration, changed = duration, True
        if bible is not None and rel(bible) != j.bible:
            j.bible, changed = rel(bible), True
        if changed:
            console.print(f"[yellow]note:[/yellow] job {j.id} parameters changed; redoing from select")
            from_stage = from_stage or "select"
        return j, from_stage

    _check_files(video, transcript)
    if start is not None and auto:
        raise StageError("pass either --start or --auto, not both")
    if start is None and not auto:
        raise StageError("pass --start <time> (or --auto)")
    s = _parse_start(start) if start is not None else None
    dur = duration if duration is not None else 30.0
    stem = slug(Path(video).stem)
    if auto:
        default_id = auto_job_id(stem, dur, load_config().get("target_duration", 30))
    else:
        default_id = f"{stem}-{int(s)}s"
    jid = job_id or default_id
    new = Job(id=jid, video=rel(video), transcript=rel(transcript), start=s, duration=dur,
              auto=auto, bible=rel(bible) if bible else None)
    if Job.exists(jid):
        old = Job.load(jid)
        if (old.video, old.transcript, old.start, old.duration, old.auto) != \
                (new.video, new.transcript, new.start, new.duration, new.auto):
            console.print(f"[yellow]note:[/yellow] job {jid} already exists with different parameters; "
                          "overwriting and redoing from select")
            from_stage = from_stage or "select"
        new.extra = old.extra
    return new, from_stage


def _print_words(j: Job, console: Console, show_words: bool = False) -> None:
    p = j.path("words.json")
    if not p.exists():
        return
    data = json.loads(p.read_text())
    if show_words:
        wt = Table(title="Words")
        wt.add_column("#", justify="right")
        wt.add_column("start", justify="right")
        wt.add_column("end", justify="right")
        wt.add_column("word")
        for i, w in enumerate(data.get("words", []), 1):
            wt.add_row(str(i), f"{w['start']:.2f}", f"{w['end']:.2f}", str(w["w"]))
        console.print(wt)
    st = Table(title="Sentences")
    st.add_column("start", justify="right")
    st.add_column("end", justify="right")
    st.add_column("text")
    for s in data.get("sentences", []):
        st.add_row(f"{s['start']:.2f}", f"{s['end']:.2f}", s["text"])
    console.print(st)


def _print_bible(j: Job, console: Console) -> None:
    p = j.path("bible.json")
    if not p.exists():
        return
    data = json.loads(p.read_text())
    ct = Table(title="Characters")
    for col in ("id", "name", "role", "scale", "palette"):
        ct.add_column(col)
    for c in data.get("characters", []):
        pal = c.get("palette", {})
        sw = " ".join(f"[on {v}]  [/] {v}" for v in pal.values())
        ct.add_row(c["id"], c["name"], c["role"], f"{c['scale']:g}", sw)
    console.print(ct)
    stt = Table(title="Settings")
    for col in ("id", "name", "time_of_day"):
        stt.add_column(col)
    for s in data.get("settings", []):
        stt.add_row(s["id"], s["name"], s["time_of_day"])
    console.print(stt)
    prev = data.get("previews", {})
    keys = (["lineup"] if "lineup" in prev else []) + [k for k in prev if k != "lineup"]
    for k in keys:
        console.print(f"preview {k}: work/{j.id}/{prev[k]}", highlight=False)


def _print_plan(j: Job, console: Console) -> None:
    p = j.path("plan.json")
    if not p.exists():
        return
    data = json.loads(p.read_text())
    t = Table(title="Shots")
    for col in ("id", "time", "setting", "framing", "camera", "characters"):
        t.add_column(col)
    for s in data.get("shots", []):
        cam = s.get("camera") or {}
        ctype = str(cam.get("type", ""))
        if "from" in cam and "to" in cam:
            ctype += f" {cam['from']:g}→{cam['to']:g}" if isinstance(cam["from"], (int, float)) \
                and isinstance(cam["to"], (int, float)) else f" {cam['from']}→{cam['to']}"
        chars = ", ".join(str(c.get("id")) for c in s.get("characters", []))
        t.add_row(str(s.get("id")), f"{s.get('start', 0):.1f}–{s.get('end', 0):.1f}",
                  str(s.get("setting", "")), str(s.get("framing", "")), ctype, chars)
    console.print(t)


def _print_qa(j: Job, console: Console) -> None:
    p = j.path("qa/qa.json")
    if not p.exists():
        return
    qa = json.loads(p.read_text())
    rounds = qa.get("rounds", [])
    verdict = "[green]pass[/green]" if qa.get("pass") else "[yellow]not clean[/yellow]"
    console.print(f"QA: {len(rounds)} round(s), {verdict}")
    for i in qa.get("remaining", []):
        console.print(f"  remaining major: shot {i.get('shot')}: {i.get('problem')}", highlight=False)
    for r in rounds:
        extra = f", video {r['video']}" if r.get("video") else ""
        console.print(f"  round {r['round']}: sheet {r.get('sheet') or '-'}{extra}", highlight=False)


def _print_render(j: Job, console: Console) -> None:
    p = j.path("render.json")
    if p.exists():
        console.print(f"output: [bold]{json.loads(p.read_text())['output']}[/bold]", highlight=False)


library_app = typer.Typer(help="The shared library of cast, sets, props, looks, voices and sounds.")
app.add_typer(library_app, name="library")


@library_app.command("harvest")
def library_harvest() -> None:
    """Collect cast, sets, props, looks, voices and sounds from every job into library/."""
    from reelgen.studio.library import harvest

    console = Console()
    summary = harvest()
    table = Table("kind", "count")
    for k in summary.kinds:
        table.add_row(k.label, str(k.count))
    console.print(table)


camera_app = typer.Typer(help="The camera playbook (decision 0035): measure reels' camera moves, show the playbook.")
app.add_typer(camera_app, name="camera")


@camera_app.command("measure")
def camera_measure(
    study: Optional[str] = typer.Option(None, "--study", help="A reel-study reel id (reel-004), or 'all'."),
    look: Optional[str] = typer.Option(None, "--look", help="A look learnt from reel links (library/looks/<id>)."),
    force: bool = typer.Option(False, "--force", help="With --study all: measure reels that have a camera.json."),
) -> None:
    """Measure what the camera does in reference reels, locally (no paid AI): study reels write
    examples/reel-study/runs/<reel>/camera.json, a look's reels library/looks/<id>/camera.json."""
    from reelgen import look_source, styles

    console = Console()
    if not study and not look:
        console.print("Give --study <reel id | all> or --look <id>.")
        raise typer.Exit(2)
    if study:
        cam = look_source._game("camera")
        runs = cam.RUNS
        reels = ([p.name for p in sorted(runs.glob("*")) if p.is_dir() and cam.media.sources(p.name)
                  and (force or not (p / "camera.json").exists())] if study == "all" else [study])
        for r in reels:
            try:
                cam.write(r, log=lambda m: console.print(m, highlight=False))
            except Exception as exc:  # noqa: BLE001 - one bad reel must not stop the rest
                console.print(f"{r}: skipped ({type(exc).__name__}: {str(exc)[:200]})", highlight=False)
    if look:
        pooled = look_source.measure_camera(styles.LIB_LOOKS / look, lambda m: console.print(m, highlight=False))
        console.print(f"{look}: " + (f"{pooled['reels']} reel(s), {pooled['shots']} shots" if pooled else "no reels"))


@camera_app.command("playbook")
def camera_playbook_cmd(
    look: Optional[str] = typer.Option(None, "--look", help="A look id."),
    format_: Optional[str] = typer.Option(None, "--format", help="Kind of reel: story, list, explainer ..."),
    production: Optional[str] = typer.Option(None, "--production", help="animation, talking_head, mixed ..."),
) -> None:
    """Print the camera playbook the storyboard planner would get for a look and a kind of reel."""
    from reelgen import camera_playbook as cp

    kind = {k: v for k, v in (("format", format_), ("production", production)) if v} or None
    text = cp.prompt_text(cp.for_look(look), cp.for_kind(kind) if kind else None)
    Console().print(text or "Nothing measured for this look and kind.", highlight=False, markup=False)


template_app = typer.Typer(help="Templates (decision 0048): winning reels read into skeletons stories are written on.")
app.add_typer(template_app, name="template")


@template_app.command("add")
def template_add(
    urls: list[str] = typer.Argument(..., help="Instagram reel or YouTube Short links."),
    channel: list[str] = typer.Option([], "--channel", help="Channel id that writes on it (repeatable)."),
) -> None:
    """Download, transcribe and read each reel into a template."""
    from reelgen import templates
    load_env()
    cfg = load_config()
    console = Console()
    for u in urls:
        try:
            t = templates.add(u, list(channel), cfg, step=lambda m: console.print(f"[dim]template[/dim] {m}", highlight=False))
            console.print(f"[green]{t['id']}[/green] {t['name']} ({t['duration_s']} s, {t['told_by']}, hook {t['hook']['type']})", highlight=False)
        except (ValueError, RuntimeError, StageError) as e:
            console.print(f"[red]error:[/red] {u}: {e}", highlight=False)
            raise typer.Exit(1)


@template_app.command("list")
def template_list(channel: Optional[str] = typer.Option(None, "--channel")) -> None:
    """Show the templates."""
    from reelgen import templates
    table = Table()
    for c in ("id", "name", "account", "likes", "comments", "seconds", "told by", "hook", "ending", "ask"):
        table.add_column(c)
    for t in templates.list_templates(channel=channel):
        st = t.get("stats") or {}
        table.add_row(t["id"], t.get("name") or "", t.get("account") or "", str(st.get("likes")), str(st.get("comments")),
                      str(t.get("duration_s")), t.get("told_by") or "", (t.get("hook") or {}).get("type") or "",
                      (t.get("ending") or {}).get("type") or "", (t.get("ask") or {}).get("kind") or "")
    Console().print(table)


@template_app.command("show")
def template_show(tid: str = typer.Argument(...)) -> None:
    """Print a template's skeleton and every line it says."""
    from reelgen import templates
    try:
        print(templates.skeleton_text(templates.load(tid), words=True))
    except KeyError:
        Console().print(f"[red]error:[/red] no template {tid}")
        raise typer.Exit(1)


@template_app.command("reread")
def template_reread(tid: str = typer.Argument(...)) -> None:
    """Read the kept media again (after a prompt change)."""
    from reelgen import templates
    load_env()
    console = Console()
    try:
        t = templates.reread(tid, load_config(), step=lambda m: console.print(f"[dim]template[/dim] {m}", highlight=False))
    except (KeyError, RuntimeError, StageError) as e:
        console.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1)
    console.print(f"[green]{t['id']}[/green] {t['name']}")


@template_app.command("analyse")
def template_analyse(
    tid: str = typer.Argument(...),
    force: bool = typer.Option(False, "--force", help="Read again even where an analysis exists."),
    kinds: Optional[str] = typer.Option(None, "--kinds", help="Comma list: hook,script,cta,composition."),
) -> None:
    """Four analysts read the template, the skeleton is read again with their findings, the lessons join the pool."""
    from reelgen import templates
    load_env()
    console = Console()
    ks = [k.strip() for k in kinds.split(",") if k.strip()] if kinds else None
    try:
        t = templates.analyse(tid, load_config(), step=lambda m: console.print(f"[dim]analyse[/dim] {m}", highlight=False),
                              force=force, kinds=ks)
    except (KeyError, RuntimeError, StageError) as e:
        console.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1)
    console.print(f"[green]{t['id']}[/green] {t['name']}", highlight=False)


learnings_app = typer.Typer(help="The learnings pool: lessons from analysed reels, per genre (docs/analysts.md).")
app.add_typer(learnings_app, name="learnings")


@learnings_app.command("show")
def learnings_show(
    genre: str = typer.Option("horror", "--genre"),
    kind: Optional[str] = typer.Option(None, "--kind", help="hook | script | cta | composition"),
) -> None:
    """Print a genre's lessons, strongest first."""
    from reelgen import learnings
    print(learnings.show(genre, kind))


@learnings_app.command("edit")
def learnings_edit(
    genre: str = typer.Argument(...),
    lid: str = typer.Argument(..., help="The lesson id, e.g. hook-3."),
    text: Optional[str] = typer.Option(None, "--text"),
    how: Optional[str] = typer.Option(None, "--how"),
    pin: Optional[bool] = typer.Option(None, "--pin/--unpin"),
    retire: Optional[bool] = typer.Option(None, "--retire/--restore"),
    note: Optional[str] = typer.Option(None, "--note"),
) -> None:
    """Change a lesson: its words, pin it, retire it or write a note."""
    from reelgen import learnings
    status = None if retire is None else ("retired" if retire else "active")
    try:
        les = learnings.edit(genre, lid, text=text, how=how, pinned=pin, status=status, note=note)
    except (KeyError, ValueError) as e:
        Console().print(f"[red]error:[/red] {e}")
        raise typer.Exit(1)
    Console().print(f"[green]{les['id']}[/green] {les.get('text', '')}", highlight=False)


@app.command("readback")
def readback(story: str = typer.Argument(...), force: bool = typer.Option(False, "--force")) -> None:
    """The analysts read our own rendered reel (work/<story>-p1) the way they read a winner."""
    from reelgen import analysts
    load_env()
    console = Console()
    try:
        found = analysts.read_back(story, load_config(), step=lambda m: console.print(f"[dim]readback[/dim] {m}", highlight=False),
                                   force=force)
    except (FileNotFoundError, KeyError, RuntimeError, StageError) as e:
        console.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1)
    for k, a in found.items():
        console.print(f"[green]{k}[/green]: {a.get('summary', '')}", highlight=False)
    from reelgen.studio import readback
    try:
        res = readback.compare(story, load_config())
    except (FileNotFoundError, KeyError, RuntimeError, StageError) as e:
        console.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1)
    for k, g in res["grades"].items():
        console.print(f"[cyan]{k}[/cyan] vs template: {g.get('score'):g}/10 {g.get('verdict', '')}", highlight=False)


wave_app = typer.Typer(help="Waves: one topic breaking out now -> several stand-alone reels")
app.add_typer(wave_app, name="wave")


def _print_angles(wave: dict) -> None:
    console = Console()
    for a in wave.get("angles") or []:
        console.print(f"{a['n']}. [{a['kind']}] {a['title']} \u2014 {a['template']} \u00b7 {a['opening']} \u00b7 {a.get('role') or '-'}",
                      highlight=False, markup=False)
        console.print(f"     {a['premise']}", highlight=False, markup=False)
        console.print(f"     {a['opening_line']}", highlight=False, markup=False)


@wave_app.command("angles")
def wave_angles(
    channel: str = typer.Option(..., "--channel"),
    topic: str = typer.Option(..., "--topic"),
    proof: list[str] = typer.Option(..., "--proof", help="A proof reel link (repeatable)."),
) -> None:
    """Read the proof reels and plan stand-alone story angles for the topic."""
    from reelgen import waves
    from reelgen.llm import LLMError
    load_env()
    console = Console()
    try:
        wave = waves.new_wave(channel, topic, list(proof), log=lambda m: console.print(f"[dim]{m}[/dim]", highlight=False))
        wave = waves.plan_angles(wave)
    except (ValueError, RuntimeError, LLMError, KeyError) as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=False)
        raise typer.Exit(1)
    _print_angles(wave)
    console.print(f"wave: {waves.WAVES / (wave['id'] + '.json')}", highlight=False, markup=False)


@wave_app.command("start")
def wave_start(wid: str = typer.Argument(...)) -> None:
    """Create the wave's stories and start writing their scripts, all at once."""
    from reelgen import waves
    load_env()
    console = Console()
    try:
        task = waves.start(wid)
        wave = waves.load(wid)
    except (ValueError, KeyError) as e:
        console.print(f"[red]error:[/red] {e}", highlight=False, markup=False)
        raise typer.Exit(1)
    for a in wave["angles"]:
        console.print(f"{a['n']}. {a['title']}  {a.get('story_id')}", highlight=False, markup=False)
    console.print(f"task: {task.id}", highlight=False, markup=False)


@wave_app.command("status")
def wave_status(wid: str = typer.Argument(...)) -> None:
    """Where each of the wave's stories is."""
    from reelgen import waves
    console = Console()
    try:
        rows = waves.status_rows(waves.load(wid))
    except KeyError:
        console.print(f"[red]error:[/red] no wave {wid}", highlight=False, markup=False)
        raise typer.Exit(1)
    for r in rows:
        cur = f"{r['current'][0]}: {r['current'][1]}" if r["current"] else "-"
        console.print(f"{r['n']}. {r['title']}  {r['story_id']}  {r['status']}  ({cur})  {r['times']}",
                      highlight=False, markup=False)


@wave_app.command("show")
def wave_show(wid: str = typer.Argument(...)) -> None:
    """Print a stored wave's angles."""
    from reelgen import waves
    try:
        wave = waves.load(wid)
    except KeyError:
        Console().print(f"[red]error:[/red] no wave {wid}")
        raise typer.Exit(1)
    _print_angles(wave)


@app.command("sound-profile")
def sound_profile_cmd(
    look: Optional[str] = typer.Option(None, help="A look learnt from reels: measure its reels' sound (once) and show it"),
    fmt: Optional[str] = typer.Option(None, "--format", help="A kind of reel: the reel study's best reels of this format"),
    production: Optional[str] = typer.Option(None, help="With --format: prefer reels of this production"),
    language: Optional[str] = typer.Option(None, help="With --format: prefer reels in this language"),
    again: bool = typer.Option(False, "--again", help="With --look: measure the reels again"),
) -> None:
    """The sound the Sound step matches (decision 0036): measured from a look's reels or the reel study's best reels.
    Study reels are measured with `python examples/reel-study/game/sound_design.py all`."""
    from reelgen import sound_match, sound_profile, styles

    console = Console()
    if look:
        if again:
            (styles.LIB_LOOKS / look / sound_profile.PROFILE_FILE).unlink(missing_ok=True)
        prof = sound_profile.ensure_look(look, lambda s: console.print(f"[dim]{s}[/dim]"))
    elif fmt:
        prof = sound_profile.kind_profile({"format": fmt, "production": production, "language": language})
    else:
        raise typer.BadParameter("give --look <id> or --format <format>")
    if not prof:
        console.print("[yellow]No reference reels with a measured sound: the Sound step works as before.[/yellow]")
        raise typer.Exit(1)
    table = Table("", "")
    for row in sound_match.describe(prof):
        table.add_row(row["label"], row["value"])
    for t in prof.get("tracks") or []:
        table.add_row("On Instagram, add", t["title"] + (f" by {t['artist']}" if t.get("artist") else ""))
    console.print(table)
    for n in prof.get("notes") or []:
        console.print(f"[dim]{n}[/dim]")


@app.command()
def studio(web_port: int = 4100, api_port: int = 4101) -> None:
    """Run ReelGen studio: the FastAPI backend and the web UI."""
    import signal
    import subprocess
    import sys

    from reelgen.config import ROOT
    from reelgen.studio.library import harvest

    console = Console()
    web = ROOT / "studio"
    if not (web / "node_modules").exists():
        subprocess.run(["pnpm", "install"], cwd=web, check=True)
    if not (ROOT / "library" / "index.json").exists():
        console.print("harvesting the library first...")
        harvest()
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "reelgen.studio.server:app", "--port", str(api_port),
         "--reload", "--reload-dir", "reelgen"], cwd=ROOT)
    ui = subprocess.Popen(
        ["pnpm", "dev", "--port", str(web_port)], cwd=web,
        env={**os.environ, "REELGEN_API": f"http://127.0.0.1:{api_port}"})
    console.print(f"Studio: http://localhost:{web_port}")
    procs = (api, ui)

    def _stop(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


@app.command()
def rig(
    ids: Optional[list[str]] = typer.Argument(None, help="Library character ids (folders in library/cast)."),
    all_: bool = typer.Option(False, "--all", help="Every character in library/cast."),
    force: bool = typer.Option(False, "--force", help="Redo characters this command rigged before."),
) -> None:
    """Rig library characters for the rubber-hose runtime by measuring their drawing (no LLM calls).

    Writes library/cast/<id>/hose.json (only when the rig passes its checks), rig_sheet.png and rig_report.json.
    A hand-made hose.json is never overwritten."""
    from reelgen import rig_convert
    from reelgen.config import ROOT as root

    console = Console()
    cast = root / "library/cast"
    names = sorted(d.name for d in cast.iterdir() if d.is_dir()) if all_ else list(ids or [])
    if not names:
        console.print("Give character ids or --all.")
        raise typer.Exit(2)
    reports = rig_convert.rig_library(names, load_config(), force=force, log=lambda m: console.print(m, highlight=False))
    done = sum(1 for r in reports.values() if r.get("ok") and not r.get("skipped"))
    console.print(f"{done} of {len(reports)} rigged; see library/cast/<id>/rig_report.json for the reasons.")


@app.command("line-check")
def line_check_cmd(story: str = typer.Argument(..., help="Studio story id; every made part is checked.")) -> None:
    """Does each spoken line's picture show what the line says? One still per line, a vision model judges it."""
    from reelgen import line_check
    from reelgen.job import WORK
    load_env()
    console = Console()
    cfg = load_config()
    parts = sorted(WORK.glob(f"{story}-p[0-9]*"))
    parts = [p for p in parts if p.is_dir()]
    if not parts:
        console.print(f"[red]There is no part folder for {story!r}[/red]")
        raise typer.Exit(1)
    for jd in parts:
        if not (jd / f"{jd.name}.mp4").is_file():
            console.print(f"[yellow]{jd.name}: no rendered video, skipped[/yellow]")
            continue
        try:
            res = line_check.check(jd, cfg, step=lambda m: console.print(f"[dim]{m}[/dim]", highlight=False))
        except (FileNotFoundError, StageError) as e:
            console.print(f"[red]{jd.name}: {e}[/red]")
            continue
        console.print(f"[bold]{jd.name}[/bold]")
        for r in res["lines"]:
            row = f"{r['t']:6.2f}s  {r['verdict']:<6}  {r['beat'] or '-':<7}  {r['text'][:60]}"
            if r["verdict"] != "yes":
                row += f"  -> {r['missing']}"
            console.print(row, highlight=False, markup=False)
        s = res["summary"]
        console.print(f"yes {s['yes']}, partly {s['partly']}, no {s['no']} (key lines: {s['key_no']})", highlight=False)


judge_app = typer.Typer(help="The blind judge (decision 0056): is a script's writing like the hits of its kind? docs/judge.md")
app.add_typer(judge_app, name="judge")


def _judge(f):
    """Run one judge command; what the person can fix is printed plainly. Calls use the Claude subscription only."""
    from reelgen.judge.store import JudgeError
    load_env()
    try:
        return f()
    except (JudgeError, StageError, KeyError) as e:
        Console().print(f"error: {e}", style="red", markup=False, highlight=False)
        raise typer.Exit(1)


def _judge_report(m: str, r: dict) -> None:
    rng = r.get("range") or ("?", "?")
    print(f"{m}: {r['clips']} clips ({r['hits']} hits, {r['flops']} flops)")
    print(f"  held back, unrecognised: {r['unrecognised']} (90% range {rng[0]}-{rng[1]}, {r['unrecognised_n']} clips); "
          f"all held back {r['holdout']}; the other half {r['check']}; 0.5 is a coin")
    print(f"  by creator: {r['by_creator']}")
    print(f"  dumb guesses on the same clips: {r['baselines']} (best {r['best_baseline']}; chance that it does as well as "
          f"the judge: {r.get('no_better_than_baseline')})")
    if r.get("top"):
        print(f"  top tier against other hits: {r['top']['auc']} ({r['top']['n']} clips): it is not a view forecast")


@judge_app.command("new")
def judge_new(
    jid: str = typer.Argument(..., help="The judge's id, e.g. hinglish-horror."),
    channel: str = typer.Option("", "--channel", help="Take language, genre and creators from this channel."),
    told: str = typer.Option(..., "--told", help="dialogue | narration | mixed"),
    language: str = typer.Option("", "--language"), genre: str = typer.Option("", "--genre"),
    creator: list[str] = typer.Option([], "--creator", help="A YouTube channel that makes this kind of reel (repeatable)."),
    what: str = typer.Option("", "--what", help="What the clips are, in the judge's question."),
) -> None:
    """A judge for one kind of reel."""
    def go():
        from reelgen.judge import clips, store
        more = {"what": what} if what else {}
        if channel:
            d = clips.new_from_channel(channel, jid, told, creators=list(creator) or None, **more)
        else:
            if store.read(store.shared(jid) / "judge.json"):
                raise store.JudgeError(f"there is already a judge {jid!r}")
            d = store.save({"id": jid, "name": jid, "language": language, "genre": genre or "other", "told": told,
                            "creators": [{"handle": c} for c in creator], **clips.relative(), **more})
        print(f"{d['id']}: {d['language']} {d['genre']} {d['told']}, {len(d['creators'])} creators: "
              + ", ".join(c["handle"] for c in d["creators"]))
    _judge(go)


@judge_app.command("build")
def judge_build(jid: str = typer.Argument(...)) -> None:
    """Read each creator's hits AND flops (public lists and captions, no login)."""
    def go():
        from reelgen.judge import clips
        print(clips.build(jid))
        print(f"Now read every clip (reelgen judge clips {jid}) and take out what doesn't belong (reelgen judge remove).")
    _judge(go)


@judge_app.command("clips")
def judge_clips(jid: str = typer.Argument(...), words: int = typer.Option(40, "--words")) -> None:
    """Show every clip, for reading by hand."""
    def go():
        from reelgen.judge import store
        for c in store.items(jid):
            print(f"{'HIT ' if c['label'] else 'flop'} {c['id']} {c['ch']} {c['views']:,} (usual {c.get('usual') or '?'}) "
                  f"{c['title'][:70]}\n     {' '.join(c['text'].split()[:words])}")
    _judge(go)


@judge_app.command("remove")
def judge_remove(jid: str = typer.Argument(...), ids: list[str] = typer.Argument(...)) -> None:
    """Take clips out by hand, before the judge is tested."""
    def go():
        from reelgen.judge import clips
        print(f"{clips.remove(jid, ids)} clips left")
    _judge(go)


@judge_app.command("fetch")
def judge_fetch(jid: str = typer.Argument(...)) -> None:
    """Read the clips' words again on this machine."""
    def go():
        from reelgen.judge import clips
        if clips.fetch(jid):
            raise typer.Exit(1)
    _judge(go)


@judge_app.command("practice")
def judge_practice(jid: str = typer.Argument(...), question: str = typer.Option("", "--question"),
                   what: str = typer.Option("", "--what")) -> None:
    """Try a question on the practice half only, before the test. Every try is counted."""
    def go():
        from reelgen.judge import engine
        t = engine.practice(jid, engine.llm_ask(load_config()), question or None, what or None)
        print(f"practice half, try {t['tries']}: {t['auc']:.3f} {t['range']} on {t['clips']} clips (0.5 is a coin)")
    _judge(go)


@judge_app.command("ask-as")
def judge_ask_as(jid: str = typer.Argument(...), question: str = typer.Option("", "--question"),
                 what: str = typer.Option("", "--what")) -> None:
    """Change what the judge is asked, before its test."""
    def go():
        from reelgen.judge import engine
        engine.ask_as(jid, question or None, what or None)
    _judge(go)


@judge_app.command("calibrate")
def judge_calibrate(jid: str = typer.Argument(...)) -> None:
    """The test, once, on the clips whose views are known."""
    def go():
        from reelgen.judge import core, engine, store
        cal = engine.calibrate(jid, engine.llm_ask(load_config()))
        spec = store.load(jid)
        for m, x in cal["models"].items():
            _judge_report(m, x["report"])
            ok, why = core.trust(x["report"], float(spec["trust_auc"]))
            print("  may vote" if ok else "  NO VOTE, advice only: " + "; ".join(why))
    _judge(go)


def _judge_votes(b: dict) -> str:
    return "; ".join(f"{m} " + ("may vote" if v else "advice only (" + "; ".join(b["why_not"][m]) + ")") for m, v in b["vote"].items())


@judge_app.command("bar")
def judge_bar(jid: str = typer.Argument(...)) -> None:
    """Fix the bar, before any script is scored. It never moves."""
    def go():
        from reelgen.judge import engine
        b = engine.make_bar(jid)
        print(f"bar {b['lines']}; real clips over it: {b['passing']}; {_judge_votes(b)}")
    _judge(go)


@judge_app.command("add")
def judge_add(jid: str = typer.Argument(...), name: str = typer.Argument(...),
              file: Path = typer.Argument(..., help="One spoken line per line."),
              control: bool = typer.Option(False, "--control", help="The script the creator loves."),
              anti: bool = typer.Option(False, "--anti", help="The script the creator hates.")) -> None:
    """Give the judge a script."""
    def go():
        from reelgen.judge import engine, store
        if not file.is_file():
            raise store.JudgeError(f"no such file: {file}")
        engine.add_script(jid, name, file.read_text(encoding="utf-8"))
        if control or anti:
            engine.set_control(jid, name, "control" if control else "anti_control")
    _judge(go)


def _judge_result(res: dict) -> None:
    print(f"{res['run']}: {res['model']}, line {res['line']}" + ("" if res["votes"] else " (advice only)"))
    for r in res["rows"]:
        print(f"  {r['mean']:5.1f} +/-{r['se']}  {r['verdict']:6} {r['name']} ({r['kind']}) {r['hits']} ranks {r['ranks']} "
              f"drops {r['drops']}/{r['n']} send {r['send']}/{r['n']}" + (f" | {', '.join(r['why'])}" if r["why"] else ""))
    for n in res["notes"]:
        print("  note:", n)
    print("  A pass means the words read like real hits to this judge. It is not a view forecast; a few points are noise.")


@judge_app.command("score")
def judge_score(jid: str = typer.Argument(...), names: list[str] = typer.Argument(...),
                stage: str = typer.Option("screen", "--stage", help="screen | confirm | second"),
                seed: Optional[int] = typer.Option(None), juries: Optional[int] = typer.Option(None)) -> None:
    """Fresh juries judge scripts, each hidden among nine real clips."""
    def go():
        from reelgen.judge import engine
        run = engine.score(jid, list(names), engine.llm_ask(load_config()), stage, seed, juries)
        _judge_result(engine.result(jid, run))
    _judge(go)


@judge_app.command("resume")
def judge_resume(jid: str = typer.Argument(...), run: str = typer.Argument(...)) -> None:
    """Ask the juries a stopped run is missing."""
    def go():
        from reelgen.judge import engine
        _judge_result(engine.result(jid, engine.resume(jid, run, engine.llm_ask(load_config()))))
    _judge(go)


@judge_app.command("show")
def judge_show(jid: str = typer.Argument(""), run: str = typer.Option("", "--run")) -> None:
    """What a judge can do, and every run so far."""
    def go():
        from reelgen.judge import engine, store
        if not jid:
            for i in store.ids():
                d = store.load(i)
                print(f"{i}: {d['language']} {d['genre']} {d['told']}, {len(store.clips(i))} clips")
            return
        if run:
            p = store.local(jid) / "runs" / f"{store.check_name(run)}.json"
            data = store.read(p)
            if not data:
                raise store.JudgeError(f"there is no run {run!r}")
            return _judge_result(engine.result(jid, data))
        for m, x in engine.calibration(jid)["models"].items():
            _judge_report(m, x["report"])
        b = engine.bar(jid)
        print(f"bar {b['lines']} since {b['at']}; {_judge_votes(b)}")
        for p in store.run_files(jid):
            r = store.read(p)
            if not r.get("done"):
                print(f"{r['run']}: not finished")
                continue
            res = engine.result(jid, r)
            print(f"{r['run']}: " + ", ".join(f"{x['name']} {x['mean']} {x['verdict']}" for x in res["rows"]))
    _judge(go)


@judge_app.command("rate")
def judge_rate(jid: str = typer.Argument(...), name: str = typer.Argument(...), rating: str = typer.Argument(..., help="keep | meh | bad")) -> None:
    """The creator's own verdict on a script: it tests the judge, it never trains it."""
    def go():
        from reelgen.judge import engine
        engine.rate(jid, name, rating)
    _judge(go)


@judge_app.command("verdicts")
def judge_verdicts(jid: str = typer.Argument(...)) -> None:
    """Does the judge agree with the creator?"""
    def go():
        from reelgen.judge import engine
        v = engine.verdicts(jid)
        for r in v["rows"]:
            print(f"  {r['mean']:5.1f} {'pass' if r['mean'] >= v['line'] else 'fail'}  creator: {r['rating']:4} {r['name']} ({r['juries']} juries)")
        print(f"right on {v['right']} of {v['of']}")
    _judge(go)


@judge_app.command("words")
def judge_words(judged: Path = typer.Argument(...), voiced: Path = typer.Argument(...)) -> None:
    """Are the words you are about to voice (or the words heard) the words that were judged?"""
    def go():
        from reelgen.judge import core, store
        for f in (judged, voiced):
            if not f.is_file():
                raise store.JudgeError(f"no such file: {f}")
        why = core.same_words(judged.read_text(encoding="utf-8"), voiced.read_text(encoding="utf-8"))
        if why:
            raise store.JudgeError(f"different at {why}: judge the changed words again")
        print("the same words")
    _judge(go)


@judge_app.command("import-kit")
def judge_import(folder: Path = typer.Argument(...), jid: str = typer.Argument(...), language: str = typer.Option(...),
                 genre: str = typer.Option(...), told: str = typer.Option(...)) -> None:
    """Bring in a judge made with the standalone blind-judge kit."""
    def go():
        from reelgen.judge import clips
        print(clips.import_kit(folder, jid, language, genre, told))
    _judge(go)


if __name__ == "__main__":
    app()
