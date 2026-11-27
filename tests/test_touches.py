import copy

import pytest

from reelgen import composer, touches
from reelgen.stages.s6_compose import plain_part

STYLE = {"ground": "#070b10", "ink": "#f4efe6", "accent": "#ffd23f", "shadow": "#020305"}

SHOT = {
    "id": "p1s2_a", "start": 5.0, "end": 9.0, "framing": "medium", "subject": "dadi",
    "camera": {"type": "push_in", "from": 1.2, "to": 1.4, "focus_x": 0.5, "focus_y": 0.5},
    "characters": [{"id": "dadi", "x": 0.35, "y": 0.62, "scale": 1.0}, {"id": "papa", "x": 0.72, "y": 0.62, "scale": 0.9}],
    "props": [{"id": "steel_cup", "x": 0.5, "y": 0.68, "scale": 1.0, "held_by": "dadi"},
              {"id": "jhaadu", "inst": "jhaadu_2", "x": 0.55, "y": 0.7, "scale": 1.0}],
}


def frame_for(shot, faces):
    """A made-up plan_check.frames entry: faces = {cid: face box on screen}; bodies are the face widened downwards."""
    samples = []
    for t in (5.2, 7.0, 8.8):
        actors = {}
        for cid, f in faces.items():
            actors[cid] = {"head": [f[0] - 20, f[1] - 30, f[2] + 20, f[3]], "face": f,
                           "body": [f[0] - 120, f[1] - 30, f[2] + 120, f[3] + 700], "key": (0.6, 1, 0), "pose": "standing"}
        samples.append({"t": t, "actors": actors,
                        "props": {"jhaadu_2": {"box": [560, 1100, 700, 1500], "key": (0.7, 1, 2), "id": "jhaadu"}}})
    return {"shot": shot, "samples": samples}


FACES = {"dadi": [250, 420, 520, 760], "papa": [640, 460, 900, 800]}
EVERY = {
    "glow": {"kind": "glow", "on": "dadi", "color": "warm", "size": "normal", "mode": "flicker", "t": 0.2},
    "glow_steady": {"kind": "glow", "on": [0.3, 0.4], "color": "#3dff9a", "mode": "steady"},
    "glow_pulse": {"kind": "glow", "on": "papa", "color": "cold", "size": "big", "mode": "pulse", "t": 0.5},
    "glow_flare": {"kind": "glow", "on": "jhaadu_2", "color": "danger", "size": "small", "mode": "flare", "t": 2.0},
    "fog": {"kind": "fog", "where": "low", "color": "cold", "amount": "normal"},
    "fog_all": {"kind": "fog", "where": "all", "amount": "heavy"},
    "steam": {"kind": "steam", "on": "steel_cup", "t": 0.3},
    "steam_char": {"kind": "steam", "on": "papa"},
    "dust": {"kind": "dust", "what": "dust"},
    "sparks": {"kind": "dust", "what": "sparks", "on": "dadi", "color": "accent"},
    "glints": {"kind": "dust", "what": "glints", "on": [0.6, 0.3]},
    "flash": {"kind": "flash", "color": "warm", "strength": "strong", "t": 1.5},
    "rings": {"kind": "rings", "on": "papa", "color": "accent", "count": 3, "t": 1.0},
    "shake": {"kind": "shake", "strength": "normal", "t": 2.0},
    "card": {"kind": "card", "text": "₹50", "sub": "BALANCE", "tone": "bad", "near": "papa", "t": 1.0},
    "card_free": {"kind": "card", "text": "FULL", "tone": "good", "t": 0.5, "dur": 1.5},
    "label": {"kind": "label", "text": "LAKSHMI", "on": "dadi", "t": 0.5},
    "note": {"kind": "note", "text": "wahi jhaadu", "to": "jhaadu_2", "t": 1.0},
    "word": {"kind": "word", "text": "छन", "on": "papa", "style": "sound", "t": 1.2},
    "stamp": {"kind": "word", "text": "NAKLI", "on": [0.5, 0.4], "style": "stamp", "t": 1.2},
}


def with_touches(*ts):
    s = copy.deepcopy(SHOT)
    s["touches"] = [copy.deepcopy(t) for t in ts]
    return s


# ------------------------------------------------------------------------------------------------ normalize
def test_unknown_kind_and_non_dict_dropped():
    out, notes = touches.normalize([{"kind": "sparkle"}, "glow", {"kind": "FOG"}], SHOT, STYLE)
    assert [c["kind"] for c in out] == ["fog"]
    assert any("sparkle" in n for n in notes)


def test_unknown_ids_dropped_or_free_place():
    out, notes = touches.normalize([
        {"kind": "glow", "on": "ghost"}, {"kind": "label", "text": "X", "on": "ghost"},
        {"kind": "steam", "on": "ghost"}, {"kind": "steam"}, {"kind": "card", "text": "5", "near": "ghost"},
        {"kind": "note", "text": "hi", "to": "ghost"}, {"kind": "rings", "on": "ghost"}], SHOT, STYLE)
    kinds = [c["kind"] for c in out]
    assert kinds == ["glow", "card", "note", "rings"]                 # label and steam named nothing real: dropped
    assert out[0]["on"] == list(touches.FREE_POINT) and out[3]["on"] == list(touches.FREE_POINT)
    assert "near" not in out[1] and "to" not in out[2]
    assert len(notes) == 7


def test_ids_of_shot_props_and_points_kept():
    out, _ = touches.normalize([{"kind": "glow", "on": "steel_cup"}, {"kind": "glow", "on": "jhaadu"},
                                {"kind": "glow", "on": "jhaadu_2"}, {"kind": "glow", "on": [2, -1]}], SHOT, STYLE)
    assert [c["on"] for c in out] == ["steel_cup", "jhaadu", "jhaadu_2", [1.0, 0.0]]


def test_texts_trimmed_to_word_limits():
    out, notes = touches.normalize([
        {"kind": "card", "text": "one two three four five", "sub": "a b c d"},
        {"kind": "label", "text": "a b c d", "on": "dadi"}, {"kind": "note", "text": "a b c d"},
        {"kind": "word", "text": "chhan chhan"}, {"kind": "card", "text": "   "}], SHOT, STYLE)
    assert out[0]["text"] == "one two three" and out[0]["sub"] == "a b c"
    assert out[1]["text"] == "a b c" and out[2]["text"] == "a b c" and out[3]["text"] == "chhan"
    assert len(out) == 4 and any("no text" in n for n in notes)


def test_times_clamped_into_the_shot():
    out, _ = touches.normalize([{"kind": "flash", "t": -3}, {"kind": "flash", "t": 99}, {"kind": "flash", "t": "x"},
                                {"kind": "card", "text": "1", "t": 1, "dur": 99}], SHOT, STYLE)
    assert out[0]["t"] == 0 and out[1]["t"] == pytest.approx(3.9) and out[2]["t"] == touches.DEFAULT_T["flash"]
    assert out[3]["dur"] == pytest.approx(3.0)


def test_colours_resolved_from_names_and_style():
    out, notes = touches.normalize([
        {"kind": "glow", "color": "warm"}, {"kind": "glow", "color": "accent"}, {"kind": "dust", "color": "ink"},
        {"kind": "flash", "color": "#3dFF9A"}, {"kind": "glow", "color": "#abc"}, {"kind": "glow", "color": "pink"}], SHOT, {"accent": "#112233", "ink": "#eeeeee"})
    cols = [c["color"] for c in out]
    assert cols[0] == touches.NAMED["warm"] and cols[1] == "#112233" and cols[2] == "#eeeeee"
    assert cols[3] == "#3dff9a" and cols[4] == "#aabbcc" and cols[5] == touches.NAMED["warm"]
    assert any("pink" in n for n in notes)
    assert all(c["color"].startswith("#") and len(c["color"]) == 7 for c in out)


def test_enums_and_count_repaired():
    out, _ = touches.normalize([{"kind": "glow", "size": "huge", "mode": "wild"}, {"kind": "rings", "count": 9},
                                {"kind": "rings", "count": 0}, {"kind": "rings"}], SHOT, STYLE)
    assert (out[0]["size"], out[0]["mode"]) == ("normal", "steady")
    assert [c["count"] for c in out[1:]] == [4, 1, 2]


def test_max_per_shot():
    out, notes = touches.normalize([{"kind": "flash"}] * 10, SHOT, STYLE)
    assert len(out) == touches.MAX_PER_SHOT == 6
    assert any("first 6" in n for n in notes)


def test_normalize_never_raises():
    for bad in (None, 5, "x", [None, 3, {"kind": None}, {"kind": "glow", "t": float("nan"), "on": {"a": 1}}]):
        out, _ = touches.normalize(bad, SHOT, STYLE)
        assert isinstance(out, list)
    assert touches.normalize([{"kind": "glow"}], {}, None)[0][0]["kind"] == "glow"


# ------------------------------------------------------------------------------------------------ render
@pytest.mark.parametrize("name", sorted(EVERY))
@pytest.mark.parametrize("framed", [True, False])
def test_each_kind_passes_the_part_check(name, framed):
    shot = with_touches(EVERY[name])
    part = touches.render(shot, frame_for(shot, FACES) if framed else None, STYLE)
    assert set(part) == {"props", "fg", "fx", "js", "css", "notes"}
    assert composer.part_problems("shot", shot["id"], part) == []
    assert part["notes"].startswith("Touches: ") and part["js"].startswith("var S = k.start")


def test_all_kinds_together_pass_and_use_only_kit_fonts():
    for chunk in (list(EVERY.values())[:6], list(EVERY.values())[6:12], list(EVERY.values())[12:]):
        shot = with_touches(*chunk)
        part = touches.render(shot, frame_for(shot, FACES), STYLE)
        assert composer.part_problems("shot", shot["id"], part) == []
        for fam in __import__("re").findall(r"font-family:([^;}]+)", part["css"]):
            assert all(f.strip().strip('"') in ("ReelHead", "ReelCaption", "ReelHand", "ReelDeva", "sans-serif")
                       for f in fam.split(","))


def test_shot_without_touches_is_plain():
    assert touches.render(SHOT, None, STYLE) == plain_part("shot")
    assert touches.render(with_touches({"kind": "nonsense"}), None, STYLE) == plain_part("shot")


def test_deterministic():
    shot = with_touches(*EVERY.values())
    a = touches.render(shot, frame_for(shot, FACES), STYLE)
    b = touches.render(copy.deepcopy(shot), frame_for(shot, FACES), STYLE)
    assert a == b
    assert "Math.random" not in a["js"] and "setTimeout" not in a["js"]


def test_classes_are_scoped_to_the_shot_and_every_selector_starts_with_it():
    shot = with_touches(*EVERY.values())
    part = touches.render(shot, None, STYLE)
    for line in part["css"].splitlines():
        assert line.startswith("#p1s2_a ")


def test_words_use_the_screen_layer():
    shot = with_touches(EVERY["card"], EVERY["label"], EVERY["note"], EVERY["word"])
    js = touches.render(shot, None, STYLE)["js"]
    assert js.count("k.toScreen(") >= 5      # four words and the note's arrow


def test_text_is_escaped():
    shot = with_touches({"kind": "card", "text": "<b>&", "near": "papa"})
    part = touches.render(shot, None, STYLE)
    assert "<b>" not in part["fx"] and "&lt;b&gt;&amp;" in part["fx"]


def test_card_counts_a_plain_number_only():
    js = lambda txt: touches.render(with_touches({"kind": "card", "text": txt}), None, STYLE)["js"]  # noqa: E731
    assert "k.m.count" in js("₹50") and "k.m.count" in js("80%")
    assert "k.m.count" not in js("32,000") and "k.m.count" not in js("FULL")


def test_glow_follows_a_walking_target():
    shot = with_touches({"kind": "glow", "on": "dadi", "mode": "steady"})
    shot["camera"] = {"type": "static", "from": 1.0, "to": 1.0}
    fr = frame_for(shot, FACES)
    still = touches.render(shot, fr, STYLE)["js"]
    assert 'ease: "none"' not in still                    # a target that stays put is not followed
    for i, s in enumerate(fr["samples"]):                 # dadi walks right across the samples
        for key in ("head", "face", "body"):
            s["actors"]["dadi"][key] = [v + (200 * i if n % 2 == 0 else 0) for n, v in enumerate(s["actors"]["dadi"][key])]
    assert 'ease: "none"' in touches.render(shot, fr, STYLE)["js"]


# ------------------------------------------------------------------------------------------------ where words go
def _bands_ok(b):
    return (b[0] >= touches.SIDE and b[2] <= touches.W - touches.SIDE and
            ((b[1] >= touches.TOP_BAND and b[3] <= touches.CAPTION_BAND[0]) or
             (b[1] >= touches.CAPTION_BAND[1] and b[3] <= touches.BOTTOM_BAND)))


def _words(shot, fr):
    return touches.layout(shot, fr, STYLE)


@pytest.mark.parametrize("faces", [
    FACES,
    {"dadi": [60, 200, 520, 900], "papa": [560, 200, 1020, 900]},                 # two huge faces side by side
    {"dadi": [200, 300, 880, 1000]},                                              # one close-up filling the frame
    {"dadi": [40, 160, 300, 460], "papa": [700, 1250, 1040, 1600]},               # faces in the corners
])
def test_words_avoid_bands_and_faces(faces):
    shot = with_touches(EVERY["card"], EVERY["card_free"], EVERY["label"], EVERY["note"], EVERY["word"], EVERY["stamp"])
    shot["characters"] = [c for c in shot["characters"] if c["id"] in faces]
    shot["touches"] = [t for t in shot["touches"] if t.get("near") in (None, *faces) and t.get("on") in (None, *faces, "jhaadu_2")
                       or isinstance(t.get("on"), list)]
    fr = frame_for(shot, faces)
    placed = _words(shot, fr)
    assert placed
    for p in placed:
        b = p["box"]
        assert _bands_ok(b), (p["touch"], b)
        for s in fr["samples"]:
            for a in s["actors"].values():
                assert touches._overlap(b, a["face"]) == 0, (p["touch"], b, a["face"])
                assert touches._overlap(b, touches._grow(a["head"], touches.HEAD_PAD)) == 0, (p["touch"], b, a["head"])


def test_words_do_not_overlap_each_other():
    shot = with_touches(EVERY["card"], EVERY["label"], EVERY["word"], EVERY["card_free"])
    placed = _words(shot, frame_for(shot, FACES))
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            assert touches._overlap(a["box"], b["box"]) == 0


def test_word_is_placed_beside_its_target_when_there_is_room():
    shot = with_touches({"kind": "label", "text": "LAKSHMI", "on": "dadi", "t": 0.5})
    shot["characters"] = [c for c in shot["characters"] if c["id"] == "dadi"]
    (p,) = _words(shot, frame_for(shot, {"dadi": FACES["dadi"]}))
    assert p["side"] in ("right", "left", "above", "below")
    assert p["side"] == "above"                                                   # a label tries above the head first


def test_layout_without_a_frame_still_keeps_to_the_rules():
    shot = with_touches(*[EVERY[k] for k in ("card", "label", "note", "word", "stamp")])
    for p in _words(shot, None):
        assert _bands_ok(p["box"])


def test_sizes_match_the_models_own_words():
    assert all(56 <= v <= 72 for v in touches.CARD_NUM) and 26 <= touches.CARD_SUB <= 30
    assert 44 <= touches.LABEL_FS <= 56 and 60 <= touches.NOTE_FS <= 76 and 96 <= touches.WORD_FS <= 130
    shot = with_touches(EVERY["card"], EVERY["label"], EVERY["note"], EVERY["word"])
    css = touches.render(shot, frame_for(shot, FACES), STYLE)["css"]
    for px in ("72px", "30px", "52px"):
        assert f"font-size:{px}" in css
    assert f"font-size:{touches._n(touches.NOTE_FS)}px" in css and f"font-size:{touches._n(touches.WORD_FS + 6)}px" in css
    w, h = touches._size_of({"kind": "card", "text": "\u20b950", "sub": "BALANCE"})
    assert w >= 300 and h >= 100


def test_close_up_words_go_under_the_captions_not_on_the_head():
    shot = with_touches({"kind": "card", "text": "\u20b950", "sub": "BALANCE", "near": "dadi", "t": 0.5},
                        {"kind": "note", "text": "wahi jhaadu", "to": "dadi", "t": 0.5},
                        {"kind": "word", "text": "chhan", "on": "dadi", "t": 0.5})
    shot["characters"] = [c for c in shot["characters"] if c["id"] == "dadi"]
    big = {"dadi": [190, 150, 890, 950]}                                   # a face and head filling the upper half
    fr = frame_for(shot, big)
    for s in fr["samples"]:
        s["actors"]["dadi"]["head"] = [120, 40, 960, 900]
    placed = _words(shot, fr)
    assert [p["touch"]["kind"] for p in placed] == ["card", "note", "word"]
    for p in placed:
        assert _bands_ok(p["box"])
        assert touches._overlap(p["box"], touches._grow([120, 40, 960, 900], touches.HEAD_PAD)) == 0
    assert placed[0]["side"] == "under" and placed[0]["box"][1] >= touches.LOW_START


def test_card_near_a_character_sits_under_or_beside_the_head():
    shot = with_touches({"kind": "card", "text": "\u20b90", "near": "papa", "t": 0.5})
    shot["characters"] = [c for c in shot["characters"] if c["id"] == "papa"]
    (p,) = _words(shot, frame_for(shot, {"papa": [380, 300, 700, 640]}))
    assert p["side"] in ("below", "right", "left")
    cx = (p["box"][0] + p["box"][2]) / 2
    assert p["side"] != "below" or abs(cx - 540) < 40                      # under the head: centred on it


def test_rings_style_arcs_for_a_character_rings_for_a_prop():
    out, _ = touches.normalize([{"kind": "rings", "on": "papa"}, {"kind": "rings", "on": "steel_cup"},
                                {"kind": "rings", "on": [0.5, 0.5]}, {"kind": "rings", "on": "papa", "style": "rings"},
                                {"kind": "rings", "on": "papa", "style": "wavy"}], SHOT, STYLE)
    assert [c["style"] for c in out] == ["arcs", "rings", "rings", "rings", "arcs"]
    arcs = touches.render(with_touches({"kind": "rings", "on": "papa", "count": 3}), None, STYLE)
    assert arcs["fx"].count("-arc") >= 3 and "stroke-width:7" in arcs["css"] and "<circle" not in arcs["fx"]
    ring = touches.render(with_touches({"kind": "rings", "on": [0.5, 0.5], "count": 2}), None, STYLE)
    assert ring["fx"].count("<circle") == 2
    for part in (arcs, ring):
        assert composer.part_problems("shot", "p1s2_a", part) == []


def test_note_arrow_is_bold_and_drawn_on():
    shot = with_touches(EVERY["note"])
    part = touches.render(shot, frame_for(shot, FACES), STYLE)
    assert "stroke-width:6" in part["css"] and "drawOn" in part["js"] and part["fx"].count("<path") == 2


def test_steam_wisps_have_a_darker_edge_and_sparks_are_big():
    st = touches.render(with_touches(EVERY["steam"]), None, STYLE)
    assert "stroke-opacity" in st["css"] and st["fx"].count("-e") >= 3
    sp = touches.render(with_touches(EVERY["sparks"]), None, STYLE)
    assert "width:12px" in sp["css"] and sp["fx"].count("<i ") == 12
