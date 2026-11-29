"""A character who passes as someone else is drawn as that person until the line that shows its true self."""
from reelgen.stages import s5_plan


def _shot(start, end, *ids):
    return {"id": f"s{start}", "start": start, "end": end, "characters": [{"id": i} for i in ids]}


def test_the_disguised_character_is_drawn_as_the_person_until_the_reveal_line():
    part = {"disguises": [{"id": "chalawa", "as": "meera", "until": {"scene": "p1s5", "line": 2}}]}
    lines = [{"scene": "p1s1", "i": 0, "start": 0.2}, {"scene": "p1s5", "i": 2, "start": 38.0}]
    ds = s5_plan.disguise_times(part, lines)
    assert ds[0]["until_t"] == 38.0
    shots = [_shot(0, 4, "raghav", "chalawa"), _shot(30, 38, "chalawa"), _shot(38, 42, "chalawa"),
             _shot(20, 24, "meera", "chalawa")]
    out = s5_plan.apply_disguises(shots, ds)
    assert [c["id"] for c in out[0]["characters"]] == ["raghav", "meera"]
    assert [c["id"] for c in out[1]["characters"]] == ["meera"]
    assert [c["id"] for c in out[2]["characters"]] == ["chalawa"], "from the reveal line on, its true self"
    assert [c["id"] for c in out[3]["characters"]] == ["meera", "chalawa"], "the real person is there: left as is"


def test_a_disguise_whose_line_is_unknown_changes_nothing():
    part = {"disguises": [{"id": "chalawa", "as": "meera", "until": {"scene": "p9", "line": 0}}]}
    assert s5_plan.disguise_times(part, [{"scene": "p1s1", "i": 0, "start": 0.0}]) == []
    shots = [_shot(0, 4, "chalawa")]
    assert s5_plan.apply_disguises(shots, None)[0]["characters"][0]["id"] == "chalawa"


def test_the_director_names_the_line_and_the_part_keeps_it_as_scene_and_position():
    from reelgen.room import direct
    words = {"title": "T", "seconds": 40, "lines": [{"speaker": "narrator", "text": f"line {k}"} for k in range(1, 5)],
             "openings": [{"angle": "a", "line": "line 1", "card": "c c c"}], "end_card": "x y"}
    line = {"devanagari": "लाइन", "delivery": "calm", "picture": "p"}
    answer = {"scenes": [{"id": "a", "place": "p", "characters": [], "transition_in": "cut", "ambience": "", "sfx": [],
                          "lines": [dict(line, i=1), dict(line, i=2)]},
                         {"id": "b", "place": "q", "characters": [], "transition_in": "cut", "ambience": "", "sfx": [],
                          "lines": [dict(line, i=3), dict(line, i=4)]}],
              "openings": [dict(line, i=1)], "send_reason": "awe", "takeaway": "", "promise": "", "pull": "",
              "hud": {"label": "", "total": 0},
              "disguises": [{"character": "chalawa", "looks_like": "meera", "until_line": 4}]}
    direct.validate(answer, words, {"chalawa", "meera"}, "hinglish")
    script, _, _ = direct.build(words, answer, {}, {"kind": {}}, "hinglish")
    assert script["parts"][0]["disguises"] == [{"id": "chalawa", "as": "meera", "until": {"scene": "p1s2", "line": 1}}]
    bad = dict(answer, disguises=[{"character": "chalawa", "looks_like": "chalawa", "until_line": 9}])
    try:
        direct.validate(bad, words, {"chalawa", "meera"}, "hinglish")
        raise AssertionError("expected a problem")
    except ValueError as e:
        assert "disguises" in str(e)


def test_a_disguise_in_a_pose_the_person_has_no_drawing_of_keeps_its_own_drawing():
    """Do Maa, 29 Nov: the spirit lies beside the boy as his mother; the real Maa has only a standing drawing, so the
    swap put her standing next to the cot. The spirit's own drawing (made to read as Maa) shows the moment."""
    ds = [{"id": "bed_maa", "as": "maa", "until_t": 35.0}]
    lying = {"id": "s0", "start": 0, "end": 4, "characters": [{"id": "chinu", "pose": "lying"},
                                                               {"id": "bed_maa", "pose": "lying"}]}
    standing = {"id": "s1", "start": 4, "end": 8, "characters": [{"id": "bed_maa"}]}
    out = s5_plan.apply_disguises([lying, standing], ds, {"maa": {"standing"}, "bed_maa": {"standing", "lying"},
                                                          "chinu": {"standing", "lying"}})
    assert [c["id"] for c in out[0]["characters"]] == ["chinu", "bed_maa"]
    assert out[1]["characters"][0]["id"] == "maa" and out[1]["characters"][0]["disguise_of"] == "bed_maa"
