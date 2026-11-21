import http.client
import json
import sys
import threading
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
import server  # noqa: E402
import service  # noqa: E402

LINK = {"kind": "link", "url": "https://www.instagram.com/reel/AAA/", "shortcode": "AAA"}


def write_job(jobs: Path, jid: str, **over) -> dict:
    job = {"id": jid, "created": "2026-11-21T09:30:00+05:30", "status": "waiting", "source": {"kind": "upload"},
           "video": None, "meta": {"creator": "adilet.fndr", "views": 5, "format": "list", "url": ""},
           "reel": None, "pid": None, "stages": [], "rounds": [], "log": [], "error": None}
    job.update(over)
    d = jobs / jid
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return job


@pytest.fixture()
def world(tmp_path, monkeypatch):
    (tmp_path / "jobs").mkdir()
    for k, v in (("ROOT", tmp_path), ("JOBS", tmp_path / "jobs")):
        monkeypatch.setattr(service, k, v)
    monkeypatch.setattr(service, "_refresh_pids", {})
    state = {"spawned": [], "set": [], "apply": []}
    runner = types.ModuleType("runner")
    runner.set_creator_followers = lambda handle, n, jobs: state["set"].append((handle, n, Path(jobs)))
    runner.apply_followers = lambda handle, jobs: state["apply"].append((handle, Path(jobs)))
    monkeypatch.setitem(sys.modules, "runner", runner)
    monkeypatch.setattr(service, "spawn_refresh", lambda jid: state["spawned"].append(jid) or 999999)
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

    yield {"jobs": tmp_path / "jobs", "state": state, "jreq": jreq}
    srv.shutdown()
    srv.server_close()


def test_refresh(world):
    jobs = world["jobs"]
    write_job(jobs, "job-20261121-090000")
    st, out = world["jreq"]("POST", "/api/jobs/job-20261121-090000/refresh")
    assert st == 400 and out["error"] == "this reel has no Instagram link"
    write_job(jobs, "job-20261121-100000", source=LINK)
    st, out = world["jreq"]("POST", "/api/jobs/job-20261121-100000/refresh")
    assert st == 200 and out["refreshing"] is True
    assert world["state"]["spawned"] == ["job-20261121-100000"]
    assert json.loads((jobs / "job-20261121-100000" / "job.json").read_text())["refreshing"] is True
    st, _ = world["jreq"]("POST", "/api/jobs/job-20261121-100000/refresh")
    assert st == 409 and len(world["state"]["spawned"]) == 1


def test_refresh_old_upload_with_typed_link_and_stale(world):
    jobs = world["jobs"]
    write_job(jobs, "job-20261121-110000", meta={"creator": "c", "url": "https://instagram.com/reel/ZZZ/"})
    assert world["jreq"]("POST", "/api/jobs/job-20261121-110000/refresh")[0] == 200
    old = (datetime.now().astimezone() - timedelta(minutes=5)).isoformat()
    write_job(jobs, "job-20261121-120000", source=LINK, refreshing=True, refresh_started=old)
    assert world["jreq"]("POST", "/api/jobs/job-20261121-120000/refresh")[0] == 200


def test_details_followers(world):
    jobs = world["jobs"]
    write_job(jobs, "job-20261121-090000", source=LINK)
    st, out = world["jreq"]("POST", "/api/jobs/job-20261121-090000/details", {"followers": "210,000"})
    assert st == 200
    assert world["state"]["set"] == [("adilet.fndr", 210000, jobs)]
    assert world["state"]["apply"] == [("adilet.fndr", jobs)]
    assert world["jreq"]("POST", "/api/jobs/job-20261121-090000/details", {"followers": "abc"})[0] == 400
    assert world["jreq"]("POST", "/api/jobs/job-20261121-090000/details", {"followers": -3})[0] == 400
    assert len(world["state"]["set"]) == 1
    assert world["jreq"]("POST", "/api/jobs/job-20261121-090000/details", {"followers": 5})[0] == 200
    assert world["state"]["set"][-1][1] == 5


def test_db_reel_stats(tmp_path, monkeypatch):
    jobs = tmp_path / "jobs"
    meta = {"creator": "adilet.fndr", "shares": 32963, "share_rate": 19.9, "likes": 37212, "comments": 7096,
            "views_per_day": 48470, "followers": 210000, "views_per_follower": 7.87, "posted": "2026-10-18",
            "language": "en", "verified": False}
    write_job(jobs, "job-20261121-090000", reel="reel-001", meta=meta)
    monkeypatch.setattr(db, "JOBS", jobs)
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps({"version": 1, "updated": "2026-11-21", "entries": [], "reels": [
        {"id": "reel-001", "creator": "x", "views": 10}, {"id": "reel-002", "creator": "y", "views": 20}]}))
    runs = tmp_path / "runs"
    runs.mkdir()
    dbp = tmp_path / "game.db"
    db.build(rb, runs, dbp)
    con = db.connect(dbp)
    rows = {r["id"]: r for r in db.overview(con)["reels"]}
    r1, r2 = rows["reel-001"], rows["reel-002"]
    assert r1["shares"] == 32963 and r1["share_rate"] == 19.9 and r1["followers"] == 210000
    assert r1["likes"] == 37212 and r1["posted"] == "2026-10-18" and r1["verified"] is False and r1["views"] == 10
    assert db.reel(con, "reel-001")["reel"]["views_per_follower"] == 7.87
    for k in ("shares", "share_rate", "followers", "likes", "posted", "verified", "views_per_day"):
        assert r2[k] is None
    con.close()
    monkeypatch.setattr(db, "JOBS", tmp_path / "nofolder")
    db.build(rb, runs, dbp)  # a missing folder is fine
