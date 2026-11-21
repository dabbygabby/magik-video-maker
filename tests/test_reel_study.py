"""The reel study inside the studio (decision 0021): the routes call the engine's service module and pass its JSON
through; its errors become the studio's {"detail"} errors. No network, no engine processes started."""
from __future__ import annotations

import types

import pytest
from fastapi.testclient import TestClient

from reelgen.studio import reel_study, server


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


@pytest.fixture
def fake(monkeypatch, tmp_path):
    calls = []

    def rec(name, result=None):
        def fn(*args):
            calls.append((name, *args))
            if isinstance(result, Exception):
                raise result
            return result if result is not None else {"ok": name}
        return fn

    g = types.SimpleNamespace(
        ApiError=ApiError, VIDEO_TYPES={".mp4": "video/mp4"},
        overview=rec("overview", {"reels": []}),
        entry=rec("entry", ApiError(404, "no such entry")),
        reel=rec("reel", {"reel": {"id": "reel-001"}, "rounds": [
            {"round": 0, "shots": [{"t": 0, "url": "/shots/reel-001/0/actual_0m00s.jpg"}]}]}),
        start_task=rec("start_task", {"ok": True, "kind": "research", "pid": 1}),
        add_links=rec("add_links", {"added": ["job-1"], "skipped": []}),
        job_details=rec("job_details"), job_action=rec("job_action"),
        new_version=rec("new_version", ApiError(409, "a version of this script is still writing")),
        check_upload=lambda name, size, q: (name, ".mp4", {"creator": q.get("creator", "")}),
        upload_part=lambda: tmp_path / "x.part",
        finish_upload=lambda part, name, ext, meta: {"id": "job-2", "size": part.stat().st_size, "meta": meta},
        shot_file=lambda *a: None, video_file=lambda jid: None,
    )
    monkeypatch.setattr(reel_study, "game", lambda: g)
    return calls


def test_json_passes_through_and_errors_become_detail(fake):
    c = TestClient(server.app)
    assert c.get("/api/reel-study/overview").json() == {"reels": []}
    r = c.get("/api/reel-study/entries/E01")
    assert r.status_code == 404 and r.json() == {"detail": "no such entry"}
    r = c.post("/api/reel-study/scripts/script-20261121-100000/versions")
    assert r.status_code == 409 and "still writing" in r.json()["detail"]
    assert ("new_version", "script-20261121-100000", None) in fake


def test_screenshots_are_served_from_the_studio(fake):
    shot = TestClient(server.app).get("/api/reel-study/reels/reel-001").json()["rounds"][0]["shots"][0]
    assert shot["url"] == "/api/reel-study/shots/reel-001/0/actual_0m00s.jpg"


def test_named_routes_are_not_taken_for_tasks(fake):
    c = TestClient(server.app)
    assert c.post("/api/reel-study/research").status_code == 202
    assert c.post("/api/reel-study/links", json={"links": "https://www.instagram.com/reel/abc/"}).json()["added"] == ["job-1"]
    assert c.post("/api/reel-study/jobs/job-1/start").status_code == 200
    assert c.post("/api/reel-study/jobs/job-1/explode").status_code == 404
    assert ("start_task", "research") in fake and ("job_action", "job-1", "start") in fake


def test_details_send_only_what_was_typed(fake):
    TestClient(server.app).post("/api/reel-study/jobs/job-1/details", json={"views": "12,000", "followers": None})
    assert ("job_details", "job-1", {"views": "12,000", "followers": None}) in fake


def test_upload_streams_the_body(fake):
    c = TestClient(server.app)
    r = c.post("/api/reel-study/upload?filename=a.mp4&creator=me", content=b"0123456789")
    assert r.status_code == 200 and r.json() == {"id": "job-2", "size": 10, "meta": {"creator": "me"}}


def test_the_real_engine_loads(monkeypatch, tmp_path):
    g = reel_study.game()
    for name in ("JOBS", "SCRIPTS", "INPUT"):
        monkeypatch.setattr(g, name, tmp_path / name.lower())
    c = TestClient(server.app)
    assert c.get("/api/reel-study/jobs").json() == []
    assert c.get("/api/reel-study/jobs/job-20261121-000000").status_code == 404
    r = c.post("/api/reel-study/links", json={"links": "no links here"})
    assert r.status_code == 400 and "no Instagram reel link" in r.json()["detail"]
