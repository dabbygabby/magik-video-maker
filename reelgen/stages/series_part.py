"""Series mode, stage `select`: cut this job's part (or a slice of its scenes) out of work/<story>/script.json.

Writes part.json (the script part, scenes filtered), select.json (the shape later stages read; the clip length
is only known after the audio stage, so `end`/`duration` are null and consumers fall back to envelope.json) and
an empty transcript.json (S4's reuse path doesn't read it; it is a placeholder for stages that look for one)."""
from __future__ import annotations

import json

from reelgen.job import WORK, Job, StageError

NAME = "select"
OUTPUTS = ["part.json", "select.json", "transcript.json"]


def script_path(story: str):
    return WORK / story / "script.json"


def pick_part(script: dict, part_no: int, scenes: list[str] | None = None) -> dict:
    """Part `part_no` of the script, with its scenes filtered to `scenes` (script order kept)."""
    parts = {p["part"]: p for p in script.get("parts", [])}
    if part_no not in parts:
        raise StageError(f"the script has no part {part_no}; parts available: "
                         f"{', '.join(str(n) for n in sorted(parts)) or '(none)'}")
    part = json.loads(json.dumps(parts[part_no]))
    if scenes:
        have = [s["id"] for s in part["scenes"]]
        unknown = [s for s in scenes if s not in have]
        if unknown:
            raise StageError(f"part {part_no} has no scene(s) {', '.join(unknown)}; "
                             f"scenes in it: {', '.join(have)}")
        part["scenes"] = [s for s in part["scenes"] if s["id"] in set(scenes)]
    return part


def run(job: Job, cfg: dict) -> None:
    story, part_no = job.extra.get("story"), job.extra.get("part")
    if not story or part_no is None:
        raise StageError("this is not a series job (job.extra needs 'story' and 'part'); "
                         "start one with: reelgen make --story <story> --part <n>")
    sp = script_path(story)
    if not sp.exists():
        raise StageError(f"missing {sp}; write it first with: reelgen script --story {story} ...")
    script = json.loads(sp.read_text())
    part = pick_part(script, int(part_no), job.extra.get("scenes"))
    part["story"] = story
    secs = float(cfg.get("outro_seconds", 0) or 0)
    nums = sorted(p["part"] for p in script.get("parts") or [])
    n = int(part_no)
    if secs > 0 and not (len(nums) > 1 and n == nums[-1]):
        part["outro_text"] = str(cfg.get("outro_text") or "Follow for Part {next}").format(next=n + 1)
    else:
        part.pop("outro_text", None)
    if part.get("template"):            # a template part ends on its own ask card, never the black outro
        part.pop("outro_text", None)
    if script.get("language"):
        part["language"] = script["language"]
    if not cfg.get("show_counter", True):
        part.pop("hud", None)
    if script.get("voice_id"):          # a story can be narrated by a different voice than config's narrator
        part["voice_id"] = script["voice_id"]
    if script.get("voices"):            # {character id: voice id}: characters who speak in their own voice
        part["voices"] = script["voices"]
    part["series_title"] = script.get("title", story)
    job.write_json("part.json", part)
    job.write_json("select.json", {
        "mode": "series", "start": 0, "end": None, "duration": None,
        "title": script.get("title", story),
        "part_label": f"PART {int(part_no)}" if len(script.get("parts") or []) > 1 else "",   # a one-off reel has no part
        "hook": part.get("hook", ""), "reason": "script", "segments": [],
    })
    job.write_json("transcript.json", {"segments": []})
