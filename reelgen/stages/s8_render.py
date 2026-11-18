"""S8: render the composition to out/<job>.mp4, verify it, print the summary."""
from __future__ import annotations

from rich.console import Console

from reelgen import render
from reelgen.job import OUT, Job, rel

NAME = "render"
OUTPUTS = ["render.json"]


def _mmss(t: float) -> str:
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def run(job: Job, cfg: dict) -> None:
    console = Console()
    envelope = job.read_json("envelope.json")
    out = OUT / f"{job.id}.mp4"
    res = render.render(cfg, job.path("composition"), out,
                        timeout=render.scaled_timeout(900, envelope["duration"], 10))
    verify = render.verify_output(res["path"], envelope["duration"], cfg)
    job.write_json("render.json", {"output": rel(res["path"]), "seconds": round(res["seconds"], 1),
                                   "verify": verify})

    sel = job.read_json("select.json")
    names = []
    p = job.path("bible.json")
    if p.exists():
        names = [c["name"] for c in job.read_json("bible.json").get("characters", [])]
    shots = 0
    if job.path("plan.json").exists():
        shots = len(job.read_json("plan.json").get("shots", []))
    console.print(f"job [bold]{job.id}[/bold]")
    if sel.get("mode") == "series":    # no source segment: the clip is the script part, as long as the audio
        console.print(f"segment: {sel.get('title', '')} {sel.get('part_label', '')} ({envelope['duration']:.1f}s)")
    else:
        console.print(f"segment: {_mmss(sel['start'])}–{_mmss(sel['end'])}")
    console.print(f"characters: {', '.join(names) or '-'}", highlight=False)
    console.print(f"shots: {shots}")
    console.print(f"render time: {res['seconds']:.0f}s")
    console.print(f"output: [bold]{rel(res['path'])}[/bold]", highlight=False)
