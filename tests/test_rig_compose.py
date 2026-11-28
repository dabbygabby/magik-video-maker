"""Rubber-hose rigs in the composer (assemble, rig_items) and the planner (pose_names, validate_plan, series_errors,
normalize_series_shots, prompt vars) plus rig.attach. No browser, no render."""
import copy
import json
import re
from pathlib import Path
from unittest import mock

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import composer
from reelgen import rig as rigmod
from reelgen.config import load_config
from reelgen.job import Job, StageError
from tests.test_composer import PLAN2, _reel, creative2, v2_bible
from tests.test_plan import CTX as PLAN_CTX, good as plan_good
from tests.test_series_plan import act, bible as series_bible, ctx, good as series_good, job, lines_json  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
RIG = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())
HOSE = {"file": "characters/x_hose.json", "stances": ["sitting"]}


def assemble(tmp_path, plan=None, hero_hose=True):
    """Assemble the v2 test plan; the fixture hero gets the fixture rig unless hero_hose is False."""
    plan = plan or PLAN2
    out = tmp_path / "composition"
    job_ = Job.load("lucknow-p1")
    bible = copy.deepcopy(v2_bible(job_))
    if hero_hose:
        next(c for c in bible["characters"] if c["id"] == "hero")["hose"] = dict(HOSE)
    with mock.patch.object(composer.rigmod, "load", return_value=RIG):
        composer.assemble(job_, load_config(), plan, bible, creative2(plan), out)
    return out, (out / "index.html").read_text()


def static_html(html):
    """The page without the REEL json."""
    return re.sub(r"window\.REEL = \{.*?\};</script>", "</script>", html, flags=re.S)


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    return assemble(tmp_path_factory.mktemp("plain"), hero_hose=False)


@pytest.fixture(scope="module")
def rigged(tmp_path_factory):
    out, html = assemble(tmp_path_factory.mktemp("rigged"))
    return out, html, _reel(html)


def variant(reel, hid, cid, vid):
    return next(v for v in reel["actors"][hid][cid]["variants"] if v["id"] == vid)


# ------------------------------------------------------------------ composer
def test_without_hose_nothing_rig_related(plain):
    out, html = plain
    reel = _reel(html)
    assert not ({"rigs", "rig_poses"} & set(reel))
    # the gesture names are on every page, so the kit can tell a gesture from an unknown action without a rig
    assert reel["gestures"] == rigmod.gesture_names() + rigmod.fidget_names()
    assert "hose.js" not in html and "-rigmount" not in html
    assert not (out / "assets/kit/hose.js").exists()
    assert (out / "assets/kit/kit.js").exists()
    for acts in reel["actors"].values():
        for a in acts.values():
            assert "track" not in a and not any("rig" in v or "held" in v for v in a["variants"])


def test_rigged_standing_variant(rigged):
    out, html, reel = rigged
    v = variant(reel, "s1", "hero", "s1-hero")
    assert v["rig"] is True
    assert 'id="s1-hero-rigmount"' in html
    assert 'id="s1-hero-head"' not in static_html(html) and 'id="s1-hero-body"' not in static_html(html)
    assert "hero" in reel["rigs"] and "rest" in reel["rig_poses"]["hero"]
    # the kit leaves gestures and fidget poses (decision 0042) to the rig
    assert reel["gestures"] == rigmod.gesture_names() + rigmod.fidget_names() and "shrug" in reel["gestures"]
    assert reel["rigs"]["hero"]["arms"] == RIG["arms"]
    assert (out / "assets/kit/hose.js").exists()
    assert html.index("assets/kit/hose.js") < html.index("assets/kit/kit.js")
    assert html.count('<script src="assets/kit/hose.js"></script>') == 1


def test_gestures_and_legacy_arm_actions_become_track_keys(tmp_path):
    plan = copy.deepcopy(PLAN2)
    plan["shots"][0]["characters"][0]["acting"] = [{"t": 1.0, "do": "shrug", "dur": 1.0}, {"t": 2.0, "do": "point_r"}]
    _, html = assemble(tmp_path, plan)
    reel = _reel(html)
    track = reel["actors"]["s1"]["hero"]["track"]
    assert track[0] == {"t": 0.0, "pose": "rest"}
    poses = [k["pose"] for k in track]
    assert "shrug" in poses and "point_r" in poses
    assert [k["t"] for k in track] == sorted(k["t"] for k in track)
    shrug = next(k for k in track if k["pose"] == "shrug" and "part" not in k)
    assert shrug["t"] == pytest.approx(1.0)
    # it winds up first: a key before it going a share of the way the other way (decision 0037)
    wind = next(k for k in track if k["pose"] == "shrug" and "part" in k)
    assert wind["t"] == pytest.approx(1.0 - 0.13) and wind["part"] == -0.15 and wind["dur"] == 0.13
    # the rig-less assemble has no track at all (an actor without a rig never gets one)
    _, html2 = assemble(tmp_path / "b", plan, hero_hose=False)
    assert all("track" not in a for acts in _reel(html2)["actors"].values() for a in acts.values())


def test_held_prop_of_a_rigged_actor_goes_in_the_variants_held_list(rigged):
    _, html, reel = rigged
    held = variant(reel, "s1", "hero", "s1-hero")["held"]
    assert len(held) == 1
    h = held[0]
    assert h["inst"] == "phone" and h["hand"] == "r"
    assert h["markup"].startswith('<g id="s1-prop-phone">') and h["markup"].endswith("</g>")
    assert 'id="s1-prop-phone"' not in static_html(html)
    assert 's1-hero-arm-r' not in html


def test_held_prop_of_a_non_rigged_variant_stays_in_the_arm_group(rigged, plain):
    _, html, reel = rigged
    # s2's hero also has a three-quarter and a kneeling drawing: not rigs, so the phone is inside their arm group
    v1 = variant(reel, "s2", "hero", "s2-hero-v1")
    assert "rig" not in v1 and "held" not in v1
    arm = html.index('id="s2-hero-v1-arm-r"')
    prop = html.index('id="s2-prop-phone-v1"')
    assert arm < prop < html.index('id="s2-hero-v2"') if 'id="s2-hero-v2"' in html else arm < prop
    # without a hose the phone of the front drawing is in its arm group too
    _, plain_html = plain
    assert plain_html.index('id="s1-hero-arm-r"') < plain_html.index('id="s1-prop-phone"')


def test_sitting_stance_is_rigged_with_its_seat(tmp_path):
    plan = copy.deepcopy(PLAN2)
    plan["shots"][4]["characters"][0]["pose"] = "sitting"          # s5
    _, html = assemble(tmp_path, plan)
    v = variant(_reel(html), "s5", "hero", "s5-hero")
    assert v["rig"] is True and v["pose"] == "sitting"
    m = re.search(r'<g id="s5-hero-chair">(.*?)</g><g id="s5-hero-rigmount"></g>', html, re.S)
    assert m and "<polygon" in m.group(1)
    # the same plan without a hose still fails: the bible has no drawn sitting pose for the hero
    with pytest.raises(StageError, match="no such pose"):
        assemble(tmp_path / "b", plan, hero_hose=False)


def test_standing_variant_has_empty_chair_and_three_quarter_is_not_rigged(rigged):
    _, html, reel = rigged
    assert '<g id="s1-hero-chair"></g><g id="s1-hero-rigmount"></g>' in html
    tq = [v for acts in reel["actors"].values() for a in acts.values() for v in a["variants"] if v["view"] == "three_quarter"]
    assert tq and all("rig" not in v for v in tq)
    assert f'id="{tq[0]["id"]}-rigmount"' not in html


# ------------------------------------------------------------------ rig_items
TABLE = rigmod.poses_for(RIG)
GRIP_PROP = ({"x": 0.5, "y": 0.8, "scale": 1.0, "facing": "right"}, {"anchors": {"grip": (50, 40)}, "ground": (50, 100)})


def items(actor, props=None, table=None, sc=1.0):
    shots = [{"characters": [actor]}]
    return composer.rig_items("hero", shots, RIG, table or TABLE, sc, (300, 880), props or {"phone": GRIP_PROP})


def actor(**kw):
    return {"id": "hero", "x": 0.5, "y": 0.8, "facing": "right", "acting": [], "actions": [], **kw}


def reach(t, to, hand="r", dur=1.0):
    return {"do": "reach", "t": t, "to": to, "hand": hand, "dur": dur}


def test_rig_items_reach_to_a_body_spot():
    out = items(actor(actions=[reach(1.0, "head", "l")]))
    assert out == [{"t": 1.0, "pose": rigmod.spot_reach("head", "l", RIG), "hold": 1.0}]


def test_rig_items_reach_to_a_free_prop_in_drawing_units():
    out = items(actor(actions=[reach(1.0, "phone")]))
    assert out[0]["pose"] == {"reach_r": [300.0, 820.0], "hand_r": "open"}
    # facing left, the prop 108 px to the right of the ground point: the x mirrors
    prop = ({**GRIP_PROP[0], "x": (540 + 108) / 1080}, GRIP_PROP[1])
    out = items(actor(facing="left", actions=[reach(1.0, "phone")]), {"phone": prop})
    assert out[0]["pose"]["reach_r"] == [pytest.approx(300 - 108, abs=0.1), pytest.approx(820.0)]
    # seated: the body is 78 lower in the drawing, so the point is 78 higher
    out = items(actor(pose="sitting", actions=[reach(1.0, "phone")]))
    assert out[0]["pose"]["reach_r"] == [pytest.approx(300.0), pytest.approx(820.0 - 78)]
    # a scaled actor sees the same pixel distance as 1/scale drawing units
    out = items(actor(actions=[reach(1.0, "phone")], y=0.8), sc=2.0)
    assert out[0]["pose"]["reach_r"] == [pytest.approx(300.0), pytest.approx(880 + (1476 - 1536) / 2.0)]


def test_rig_items_walk_before_the_reach_moves_the_ground_point():
    walk = {"do": "walk_to", "t": 0.0, "dur": 1.0, "x": 0.7, "y": 0.8}
    out = items(actor(actions=[walk, reach(2.0, "phone")]))
    assert out[0]["pose"]["reach_r"] == [pytest.approx(300 + (540 - 756)), pytest.approx(820.0)]
    # a walk still going on at the reach does not count
    out = items(actor(actions=[{**walk, "dur": 3.0}, reach(2.0, "phone")]))
    assert out[0]["pose"]["reach_r"][0] == pytest.approx(300.0)


def test_rig_items_unknown_target_and_gestures():
    assert items(actor(actions=[reach(1.0, "nowhere")])) == []
    out = items(actor(acting=[{"t": 0.5, "do": "shrug", "dur": 1.2}, {"t": 0.6, "do": "nod"}]))
    assert out == [{"t": 0.5, "pose": "shrug", "hold": 1.2, "symmetric": True}]   # both arms alike: one trails (0040)
    other = composer.rig_items("kavita", [{"characters": [actor()]}], RIG, TABLE, 1.0, (300, 880), {})
    assert other == []


# ------------------------------------------------------------------ planner
def test_pose_names_from_hose_stances_only():
    assert s5.pose_names({"id": "x", "hose": dict(HOSE)}) == ["standing", "sitting"]
    assert s5.pose_names({"id": "x"}) == ["standing"]
    assert s5.pose_names({"id": "x", "hose": {"file": "f"}}) == ["standing"]


def _gesture_ctx(with_hose):
    c = copy.deepcopy(PLAN_CTX)
    if with_hose:
        c["characters"]["mohit"]["hose"] = dict(HOSE)
    return c


def test_validate_plan_gesture_needs_a_hose():
    d = plan_good()
    d["shots"][0]["characters"][0]["acting"] = [{"t": 0.5, "do": "shrug", "dur": 0.8}]
    with pytest.raises(ValueError) as e:
        s5.validate_plan(copy.deepcopy(d), _gesture_ctx(False))
    msg = str(e.value)
    assert msg.count("jointed") == 1 and "shrug" in msg
    s5.validate_plan(copy.deepcopy(d), _gesture_ctx(True))
    # old actions are unaffected, with or without a hose
    old = plan_good()
    old["shots"][0]["characters"][0]["acting"] = [{"t": 0.5, "do": "point_l", "dur": 0.8}, {"t": 1.0, "do": "nod", "dur": 0.5}]
    s5.validate_plan(copy.deepcopy(old), _gesture_ctx(False))
    s5.validate_plan(copy.deepcopy(old), _gesture_ctx(True))


def test_gesture_names_are_actions_and_documented():
    for g in rigmod.gesture_names():
        assert g in s5.ACTIONS and g in s5.ACTION_HELP
    assert "reach" in s5.ACTION_KINDS and "reach" in s5.SERIES_ACTION_HELP


def _reach_errors(ctx, shots, **kw):
    return [e for e in s5.series_errors(shots, ctx) if "reach" in e]


@pytest.fixture
def reach_setup(ctx):
    shots = s5.prepare_series_shots(series_good()["shots"], ctx)

    def put(hose=True, props=None, **kw):
        ctx["characters"]["mohit"].pop("hose", None)
        if hose:
            ctx["characters"]["mohit"]["hose"] = dict(HOSE)
        shots[0]["props"] = props or []
        shots[0]["characters"][0]["actions"] = [act("reach", 1.0, dur=1.0, **{"hand": "r", "to": "head", **kw})]
        return _reach_errors(ctx, shots)
    return put


def test_series_errors_reach_rules(reach_setup):
    assert any("not `jointed`" in e for e in reach_setup(hose=False))
    assert any("needs hand" in e for e in reach_setup(hand=None))
    errs = reach_setup(to="zzz")
    assert len(errs) == 1 and "can't reach 'zzz'" in errs[0]
    assert all(s in errs[0] for s in rigmod.spot_names())
    assert reach_setup(to="chest") == []
    free = {"id": "phone_torch", "x": .5, "y": .5, "scale": 1, "held_by": None, "hand": None, "aim": None,
            "enter_t": 0, "motion": "m"}
    assert reach_setup(props=[free], to="phone_torch") == []
    held = {**free, "held_by": "mohit", "hand": "l"}
    errs = reach_setup(props=[held], to="phone_torch")
    assert len(errs) == 1 and "can't reach 'phone_torch'" in errs[0]


def test_normalize_series_shots_reach_and_walk_fields():
    shots = [{"start": 0.0, "end": 5.0, "props": [], "characters": [{"actions": [
        {"kind": "reach", "t": 1, "dur": 1.5, "x": 0.4, "y": 0.5, "view": "front", "facing": "left", "pose": "sitting",
         "hand": "l", "to": "head"},
        {"kind": "walk_to", "t": 2, "dur": 1.0, "x": 0.3, "y": 0.6, "view": None, "facing": None, "pose": None,
         "hand": "r", "to": "chest"}]}]}]
    r, w = s5.normalize_series_shots(shots)[0]["characters"][0]["actions"]
    assert (r["dur"], r["hand"], r["to"]) == (1.5, "l", "head")
    assert all(r[k] is None for k in ("x", "y", "view", "facing", "pose"))
    assert w["hand"] is None and w["to"] is None and (w["x"], w["y"], w["dur"]) == (0.3, 0.6, 1.0)
    assert shots[0]["characters"][0]["actions"][0]["x"] == 0.4      # input untouched


def test_jointed_line_and_prompt_vars(job, ctx):
    line = s5.jointed_line({"id": "x", "hose": dict(HOSE)})
    text = line["jointed"]
    assert any(g in text for g in rigmod.gesture_names()) and any(sp in text for sp in rigmod.spot_names())
    assert "reach" in text
    assert s5.jointed_line({"id": "x"}) == {} and s5.jointed_line(None) == {}
    bible = job.read_json("bible.json")
    bible["characters"][0]["hose"] = dict(HOSE)
    v = s5.series_prompt_vars({}, bible, job.read_json("part.json"), lines_json(), ctx)
    by_id = {c["id"]: c for c in v["characters"]}
    assert "jointed" in by_id["mohit"] and "sitting" in by_id["mohit"]["poses"]
    assert "jointed" not in by_id["kavita"]


# ------------------------------------------------------------------ rig.attach
def _front(**kw):
    return {"head_bbox": [200, 100, 200, 230], "bbox": [150, 90, 300, 790], **kw}


def test_attach_creates_a_stance_entry_without_svg():
    c = {"id": "x", "poses": {"standing": {"rig": _front()}}}
    rigmod.attach(c, "characters/x_hose.json", RIG)
    assert c["hose"] == {"file": "characters/x_hose.json", "stances": ["sitting"]}
    e = c["poses"]["sitting"]
    dy = RIG["stances"]["sitting"]["pose"]["body_y"]
    assert dy == 78
    assert "svg" not in e and e["hose"] is True
    assert e["viewbox"] == [600, 900] and e["ground"] == [300.0, 880.0]
    assert e["rig"]["head_bbox"] == [200, 100 + dy, 200, 230]
    assert e["rig"]["bbox"] == [150, 90 + dy, 300, 790 - dy]
    assert rigmod.hose_file(c) == "characters/x_hose.json" and rigmod.bible_stances(c) == ["sitting"]
    assert c["poses"]["standing"]["rig"]["head_bbox"] == [200, 100, 200, 230]   # standing untouched


def test_attach_keeps_a_drawn_sitting_svg_and_bbox_but_replaces_the_head_box():
    c = {"id": "x", "poses": {"standing": {"rig": _front()},
                              "sitting": {"svg": "characters/x_sit.svg", "viewbox": [600, 900], "ground": [300, 880],
                                          "rig": {"head_bbox": [1, 2, 3, 4], "bbox": [5, 6, 7, 8]}}}}
    rigmod.attach(c, "characters/x_hose.json", RIG)
    e = c["poses"]["sitting"]
    assert e["svg"] == "characters/x_sit.svg" and e["hose"] is True
    assert e["rig"]["bbox"] == [5, 6, 7, 8]
    assert e["rig"]["head_bbox"] == [200, 178, 200, 230]


def test_a_library_character_with_a_rig_is_tagged_and_shows_its_pose_sheet(tmp_path):
    import json as _json
    import shutil as _sh
    from pathlib import Path as _P
    from reelgen import rig as _rig
    from reelgen.studio import library
    folder = tmp_path / "cast" / "ravi"
    folder.mkdir(parents=True)
    drawing = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"/></svg>'
    (folder / "ravi.svg").write_text(drawing)
    (folder / "item.json").write_text(_json.dumps({
        "kind": "cast", "id": "ravi", "name": "Ravi", "tags": ["sitting"], "preview": "/files/library/cast/ravi/ravi.svg?v=1",
        "gallery": [{"label": "Sitting", "src": "/x.svg"}]}))
    plain = library.get_item("cast", "ravi", tmp_path)
    assert plain.tags == ["sitting"] and [g.label for g in plain.gallery] == ["Sitting"]
    (folder / "hose.json").write_text("{}")                      # not a rig: ignored
    assert library.get_item("cast", "ravi", tmp_path).tags == ["sitting"]
    rig = _json.loads((_P(__file__).parent / "fixtures/rig/arjun_rig.json").read_text())
    (folder / "hose.json").write_text(_json.dumps(_rig.stamp(rig, drawing)))
    assert library.get_item("cast", "ravi", tmp_path).tags == ["jointed", "sitting"]
    (folder / "rig_sheet.png").write_bytes(b"png")
    item = library.get_item("cast", "ravi", tmp_path)
    assert [g.label for g in item.gallery] == ["Sitting", "Rig poses"]
    assert item.gallery[-1].src.startswith("/files/library/cast/ravi/rig_sheet.png?v=")
    # the drawing changed after the rig was made: the old rig must not be used
    (folder / "ravi.svg").write_text(drawing.replace('id="body"', 'id="body" data-new="1"'))
    stale = library.get_item("cast", "ravi", tmp_path)
    assert stale.tags == ["sitting"] and [g.label for g in stale.gallery] == ["Sitting"]


def test_rig_stamp_and_fits():
    from reelgen import rig as _rig
    r = {"arms": {}, "legs": {}, "parts": {}}
    assert _rig.fits(r, "<svg/>") and not _rig.fits(None, "<svg/>") and not _rig.fits(r, None)
    _rig.stamp(r, "<svg/>")
    assert _rig.fits(r, "<svg/>") and _rig.fits(r, "  <svg/>\n") and not _rig.fits(r, "<svg></svg>")
