"""Waves: proof reels, angle validation, planning, storage (no network, no model)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import channels, templates, waves, weekly_plan

TOP = "https://www.youtube.com/shorts/AAAAAAAAAAA"
LOW = "https://www.instagram.com/reel/XyZ123/"
TRANSCRIPT = "[ 0.0s] raat ko ek aadmi jungle mein akela chal raha tha aur peeche se awaaz aayi"
PROOFS = [
    {"platform": "instagram", "url": LOW, "title": "Low", "views": 900000, "x_usual": None, "shares": 50, "duration": 30,
     "creator": "a", "transcript": ""},
    {"platform": "youtube", "url": TOP, "title": "Top", "views": 100000, "x_usual": 12.5, "shares": None, "duration": 40,
     "creator": "b", "transcript": TRANSCRIPT},
]
TIDS = ["t1", "t2", "t3", "t4", "t5"]


@pytest.fixture()
def ch(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(templates, "ROOT", env / "library" / "templates")
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    (env / "library" / "channels").mkdir(parents=True)
    c = channels.validate({"id": "red", "name": "Red", "genre": "horror", "language": "hinglish",
                           "defaults": {"look": "dark_storybook"}}, "red")
    (env / "library" / "channels" / "red.json").write_text(json.dumps(c))
    monkeypatch.setattr(weekly_plan, "channel_templates",
                        lambda cid, genre: [{"id": t, "name": t, "account": "x", "duration_s": 30} for t in TIDS])
    monkeypatch.setattr(weekly_plan, "made_before", lambda: [{"title": "Old Series", "logline": "", "transcript": ""}])
    monkeypatch.setattr(weekly_plan, "_channel_stories", lambda cid: [{"title": "Made Story"}])
    return c


def brief(i):
    return " ".join(f"w{i}x{j}" for j in range(150))


def good_angles():
    opens = ["dialogue", "dialogue", "dialogue", "narration", "narration"]
    return [{"n": i + 1, "kind": "retell" if i == 0 else "new", "retell_of": TOP if i == 0 else "", "title": f"Title {i + 1}",
             "premise": "A premise.", "brief": brief(i), "template": TIDS[i], "opening": opens[i],
             "opening_line": f"Line {i + 1} here", "role": "the night watchman" if i == 0 else "", "why": "w", "differs": "d"}
            for i in range(5)]


def check(angles, made=(), tids=TIDS, count=5):
    waves.validate_angles({"angles": angles}, tids, PROOFS, list(made), count=count)


def test_good_angles_pass():
    check(good_angles())


def bad(fn, message):
    a = good_angles()
    fn(a)
    with pytest.raises(ValueError) as e:
        check(a)
    assert message in str(e.value)


def test_wrong_count():
    with pytest.raises(ValueError, match="exactly 5"):
        check(good_angles()[:4])


def test_n_not_one_to_five():
    bad(lambda a: a[4].update(n=7), "1..5")


def test_first_not_retell():
    bad(lambda a: a[0].update(kind="new"), "angle 1 must be a retell")


def test_wrong_retell_of():
    bad(lambda a: a[0].update(retell_of=LOW), "biggest proof")


def test_new_with_retell_of():
    bad(lambda a: a[2].update(retell_of=TOP), 'angle 3 must be kind "new"')


def test_unknown_template():
    bad(lambda a: a[1].update(template="nope"), "unknown template")


def test_duplicate_template():
    bad(lambda a: a[1].update(template="t1"), "different template")


def test_opening_split():
    def f(a):
        for x in a:
            x["opening"] = "dialogue"
    bad(f, "open with narration")


def test_no_role():
    bad(lambda a: a[0].update(role=" "), "`role`")


def test_brief_too_short():
    bad(lambda a: a[2].update(brief="too short"), "angle 3 brief is 2 words")


def test_part_in_brief_and_title():
    bad(lambda a: a[1].update(brief=brief(1) + " this is Part 2 of it"), "plans a part")
    bad(lambda a: a[1].update(title="Raat part ek"), "plans a part")


@pytest.mark.parametrize("src,copy", [
    ("raat ko ek aadmi jungle mein akela chal raha tha", "Raat ko, ek AADMI jungle mein akela chal raha tha!"),
    ("रात को एक आदमी जंगल में अकेला चल रहा था", "रात को, एक आदमी जंगल में अकेला चल रहा था।"),
])
def test_copied_brief(src, copy):
    a = good_angles()
    a[1]["brief"] = brief(1) + " " + copy
    proofs = [{**PROOFS[1], "transcript": src}]
    with pytest.raises(ValueError, match="angle 2 copies"):
        waves.validate_angles({"angles": a}, TIDS, proofs, [])


def test_made_title_and_equal_titles():
    bad(lambda a: a[1].update(title="Title 1"), "repeats another")
    a = good_angles()
    with pytest.raises(ValueError, match="already made"):
        check(a, made=["  title 3"])


def test_copied_run():
    assert waves.copied_run("so, One TWO three four five six seven eight nine", ["one two three four five six seven eight"]) \
        == "one two three four five six seven eight"
    assert waves.copied_run("one two three four five six seven", ["one two three four five six seven eight"]) is None


def test_biggest_and_text_order():
    assert waves.biggest(PROOFS)["url"] == TOP
    t = waves._proofs_text(PROOFS)
    assert t.index(TOP) < t.index(LOW) and "12.5x its channel's usual" in t and "50 sends" in t


def test_urls():
    assert waves.yt_id("https://www.youtube.com/shorts/AAAAAAAAAAA?x=1") == "AAAAAAAAAAA"
    assert waves.yt_id("https://youtu.be/BBBBBBBBBBB") == "BBBBBBBBBBB"
    assert waves.yt_id("https://www.youtube.com/watch?v=CCCCCCCCCCC") == "CCCCCCCCCCC"
    assert waves.ig_code("https://www.instagram.com/reel/XyZ123/") == "XyZ123"
    assert waves.ig_code("https://instagram.com/someone/reel/Ab-_1/?igsh=1") == "Ab-_1"
    assert waves.yt_id("https://example.com") is None and waves.ig_code("https://example.com") is None


class FakeLLM:
    def __init__(self):
        self.calls = []

    def ask(self, name, variables, schema=None, validate=None, **kw):
        self.calls.append((name, variables, kw))
        data = {"angles": good_angles()}
        validate(data)
        return data


def test_plan_angles(ch):
    cfg = {"room_model_write": "model-w"}
    wave = {"id": "w1", "channel": "red", "topic": "night road", "proofs": PROOFS, "angles": [], "status": "proofs"}
    llm = FakeLLM()
    out = waves.plan_angles(wave, llm=llm, cfg=cfg)
    assert out["status"] == "angles" and len(out["angles"]) == 5
    assert all(a["status"] == "planned" and a["story_id"] is None for a in out["angles"])
    assert waves.load("w1")["status"] == "angles"
    name, v, kw = llm.calls[0]
    assert name == "wave_angles" and kw["web"] is True and kw["model"] == "model-w"
    assert v["topic"] == "night road" and TOP in v["retell_of"] and "Made Story" in v["made_titles"]
    text = (Path(waves.ROOT) / "prompts" / "wave_angles.md").read_text(encoding="utf-8")
    assert set(re.findall(r"{{(\w+)}}", text)) <= set(v)


def test_plan_angles_needs_templates(ch, monkeypatch):
    monkeypatch.setattr(weekly_plan, "channel_templates", lambda cid, genre: [])
    with pytest.raises(ValueError, match="no templates"):
        waves.plan_angles({"id": "w", "channel": "red", "topic": "t", "proofs": PROOFS}, llm=FakeLLM(), cfg={"room_model_write": "m"})


def test_new_wave(ch, monkeypatch):
    monkeypatch.setattr(waves, "gather_proofs", lambda urls, **kw: PROOFS)
    w = waves.new_wave("red", "Night Road!", [TOP])
    assert w["status"] == "proofs" and w["id"].endswith("-night-road") and waves.load(w["id"])["proofs"] == PROOFS
    w2 = waves.new_wave("red", "Night Road!", [TOP])
    assert w2["id"] == w["id"] + "-2" and [x["id"] for x in waves.list_waves("red")]
    with pytest.raises(KeyError):
        waves.new_wave("nobody", "t", [TOP])


class R:
    def __init__(self, out=""):
        self.returncode, self.stdout, self.stderr = 0, out, ""


def test_proof_from_youtube():
    def run(cmd, **kw):
        if "--write-auto-subs" in cmd:
            out = Path(cmd[cmd.index("-o") + 1]).parent
            (out / "AAAAAAAAAAA.hi-orig.json3").write_text(json.dumps(
                {"events": [{"tStartMs": 5000, "segs": [{"utf8": "namaste "}, {"utf8": "doston"}]}, {"tStartMs": 7000, "segs": [{"utf8": "\n"}]}]}))
            return R()
        if "--flat-playlist" in cmd:
            assert cmd[-1] == "https://youtube.com/c/x/shorts"
            return R(json.dumps({"entries": [{"view_count": 100}, {"view_count": 300}, {"view_count": 200}, {}]}))
        return R(json.dumps({"title": "T", "view_count": 2000, "like_count": 9, "comment_count": 3, "duration": 31,
                             "uploader_id": "@x", "channel_url": "https://youtube.com/c/x"}))
    p = waves.proof_from_youtube(TOP, run=run)
    assert p["usual"] == 200 and p["x_usual"] == 10.0 and p["views"] == 2000 and p["creator"] == "@x"
    assert p["transcript"] == "[  5.0s] namaste doston"


def test_proof_from_instagram(monkeypatch):
    seen = {}

    class Fetch:
        @staticmethod
        def counts_from_pages(folder):
            return {"reshare_count": 77, "play_count": 5000}

    class Finder:
        @staticmethod
        def research_profile():
            return {"ready": True, "folder": "Profile 3"}
    monkeypatch.setattr(waves, "_game", lambda: (Finder, Fetch))

    def run(cmd, cwd=None, **kw):
        seen["cookies"] = cmd[cmd.index("--cookies-from-browser") + 1]
        seen["dir"] = Path(cwd)
        (Path(cwd) / "a.m4a").write_bytes(b"x")
        return R(json.dumps({"description": "First line\nsecond", "uploader": "who", "duration": 20}))

    def transcribe(audio, dest):
        assert audio.name == "a.m4a"
        return {"words": [{"text": "hello", "start": 1.0, "type": "word"}, {"text": " ", "start": 1.2, "type": "spacing"},
                          {"text": "world.", "start": 1.5, "type": "word"}, {"text": "again", "start": 3.0, "type": "word"}]}
    p = waves.proof_from_instagram(LOW, run=run, transcribe=transcribe)
    assert seen["cookies"] == "edge:Profile 3" and not seen["dir"].exists()
    assert p["shares"] == 77 and p["views"] == 5000 and p["title"] == "First line" and p["x_usual"] is None
    assert p["transcript"] == "[  1.0s] hello world.\n[  3.0s] again"


def test_gather_proofs_skips_and_fails(monkeypatch):
    logs = []
    monkeypatch.setattr(waves, "proof_from_youtube", lambda u, run=None: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(ValueError, match="no proof reel"):
        waves.gather_proofs([TOP, "https://example.com"], log=logs.append)
    assert any("proof failed" in m and "boom" in m for m in logs)
