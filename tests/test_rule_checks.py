"""Reel-study numbers measured against the rulebook's measure rules (decision 0022): faces, picture changes, the
script's numbers, `evaluate` for each pass kind, and the entry points on a temp rulebook folder (no network)."""
from __future__ import annotations

import json
import shutil

import pytest

from reelgen import rule_checks as rc, rulebook
from reelgen.config import ROOT


def shot(sid, start, end, *, chars=True):
    return {"id": sid, "start": start, "end": end, "characters": [{"id": "a"}] if chars else []}


def frames(folder, shades):
    """One PNG per second, each a flat grey of the given shade (0-255)."""
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, g in enumerate(shades):
        f = folder / f"frame-{i:02d}-at-{i}s.png"
        Image.new("L", (90, 160), g).save(f)
        out.append(f)
    return out


def measure_rule(rid, step, measure, passing, row, unit="", kinds=None, title=None):
    r = {"id": rid, "title": title or rid, "status": "active",
         "check": {"engine": "measure", "step": step, "id": rid.upper(), "measure": measure, "unit": unit,
                   "pass": passing, "row": row}}
    if kinds:
        r["kinds"] = kinds
    return r



@pytest.fixture()
def folder(tmp_path, monkeypatch):
    f = tmp_path / "rulebook"
    f.mkdir()
    shutil.copy(ROOT / "rules" / "rulebook" / "v2.json", f / "v2.json")
    monkeypatch.setattr(rulebook, "FOLDER", f)
    return f


# ------------------------------------------------------------------------------------------ measuring

def test_faces_come_from_the_plan():
    plan = {"duration": 10.0, "shots": [shot("s1", 0.0, 4.0, chars=False), shot("s2", 4.0, 10.0)]}
    assert rc.faces(plan) == {"face_share": 0.6, "face_in_first_3s": False}
    plan["shots"][0]["characters"] = [{"id": "a"}]
    assert rc.faces(plan) == {"face_share": 1.0, "face_in_first_3s": True}


def test_frame_changes_measure_exactly_like_the_reel_study(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "examples" / "reel-study" / "game"))
    import anatomy
    fs = frames(tmp_path, [10, 10, 10, 10, 200, 202, 60, 60, 61, 140])
    mine = rc.frame_changes(fs)
    theirs = anatomy.picture_changes(dict(enumerate(fs)))
    assert (rc.CHANGE, rc.STILL) == (anatomy.CHANGE, anatomy.STILL)
    for k in ("seconds", "big_changes", "changes_per_10s", "longest_still_s"):
        assert mine[k] == theirs[k]
    assert mine == {"seconds": 10, "big_changes": 3, "changes_per_10s": 3.0, "longest_still_s": 3}


def test_script_measures():
    lines = [{"start": 0.0, "beat": "hook", "text": "one two three"},
             {"start": 4.0, "beat": "proof", "hinglish": "four five"},
             {"start": 10.0, "beat": "turn", "text": "six"},
             {"start": 15.0, "beat": "turn", "text": "seven"},
             {"start": 20.0, "beat": "reveal", "text": "eight nine ten"}]
    m = rc.script_measures(lines, 40.0)
    assert m == {"proof_s": 4.0, "words_per_s": 10 / 40, "turns_per_min": 3.0, "payoff_share": 0.5}
    none = rc.script_measures([{"start": 0.0, "beat": "hook", "text": "a"}], 10.0)
    assert none["proof_s"] is None and none["payoff_share"] is None and none["turns_per_min"] == 0.0
    assert rc.script_measures([], 10.0)["words_per_s"] is None


# ------------------------------------------------------------------------------------------ judging

def test_evaluate_each_pass_kind():
    row = {"low": 2.0, "high": 4.0, "median": 3.0, "n": 38}
    rules = [measure_rule("a", "retention", "words_per_s", "within", row),
             measure_rule("b", "animation", "changes_per_10s", "at_least_low", row),
             measure_rule("c", "animation", "longest_still_s", "at_most_high", row, unit="s"),
             measure_rule("d", "storyboard", "face_in_first_3s", "is_true", {"n": 38}),
             measure_rule("e", "storyboard", "face_share", "at_least_low", {"low": 0.67, "high": 1.0, "median": 0.97,
                                                                           "n": 38}, unit="%"),
             {"id": "x", "title": "x", "check": {"engine": "retention"}}]

    def run(vals):
        return {c["id"]: c for c in rc.evaluate(rules, vals, 7)}
    ok = run({"words_per_s": 3.0, "changes_per_10s": 2.0, "longest_still_s": 4.0, "face_in_first_3s": True,
              "face_share": 0.7})
    assert {k: v["status"] for k, v in ok.items()} == {"study-A": "pass", "study-B": "pass", "study-C": "pass",
                                                       "study-D": "pass", "study-E": "pass"}
    bad = run({"words_per_s": 4.5, "changes_per_10s": 1.9, "longest_still_s": 4.1, "face_in_first_3s": False,
               "face_share": 0.5, "proof_s": None})
    assert {v["status"] for v in bad.values()} == {"warn"}
    assert "longest still stretch 4.1 s" in bad["study-C"]["detail"] and "4 s" in bad["study-C"]["detail"]
    assert "measured on the animation" in bad["study-B"]["detail"]
    assert "no face in the first 3 s" in bad["study-D"]["detail"] and "winning reels: a face in the first 3 s" in bad["study-D"]["detail"]
    assert "50%" in bad["study-E"]["detail"] and "67% to 100% (median 97%)" in bad["study-E"]["detail"]
    assert bad["study-A"]["why"] == "Measured on 38 reels that did well (rule a, rulebook v7). Advice, not a rule."
    assert bad["study-A"]["line"] is None
    assert rc.evaluate(rules, {}, 7) == []        # nothing measured, nothing judged


# ------------------------------------------------------------------------------------------ the rulebook entry points

def test_storyboard_and_animation_checks(folder):
    plan = {"duration": 10.0, "shots": [shot("s1", 0, 5, chars=False), shot("s2", 5, 10)]}
    sb = {c["id"]: c for c in rc.storyboard_checks(plan, None)}
    assert set(sb) == {"study-N09", "study-P14"}                       # faces only: the plan cannot see the motion
    assert sb["study-N09"]["status"] == "warn" and "50%" in sb["study-N09"]["detail"]
    assert sb["study-P14"]["status"] == "warn" and "rulebook v2" in sb["study-N09"]["why"]
    measured = {"seconds": 10, "big_changes": 1, "changes_per_10s": 1.0, "longest_still_s": 4}
    an = {c["id"]: c for c in rc.animation_checks(plan, measured, None)}
    assert set(an) == {"study-N07", "study-N08", "study-N09", "study-P14"}
    assert an["study-N07"]["status"] == "warn" and an["study-N08"]["status"] == "warn"
    assert {c["id"] for c in rc.animation_checks(plan, None, None)} == {"study-N09", "study-P14"}
    ok = {"seconds": 10, "big_changes": 3, "changes_per_10s": 3.0, "longest_still_s": 1}
    assert {c["id"]: c["status"] for c in rc.animation_checks(plan, ok, None)}["study-N08"] == "pass"
    assert rc.storyboard_checks({"duration": 10.0, "shots": []}, None) == []


def test_script_checks_pick_rules_for_the_kind(folder):
    book = json.loads((folder / "v2.json").read_text())
    book["version"] = 3
    book["rules"] += [
        measure_rule("study.t1", "retention", "turns_per_min", "at_least_low", {"low": 3, "high": 6, "median": 4, "n": 9},
                     kinds={"format": ["story"]}, title="Turns a minute"),
        measure_rule("study.t2", "retention", "words_per_s", "within", {"low": 2, "high": 3, "median": 2.5, "n": 9},
                     kinds={"format": ["list"]}, title="Words a second")]
    (folder / "v3.json").write_text(json.dumps(book))
    lines = [{"start": 0.0, "beat": "hook", "text": "a b c"}, {"start": 8.0, "beat": "turn", "text": "d"}]
    story = rc.script_checks(lines, 30.0, {"format": "story", "production": "animation", "language": "hinglish"})
    assert [c["id"] for c in story] == ["study-STUDY.T1"] and story[0]["status"] == "warn"
    listy = rc.script_checks(lines, 30.0, {"format": "list", "production": "animation", "language": "hinglish"})
    assert [c["id"] for c in listy] == ["study-STUDY.T2"]
    assert {c["id"] for c in rc.script_checks(lines, 30.0, None)} == {"study-STUDY.T1", "study-STUDY.T2"}
    old = rc.script_checks(lines, 30.0, None, version=2)               # an older version has none of these
    assert old == []
    assert rc.script_checks([], 30.0, None) == []


def test_nothing_published_gives_no_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(rulebook, "FOLDER", tmp_path / "none")
    plan = {"duration": 10.0, "shots": [shot("s1", 0, 10)]}
    assert rc.storyboard_checks(plan, None) == [] and rc.animation_checks(plan, {"seconds": 1}, None) == []
    assert rc.script_checks([{"start": 0, "beat": "turn", "text": "a"}], 10.0, None) == []


def test_a_given_book_is_used_instead_of_the_published_one(tmp_path, monkeypatch):
    monkeypatch.setattr(rulebook, "FOLDER", tmp_path / "none")     # nothing published
    book = {"version": 9, "rules": [measure_rule("t", "retention", "turns_per_min", "at_least_low",
                                                 {"low": 3, "high": 6, "median": 4, "n": 5}),
                                    measure_rule("f", "storyboard", "face_in_first_3s", "is_true", {"n": 5})]}
    lines = [{"start": 0.0, "beat": "turn", "text": "a"}]
    c = rc.script_checks(lines, 30.0, None, book=book)
    assert [x["id"] for x in c] == ["study-T"] and "rulebook v9" in c[0]["why"]
    plan = {"duration": 10.0, "shots": [shot("s1", 0, 10)]}
    assert [x["id"] for x in rc.storyboard_checks(plan, None, book=book)] == ["study-F"]
    assert [x["id"] for x in rc.animation_checks(plan, None, None, book=book)] == ["study-F"]


NEW = [("voices", "pitch_range_st", "within", {"low": 4, "high": 8, "median": 6, "n": 9}),
       ("voices", "loudness_range_db", "at_least_low", {"low": 8, "high": 14, "median": 10, "n": 9}),
       ("voices", "emphasis_per_10s", "at_least_low", {"low": 3, "high": 6, "median": 4, "n": 9}),
       ("voices", "pause_before_payoff_s", "at_least_low", {"low": 0.4, "high": 1, "median": 0.6, "n": 9}),
       ("sound", "music_share", "within", {"low": 0.5, "high": 0.9, "median": 0.7, "n": 9}),
       ("sound", "music_under_voice", "at_most_high", {"low": 0.2, "high": 0.5, "median": 0.3, "n": 9}),
       ("sound", "music_level_db", "within", {"low": -20, "high": -10, "median": -15, "n": 9}),
       ("sound", "sfx_per_10s", "at_least_low", {"low": 2, "high": 5, "median": 3, "n": 9}),
       ("sound", "hit_on_turn_share", "at_least_low", {"low": 0.5, "high": 1, "median": 0.8, "n": 9}),
       ("animation", "words_per_caption", "within", {"low": 1.5, "high": 3, "median": 2, "n": 9}),
       ("animation", "caption_band_y", "within", {"low": 0.5, "high": 0.7, "median": 0.6, "n": 9}),
       ("animation", "caption_text_height", "within", {"low": 0.03, "high": 0.06, "median": 0.04, "n": 9})]


@pytest.fixture()
def study_book(folder):
    book = json.loads((folder / "v2.json").read_text())
    book["version"] = 3
    book["rules"] += [{**measure_rule(f"study.{m}", step, m, p, row, title=m), "source": "reel_study"}
                      for step, m, p, row in NEW]
    (folder / "v3.json").write_text(json.dumps(book))
    rulebook.validate(book)
    return book


def test_voice_and_sound_checks(study_book):
    voice = {"pitch_range_st": 6.0, "loudness_range_db": 5.0, "emphasis_per_10s": 4.0, "pause_before_payoff_s": None}
    v = {c["id"]: c["status"] for c in rc.voice_checks(voice, None)}
    assert v == {"study-STUDY.PITCH_RANGE_ST": "pass", "study-STUDY.LOUDNESS_RANGE_DB": "warn",
                 "study-STUDY.EMPHASIS_PER_10S": "pass"}
    sound = {"music_share": 0.7, "music_under_voice": 0.9, "music_level_db": None, "sfx_per_10s": 1.0,
             "hit_on_turn_share": 1.0}
    s = {c["id"]: c["status"] for c in rc.sound_checks(sound, None)}
    assert s == {"study-STUDY.MUSIC_SHARE": "pass", "study-STUDY.MUSIC_UNDER_VOICE": "warn",
                 "study-STUDY.SFX_PER_10S": "warn", "study-STUDY.HIT_ON_TURN_SHARE": "pass"}
    assert rc.voice_checks(None, None) == [] and rc.sound_checks({}, None) == []


def test_caption_checks_in_animation(study_book):
    plan = {"duration": 10.0, "shots": [shot("s1", 0, 10)],
            "captions": [{"text": "a b c", "words": ["a", "b", "c"]}, {"text": "d"}]}
    cfg = {"caption_band_y": 660, "caption_font_size": 137}
    an = {c["id"]: c for c in rc.animation_checks(plan, None, None, cfg=cfg)}
    assert an["study-STUDY.WORDS_PER_CAPTION"]["status"] == "pass"      # (3 + 1) / 2 = 2
    assert an["study-STUDY.CAPTION_BAND_Y"]["status"] == "pass"         # (660 + 600 / 2) / 1920 = 0.5
    assert an["study-STUDY.CAPTION_TEXT_HEIGHT"]["status"] == "pass"    # 137 * 0.7 / 1920 = 0.05
    d = rc.caption_measures(plan, None)
    assert d["caption_band_y"] == 0.58 and d["caption_text_height"] == 0.026   # today: centre 58% down, 2.6% tall


def test_anatomy_of_uses_turns_and_reveal():
    part = {"scenes": [{"id": "a", "lines": [{"beat": "hook"}, {"beat": "turn"}, {"beat": "reveal"}]}]}
    lines = [{"scene": "a", "i": i, "start": 2.0 * i} for i in range(3)]
    assert rc.anatomy_of(part, lines) == {"read": {"turns": [{"t": 2.0}], "payoff": {"t": 4.0}}}
