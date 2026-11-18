"""Voice + sound for one part of a series.

    .venv/bin/python scripts/voice_part.py lucknow-series 1 [scene ids...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen.config import load_config  # noqa: E402
from reelgen.job import WORK, Job, StageError  # noqa: E402
from reelgen.stages import series_audio  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    story, num, scenes = argv[0], int(argv[1]), argv[2:] or None
    script = json.loads((WORK / story / "script.json").read_text())
    part = next((p for p in script["parts"] if int(p["part"]) == num), None)
    if part is None:
        print(f"script has no part {num}")
        return 1
    job_id = f"{story}-p{num}"
    extra = {"story": story, "part": num, "scenes": scenes}
    if Job.exists(job_id):
        job = Job.load(job_id)
        job.extra.update(extra)
    else:
        job = Job(id=job_id, extra=extra)
    scs = [s for s in part["scenes"] if not scenes or s["id"] in scenes]
    if not scs:
        print(f"no scenes match {scenes}")
        return 1
    job.dir.mkdir(parents=True, exist_ok=True)
    job.save()
    job.write_json("part.json", {"story": story, "part": num, "title": part.get("title"), "hook": part.get("hook"),
                                 "cliffhanger": part.get("cliffhanger"), "scenes": scs})
    try:
        series_audio.run(job, load_config())
    except StageError as e:
        print(f"error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
