"""Fidgets in the kit (decision 0042): a drawn character's weight shift is a small, slow lean round its feet with the
fidget's own times; glances are small eye looks; a rig's fidget poses are left to its pose track. And the composer's
fidgets stay small, clear of the main subject's beats, holds and faces, through a real composed page."""
from __future__ import annotations

import json
import re

import pytest

from reelgen import acting, composer, fidgets
from reelgen import kitsettings as ks
from reelgen import rig as rigmod
from reelgen import scriptgen
from tests.test_composer import _hero_info, _mini_reel, _tw, run_kit


def _shift(side, t=1.0, dur=1.6, size="small", cfg_in=0.4, cfg_out=0.5):
    return {"do": "shift_weight", "t": t, "dur": dur, "speed": "normal", "size": size, "fidget": True, "side": side,
            "in": cfg_in, "out": cfg_out}


def test_a_drawn_weight_shift_is_a_small_slow_lean_round_the_feet():
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero", "acting": [_shift("r"), _shift("l", t=4.0)]}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info()}}))
    rot = [c for c in _tw(calls, "s1-hero", "fromTo") if "rotation" in c["to"]]
    out_r = next(c for c in rot if c["t"] == 1.0)
    deg = ks.FIDGET_KIT_DEFAULTS["fidget_shift_deg"] * ks.ACTING_DEFAULTS["acting_size_small"]
    assert out_r["to"]["rotation"] == pytest.approx(deg, abs=1e-3)              # small: well under a lean_in
    assert out_r["to"]["duration"] == pytest.approx(0.4) and out_r["to"]["ease"] == "sine.inOut"
    assert out_r["to"]["transformOrigin"] == "300px 880px"                       # round the feet
    back_r = next(c for c in rot if c["t"] == pytest.approx(1.0 + 0.4 + 1.6))
    assert back_r["to"]["rotation"] == 0 and back_r["to"]["duration"] == pytest.approx(0.5)
    out_l = next(c for c in rot if c["t"] == 4.0)
    assert out_l["to"]["rotation"] == pytest.approx(-deg, abs=1e-3)               # the other side
    # no accent, no wind-up: nothing goes past the lean
    assert max(abs(c["to"]["rotation"]) for c in rot) == pytest.approx(deg, abs=1e-3)


def test_a_glance_fidget_is_a_small_eye_look():
    shot = {"id": "s1", "start": 0.0, "end": 4.0, "characters": [{"id": "hero", "acting": [
        {"do": "look_left", "t": 1.0, "dur": 0.7, "speed": "normal", "size": "small", "fidget": True}]}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info()}}))
    eyes = [c for c in _tw(calls, "s1-hero-eyes", "fromTo") if c["t"] == 1.0 and "x" in c["to"]]
    assert eyes and abs(eyes[0]["to"]["x"]) == pytest.approx(7 * ks.ACTING_DEFAULTS["acting_size_small"], abs=1e-3)


def test_rig_fidget_poses_are_left_to_the_rig():
    shot = {"id": "s1", "start": 0.0, "end": 4.0, "characters": [{"id": "hero", "acting": [
        {"do": "fidget_hair_r", "t": 1.0, "dur": 0.8, "speed": "normal", "size": "small", "fidget": True}]}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}})
    reel["gestures"] = rigmod.gesture_names() + rigmod.fidget_names()
    calls = run_kit(reel)
    assert not [c for c in calls if c.get("t") == 1.0 and (c.get("id") or "").startswith("s1-hero")]


# ------------------------------------------------------------------------------------------------ through the composer
def _reel_of(html: str) -> dict:
    return json.loads(re.search(r"window\.REEL = (\{.*?\});</script>", html, re.S).group(1).replace("<\\/", "</"))


def test_composed_fidgets_stay_small_and_clear_of_beats_holds_and_faces(tmp_path, monkeypatch):
    """A real page built like a reel (the animation test's builder) from a library character: a long idle stretch gets
    fidgets; none lands on the main subject's beat, a hold, or a held expression; all are small; competing actions and
    face-cover problems are the same as without them."""
    from tests.test_smears import _bible
    from reelgen import character_demo as cd
    from reelgen.config import load_config
    monkeypatch.setattr(scriptgen, "rule_on", lambda st, rid: rid == "animation.fidgets")
    bp = _bible(tmp_path / "story", "mohit")
    bchar = json.loads(bp.read_text())["characters"][0]
    segs = [{"label": "idle", "dur": 9.0}, {"label": "scared", "dur": 2.0, "acting": [("eyes_wide", 0.2, 1.5)],
                                            "choice": {"size": "big"}},
            {"label": "held", "dur": 3.0, "acting": [("brows_raise", 0.2, 0.4), ("hold", 0.8, 2.0)]},
            {"label": "idle again", "dur": 8.0}]
    plan, talk = cd.build_plan(bchar, False, "fidget-test", segs=segs)
    plan["beats"] = [{"beat": "reveal", "start": 21.0, "end": 23.0, "text": "the reveal"}]
    plan["shots"][0]["subject"] = bchar["id"]
    job, project = cd.page(bp, bchar["id"], load_config(), plan, talk, job_id="pytest-fidgets-kit")
    try:
        reel = _reel_of((project / "index.html").read_text())
    finally:
        import shutil
        shutil.rmtree(job.dir, ignore_errors=True)
    c = reel["plan"]["shots"][0]["characters"][0]
    fid = [a for a in c["acting"] if a.get("fidget")]
    assert len(fid) >= 2                                  # one or more in each long idle stretch
    assert all(a["size"] == "small" for a in fid)
    assert {a["do"] for a in fid} <= {"look_left", "look_right", "shift_weight"}        # a drawn character's subset
    mg = fidgets.FIDGET_DEFAULTS["fidget_margin"]
    for a in fid:
        t0 = a["t"]
        t1 = t0 + a.get("in", 0.25) + a["dur"] + a.get("out", 0.35)
        assert not (t0 < 23.0 + mg and 21.0 - mg < t1), a                               # the subject's beat
        assert not (t0 < 13.8 + mg and 11.8 - mg < t1), a                               # the hold
        assert not (t0 < 11.0 and 9.0 < t1), a                                          # the held expression
    plain = [{**s, "characters": [{**x, "acting": [a for a in x["acting"] if not a.get("fidget")]}
                                  for x in s["characters"]]} for s in reel["plan"]["shots"]]
    assert acting.competing_actions(reel["plan"]["shots"]) == acting.competing_actions(plain)
    assert acting.face_cover_problems(reel["plan"]["shots"]) == acting.face_cover_problems(plain)


def test_no_fidgets_while_the_rule_is_not_published(tmp_path, monkeypatch):
    from tests.test_smears import _bible
    from reelgen import character_demo as cd
    from reelgen.config import load_config
    monkeypatch.setattr(scriptgen, "rule_on", lambda st, rid: False)
    bp = _bible(tmp_path / "story", "mohit")
    bchar = json.loads(bp.read_text())["characters"][0]
    plan, talk = cd.build_plan(bchar, False, "fidget-test", segs=[{"label": "idle", "dur": 9.0}])
    job, project = cd.page(bp, bchar["id"], load_config(), plan, talk, job_id="pytest-fidgets-kit-off")
    try:
        reel = _reel_of((project / "index.html").read_text())
    finally:
        import shutil
        shutil.rmtree(job.dir, ignore_errors=True)
    assert not [a for s in reel["plan"]["shots"] for x in s["characters"] for a in x.get("acting") or [] if a.get("fidget")]
