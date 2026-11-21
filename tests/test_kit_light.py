import copy
import json

from reelgen import composer
from reelgen.config import load_config
from reelgen.job import Job

from tests.test_composer import PLAN2, _reel, creative2, v2_bible


def _assemble(tmp_path, plan):
    out = tmp_path / "composition"
    job = Job.load("lucknow-p1")
    composer.assemble(job, load_config(), plan, v2_bible(job), creative2(plan), out)
    return (out / "index.html").read_text()


def _aimed_plan(darken=False):
    plan = copy.deepcopy(PLAN2)
    for s in plan["shots"]:
        for p in s.get("props") or []:
            if p.get("id") == "phone":
                p["aim"] = "hero"
    if darken:
        plan["shots"][2]["fx"] = ["darken"]
    return plan


def test_lib_props_carries_aim():
    plan = _aimed_plan()
    job = Job.load("lucknow-p1")
    lp = composer.lib_props(plan["shots"][:1], v2_bible(job))
    assert [p["aim"] for p in lp if p["id"] == "phone"] == ["hero"]
    assert all(p["aim"] is None for p in lp if p["id"] != "phone")


def test_reel_props_get_aim_end_beam(tmp_path):
    html = _assemble(tmp_path, _aimed_plan())
    props = _reel(html)["props"]
    ph = [pp for host in props.values() for pp in host.values() if pp["id"] == "phone"][0]
    assert ph["aim"] == "hero" and ph["beam"] is True and ph["end"] > ph["start"]
    cow = [pp for host in props.values() for pp in host.values() if pp["id"] == "cow"][0]
    assert cow["aim"] is None


def test_fx_layer_for_aimed_beam_and_darken(tmp_path):
    html = _assemble(tmp_path, _aimed_plan())
    assert '<div class="fx">' in html
    plan = copy.deepcopy(PLAN2)
    for s in plan["shots"]:
        s["props"] = [p for p in s.get("props") or [] if p.get("held_by") is None]
    plan["shots"][3]["fx"] = ["darken"]
    (tmp_path / "d").mkdir()
    html2 = _assemble(tmp_path / "d", plan)
    assert '<div class="fx">' in html2


def test_caption_scrim_css():
    assert ".slot .cap::before" in composer.CSS
    assert "radial-gradient(closest-side, rgba(10,6,4,0.64)" in composer._caption_css(composer.CSS, {})
    assert "isolation:isolate" in composer.CSS
