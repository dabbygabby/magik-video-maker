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
) -> None:
    """Make a reel from a video + transcript."""
    load_env()
    cfg = load_config()
    console = Console()
    t_start = time.time()
    try:
        j, from_stage = _prepare_job(video, transcript, start, duration, auto, job, from_stage, bible, console)
        if from_stage is not None and from_stage not in STAGES:
            raise StageError(f"unknown stage {from_stage!r}; valid stages: {', '.join(STAGES)}")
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


def _first_line(e: StageFailure) -> str:
    return str(e).split("\n", 1)[0].split(": ", 1)[1] if ": " in str(e).split("\n", 1)[0] else str(e)


def preflight(job: Job, cfg: dict, stages: list[str]) -> list[str]:
    """Problems (each with its fix) that would make a stage in `stages` fail; checked before anything runs."""
    run = set(stages)
    out: list[str] = []
    needs_llm = (("select" in run and job.auto) or bool(run & {"words", "plan", "compose", "qa"})
                 or ("bible" in run and not job.bible))
    if needs_llm and not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        out.append("ANTHROPIC_API_KEY is not set; add ANTHROPIC_API_KEY=... to .env")
    if "words" in run and cfg.get("words_engine") == "elevenlabs" and not os.environ.get("ELEVENLABS_API_KEY", "").strip():
        out.append("ELEVENLABS_API_KEY is not set; add ELEVENLABS_API_KEY=... to .env, or set words_engine: whisper in config.yaml")
    for tool in ("ffmpeg", "ffprobe"):
        if run & {"select", "audio", "render"} and shutil.which(tool) is None:
            out.append(f"{tool} not found on PATH; install with: brew install ffmpeg")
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


def _summary_panel(j: Job, results, wall: float, since: float) -> Panel:
    t = Table.grid(padding=(0, 2))
    t.add_column(style="bold")
    t.add_column()
    t.add_row("job", j.id)
    sel = json.loads(j.path("select.json").read_text()) if j.path("select.json").exists() else {}
    if sel:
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


def _prepare_job(video, transcript, start, duration, auto, job_id, from_stage, bible, console):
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
    default_id = f"{stem}-auto" if auto else f"{stem}-{int(s)}s"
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


if __name__ == "__main__":
    app()
