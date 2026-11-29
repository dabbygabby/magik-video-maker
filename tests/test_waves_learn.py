"""Waves x analysts: learning from the proofs, the plan's new variables, the read-back and the detail fields."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_studio_stories import env  # noqa: F401 - fixture
from test_waves import PROOFS, TIDS, TOP, FakeLLM, ch, good_angles  # noqa: F401 - fixtures

from reelgen import analysts, learnings, templates, waves
from reelgen.studio import readback, stories, tasks

LOW = "https://www.instagram.com/reel/XyZ123/"
URL_A, URL_B, URL_C = ("https://www.youtube.com/shorts/" + c * 11 for c in "ABC")


def proof(url, x, views=1000):
    return {"platform": "youtube", "url": url, "title": url[-3:], "views": views, "x_usual": x}


@pytest.fixture()
def lw(ch, monkeypatch):  # noqa: F811
    added = []

    def add(url, chans, cfg, step=print):
        if "BBB" in url:
            raise RuntimeError("download broke")
        added.append(url)
        return {"id": waves._template_id(url)}
    monkeypatch.setattr(templates, "add", add)
    monkeypatch.setattr(analysts, "load", lambda tid: {})
    return SimpleNamespace(added=added, mp=monkeypatch)


def wave_of(*proofs):
    w = {"id": "w1", "channel": "red", "topic": "t", "proofs": list(proofs), "angles": [], "status": "planning"}
    waves.save(w)
    return w


CFG = {"wave_templates": 2, "wave_template_min_x": 3, "analysts_on": True}


def test_picks_biggest_x_over_min_and_caps(lw):
    w = wave_of(proof(URL_A, 5), proof(URL_C, 9), proof(LOW, 4), proof("https://www.youtube.com/shorts/DDDDDDDDDDD", 1.5))
    rows = waves.learn_from_proofs(w, CFG)
    assert [r["id"] for r in rows] == ["yt-CCCCCCCCCCC", "yt-AAAAAAAAAAA"] and {r["status"] for r in rows} == {"added"}
    assert waves.load("w1")["templates"] == rows


def test_falls_back_to_biggest(lw):
    w = wave_of(proof(URL_A, 1.2, 50), proof(URL_C, None, 900))
    rows = waves.learn_from_proofs(w, CFG)
    assert [r["id"] for r in rows] == ["yt-AAAAAAAAAAA"]  # biggest = highest x, then views


def test_existed_added_failed(lw):
    lw.mp.setattr(analysts, "load", lambda tid: {"hook": {}} if tid == "yt-AAAAAAAAAAA" else {})
    w = wave_of(proof(URL_A, 9), proof("https://www.youtube.com/shorts/BBBBBBBBBBB", 8), proof(URL_C, 7))
    rows = waves.learn_from_proofs(w, {**CFG, "wave_templates": 3})
    assert [r["status"] for r in rows] == ["existed", "failed", "added"]
    assert "download broke" in rows[1]["error"] and lw.added == [URL_C]


def test_analysts_off(lw):
    w = wave_of(proof(URL_A, 9))
    assert waves.learn_from_proofs(w, {**CFG, "analysts_on": False}) == [] and lw.added == []
    assert "templates" not in waves.load("w1")


def test_plan_angles_variables_and_angle_one_template(ch, monkeypatch):
    tops = [proof(TOP, 12.5, 100000)]
    wave = {"id": "w2", "channel": "red", "topic": "t", "proofs": tops, "angles": [], "status": "proofs",
            "templates": [{"id": "yt-AAAAAAAAAAA", "status": "added"}]}
    monkeypatch.setattr(templates, "load", lambda tid: {"id": tid, "name": "Mine", "duration_s": 30})
    monkeypatch.setattr(analysts, "load", lambda tid: {"hook": {"details": {"mechanism": "a cold open"},
                                                                  "must_keep": ["keep a"]}} if tid == "yt-AAAAAAAAAAA" else {})
    monkeypatch.setattr(learnings, "for_writer", lambda g, c, cfg=None: "LESSON ONE")
    seen = {}

    class L(FakeLLM):
        def ask(self, name, variables, schema=None, validate=None, **kw):
            seen.update(variables)
            data = {"angles": good_angles()}
            data["angles"][0]["template"] = "yt-AAAAAAAAAAA"
            for i, a in enumerate(data["angles"][1:], 1):
                a["template"] = TIDS[i]
            validate(data)
            return data
    out = waves.plan_angles(wave, llm=L(), cfg={"room_model_write": "m"})
    assert out["angles"][0]["template"] == "yt-AAAAAAAAAAA"
    assert "yt-AAAAAAAAAAA" in seen["templates"].splitlines()[0]
    assert "Analysts: hook - a cold open; must keep - keep a" in seen["templates"]
    assert seen["learnings"].startswith("## What winning reels") and "LESSON ONE" in seen["learnings"]
    with pytest.raises(ValueError, match="must be \"yt-AAAAAAAAAAA\""):
        waves.validate_angles({"angles": good_angles()}, TIDS + ["yt-AAAAAAAAAAA"], tops, [], top_template="yt-AAAAAAAAAAA")


def test_run_new_learns_before_planning(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    waves.save({"id": "w", "channel": "c", "topic": "t", "proof_urls": [TOP], "proofs": [], "angles": [], "status": "reading"})
    order = []
    monkeypatch.setattr(waves, "gather_proofs", lambda urls, log=print: (order.append("gather"), PROOFS)[1])
    monkeypatch.setattr(waves, "learn_from_proofs", lambda wave, cfg, step=print: order.append("learn"))
    monkeypatch.setattr(waves, "plan_angles", lambda wave, cfg=None: order.append("plan"))
    monkeypatch.setattr(waves, "start", lambda wid, cfg: order.append("start"))
    waves.run_new({"params": {"wave": "w"}}, {}, lambda s: None)
    assert order == ["gather", "learn", "plan", "start"]


def test_check_making_queues_readback_once(env, monkeypatch):  # noqa: F811
    from reelgen.studio import make_run
    monkeypatch.setattr(stories, "WORK", env / "work")
    created = []
    monkeypatch.setattr(tasks, "create", lambda a, l, p, lib=None: (created.append((a, l, p)), SimpleNamespace(id="rb1"))[1])
    monkeypatch.setattr(make_run, "read_run", lambda sid: {"status": "done", "task_id": None, "seconds": 3})
    monkeypatch.setattr(waves, "load_config", lambda: {"readback_after_make": True, "analysts_on": True})
    a = {"n": 1, "story_id": "s1", "title": "T", "status": "making", "times": {},
         "make": {"status": "running", "task": "m1", "node": None, "seconds": None, "error": None, "video": None}}
    waves._check_making(a, lambda s: None)
    a["status"] = "making"
    waves._check_making(a, lambda s: None)
    assert created == [("story_readback", "Read back · T", {"story": "s1"})] and a["readback_task"] == "rb1"


def test_check_making_no_readback_when_off(env, monkeypatch):  # noqa: F811
    from reelgen.studio import make_run
    monkeypatch.setattr(stories, "WORK", env / "work")
    monkeypatch.setattr(tasks, "create", lambda *a, **k: pytest.fail("no task"))
    monkeypatch.setattr(make_run, "read_run", lambda sid: {"status": "done", "task_id": None})
    monkeypatch.setattr(waves, "load_config", lambda: {"readback_after_make": False, "analysts_on": True})
    a = {"n": 1, "story_id": "s1", "title": "T", "status": "making", "times": {}, "make": {"status": "running", "task": "m1"}}
    waves._check_making(a, lambda s: None)
    assert a["status"] == "made" and "readback_task" not in a


def test_readback_compare_and_detail(env, monkeypatch):  # noqa: F811
    from reelgen import job
    work = env / "work"
    monkeypatch.setattr(job, "WORK", work)
    (work / "s1").mkdir(parents=True)
    (work / "s1-p1" / "analysis").mkdir(parents=True)
    (work / "s1" / "script.json").write_text(json.dumps({"room": {"template": "tpl1", "picture_score": 8}}))
    (work / "s1" / "story.json").write_text(json.dumps({"channel": "red", "kind": {"genre": "horror"}, "length_s": 30}))
    (work / "s1" / "room").mkdir()
    (work / "s1" / "room" / "room.json").write_text(json.dumps(
        {"best": 1, "rounds": [{"analysts": {"hook": 1}}, {"analysts": {"hook": 7, "script": 5.5, "cta": 4}}]}))
    monkeypatch.setattr(analysts, "load", lambda where: {"hook": {"k": 1}, "cta": {"k": 2}})
    monkeypatch.setattr(learnings, "for_grader", lambda g, k, c, cfg=None: f"L-{k}")
    monkeypatch.setattr(templates, "load", lambda tid: {"id": tid, "name": "N", "duration_s": 30, "genre": "horror"})
    calls = []

    def grade(kind, draft, analyses, learn, story_t, length_t, cfg, ldir):
        calls.append((kind, draft, learn))
        return {"score": 6.5 if kind == "hook" else 8, "kind": kind}
    monkeypatch.setattr(analysts, "grade", grade)
    monkeypatch.setattr(analysts, "writer_text", lambda a: "TXT")
    from reelgen.room import analyst_room
    monkeypatch.setattr(analyst_room, "analyses_of", lambda tid, cfg: {"hook": {}, "cta": {}})
    out = readback.compare("s1", {})
    assert out["template"] == "tpl1" and {k: g["score"] for k, g in out["grades"].items()} == {"hook": 6.5, "cta": 8}
    assert calls[0][1].startswith("OUR MADE REEL") and calls[0][2] == "L-hook"
    saved = json.loads((work / "s1-p1" / "analysis" / "readback.json").read_text())
    assert saved["grades"]["cta"]["score"] == 8 and "made_at" in saved

    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    wave = {"id": "w", "channel": "c", "topic": "t", "proofs": [], "status": "writing",
            "templates": [{"id": "tpl1", "url": "u", "x_usual": 4, "views": 9, "status": "added", "error": None}],
            "angles": [{"n": 1, "title": "T", "story_id": "s1", "status": "made"}, {"n": 2, "title": "U", "story_id": None}]}
    d = waves.detail(wave)
    assert d["templates"][0]["name"] == "N"
    assert d["angles"][0]["scores"] == {"hook": 7, "script": 5.5, "cta": 4, "picture": 8}
    assert d["angles"][0]["readback"] == {"hook": 6.5, "cta": 8}
    assert d["angles"][1]["scores"] is None and d["angles"][1]["readback"] is None
