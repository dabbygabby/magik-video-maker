"""The genre reel finder's routes: they pass the engine's JSON through; errors become {"detail"}."""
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
def calls(monkeypatch, tmp_path):
    calls = []
    frame = tmp_path / "f.jpg"
    frame.write_bytes(b"\xff\xd8jpeg")

    def rec(name, result=None):
        def fn(*args):
            calls.append((name, *args))
            if isinstance(result, Exception):
                raise result
            return result if result is not None else {"ok": name}
        return fn

    g = types.SimpleNamespace(
        ApiError=ApiError,
        finder_channels=rec("channels", [{"id": "red"}]),
        finder_candidates=rec("candidates", {"channel": {"id": "red"}, "candidates": [], "screened_out": []}),
        finder_run=rec("run", {"state": "running"}),
        finder_approve=rec("approve", {"approved": [], "skipped": [], "week": {}}),
        finder_reject=rec("reject", {"changed": ["yt-1"]}),
        finder_fetch_comments=rec("fetch", {"state": "fetching"}),
        finder_comments=rec("comments", ApiError(404, "no comments read yet")),
        finder_frame=lambda cid, cand, n: frame if cand == "yt-has" else None,
        reel_file=rec("reel_file", {"count": 1}))
    monkeypatch.setattr(reel_study, "game", lambda: g)
    return calls


def test_routes_pass_json_through(calls):
    c = TestClient(server.app)
    b = "/api/reel-study/finder"
    assert c.get(f"{b}/channels").json() == [{"id": "red"}]
    assert c.get(f"{b}/red").json()["channel"] == {"id": "red"}
    r = c.post(f"{b}/red/run")
    assert r.status_code == 202 and r.json() == {"state": "running"}
    assert c.post(f"{b}/red/approve", json={"ids": ["yt-1"]}).json()["approved"] == []
    assert c.post(f"{b}/red/reject", json={"ids": ["yt-1"], "undo": True}).json() == {"changed": ["yt-1"]}
    assert ("reject", "red", ["yt-1"], True) in calls
    r = c.post(f"{b}/red/comments/yt-1")
    assert r.status_code == 202 and r.json() == {"state": "fetching"}


def test_errors_become_detail_and_empty_ids_rejected(calls):
    c = TestClient(server.app)
    b = "/api/reel-study/finder"
    r = c.get(f"{b}/red/comments/yt-1")
    assert r.status_code == 404 and r.json() == {"detail": "no comments read yet"}
    assert c.post(f"{b}/red/approve", json={"ids": []}).status_code == 422
    assert c.post(f"{b}/red/reject", json={"ids": ["x"] * 51}).status_code == 422


def test_frames(calls):
    c = TestClient(server.app)
    r = c.get("/api/reel-study/finder/red/frames/yt-has/2")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "max-age=3600"
    assert c.get("/api/reel-study/finder/red/frames/yt-none/2").status_code == 404


def test_reel_comments_route(calls):
    r = TestClient(server.app).get("/api/reel-study/reels/reel-001/comments")
    assert r.json() == {"count": 1} and ("reel_file", "reel-001", "comments") in calls
