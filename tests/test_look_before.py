"""The eyes lead (principle 2, anticipation; rule storyboard.look-before): just before something happens in a shot,
the others there glance its way."""
from reelgen import acting


def _shot(**kw):
    s = {"id": "s1", "start": 0.0, "end": 4.0, "framing": "wide",
         "characters": [{"id": "a", "x": 0.3, "view": "front"}, {"id": "b", "x": 0.7, "view": "front"}],
         "props": []}
    s.update(kw)
    return s


def _looks(shot, cid):
    c = next(c for c in shot["characters"] if c["id"] == cid)
    return [m for m in c.get("acting") or [] if m["do"] in ("look_left", "look_right")]


def test_a_prop_arriving_draws_the_eyes_just_before_it_lands():
    s = _shot(props=[{"id": "phone", "x": 0.9, "enter_t": 2.0, "motion": "slide_in"}])
    out = acting.add_look_before([s], [], [])[0]
    for cid in ("a", "b"):
        (m,) = _looks(out, cid)
        assert m["do"] == "look_right"
        assert m["t"] == round(2.0 - acting.STAGING_DEFAULTS["look_before_s"], 3)
        assert m["speed"] == "quick" and m["size"] == "small"
        assert m["t"] + m["dur"] > 2.0                       # still looking when it lands
    assert "acting" not in s["characters"][0]                # the input is left alone


def test_the_glance_goes_the_way_the_thing_is():
    s = _shot(props=[{"id": "lamp", "x": 0.1, "enter_t": 2.0}])
    out = acting.add_look_before([s], [], [])[0]
    assert [m["do"] for m in _looks(out, "a")] == ["look_left"]
    assert [m["do"] for m in _looks(out, "b")] == ["look_left"]


def test_a_reveal_line_draws_the_listeners_to_its_subject():
    s = _shot()
    lines = [{"start": 2.0, "end": 3.5, "speaker": "b", "beat": "reveal"}]
    out = acting.add_look_before([s], lines, [])[0]
    assert [m["do"] for m in _looks(out, "a")] == ["look_right"]  # a looks at b
    assert _looks(out, "b") == []                                 # the subject itself doesn't


def test_other_beats_and_held_or_starting_props_draw_nothing():
    s = _shot(props=[{"id": "cup", "x": 0.9, "enter_t": 0.0}, {"id": "bag", "x": 0.9, "enter_t": 2.0, "held_by": "a"}])
    lines = [{"start": 2.0, "end": 3.0, "speaker": "b", "beat": "turn"}]
    out = acting.add_look_before([s], lines, [])[0]
    assert _looks(out, "a") == [] and _looks(out, "b") == []


def test_nobody_glances_who_cannot_or_is_busy():
    lead = acting.STAGING_DEFAULTS["look_before_s"]
    chars = [
        {"id": "back", "x": 0.2, "view": "back"},
        {"id": "busy", "x": 0.25, "acting": [{"t": 1.8, "do": "nod"}]},
        {"id": "held", "x": 0.3, "acting": [{"t": 1.0, "do": "hold", "dur": 1.5}]},
        {"id": "frozen", "x": 0.32, "acting": [{"t": 0.5, "do": "freeze"}]},
        {"id": "talks", "x": 0.35, "speaking": [{"start": 1.0, "end": 2.5}]},
        {"id": "right_there", "x": 0.88},
        {"id": "free", "x": 0.4},
    ]
    s = _shot(characters=chars, props=[{"id": "door", "x": 0.9, "enter_t": 2.0}])
    out = acting.add_look_before([s], [], [])[0]
    looked = {c["id"] for c in out["characters"] if _looks(out, c["id"])}
    assert looked == {"free"}
    (m,) = _looks(out, "free")
    assert m["t"] == round(2.0 - lead, 3)


def test_no_glance_too_early_in_the_shot_or_inside_the_beat_before_the_cut():
    early = _shot(props=[{"id": "p", "x": 0.9, "enter_t": 0.3}])
    late = _shot(props=[{"id": "p", "x": 0.9, "enter_t": 3.95}])
    for s in (early, late):
        out = acting.add_look_before([s], [], [])[0]
        assert _looks(out, "a") == [] and _looks(out, "b") == []


def test_a_walk_moves_where_the_glance_starts_from():
    c = {"id": "a", "x": 0.2, "actions": [{"kind": "walk_to", "t": 0.2, "dur": 1.0, "x": 0.95}]}
    s = _shot(characters=[c], props=[{"id": "p", "x": 0.6, "enter_t": 2.5}])
    out = acting.add_look_before([s], [], [])[0]
    assert [m["do"] for m in _looks(out, "a")] == ["look_left"]   # by then a stands right of the prop


def test_the_numbers_come_from_the_config():
    s = _shot(props=[{"id": "p", "x": 0.9, "enter_t": 2.0}])
    out = acting.add_look_before([s], [], [], {"look_before_s": 0.6, "look_before_after_s": 0.2})[0]
    (m,) = _looks(out, "a")
    assert m["t"] == 1.4 and m["dur"] == 0.8


def test_the_glances_are_small_so_they_never_compete_or_break_a_held_cut():
    s = _shot(framing="close_up", props=[{"id": "p", "x": 0.9, "enter_t": 2.0}])
    out = acting.add_look_before([s], [], [])
    assert acting.competing_actions(out) == []
    assert acting.focus_problems(out, []) == []


def test_the_rule_is_in_the_rulebook_with_its_settings():
    import json
    from pathlib import Path
    draft = json.loads((Path(__file__).resolve().parents[1] / "rules/rulebook/draft.json").read_text())
    rule = next(r for r in draft["rules"] if r["id"] == "storyboard.look-before")
    keys = {s["key"]: s["value"] for s in rule["settings"]}
    assert keys == {k: acting.STAGING_DEFAULTS[k] for k in ("look_before_s", "look_before_after_s", "look_before_min_dx")}
