"""Rebuild and render every compose round of a job, so the rounds can be compared side by side.

    .venv/bin/python scripts/render_iterations.py lucknow-p1

For each work/<job>/creative_r<n>.json: assemble into work/<job>/iterations/r<n>/project, run HyperFrames
check (saved as check.json), render a draft MP4 to out/<job>_r<n>.mp4 and write a contact sheet of the
shot midpoints (decoded from that MP4) to out/<job>_r<n>_sheet.png.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

from reelgen import render
from reelgen.composer import assemble
from reelgen.config import load_config
from reelgen.job import OUT, Job


def main(job_id: str) -> int:
    cfg = load_config()
    job = Job.load(job_id)
    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    rounds = sorted(job.dir.glob("creative_r*.json"), key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    fps = int(cfg.get("fps", 30))
    frames = [round((s["start"] + s["end"]) / 2 * fps) for s in plan["shots"]]
    for path in rounds:
        n = int(re.findall(r"\d+", path.stem)[-1])
        it = job.path(f"iterations/r{n}")
        project = assemble(job, cfg, plan, bible, json.loads(path.read_text()), it / "project")
        errors, warnings = render.findings(render.check(cfg, project))
        (it / "check.json").write_text(json.dumps(
            {"round": n, "errors": [f"[{e.get('code')}] {e.get('selector')}: {e.get('message')}" for e in errors],
             "warnings": len(warnings)}, ensure_ascii=False, indent=2))
        mp4 = OUT / f"{job.id}_r{n}.mp4"
        res = render.render(cfg, project, mp4, quality="draft")
        sel = "+".join(f"eq(n\\,{f})" for f in frames)
        sheet = OUT / f"{job.id}_r{n}_sheet.png"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(mp4), "-vf",
                        f"select='{sel}',scale=270:480,tile={len(frames)}x1", "-frames:v", "1", str(sheet)],
                       check=True)
        print(f"r{n}: {len(errors)} errors, {len(warnings)} warnings, render {res['seconds']:.0f}s → {mp4.name}, {sheet.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "lucknow-p1"))
