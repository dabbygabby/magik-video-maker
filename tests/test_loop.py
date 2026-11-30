"""The loop (Phase 5 of docs/kallaway-methods.md, reelgen/loop.py): a channel's usual, winners, own templates and their
remakes, and templates that wear out."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from reelgen import loop, templates, waves, weekly_plan
from reelgen.scoreboard import board, jobs, store
from reelgen.studio import server, tasks
from reelgen.studio.schemas import Task

CFG = dict(loop.DEFAULTS)


@pytest.fixture()
def root(tmp_path, monkeypatch):
    r = tmp_path / "root"
    (r / "library" / "channels").mkdir(parents=True)
    (r / "library" / "channels" / "speakez.json").write_text(json.dumps({"id": "speakez", "name": "SpeakEZ", "genre": "tech"}))
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(r))
    monkeypatch.setattr(templates, "ROOT", r / "library" / "templates")
    return r


def _post(cid, pid, viewers, sends, posted, story=None, yt=None):
    store.create_post(cid, {"id": pid, "title": pid, "posted_at": posted, "story": story, "youtube": {"id": yt}})
    rid = f"2026-11-{int(posted[8:10]):02d}_120000"
    path = store.ig_read_dir(cid, rid) / "read.json"
    read = store.read_json(path, {"id": rid, "recorded_at": f"{posted[:10]}T12:00:00", "reels": []})
    read["reels"].append({"key": pid, "post": pid, "viewers": viewers, "shares": sends})
    store.save_ig_read(cid, read)


def _story(root, sid, template=None, created="2026-11-01T10:00:00", archived=False):
    base = root / ("library/archive/stories" if archived else "work") / sid
    base.mkdir(parents=True, exist_ok=True)
    (base / "story.json").write_text(json.dumps({"title": sid.title(), "channel": "speakez", "created_at": created}))
    (base / "script.json").write_text(json.dumps({"parts": [{}], "room": {"template": template} if template else {}}))


def _template(tid, **extra):
    templates.save(tid, {"id": tid, "name": tid, "channels": ["speakez"], "told_by": "narrator", "beats": [{"role": "hook"}],
                         "hook": {"type": "rule"}, "made_at": "2026-11-01", **extra})


def _channel(root):
    """Six posts with 500+ viewers: usual 1.5 per 1,000; one 10-send winner, one 2-send reel that is high but could be
    luck, and one with too few viewers."""
    _post("speakez", "a", 1000, 1, "2026-11-01")
    _post("speakez", "b", 1000, 1, "2026-11-02")
    _post("speakez", "c", 1000, 2, "2026-11-03")
    _post("speakez", "d", 1000, 0, "2026-11-04")
    _post("speakez", "big", 1180, 10, "2026-11-05", yt="3-CyaZDmTY0")
    _post("speakez", "lucky", 500, 2, "2026-11-06")
    _post("speakez", "tiny", 150, 2, "2026-11-07")


def test_usual_and_states(root):
    _channel(root)
    sc = loop.channel_scores("speakez", CFG)
    assert sc["usual"] == {"per_1k": 1.5, "median": 1.5, "posts": 6}       # tiny is below 500 viewers
    st = {k: (v["state"], v["x"]) for k, v in sc["posts"].items()}
    assert st["big"] == ("winner", 5.6)
    assert st["lucky"] == ("above", 2.7)               # 2 sends: the lower bound doesn't beat the usual
    assert st["tiny"] == ("few", None) and st["d"] == ("below", 0.0) and st["c"] == ("usual", 1.3)


def test_usual_takes_the_newest_posts_and_a_floor(root):
    _channel(root)
    rows = loop._post_rows("speakez")
    assert loop.usual(rows, {**CFG, "usual_posts": 2})["median"] == pytest.approx(6.24, abs=0.01)   # lucky and big
    assert loop.usual(rows, {**CFG, "usual_floor_per_1k": 4})["per_1k"] == 4


def test_board_carries_the_loop(root):
    _channel(root)
    b = board.board("speakez")
    assert b["usual"]["per_1k"] == 1.5 and b["usual"]["remake_min_x"] == 2.5
    big = next(p for p in b["posts"] if p["id"] == "big")
    assert big["loop"]["state"] == "winner" and big["loop"]["link"] == "https://www.youtube.com/shorts/3-CyaZDmTY0"
    assert big["loop"]["own_template"] is None


def test_make_template_marks_it_own(root, monkeypatch):
    _channel(root)
    got = {}

    def fake_add(url, channels, cfg, step=print, own=None):
        got.update(url=url, channels=channels, own=own)
        _template("yt-3-CyaZDmTY0", own=True, from_post=own)
        return templates.load("yt-3-CyaZDmTY0")

    monkeypatch.setattr(templates, "add", fake_add)
    t = loop.make_template("speakez", "big", CFG, step=lambda s: None)
    assert got["url"] == "https://www.youtube.com/shorts/3-CyaZDmTY0" and got["channels"] == ["speakez"]
    assert got["own"]["x"] == 5.6 and got["own"]["posted_at"] == "2026-11-05" and got["own"]["state"] == "winner"
    assert t["own"] is True and loop.own_template_for("speakez", "big") == "yt-3-CyaZDmTY0"
    with pytest.raises(ValueError, match="no Instagram or YouTube link"):
        loop.make_template("speakez", "a", CFG)


def test_remake_waits_then_is_due_and_keeps_a_gap(root):
    t = {"id": "own1", "own": True, "from_post": {"posted_at": "2026-11-05", "x": 5.6}}
    assert loop.remake(t, [], CFG, "2026-12-01")["due"] is False
    m = loop.remake(t, [], CFG, "2027-01-04")
    assert m["due"] is True and m["from"] == "2027-01-04" and "5.6x usual" in m["text"]
    used = [{"made_at": "2027-01-05T10:00:00"}]
    assert loop.remake(t, used, CFG, "2027-01-10")["due"] is False        # within 14 days of its last use
    assert loop.remake(t, used, CFG, "2027-01-19")["due"] is True
    assert loop.remake({"id": "theirs"}, [], CFG)["own"] is False


def test_uses_join_stories_to_posts(root):
    _channel(root)
    _story(root, "s1", "tpl", created="2026-11-01T09:00:00", archived=True)
    _story(root, "s2", "tpl", created="2026-11-03T09:00:00")
    _story(root, "s3", "tpl", created="2026-11-20T09:00:00")      # written, not posted
    _story(root, "s4", None)
    store.update_post("speakez", "d", {"story": "s1"})
    store.update_post("speakez", "a", {"story": "s2"})
    idx = loop.uses_index(CFG)
    assert list(idx) == ["tpl"]
    rows = idx["tpl"]
    # in posting order (a went up on the 1st, d on the 4th), the unposted take last
    assert [(u["story"], u["posted"], u["x"]) for u in rows] == [("s2", True, 0.7), ("s1", True, 0.0), ("s3", False, None)]
    assert rows[1]["archived"] is True and rows[1]["post"]["id"] == "d"


def test_two_takes_below_usual_rest_a_template(root):
    below = [{"posted": True, "x": 0.4, "posted_at": "2026-11-10"}, {"posted": True, "x": 0.8, "posted_at": "2026-11-20"}]
    r = loop.rest(below, CFG, "2026-11-25")
    assert r["resting"] is True and r["until"] == "2026-12-20" and "0.4x, 0.8x" in r["text"]
    assert loop.rest(below, CFG, "2026-12-21")["resting"] is False                     # the rest is over
    assert loop.rest(below[:1], CFG, "2026-11-25")["resting"] is False                  # one take isn't two
    assert loop.rest([below[0], {"posted": True, "x": 1.2, "posted_at": "2026-11-20"}], CFG, "2026-11-25")["resting"] is False
    # unposted and unjudged takes don't break the run
    mixed = [below[0], {"posted": False, "x": None}, {"posted": True, "x": None}, below[1]]
    assert loop.rest(mixed, CFG, "2026-11-25")["resting"] is True
    assert loop.rest(below, {**CFG, "template_rest_after": 0}, "2026-11-25")["resting"] is False


def test_for_story_leaves_out_resting_and_early_remakes(root, monkeypatch):
    _template("free")
    _template("tired")
    _template("own-early", own=True, from_post={"posted_at": "2026-11-29"})
    monkeypatch.setattr(loop, "uses_index", lambda cfg=None: {"tired": [
        {"posted": True, "x": 0.2, "posted_at": "2099-01-01"}, {"posted": True, "x": 0.3, "posted_at": "2099-01-02"}]})
    assert {t["id"] for t in templates.for_story("speakez", "tech")} == {"free"}
    assert {t["id"] for t in templates.for_story("speakez", "tech", loop_filter=False)} == {"free", "tired", "own-early"}
    templates.delete("free")
    assert {t["id"] for t in templates.for_story("speakez", "tech")} == {"tired"}      # resting beats none, never early


def test_available_fails_open(monkeypatch):
    def boom(cfg=None):
        raise OSError("disk")
    monkeypatch.setattr(loop, "uses_index", boom)
    assert loop.available([{"id": "a"}]) == [{"id": "a"}] and loop.due_remakes([{"id": "a", "own": True}]) == []


def test_weekly_plan_asks_for_the_remake(root, monkeypatch):
    _template("own1", own=True, from_post={"posted_at": "2026-01-01", "x": 6.1})
    due = loop.due_remakes(templates.for_story("speakez", "tech"), CFG)
    assert [d["id"] for d in due] == ["own1"] and "6.1x usual" in due[0]["text"]
    text = loop.remake_text(due)
    assert "Due for a remake" in text and "`own1`" in text and loop.remake_text([]) == ""
    idea = {"day": 1, "title": "T", "premise": "p", "format": "story", "mechanic": "none", "hook_line": "h", "twist": "t",
            "end_question": "q?", "send_to": "s", "source_kind": "web", "source_ref": "r", "brief": "b", "why": "w",
            "template": "other"}
    ids = [f"t{d}" for d in range(1, 8)] + ["own1"]
    ideas = {"ideas": [{**idea, "day": d, "template": f"t{d}"} for d in range(1, 8)]}
    monkeypatch.setattr(weekly_plan, "idea_problems", lambda i, lang, genre: [])
    with pytest.raises(ValueError, match="own1 is our own winner due for a remake"):
        weekly_plan.validate_ideas(ideas, [], "english", "tech", template_ids=ids, remake_ids=["own1"])
    ideas["ideas"][0]["template"] = "own1"
    weekly_plan.validate_ideas(ideas, [], "english", "tech", template_ids=ids, remake_ids=["own1"])
    assert weekly_plan._new_idea({**idea, "template": "own1"}, 1, ["own1"])["remake"] is True
    assert weekly_plan._new_idea(idea, 1, ["own1"])["remake"] is False


def test_waves_ask_for_the_remake():
    angles = [{"n": 1, "template": "a"}, {"n": 2, "template": "b"}]
    with pytest.raises(ValueError, match="own1 is our own winner due for a remake"):
        waves.validate_angles({"angles": angles}, ["a", "b", "own1"], [], [], count=2, remake_ids=["own1"])
    with pytest.raises(ValueError) as e:
        waves.validate_angles({"angles": [*angles[:1], {"n": 2, "template": "own1"}]}, ["a", "b", "own1"], [], [],
                              count=2, remake_ids=["own1"])
    assert "due for a remake" not in str(e.value)


def test_template_route_and_task(root, monkeypatch):
    _channel(root)
    made = []
    monkeypatch.setattr(tasks, "create", lambda action, label, params, lib=None: made.append((action, params)) or Task(
        id="t1", action=action, label=label, status="queued", step="Waiting", created_at="2026-11-30T00:00:00"))
    c = TestClient(server.app)
    assert c.post("/api/scoreboard/speakez/posts/big/template").json()["action"] == "scoreboard_template"
    assert made == [("scoreboard_template", {"channel": "speakez", "post": "big"})]
    assert c.post("/api/scoreboard/speakez/posts/a/template").status_code == 400
    assert c.post("/api/scoreboard/speakez/posts/nope/template").status_code == 404
    monkeypatch.setattr(loop, "make_template", lambda cid, pid, cfg, step: {"id": f"yt-{pid}"})
    assert jobs.run_template_task({"params": {"channel": "speakez", "post": "big"}}, {}, print) == {"kind": "template", "id": "yt-big"}


def test_templates_api_shows_uses_and_rest(root):
    _channel(root)
    _template("tpl")
    _template("own1", own=True, from_post={"posted_at": "2026-11-05", "x": 5.6})
    _story(root, "s1", "tpl")
    _story(root, "s2", "tpl")
    store.update_post("speakez", "d", {"story": "s1", "posted_at": "2099-01-01"})
    store.update_post("speakez", "a", {"story": "s2", "posted_at": "2099-01-02"})
    c = TestClient(server.app)
    rows = {t["id"]: t["loop"] for t in c.get("/api/templates").json()}
    assert rows["tpl"]["takes"] == 2 and rows["tpl"]["posted"] == 2 and rows["tpl"]["rest"]["resting"] is True
    assert rows["tpl"]["available"] is False and [u["story"] for u in rows["tpl"]["uses"]] == ["s1", "s2"]
    assert rows["own1"]["remake"]["own"] is True and rows["own1"]["remake"]["from"] == "2027-01-04"
    assert c.get("/api/templates/tpl").json()["loop"]["mean_x"] == 0.35


def test_pull_is_graded_against_the_post(root):
    _channel(root)
    for sid, level, pid in (("s1", "everyone", "big"), ("s2", "niche", "d"), ("s3", "most", "c")):
        _story(root, sid, "tpl")
        script = json.loads((root / "work" / sid / "script.json").read_text())
        script["room"]["pull"] = {"level": level, "why": "who"}
        (root / "work" / sid / "script.json").write_text(json.dumps(script))
        store.update_post("speakez", pid, {"story": sid})
    raw = json.loads((root / "work" / "s3" / "story.json").read_text())
    _story(root, "s4")                                      # a weekly idea's pull, no take's
    raw4 = json.loads((root / "work" / "s4" / "story.json").read_text())
    (root / "work" / "s4" / "story.json").write_text(json.dumps({**raw4, "idea_pull": {"level": "niche", "why": "w"}}))
    store.update_post("speakez", "a", {"story": "s4"})
    assert raw["title"] == "S3" and store.story("s4")["pull"]["level"] == "niche"
    rep = loop.pull_report("speakez", CFG, "2026-11-12")      # big (posted the 5th) is 7 days old, the rest older
    by = {lv["level"]: lv for lv in rep["levels"]}
    assert by["everyone"] == {"level": "everyone", "takes": 1, "mean_x": 5.6, "median_x": 5.6}
    assert by["niche"]["takes"] == 2 and by["niche"]["mean_x"] == 0.35 and by["most"]["takes"] == 1
    assert loop.pull_report("speakez", CFG, "2026-11-09")["waiting"] == 3     # only a (the 1st) is old enough
    assert board.board("speakez")["pull"]["after_days"] == 7


def test_takes_check_their_pull():
    from reelgen.room import takes
    assert takes.pull_problems(None) == []
    assert takes.pull_problems({"level": "most", "why": "families"}) == []
    assert takes.pull_problems({"level": "all", "why": "x"}) == ["pull.level must be everyone, most or niche"]
    assert takes.pull_problems({"level": "niche", "why": " "}) == ["pull.why is empty"]
    assert takes.T_SCHEMA["properties"]["takes"]["items"]["required"][-3:] == ["pull", "template", "map"]
    assert "pull" in waves.schema()["properties"]["angles"]["items"]["required"]
    assert "pull" in weekly_plan.schema()["properties"]["ideas"]["items"]["required"]


def test_prompts_ask_for_the_pull():
    from reelgen.config import ROOT
    for name in ("room_takes", "room_t_takes", "plan_week", "wave_angles"):
        assert '`pull`: who in this channel' in (ROOT / "prompts" / f"{name}.md").read_text(), name


def test_news_ideas_are_ranked_by_being_first():
    week = "2026-11-30"
    assert weekly_plan.first_problems(None) == ["first is missing: when the story broke and who already covered it"]
    assert weekly_plan.first_problems({"broke": "28 Nov", "covered_by": -1, "why": ""}) == [
        "first.broke must be the date the story broke, like 2026-11-28",
        "first.covered_by must be a whole number, 0 or more", "first.why is empty"]
    new = {"broke": "2026-11-29", "covered_by": 0, "rivals": "none found", "why": "w"}
    old = {"broke": "2026-11-20", "covered_by": 5, "rivals": "many", "why": "w"}
    mid = {"broke": "2026-11-28", "covered_by": 2, "rivals": "two", "why": "w"}
    assert weekly_plan.first_score(new, week) > weekly_plan.first_score(mid, week) > weekly_plan.first_score(old, week)
    ranked = weekly_plan.rank_first([{"day": 1, "title": "old", "first": old}, {"day": 2, "title": "mid", "first": mid},
                                     {"day": 3, "title": "new", "first": new}], week)
    assert [(i["day"], i["title"]) for i in ranked] == [(1, "new"), (2, "mid"), (3, "old")]
    assert ranked[0]["first"]["score"] == weekly_plan.first_score(new, week)
    assert "first" in weekly_plan.schema(genre="news")["properties"]["ideas"]["items"]["required"]
    assert "first" not in weekly_plan.schema(genre="horror")["properties"]["ideas"]["items"]["properties"]
    assert "Being first" in weekly_plan.first_text("news") and weekly_plan.first_text("horror") == ""
    assert weekly_plan._new_idea({**{k: "x" for k in ("title", "premise", "format", "mechanic", "hook_line", "twist",
                                                      "end_question", "send_to", "source_kind", "source_ref", "brief",
                                                      "why")}, "day": 1, "template": "", "first": new}, 1)["first"] == new
