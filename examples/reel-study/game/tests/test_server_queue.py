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


def write_job(jobs: Path, jid: str, **over) -> dict:
    job = {"id": jid, "created": "2026-11-21T09:30:00+05:30", "status": "ready",
           "source": {"kind": "upload"},
           "video": {"original_name": "a.mp4", "file": f"input/{jid}.mp4", "size": 1, "duration": 45.0},
           "meta": {"creator": "C", "views": 5, "format": "list", "url": ""},
           "estimate": {"rounds": 14, "calls": 62, "minutes": 9}, "reel": None, "pid": None, "stage": None,
           "stages": [], "rounds": [], "log": [], "error": None, "result": None}
    job.update(over)
    d = jobs / jid
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return job


@pytest.fixture()
def world(tmp_path, monkeypatch):
    root = tmp_path
    for d in ("input", "jobs", "runs"):
        (root / d).mkdir()
    for k, v in (("ROOT", root), ("INPUT", root / "input"), ("JOBS", root / "jobs"), ("RUNS", root / "runs")):
        monkeypatch.setattr(service, k, v)
    state = {"spawn": 0, "worker": None, "new_link": [], "info": [], "info_exit": False, "n": 0}

    fetch = types.ModuleType("fetch")
    fetch.find_links = lambda text: [(f"https://www.instagram.com/reel/{c}/", c)
                                     for c in __import__("re").findall(r"instagram\.com/reel/(\w+)", text)]

    def new_link_job(url, code, jobs):
        state["new_link"].append((url, code))
        state["n"] += 1
        return write_job(Path(jobs), f"job-20261121-1000{state['n']:02d}", status="queued", video=None, estimate=None,
                         source={"kind": "link", "url": url, "shortcode": code})
    runner = types.ModuleType("runner")
    runner.new_link_job = new_link_job
    qw = types.ModuleType("queue_worker")
    qw.worker_running = lambda jobs: state["worker"]
    ledger = types.ModuleType("ledger")

    def update_reel_info(reel_id, **kw):
        state["info"].append((reel_id, kw))
        if state["info_exit"]:
            raise SystemExit("not scored")
        return []
    ledger.update_reel_info = update_reel_info
    for name, mod in (("fetch", fetch), ("runner", runner), ("queue_worker", qw), ("ledger", ledger)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(service, "spawn_queue_worker", lambda: state.__setitem__("spawn", state["spawn"] + 1) or 4242)
    monkeypatch.setattr(service, "sync", lambda: {})
    srv = server.make_server("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def jreq(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        data = json.dumps(body).encode() if body is not None else None
        c.request(method, path, body=data, headers={"Content-Type": "application/json"} if data else {})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw) if raw else None

    yield {"root": root, "state": state, "jreq": jreq}
    srv.shutdown()
    srv.server_close()


def test_links(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000", source={"kind": "link", "url": "u", "shortcode": "OLD1"})
    text = ("see https://www.instagram.com/reel/AAA/ and instagram.com/reel/BBB and "
            "instagram.com/reel/OLD1 again instagram.com/reel/AAA")
    st, out = world["jreq"]("POST", "/api/links", {"links": text})
    assert st == 200 and len(out["added"]) == 2 and len(world["state"]["new_link"]) == 2
    whys = [s["why"] for s in out["skipped"]]
    assert len(whys) == 2 and "already added (job job-20261121-090000)" in whys and "repeated in what you pasted" in whys
    assert world["state"]["spawn"] == 1
    world["state"]["worker"] = 777
    st, out = world["jreq"]("POST", "/api/links", {"links": "instagram.com/reel/CCC"})
    assert st == 200 and len(out["added"]) == 1 and world["state"]["spawn"] == 1
    assert world["jreq"]("POST", "/api/links", {"links": "no links here"})[0] == 400
    assert world["jreq"]("POST", "/api/links", {})[0] == 400


def test_start_states(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000")
    write_job(jobs, "job-20261121-100000", status="failed", error="login needed", video=None,
              source={"kind": "link", "url": "u", "shortcode": "X"})
    write_job(jobs, "job-20261121-110000", status="running", pid=os.getpid())
    write_job(jobs, "job-20261121-120000", status="waiting")
    (jobs / "job-20261121-090000" / "cancel").touch()
    st, job = world["jreq"]("POST", "/api/jobs/job-20261121-090000/start")
    assert st == 200 and job["status"] == "waiting" and job["error"] is None
    assert not (jobs / "job-20261121-090000" / "cancel").exists()
    assert json.loads((jobs / "job-20261121-090000" / "job.json").read_text())["status"] == "waiting"
    assert world["state"]["spawn"] == 1
    st, job = world["jreq"]("POST", "/api/jobs/job-20261121-100000/start")
    assert st == 200 and job["status"] == "queued" and job["error"] is None
    assert world["jreq"]("POST", "/api/jobs/job-20261121-110000/start")[0] == 409
    assert world["jreq"]("POST", "/api/jobs/job-20261121-120000/start")[0] == 409


def test_details(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000")
    p = "/api/jobs/job-20261121-090000/details"
    assert world["jreq"]("POST", p, {"views": "abc"})[0] == 400
    assert world["jreq"]("POST", p, {"views": -3})[0] == 400
    assert world["jreq"]("POST", p, {"url": "ftp://x"})[0] == 400
    assert world["jreq"]("POST", p, {"creator": "x" * 61})[0] == 400
    assert world["jreq"]("POST", p, {"format": "y" * 41})[0] == 400
    st, job = world["jreq"]("POST", p, {"creator": "ann", "views": "1200", "url": "https://x.com/a", "format": "story"})
    assert st == 200 and job["meta"]["creator"] == "ann" and job["meta"]["views"] == 1200 and job["meta"]["format"] == "story"
    assert world["state"]["info"] == []   # no reel yet
    st, job = world["jreq"]("POST", p, {"views": None})
    assert job["meta"]["views"] is None
    write_job(jobs, "job-20261121-100000", reel="reel-003", status="done")
    p2 = "/api/jobs/job-20261121-100000/details"
    st, job = world["jreq"]("POST", p2, {"creator": "bo", "views": 9, "url": "https://x.com/b"})
    assert st == 200 and world["state"]["info"] == [("reel-003", {"creator": "bo", "views": 9, "url": "https://x.com/b"})]
    world["state"]["info_exit"] = True
    assert world["jreq"]("POST", p2, {"creator": "cy"})[0] == 200   # not scored: ignored


def test_queue(world):
    jobs = world["root"] / "jobs"
    write_job(jobs, "job-20261121-090000", status="queued", video=None,
              stages=[{"key": "fetch", "status": "running"}])
    write_job(jobs, "job-20261121-091000", status="queued", video=None, stages=[{"key": "fetch", "status": "pending"}])
    write_job(jobs, "job-20261121-092000", status="waiting")
    write_job(jobs, "job-20261121-093000", status="waiting")
    write_job(jobs, "job-20261121-094000", status="waiting")
    write_job(jobs, "job-20261121-095000", status="running", pid=os.getpid())
    write_job(jobs, "job-20261121-096000", status="done")
    world["state"]["worker"] = 55
    st, q = world["jreq"]("GET", "/api/queue")
    assert st == 200 and q == {"worker": {"running": True, "pid": 55}, "queued": 2, "waiting": 3,
                               "playing": "job-20261121-095000", "fetching": ["job-20261121-090000"]}
    world["state"]["worker"] = None
    assert world["jreq"]("GET", "/api/queue")[1]["worker"] == {"running": False, "pid": None}
