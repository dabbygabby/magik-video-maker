"""The composer's markup for the camera playbook (shake wrapper, whip smear filter, an orbit's second set and a prop's
orbit drawings) and the REEL flags the kit decides by. Plans without these moves get none of it. No browser."""
import copy
import re

import pytest

from reelgen import composer
from reelgen.config import load_config
from reelgen.job import Job
from tests.test_composer import PLAN2, _reel, creative2, v2_bible

COW = "cow.svg"


def build(tmp_path, mutate=None, bible_mutate=None):
    """Assemble the v2 fixture plan (its whip_pan transition into s5 made a cut) after `mutate(plan)`."""
    plan = copy.deepcopy(PLAN2)
    next(s for s in plan["shots"] if s["id"] == "s5")["transition_in"] = "cut"
    if mutate:
        mutate(plan)
    job = Job.load("lucknow-p1")
    bible = copy.deepcopy(v2_bible(job))
    if bible_mutate:
        bible_mutate(bible)
    out = composer.assemble(job, load_config(), plan, bible, creative2(plan), tmp_path / "c")
    html = (out / "index.html").read_text()
    return html, _reel(html)


def shot(plan, sid):
    return next(s for s in plan["shots"] if s["id"] == sid)


def static(html):
    return re.sub(r"window\.REEL = \{.*?\};</script>", "</script>", html, flags=re.S)


ORBIT = {"dir": 1, "deg": 45.0, "from_camera": 0.0, "to_camera": 45.0, "to_angle": "reverse"}


def orbit_s1(plan):
    s = shot(plan, "s1")
    s["camera"] = {"type": "orbit_right", "from": 1.0, "to": 1.2, "focus_x": 0.5, "focus_y": 0.5}
    s["orbit"] = dict(ORBIT)


def test_a_plain_plan_has_no_shake_smear_or_second_set(tmp_path):
    html, reel = build(tmp_path)
    page = static(html)
    for needle in ("-shake", "cam-shake", "whip-defs", "whip-smear", "-set2", "-fgset", "-bg2-", "-ov0"):
        assert needle not in page
    assert not ({"smear", "shakers", "set2"} & set(reel))
    assert all("swaps" not in p for props in reel["props"].values() for p in props.values())
    assert '<div class="fg-set">' in html                  # a plain page is byte-for-byte what it was before 0035


def test_shake_wraps_the_cam_and_lists_the_group(tmp_path):
    def mut(plan):
        shot(plan, "s1")["camera"]["shake"] = 0.5
    html, reel = build(tmp_path, mut)
    assert ('<div id="s1-in" class="shot-in"><div id="s1-shake" class="cam-shake" style="position:absolute;inset:0">'
            '<div id="s1-cam" class="cam">' in html)
    assert reel["shakers"] == ["s1"] and "s2-shake" not in html
    assert html.count('id="s1-shake"') == 1


def test_a_crash_zoom_gets_the_wrapper_for_its_kick(tmp_path):
    def mut(plan):
        shot(plan, "s2")["camera"] = {"type": "crash_zoom", "from": 1.0, "to": 1.3, "focus_x": 0.5, "focus_y": 0.4}
    html, reel = build(tmp_path, mut)
    assert reel["shakers"] == ["s2"] and 'id="s2-shake"' in html and 'id="s1-shake"' not in html


def test_a_shake_in_a_continuous_shot_wraps_the_whole_group(tmp_path):
    def mut(plan):
        shot(plan, "s3")["camera"]["shake"] = 1          # s3 continues s2
    html, reel = build(tmp_path, mut)
    assert reel["shakers"] == ["s2"] and 'id="s3-shake"' not in html


def test_the_whip_pan_transition_adds_the_smear_filter_once(tmp_path):
    html, reel = build(tmp_path, lambda plan: shot(plan, "s5").update(transition_in="whip_pan"))
    assert reel["smear"] is True and html.count('id="whip-smear"') == 1 and html.count('id="whip-defs"') == 1
    assert '<feGaussianBlur id="whip-smear-blur" stdDeviation="0 0"/>' in html
    assert re.search(r'</div>\s*<svg id="whip-defs" width="0" height="0" style="position:absolute" aria-hidden="true" '
                     r'data-layout-ignore>', html)
    assert html.index('id="whip-defs"') > html.index('id="s8"') and html.index('id="whip-defs"') < html.index('id="dip"')


def test_a_whip_pan_camera_adds_the_smear_filter_too(tmp_path):
    html, reel = build(tmp_path, lambda plan: shot(plan, "s1")["camera"].update(type="whip_pan"))
    assert reel["smear"] is True and html.count('id="whip-smear"') == 1


def test_an_orbit_to_a_drawn_angle_inlines_the_second_set_lifted_to_the_same_floor(tmp_path):
    def bible(b):
        b["settings"][-1]["angles"]["reverse"]["ground_y"] = 1580      # 80 px lower than the wide angle's 1500
    html, reel = build(tmp_path, orbit_s1, bible)
    assert reel["set2"] == ["s1"]
    for needle in ('<div id="s1-set2" class="set set-pasture set-angle" style="opacity:0;transform:translateY(-80px)">',
                   '<div id="s1-fgset2" class="fg-set" style="opacity:0;transform:translateY(-80px)">'):
        assert needle in html
    for layer in ("bg2-sky", "bg2-far", "bg2-mid", "bg2-ground", "fr2-fg-left", "fr2-fg-right"):
        assert f'id="s1-{layer}"' in html, layer
    assert 'id="s1-bg-sky"' in html and 'id="s1-fr-fg-left"' in html
    # the second set follows the first set, the second fg-set follows the first fg-set
    assert html.index('id="s1-set2"') > html.index('class="set set-pasture set-angle"') and \
        html.index('id="s1-fgset2"') > html.index('id="s1-fgset"')
    assert 'id="s2-set2"' not in html and 'id="s2-fgset"' not in html     # only the orbit's group fades its fg-set


def test_the_lift_is_clamped(tmp_path):
    html, _ = build(tmp_path, orbit_s1, lambda b: b["settings"][-1]["angles"]["reverse"].update(ground_y=1100))
    assert "translateY(150px)" in html


def test_an_orbit_without_a_second_drawing_adds_no_second_set(tmp_path):
    def mut(plan):
        orbit_s1(plan)
        shot(plan, "s1")["orbit"]["to_angle"] = None
    html, reel = build(tmp_path, mut)
    assert "set2" not in reel and 'id="s1-set2"' not in html


def test_the_second_set_comes_from_the_groups_first_orbit(tmp_path):
    def mut(plan):
        orbit_s1(plan)
        s3 = shot(plan, "s3")                           # an orbit inside a continuous group: the host's group
        s3["camera"]["type"] = "orbit_left"
        s3["orbit"] = {"dir": -1, "deg": 30.0, "from_camera": 0.0, "to_camera": -30.0, "to_angle": "wide"}
        shot(plan, "s2")["camera"]["type"] = "orbit_right"
        shot(plan, "s2")["orbit"] = dict(ORBIT, to_angle="wide")
    html, reel = build(tmp_path, mut)
    assert reel["set2"] == ["s1", "s2"]                  # s2's group: its first orbit shot is s2 itself


def test_a_prop_under_an_orbit_gets_a_variant_per_drawing_and_swaps(tmp_path):
    def bible(b):
        b["props"]["cow"].update(drawn_from="side", drawn_facing="right",
                                 views={"three_quarter": {"svg": b["props"]["cow"]["svg"]}})

    def mut(plan):
        orbit_s1(plan)
        cow = next(p for p in shot(plan, "s1")["props"] if p["id"] == "cow")
        cow.update(view="side", facing="left", orbit_views=[{"t": 1.2, "view": "three_quarter", "facing": "left"},
                                                            {"t": 2.2, "view": "side", "facing": "left"}])
    html, reel = build(tmp_path, mut, bible)
    assert 'id="s1-prop-cow-ov0" class="var"' in html and 'id="s1-prop-cow-ov1" class="var" style="left:' in html
    assert 'id="s1-prop-cow-ov2"' not in html                              # back to the first drawing: no third
    assert re.search(r'id="s1-prop-cow-ov1" class="var" style="[^"]*opacity:0"', html)
    assert reel["props"]["s1"]["cow"]["swaps"] == [{"t": 1.2, "from": 0, "to": 1}, {"t": 2.2, "from": 1, "to": 0}]
    assert "swaps" not in reel["props"]["s1"]["phone"]


def test_a_prop_whose_views_show_one_drawing_keeps_the_plain_markup(tmp_path):
    def mut(plan):
        orbit_s1(plan)
        cow = next(p for p in shot(plan, "s1")["props"] if p["id"] == "cow")
        cow.update(view="side", facing="left", orbit_views=[{"t": 1.2, "view": "three_quarter", "facing": "left"}])
    html, reel = build(tmp_path, mut)                                      # the cow has no drawn views: its own, always
    assert "s1-prop-cow-ov0" not in html and "swaps" not in reel["props"]["s1"]["cow"]
