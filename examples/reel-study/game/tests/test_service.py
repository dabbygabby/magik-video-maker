"""service.py: the game's API as functions (the studio calls these). Here: a reel points at the newest job that
played it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import service  # noqa: E402


def _job(jobs: Path, jid: str, reel):
    d = jobs / jid
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({"id": jid, "status": "done", "reel": reel}), encoding="utf-8")


def test_a_reel_points_at_its_newest_job(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "JOBS", tmp_path)
    _job(tmp_path, "job-20261121-090000", "reel-001")
    _job(tmp_path, "job-20261121-100000", "reel-001")
    _job(tmp_path, "job-20261121-110000", None)
    _job(tmp_path, "job-20261121-120000", "reel-002")
    assert service._reel_jobs() == {"reel-001": "job-20261121-100000", "reel-002": "job-20261121-120000"}


def test_api_errors_carry_status_and_extra():
    e = service.ApiError(409, "a research run is already going", pid=12)
    assert (e.status, e.payload()) == (409, {"error": "a research run is already going", "pid": 12})
