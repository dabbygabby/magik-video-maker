import http.client
import json
import os
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
import service  # noqa: E402

VIDEO = b"0123456789abcdef"


def write_job(jobs: Path, jid: str, **over) -> dict:
    job = {"id": jid, "created": "2026-11-21T09:30:00+05:30", "status": "ready",
           "video": {"original_name": "my reel.mp4", "file": f"input/{jid}.mp4", "size": len(VIDEO), "duration": 45.0},
           "meta": {"creator": "C", "views": 5, "format": "list", "url": ""},
           "estimate": {"rounds": 14, "calls": 62, "minutes": 9}, "reel": None, "pid": None, "stage": None,
           "stages": [], "rounds": [{"round": 0, "hook": True, "judge": "done"}, {"round": 1, "judge": "pending"}],
           "log": [{"t": "x", "text": "hello"}], "error": None, "result": None, "calls_made": 0, "cost_usd": 0.0}
    job.update(over)
    d = jobs / jid
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return job


@pytest.fixture()
def world(tmp_path, monkeypatch):
    root = tmp_path
    (root / "input").mkdir()
    (root / "jobs").mkdir()
    (root / "runs").mkdir()
    for k, v in (("ROOT", root), ("INPUT", root / "input"), ("JOBS", root / "jobs"), ("RUNS", root / "runs")):
        monkeypatch.setattr(service, k, v)
    calls = {"new_job": [], "spawn": []}

    def new_job(video, original_name, meta, jobs=None):
        calls["new_job"].append((Path(video), original_name, meta, jobs))
        return write_job(Path(jobs), "job-20261121-093000",
                         video={"original_name": original_name, "file": str(Path(video).relative_to(root)),
                                "size": Path(video).stat().st_size, "duration": 1.0}, meta=meta)

    fake = types.ModuleType("runner")
    fake.new_job = new_job
    monkeypatch.setitem(sys.modules, "runner", fake)
    qw = types.ModuleType("queue_worker")
    qw.worker_running = lambda jobs: None
    monkeypatch.setitem(sys.modules, "queue_worker", qw)
    monkeypatch.setattr(service, "spawn_queue_worker", lambda: calls["spawn"].append("worker") or 4242)
    monkeypatch.setattr(service.time, "sleep", lambda s: None)
    srv = server.make_server("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def req(method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r, data

    def jreq(method, path, **kw):
        st, r, data = req(method, path, **kw)
        return st, json.loads(data) if data else None

    yield {"root": root, "calls": calls, "req": req, "jreq": jreq}
    srv.shutdown()
    srv.server_close()


def test_upload(world):
    st, job = world["jreq"]("POST", "/api/upload?filename=clip.mp4&creator=Ann&views=1200&format=list&url=http%3A%2F%2Fx",
                            body=VIDEO)
    assert st == 200 and job["id"] == "job-20261121-093000"
    files = list((world["root"] / "input").iterdir())
    assert len(files) == 1 and files[0].name.startswith("upload-") and files[0].suffix == ".mp4"
    assert files[0].read_bytes() == VIDEO
    path, name, meta, jobs = world["calls"]["new_job"][0]
    assert name == "clip.mp4" and jobs == world["root"] / "jobs"
    assert meta == {"creator": "Ann", "views": 1200, "format": "list", "url": "http://x"}
    st, err = world["jreq"]("POST", "/api/upload?filename=notes.txt", body=VIDEO)
    assert st == 400 and "error" in err
    st, err = world["jreq"]("POST", "/api/upload?filename=clip.mp4", body=b"")
    assert st == 400 and "error" in err
    st, err = world["jreq"]("POST", "/api/upload?filename=clip.mp4&views=abc", body=VIDEO)
    assert st == 400


def test_jobs_listing(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000")
    write_job(jobs, "job-20261121-100000", status="done")
    st, lst = world["jreq"]("GET", "/api/jobs")
    assert st == 200 and [j["id"] for j in lst] == ["job-20261121-100000", "job-20261121-090000"]
    assert all("log" not in j and "rounds" not in j and j["rounds_done"] == 1 for j in lst)
    st, one = world["jreq"]("GET", "/api/jobs/job-20261121-090000")
    assert st == 200 and one["log"][0]["text"] == "hello" and len(one["rounds"]) == 2
    assert world["jreq"]("GET", "/api/jobs/job-20261121-111111")[0] == 404
    assert world["jreq"]("GET", "/api/jobs/..%2F..%2Fx")[0] == 404
    assert world["jreq"]("GET", "/api/jobs/nonsense")[0] == 404


def test_start(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000", status="running", pid=os.getpid())
    write_job(jobs, "job-20261121-100000")
    st, err = world["jreq"]("POST", "/api/jobs/job-20261121-090000/start")  # running with a live pid
    assert st == 409 and "error" in err and world["calls"]["spawn"] == []
    st, job = world["jreq"]("POST", "/api/jobs/job-20261121-100000/start")  # another one playing does not block queueing
    assert st == 200 and job["status"] == "waiting"
    assert world["calls"]["spawn"] == ["worker"]
    write_job(jobs, "job-20261121-090000", status="done")
    st, err = world["jreq"]("POST", "/api/jobs/job-20261121-090000/start")  # done is not startable
    assert st == 409
    assert world["jreq"]("POST", "/api/jobs/job-20261121-999999/start")[0] == 404


def test_dead_pid_reported_failed(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000", status="running", pid=999999)
    st, job = world["jreq"]("GET", "/api/jobs/job-20261121-090000")
    assert job["status"] == "failed" and "the runner stopped unexpectedly" in job["error"]
    st, lst = world["jreq"]("GET", "/api/jobs")
    assert lst[0]["status"] == "failed"
    on_disk = json.loads((jobs / "job-20261121-090000" / "job.json").read_text())
    assert on_disk["status"] == "running"  # reported, not written
    st, _ = world["jreq"]("POST", "/api/jobs/job-20261121-090000/start")  # a dead runner does not block a resume
    assert st == 200 and world["calls"]["spawn"] == ["worker"]


def test_cancel_and_discard(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000", status="running", pid=os.getpid())
    st, _ = world["jreq"]("POST", "/api/jobs/job-20261121-090000/cancel")
    assert st == 200 and (jobs / "job-20261121-090000" / "cancel").exists()
    st, err = world["jreq"]("POST", "/api/jobs/job-20261121-090000/discard")
    assert st == 409 and (jobs / "job-20261121-090000").exists()
    write_job(jobs, "job-20261121-100000")
    vid = world["root"] / "input" / "job-20261121-100000.mp4"
    vid.write_bytes(VIDEO)
    st, out = world["jreq"]("POST", "/api/jobs/job-20261121-100000/discard")
    assert st == 200 and out == {"ok": True}
    assert not (jobs / "job-20261121-100000").exists() and not vid.exists()


def test_videos(world):
    jobs = world["root"] / "jobs"
    vid = world["root"] / "input" / "job-20261121-090000.mp4"
    vid.write_bytes(VIDEO)
    write_job(jobs, "job-20261121-090000", status="done", reel="reel-001")
    st, r, data = world["req"]("GET", "/videos/job-20261121-090000")
    assert st == 200 and data == VIDEO and r.getheader("Content-Type") == "video/mp4"
    st, r, data = world["req"]("GET", "/videos/job-20261121-090000", headers={"Range": "bytes=0-3"})
    assert st == 206 and data == VIDEO[:4] and r.getheader("Content-Range") == f"bytes 0-3/{len(VIDEO)}"
    st, r, data = world["req"]("GET", "/videos/job-20261121-090000", headers={"Range": "bytes=-4"})
    assert st == 206 and data == VIDEO[-4:]
    run = world["root"] / "runs" / "reel-001"
    run.mkdir(parents=True)
    (run / "seal.json").write_text(json.dumps({"sealed": True}))
    assert world["req"]("GET", "/videos/job-20261121-090000")[0] == 404
    (run / "seal.json").write_text(json.dumps({"sealed": False}))
    assert world["req"]("GET", "/videos/job-20261121-090000")[0] == 200
    write_job(jobs, "job-20261121-090000", status="running", pid=os.getpid(), reel=None)
    assert world["req"]("GET", "/videos/job-20261121-090000")[0] == 404
    assert world["req"]("GET", "/videos/nope")[0] == 404
