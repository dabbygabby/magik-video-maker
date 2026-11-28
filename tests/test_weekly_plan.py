"""Weekly plan: inputs, format slots, validation, storage, approve/reject/replace, API (LLM stubbed, no network)."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import channels, templates, weekly_plan
from reelgen.studio import server, stories, tasks

BRIEF = " ".join(["word"] * 130)
WEEK = "2026-11-23"


def mk_channel(cid="theredriverr", genre="horror", language="hinglish"):
    return channels.validate({"id": cid, "name": "Red Riverr", "genre": genre, "language": language,
                              "defaults": {"look": "dark_storybook"}}, cid)


@pytest.fixture()
def ch(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(weekly_plan, "PLANS", env / "library" / "channel_plans")
    monkeypatch.setattr(templates, "ROOT", env / "library" / "templates")   # the real library's templates stay out
    (env / "library" / "channels").mkdir(parents=True)
    c = mk_channel()
    (env / "library" / "channels" / "theredriverr.json").write_text(json.dumps(c))
    return c


def idea(day, fmt="story", mech="none", **kw):
    return {"day": day, "title": f"Idea {day}", "premise": "A premise.", "format": fmt, "mechanic": mech,
            "hook_line": "Raat ko kuch hua", "twist": "It was him", "end_question": "Tumhare gaon mein?",
            "send_to": "Your friend who walks home late", "source_kind": "web", "source_ref": "https://x.y",
            "brief": BRIEF, "why": "Shared fear", **kw}


HORROR_WEEK = [("story", "none"), ("story", "none"), ("list", "none"), ("list", "none"), ("story", "pov_choice"),
               ("story", "spot_it"), ("story", "comments_decide")]


def good_ideas(pairs=HORROR_WEEK):
    return [idea(i + 1, f, m) for i, (f, m) in enumerate(pairs)]


class FakeLLM:
    def __init__(self, ideas):
        self.ideas, self.calls = ideas, []

    def ask(self, name, variables, schema=None, validate=None, **kw):
        self.calls.append((name, variables, kw))
        data = {"ideas": self.ideas}
        if validate:
            validate(data)
        return data


def stub(monkeypatch, ideas):
    f = FakeLLM(ideas)
    monkeypatch.setattr(weekly_plan, "_llm", lambda cid: f)
    monkeypatch.setattr(weekly_plan, "load_config", lambda: {"model_default": "m"})
    return f


def write_reel(runs, rid, genre, views=0, topic="a haunted well"):
    d = runs / rid
    (d / "vault").mkdir(parents=True)
    (d / "anatomy.json").write_text(json.dumps({"format": "story", "production": "animation",
                                                "read": {"genre": genre, "topic": topic, "hook": {"said": "Raat ko"},
                                                         "format_detail": "x " * 200}}))
    (d / "vault" / "reel.json").write_text(json.dumps({"views": views}))


def test_week_start():
    assert weekly_plan.week_start(date(2026, 11, 26)) == WEEK
    assert weekly_plan.week_start(date(2026, 11, 23)) == WEEK
    assert weekly_plan.week_start(date(2026, 11, 29)) == WEEK


def test_study_winners_by_genre_ranked(tmp_path):
    runs, db = tmp_path / "runs", tmp_path / "g.db"
    write_reel(runs, "reel-001", "horror", views=10)
    write_reel(runs, "reel-002", "horror", views=5)
    write_reel(runs, "reel-003", "tech", views=999)
    write_reel(runs, "reel-004", "horror", views=1)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE reels(id TEXT, share_rate REAL, views INT)")
    con.executemany("INSERT INTO reels VALUES(?,?,?)", [("reel-001", 0.001, 10), ("reel-002", 0.01, 5), ("reel-004", 0.01, 50)])
    con.commit()
    con.close()
    got = weekly_plan.study_winners("horror", runs=runs, db=db)
    assert [r["id"] for r in got] == ["reel-004", "reel-002", "reel-001"]
    assert len(got[0]["summary"].split()) <= 85 and "a haunted well" in got[0]["summary"]
    assert [r["id"] for r in weekly_plan.study_winners("horror", limit=1, runs=runs, db=tmp_path / "none.db")] == ["reel-001"]
    assert [r["id"] for r in weekly_plan.study_winners("tech", runs=runs, db=db)] == ["reel-003"]


def test_creator_sources_skip_used(ch, env):
    inp = env / "input"
    (inp / "other.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHello there friend\n")
    srcs = weekly_plan.creator_sources("theredriverr")
    assert {s["name"] for s in srcs} == {"talk.srt", "other.srt"} and "Hello there friend" in next(s["text"] for s in srcs if s["name"] == "other.srt")
    s = stories.create_story(stories.CreateStoryRequest(title="T", look="dark_storybook", parts=1, writer="classic",
                                                         channel="theredriverr", source={"kind": "transcript", "transcript": "input/talk.srt"}))
    assert s.id
    assert [x["name"] for x in weekly_plan.creator_sources("theredriverr")] == ["other.srt"]


def test_viewer_stories(ch):
    a = weekly_plan.add_viewer_story("theredriverr", "My village had a well that sang at night.")
    b = weekly_plan.add_viewer_story("theredriverr", "Another long enough viewer story text here.")
    assert (a["n"], b["n"]) == (1, 2) and len(weekly_plan.list_viewer_stories("theredriverr")) == 2
    with pytest.raises(ValueError):
        weekly_plan.add_viewer_story("theredriverr", "short")
    g = weekly_plan.gather("theredriverr", WEEK, runs=None)
    assert len(g["viewers"]) == 2


def test_format_slots_cover_and_max_two(ch):
    slots = weekly_plan.format_slots("theredriverr", "horror")
    assert sum(s["count"] for s in slots) == 7 and all(1 <= s["count"] <= 2 for s in slots) and len(slots) == 5
    assert [s["count"] for s in slots] == [2, 2, 1, 1, 1]   # no history: slot order breaks ties
    tech = weekly_plan.format_slots("theredriverr", "tech")
    assert len(tech) == 4 and sum(s["count"] for s in tech) == 7 and max(s["count"] for s in tech) == 2
    assert sum(s["count"] for s in weekly_plan.format_slots("theredriverr", "unknown_genre")) == 7


def test_format_slots_prefer_least_used(ch):
    prior = {"channel": "theredriverr", "week": "2026-11-16", "made_at": "", "model": "m",
             "ideas": [{**weekly_plan._new_idea(idea(i + 1, f, m), i + 1)} for i, (f, m) in enumerate(HORROR_WEEK)]}
    weekly_plan._save(prior)
    slots = {s["key"]: s["count"] for s in weekly_plan.format_slots("theredriverr", "horror")}
    assert slots["story_share"] == 1 and slots["rules_list"] == 1   # the two used twice last week get the single slot
    assert sorted(slots.values()) == [1, 1, 1, 2, 2]


def test_validation_errors():
    slots = [{**s, "options": [list(o) for o in s["options"]], "count": c}
             for s, c in zip(weekly_plan.slots_for("horror"), [2, 2, 1, 1, 1])]

    def run(ideas):
        weekly_plan.validate_ideas({"ideas": ideas}, slots, "hinglish", "horror")

    run(good_ideas())
    with pytest.raises(ValueError, match="exactly 7"):
        run(good_ideas()[:6])
    bad = good_ideas()
    bad[1]["day"] = 1
    with pytest.raises(ValueError, match="days"):
        run(bad)
    bad = good_ideas()
    bad[0]["brief"] = "too short"
    with pytest.raises(ValueError, match="at least 120"):
        run(bad)
    bad = good_ideas()
    bad[0]["hook_line"] = "रात को"
    with pytest.raises(ValueError, match="Devanagari"):
        run(bad)
    with pytest.raises(ValueError, match="Spot it|test format|needs"):
        run(good_ideas([("story", "none")] * 7))
    with pytest.raises(ValueError, match="not one of"):
        run(good_ideas([("demo", "none")] + HORROR_WEEK[1:]))


def test_make_plan_stores(ch, monkeypatch, tmp_path):
    f = stub(monkeypatch, good_ideas())
    plan = weekly_plan.make_plan("theredriverr", WEEK, runs=tmp_path / "runs", db=tmp_path / "x.db")
    assert plan["week"] == WEEK and len(plan["ideas"]) == 7 and plan["ideas"][0]["status"] == "proposed" and plan["ideas"][0]["story_id"] is None
    assert weekly_plan.get_plan("theredriverr", WEEK)["ideas"][2]["n"] == 3
    name, variables, kw = f.calls[0]
    assert name == "plan_week" and kw["web"] is True and "Hinglish" in variables["language_rules"] and "2 x" in variables["format_slots"]
    assert (weekly_plan.PLANS / "theredriverr" / f"{WEEK}.json").is_file()
    wrong = good_ideas([("story", "none")] * 7)
    stub(monkeypatch, wrong)
    with pytest.raises(ValueError):
        weekly_plan.make_plan("theredriverr", "2026-11-30")


def test_approve_creates_story(ch, monkeypatch, tmp_path):
    stub(monkeypatch, good_ideas())
    weekly_plan.make_plan("theredriverr", WEEK, runs=tmp_path / "r", db=tmp_path / "x.db")
    sid = weekly_plan.approve("theredriverr", WEEK, 5, {"title": "Edited"})
    raw = stories.load_raw(sid)
    assert raw["channel"] == "theredriverr" and raw["kind"]["format"] == "story" and raw["mechanic"] == "pov_choice"
    assert raw["title"] == "Edited" and raw["source"]["kind"] == "brief" and raw["source"]["brief"] == BRIEF
    assert raw["writer"] == "room" and raw["parts"] == 1 and raw["language"] == "hinglish" and raw["telling"] == "A premise."
    p = weekly_plan.get_plan("theredriverr", WEEK)
    assert p["ideas"][4]["status"] == "approved" and p["ideas"][4]["story_id"] == sid
    with pytest.raises(ValueError, match="already"):
        weekly_plan.approve("theredriverr", WEEK, 5)
    with pytest.raises(ValueError, match="already"):
        weekly_plan.reject("theredriverr", WEEK, 5)


def test_approve_needs_look_and_marks_viewer(ch, monkeypatch, tmp_path):
    items = good_ideas()
    items[0].update(source_kind="viewer", source_ref="1")
    stub(monkeypatch, items)
    weekly_plan.make_plan("theredriverr", WEEK, runs=tmp_path / "r", db=tmp_path / "x.db")
    weekly_plan.add_viewer_story("theredriverr", "My village had a well that sang at night.")
    weekly_plan.approve("theredriverr", WEEK, 1)
    assert weekly_plan.list_viewer_stories("theredriverr")[0]["used"] is True
    c = json.loads((channels.DIR / "theredriverr.json").read_text())
    c["defaults"]["look"] = None
    (channels.DIR / "theredriverr.json").write_text(json.dumps(c))
    with pytest.raises(ValueError, match="no look"):
        weekly_plan.approve("theredriverr", WEEK, 2)


def test_reject_and_replace(ch, monkeypatch, tmp_path):
    stub(monkeypatch, good_ideas())
    weekly_plan.make_plan("theredriverr", WEEK, runs=tmp_path / "r", db=tmp_path / "x.db")
    assert weekly_plan.reject("theredriverr", WEEK, 3)["status"] == "rejected"
    f = stub(monkeypatch, [idea(1, "list", "none", title="Fresh rules")])
    new = weekly_plan.replace("theredriverr", WEEK, 4, runs=tmp_path / "r", db=tmp_path / "x.db")
    assert new["title"] == "Fresh rules" and new["day"] == 4 and new["n"] == 4 and new["status"] == "proposed"
    assert weekly_plan.get_plan("theredriverr", WEEK)["ideas"][3]["title"] == "Fresh rules"
    assert "Idea 1" in f.calls[0][1]["recent_titles"]
    stub(monkeypatch, [idea(1, "story", "spot_it")])
    with pytest.raises(ValueError):
        weekly_plan.replace("theredriverr", WEEK, 4, runs=tmp_path / "r", db=tmp_path / "x.db")


def test_api(ch, monkeypatch, tmp_path):
    stub(monkeypatch, good_ideas())
    weekly_plan.make_plan("theredriverr", WEEK, runs=tmp_path / "r", db=tmp_path / "x.db")
    c = TestClient(server.app)
    body = c.get("/api/channels/theredriverr/plans").json()
    assert body["plans"][0]["week"] == WEEK and sum(m["count"] for m in body["plans"][0]["mix"]) == 7
    assert c.get(f"/api/channels/theredriverr/plans/{WEEK}").json()["ideas"][0]["n"] == 1
    assert c.get("/api/channels/theredriverr/plans/2020-01-06").status_code == 404
    assert c.get("/api/channels/nope/plans").status_code == 404
    r = c.post(f"/api/channels/theredriverr/plans/{WEEK}/ideas/2/approve", json={"title": "Mine"})
    assert r.status_code == 200 and stories.load_raw(r.json()["story_id"])["title"] == "Mine"
    assert c.post(f"/api/channels/theredriverr/plans/{WEEK}/ideas/2/approve").status_code == 400
    assert c.post(f"/api/channels/theredriverr/plans/{WEEK}/ideas/9/reject").status_code == 404
    assert c.post(f"/api/channels/theredriverr/plans/{WEEK}/ideas/3/reject").json()["status"] == "rejected"
    t = c.post("/api/channels/theredriverr/plans").json()
    assert t["action"] == "weekly_plan" and t["label"] == "Weekly plan · Red Riverr"
    t = c.post(f"/api/channels/theredriverr/plans/{WEEK}/ideas/4/replace").json()
    assert t["action"] == "weekly_plan_replace" and tasks.read_raw(t["id"])["params"]["n"] == 4
    assert c.post("/api/channels/theredriverr/viewer-stories", json={"text": "x"}).status_code == 400
    assert c.post("/api/channels/theredriverr/viewer-stories", json={"text": "A story that is long enough."}).json()["n"] == 1
    assert len(c.get("/api/channels/theredriverr/viewer-stories").json()) == 1


def test_reels_made_outside_the_studio_count_as_made(tmp_path, monkeypatch):
    """A terminal series (work/<story>/script.json, no story.json) is already made: its title and logline join the
    do-not-repeat list and its source transcript is not offered again (a first real plan retold two posted reels)."""
    import json as _json
    from reelgen import weekly_plan as w
    from reelgen.studio import stories
    (tmp_path / "lodge").mkdir()
    (tmp_path / "lodge" / "script.json").write_text(_json.dumps(
        {"title": "Kohre Wala Lodge", "logline": "Three friends stuck in Nainital fog",
         "source": {"transcript": "input/uttarakhand.srt"}}))
    (tmp_path / "studio-one").mkdir()
    (tmp_path / "studio-one" / "script.json").write_text(_json.dumps({"title": "A studio story"}))
    (tmp_path / "studio-one" / "story.json").write_text("{}")
    monkeypatch.setattr(stories, "WORK", tmp_path)
    made = w.made_before()
    assert [m["title"] for m in made] == ["Kohre Wala Lodge"]
    assert made[0]["transcript"] == "input/uttarakhand.srt"


def test_a_removed_story_is_still_known_as_made(tmp_path, monkeypatch):
    """Stories removed from the studio keep their words in library/archive/stories/: a removed studio story of the
    channel and a removed terminal series still count as made, and one that is also live is not counted twice."""
    import json as _json
    from reelgen import channels as ch_mod
    from reelgen import weekly_plan as w
    from reelgen.studio import stories
    work, arch = tmp_path / "work", tmp_path / "library" / "archive" / "stories"
    for d in (work / "live", arch / "namak", arch / "other-channel", arch / "lodge", arch / "live", arch / "namak-p1"):
        d.mkdir(parents=True)
    (work / "live" / "story.json").write_text(_json.dumps({"id": "live", "title": "Live one", "channel": "red"}))
    (arch / "live" / "story.json").write_text(_json.dumps({"id": "live", "title": "Live one (old copy)", "channel": "red"}))
    (arch / "namak" / "story.json").write_text(_json.dumps(
        {"id": "namak", "title": "Namak", "channel": "red", "source": {"transcript": "input/a.srt"}}))
    (arch / "namak" / "script.json").write_text(_json.dumps({"title": "Namak"}))
    (arch / "other-channel" / "story.json").write_text(_json.dumps({"id": "other-channel", "title": "Elsewhere", "channel": "blue"}))
    (arch / "lodge" / "script.json").write_text(_json.dumps(
        {"title": "Kohre Wala Lodge", "logline": "Fog", "source": {"transcript": "input/u.srt"}}))
    (arch / "namak-p1" / "bible.json").write_text("{}")
    monkeypatch.setattr(stories, "WORK", work)
    monkeypatch.setattr(ch_mod, "stories_using", lambda cid: ["live"] if cid == "red" else [])
    assert stories.archive_dir() == arch
    assert [s["title"] for s in w._channel_stories("red")] == ["Live one", "Namak"]
    assert [m["title"] for m in w.made_before()] == ["Kohre Wala Lodge"]
    assert w.made_before()[0]["transcript"] == "input/u.srt"


# ------------------------------------------------------------------------------------------- on templates (0048)

def mk_template(tid, channel="theredriverr"):
    t = {"id": tid, "name": f"T {tid}", "account": "acct", "channels": [channel], "genre": "horror", "language": "hindi",
         "told_by": "first_person", "duration_s": 60.0, "stats": {"likes": 1000, "comments": 50, "views": None},
         "hook": {"type": "belief", "shape": "a belief and its rule", "first_picture": "a dog", "card": ""},
         "premise": "a belief", "want": "safety", "beats": [{"t0": 0, "t1": 5, "role": "hook", "shape": "x"}], "ending": {"type": "hook_turned", "shape": "it happens"},
         "ask": {"kind": "none", "shape": "", "text": ""}, "why_it_works": ["one rule"], "transcript": []}
    templates.save(tid, t)
    return t


def template_ideas(ids):
    return [idea(i + 1, "list", "spot_it", template=ids[i % len(ids)]) for i in range(7)]


def test_template_week_names_a_template_per_idea(ch, monkeypatch):
    ids = [mk_template(f"ig-t{k}")["id"] for k in range(4)]
    f = stub(monkeypatch, template_ideas(ids))
    plan = weekly_plan.make_plan("theredriverr", WEEK)
    text = f.calls[0][1]["format_slots"]
    assert "writes every story on a template" in text and all(i in text for i in ids)
    assert [i["template"] for i in plan["ideas"]] == [ids[k % 4] for k in range(7)]
    assert all(i["format"] == "story" and i["mechanic"] == "none" for i in plan["ideas"])   # the skeleton carries them


def test_template_week_limits_each_template(ch, monkeypatch):
    ids = [mk_template(f"ig-t{k}")["id"] for k in range(4)]
    with pytest.raises(ValueError, match="at most 2 times"):
        weekly_plan.validate_ideas({"ideas": [idea(i + 1, template=ids[0] if i < 3 else ids[i % 4]) for i in range(7)]},
                                   [], "hinglish", "horror", template_ids=ids)
    with pytest.raises(ValueError, match="not one of"):
        weekly_plan.validate_ideas({"ideas": [idea(i + 1, template="ig-nope") for i in range(7)]}, [], "hinglish",
                                   "horror", template_ids=ids)
    with pytest.raises(ValueError, match="no templates"):
        weekly_plan.validate_ideas({"ideas": [idea(i + 1, f, m, template="ig-t0") for i, (f, m) in enumerate(HORROR_WEEK)]},
                                   weekly_plan.format_slots("theredriverr", "horror"), "hinglish", "horror")


def test_approving_a_template_idea_forces_its_template(ch, monkeypatch):
    ids = [mk_template(f"ig-t{k}")["id"] for k in range(4)]
    stub(monkeypatch, template_ideas(ids))
    weekly_plan.make_plan("theredriverr", WEEK)
    sid = weekly_plan.approve("theredriverr", WEEK, 2)
    raw = stories.load_raw(sid)
    assert raw.get("from_templates") is True and raw.get("template") == ids[1]
