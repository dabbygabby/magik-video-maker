"""Read our own made reel back (docs/analysts.md, the last step of the loop): the four analysts read the rendered file,
then each is asked to grade it against the template's analysis, so the Waves page can show how close we came."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


def _paths(story: str) -> tuple[Path, Path]:
    from reelgen.job import WORK
    return WORK / story, WORK / f"{story}-p1"


def _read_json(p: Path) -> dict[str, Any]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def compare(story: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Grade each analysis of our reel (`<job>/analysis/`) against the template's; writes readback.json."""
    from reelgen import analysts, learnings, templates
    from reelgen.room import analyst_room, common, writer
    sdir, jd = _paths(story)
    script = _read_json(sdir / "script.json")
    tid = (script.get("room") or {}).get("template") or ""
    ours = analysts.load(jd / "analysis")
    theirs = analyst_room.analyses_of(tid, {**cfg, "analysts_on": True}) if tid else {}
    try:
        t = templates.load(tid) if tid else {}
    except KeyError:
        t = {}
    inp = _read_json(sdir / "story.json")
    channel = inp.get("channel") or None
    genre = (inp.get("kind") or {}).get("genre") or t.get("genre") or ""
    if not genre and channel:
        try:
            from reelgen import channels
            genre = channels.get_channel(channel).get("genre") or ""
        except KeyError:
            genre = ""
    story_t = analyst_room.story_text(story, tid)
    length_t = writer.template_length_text(cfg, inp.get("length_s"), t)
    ldir = jd / "analysis" / "llm"
    ldir.mkdir(parents=True, exist_ok=True)
    grades: dict[str, Any] = {}
    for kind in ours:
        try:
            grade_learn = learnings.for_grader(genre, kind, channel, cfg) if genre else ""
        except Exception:  # noqa: BLE001
            grade_learn = ""
        g = analysts.grade(kind, "OUR MADE REEL, as the analyst read it:\n\n" + analysts.writer_text({kind: ours[kind]}),
                           theirs, grade_learn, story_t, length_t, cfg, ldir)
        if g:
            grades[kind] = g
    out = {"template": tid, "grades": grades, "made_at": datetime.now().isoformat(timespec="seconds")}
    (jd / "analysis").mkdir(parents=True, exist_ok=True)
    (jd / "analysis" / "readback.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def run_readback(task_raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """The worker action for "story_readback"."""
    from reelgen import analysts
    story = task_raw["params"]["story"]
    step("The analysts are watching our reel")
    analysts.read_back(story, cfg, step)
    step("Grading it against the template")
    res = compare(story, cfg)
    return {"story": story, "scores": {k: g.get("score") for k, g in res["grades"].items()}}
