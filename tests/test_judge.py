"""The blind judge (ADR 0056), offline: a fake asker, fake listings, no network."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from reelgen.judge import clips, core, engine, store
from reelgen.judge.store import JudgeError

JID = "talks"


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "SHARED", tmp_path / "judges")
    monkeypatch.setattr(store, "LOCAL", tmp_path / "library" / "judges")


def make(n=96, **more):
    store.save({"id": JID, "name": "Talks", "language": "english", "genre": "business", "told": "dialogue", **more})
    cs = [{"id": f"v{i:03}", "ch": f"c{i % 3}", "label": int(i % 2), "views": 1000 + i * 10, "title": f"t{i}"} for i in range(n)]
    store.write(store.shared(JID) / "clips.json", {"clips": cs})
    store.write(store.local(JID) / "texts.json", {c["id"]: (f"{'good' if c['label'] else 'dull'} words {c['id']} " * 10).strip() for c in cs})


def row(i, hit, **more):
    return {"id": i, "hit": hit, "stop": 5, "real_why": 5, "drops_at": "", "stakes": 5, "human": 5, "send": "a friend",
            "repeat": "", "ending": 5, "recognised": False, "fix": "", **more}


def asker(fn=None, calls=None):
    def ask(spec, batch, model, log):
        if calls is not None:
            calls.append((model, batch))
        return [row(k, fn(t) if fn else (70 if "good" in t else 30)) for k, t in batch]
    return ask


def ready(fn=None, **more):
    make(**more)
    engine.calibrate(JID, asker(fn), step=quiet)
    return engine.make_bar(JID)


def quiet(*a):
    pass


# ------------------------------------------------------------------------------------------------------ the sums

def test_jury_is_nine_real_clips_and_ours_and_always_the_same_for_a_seed():
    make()
    it = store.items(JID)
    b, pos = core.jury(it, "OURS", 7, "X", 0)
    assert len(b) == 10 and b[pos][1] == "OURS" and sum("good" in t for _, t in b) == 4
    assert (b, pos) == core.jury(it, "OURS", 7, "X", 0) and b != core.jury(it, "OURS", 8, "X", 0)[0]


def test_auc():
    assert core.auc([2], [1]) == 1 and core.auc([1], [1]) == .5 and core.auc([1], []) is None


def test_split_halves_every_creator_and_label():
    make()
    sp = core.split(store.items(JID))
    assert sorted(set(sp.values())) == ["check", "holdout"]
    for ch in ("c0", "c1", "c2"):
        got = [sp[p["id"]] for p in store.items(JID) if p["ch"] == ch]
        assert got.count("check") == got.count("holdout")


@pytest.mark.parametrize("rep,why", [
    ({"unrecognised": None}, "no held-back"),
    ({"unrecognised": .9, "unrecognised_n": 8, "range": (.7, 1), "best_baseline": .5}, "only 8"),
    ({"unrecognised": .9, "unrecognised_n": 30, "label_n": [26, 4], "range": (.7, 1), "best_baseline": .5}, "too few held-back"),
    ({"unrecognised": .6, "unrecognised_n": 30, "range": (.52, .8), "best_baseline": .5}, "60% of the time"),
    ({"unrecognised": .75, "unrecognised_n": 30, "range": (.45, .9), "best_baseline": .5}, "no better than a coin"),
    ({"unrecognised": .75, "unrecognised_n": 30, "range": (.6, .9), "best_baseline": .8}, "dumb guess"),
])
def test_a_judge_that_fails_its_test_gets_no_vote(rep, why):
    ok, whys = core.trust(rep)
    assert not ok and any(why in w for w in whys)


def test_a_dumb_guess_that_points_the_other_way_counts_too():
    items = [{"id": f"v{i}", "ch": "c", "label": i % 2, "views": 1, "text": "w " * (5 if i % 2 else 50)} for i in range(48)]
    rows = [{"id": p["id"], "ch": "c", "label": p["label"], "views": 1, "part": "holdout", "hit": 50, "rec": 0} for p in items]
    assert core.report(items, rows)["best_baseline"] == 1.0


@pytest.mark.parametrize("a,b,same", [
    ("- We got an offer.\n- [quiet] Oh.", "we got an OFFER, oh", True),
    ("- मेरी दादी।", "मेरी दादी", True), ("- मेरी दादी।", "मेरे दादा", False), ("- one two", "one two three", False)])
def test_same_words_in_any_script(a, b, same):
    assert (core.same_words(a, b) is None) is same


# ------------------------------------------------------------------------------------------------ calibration, bar

def test_a_judge_that_sees_the_difference_is_trusted_and_one_that_does_not_is_not():
    b = ready()
    assert all(b["vote"].values()) and b["lines"]["claude-opus-5-5"] == 70


def test_a_coin_is_not_trusted_and_its_scores_are_advice():
    b = ready(fn=lambda t: 50)
    assert not any(b["vote"].values()) and b["why_not"]["claude-opus-5-5"]
    engine.add_script(JID, "S", "- good line\n- another")
    r = engine.result(JID, engine.score(JID, ["S"], asker(), step=quiet))
    assert r["rows"][0]["verdict"] == "advice" and "advice only" in r["notes"][0]


def test_the_bar_cannot_move():
    ready()
    with pytest.raises(JudgeError, match="can't move"):
        engine.make_bar(JID)


def test_scoring_needs_the_bar_first():
    make()
    engine.calibrate(JID, asker(), step=quiet)
    engine.add_script(JID, "S", "- good")
    with pytest.raises(JudgeError, match="no bar"):
        engine.score(JID, ["S"], asker(), step=quiet)


def test_changed_clips_are_another_judge():
    ready()
    tx = store.texts(JID)
    tx["v000"] = "something else entirely"
    store.write(store.local(JID) / "texts.json", tx)
    with pytest.raises(JudgeError, match="another judge"):
        engine.bar(JID)


def test_changing_the_question_is_another_judge_but_the_control_is_not():
    ready()
    d = store.load(JID)
    store.save({**d, "control": "S"})
    engine.bar(JID)
    store.save({**d, "question": "something else"})
    with pytest.raises(JudgeError):
        engine.bar(JID)


def test_no_new_test_once_scripts_were_scored():
    ready()
    engine.add_script(JID, "S", "- good")
    engine.score(JID, ["S"], asker(), step=quiet)
    with pytest.raises(JudgeError, match="already tested"):
        engine.calibrate(JID, asker(), step=quiet)


def test_missing_words_stop_everything():
    make()
    tx = store.texts(JID)
    tx.pop("v003")
    store.write(store.local(JID) / "texts.json", tx)
    with pytest.raises(JudgeError, match="1 of 96"):
        store.items(JID)


def test_a_dropped_call_keeps_the_other_answers():
    make()
    n = [0]

    def flaky(spec, batch, model, log):
        n[0] += 1
        if n[0] == 2:
            raise RuntimeError("dropped")
        return asker()(spec, batch, model, log)
    with pytest.raises(RuntimeError):
        engine.calibrate(JID, flaky, step=quiet)
    calls = []
    engine.calibrate(JID, asker(calls=calls), step=quiet)
    assert sum(m == "claude-opus-5-5" for m, _ in calls) == 1 and len(calls) == 21


# -------------------------------------------------------------------------------------------------------- scoring

def test_the_loved_and_hated_scripts_are_in_every_run():
    ready()
    for n, t in (("LOVE", "- good"), ("HATE", "- dull"), ("NEW", "- good new")):
        engine.add_script(JID, n, t)
    engine.set_control(JID, "LOVE")
    engine.set_control(JID, "HATE", "anti_control")
    run = engine.score(JID, ["NEW"], asker(), step=quiet)
    r = {x["name"]: x for x in engine.result(JID, run)["rows"]}
    assert r["LOVE"]["kind"] == "control" and r["HATE"]["verdict"] == "fail" and r["NEW"]["verdict"] == "pass"
    assert any("10 fresh juries" in n for n in engine.result(JID, run)["notes"])


def test_a_hated_script_that_passes_is_said():
    ready()
    engine.add_script(JID, "HATE", "- good")
    engine.add_script(JID, "NEW", "- good new")
    engine.set_control(JID, "HATE", "anti_control")
    r = engine.result(JID, engine.score(JID, ["NEW"], asker(), step=quiet))
    assert any("don't trust its passes" in n for n in r["notes"])


def test_a_seed_is_used_once_even_by_a_run_that_died():
    ready()
    engine.add_script(JID, "S", "- good")

    def dead(*a):
        raise RuntimeError("no")
    with pytest.raises(JudgeError, match="resume"):
        engine.score(JID, ["S"], dead, seed=5, step=quiet)
    with pytest.raises(JudgeError, match="fresh juries"):
        engine.score(JID, ["S"], asker(), stage="confirm", seed=5, step=quiet)


def test_scored_words_cannot_change_under_the_same_name():
    ready()
    engine.add_script(JID, "S", "- good")
    engine.score(JID, ["S"], asker(), step=quiet)
    engine.add_script(JID, "S", "- good")
    with pytest.raises(JudgeError, match="another name"):
        engine.add_script(JID, "S", "- better")


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "-x", "x" * 61])
def test_names_never_leave_their_folder(bad):
    ready()
    with pytest.raises(JudgeError):
        engine.add_script(JID, bad, "- good")
    with pytest.raises(JudgeError):
        store.local(bad)


def test_a_script_longer_than_the_judge_reads_is_refused():
    ready()
    with pytest.raises(JudgeError, match="one part at a time"):
        engine.add_script(JID, "S", "- " + "word " * 500)


def test_confirm_rules_and_voicing_only_confirmed_words():
    ready()
    engine.add_script(JID, "S", "- good line")
    engine.score(JID, ["S"], asker(), step=quiet)
    assert engine.confirmed(JID, "- good line") is None             # a screen is not a confirmation
    run = engine.score(JID, ["S"], asker(), stage="confirm", step=quiet)
    assert engine.confirmed(JID, "Good line!") == run["run"]
    assert engine.confirmed(JID, "- good lines") is None

    def nobody(spec, batch, model, log):
        return [row(k, 90, send="nobody", drops_at="line 2") for k, _ in batch]
    engine.add_script(JID, "T", "- good tea")
    r = engine.result(JID, engine.score(JID, ["T"], nobody, stage="confirm", step=quiet))["rows"][0]
    assert r["verdict"] == "fail" and {"the idea drops", "nobody sends it"} <= set(r["why"])


def test_too_few_juries_is_not_a_pass():
    ready()
    engine.add_script(JID, "S", "- good")
    r = engine.result(JID, engine.score(JID, ["S"], asker(), n=2, step=quiet))["rows"][0]
    assert r["verdict"] == "fail" and "too few juries" in r["why"]


def test_verdicts_test_the_judge():
    ready()
    for n, t, v in (("A", "- good a", "keep"), ("B", "- dull b", "bad"), ("C", "- good c", "bad")):
        engine.add_script(JID, n, t)
        engine.rate(JID, n, v)
    engine.score(JID, ["A", "B", "C"], asker(), step=quiet)
    v = engine.verdicts(JID)
    assert (v["right"], v["of"]) == (2, 3)


def test_a_judge_is_never_borrowed_by_another_kind():
    make()
    assert store.for_kind("english", "business", "dialogue") == [JID]
    assert store.for_kind("hinglish", "business", "dialogue") == []
    assert store.for_kind("english", "horror", "dialogue") == [] and store.for_kind("english", "business", "mixed") == [] and store.for_kind("english", "business", "narration") == []


# ---------------------------------------------------------------------------------------------------------- clips

def rows_of(views):
    return [{"id": f"id{i:05}", "title": f"number {i} of a story about things {i}", "views": v} for i, v in enumerate(views)]


def test_hits_and_flops_against_the_creators_own_usual_without_the_newest_or_the_first():
    v = [999999] * 10 + [1000] * 30 + [6000] * 4 + [100] * 3 + [1] * 5
    got, info = clips.pick("c", rows_of(v), {})
    assert info["usual"] == 1000 and info["taken"] == 3
    assert {x["views"] for x in got if x["label"]} == {6000} and {x["views"] for x in got if not x["label"]} == {100}


def test_a_creator_with_too_few_settled_reels_is_left_out():
    got, info = clips.pick("c", rows_of([10] * 40), {})
    assert got == [] and "settled" in info["why"]


@pytest.mark.parametrize("text,lang,why", [
    ("", "english", "no captions"), ("too short", "english", "too few words"),
    ("word " * 60, "english", "a song or a loop"),
    (" ".join(f"शब्द{i}" for i in range(40)), "english", "not English"),
    (" ".join(f"word{i}" for i in range(40)), "hinglish", "not Hindi"),
    (" ".join(f"word{i}" for i in range(40)), "english", None),
    (" ".join(f"शब्द{i}" for i in range(40)), "hinglish", None)])
def test_what_a_clips_words_must_be(text, lang, why):
    assert clips.problem(text, lang, {}) == why


def test_reposts_are_left_out_and_creators_balanced():
    w = " ".join(f"w{i}" for i in range(30))
    a = {"id": "1", "ch": "c", "label": 1, "title": "one two three four five six", "text": w}
    kept, out = clips.drop_reposts([a, {**a, "id": "2", "title": "x"}, {**a, "id": "3", "text": "other"}])
    assert [p["id"] for p in kept] == ["1"] and len(out) == 2
    b = clips.balance([{**a, "id": str(i), "label": int(i < 5)} for i in range(7)])
    assert sum(p["label"] for p in b) == 2 and len(b) == 4


@pytest.mark.parametrize("who", ["-x", "--exec=rm", "https://evil.example/@a", "file:///etc/passwd"])
def test_only_youtube_channels_are_read(who):
    if who.startswith("file"):
        assert clips.shorts_url(who).startswith("https://www.youtube.com/@")
    else:
        with pytest.raises(JudgeError):
            clips.shorts_url(who)


def fake_run(per_creator):
    def run(args, timeout=0, **kw):
        if "--flat-playlist" in args:
            who = args[-1].split("@")[1].split("/")[0]
            ents = [{"id": f"{who}{i:04}", "title": f"{who} tale {i} about thing {i}", "view_count": v}
                    for i, v in enumerate(per_creator[who])]
            return subprocess.CompletedProcess(args, 0, json.dumps({"entries": ents}), "")
        vid = args[-1].split("/")[-1]
        out = Path(args[args.index("-o") + 1]).parent
        words = " ".join(f"{vid}w{i}" for i in range(40))
        (out / f"{vid}.en-orig.json3").write_text(json.dumps({"events": [{"segs": [{"utf8": words}]}]}))
        return subprocess.CompletedProcess(args, 0, "", "")
    return run


def test_build_keeps_words_out_of_git():
    store.save({"id": JID, "name": "T", "language": "english", "genre": "x", "told": "dialogue",
                "creators": [{"handle": "aa"}, {"handle": "bb"}, {"handle": "gone"}]})
    v = [5] * 10 + [1000] * 40 + [9000] * 8 + [50] * 8 + [1] * 5
    r = clips.build(JID, run=fake_run({"aa": v, "bb": v, "gone": []}), step=quiet)
    assert r["hits"] == r["flops"] == 16
    assert "w1" not in (store.shared(JID) / "clips.json").read_text()
    assert len(store.items(JID)) == 32
    with pytest.raises(JudgeError, match="already has"):
        clips.build(JID, run=fake_run({}), step=quiet)


def test_another_machine_reads_the_words_again():
    test_build_keeps_words_out_of_git()
    before = store.fingerprint(JID)
    (store.local(JID) / "texts.json").unlink()
    assert clips.fetch(JID, run=fake_run({}), step=quiet) == 0
    assert store.fingerprint(JID) == before


def test_clips_come_out_by_hand_only_before_the_test():
    make()
    assert clips.remove(JID, ["v000"]) == 94
    with pytest.raises(JudgeError, match="not in this judge"):
        clips.remove(JID, ["nope"])
    engine.calibrate(JID, asker(), step=quiet)
    with pytest.raises(JudgeError, match="choosing the result"):
        clips.remove(JID, ["v001"])


def test_the_finder_keeps_flops(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "reel-study" / "game"))
    import finder
    ents = [{"id": f"vid{i:04}", "title": "t", "view_count": 10 ** (i % 5)} for i in range(30)]
    monkeypatch.setattr(finder, "run_ytdlp", lambda *a, **k: subprocess.CompletedProcess([], 0, json.dumps({"entries": ents}), ""))
    finder.LISTED.clear()
    finder.creator_usual("someone", 30)
    assert finder.record_listings("chan", tmp_path) == 1
    got = json.loads((tmp_path / "chan" / "creators.json").read_text())["creators"]["someone"]["reels"]
    assert len(got) == 30 and min(r["views"] for r in got) == 1
    finder.LISTED.clear()
    assert clips.finder_creators("chan", tmp_path) == ["someone"]


def test_the_prompt_has_every_slot_filled():
    from reelgen.config import ROOT
    t = (ROOT / "prompts" / "judge_clips.md").read_text()
    for k, v in core.variables({}, [("K1", "x")]).items():
        assert "{{" + k + "}}" in t
        t = t.replace("{{" + k + "}}", v)
    assert "{{" not in t




# ----------------------------------------------------------------- what a fresh reviewer broke on 1 Dec 2026

def test_a_test_whose_first_calls_all_failed_goes_on_here():
    make()

    def dead(*a):
        raise RuntimeError("no")
    with pytest.raises(RuntimeError):
        engine.calibrate(JID, dead, step=quiet)
    assert engine.calibrate(JID, asker(), step=quiet)["models"]


def test_the_test_is_taken_once():
    make()
    engine.calibrate(JID, asker(), step=quiet)
    store.save({**store.load(JID), "rounds": [1, 1]})
    with pytest.raises(JudgeError, match="already tested"):
        engine.calibrate(JID, asker(), step=quiet)


def test_a_started_test_is_not_restarted_with_another_question():
    make()

    def dead(*a):
        raise RuntimeError("no")
    n = [0]

    def some(*a):
        n[0] += 1
        return asker()(*a) if n[0] < 3 else dead()
    with pytest.raises(RuntimeError):
        engine.calibrate(JID, some, step=quiet)
    with pytest.raises(JudgeError, match="already asked"):
        clips.remove(JID, ["v001"])
    store.save({**store.load(JID), "question": "another"})
    with pytest.raises(JudgeError, match="start a new judge"):
        engine.calibrate(JID, asker(), step=quiet)


def test_the_same_held_back_clips_never_test_a_second_judge():
    ready()
    store.save({**store.load(JID), "id": "again", "question": "another"})
    store.write(store.shared("again") / "clips.json", store.read(store.shared(JID) / "clips.json"))
    store.write(store.local("again") / "texts.json", store.texts(JID))
    with pytest.raises(JudgeError, match="already used to test talks"):
        engine.calibrate("again", asker(), step=quiet)


def test_practice_never_asks_about_held_back_clips_and_counts_its_tries():
    make()
    calls = []
    held = {i for i, x in core.split(store.items(JID)).items() if x == "holdout"}
    engine.practice(JID, asker(calls=calls), question="q1", step=quiet)
    assert engine.practice(JID, asker(calls=calls), question="q2", step=quiet)["tries"] == 2
    asked = " ".join(t for _, b in calls for _, t in b)
    assert calls and not any(h in asked for h in held)


def test_the_rules_of_a_finished_run_do_not_change():
    ready()
    for n, t in (("S", "- good"), ("L", "- good love")):
        engine.add_script(JID, n, t)
    run = engine.score(JID, ["S"], asker(), n=1, step=quiet)
    assert "too few juries" in engine.result(JID, run)["rows"][0]["why"]
    d = store.load(JID)
    store.save({**d, "bar": {**d["bar"], "screen_n": 1}})
    assert "too few juries" in engine.result(JID, run)["rows"][0]["why"]
    before = engine.result(JID, run)["rows"]
    engine.set_control(JID, "L")
    assert engine.result(JID, run)["rows"] == before


def test_words_are_confirmed_once_whatever_their_name():
    ready()
    engine.add_script(JID, "S", "- good line")
    engine.score(JID, ["S"], asker(lambda t: 1), stage="confirm", step=quiet)
    engine.add_script(JID, "S2", "Good line.")
    with pytest.raises(JudgeError, match="it decides"):
        engine.score(JID, ["S2"], asker(), stage="confirm", step=quiet)
    assert engine.confirmed(JID, "good line") is None


def test_nothing_is_confirmed_when_the_hated_script_passes():
    ready()
    engine.add_script(JID, "H", "- good hated")
    engine.add_script(JID, "S", "- good line")
    engine.set_control(JID, "H", "anti_control")
    engine.score(JID, ["S"], asker(), stage="confirm", step=quiet)
    assert engine.confirmed(JID, "good line") is None


def test_a_confirmation_takes_all_its_juries():
    ready()
    engine.add_script(JID, "S", "- good line")
    with pytest.raises(JudgeError, match="takes 10"):
        engine.score(JID, ["S"], asker(), stage="confirm", n=9, step=quiet)


def test_each_model_earns_its_own_vote():
    make()

    def ask(spec, batch, model, log):
        return [row(k, 50 if "sonnet" in model else (70 if "good" in t else 30)) for k, t in batch]
    engine.calibrate(JID, ask, step=quiet)
    b = engine.make_bar(JID)
    assert b["vote"] == {"claude-opus-5-5": True, "claude-sonnet-5-5": False}
    engine.add_script(JID, "S", "- good")
    r = engine.result(JID, engine.score(JID, ["S"], ask, stage="second", step=quiet))
    assert r["rows"][0]["verdict"] == "advice"


def test_a_stale_run_says_so():
    ready()
    engine.add_script(JID, "S", "- good")
    run = engine.score(JID, ["S"], asker(), step=quiet)
    with pytest.raises(JudgeError, match="another judge"):
        engine.result(JID, {**run, "fingerprint": "old"})


def test_names_differing_in_capitals_are_one_name():
    ready()
    engine.add_script(JID, "SEVEN", "- good seven")
    with pytest.raises(JudgeError):
        engine.add_script(JID, "seven", "- good other")
    engine.score(JID, ["SEVEN"], asker(), step=quiet)
    with pytest.raises(JudgeError, match="another name"):
        engine.add_script(JID, "Seven", "- good other")


def test_a_hand_edited_script_is_not_scored_under_its_old_name():
    ready()
    p = engine.add_script(JID, "S", "- good")
    engine.score(JID, ["S"], asker(), step=quiet)
    p.write_text("- better")
    with pytest.raises(JudgeError, match="another name"):
        engine.score(JID, ["S"], asker(), step=quiet)


def test_a_verdict_belongs_to_the_words_it_was_given_for():
    ready()
    engine.add_script(JID, "S", "- good")
    engine.rate(JID, "S", "keep")
    engine.add_script(JID, "S", "- good and new")
    engine.score(JID, ["S"], asker(), step=quiet)
    assert engine.verdicts(JID)["rows"] == []


def test_another_checkout_knows_every_seed_every_scored_word_and_the_controls(tmp_path, monkeypatch):
    ready()
    engine.add_script(JID, "S", "- good")
    engine.add_script(JID, "L", "- good love")
    engine.set_control(JID, "L")
    engine.score(JID, ["S"], asker(), seed=5, step=quiet)
    tx = store.texts(JID)
    monkeypatch.setattr(store, "LOCAL", tmp_path / "elsewhere")
    store.write(store.local(JID) / "texts.json", tx)
    with pytest.raises(JudgeError, match="another name"):
        engine.add_script(JID, "S", "- other words")
    engine.add_script(JID, "T", "- good tea")
    with pytest.raises(JudgeError, match="already used"):
        engine.score(JID, ["T"], asker(), seed=5, step=quiet)
    assert "L" in engine.score(JID, ["T"], asker(), step=quiet)["answers"]


def test_draws_do_not_collide():
    make()
    it = store.items(JID)
    assert core.jury(it, "X", 5, "S", 10) != core.jury(it, "X", 5, "S1", 0)
    assert core.jury(it, "X", 5, "S", 10, legacy=True) == core.jury(it, "X", 5, "S1", 0, legacy=True)


def test_ours_looks_like_the_others():
    assert core.as_heard("- [quiet] One.\n- Two.\n\n", "dialogue") == "One. >> Two."
    assert core.as_heard("- One.\n- [boom]\n- Two.", "narration") == "One. Two."
    ready()
    engine.add_script(JID, "S", "- [quiet] good one\n- two")
    seen = []
    engine.score(JID, ["S"], asker(calls=seen), step=quiet)
    ours = [t for _, b in seen for _, t in b if "good one" in t]
    assert ours and all(t == "good one >> two" for t in ours)


def test_a_script_in_another_language_is_refused():
    ready()
    with pytest.raises(JudgeError, match="reads English"):
        engine.add_script(JID, "S", "- मेरी दादी ने कहा")


def test_a_stopped_run_goes_on_and_loses_nothing():
    ready()
    engine.add_script(JID, "S", "- good")
    n = [0]

    def flaky(*a):
        n[0] += 1
        if n[0] == 3:
            raise RuntimeError("dropped")
        return asker()(*a)
    with pytest.raises(JudgeError, match="resume"):
        engine.score(JID, ["S"], flaky, seed=9, step=quiet)
    calls = []
    run = engine.resume(JID, "screen_9", asker(calls=calls))
    assert len(calls) == 1 and len(run["answers"]["S"]) == 5 and run["done"]


def test_hand_removal_keeps_every_creator_balanced():
    make()
    clips.remove(JID, ["v001"])
    cs = store.clips(JID)
    for ch in ("c0", "c1", "c2"):
        got = [c["label"] for c in cs if c["ch"] == ch]
        assert sum(got) * 2 == len(got)


def test_hindi_joiners_are_not_spaces():
    assert core.same_words("क\u094d\u200dया", "क\u094dया") is None


def test_a_failed_read_is_never_filled_with_another_languages_captions():
    asked = []

    def run(args, timeout=0, **kw):
        asked.append(args[args.index("--sub-langs") + 1])
        return subprocess.CompletedProcess(args, 1, "", "network")
    assert clips.captions("abcdef12345", ["hi-orig", "hi"], run) == "" and asked == ["hi-orig"]


def test_only_the_subscription_is_used_whoever_calls(monkeypatch, tmp_path):
    from reelgen import llm as L
    made = []

    class Fake:
        backends = ["claude_code", "api"]
        client = object()

        def __init__(self, cfg, log):
            made.append(self)

        def ask(self, *a, **k):
            return {"clips": [row("K1", 1)]}
    monkeypatch.setattr(L, "LLM", Fake)
    engine.llm_ask({})({}, [("K1", "x")], "m", tmp_path)
    assert made[0].backends == ["claude_code"] and made[0].client is None
    monkeypatch.setattr(Fake, "backends", ["api"])
    with pytest.raises(JudgeError, match="subscription"):
        engine.llm_ask({})({}, [("K1", "x")], "m", tmp_path)


# ------------------------------------------------------------------------------------ and what broke the second time

def test_the_same_words_under_three_names_in_one_run_are_refused():
    ready()
    for n in ("A1", "A2", "A3"):
        engine.add_script(JID, n, "- good line")
    with pytest.raises(JudgeError, match="same words"):
        engine.score(JID, ["A1", "A2", "A3"], asker(), stage="confirm", step=quiet)


def test_no_clip_comes_out_after_practice():
    make()
    engine.practice(JID, asker(), step=quiet)
    with pytest.raises(JudgeError, match="choosing the result"):
        clips.remove(JID, ["v001"])


def test_two_processes_never_ask_one_run_and_a_finished_run_stays():
    ready()
    engine.add_script(JID, "S", "- good")
    other = []

    def ask(spec, batch, model, log):
        if not other:
            try:
                engine.resume(JID, "confirm_4", asker(lambda t: 1))
            except JudgeError as e:
                other.append(str(e))
        return asker()(spec, batch, model, log)
    run = engine.score(JID, ["S"], ask, stage="confirm", seed=4, step=quiet)
    assert other and "another process" in other[0]
    assert engine.resume(JID, "confirm_4", asker(lambda t: 1)) == run and engine.confirmed(JID, "good")


def test_a_dropped_test_was_still_a_test_everywhere(tmp_path, monkeypatch):
    make()

    def dead(*a):
        raise RuntimeError("no")
    with pytest.raises(RuntimeError):
        engine.calibrate(JID, dead, step=quiet)
    tx = store.texts(JID)
    store.save({**store.load(JID), "id": "again", "question": "another"})
    store.write(store.shared("again") / "clips.json", store.read(store.shared(JID) / "clips.json"))
    store.write(store.local("again") / "texts.json", tx)
    with pytest.raises(JudgeError, match="already used to test talks"):
        engine.calibrate("again", asker(), step=quiet)
    monkeypatch.setattr(store, "LOCAL", tmp_path / "elsewhere")
    store.write(store.local(JID) / "texts.json", tx)
    with pytest.raises(JudgeError, match="somewhere else"):
        engine.calibrate(JID, asker(), step=quiet)
    store.save({**store.load(JID), "question": "another"})
    with pytest.raises(JudgeError, match="start a new judge"):
        engine.calibrate(JID, asker(), step=quiet)


def test_a_stopped_practice_try_is_counted_and_never_mixes_with_another():
    make()
    n = [0]

    def flaky(*a):
        n[0] += 1
        if n[0] == 4:
            raise RuntimeError("dropped")
        return asker(lambda t: 1)(*a)
    with pytest.raises(RuntimeError):
        engine.practice(JID, flaky, question="A", step=quiet)
    calls = []
    t = engine.practice(JID, asker(calls=calls), question="B", step=quiet)
    assert t["tries"] == 2 and t["auc"] == 1.0 and len(calls) == 10
    engine.ask_as(JID, question="B")
    assert store.load(JID)["question"] == "B"
    engine.calibrate(JID, asker(), step=quiet)
    with pytest.raises(JudgeError, match="has started"):
        engine.ask_as(JID, question="C")


def test_the_bars_rules_are_the_tests_rules():
    make()
    engine.calibrate(JID, asker(lambda t: 50), step=quiet)
    d = store.load(JID)
    store.save({**d, "trust_auc": 0.51, "bar": {**d["bar"], "rule": "fixed", "line": 1}})
    b = engine.make_bar(JID)
    assert b["trust_auc"] == 0.70 and b["rule"]["rule"] == "percentile" and not any(b["vote"].values())


def test_youtubes_translations_are_never_taken():
    asked = []

    def run(args, timeout=0, **kw):
        asked.append((args[args.index("--sub-langs") + 1], "--write-auto-subs" in args))
        return subprocess.CompletedProcess(args, 0, "", "")
    clips.captions("abcdef12345", ["hi-orig", "hi"], run)
    assert asked == [("hi-orig", True), ("hi", False)]


def test_length_is_what_the_jury_reads():
    ready()
    with pytest.raises(JudgeError, match="one part at a time"):
        engine.add_script(JID, "S", "\n".join("good words said here " + "x" * 2 for _ in range(80)))


def test_an_unscored_control_takes_its_corrected_words():
    ready()
    engine.add_script(JID, "L", "- good old")
    engine.set_control(JID, "L")
    engine.add_script(JID, "L", "- good new")
    engine.set_control(JID, "L")
    assert "new" in engine.script(JID, "L")


def test_practised_clips_are_never_another_judges_held_back_clips():
    make()
    engine.practice(JID, asker(), step=quiet)
    d = store.read(store.shared(JID) / "clips.json")
    store.save({**store.load(JID), "id": "again"})
    store.write(store.shared("again") / "clips.json", {"clips": d["clips"][2:]})
    store.write(store.local("again") / "texts.json", store.texts(JID))
    with pytest.raises(JudgeError, match="already used"):
        engine.calibrate("again", asker(), step=quiet)


def test_a_control_corrected_without_its_flag_is_corrected():
    ready()
    engine.add_script(JID, "L", "- good old")
    engine.set_control(JID, "L")
    engine.add_script(JID, "L", "- good new")
    assert "new" in engine.script(JID, "L")
