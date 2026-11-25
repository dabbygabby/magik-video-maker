"""Staging (principle 3 of docs/animation-principles.md, decision 0039): composition (thirds, looking room), depth
scale, the main subject, one focus, held beats before the cut, card read time and the rulebook defaults.
Fake drawings, no browser, no network."""
import pytest

from reelgen import acting, readtime, rulebook
from reelgen import rule_checks as rc
from reelgen import staging as st
from reelgen.stages import s5_plan as s5

GEO = {
    "standing": {"ground": (300, 880), "head": [200, 100, 200, 230], "body": [185, 102, 230, 789]},
    "kneeling": {"ground": (300, 880), "head": [200, 250, 200, 220], "body": [165, 242, 270, 649]},
    "lying": {"ground": (450, 560), "head": [650, 400, 180, 160], "body": [50, 377, 800, 197]},
}
STATIC = {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5}
LINES = [{"start": 0, "end": 3}]


def geo(cid, pose, view):
    return GEO[pose]


def ch(cid, x, y, scale=0.7, pose="standing", facing="right", actions=None, view="front", acting_=None):
    return {"id": cid, "x": x, "y": y, "scale": scale, "pose": pose, "view": view, "facing": facing,
            "acting": acting_ or [], "actions": actions or [], "speaking": []}


def shot(sid, a, b, chars, tin="cut", framing="wide", cam=None):
    return {"id": sid, "start": a, "end": b, "setting": "forest", "angle": "low", "framing": framing,
            "transition_in": tin, "characters": chars, "props": [], "fx": [],
            "camera": dict(cam or STATIC)}


def walk(t, dur, x, y):
    return {"kind": "walk_to", "t": t, "dur": dur, "x": x, "y": y, "view": None, "facing": None, "pose": None}


def kneel(t):
    return {"kind": "pose_to", "t": t, "dur": None, "x": None, "y": None, "view": None, "facing": None,
            "pose": "kneeling"}


def head_x(c):
    g = GEO[c.get("pose", "standing")]
    h = st.frame_box(g["head"], g["ground"], c)
    return (h[0] + h[2]) / 2


def run(shots, lines=LINES, depth=None, **kw):
    return st.stage(shots, geo, lines=lines, depth=depth, opts=st.options(**kw))


# ------------------------------------------------------------------ looking room and thirds
@pytest.mark.parametrize("facing,want", [("right", 360), ("left", 720)])
def test_lone_side_view_sits_on_the_third_behind_its_gaze(facing, want):
    out = run([shot("s", 0, 3, [ch("a", 0.5, 0.6, view="side", facing=facing)])])
    assert head_x(out[0]["characters"][0]) == pytest.approx(want, abs=4)


def test_looking_room_behind_puts_it_on_the_third_ahead():
    s = shot("s", 0, 3, [ch("a", 0.5, 0.6, view="side", facing="right")])
    s["looking_room"] = "behind"
    out = run([s])
    assert head_x(out[0]["characters"][0]) == pytest.approx(720, abs=4)


def test_lone_front_view_goes_to_the_centre():
    out = run([shot("s", 0, 3, [ch("a", 0.35, 0.6)])])
    assert head_x(out[0]["characters"][0]) == pytest.approx(540, abs=4)


def test_quoted_speaker_is_the_subject_and_the_cast_slides_together():
    s = shot("s", 0, 3, [ch("a", 0.3, 0.6), ch("b", 0.8, 0.62)])
    plain = st.stage([s], geo)
    out = run([s], lines=[{"start": 0, "end": 3, "speaker": "b"}])
    assert out[0]["subject"] == "b"
    a, b = out[0]["characters"]
    assert head_x(b) == pytest.approx(0.667 * 1080, abs=4) or head_x(b) == pytest.approx(0.333 * 1080, abs=4)
    # the same slide for both, so the spacing the planner chose is kept, and nobody overlaps
    da = a["x"] - plain[0]["characters"][0]["x"]
    db = b["x"] - plain[0]["characters"][1]["x"]
    assert da == pytest.approx(db, abs=2e-3) and abs(db) > 0.05
    assert st.problems(st.groups_of(out)[0], geo) == []


def test_non_subject_facing_the_near_edge_slides_back_for_room():
    a, b = ch("a", 0.4, 0.6), ch("b", 0.85, 0.6, view="side", facing="right")
    out = run([shot("s", 0, 3, [a, b])], lines=[{"start": 0, "end": 3, "speaker": "a"}])
    ob = out[0]["characters"][1]
    assert W_AHEAD(ob) >= 0.4 * 1080 - 2
    assert st.problems(st.groups_of(out)[0], geo) == []


def W_AHEAD(c):
    return 1080 - head_x(c) if c["facing"] == "right" else head_x(c)


def test_kneeler_keeps_its_place_at_her_head_after_composition():
    d = shot("d", 0, 3, [ch("mohit", 0.2, 0.6), ch("kavita", 0.55, 0.62, pose="lying")], framing="medium")
    e = shot("e", 3, 6, [ch("mohit", 0.2, 0.6, actions=[walk(3.1, 0.8, 0.4, 0.66), kneel(4.0)]),
                         ch("kavita", 0.55, 0.62, pose="lying")], tin="continuous", framing="close_up",
             cam={"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": 0.5, "focus_y": 0.5})

    def rel(out):
        m = next(c for c in out[1]["characters"] if c["id"] == "mohit")
        w = next(a for a in m["actions"] if a["kind"] == "walk_to")
        k = next(c for c in out[1]["characters"] if c["id"] == "kavita")
        return w["x"] - k["x"], w["y"] - k["y"]

    plain = st.stage([d, e], geo)
    out = run([d, e], lines=[{"start": 0, "end": 6, "speaker": "kavita"}])
    assert rel(out)[0] == pytest.approx(rel(plain)[0], abs=0.01)
    assert rel(out)[1] == pytest.approx(rel(plain)[1], abs=0.01)
    assert st.problems(st.groups_of(out)[0], geo) == []


def test_without_options_nothing_is_composed():
    s = [shot("s", 0, 3, [ch("a", 0.3, 0.6), ch("b", 0.8, 0.62, view="side")])]
    old = st.stage(s, geo)
    assert old == st.stage(s, geo, opts={})
    assert all("subject" not in x for x in old)
    assert old[0]["characters"][0]["x"] == 0.3            # not slid to a third
    assert st.stage(s, geo, lines=LINES)[0]["subject"] in ("a", "b", None)


def test_close_up_aims_the_subject_onto_its_third():
    cam = {"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": 0.5, "focus_y": 0.5}
    s = [shot("s", 0, 3, [ch("a", 0.5, 0.6, view="side", facing="right")], framing="close_up", cam=cam)]

    def face(out):
        c = out[0]["characters"][0]
        cm = out[0]["camera"]
        o, z = cm["focus_x"] * 1080, cm["to"]
        return o + (head_x(c) - o) * z

    new = run(s)
    old = st.stage(s, geo, lines=LINES)
    assert face(new) == pytest.approx(360, abs=6)
    assert face(old) == pytest.approx(540, abs=6)
    for out in (new, old):
        assert st.problems(st.groups_of(out)[0], geo) == []


def test_compose_shift_caps_the_slide():
    s = [shot("s", 0, 3, [ch("a", 0.9, 0.6, view="side", facing="right")])]
    out = st.stage(s, geo, lines=LINES, opts=st.options({"staging_compose_shift": 0.05}))
    moved = abs(head_x(out[0]["characters"][0]) - 0.9 * 1080)
    assert 40 < moved <= 54 + 1


# ------------------------------------------------------------------ depth
DEEP = {("forest", "low"): {"ground": 1308.0, "horizon": None}}
EYE = 880 - (100 + 230 / 2)            # 665


def two(back_y, back_scale=0.8):
    return [shot("s", 0, 3, [ch("front", 0.3, 0.68, scale=0.8), ch("back", 0.7, back_y, scale=back_scale)])]


def back_of(out):
    return next(c for c in out[0]["characters"] if c["id"] == "back")


def test_character_further_back_shrinks_to_perspective():
    out = run(two(0.6), depth=DEEP)
    y_r, y = 0.68 * 1920, back_of(out)["y"] * 1920
    y_h = y_r - EYE * 0.8
    assert back_of(out)["scale"] == pytest.approx(0.8 * (y - y_h) / (y_r - y_h), abs=0.01)
    assert back_of(out)["scale"] < 0.7


def test_smaller_figure_keeps_its_scale():
    assert back_of(run(two(0.6, 0.5), depth=DEEP))["scale"] == pytest.approx(0.5, abs=1e-3)


def test_flat_set_changes_nothing_and_a_horizon_replaces_eye_level():
    for d in ({}, None):
        assert back_of(run(two(0.6), depth=d))["scale"] == pytest.approx(0.8)
    out = run(two(0.6), depth={("forest", "low"): {"ground": None, "horizon": 600.0}})
    y_r, y = 0.68 * 1920, back_of(out)["y"] * 1920
    assert back_of(out)["scale"] == pytest.approx(0.8 * (y - 600) / (y_r - 600), abs=0.01)


def test_too_far_back_gets_the_minimum_scale_and_steps_forward():
    out = run(two(0.45), depth=DEEP)
    assert back_of(out)["scale"] == pytest.approx(st.SCALE_MIN)
    assert back_of(out)["y"] > 0.45


def test_depth_map_reads_settings_angles():
    settings = [{"id": "forest", "angles": {
        "low": {"ground_y": 1500, "viewbox": [1296, 2304]},
        "sky": {"horizon_y": 900, "viewbox": [1296, 2304]},
        "flat": {"ground_y": 1500, "depth": "flat"},
        "none": {"viewbox": [1296, 2304]}}}]
    m = s5.depth_map(settings)
    assert m[("forest", "low")] == {"ground": 1308.0, "horizon": None}
    assert m[("forest", "sky")] == {"ground": None, "horizon": 708.0}
    assert ("forest", "flat") not in m and ("forest", "none") not in m


# ------------------------------------------------------------------ main subject
def acted(cid, x, moves=()):
    return {"id": cid, "x": x, "acting": list(moves), "actions": [], "speaking": []}


BIG = {"t": 1.0, "do": "shrug", "dur": 1.0, "size": "big"}


def test_main_subject_cases():
    two_c = {"id": "s", "start": 0, "end": 3, "characters": [acted("a", 0.3, [BIG]), acted("b", 0.7)]}
    assert acting.main_subject(two_c, [{"start": 0, "end": 3, "speaker": "b"}]) == "b"      # the quoted speaker
    lone = {"id": "s", "start": 0, "end": 3, "characters": [acted("a", 0.5)]}
    assert acting.main_subject(lone, LINES) == "a" and acting.main_subject(lone, []) == "a"
    assert acting.main_subject(two_c, LINES) == "a"                                          # clearly busier
    even = {"id": "s", "start": 0, "end": 3, "characters": [acted("a", 0.3, [BIG]), acted("b", 0.7, [BIG])]}
    assert acting.main_subject(even, LINES) is None


# ------------------------------------------------------------------ one focus
def mv(do, t, size="big", dur=1.0):
    return {"t": t, "do": do, "dur": dur, "speed": "normal", "size": size}


def duo(a_moves, b_moves):
    return [{"id": "s1", "start": 0, "end": 5, "characters": [acted("a", 0.3, a_moves), acted("b", 0.7, b_moves)]}]


def test_overlapping_big_moves_compete_and_the_speaker_keeps_the_moment():
    shots = duo([mv("shrug", 1.0)], [mv("shrug", 1.2)])
    comp = acting.competing_actions(shots)
    assert len(comp) == 1 and {comp[0]["a"], comp[0]["b"]} == {"a", "b"}
    probs = acting.focus_problems(shots, [{"start": 0, "end": 5, "speaker": "a"}])
    assert len(probs) == 1 and "a has this moment" in probs[0]
    assert len(acting.competing_actions(duo([mv("shrug", 1.0, "normal")], [mv("shrug", 1.2, "normal")]))) == 1


def test_small_listener_move_or_a_later_move_does_not_compete():
    assert acting.competing_actions(duo([mv("shrug", 1.0)], [mv("brows_raise", 1.2, "small")])) == []
    a = mv("shrug", 1.0)
    end = acting.release_t(a)
    assert acting.competing_actions(duo([a], [mv("shrug", end + 0.1)])) == []
    # overlapping by less than focus_overlap_s doesn't count
    assert acting.competing_actions(duo([a], [mv("shrug", end - 0.05)])) == []


# ------------------------------------------------------------------ holds before the cut
def reaction(move_t, nxt_tin="cut", framing="close_up", moves=None, **kw):
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "framing": framing, "subject": "a",
          "characters": [acted("a", 0.5, moves if moves is not None else [mv("brows_raise", move_t, "normal", 0.6)])]}
    s2 = {"id": "s2", "start": 4.0, "end": 8.0, "framing": "medium", "transition_in": nxt_tin,
          "characters": [acted("a", 0.5)]}
    return [s1, s2]


@pytest.mark.parametrize("t", [0.5, 2.5])
def test_reaction_shot_gets_a_hold_that_ends_at_the_cut(t):
    shots = reaction(t)
    assert [i for i, _ in acting.reaction_shots(shots, None)] == [0]
    assert len(acting.hold_problems(shots, None)) == 1
    out = acting.add_cut_holds(shots, None)
    hold = next(m for m in out[0]["characters"][0]["acting"] if m["do"] == "hold")
    assert hold["t"] + hold["dur"] == pytest.approx(4.0, abs=0.01)
    assert hold["dur"] >= acting.STAGING_DEFAULTS["hold_before_cut_s"] - 1e-6
    assert acting.hold_problems(out, None) == []


def test_a_move_inside_the_last_beat_is_reported_not_held():
    shots = reaction(3.8)
    out = acting.add_cut_holds(shots, None)
    assert out == shots
    probs = acting.hold_problems(shots, None)
    assert len(probs) == 1 and "inside the last" in probs[0]


def test_what_is_not_a_reaction_shot():
    assert acting.reaction_shots(reaction(0.5, nxt_tin="continuous"), None) == []
    assert acting.reaction_shots(reaction(0.5, framing="medium"), None) == []
    assert acting.reaction_shots(reaction(0.5), [{"start": 3.0, "end": 4.0, "speaker": "a"}]) == []
    assert acting.add_cut_holds(reaction(0.5, framing="medium"), None) == reaction(0.5, framing="medium")


# ------------------------------------------------------------------ read time
def test_words_ignore_icons_and_count_any_script():
    assert readtime.words("Send this to Rohan ➤") == 4
    assert readtime.words("1/3") == 2
    assert readtime.words("") == 0


def test_words_count_devanagari():
    assert readtime.words("यह बात सच है") == 4


def test_read_seconds():
    assert readtime.read_seconds("one two three four five six seven eight") == pytest.approx(6.0)
    assert readtime.read_seconds("one") == 1.0                       # the minimum
    assert readtime.read_seconds("one two", {"card_reads": 2, "card_read_wps": 1.0}) == pytest.approx(4.0)


def test_silent_cta_card_starts_early_enough_to_be_read():
    part = {"cta_text": "Send this to Rohan", "scenes": [{"id": "a", "lines": [{"beat": "cta"}, {"beat": ""}]}]}
    lines = [{"start": 0.3, "end": 1.4}, {"start": 1.6, "end": 20.0}]
    cta = lambda cards: next(c for c in cards if c["kind"] == "cta")             # noqa: E731
    assert cta(s5.plan_cards(part, lines, 22.0, read_cfg={}))["start"] == pytest.approx(17.0)
    assert cta(s5.plan_cards(part, lines, 22.0))["start"] == pytest.approx(20.0 - s5.END_CARD_S)
    assert cta(s5.plan_cards(part, lines, 22.0, read_cfg=None))["start"] == pytest.approx(20.0 - s5.END_CARD_S)
    # never before the last line starts
    late = [{"start": 0.3, "end": 1.4}, {"start": 19.0, "end": 20.0}]
    assert cta(s5.plan_cards(part, late, 22.0, read_cfg={}))["start"] == pytest.approx(19.0)


def test_card_problems_list_short_cards_but_never_the_hook():
    cards = [{"kind": "hook", "text": "one two three four five", "start": 0, "end": 0.2},
             {"kind": "cta", "text": "Send this to Rohan today ok", "start": 10, "end": 11},
             {"kind": "outro", "text": "Follow for Part 2", "start": 20, "end": 21},
             {"kind": "cta", "text": "Hi", "start": 5, "end": 8}]
    probs = readtime.card_problems(cards)
    assert [p["kind"] for p in probs] == ["cta", "outro"]
    hud = {"label": "LOOT", "total": 3, "start": 2.0, "ticks": [2.5, 8.0], "end": 12.0}
    hp = readtime.card_problems([], hud)
    assert [p["kind"] for p in hp] == ["hud"] and hp[0]["text"] == "LOOT 0/3"


# ------------------------------------------------------------------ the rulebook
def _book(*ids):
    return {"version": 99, "sections": {}, "rules": [
        {"id": i, "title": "t", "source": "creator", "status": "active", "settings": [], "placements": [],
         "check": None} for i in ids]}


def test_staging_checks_pass_and_warn_on_competing_actions():
    book = _book("storyboard.one-focus")
    calm = {"shots": duo([mv("shrug", 1.0)], [])}
    busy = {"shots": duo([mv("shrug", 1.0)], [mv("shrug", 1.2)])}
    [ok] = rc.staging_checks(calm, None, book=book)
    [warn] = rc.staging_checks(busy, None, book=book)
    assert ok["id"] == "staging-one-focus" and ok["status"] == "pass"
    assert warn["status"] == "warn" and "competing actions: 1" in warn["detail"]


def test_staging_checks_skip_rules_the_book_lacks():
    ids = [c["id"] for c in rc.staging_checks({"shots": []}, None, book=_book("storyboard.hold-before-cut"))]
    assert ids == ["staging-hold-before-cut"]
    assert rc.staging_checks({"shots": []}, None, book=_book()) == []


def test_code_defaults_equal_the_draft_rulebook_settings():
    book = rulebook.draft()
    ids = ("storyboard.looking-room", "storyboard.depth-scale", "storyboard.one-focus",
           "storyboard.hold-before-cut", "storyboard.card-read-time", "storyboard.look-before")
    vals = {}
    for r in book["rules"]:
        if r["id"] in ids:
            vals.update({s["key"]: s["value"] for s in r.get("settings") or []})
    for defaults in (st.COMPOSE_DEFAULTS, acting.STAGING_DEFAULTS, readtime.DEFAULTS):
        for k, v in defaults.items():
            assert k in vals, k
            assert vals[k] == v, k
