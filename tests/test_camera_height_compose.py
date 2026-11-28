"""Camera height in the composer and the kit (decision 0041): a shot from low or high uses the set's drawing from there,
figures without a drawing from there lean (the tilt), a drawing from there is used when drawn and the rule is on, and a
walk with a depth_scale grows or shrinks the walker. Builds its own job in a temp folder: no browser, no render."""
import copy
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

from reelgen import camera_height as CH
from reelgen import composer, scriptgen
from reelgen import job as jobmod
from reelgen import rig as rigmod
from reelgen import voice
from reelgen.config import ROOT, load_config
from reelgen.job import Job
from tests.test_composer import HARNESS, PLAN2, V2, _hero_info, _mini_reel, _reel, creative2, v2_bible

LOW_MARK = "#112233"      # the colour the low drawing of the set has and the eye one hasn't
HERO_MARK = "#abcdef"     # ... and the hero's drawing from below
RIG = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobmod, "WORK", tmp_path / "work")
    j = Job(id="t")
    j.dir.mkdir(parents=True)
    voice.write_wav(j.path("audio.wav"), np.zeros(48000, dtype=np.float32))
    j.write_json("envelope.json", {"fps": 30, "values": [0.0] * 800})
    j.write_json("bible.json", {"style": {}, "characters": [], "settings": []})
    (j.dir / "sets").mkdir()
    (j.dir / "characters").mkdir()
    return j


def bible_for(job, low_set=True, hero_low=True):
    """The v2 fixture bible with the wide angle drawn from low, and the hero's front drawn from low."""
    b = v2_bible(job)
    wide = next(s for s in b["settings"] if s["id"] == "pasture")["angles"]["wide"]
    if low_set:
        svg = (V2 / "angle_wide.svg").read_text().replace("#3a2418", LOW_MARK)
        job.path("sets/pasture_wide_low.svg").write_text(svg)
        wide["heights"] = {"low": {"svg": "sets/pasture_wide_low.svg", "viewbox": [1296, 2304], "ground_y": 1560.0,
                                   "horizon_y": 1340.0, "layers": wide["layers"]}}
    if hero_low:
        text = (V2 / "hero.svg").read_text().replace("#efe6d6", HERO_MARK)
        job.path("characters/hero_front_low.svg").write_text(text)
        hero = next(c for c in b["characters"] if c["id"] == "hero")
        hero["heights"] = {"low": {"front": {"svg": "characters/hero_front_low.svg", "viewbox": [600, 900], "ground": [300, 880], "rig": {}}}}
    return b


def build(job, tmp_path, plan=None, bible=None, rule=True, hose=False):
    plan = copy.deepcopy(plan or PLAN2)
    bible = bible if bible is not None else bible_for(job)
    out = tmp_path / "composition"
    cfg = load_config()
    if hose:
        next(c for c in bible["characters"] if c["id"] == "hero")["hose"] = {"file": "characters/x_hose.json", "stances": ["sitting"]}
    composer.assemble(job, cfg, plan, bible, creative2(plan), out)
    return (out / "index.html").read_text(), plan


@pytest.fixture
def rule_on(monkeypatch):
    monkeypatch.setattr(scriptgen, "strengths_of", lambda cfg, kind=None: {CH.VIEWS_RULE: "must"})


@pytest.fixture
def rule_off(monkeypatch):
    monkeypatch.setattr(scriptgen, "strengths_of", lambda cfg, kind=None: {})


def low(plan, *ids):
    for s in plan["shots"]:
        if s["id"] in ids:
            s["camera_height"] = "low"
    return plan


def shot_html(html, sid):
    """The markup of one shot's group (from its div to the next shot's)."""
    m = re.search(rf'<div id="{sid}" class="shot clip".*?(?=<div id="s\d" class="shot clip"|<div id="dip")', html, re.S)
    return m.group(0)


# ------------------------------------------------------------------------------------------------ old plans
def test_old_plan_has_no_tilt_and_no_dz(job, tmp_path, rule_on):
    html, _ = build(job, tmp_path)
    assert 'class="tilt"' not in html and "-dz" not in html and LOW_MARK not in html and HERO_MARK not in html


def test_eye_level_keys_and_a_bible_with_heights_compose_the_same_page(job, tmp_path, rule_on):
    base, _ = build(job, tmp_path)
    plan = copy.deepcopy(PLAN2)
    for s in plan["shots"]:
        s["camera_height"] = "eye"
    same, _ = build(job, tmp_path, plan=plan)     # drawings from other heights exist but no shot looks from there
    # (the plan's own json in the page lists the keys; the markup and the kit's data are the same)
    assert re.sub(r',?"camera_height":"eye"', "", same) == base


BEFORE_0041 = "f124288"           # main just before decision 0041


def test_the_page_is_the_one_the_code_before_this_change_made(job, tmp_path, rule_on):
    """A plan without camera heights, depth scales or drawings from other heights: the page's markup is the one the
    composer made before decision 0041 (main at f124288, pinned so the check keeps its meaning after this change is
    committed; skipped once that old composer can no longer run against newer modules)."""
    import importlib.util
    import subprocess as sp
    old = sp.run(["git", "show", f"{BEFORE_0041}:reelgen/composer.py"], cwd=ROOT, capture_output=True, text=True)
    if old.returncode != 0:
        pytest.skip("no git history to compare with")
    path = tmp_path / "composer_before.py"
    path.write_text(old.stdout)
    bible = bible_for(job, low_set=False, hero_low=False)
    cfg = load_config()
    try:
        spec = importlib.util.spec_from_file_location("composer_before", path)
        before = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(before)
        before.assemble(job, cfg, copy.deepcopy(PLAN2), copy.deepcopy(bible), creative2(), tmp_path / "old")
    except (ImportError, AttributeError, TypeError) as e:
        pytest.skip(f"the composer of {BEFORE_0041} no longer runs against today's modules: {e}")
    composer.assemble(job, cfg, copy.deepcopy(PLAN2), copy.deepcopy(bible), creative2(), tmp_path / "new")
    # later additions that every page carries and that have nothing to do with heights: the twist card's style
    # (channels-and-sharing, 26 Nov); the sticker's dark default ink and the gesture names on every page (27 Nov)
    later = lambda s: re.sub(r',"gestures":\[[^\]]*\]', "",  # noqa: E731
                             re.sub(r"\n *\.card\.(?:twist|send_after|vote)[^}]*\}", "", s)
                             .replace(".sticker { color:#1b130d; ", ".sticker { "))
    assert later((tmp_path / "old/index.html").read_text()) == later((tmp_path / "new/index.html").read_text())


# ------------------------------------------------------------------------------------------------ groups
def test_continuous_shots_of_different_heights_are_separate_groups():
    plan = copy.deepcopy(PLAN2)
    assert [g["host"]["id"] for g in composer.shot_groups(plan)][:3] == ["s1", "s2", "s5"]
    low(plan, "s3", "s4")                                    # s2 stays eye; s3 and s4 (continuous) look from below
    groups = composer.shot_groups(plan)
    assert [(g["host"]["id"], [s["id"] for s in g["shots"]]) for g in groups][:4] == [
        ("s1", ["s1"]), ("s2", ["s2"]), ("s3", ["s3", "s4"]), ("s5", ["s5"])]


# ------------------------------------------------------------------------------------------------ sets and tilt
def test_a_low_shot_uses_the_sets_low_drawing_and_tilts_what_has_no_drawing(job, tmp_path, rule_off):
    plan = low(copy.deepcopy(PLAN2), "s1")
    html, _ = build(job, tmp_path, plan=plan)
    s1 = shot_html(html, "s1")
    assert LOW_MARK in s1 and LOW_MARK not in shot_html(html, "s5")        # s5 is the same angle at eye level
    n = CH.numbers(load_config())
    tilts = re.findall(r'<div class="tilt" style="position:absolute;inset:0;transform-origin:([\d.]+)px ([\d.]+)px;transform:([^"]+)">', s1)
    assert len(tilts) == 2                                                  # the hero (rule off: no drawing) and the cow
    cow, hero = tilts                                                       # props are drawn behind the actors
    assert hero[2] == CH.tilt_css("low", n, 1.0)                            # the hero stands at scale 1
    assert (float(hero[0]), float(hero[1])) == (300.0, 880.0)               # about its feet
    assert cow[2] == CH.tilt_css("low", n, 1.0)
    assert 'class="tilt"' not in shot_html(html, "s2")                      # other shots are eye level


def test_tilt_origin_and_perspective_follow_the_actors_scale(job, tmp_path, rule_off):
    plan = low(copy.deepcopy(PLAN2), "s1")
    plan["shots"][0]["characters"][0]["scale"] = 0.5
    html, _ = build(job, tmp_path, plan=plan)
    m = re.search(r'<div id="s1-hero" class="actor".*?class="tilt" style="position:absolute;inset:0;transform-origin:([\d.]+)px ([\d.]+)px;transform:([^"]+)"', shot_html(html, "s1"), re.S)
    assert (m.group(1), m.group(2)) == ("150.0", "440.0")
    assert m.group(3) == CH.tilt_css("low", CH.numbers(load_config()), 0.5)


def test_the_tilt_goes_inside_each_variant_of_a_multi_drawing_actor(job, tmp_path, rule_off):
    plan = low(copy.deepcopy(PLAN2), "s3", "s4")             # s4 turns and kneels: the hero has several drawings
    html, _ = build(job, tmp_path, plan=plan)
    g = shot_html(html, "s3")
    assert g.count('class="var"') >= 2
    assert all('class="var"' not in t for t in re.findall(r'<div class="tilt"[^>]*>', g))
    assert re.search(r'class="var"[^>]*><div class="tilt"', g)


def test_a_height_drawing_is_used_when_drawn_and_the_rule_is_on(job, tmp_path, rule_on):
    plan = low(copy.deepcopy(PLAN2), "s1")
    html, plan2 = build(job, tmp_path, plan=plan)
    s1 = shot_html(html, "s1")
    assert HERO_MARK in s1                                    # the drawing from below
    tilts = re.findall(r'class="tilt"', s1)
    assert len(tilts) == 1                                    # only the cow (no drawing of its own from below)
    assert HERO_MARK not in shot_html(html, "s5")


def test_a_height_drawing_is_ignored_when_the_rule_is_off(job, tmp_path, rule_off):
    html, _ = build(job, tmp_path, plan=low(copy.deepcopy(PLAN2), "s1"))
    assert HERO_MARK not in html


def test_rigged_character_that_gestures_keeps_its_eye_rig_and_tilt(job, tmp_path, rule_on, monkeypatch):
    monkeypatch.setattr(composer.rigmod, "load", lambda p: RIG)
    gesture = next(n for n in rigmod.gesture_names() if not rigmod.symmetric(n))
    plan = low(copy.deepcopy(PLAN2), "s1")
    plan["shots"][0]["characters"][0]["acting"] = [{"t": 1.0, "do": gesture, "dur": 0.8}]
    html, _ = build(job, tmp_path, plan=plan, hose=True)
    s1 = shot_html(html, "s1")
    assert HERO_MARK not in s1 and s1.count('class="tilt"') == 2
    v = _reel(html)["actors"]["s1"]["hero"]["variants"][0]
    assert v["rig"] is True and v["rig_key"] == "hero"


def test_rigged_character_that_does_not_gesture_shows_the_height_drawing_as_a_drawing(job, tmp_path, rule_on, monkeypatch):
    monkeypatch.setattr(composer.rigmod, "load", lambda p: RIG)
    html, _ = build(job, tmp_path, plan=low(copy.deepcopy(PLAN2), "s1"), hose=True)
    s1 = shot_html(html, "s1")
    assert HERO_MARK in s1 and s1.count('class="tilt"') == 1
    assert not _reel(html)["actors"]["s1"]["hero"]["variants"][0].get("rig")


def test_a_height_drawings_own_rig_is_played(job, tmp_path, rule_on, monkeypatch):
    monkeypatch.setattr(composer.rigmod, "load", lambda p: RIG)
    bible = bible_for(job)
    next(c for c in bible["characters"] if c["id"] == "hero")["heights"]["low"]["front"]["hose"] = {"file": "characters/hero_front_low_hose.json"}
    html, _ = build(job, tmp_path, plan=low(copy.deepcopy(PLAN2), "s1"), bible=bible, hose=True)
    v = _reel(html)["actors"]["s1"]["hero"]["variants"][0]
    assert v["rig"] is True and v["rig_key"] == "hero/front@low"
    assert HERO_MARK in shot_html(html, "s1") or "rigmount" in shot_html(html, "s1")


# ------------------------------------------------------------------------------------------------ walks
def test_a_walk_with_a_depth_scale_gets_a_dz_wrapper(job, tmp_path, rule_on):
    plan = copy.deepcopy(PLAN2)
    walk = next(a for a in plan["shots"][1]["characters"][0]["actions"] if a["do"] == "walk_to")
    walk["depth_scale"] = 0.6
    html, _ = build(job, tmp_path, plan=plan)
    s2 = shot_html(html, "s2")
    m = re.search(r'<div id="s2-hero-dz" style="position:absolute;inset:0;transform-origin:([\d.]+)px ([\d.]+)px">', s2)
    assert m and (m.group(1), m.group(2)) == ("300.0", "880.0")
    assert "-dz" not in shot_html(html, "s1")
    assert _reel(html)["plan"]["shots"][1]["characters"][0]["actions"][0]["depth_scale"] == 0.6


def test_a_walk_without_a_depth_scale_has_no_wrapper(job, tmp_path, rule_on):
    html, _ = build(job, tmp_path)
    assert "-dz" not in html


# ------------------------------------------------------------------------------------------------ the kit
@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_kit_walk_scales_the_dz_element_with_the_walks_ease():
    def calls_for(extra):
        shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [
            {"id": "hero", "actions": [{"do": "walk_to", "x": 0.65, "y": 0.8, "t": 1.0, "dur": 2.0, **extra},
                                       {"do": "walk_to", "x": 0.3, "y": 0.8, "t": 4.0, "dur": 1.0, **{k: 1.2 for k in extra}}]}]}
        reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}})
        spec = {"kit": str(ROOT / "assets/kit/kit.js"), "reel": reel, "js": {}, "rects": {}, "missing": []}
        r = subprocess.run(["node", "-e", HARNESS], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["calls"]

    calls = calls_for({"depth_scale": 0.6})
    dz = [c for c in calls if c.get("id") == "s1-hero-dz"]
    assert len(dz) == 2
    assert dz[0]["m"] == "fromTo" and dz[0]["t"] == 1.0
    assert dz[0]["from"] == {"scale": 1} and dz[0]["to"]["scale"] == 0.6 and dz[0]["to"]["duration"] == 2.0
    assert dz[0]["to"]["ease"] == "power1.inOut" and dz[0]["to"]["immediateRender"] is False
    assert dz[1]["t"] == 4.0 and dz[1]["from"] == {"scale": 0.6} and dz[1]["to"]["scale"] == 1.2     # starts where the last ended
    assert not [c for c in calls_for({}) if c.get("id") == "s1-hero-dz"]
