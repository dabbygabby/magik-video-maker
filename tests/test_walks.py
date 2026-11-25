"""Walks turn the character the way it goes (decision 0032): which drawing a walk uses, the turn back after it, and
the cases that stay as planned."""
from __future__ import annotations

from reelgen import walks

ALL = ["front", "three_quarter", "side", "back"]


def test_the_direction_picks_the_drawing():
    assert walks.walk_view(0.3, 0.0, ALL) == ("side", "right")
    assert walks.walk_view(-0.3, 0.02, ALL) == ("side", "left")
    assert walks.walk_view(0.02, 0.2, ALL) == ("front", None)          # down the frame: towards the camera
    assert walks.walk_view(0.0, -0.2, ALL) == ("back", None)           # up the frame: away
    assert walks.walk_view(0.01, 0.01, ALL) is None                    # a shuffle keeps its drawing
    assert walks.walk_view(0.3, 0.0, ["front", "three_quarter"]) == ("three_quarter", "right")
    assert walks.walk_view(0.0, -0.2, ["front"]) == ("front", None)


def _shot(acts, end=6.0, **c) -> dict:
    ch = {"id": "r", "x": 0.4, "y": 0.68, "view": "front", "facing": "right", "pose": "standing", "actions": acts}
    ch.update(c)
    return {"id": "s", "start": 0.0, "end": end, "characters": [ch]}


def _walk(t, dur, x, y=0.68) -> dict:
    return {"kind": "walk_to", "t": t, "dur": dur, "x": x, "y": y}


def _seq(shot) -> list[tuple]:
    return [(a["kind"], a["t"], a.get("view"), a.get("facing")) for a in shot["characters"][0]["actions"]]


def test_a_walk_turns_out_and_back():
    s = _shot([_walk(0.5, 1.5, 0.8)])
    walks.add_walk_turns([s], {"r": ALL})
    assert _seq(s) == [("turn", 0.5, "side", "right"), ("walk_to", 0.5, None, None),
                       ("turn", 2.12, "front", "right")]
    assert all(a.get("auto") == "walk" for a in s["characters"][0]["actions"] if a["kind"] == "turn")


def test_walks_in_a_row_go_back_to_the_drawing_before_the_first():
    s = _shot([_walk(0.5, 1.5, 0.8), _walk(2.1, 1.5, 0.3)])
    walks.add_walk_turns([s], {"r": ALL})
    turns = [x for x in _seq(s) if x[0] == "turn"]
    assert turns == [("turn", 0.5, "side", "right"), ("turn", 2.1, "side", "left"), ("turn", 3.72, "front", "right")]


def test_a_walk_at_the_end_of_the_shot_stays_turned():
    s = _shot([_walk(4.0, 1.9, 0.9)], end=6.0)
    walks.add_walk_turns([s], {"r": ALL})
    assert [x for x in _seq(s) if x[0] == "turn"] == [("turn", 4.0, "side", "right")]


def test_a_seated_character_and_a_shuffle_are_left_alone():
    s = _shot([_walk(0.5, 1.0, 0.8)], pose="sitting")
    walks.add_walk_turns([s], {"r": ALL})
    assert [x[0] for x in _seq(s)] == ["walk_to"]
    s = _shot([_walk(0.5, 1.0, 0.41)])
    walks.add_walk_turns([s], {"r": ALL})
    assert [x[0] for x in _seq(s)] == ["walk_to"]


def test_a_planned_turn_becomes_the_drawing_to_come_back_to():
    turn = {"kind": "turn", "t": 0.2, "view": "three_quarter", "facing": "left"}
    s = _shot([turn, _walk(0.5, 1.0, 0.8)])
    walks.add_walk_turns([s], {"r": ALL})
    assert _seq(s)[-1] == ("turn", 1.62, "three_quarter", "left")


def test_already_facing_the_way_it_walks_needs_no_turn_in():
    s = _shot([_walk(0.5, 1.0, 0.8)], view="side", facing="right")
    walks.add_walk_turns([s], {"r": ALL})
    assert [x[0] for x in _seq(s)] == ["walk_to"]
