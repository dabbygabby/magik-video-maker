"""Worker process for studio tasks: `python -m reelgen.studio.worker <task_id>`."""
from __future__ import annotations

import sys
import traceback
from datetime import datetime
from pathlib import Path

from reelgen import waves
from reelgen.config import load_config, load_env
from reelgen.job import StageError
from reelgen.scoreboard import jobs as scoreboard_jobs
from reelgen.studio import (
    drawing, look_recreate, look_trace, library, looks, make_run, proposals, readback, story_audio, story_design, story_steps,
    story_variants, tasks)


def _human(exc: Exception) -> str:
    return str(exc) if isinstance(exc, StageError) else f"{type(exc).__name__}: {exc}"


def run_weekly_plan(task: dict, cfg: dict, step) -> dict:
    from reelgen import weekly_plan
    step("Reading the study, sources and viewers' stories, then asking Claude")
    p = task["params"]
    plan = weekly_plan.make_plan(p["channel"], p.get("week"))
    return {"kind": "plan", "id": p["channel"], "week": plan["week"]}


def run_weekly_plan_replace(task: dict, cfg: dict, step) -> dict:
    from reelgen import weekly_plan
    step("Asking Claude for a new idea")
    p = task["params"]
    weekly_plan.replace(p["channel"], p["week"], int(p["n"]))
    return {"kind": "plan", "id": p["channel"], "week": p["week"]}


def run_templates_add(task: dict, cfg: dict, step) -> dict:
    from reelgen import templates
    p = task["params"]
    added = []
    for n, url in enumerate(p["links"], 1):
        step(f"Reading reel {n} of {len(p['links'])}")
        try:
            t = templates.add(url, p["channels"], cfg, step=step)
            added.append({"url": url, "id": t["id"], "name": t.get("name"), "ok": True, "error": None})
        except Exception as exc:  # one failed link doesn't stop the rest
            added.append({"url": url, "id": None, "name": None, "ok": False, "error": str(exc)[:300]})
    return {"kind": "templates", "added": added}


def run_template_reread(task: dict, cfg: dict, step) -> dict:
    from reelgen import templates
    tid = task["params"]["id"]
    step("Reading the reel again")
    templates.reread(tid, cfg, step=step)
    return {"kind": "template", "id": tid}


def main(task_id: str) -> None:
    """Run one task to completion, recording status, step, result or a one-line error in task.json."""
    load_env()
    raw = tasks.read_raw(task_id)
    tasks.update(task_id, status="running", step="Starting")

    def step(text: str) -> None:
        tasks.update(task_id, step=text)

    try:
        cfg = load_config()
        actions = {"draw_character": drawing.draw_character, "redraw_character": drawing.redraw_character,
                   "design_voice": story_audio.design_voice, "make_look": looks.make_look,
                   "recreate_look": look_recreate.recreate_look, "trace_look": look_trace.trace_look,
                   "rules_proposals": proposals.run_refresh, "rules_trial": proposals.run_trial,
                   "story_variant": story_variants.run_variant_task, "story_render": story_variants.run_render_task,
                   "character_test": story_design.run_character_test, "story_make": make_run.run_task,
                   "story_cast_early": make_run.run_cast_task, "story_prepare": make_run.run_prep_task,
                   "templates_add": run_templates_add, "template_reread": run_template_reread,
                   "story_readback": readback.run_readback, "wave_drive": waves.run_drive, "wave_new": waves.run_new, "wave_make": waves.run_make, "weekly_plan": run_weekly_plan, "weekly_plan_replace": run_weekly_plan_replace,
                   "scoreboard_read": scoreboard_jobs.run_read_task, "scoreboard_youtube": scoreboard_jobs.run_youtube_task, "scoreboard_template": scoreboard_jobs.run_template_task,
                   **{name: story_steps.run_story_step for name in story_steps.ACTIONS}}
        if raw["action"] not in actions:
            raise ValueError(f"unknown action {raw['action']!r}")
        result = actions[raw["action"]](raw, cfg, step)
        tasks.update(task_id, status="done", step="Done", result=result,
                     finished_at=datetime.now().isoformat(timespec="seconds"))
    except Exception as exc:  # noqa: BLE001 - every failure must land in task.json
        print(traceback.format_exc(), file=sys.stderr, flush=True)
        tasks.update(task_id, status="failed", error=_human(exc),
                     finished_at=datetime.now().isoformat(timespec="seconds"))


if __name__ == "__main__":
    import os

    if os.environ.get("REELGEN_LIBRARY"):
        library.LIB = Path(os.environ["REELGEN_LIBRARY"])
    main(sys.argv[1])
