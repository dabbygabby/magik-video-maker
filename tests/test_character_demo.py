"""Animation test (reelgen/character_demo.py): the moves it plays, the plan and page data it builds, and the studio
wiring (start, design view)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from test_studio_design import drawn_cast, story  # noqa: F401 - story is a fixture
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import character_demo as ct
from reelgen import composer
from reelgen import rig as rigmod
from reelgen.stages import s5_plan
from reelgen.studio import stories, story_design, tasks

RAVI = {"id": "ravi", "name": "Ravi", "svg": "characters/ravi.svg"}


def test_a_rigged_character_plays_every_gesture_a_drawing_only_the_old_arm_moves():
    rigged = [s["label"] for s in ct.segments(RAVI, True)]
    drawn = ct.segments(RAVI, False)
    # every gesture, a sided one once with the right arm (the left is its mirror; decision 0038)
    assert all(ct._hum(g) in rigged for g in rigmod.gesture_names() if not g.endswith("_l"))
    assert {g[:-2] for g in rigmod.gesture_names() if g.endswith("_l")} <= {g[:-2] for g in ct.gestures_shown(True)}
    played = {do for s in drawn for do, _, _ in s.get("acting") or []}
    assert not played & set(rigmod.gesture_names()) and {"arm_raise_r", "point_l"} <= played
    for segs in (ct.segments(RAVI, True), drawn):
        assert {"Talking", "Scared", "Walking right and back", "Turning"} <= {s["label"] for s in segs}


def test_labels_name_the_side_once():
    assert ct._hum("arm_raise_r") == "Arm raise (right)" and ct._hum("fist_pump_l") == "Fist pump (left)"
    assert ct._hum("hands_on_head") == "Hands on head" and ct._hum("shrug") == "Shrug"


def test_extra_views_and_stances_get_their_own_moves():
    c = {**RAVI, "views": {"three_quarter": {"svg": "x.svg"}}, "poses": {"standing": {}, "sitting": {}}}
    labels = [s["label"] for s in ct.segments(c, False)]
    assert "Turnaround: three-quarter" in labels and "Sitting" in labels and "Standing" not in labels


def test_plan_is_one_shot_with_known_moves_labels_and_talk():
    plan, talk = ct.build_plan(RAVI, True, "story-design")
    segs = ct.segments(RAVI, True)
    assert plan["duration"] == pytest.approx(sum(s["dur"] for s in segs) + ct.END_HOLD)
    (shot,) = plan["shots"]
    assert shot["setting"] == ct.SET_ID and shot["start"] == 0 and shot["end"] == plan["duration"]
    (actor,) = shot["characters"]
    assert all(a["do"] in s5_plan.ACTIONS for a in actor["acting"])
    assert all(0 < a["t"] and a["t"] + a["dur"] < plan["duration"] for a in actor["acting"])
    kinds = [a["kind"] for a in actor["actions"]]
    # the plain walk and every mood's walk (decision 0038), out and back; walks get their own turns (decision 0032)
    assert kinds.count("walk_to") == 2 * (1 + len(ct.acting.MOODS)) and kinds.count("turn") >= 2
    assert actor["speaking"] == [{"start": a, "end": b} for a, b in talk] and len(talk) == 2
    caps = plan["captions"]
    assert [c["text"] for c in caps] == [s["label"] for s in segs]
    assert all(a["end"] <= b["start"] for a, b in zip(caps, caps[1:]))


def test_the_walk_stays_inside_the_zoomed_frame():
    plan, _ = ct.build_plan(RAVI, False, "s")
    half = 0.5 / ct.ZOOM
    xs = [a["x"] for a in plan["shots"][0]["characters"][0]["actions"] if a["kind"] == "walk_to"]
    assert all(0.5 - half + 0.1 < x < 0.5 + half - 0.1 for x in xs)


def test_envelope_talks_only_inside_the_windows():
    env_ = ct.envelope(4.0, [(1.0, 2.0)])
    v = env_["values"]
    assert env_["frames"] == len(v) == 120 and all(0 <= x <= 1 for x in v)
    assert not any(v[:29]) and not any(v[61:])
    assert max(v[30:60]) > 0.45 and min(v[30:60]) < 0.15     # open and closed mouths both happen


def test_stage_has_the_layers_the_kit_hides_in_front_of_the_actors():
    svg = ct.stage_svg({"ground": "#112233", "ink": "#ffffff", "shadow": "#000000"})
    ids = {g.get("id") for g in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}g")}
    assert {"sky", "ground"} <= ids
    _, front = composer.split_set_layers(svg)
    assert front.count('display="none"') == 2      # nothing of the stage is painted over the character


def test_start_needs_a_drawn_character_and_names_the_task(story, monkeypatch):  # noqa: F811
    with pytest.raises(KeyError):
        story_design.start_character_test(story.id, "nobody")
    with pytest.raises(stories.Conflict, match="Ravi isn't drawn"):
        story_design.start_character_test(story.id, "ravi")
    drawn_cast(story, monkeypatch)
    t = story_design.start_character_test(story.id, "ravi")
    assert t.action == "character_test" and t.label == "Animation test · Ravi"
    assert tasks.read_raw(t.id)["params"] == {"story": story.id, "character": "ravi"}


def test_design_view_shows_the_test_once_made(story, monkeypatch):  # noqa: F811
    drawn_cast(story, monkeypatch)
    assert story_design.design_view(story.id).characters[0].test_video is None
    (story.bdir / ct.clip_file("ravi")).write_bytes(b"mp4")
    src = story_design.design_view(story.id).characters[0].test_video
    assert src.endswith(".mp4?v=" + src.rsplit("=", 1)[1]) and "ravi_test.mp4" in src


def test_run_renders_with_the_story_config(story, monkeypatch):  # noqa: F811
    seen = {}
    monkeypatch.setattr(ct, "make", lambda bp, cid, cfg, step: seen.update(bp=bp, cid=cid, cfg=cfg))
    out = story_design.run_character_test({"params": {"story": story.id, "character": "ravi"}}, {"fps": 30},
                                          lambda s: None)
    assert out == {"kind": "story", "id": story.id, "step": "cast"}
    assert seen["bp"] == story.bp and seen["cid"] == "ravi" and seen["cfg"]["fps"] == 30
    drawn_cast(story, monkeypatch)
    started = story_design.start_character_test(story.id, "ravi")
    tasks.update(started.id, status="done", result=out)
    assert tasks.get(started.id).result.step == "cast"      # the API's task type accepts the result
