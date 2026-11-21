"""Re-timing a storyboard planned on estimated line times to the real voice (reelgen.retime)."""
from __future__ import annotations

import json

import pytest

from reelgen import retime

OLD = [{"scene": "s1", "i": 0, "start": 0.2, "end": 2.0}, {"scene": "s1", "i": 1, "start": 2.15, "end": 4.0}]
NEW = [{"scene": "s1", "i": 0, "start": 0.3, "end": 3.0, "hinglish": "Papa hans diye"},
       {"scene": "s1", "i": 1, "start": 3.4, "end": 5.0, "hinglish": "Bhejo usse"}]
WORDS = [{"w": "Papa", "start": 0.3, "end": 0.8}, {"w": "hans", "start": 0.8, "end": 1.2},
         {"w": "diye.", "start": 1.2, "end": 3.0}, {"w": "Bhejo", "start": 3.4, "end": 4.0},
         {"w": "usse.", "start": 4.0, "end": 5.0}]
PART = {"part": 1, "hook_text": "Hook card", "cta_text": "Send it", "cta_kind": "send",
        "scenes": [{"id": "s1", "lines": [{"beat": "hook", "hinglish": "Papa hans diye"},
                                          {"beat": "cta", "hinglish": "Bhejo usse"}]}]}
PLAN = {"duration": 4.6, "shots": [
    {"id": "a", "start": 0.0, "end": 2.075, "characters": [
        {"id": "papa", "acting": [{"t": 1.1, "do": "brows_raise", "dur": 0.5}],
         "actions": [{"kind": "walk_to", "t": 0.2, "dur": 1.8}], "speaking": []}], "props": []},
    {"id": "b", "start": 2.075, "end": 4.6, "characters": [
        {"id": "papa", "acting": [{"t": 3.0, "do": "nod", "dur": None}], "speaking": [{"start": 2.15, "end": 4.0}]}],
     "props": [{"id": "phone", "enter_t": 2.15}]}],
    "captions": [{"id": "cap-0", "text": "Papa hans diye", "emphasis": "hans"}], "hud": {"stale": True}}


def test_anchors_and_map():
    pts = retime.anchors(OLD, NEW, 4.6, 5.5)
    assert pts == [(0.0, 0.0), (0.2, 0.3), (2.0, 3.0), (2.15, 3.4), (4.0, 5.0), (4.6, 5.5)]
    f = retime.time_map(pts)
    assert f(1.1) == pytest.approx(1.65)          # halfway through line 0 stays halfway
    assert f(2.075) == pytest.approx(3.2)         # inside the gap between the lines
    assert f(-1) == 0.0 and f(10) == 5.5          # flat beyond the ends


def test_anchors_skip_points_that_run_backwards():
    new = [dict(NEW[0]), {**NEW[1], "start": 2.5}]   # line 1 now starts before line 0 ends
    pts = retime.anchors(OLD, new, 4.6, 5.5)
    assert all(a1 > a0 and b1 >= b0 for (a0, b0), (a1, b1) in zip(pts, pts[1:]))
    assert (2.15, 2.5) not in pts


def test_lines_missing_from_the_new_voice_are_ignored():
    pts = retime.anchors(OLD, NEW[:1], 4.6, 5.5)
    assert pts == [(0.0, 0.0), (0.2, 0.3), (2.0, 3.0), (4.6, 5.5)]


def test_retime_plan_moves_every_time_with_its_line():
    out = retime.retime_plan(PLAN, PART, OLD, NEW, WORDS, 5.5)
    a, b = out["shots"]
    assert (a["start"], a["end"], b["start"], b["end"]) == (0.0, pytest.approx(3.2), pytest.approx(3.2), 5.5)
    ac = a["characters"][0]["acting"][0]
    assert ac["t"] == pytest.approx(1.65) and ac["dur"] == pytest.approx(0.75)
    walk = a["characters"][0]["actions"][0]
    assert walk["t"] == pytest.approx(0.3) and walk["dur"] == pytest.approx(2.7)
    assert b["characters"][0]["acting"][0]["dur"] is None        # an untimed beat keeps no duration
    assert b["characters"][0]["speaking"] == [{"start": 3.4, "end": 5.0}]
    assert b["props"][0]["enter_t"] == pytest.approx(3.4)
    assert out["duration"] == 5.5
    assert PLAN["shots"][0]["end"] == 2.075                       # the input is not changed


def test_retime_plan_rebuilds_captions_cards_and_beats():
    out = retime.retime_plan(PLAN, PART, OLD, NEW, WORDS, 5.5)
    caps = out["captions"]
    assert caps[0]["start"] == 0.3 and caps[0]["text"] == "Papa hans diye" and caps[0]["emphasis"] == "hans"
    assert all(c["emphasis"] is None for c in caps[1:])
    hook, cta = out["cards"]
    assert hook["kind"] == "hook" and hook["end"] == pytest.approx(3.3)
    assert cta["kind"] == "cta" and (cta["start"], cta["end"]) == (3.4, 5.5)
    assert [(x["beat"], x["start"]) for x in out["beats"]] == [("hook", 0.3), ("cta", 3.4)]
    assert "hud" not in out                                        # the part has no HUD: an old one is dropped


def test_emphasis_is_used_once_in_order():
    words = [{"w": "paise", "start": 0.3, "end": 0.9}, {"w": "gaye.", "start": 0.9, "end": 1.5},
             {"w": "Phir", "start": 2.0, "end": 2.4}, {"w": "paise.", "start": 2.4, "end": 3.0}]
    plan = {**PLAN, "captions": [{"emphasis": "paise"}]}
    caps = retime.retime_plan(plan, PART, OLD, NEW, words, 5.5)["captions"]
    assert [c["emphasis"] for c in caps] == ["paise", None]


def test_retime_job(tmp_path):
    for name, data in {"plan.json": PLAN, "part.json": PART, "lines.json": NEW, "words.json": {"words": WORDS},
                       "envelope.json": {"duration": 5.5}}.items():
        (tmp_path / name).write_text(json.dumps(data))
    assert retime.retime_job(tmp_path, OLD) is True
    plan = json.loads((tmp_path / "plan.json").read_text())
    assert plan["duration"] == 5.5 and plan["shots"][-1]["end"] == 5.5
    (tmp_path / "plan.json").unlink()
    assert retime.retime_job(tmp_path, OLD) is False
