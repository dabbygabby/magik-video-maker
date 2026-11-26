"""The scoreboard's API and jobs (no network, no worker processes)."""
from __future__ import annotations

import json
import sys
import types

import pytest
from fastapi.testclient import TestClient

from reelgen.scoreboard import jobs, store
from reelgen.studio import server, tasks
from reelgen.studio.schemas import Task

NAME1 = "ScreenRecording_11-26-2026 02-47-54_1.MP4"
NAME2 = "ScreenRecording_11-25-2026 10-00-00_1.MP4"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "library" / "channels").mkdir(parents=True)
    (root / "library" / "channels" / "theredriverr.json").write_text(
        json.dumps({"id": "theredriverr", "name": "The Red Riverr", "genre": "horror"}))
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(root))
    made: list[tuple] = []

    def fake_create(action, label, params, lib=None):
        made.append((action, params))
        return Task(id=f"t{len(made)}", action=action, label=label, status="queued", step="Waiting",
                    created_at="2026-11-26T00:00:00")

    monkeypatch.setattr(tasks, "create", fake_create)
    monkeypatch.setattr(tasks, "get", lambda tid, lib=None: Task(
        id=tid, action="scoreboard_read", label="x", status="queued", step="", created_at="x"))
    return types.SimpleNamespace(root=root, made=made, tmp=tmp_path)


@pytest.fixture()
def client(env):
    return TestClient(server.app)


@pytest.fixture()
def folder(env, client):
    f = env.tmp / "watch"
    f.mkdir()
    (f / NAME1).write_bytes(b"a" * 10)
    (f / NAME2).write_bytes(b"b" * 20)
    (f / "other.mp4").write_bytes(b"c")
    assert client.put("/api/scoreboard/settings", json={"watch_folder": str(f)}).status_code == 200
    return f


def test_channels_and_unknown(client):
    rows = client.get("/api/scoreboard/channels").json()
    assert rows[0]["id"] == "theredriverr" and rows[0]["posts"] == 0
    assert client.put("/api/scoreboard/nope/settings", json={}).status_code == 404
    assert client.post("/api/scoreboard/nope/posts", json={"title": "x"}).status_code == 404


def test_posts_crud(client):
    base = "/api/scoreboard/theredriverr"
    assert client.post(f"{base}/posts", json={}).json()["detail"] == "A post needs a title"
    p = client.post(f"{base}/posts", json={"title": "Chalawa"}).json()
    assert p["id"] == "chalawa"
    p = client.put(f"{base}/posts/chalawa", json={"mechanic": "guess"}).json()
    assert p["mechanic"] == "guess" and p["title"] == "Chalawa"
    assert client.put(f"{base}/posts/chalawa", json={"mechanic": "bogus"}).status_code == 400
    assert client.put(f"{base}/posts/nope", json={"notes": "x"}).status_code == 404
    assert client.delete(f"{base}/posts/chalawa").json() == {"ok": True}
    assert client.delete(f"{base}/posts/chalawa").status_code == 404


def test_channel_settings(client):
    r = client.put("/api/scoreboard/theredriverr/settings", json={"test": {"started": "2026-11-27"}})
    assert r.json()["test"]["started"] == "2026-11-27"
    assert client.put("/api/scoreboard/theredriverr/settings", json={"test": {"started": "soon"}}).status_code == 400


def test_recordings_scan_read_ignore(client, folder, env):
    r = client.get("/api/scoreboard/recordings").json()
    assert r["exists"] and [f["name"] for f in r["files"]] == [NAME1, NAME2]
    assert {f["status"] for f in r["files"]} == {"new"}
    path = r["files"][0]["path"]
    out = client.post("/api/scoreboard/recordings/read", json={"paths": [str(env.tmp / "x.mp4")]})
    assert out.status_code == 400
    out = client.post("/api/scoreboard/recordings/read", json={"paths": [path], "channel": "theredriverr"})
    assert out.status_code == 200 and out.json()[0]["id"] == "t1"
    assert env.made[0][0] == "scoreboard_read"
    files = client.get("/api/scoreboard/recordings").json()["files"]
    assert files[0]["status"] == "reading" and files[0]["task"] == "t1"
    p2 = files[1]["path"]
    client.post("/api/scoreboard/recordings/ignore", json={"paths": [p2]})
    assert client.get("/api/scoreboard/recordings").json()["files"][1]["status"] == "ignored"
    client.post("/api/scoreboard/recordings/ignore", json={"paths": [p2], "undo": True})
    assert client.get("/api/scoreboard/recordings").json()["files"][1]["status"] == "new"


def test_dead_task_shows_failed(client, folder, monkeypatch):
    path = client.get("/api/scoreboard/recordings").json()["files"][0]["path"]
    client.post("/api/scoreboard/recordings/read", json={"paths": [path]})

    def gone(tid, lib=None):
        raise KeyError(tid)

    monkeypatch.setattr(tasks, "get", gone)
    f = client.get("/api/scoreboard/recordings").json()["files"][0]
    assert f["status"] == "failed" and f["error"] == "The read stopped unexpectedly"


def test_upload(client, env):
    body = b"x" * 100
    r = client.post("/api/scoreboard/recordings/upload?filename=../evil.mp4&channel=theredriverr", content=body)
    assert r.status_code == 200
    assert (store.perf_dir() / "_uploads" / "evil.mp4").read_bytes() == body
    assert env.made[0][1]["channel"] == "theredriverr"
    assert client.post("/api/scoreboard/recordings/upload?filename=a.txt", content=body).status_code == 400
    files = client.get("/api/scoreboard/recordings").json()["files"]
    assert files[0]["source"] == "upload" and files[0]["status"] == "reading"


def test_files_route_confined(client):
    d = store.ig_read_dir("theredriverr", "2026-11-26_024754")
    (d / "covers").mkdir(parents=True)
    (d / "covers" / "r1.jpg").write_bytes(b"jpg")
    (d.parent / "secret.txt").write_text("s")
    base = "/api/scoreboard/theredriverr/instagram/2026-11-26_024754/files"
    r = client.get(f"{base}/covers/r1.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(f"{base}/..%2Fsecret.txt").status_code == 404
    assert client.get(f"{base}/../secret.txt").status_code == 404


def test_youtube_import_page(client, monkeypatch):
    try:
        from reelgen.scoreboard import youtube  # noqa: F401
    except ImportError:
        stub = types.ModuleType("reelgen.scoreboard.youtube")
        stub.IMPORT_HTML = "<html>import</html>"
        monkeypatch.setitem(sys.modules, "reelgen.scoreboard.youtube", stub)
    r = client.get("/api/scoreboard/youtube/import")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")


def test_board_route(client):
    pytest.importorskip("reelgen.scoreboard.board")
    assert client.get("/api/scoreboard/theredriverr").status_code == 200


def test_run_read_task_records_failure(env, monkeypatch):
    f = env.tmp / NAME1
    f.write_bytes(b"z" * 5)
    from reelgen.scoreboard import instagram

    def boom(*a, **k):
        raise RuntimeError("no frames")

    monkeypatch.setattr(instagram, "read_recording", boom)
    with pytest.raises(RuntimeError):
        jobs.run_read_task({"params": {"path": str(f), "channel": None}}, {}, lambda s: None)
    e = store.ledger()[store.ledger_key(f)]
    assert e["status"] == "failed" and e["error"] == "no frames"

    monkeypatch.setattr(instagram, "read_recording", lambda *a, **k: {"id": "i", "channel": "c", "reels": [1, 2]})
    out = jobs.run_read_task({"params": {"path": str(f), "channel": None}}, {}, lambda s: None)
    assert out == {"channel": "c", "read_id": "i", "reels": 2}
    assert store.ledger()[store.ledger_key(f)]["read"] == "c/i"
