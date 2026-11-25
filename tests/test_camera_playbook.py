"""The camera playbook (reelgen/camera_playbook.py): pooling measures, picking study reels, a look's kit sizes and the
planner's guidance text. Fake measures and tmp folders only."""
import json

import pytest

from reelgen import camera_playbook as cp
from reelgen import styles
from test_series_plan import ctx, job, lines_json  # noqa: F401  (fixtures for the prompt test)
import reelgen.stages.s5_plan as s5
from reelgen.llm import LLM


def reel(seconds=20.0, shots=None, moves=None, moments=None):
    return {"seconds": seconds,
            "shots": shots if shots is not None else [{"t0": 0, "t1": 10, "move": "push_in"},
                                                      {"t0": 10, "t1": 20, "move": "static"}],
            "moves": moves or [], "moments": moments or {}}


M1 = reel(20.0, moves=[
    {"move": "crash_zoom", "t0": 1, "dur": 0.25, "zoom": 0.3, "after": "hold", "shot": 0},
    {"move": "crash_zoom", "t0": 5, "dur": 0.25, "zoom": 0.2, "after": "settle", "shot": 0},
    {"move": "push_in", "t0": 0, "dur": 10, "zoom": 0.1, "shot": 0},
    {"move": "whip_pan", "t0": 10, "dur": 0.3, "joins": True, "travel": 0.4, "shot": 1},
    {"move": "handheld", "t0": 10, "dur": 5.0, "px": 4.0, "hz": 3.0, "shot": 1}],
    moments={"hook": {"n": 1, "moves": {"crash_zoom": 1}}, "turn": {"n": 2, "moves": {"whip_pan": 1, "cut": 1}}})
M2 = reel(10.0, shots=[{"t0": 0, "t1": 10, "move": "push_in"}], moves=[
    {"move": "crash_zoom", "t0": 3, "dur": 0.15, "zoom": 0.4, "after": "hold", "shot": 0},
    {"move": "whip_pan", "t0": 6, "dur": 0.2, "joins": False, "shot": 0}],
    moments={"hook": {"n": 1, "moves": {"none": 1}}, "turn": {"n": 2, "moves": {"whip_pan": 1}}})


# ---------------------------------------------------------------- pool


def test_pool_empty():
    assert cp.pool([]) is None
    assert cp.pool([{}, {"seconds": 0}]) is None


def test_pool_two_reels():
    pb = cp.pool([M1, M2])
    assert pb["reels"] == 2 and pb["seconds"] == 30.0 and pb["shots"] == 3 and pb["avg_shot_s"] == 10.0
    cz = pb["moves"]["crash_zoom"]
    assert cz["n"] == 3 and cz["reels"] == 2 and cz["per_10s"] == 1.0 and cz["shot_share"] == 0.0
    assert cz["zoom"] == 0.3 and cz["dur_s"] == 0.25          # medians
    assert cz["hold_share"] == pytest.approx(0.67)
    assert pb["moves"]["push_in"]["shot_share"] == pytest.approx(0.667, abs=0.001)    # 2 of 3 shots
    assert pb["moves"]["push_in"]["n"] == 1 and pb["moves"]["push_in"]["reels"] == 1
    wp = pb["moves"]["whip_pan"]
    assert wp["n"] == 2 and wp["joins_share"] == 0.5
    assert pb["handheld_share"] == pytest.approx(5.0 / 30, abs=0.001)
    assert "pan" not in pb["moves"] and "orbit" not in pb["moves"]


def test_pool_moments_are_summed_over_n():
    pb = cp.pool([M1, M2])
    assert pb["moments"]["hook"] == {"n": 2, "moves": {"crash_zoom": 0.5, "none": 0.5}}
    assert pb["moments"]["turn"]["n"] == 4
    assert pb["moments"]["turn"]["moves"] == {"whip_pan": 0.5, "cut": 0.25}
    assert "cta" not in pb["moments"]


def test_pool_signs_do_not_matter_for_sizes():
    r = reel(10.0, moves=[{"move": "push_in", "t0": 0, "dur": 5, "zoom": -0.1, "shot": 0}])
    assert cp.pool([r])["moves"]["push_in"]["zoom"] == 0.1


# ---------------------------------------------------------------- the study


def make_study(tmp_path, spec):
    """spec: {id: (format, production, views, camera dict or None)}"""
    for rid, (fmt, prod, views, cam) in spec.items():
        d = tmp_path / rid
        (d / "vault").mkdir(parents=True)
        (d / "anatomy.json").write_text(json.dumps({"format": fmt, "production": prod}))
        (d / "vault" / "reel.json").write_text(json.dumps({"views": views}))
        if cam is not None:
            (d / "camera.json").write_text(json.dumps(cam))
    return tmp_path


def test_study_reels_needs_camera_and_anatomy(tmp_path):
    make_study(tmp_path, {"r1": ("story", "animation", 10, M1), "r2": ("story", "animation", 5, None)})
    (tmp_path / "r3").mkdir()
    (tmp_path / "r3" / "camera.json").write_text(json.dumps(M1))      # no anatomy
    got = cp.study_reels(tmp_path)
    assert [r["id"] for r in got] == ["r1"]
    assert got[0]["views"] == 10 and got[0]["format"] == "story" and got[0]["production"] == "animation"


def test_pick_same_format_and_production_most_viewed_first(tmp_path):
    spec = {f"r{i}": ("story", "animation", 100 * i, M1) for i in range(1, 5)}
    spec["x"] = ("skit", "animation", 9999, M1)
    spec["y"] = ("story", "talking_head", 9999, M1)
    make_study(tmp_path, spec)
    rows, how = cp.pick_reels({"production": "animation", "format": "story"}, tmp_path)
    assert [r["id"] for r in rows] == ["r4", "r3", "r2", "r1"]
    assert how == "story reels made as animation"


def test_pick_falls_back_to_production(tmp_path):
    spec = {"a": ("story", "animation", 1, M1), "b": ("skit", "animation", 3, M1), "c": ("list", "animation", 2, M1),
            "d": ("story", "talking_head", 50, M1)}
    make_study(tmp_path, spec)
    rows, how = cp.pick_reels({"production": "animation", "format": "story"}, tmp_path)
    assert [r["id"] for r in rows] == ["b", "c", "a"] and how == "reels made as animation"


def test_pick_too_few_or_unknown(tmp_path):
    make_study(tmp_path, {"a": ("story", "animation", 1, M1), "b": ("story", "animation", 3, M1)})
    assert cp.pick_reels({"production": "animation", "format": "story"}, tmp_path) == ([], "")
    assert cp.pick_reels(None, tmp_path) == ([], "")
    assert cp.for_kind({"production": "animation"}, tmp_path) is None


def test_pick_at_most_n(tmp_path):
    make_study(tmp_path, {f"r{i:02d}": ("story", "animation", i, M1) for i in range(12)})
    rows, _ = cp.pick_reels({"production": "animation", "format": "story"}, tmp_path)
    assert len(rows) == cp.PICK
    assert len(cp.pick_reels({"production": "animation"}, tmp_path, n=4)[0]) == 4


def test_for_kind(tmp_path):
    make_study(tmp_path, {f"r{i}": ("story", "animation", i, M1) for i in range(3)})
    pb = cp.for_kind({"production": "animation", "format": "story"}, tmp_path)
    assert pb["source"] == "study" and pb["about"] == "story reels made as animation"
    assert pb["from"] == ["r2", "r1", "r0"] and pb["reels"] == 3


# ---------------------------------------------------------------- a look


@pytest.fixture
def looks(tmp_path, monkeypatch):
    monkeypatch.setattr(styles, "LIB_LOOKS", tmp_path / "looks")
    return tmp_path / "looks"


def write_look(looks, look, pooled):
    (looks / look).mkdir(parents=True, exist_ok=True)
    (looks / look / "camera.json").write_text(json.dumps({"pooled": pooled}))


def test_for_look(looks):
    write_look(looks, "reely", cp.pool([M1, M2]))
    pb = cp.for_look("reely")
    assert pb["source"] == "look" and "reely" in pb["about"] and pb["reels"] == 2
    assert cp.for_look("nothing") is None and cp.for_look(None) is None
    write_look(looks, "empty", {})
    assert cp.for_look("empty") is None


def test_numbers_need_enough_moves_and_clamp():
    pb = {"moves": {"crash_zoom": {"n": 3, "zoom": 0.3, "dur_s": 0.25},
                    "whip_pan": {"n": 1, "dur_s": 0.3},                     # one whip: too few
                    "handheld": {"n": 2, "px": 20.0, "hz": 1.0},            # 28 px -> 14; 2 hz -> 2
                    "push_in": {"n": 5, "zoom": 0.9}}}                       # clamped to 0.2
    got = cp.numbers(pb)
    assert got == {"motion_crash_amount": 0.3, "motion_crash_dur": 0.25, "motion_shake_px": 14.0,
                   "motion_shake_hz": 2.0, "motion_push_amount": 0.2}
    assert cp.numbers({"moves": {"handheld": {"n": 4, "px": 3.0, "hz": 3.0}}}) == {
        "motion_shake_px": 4.2, "motion_shake_hz": 6.0}
    assert cp.numbers({"moves": {"crash_zoom": {"n": 3, "zoom": 0.01}}})["motion_crash_amount"] == 0.15
    assert cp.numbers(None) == {} and cp.numbers({}) == {}


def test_apply(looks):
    write_look(looks, "reely", cp.pool([M1, M2]))
    cfg = {"fps": 30}
    out = cp.apply(cfg, "reely")
    assert out["camera_playbook_look"] == "reely" and out["motion_crash_amount"] == 0.3 and cfg == {"fps": 30}
    again = cp.apply(out, "reely")
    assert again is out                                           # a second apply changes nothing
    assert cp.apply(cfg, "nolook") is cfg and cp.apply(cfg, None) is cfg
    (looks / "plain").mkdir()
    assert cp.apply(cfg, "plain") is cfg and "camera_playbook_look" not in cfg


# ---------------------------------------------------------------- the planner's text


def full_pb(about="story reels made as animation"):
    pb = cp.pool([M1, M2])
    return {**pb, "source": "study", "about": about}


def test_prompt_text_nothing():
    assert cp.prompt_text(None, None).startswith("Nothing is measured yet")


def test_prompt_text_names_moves_in_storyboard_words():
    pb = cp.pool([M1, M2])
    pb["moves"]["orbit"] = {"n": 2, "reels": 1, "per_10s": 0.5, "shot_share": 0.0, "slide": 0.08, "dur_s": 1.5}
    t = cp.prompt_text({**pb, "about": "the x look"}, None)
    for word in ("crash_zoom", "whip_pan", "camera.shake", "orbit_left", "push_in"):
        assert word in t
    assert "Measured from 2 reels" in t and "a new shot every 10.0 s" in t
    assert "30% of zoom" in t                                    # the crash zoom's size
    assert "50% of them join two shots" in t


def test_prompt_text_look_block_wins_and_comes_first():
    t = cp.prompt_text({**cp.pool([M1]), "about": "the x look's own reference reels"},
                       {**cp.pool([M2]), "about": "story reels made as animation"})
    a, b = t.index("This look's own reference reels"), t.index("The reel study's best story reels made as animation")
    assert a < b


def test_prompt_text_moment_thresholds():
    pb = {**cp.pool([M1, M2]), "about": "x"}
    t = cp.prompt_text(pb, None)
    assert "the hook (the first 2.5 s) (2 in these reels)" in t            # hook is kept from 1
    assert "a turn ([TURN]) (4 in these reels)" in t
    pb["moments"]["reveal"] = {"n": cp.MIN_MOMENTS - 1, "moves": {"crash_zoom": 1.0}}
    pb["moments"]["cta"] = {"n": 1, "moves": {"cut": 1.0}}
    pb["moments"]["emphasis"] = {"n": cp.MIN_MOMENTS, "moves": {"crash_zoom": 0.05}}        # under MIN_SHARE
    pb["moments"]["hit"] = {"n": cp.MIN_MOMENTS, "moves": {"crash_zoom": 0.6}}
    t = cp.prompt_text(pb, None)
    assert "[REVEAL]" not in t and "([CTA])" in t
    assert "a stressed word" not in t and "a sound hit or scare" in t


def test_prompt_text_shake_value_line():
    pb = {**cp.pool([M1]), "about": "x"}
    # 4 px measured -> 5.6 px of jitter; against a kit shake of 7 px that is 0.8
    assert "about 6 px of jitter at 6 moves a second" in cp.prompt_text(pb, None, 7.0)
    assert "as `shake` that is about 0.8" in cp.prompt_text(pb, None, 7.0)
    assert "as `shake` that is about 0.4" in cp.prompt_text(pb, None, 14.0)
    assert "as `shake` that is about 1.0" in cp.prompt_text(pb, None, 3.0)      # capped at 1


def test_prompt_text_held_shots_line():
    all_push = reel(10.0, shots=[{"t0": 0, "t1": 10, "move": "push_in"}],
                    moves=[{"move": "push_in", "t0": 0, "dur": 10, "zoom": 0.1, "shot": 0}])
    assert "held shots" not in cp.prompt_text({**cp.pool([all_push]), "about": "x"}, None)    # every shot pushes
    t = cp.prompt_text({**cp.pool([M1]), "about": "x"}, None)          # half the shots are held
    assert "held shots (no camera move of their own): 50% of shots" in t


# ---------------------------------------------------------------- for a story


def test_for_story(tmp_path, monkeypatch, looks):
    runs = make_study(tmp_path / "runs", {f"r{i}": ("story", "animation", i, M1) for i in range(3)})
    monkeypatch.setattr(styles, "LIB_LOOKS", looks)
    # for_kind's default argument was bound at import time: call it through a thin patch with the tmp runs
    real = cp.for_kind
    monkeypatch.setattr(cp, "for_kind", lambda kind, runs_=runs, n=cp.PICK: real(kind, runs_, n))
    write_look(looks, "reely", cp.pool([M2]))
    cfg = {"reel_kind": {"production": "animation", "format": "story"}, "camera_playbook_look": "reely"}
    t = cp.for_story(cfg)
    assert "This look's own reference reels" in t and "story reels made as animation" in t
    assert t.index("This look's own") < t.index("The reel study's best")
    assert cp.for_story({}).startswith("Nothing is measured yet")
    only_look = cp.for_story({"camera_playbook_look": "reely"})
    assert "This look's own" in only_look and "The reel study's best" not in only_look


# ---------------------------------------------------------------- the storyboard prompt


def test_series_prompt_has_camera_playbook(job, ctx, looks, monkeypatch):      # noqa: F811
    write_look(looks, "reely", cp.pool([M1, M2]))
    cfg = {"camera_playbook_look": "reely"}
    v = s5.series_prompt_vars(job.read_json("select.json"), job.read_json("bible.json"), job.read_json("part.json"),
                              lines_json(), ctx, cfg)
    assert "camera_playbook" in v and "crash_zoom" in v["camera_playbook"]
    text = LLM.render_prompt(None, "s5_plan_script", v)           # raises on an unfilled variable
    assert "How winning reels move the camera" in text and "{{" not in text
    plain = s5.series_prompt_vars({}, job.read_json("bible.json"), job.read_json("part.json"), lines_json(), ctx)
    assert plain["camera_playbook"].startswith("Nothing is measured yet")
    LLM.render_prompt(None, "s5_plan_script", plain)
