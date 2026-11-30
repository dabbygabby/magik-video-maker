"""A reel's goal, asks and pace (reelgen/asks.py, ADR 0054): channel keys, kinds, stories, the API, the helpers."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import asks, channels, rulebook
from reelgen.studio import server, stories
from reelgen.studio.schemas import ReelChoicesRequest

OFFER = {"id": "formulas", "keyword": "physics", "gives": "the formula sheet"}


@pytest.fixture()
def chans(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    return env


def mk(**kw):
    return {"id": "phys", "name": "Physics", "genre": "education", **kw}


# ------------------------------------------------------------------------------------------ channels


def test_channel_validate_keys(chans):
    c = channels.validate(mk())
    assert c["offers"] == [] and c["goals"] == {} and c["defaults"]["goal"] == "story"
    c = channels.validate(mk(offers=[OFFER], defaults={"goal": "sell"},
                             goals={"sell": {"asks": [{"kind": "keyword", "at": "end"}], "pace": "fast"}}))
    assert c["offers"] == [{**OFFER, "keyword": "PHYSICS"}] and c["defaults"]["goal"] == "sell"
    assert c["goals"]["sell"] == {"asks": [{"kind": "keyword", "at": "end", "offer": "formulas"}], "pace": "fast"}


@pytest.mark.parametrize("bad", [
    {"offers": [{"id": "x", "keyword": "two words", "gives": "a sheet"}]},
    {"offers": [OFFER, OFFER]},
    {"goals": {"story": {"asks": [{"kind": "send", "at": "end"}, {"kind": "send", "at": "end"}]}}},
    {"goals": {"sell": {"asks": [{"kind": "keyword", "at": "end"}]}}},            # no offer on the channel
    {"goals": {"nope": {"asks": "writer"}}},
    {"defaults": {"goal": "nope"}},
])
def test_channel_validate_bad(chans, bad):
    with pytest.raises(ValueError):
        channels.validate(mk(**bad))


def test_old_channel_files_load(chans):
    ch = channels.create_channel(mk())
    old = {k: v for k, v in ch.items() if k not in ("offers", "goals")}
    old["defaults"] = {k: v for k, v in old["defaults"].items() if k != "goal"}
    again = channels.validate(old)
    assert again["offers"] == [] and again["goals"] == {} and again["defaults"]["goal"] == "story"
    up = channels.update_channel("phys", {**old, "defaults": {**old["defaults"], "settings": None}})
    assert up["defaults"]["goal"] == "story"


# ------------------------------------------------------------------------------------------ kinds


def test_kind_of_goal():
    assert rulebook.kind_of(None, None, None)["goal"] == "story"
    assert rulebook.kind_of(None, None, None, goal="sell")["goal"] == "sell"
    assert rulebook.kind_of(None, None, None, goal="x")["goal"] == "story"
    assert "goal" in rulebook.KIND_DIMS and rulebook.VOCAB["goal"] == asks.GOALS == rulebook.GOALS


def test_rule_matching_by_goal():
    sell = {"kinds": {"goal": ["sell"]}}
    story = {"kinds": {"goal": ["story"]}}
    assert rulebook.applies(sell, rulebook.kind_of(None, None, None, goal="sell"))
    assert not rulebook.applies(sell, rulebook.kind_of(None, None, None))
    assert rulebook.applies(story, {"format": "story"})           # a stored kind without goal counts as story
    assert not rulebook.applies(sell, {"format": "story"})
    assert rulebook.applies({"kinds": {"writer": ["room"]}}, {"goal": "sell"})


# ------------------------------------------------------------------------------------------ stories


def test_create_story_defaults_and_choices(chans):
    channels.create_channel(mk(offers=[OFFER], defaults={"goal": "sell"}))
    s = new_story(channel="phys")
    assert s.goal == "sell" and s.pace is None and s.pace_now == "fast"
    assert s.asks == [{"kind": "keyword", "at": "end", "offer": "formulas", "keyword": "PHYSICS", "gives": "the formula sheet"}]
    s2 = new_story(title="Two", channel="phys", goal="educate", asks=[{"kind": "send", "at": "middle"}], pace="measured")
    assert s2.goal == "educate" and s2.asks == [{"kind": "send", "at": "middle"}] and s2.pace == "measured"
    assert stories.reel_kind(stories.load_raw(s2.id))["goal"] == "educate"
    s3 = new_story(title="Three", channel="phys", goal="story")
    assert s3.asks == "writer" and s3.pace_now == "measured"
    plain = new_story(title="Plain")
    assert plain.goal == "story" and plain.asks == "writer" and plain.pace is None
    assert "pace" not in stories.load_raw(plain.id)


def test_keyword_ask_needs_an_offer(chans):
    channels.create_channel(mk())
    for ch in (None, "phys"):
        kw = {"channel": ch} if ch else {}
        with pytest.raises(ValueError, match="needs an offer"):
            new_story(asks=[{"kind": "keyword", "at": "end"}], **kw)


def test_set_reel_choices(chans):
    channels.create_channel(mk(offers=[OFFER]))
    s = new_story(channel="phys")
    before = stories.load_raw(s.id)["steps"]
    out = stories.set_reel_choices(s.id, ReelChoicesRequest(goal="sell", asks=[{"kind": "keyword", "at": "middle"}],
                                                            pace="fast"))
    assert out.goal == "sell" and out.pace == "fast" and out.asks[0]["keyword"] == "PHYSICS"
    assert stories.load_raw(s.id)["steps"] == before
    out = stories.set_reel_choices(s.id, ReelChoicesRequest(pace="default"))
    assert out.pace is None and out.goal == "sell" and out.asks[0]["at"] == "middle"
    out = stories.set_reel_choices(s.id, ReelChoicesRequest(asks="writer"))
    assert out.asks == "writer"
    with pytest.raises(ValueError):
        stories.set_reel_choices(s.id, ReelChoicesRequest(asks=[{"kind": "send", "at": "end"}, {"kind": "send", "at": "end"}]))
    with pytest.raises(KeyError):
        stories.set_reel_choices("nope", ReelChoicesRequest(goal="sell"))


def test_reel_api(chans):
    c = TestClient(server.app)
    s = new_story()
    r = c.put(f"/api/stories/{s.id}/reel", json={"goal": "educate", "pace": "fast"})
    assert r.status_code == 200 and r.json()["goal"] == "educate" and r.json()["pace_now"] == "fast"
    assert c.put(f"/api/stories/{s.id}/reel", json={"asks": [{"kind": "keyword", "at": "end"}]}).status_code == 400
    assert c.put("/api/stories/nope/reel", json={}).status_code == 404
    assert c.put(f"/api/stories/{s.id}/reel", json={"goal": "bad"}).status_code == 422
    r = c.post("/api/channels", json={"id": "phys", "name": "P", "offers": [OFFER],
                                      "goals": {"sell": {"asks": [{"kind": "keyword", "at": "end"}], "pace": "fast"}}})
    assert r.status_code == 200 and r.json()["offers"][0]["keyword"] == "PHYSICS" and r.json()["goals"]["sell"]["pace"] == "fast"


NUMS = {"part_seconds": 40, "series_shot_min": 1.5, "series_shot_max": 6.0, "opening_seconds": 0, "opening_picture_max": 0}


def test_story_cfg_pace(chans):
    base = {"id": "x", "look": "dark_storybook", "language": "hinglish", "length_s": 40}
    fast = stories.story_cfg(NUMS, {**base, "pace": "fast"})
    assert fast["series_shot_max"] == 2.0 and fast["opening_seconds"] == 999 and fast["opening_picture_max"] == 2.0
    assert stories.story_cfg(NUMS, base)["series_shot_max"] == 6.0
    auto = stories.story_cfg(NUMS, {**base, "length_s": None, "length_auto": True, "goal": "sell"})
    assert auto["series_shot_max"] == 2.0                                    # sell's default pace is fast
    tpl = stories.story_cfg(NUMS, {**base, "goal": "sell", "from_templates": True})
    assert tpl["series_shot_max"] == 6.0                                     # a template story keeps its pace
    own = stories.story_cfg(NUMS, {**base, "pace": "fast", "settings": {"series_shot_max": 3.0}})
    assert own["series_shot_max"] == 3.0


# ------------------------------------------------------------------------------------------ asks.py


KW = {"kind": "keyword", "at": "end", "offer": "formulas", "keyword": "PHYSICS", "gives": "the formula sheet"}
SEND = {"kind": "send", "at": "middle"}


def test_check_asks():
    assert asks.check_asks(None) == "writer" and asks.check_asks("writer") == "writer"
    out = asks.check_asks([{"kind": "send", "at": "end"}, SEND])
    assert [a["at"] for a in out] == ["middle", "end"]
    offers = [{"id": "a", "keyword": "A1", "gives": "x"}, {"id": "b", "keyword": "B1", "gives": "y"}]
    assert asks.check_asks([{"kind": "keyword", "at": "end"}], offers)[0]["offer"] == "a"
    for bad in ("x", [SEND, SEND, SEND], [SEND, {"kind": "send", "at": "middle"}], [{"kind": "buy", "at": "end"}],
                [{"kind": "keyword", "at": "end", "offer": "zz"}]):
        with pytest.raises(ValueError):
            asks.check_asks(bad, offers)
    with pytest.raises(ValueError):
        asks.check_asks([{"kind": "keyword", "at": "end"}], [])


def test_channel_defaults_and_snapshot():
    assert asks.channel_defaults(None, "sell") == {"asks": "writer", "pace": "fast"}     # no offer: the writer decides
    ch = {"offers": [{"id": "formulas", "keyword": "PHYSICS", "gives": "the formula sheet"}]}
    assert asks.channel_defaults(ch, "sell")["asks"] == [{"kind": "keyword", "at": "end"}]
    assert asks.channel_defaults(ch, "educate") == {"asks": "writer", "pace": "fast"}
    own = {"goals": {"story": {"asks": [SEND], "pace": "fast"}}}
    assert asks.channel_defaults(own, "story") == {"asks": [SEND], "pace": "fast"}
    assert asks.channel_defaults(ch, "bogus")["pace"] == "measured"
    assert asks.snapshot("writer", None) == "writer"
    assert asks.snapshot([{"kind": "keyword", "at": "end"}], ch["offers"]) == [KW]
    with pytest.raises(ValueError):
        asks.snapshot([{"kind": "keyword", "at": "end"}], [])


def L(text, beat="", speaker="narrator"):
    return {"speaker": speaker, "text": text, "beat": beat}


def good_lines():
    lines = [L("one two three four five six", "hook")] + [L("word " * 6) for _ in range(8)]
    lines[4] = L("Send this to the friend who always forgets", "ask")
    return lines + [L("and that was the end of it", "punchline"), L("Comment PHYSICS to get the formula sheet", "ask")]


def test_line_problems():
    both = [SEND, KW]
    assert asks.line_problems(good_lines(), both) == []
    assert any("exactly 2" in e for e in asks.line_problems(good_lines()[:5], both))
    ls = good_lines()
    ls[-1] = L("Comment karo now for the formula sheet please", "ask")
    assert any("keyword PHYSICS" in e for e in asks.line_problems(ls, both))
    ls = good_lines()
    ls[-2]["beat"] = ""
    assert any("punchline" in e for e in asks.line_problems(ls, both))
    ls = good_lines()
    ls[4]["beat"] = ""
    ls.append(L("an extra line after"))
    assert any("last line" in e for e in asks.line_problems(ls, [KW]))
    ls = good_lines()
    ls[4]["beat"], ls[1]["beat"] = "", "ask"
    assert any("must come after the first" in e for e in asks.line_problems(ls, both))
    ls = good_lines()
    ls[4]["text"] = "Send it"
    assert any("words" in e for e in asks.line_problems(ls, both))
    ls = good_lines()
    ls[4]["speaker"] = "ravi"
    assert any("narrator" in e for e in asks.line_problems(ls, both))


def test_cards_and_texts():
    cd = asks.card_texts([SEND, KW], "Send to a friend", "hinglish")
    assert cd[0]["card"] == "Send to a friend" and cd[1]["card"] == "Comment karo PHYSICS"
    part = {"asks": cd}
    ordered = [{"scene": "a", "i": 0, "start": 1.0, "end": 2.0, "k": "x"}, {"scene": "a", "i": 1, "start": 20.0, "end": 24.0, "k": "cta"},
               {"scene": "a", "i": 2, "start": 28.0, "end": 31.0, "k": "cta"}]
    out = asks.cards(part, ordered[1:], 31.0, lambda p, s, i: "cta")
    assert out[0]["start"] == 20.0 and out[0]["end"] == 23.5 and out[0]["ask"] == "send"
    assert out[1]["start"] == 28.0 and out[1]["end"] == 31.0 and out[1]["icon"] == asks.ICONS["keyword"]
    assert asks.cards(part, ordered[1:], 31.0, lambda p, s, i: "cta", until=30.0)[1]["end"] == 30.0


def test_caption_and_texts():
    assert asks.caption_line([SEND]) == "" and asks.caption_line(None) == ""
    assert asks.caption_line([KW]) == "💬 Comment PHYSICS → the formula sheet"
    assert asks.with_caption("Hello", [KW], 200).startswith("💬 Comment PHYSICS")
    assert asks.with_caption("Hello", [SEND], 200) == "Hello"
    assert len(asks.with_caption("x" * 500, [KW], 100)) == 100
    assert asks.with_caption(asks.caption_line([KW]), [KW], 200) == asks.caption_line([KW])
    assert asks.writer_text(None) == "" and "asks for nothing" in asks.writer_text([])
    t = asks.writer_text([SEND, KW])
    assert "exactly 2 ask lines" in t and "PHYSICS" in t and "punchline" in t
    assert asks.judge_note(None) == "" and "no ask" in asks.judge_note([])
    assert "comment PHYSICS" in asks.judge_note([KW])
