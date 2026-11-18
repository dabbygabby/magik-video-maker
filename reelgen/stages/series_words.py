"""Series mode: the words stage is a no-op. The audio stage (series_audio) writes words.json from the
ElevenLabs alignment; this stage only checks it is there. OUTPUTS is empty on purpose so the runner never
deletes words.json when it forces the stage."""
from __future__ import annotations

from reelgen.job import Job, StageError

NAME = "words"
OUTPUTS: list[str] = []


def run(job: Job, cfg: dict) -> None:
    if not job.path("words.json").exists():
        raise StageError("work/%s/words.json is missing; the audio stage writes it "
                         "(re-run with --from-stage audio)" % job.id)
