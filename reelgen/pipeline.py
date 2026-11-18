"""Stage runner with caching and downstream invalidation."""
from __future__ import annotations

import importlib
import re
import time
import traceback
from datetime import datetime

from reelgen.job import STAGES, Job, StageError

STAGE_MODULES = {
    "select": "reelgen.stages.s1_select",
    "audio": "reelgen.stages.s2_audio",
    "words": "reelgen.stages.s3_words",
    "bible": "reelgen.stages.s4_bible",
    "plan": "reelgen.stages.s5_plan",
    "compose": "reelgen.stages.s6_compose",
    "qa": "reelgen.stages.s7_qa",
    "render": "reelgen.stages.s8_render",
}  # the runner skips stages that aren't built
SERIES_STAGE_MODULES = {
    **STAGE_MODULES,
    "select": "reelgen.stages.series_part",
    "audio": "reelgen.stages.series_audio",
    "words": "reelgen.stages.series_words",   # no-op: the audio stage writes words.json
}
MILESTONE: dict[str, str] = {}


def stage_module(job: Job, name: str):
    """The module that runs stage `name` for this job: series jobs (job.extra["story"]) use the script-mode
    stages, every other job the normal ones. Imported lazily so a missing module only fails the stage that
    needs it."""
    table = SERIES_STAGE_MODULES if job.extra.get("story") else STAGE_MODULES
    try:
        return importlib.import_module(table[name])
    except ModuleNotFoundError as e:
        if e.name and table[name].startswith(e.name):
            raise StageError(f"stage {name}: module {table[name]} is not installed yet") from e
        raise


def friendly(exc: BaseException, stage: str) -> str:
    """Message for a failed stage: known errors get a plain-language fix, StageErrors keep their text,
    anything else is `<Type>: <message>`."""
    msg = str(exc)
    low = msg.lower()
    if "anthropic_api_key was rejected" in low or ("anthropic" in low and "401" in low):
        return "Anthropic rejected the API key; check ANTHROPIC_API_KEY in .env"
    if "rate limited by the anthropic" in low or "anthropic api error 429" in low:
        return "Anthropic rate limit hit; wait a minute and resume"
    if "overloaded" in low or "anthropic api error 529" in low or "anthropic api error 503" in low:
        return "the Anthropic API is overloaded; try again in a few minutes"
    if "elevenlabs" in low and re.search(r"http 40[13]", low):
        return "ElevenLabs rejected the API key (HTTP 401); check ELEVENLABS_API_KEY in .env, or set words_engine: whisper"
    if "elevenlabs" in low and "http 429" in low:
        return "ElevenLabs rate/quota limit hit (HTTP 429); wait, or check your plan's credits"
    if isinstance(exc, FileNotFoundError) and ("ffmpeg" in low or "ffprobe" in low):
        return "ffmpeg/ffprobe not found on PATH; install with: brew install ffmpeg"
    if isinstance(exc, StageError):
        return msg
    return f"{type(exc).__name__}: {msg}"


def log_error(job: Job, stage: str, exc: BaseException) -> None:
    job.dir.mkdir(parents=True, exist_ok=True)
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    with job.path("error.log").open("a") as f:
        f.write(f"=== {datetime.now().isoformat(timespec='seconds')} stage {stage} ===\n{tb}\n")


def plan_run(job: Job, from_stage: str | None = None, modules: dict | None = None) -> list[str]:
    """Stages run_pipeline would execute: forced (>= from_stage) or missing outputs,
    plus everything after the first one that runs."""
    implemented = modules.keys() if modules is not None else STAGE_MODULES.keys()
    from_idx = STAGES.index(from_stage) if from_stage in STAGES else None
    out: list[str] = []
    for idx, name in enumerate(STAGES):
        if name not in implemented:
            continue
        mod = modules[name] if modules is not None else stage_module(job, name)
        if out or (from_idx is not None and idx >= from_idx) or not all(job.path(o).exists() for o in mod.OUTPUTS):
            out.append(name)
    return out


class StageInterrupted(KeyboardInterrupt):
    """Ctrl-C during a stage."""

    def __init__(self, stage: str, job_id: str):
        self.stage, self.job_id = stage, job_id
        super().__init__(stage)


class StageFailure(StageError):
    """A stage failed; carries the stage name and the resume hint."""

    def __init__(self, stage: str, message: str, job_id: str):
        self.stage, self.job_id = stage, job_id
        self.hint = f"re-run with: reelgen make --job {job_id} --from-stage {stage}"
        super().__init__(f"stage {stage} failed: {message}\n{self.hint}")


def run_pipeline(job: Job, cfg: dict, from_stage: str | None = None, console=None,
                 modules: dict | None = None) -> list[tuple[str, str, float]]:
    def say(msg: str) -> None:
        if console is not None:
            console.print(msg)

    implemented = modules.keys() if modules is not None else STAGE_MODULES.keys()
    if from_stage is not None:
        if from_stage not in STAGES:
            raise StageError(f"unknown stage {from_stage!r}; valid stages: {', '.join(STAGES)}")
        if from_stage not in implemented:
            raise StageError(
                f"stage {from_stage} isn't built yet (comes in {MILESTONE.get(from_stage, 'a later milestone')})"
            )
    from_idx = STAGES.index(from_stage) if from_stage else None

    results: list[tuple[str, str, float]] = []
    ran_any = False
    for idx, name in enumerate(STAGES):
        if name not in implemented:
            continue
        mod = modules[name] if modules is not None else stage_module(job, name)
        forced = ran_any or (from_idx is not None and idx >= from_idx)
        if forced:
            for out in mod.OUTPUTS:
                p = job.path(out)
                if p.exists():
                    p.unlink()
        elif all(job.path(o).exists() for o in mod.OUTPUTS):
            say(f"[dim]· {name}  cached[/dim]")
            results.append((name, "skipped", 0.0))
            continue

        say(f"[bold]▶ {name}…[/bold]")
        t0 = time.monotonic()
        try:
            mod.run(job, cfg)
            missing = [o for o in mod.OUTPUTS if not job.path(o).exists()]
            if missing:
                raise StageError(f"stage {name} finished but didn't write {missing}")
        except KeyboardInterrupt as e:
            raise StageInterrupted(name, job.id) from e
        except Exception as e:
            log_error(job, name, e)
            fe = StageFailure(name, friendly(e, name), job.id)
            raise fe from e
        dt = time.monotonic() - t0
        say(f"[green]✓ {name}[/green]  {dt:.1f}s")
        results.append((name, "ran", dt))
        ran_any = True
    return results
