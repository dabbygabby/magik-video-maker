"""Waves step 4: the make queue and the global render lock (every task, run and sleep is stubbed)."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import waves
from reelgen.studio import make_nodes, make_run, stories, tasks
from reelgen.studio.schemas import Task


def mk_task(tid, action="story_make", status="running"):
    return Task(id=tid, action=action, label="x", status=status, step="", created_at="2026-11-28T10:00:00")


@pytest.fixture()
def wv(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    monkeypatch.setattr(stories, "WORK", env / "work")
    monkeypatch.setattr(stories, "approve_step", lambda sid, step: None)
    created = []
    monkeypatch.setattr(tasks, "create", lambda a, l, p, lib=None: (created.append((a, l, p)), mk_task("q1", a, "queued"))[1])
    monkeypatch.setattr(waves, "_sleep", lambda s: None)
    return SimpleNamespace(created=created, env=env, mp=monkeypatch)


def put(angles, **kw):
    waves.save({"id": "w", "channel": "c", "topic": "Topic", "status": "scripts_ready", "angles": angles, **kw})


def ang(n, status="approved", make="waiting", **kw):
    a = {"n": n, "story_id": f"s{n}", "title": f"T{n}", "status": status, "times": {}, **kw}
    if make:
        a["make"] = {"status": make, "task": None, "node": None, "seconds": None, "error": None, "video": None}
    return a


def test_approve_queues_once(wv):
    put([ang(1, "script_ready", make=None), ang(2, "script_ready", make=None)])
    w = waves.decide("w", 1, "approve")
    a = w["angles"][0]
    assert a["status"] == "approved" and a["make"]["status"] == "waiting" and w["make_task"] == "q1"
    assert wv.created == [("wave_make", "Making · Topic", {"wave": "w"})]
    wv.mp.setattr(tasks, "get", lambda tid, lib=None: mk_task(tid, "wave_make", "running"))
    waves.decide("w", 2, "approve")
    assert len(wv.created) == 1 and waves.load("w")["angles"][1]["make"]["status"] == "waiting"


class Fake:
    """make_run.start / read_run / run_active / the task list, advancing one run state per round."""
    def __init__(self, mp, env, script):
        self.script, self.started, self.sid_run, self.others = script, [], {}, []
        mp.setattr(make_run, "start", self.start)
        mp.setattr(make_run, "read_run", lambda sid: self.sid_run.get(sid))
        mp.setattr(stories, "run_active", lambda sid: False)
        mp.setattr(tasks, "list_tasks", lambda limit=20, lib=None: self.others)
        mp.setattr(tasks, "get", lambda tid, lib=None: mk_task(tid, "story_make", "running"))
        self.env = env

    def start(self, sid):
        assert all(r["status"] != "running" for r in self.sid_run.values()), "two makes at once"
        self.started.append(sid)
        self.sid_run[sid] = {"status": "running", "task_id": f"m-{sid}", "nodes": {
            "a": {"label": "Cast fronts", "status": "done"}, "b": {"label": "Storyboard", "status": "running"}}}
        return mk_task(f"m-{sid}")


def test_run_make_one_after_another(wv):
    put([ang(2), ang(1), ang(3, "rejected", make=None)])
    f = Fake(wv.mp, wv.env, None)
    rounds, steps = [], []

    def sleep(s):
        rounds.append(1)
        sid = f.started[-1]
        if len(rounds) == 1:
            assert waves.load("w")["angles"][1]["make"]["node"] == "Storyboard"
        if len(rounds) == 2:
            vid = wv.env / "work" / f"{sid}-p1"
            vid.mkdir(parents=True)
            (vid / f"{sid}-p1.mp4").write_bytes(b"x")
            f.sid_run[sid] = {"status": "done", "task_id": f"m-{sid}", "seconds": 123.4}
        if len(rounds) == 4:
            f.sid_run[sid] = {"status": "failed", "task_id": f"m-{sid}", "error": "boom"}
    wv.mp.setattr(waves, "_sleep", sleep)
    out = waves.run_make({"params": {"wave": "w"}}, {}, steps.append)
    assert f.started == ["s1", "s2"] and out == {"wave": "w", "made": 1, "failed": 1}
    w = waves.load("w")
    a1, a2 = (next(a for a in w["angles"] if a["n"] == n) for n in (1, 2))
    assert a1["status"] == "made" and a1["make"]["status"] == "done" and a1["make"]["seconds"] == 123.4
    assert a1["make"]["video"] == "/files/work/s1-p1/s1-p1.mp4" and "made_at" in a1["times"]
    assert a2["status"] == "make_failed" and a2["make"]["error"] == "boom" and "make_failed_at" in a2["times"]
    assert any("Storyboard" in s for s in steps)


def test_done_without_file_and_other_make_delays(wv):
    put([ang(1)])
    f = Fake(wv.mp, wv.env, None)
    f.others = [mk_task("other")]
    waited = []

    def sleep(s):
        waited.append(len(f.started))
        if len(waited) == 2:
            f.others = []
        if f.started:
            f.sid_run["s1"] = {"status": "done", "task_id": "m-s1", "seconds": 5}
    wv.mp.setattr(waves, "_sleep", sleep)
    steps = []
    waves.run_make({"params": {"wave": "w"}}, {}, steps.append)
    assert waited[:2] == [0, 0] and f.started == ["s1"]
    assert "Waiting for another video to finish" in steps
    assert waves.load("w")["angles"][0]["make"]["video"] is None


def test_stuck_make_marked_failed_and_queue_moves_on(wv):
    old = (datetime.now() - timedelta(seconds=waves.MAKE_LIMIT + 60)).isoformat(timespec="seconds")
    put([ang(1, "making", make="running", times={"make_started_at": old}, **{}), ang(2)])
    waves.load("w")
    f = Fake(wv.mp, wv.env, None)
    f.sid_run["s1"] = {"status": "running", "task_id": None, "nodes": {}}
    w = waves.load("w")
    w["angles"][0]["make"]["task"] = "m-s1"
    waves.save(w)

    def sleep(s):
        f.sid_run.pop("s1", None)
        f.sid_run["s2"] = {"status": "done", "task_id": "m-s2", "seconds": 1}
    wv.mp.setattr(waves, "_sleep", sleep)
    out = waves.run_make({"params": {"wave": "w"}}, {}, lambda t: None)
    w = waves.load("w")
    assert w["angles"][0]["status"] == "make_failed" and w["angles"][0]["make"]["error"] == "took too long"
    assert w["angles"][1]["status"] == "made" and out["made"] == 1 and out["failed"] == 1


def test_start_error_is_recorded_and_retried(wv):
    put([ang(1)])
    f = Fake(wv.mp, wv.env, None)
    calls = []
    real = f.start

    def start(sid):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("story busy")
        return real(sid)
    wv.mp.setattr(make_run, "start", start)

    def sleep(s):
        if f.started:
            f.sid_run["s1"] = {"status": "done", "task_id": "m-s1", "seconds": 2}
        else:
            assert waves.load("w")["angles"][0]["make"]["error"] == "story busy"
    wv.mp.setattr(waves, "_sleep", sleep)
    waves.run_make({"params": {"wave": "w"}}, {}, lambda t: None)
    assert len(calls) == 2 and waves.load("w")["angles"][0]["status"] == "made"


def test_detail_and_counts(wv):
    put([ang(1, "making", make="running"), ang(2, "made", make="done"), ang(3, "script_ready", make=None)],
        make_task="q9")
    d = waves.detail(waves.load("w"))
    assert d["make_task"] == "q9" and d["counts"]["making"] == 1 and d["counts"]["made"] == 1
    assert d["angles"][0]["make"]["status"] == "running" and d["angles"][2]["make"] is None
    assert set(d["angles"][0]["make"]) == {"status", "task", "node", "seconds", "error", "video"}


def test_render_lock_waits(env, monkeypatch):  # noqa: F811
    from reelgen.studio import library
    monkeypatch.setattr(library, "LIB", env / "library")
    held, release, got, steps = threading.Event(), threading.Event(), threading.Event(), []

    def holder():
        with make_nodes.render_lock():
            held.set()
            release.wait(5)
    t = threading.Thread(target=holder)
    t.start()
    assert held.wait(5)

    def second():
        with make_nodes.render_lock(steps.append):
            got.set()
    t2 = threading.Thread(target=second)
    t2.start()
    assert not got.wait(0.5) and steps == ["Waiting for another video to finish rendering"]
    release.set()
    assert got.wait(5)
    t.join(5), t2.join(5)
    with make_nodes.render_lock(steps.append):
        pass
    assert len(steps) == 1
