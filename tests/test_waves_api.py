"""The Waves page's routes and the wave_new worker action (everything slow is stubbed)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env  # noqa: F401 - fixture
from test_weekly_plan import mk_channel

from reelgen import channels, templates, waves
from reelgen.studio import server, stories, tasks

YT = "https://www.youtube.com/shorts/abcdefghijk"
IG = "https://www.instagram.com/reel/CxYz123/"


@pytest.fixture()
def w(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(templates, "ROOT", env / "library" / "templates")
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    (env / "library" / "channels").mkdir(parents=True)
    (env / "library" / "channels" / "theredriverr.json").write_text(json.dumps(mk_channel()))
    made = []

    def fake_create(action, label, params, lib=None):
        made.append((action, label, params))
        return tasks.Task(id="t1", action=action, label=label, status="queued", step="Waiting to start",
                          created_at="2026-11-28T10:00:00") if hasattr(tasks, "Task") else _task(action, label)

    def _task(action, label):
        from reelgen.studio.schemas import Task
        return Task(id="t1", action=action, label=label, status="queued", step="Waiting",
                    created_at="2026-11-28T10:00:00")
    monkeypatch.setattr(tasks, "create", lambda a, l, p, lib=None: (made.append((a, l, p)), _task(a, l))[1])
    return SimpleNamespace(client=TestClient(server.app), made=made, env=env, mp=monkeypatch)


def angle(n, **kw):
    return {"n": n, "kind": "retell" if n == 1 else "new", "title": f"A{n}", "premise": "p", "template": "tpl",
            "opening": "dialogue", "opening_line": "Hi", "role": "guard", "status": "planned", "story_id": None, **kw}


def put(wid="2026-11-28-x", channel="theredriverr", made_at="2026-11-28T10:00:00", **kw):
    wave = {"id": wid, "channel": channel, "topic": "Topic", "made_at": made_at, "status": "writing", "error": None,
            "proofs": [], "angles": [], **kw}
    waves.save(wave)
    return wave


def test_list_filter_and_counts(w):
    put("a", made_at="2026-11-27T10:00:00", angles=[angle(1, status="script_ready"), angle(2, status="failed"),
                                                     angle(3, status="approved"), angle(4, status="rejected")])
    put("b", channel="speakez", made_at="2026-11-28T10:00:00")
    rows = w.client.get("/api/waves").json()
    assert [r["id"] for r in rows] == ["b", "a"]
    assert [r["id"] for r in w.client.get("/api/waves?channel=theredriverr").json()] == ["a"]
    assert rows[1]["counts"] == {"angles": 4, "ready": 1, "approved": 1, "rejected": 1, "failed": 1, "making": 0, "made": 0}
    assert rows[0]["started_at"] is None and rows[0]["error"] is None


def test_detail_404_and_shape(w, monkeypatch):
    assert w.client.get("/api/waves/nope").status_code == 404
    sdir = w.env / "work" / "s1"
    sdir.mkdir()
    (sdir / "script.json").write_text(json.dumps({"parts": [{"seconds": 60, "caption": "cap", "scenes": [
        {"lines": [{"speaker": "narrator", "beat": "hook", "hinglish": "Ek"}, {"speaker": "x"}]},
        {"lines": [{"hinglish": "Do"}]}]}]}))
    monkeypatch.setattr(stories, "load_raw", lambda sid: {"writer": "room", "steps": {
        "source": {"status": "approved"}, "outline": {"status": "approved"}, "bible": {"status": "approved"},
        "script": {"status": "review"}, "hooks": {"status": "not_started"}}})
    monkeypatch.setattr(templates, "load", lambda tid: {"name": "Tpl Name"})
    put("a", drive_task="d1", proofs=[{"platform": "youtube", "url": YT, "title": "T", "creator": "c", "views": 5,
                                       "x_usual": 2.0, "shares": None, "duration": 30, "transcript": "zzz"}],
        angles=[angle(1, status="script_ready", story_id="s1", times={"created": "t"}), angle(2)])
    d = w.client.get("/api/waves/a").json()
    assert d["drive_task"] == "d1" and "transcript" not in d["proofs"][0] and d["proofs"][0]["views"] == 5
    a1, a2 = d["angles"]
    assert a1["template_name"] == "Tpl Name" and a1["step"] == {"name": "Script", "status": "review"}
    assert a1["script"] == {"seconds": 60, "caption": "cap", "lines": [
        {"speaker": "narrator", "beat": "hook", "text": "Ek"}, {"speaker": "", "beat": "", "text": "Do"}]}
    assert a2["step"] is None and a2["script"] is None


def test_post_creates_and_starts_task(w):
    r = w.client.post("/api/waves", json={"channel": "theredriverr", "topic": "  Ghost lift ", "proofs": [YT, IG]})
    assert r.status_code == 200
    body = r.json()
    assert body["wave"]["status"] == "reading" and body["wave"]["topic"] == "Ghost lift" and body["wave"]["angles"] == []
    assert body["task"]["action"] == "wave_new"
    assert w.made == [("wave_new", "Wave · Ghost lift", {"wave": body["wave"]["id"]})]
    assert waves.load(body["wave"]["id"])["proof_urls"] == [YT, IG]


@pytest.mark.parametrize("body,code", [
    ({"channel": "nope", "topic": "Topic", "proofs": [YT]}, 404),
    ({"channel": "theredriverr", "topic": " ab ", "proofs": [YT]}, 422),
    ({"channel": "theredriverr", "topic": "Topic", "proofs": ["https://example.com/x"]}, 422),
    ({"channel": "theredriverr", "topic": "Topic", "proofs": [YT] * 11}, 422),
    ({"channel": "theredriverr", "topic": "Topic", "proofs": []}, 422)])
def test_post_validation(w, body, code):
    r = w.client.post("/api/waves", json=body)
    assert r.status_code == code and w.made == []
    if code == 422 and body["proofs"] == ["https://example.com/x"]:
        assert "example.com" in r.json()["detail"]


def test_approve_and_reject(w, monkeypatch):
    calls = []
    monkeypatch.setattr(stories, "approve_step", lambda sid, step: calls.append((sid, step)))
    put("a", angles=[angle(1, status="script_ready", story_id="s1"), angle(2, status="script_ready", story_id="s2"),
                     angle(3, status="planned")])
    r = w.client.post("/api/waves/a/angles/1/approve")
    assert r.status_code == 200 and calls == [("s1", "script")]
    a1 = r.json()["angles"][0]
    assert a1["status"] == "approved" and "approved_at" in a1["times"]
    r = w.client.post("/api/waves/a/angles/2/reject")
    a2 = r.json()["angles"][1]
    assert a2["status"] == "rejected" and "rejected_at" in a2["times"] and calls == [("s1", "script")]
    assert w.client.post("/api/waves/a/angles/1/approve").status_code == 409
    assert w.client.post("/api/waves/a/angles/3/reject").status_code == 409
    assert w.client.post("/api/waves/a/angles/9/approve").status_code == 404
    assert w.client.post("/api/waves/zz/angles/1/approve").status_code == 404


def test_run_new_flow(w, monkeypatch):
    waves.create_stub("theredriverr", "Topic here", [YT])
    wid = waves.list_waves()[0]["id"]
    seen, steps = [], []
    monkeypatch.setattr(waves, "gather_proofs", lambda urls, log=print: [{"platform": "youtube", "url": urls[0]}])

    def plan(wave, cfg=None):
        seen.append(("plan", waves.load(wid)["status"], wave["proofs"]))
    monkeypatch.setattr(waves, "plan_angles", plan)
    monkeypatch.setattr(waves, "learn_from_proofs", lambda wave, cfg, step=print: seen.append(("learn", wave["status"])))
    monkeypatch.setattr(waves, "start", lambda wid_, cfg: seen.append(("start", wid_)))
    out = waves.run_new({"params": {"wave": wid}}, {}, steps.append)
    assert out == {"wave": wid}
    assert seen == [("learn", "planning"), ("plan", "planning", [{"platform": "youtube", "url": YT}]), ("start", wid)]
    assert steps == ["Reading the proof reels", "Learning from the proof reels", "Planning the angles",
                     "Starting the stories"]


def test_run_new_failure(w, monkeypatch):
    waves.create_stub("theredriverr", "Topic here", [YT])
    wid = waves.list_waves()[0]["id"]

    def boom(urls, log=print):
        raise ValueError("no proof reel\ncould be read")
    monkeypatch.setattr(waves, "gather_proofs", boom)
    with pytest.raises(ValueError):
        waves.run_new({"params": {"wave": wid}}, {}, lambda s: None)
    got = waves.load(wid)
    assert got["status"] == "failed" and got["error"] == "no proof reel could be read"
