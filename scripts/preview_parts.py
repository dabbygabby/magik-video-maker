"""Live preview while S6 is still running: build a composition from whatever setting/shot parts have
already come back (read from the job's LLM logs) and snapshot the finished shots.

    .venv/bin/python scripts/preview_parts.py lucknow-p1 [since_log_number]

Writes work/<job>/_live/shot_<sid>.png for each finished shot (and setting.png when only the setting is
ready) and prints their paths. Shots that aren't back yet are assembled empty.
"""
from __future__ import annotations

import json
import re
import shutil
import sys

from reelgen import render
from reelgen.composer import assemble
from reelgen.config import load_config
from reelgen.job import Job


def latest_parts(job: Job, since: int) -> tuple[dict, dict]:
    settings, shots = {}, {}
    for p in sorted(job.llm_dir.glob("*.json")):
        n = int(p.name.split("_")[0])
        if n < since or not re.search(r"_s6_(setting|shot|fix_part)\.json$", p.name):
            continue
        d = json.loads(p.read_text())
        if d.get("error") or d.get("stop_reason") != "end_turn":
            continue
        try:
            part = json.loads(d["response_text"])
        except (ValueError, KeyError):
            continue
        prompt = d.get("prompt", "")
        if "_s6_setting" in p.name:
            m = re.search(r"\.set-([a-z0-9_]+)", prompt)
            if m:
                settings[m.group(1)] = {"id": m.group(1), "css": part["css"], "html": part["html"]}
        elif "_s6_shot" in p.name:
            m = re.search(r"scoped under `#(s\d+)`", prompt)
            if m:
                shots[m.group(1)] = part
    return settings, shots


def main(job_id: str, since: int) -> int:
    cfg = load_config()
    job = Job.load(job_id)
    plan, bible = job.read_json("plan.json"), job.read_json("bible.json")
    settings, shots = latest_parts(job, since)
    used = sorted({s["setting"] for s in plan["shots"]})
    if not all(u in settings for u in used):
        print(f"waiting for settings: {[u for u in used if u not in settings]}")
        return 1
    creative = {"settings": [settings[u] for u in used], "css": "", "notes": "",
                "shots": [{"id": s["id"], "props": shots.get(s["id"], {}).get("props", ""),
                           "fg": shots.get(s["id"], {}).get("fg", ""), "js": shots.get(s["id"], {}).get("js", "")}
                          for s in plan["shots"]]}
    creative["css"] = "\n".join(shots[s]["css"] for s in shots if shots[s].get("css"))
    live = job.path("_live")
    project = assemble(job, cfg, plan, bible, creative, live / "project")
    done = [s for s in plan["shots"] if s["id"] in shots] or plan["shots"][:1]
    times = [round((s["start"] + s["end"]) / 2, 3) for s in done]
    snap_dir = live / "snaps"
    shutil.rmtree(snap_dir, ignore_errors=True)
    pngs = render.snapshot(cfg, project, times, snap_dir)
    for s, png in zip(done, pngs):
        name = f"shot_{s['id']}.png" if s["id"] in shots else "setting.png"
        dest = live / name
        shutil.copy(png, dest)
        print(dest)
    print(f"parts back: setting(s) {list(settings)}, shots {sorted(shots)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "lucknow-p1", int(sys.argv[2]) if len(sys.argv) > 2 else 17))
