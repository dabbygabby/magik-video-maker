"""A drawing marked data-mirror="never" (letters, a logo) is never flipped (reelgen/mirror.py)."""
import json

from reelgen import composer, mirror

MARKED = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900" data-mirror="never"><g id="body"/></svg>'
PLAIN = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"/></svg>'


def _shots():
    return [
        {"id": "s1", "start": 0, "end": 2, "characters": [
            {"id": "bot", "facing": "left", "actions": [{"kind": "turn", "t": 1.0, "facing": "right"}],
             "acting": [{"t": 0.5, "do": "nod"}]},
            {"id": "riley", "facing": "left", "actions": [{"kind": "turn", "t": 1.0, "facing": "right"}]}]},
        {"id": "s2", "start": 2, "end": 4, "characters": [
            {"id": "bot", "facing": "right", "actions": [{"kind": "turn", "t": 3.0, "facing": "left", "view": "front"}]}]},
    ]


def test_the_mark_is_read_from_the_root_only():
    assert mirror.never_mirrored_svg(MARKED)
    assert mirror.never_mirrored_svg(MARKED.replace('"never"', "'never'"))
    assert not mirror.never_mirrored_svg(PLAIN)
    assert not mirror.never_mirrored_svg(PLAIN.replace('<g id="body"/>', '<g id="body" data-mirror="never"/>'))


def test_never_mirrored_reads_each_characters_drawing(tmp_path):
    (tmp_path / "characters").mkdir()
    (tmp_path / "characters" / "bot.svg").write_text(MARKED)
    (tmp_path / "characters" / "riley.svg").write_text(PLAIN)
    bible = {"characters": [{"id": "bot", "svg": "characters/bot.svg"}, {"id": "riley", "svg": "characters/riley.svg"},
                            {"id": "ghost", "svg": "characters/missing.svg"}, {"id": "undrawn"}]}
    assert mirror.never_mirrored(tmp_path, bible) == {"bot"}


def test_unmirror_turns_every_left_into_right_for_marked_characters_only():
    shots = _shots()
    before = json.dumps(shots, sort_keys=True)
    out = mirror.unmirror(shots, {"bot"})
    assert json.dumps(shots, sort_keys=True) == before              # the input is not changed
    bot1, riley = out[0]["characters"]
    assert bot1["facing"] == "right"
    assert riley["facing"] == "left" and riley["actions"][0]["facing"] == "right"   # others untouched
    bot2 = out[1]["characters"][0]
    assert bot2["actions"][0]["facing"] == "right" and bot2["actions"][0]["view"] == "front"
    assert bot1["acting"] == [{"t": 0.5, "do": "nod"}]
    assert mirror.unmirror(shots, set()) is shots


def test_a_marked_character_gets_no_left_drawing_in_the_actor_plan():
    out = mirror.unmirror(_shots(), {"bot"})
    plan = composer.actor_plan(out)
    assert all(f == "right" for _, _, f in plan["bot"]["variants"])
    assert plan["bot"]["events"] == []                               # no turn left to play
    assert any(f == "left" for _, _, f in composer.actor_plan(_shots())["bot"]["variants"])
