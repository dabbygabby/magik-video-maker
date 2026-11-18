"""Job = one reel being made. Owns work/<job_id>/ and the files in it.

Stage protocol (every module in reelgen/stages/):
    NAME: str              # one of STAGES
    OUTPUTS: list[str]     # file names relative to the job dir; the stage is "done" when all exist
    def run(job: Job, cfg: dict) -> None
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from reelgen.config import ROOT

STAGES = ["select", "audio", "words", "bible", "plan", "compose", "qa", "render"]
WORK = ROOT / "work"
OUT = ROOT / "out"


class StageError(RuntimeError):
    """A stage failed in a way the user can fix. The message is shown as-is."""


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "job"


@dataclass
class Job:
    id: str
    video: str | None = None          # paths stored as strings (relative to ROOT when possible)
    transcript: str | None = None
    start: float | None = None        # seconds into the video (manual mode)
    duration: float = 30.0
    auto: bool = False
    bible: str | None = None          # reuse an existing bible.json (later parts)
    extra: dict[str, Any] = field(default_factory=dict)

    # ---- paths -------------------------------------------------------------
    @property
    def dir(self) -> Path:
        return WORK / self.id

    @property
    def llm_dir(self) -> Path:
        return self.dir / "llm"

    def path(self, name: str) -> Path:
        return self.dir / name

    @property
    def video_path(self) -> Path:
        if not self.video:
            raise StageError("this job has no --video")
        return _abs(self.video)

    @property
    def transcript_path(self) -> Path:
        if not self.transcript:
            raise StageError("this job has no --transcript")
        return _abs(self.transcript)

    # ---- json helpers ------------------------------------------------------
    def read_json(self, name: str) -> Any:
        p = self.path(name)
        if not p.exists():
            raise StageError(f"missing {p.relative_to(ROOT)} (run the earlier stage first)")
        return json.loads(p.read_text())

    def write_json(self, name: str, data: Any) -> Path:
        """Atomic write (tmp file + rename) so a crash never leaves a half-written output."""
        p = self.path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
        return p

    # ---- persistence -------------------------------------------------------
    def save(self) -> None:
        self.write_json("job.json", asdict(self))

    @classmethod
    def load(cls, job_id: str) -> "Job":
        p = WORK / job_id / "job.json"
        if not p.exists():
            raise StageError(f"no job named {job_id!r} (looked for {p.relative_to(ROOT)})")
        return cls(**json.loads(p.read_text()))

    @classmethod
    def exists(cls, job_id: str) -> bool:
        return (WORK / job_id / "job.json").exists()


def _abs(p: str) -> Path:
    path = Path(p).expanduser()
    return path if path.is_absolute() else ROOT / path


def rel(p: Path) -> str:
    """Store paths relative to ROOT when they're inside it."""
    p = Path(p).expanduser().resolve()
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)
