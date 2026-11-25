import copy
import shutil
import types
from pathlib import Path

import numpy as np
import pytest

from reelgen import preview
from reelgen.job import WORK, Job, StageError
from reelgen.pipeline import STAGE_MODULES
from reelgen.stages import s7_qa

BIBLE = {"story": {"title": "t"}, "style": {},
         "characters": [{"id": "a", "name": "A", "rig": {"head_bbox": [200, 120, 200, 200], "bbox": [185, 102, 230, 789]}},
                        {"id": "b", "name": "B", "rig": {}}],
         "settings": [{"id": "room", "name": "Room"}, {"id": "yard", "name": "Yard"}]}


def mkshot(i, a, b, setting="room", framing="medium", cam=None, chars=None):
    return {"id": f"s{i}", "start": a, "end": b, "setting": setting, "framing": framing,
            "camera": cam or {"type": "static", "from": 1.0, "to": 1.0, "focus_x": 0.5, "focus_y": 0.5},
            "characters": chars if chars is not None else
            [{"id": "a", "x": 0.5, "y": 0.5, "scale": 1.0, "facing": "right", "acting": [], "speaking": []}],
            "props": [], "fx": [], "transition_out": "cut", "beat": "b"}


def mkplan():
    return {"fps": 30, "duration": 8.0, "captions": [{"id": "c0", "text": "hello", "start": 0.5, "end": 1.5}],
            "shots": [mkshot(1, 0, 2, framing="wide"), mkshot(2, 2, 4), mkshot(3, 4, 6, setting="yard"),
                      mkshot(4, 6, 8, framing="close_up")]}


def fix(action, **kw):
    base = dict(action=action, character=None, x=None, y=None, scale=None, camera_from=None, camera_to=None,
                focus_x=None, focus_y=None, instructions="")
    return {**base, **kw}


def issue(shot="s2", sev="major", action="none", frame=3, **kw):
    return {"frame": frame, "shot": shot, "severity": sev, "category": "clipped", "problem": "p",
            "fix": fix(action, **kw)}


# ---------------------------------------------------------------- math
def test_ease_and_camera_interpolation():
    assert s7_qa.ease_power2_inout(0) == 0 and s7_qa.ease_power2_inout(1) == 1
    assert s7_qa.ease_power2_inout(0.5) == pytest.approx(0.5)
    assert s7_qa.ease_power2_inout(0.25) == pytest.approx(0.125)
    cam = {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": 0.25, "focus_y": 0.4}
    assert s7_qa.camera_state(cam, 4, 0)["scale"] == pytest.approx(1.0)
    st = s7_qa.camera_state(cam, 4, 2)
    assert st["scale"] == pytest.approx(1.1) and st["ox"] == 270 and st["oy"] == pytest.approx(768)
    assert s7_qa.camera_state(cam, 4, 4)["scale"] == pytest.approx(1.2)
    pull = {"type": "pull_out", "from": 1.0, "to": 1.2}
    assert s7_qa.camera_state(pull, 4, 0)["scale"] == pytest.approx(1.2)
    assert s7_qa.camera_state({"type": "static", "from": 1.0, "to": 1.0}, 4, 4)["scale"] == pytest.approx(1.01)


def test_box_math_and_head_pushed_into_captions():
    ch = {"id": "a", "x": 0.5, "y": 0.5, "scale": 1.0, "facing": "right"}
    st1 = {"scale": 1.0, "tx": 0, "ty": 0, "ox": 540, "oy": 960}
    bx = s7_qa.char_boxes(ch, BIBLE["characters"][0], [200, 120, 200, 200], st1)
    # feet at 960, top-left of the 600x900 box at (240, 80)
    assert bx["head"] == pytest.approx([440, 200, 640, 400])
    assert bx["body"] == pytest.approx([425, 182, 655, 971])
    assert s7_qa.head_flags(bx["head"]) == []
    flipped = s7_qa.char_boxes({**ch, "facing": "left", "x": 0.3}, None, [100, 120, 150, 200], st1)
    assert flipped["head"][0] == pytest.approx(0.3 * 1080 - 300 + (600 - 100 - 150))
    # a push-in about a high focus point drags a lowish head into the caption band
    ch2 = {"id": "a", "x": 0.5, "y": 0.8, "scale": 1.0, "facing": "right"}
    cam = {"type": "push_in", "from": 1.0, "to": 1.3, "focus_x": 0.5, "focus_y": 0.2}
    early = s7_qa.camera_state(cam, 4, 0)
    late = s7_qa.camera_state(cam, 4, 4)
    h0 = s7_qa.char_boxes(ch2, BIBLE["characters"][0], [200, 120, 200, 200], early)["head"]
    h1 = s7_qa.char_boxes(ch2, BIBLE["characters"][0], [200, 120, 200, 200], late)["head"]
    assert "head_in_captions" not in s7_qa.head_flags(h0)
    assert "head_in_captions" in s7_qa.head_flags(h1)
    assert s7_qa.head_flags([-5, 300, 100, 500]) == ["head_clipped"]
    assert "head_in_top_ui" in s7_qa.head_flags([100, 100, 200, 300])


def test_black_frame_detection():
    flat = np.zeros(100)
    assert s7_qa.luma_flags(float(flat.mean()), float(flat.std())) == ["black_frame"]
    grey = np.full(100, 0.5)
    assert s7_qa.luma_flags(float(grey.mean()), float(grey.std())) == ["black_frame"]  # flat: std < 0.01
    img = np.random.default_rng(0).uniform(0.1, 0.6, 1000)
    assert s7_qa.luma_flags(float(img.mean()), float(img.std())) == []


def test_compute_auto_flags():
    plan = mkplan()
    plan["shots"][1]["characters"][0]["y"] = 0.9  # head near the caption band
    times = [0.0, 1.0, 3.0, 5.0, 7.0, 7.9]
    lumas = [(0.3, 0.1)] * 6
    bands = [0.1, 0.1, 0.5, 0.1, 0.1, 0.1]
    auto = s7_qa.compute_auto(plan, BIBLE, {}, times, lumas, bands)
    names = {(f["frame"], f["flag"]) for f in auto["flags"]}
    assert (3, "bright_caption_background") in names
    assert (3, "head_in_captions") in names
    assert not any(f["frame"] == 1 for f in auto["flags"])
    assert "Image 3" in s7_qa.auto_lines(auto["flags"]) and s7_qa.auto_lines([]) == "none"


def _m(head, body=(300, 300, 300, 900), opacity=1.0):
    return {"head": list(head), "body": list(body), "opacity": opacity}


def test_compute_auto_uses_measured_boxes():
    plan = mkplan()
    # the plan says s2's head is fine; the real page has it at the very top edge (the lucknow-p1 s5 bug)
    times = [0.0, 1.0, 3.0, 5.0, 7.0, 7.9]
    measured = [{"t": t, "shot": s7_qa.shot_at(plan, t)["id"], "chars": {"a": _m((400, 38, 200, 132))}}
                for t in times]
    auto = s7_qa.compute_auto(plan, BIBLE, {}, times, [(0.3, 0.1)] * 6, [0.1] * 6, measured)
    f3 = {f["flag"] for f in auto["flags"] if f["frame"] == 3}
    assert "head_in_top_ui" in f3 and "head_clipped" not in f3
    assert auto["frames"][2]["characters"][0]["source"] == "measured"
    assert auto["frames"][2]["characters"][0]["head"] == [400, 38, 600, 170]
    # clipped and in-captions
    measured[2]["chars"]["a"] = _m((-20, 500, 200, 132))
    measured[3]["chars"]["a"] = _m((400, 1000, 200, 132))
    flags = {(f["frame"], f["flag"]) for f in s7_qa.compute_auto(
        plan, BIBLE, {}, times, [(0.3, 0.1)] * 6, [0.1] * 6, measured)["flags"]}
    assert (3, "head_clipped") in flags and (4, "head_in_captions") in flags


def test_compute_auto_actor_invisible_only_at_shot_midpoint():
    plan = mkplan()
    times = s7_qa.frame_times(plan, 30)  # 0, 1, 3, 5, 7, 7.967
    measured = [{"t": t, "shot": "x", "chars": {"a": _m((400, 400, 200, 200), opacity=0.05)}} for t in times]
    flags = s7_qa.compute_auto(plan, BIBLE, {}, times, [(0.3, 0.1)] * 6, [0.1] * 6, measured)["flags"]
    inv = [f["frame"] for f in flags if f["flag"] == "actor_invisible"]
    assert inv == [2, 3, 4, 5]  # frames 1 and 6 (first/last) are not shot midpoints


def test_compute_auto_falls_back_to_plan_without_measurement():
    plan = mkplan()
    auto = s7_qa.compute_auto(plan, BIBLE, {}, [0.0, 1.0, 3.0, 5.0, 7.0, 7.9], [(0.3, 0.1)] * 6, [0.1] * 6,
                              [{"t": 0, "shot": "s1", "chars": {"a": None}}] * 6)
    assert auto["frames"][0]["characters"][0]["source"] == "plan"


def test_measured_lines_text():
    plan = mkplan()
    plan["shots"][1]["characters"][0]["scale"] = 1.3
    times = [0.0, 1.0, 3.0]
    measured = [{"chars": {"a": _m((400, 100, 200, 100))}}, {"chars": {"a": _m((400, 100, 200, 100))}},
                {"chars": {"a": _m((400, 38, 200, 132), body=(402, 38, 288, 1422), opacity=0.5)}}]
    txt = s7_qa.measured_lines(plan, BIBLE, {}, times, measured)
    line = txt.splitlines()[2]
    assert line.startswith("Image 3 (t=3.00 s, s2): a head y 38-170 px, body x 402-690, y 38-1460; "
                           "allowed y for a move at scale 1.30: ")
    assert line.endswith("opacity 0.50")
    lo, hi = s7_qa.allowed_y(BIBLE["characters"][0], None, 1.3)
    # head_bbox [200,120,200,200]: up_top (880-120)*1.3=988, up_bot (880-320)*1.3=728
    assert lo == pytest.approx((260 + 988) / 1920) and hi == pytest.approx((950 + 728) / 1920)
    assert f"{lo:.2f}-{hi:.2f}" in line
    assert "not available" in s7_qa.measured_lines(plan, BIBLE, {}, times, None)
    assert "could not be measured" in s7_qa.measured_lines(plan, BIBLE, {}, [0.0], [{"chars": {"a": None}}])


def test_measure_composition_parses_stubbed_chrome(monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("<html><body><div id=root></div></body></html>")
    seen = {}

    def fake_chrome(cfg, page, timeout=60, extra=None, budget=3000):
        html = page.read_text()
        seen.update(page=page, extra=extra, html=html)
        payload = ('{"view":[1080,1920],"samples":[{"t":1.0,"shot":"s1","chars":{"a":'
                   '{"head":[1,2,3,4],"body":[5,6,7,8],"opacity":1},"b":null}}]}')
        return f'<html><body><pre id="reelgen-measure-out" style="x">{payload.replace(chr(34), "&quot;")}</pre></body></html>'

    monkeypatch.setattr(preview, "_run_chrome", fake_chrome)
    out = preview.measure_composition({}, tmp_path, [(1.0, "s1", ["a", "b"])])
    assert out == [{"t": 1.0, "shot": "s1", "chars": {"a": {"head": [1, 2, 3, 4], "body": [5, 6, 7, 8], "opacity": 1},
                                                      "b": None}}]
    assert "--window-size=1080,1920" in seen["extra"] and "--force-device-scale-factor=1" in seen["extra"]
    assert '[[1.0, "s1", ["a", "b"]]]' in seen["html"] and seen["html"].index("measure-out") < seen["html"].index("</body>")
    assert not seen["page"].exists()  # temp page deleted

    monkeypatch.setattr(preview, "_run_chrome", lambda *a, **k: '<pre id="reelgen-measure-out"></pre>')
    with pytest.raises(StageError):
        preview.measure_composition({}, tmp_path, [(1.0, "s1", ["a"])])


@pytest.mark.render
def test_measure_composition_real_project(tmp_path):
    import json
    from reelgen import composer
    from reelgen.config import ROOT, load_config
    cfg = load_config()
    job = Job.load("lucknow-p1")
    plan = json.loads((ROOT / "tests/fixtures/plan_sample.json").read_text())
    creative = json.loads((ROOT / "tests/fixtures/creative_sample.json").read_text())
    proj = composer.assemble(job, cfg, plan, job.read_json("bible.json"), creative, tmp_path / "proj")
    shot = plan["shots"][0]
    t = round((shot["start"] + shot["end"]) / 2, 3)
    cid = shot["characters"][0]["id"]
    out = preview.measure_composition(cfg, proj, [(t, shot["id"], [cid, "nobody"])])
    assert not (proj / "_measure_page.html").exists()
    m = out[0]["chars"][cid]
    x, y, w, h = m["head"]
    assert 50 < w < 700 and 50 < h < 700 and 0 <= x and x + w <= 1080
    assert m["body"][3] > h and m["opacity"] > 0.5
    assert out[0]["chars"]["nobody"] is None


def test_pass_rule():
    assert s7_qa.passes([], [])
    assert s7_qa.passes([issue(sev="minor")], [])
    assert not s7_qa.passes([issue(sev="major")], [])
    assert not s7_qa.passes([], [{"flag": "black_frame"}])


# ---------------------------------------------------------------- fixes
def _validate(plan):
    # stand-in for validate_plan: a head must stay above y = 0.9 and scale within 0.4-3
    errs = []
    for s in plan["shots"]:
        for c in s["characters"]:
            if c["y"] > 0.9:
                errs.append(f"{s['id']}: {c['id']} y={c['y']} too low")
            if c["scale"] > 3:
                errs.append(f"{s['id']}: {c['id']} scale too big")
    if errs:
        raise ValueError("\n".join(errs))


def test_apply_plan_fixes():
    plan = mkplan()
    issues = [
        issue("s2", "major", "move_character", character="a", x=0.4, y=0.6, scale=1.2),
        issue("s3", "major", "move_character", character="a", y=0.95),        # invalid -> skipped
        issue("s4", "minor", "adjust_camera", camera_from=1.0, camera_to=1.15, focus_y=0.3),
        issue("s9", "major", "move_character", character="a", x=0.1),         # unknown shot
        issue("s1", "major", "move_character", character="zz", x=0.1),        # unknown character
        issue("s1", "major", "redo_shot"),
    ]
    new, applied, skipped = s7_qa.apply_plan_fixes(plan, issues, _validate)
    c = new["shots"][1]["characters"][0]
    assert (c["x"], c["y"], c["scale"]) == (0.4, 0.6, 1.2)
    assert new["shots"][2]["characters"][0]["y"] == 0.5  # untouched
    cam = new["shots"][3]["camera"]
    assert (cam["from"], cam["to"], cam["focus_y"], cam["focus_x"]) == (1.0, 1.15, 0.3, 0.5)
    assert len(applied) == 2 and len(skipped) == 3
    assert "too low" in skipped[0]["reason"] and "unknown shot" in skipped[1]["reason"]
    assert plan == mkplan()  # input not mutated


def test_group_redos_per_part():
    plan = mkplan()
    issues = [issue("s1", "major", "redo_shot", instructions="drop the prop"),
              issue("s1", "major", "redo_shot", instructions="and the beam"),
              issue("s3", "major", "redo_setting", instructions="darker"),
              issue("s2", "major", "redo_setting", instructions="darker too"),
              issue("s4", "minor", "redo_shot"), issue("s4", "major", "move_character", character="a", x=.5)]
    g = s7_qa.group_redos(plan, issues)
    assert set(g) == {"shot s1", "setting yard", "setting room"}
    assert len(g["shot s1"]) == 2 and "drop the prop" in g["shot s1"][0]


# ---------------------------------------------------------------- run
CFG = {"model_default": "m", "model_compose": "mc", "model_qa": "mq", "qa_max_rounds": 3, "fps": 30,
       "qa_render_rounds": True}


@pytest.fixture
def env(monkeypatch, tmp_path):
    d = WORK / "pytest-qa"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    job = Job(id="pytest-qa")
    job.write_json("plan.json", mkplan())
    job.write_json("bible.json", BIBLE)
    job.write_json("envelope.json", {"duration": 8.0})
    job.write_json("words.json", {"words": [{"w": "hi", "start": 0.5, "end": 1.0}]})
    job.write_json("creative_r0.json", {"settings": [{"id": "room", "css": "", "html": ""}], "shots": [], "css": ""})
    s = types.SimpleNamespace(reviews=[], asks=[], assembled=[], videos=[], validate_ok=True, check=[], samples=[],
                            measure_error=False, timeouts=[])

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            s.asks.append((name, variables, kw))
            assert name == "s7_qa"
            return s.reviews.pop(0)(len(s.asks)) if s.reviews else {"pass": True, "summary": "", "issues": []}

    def assemble(job_, cfg, plan, bible, creative, out):
        out.mkdir(parents=True, exist_ok=True)
        (out / "index.html").write_text("<html><head></head></html>")
        s.assembled.append(copy.deepcopy(plan))
        return out

    def snapshot(cfg, project, times, out, timeout=None):
        s.timeouts.append(("snapshot", timeout))
        out.mkdir(parents=True, exist_ok=True)
        ps = []
        for i, _ in enumerate(times):
            p = out / f"f{i}.png"
            p.write_bytes(b"x")
            ps.append(p)
        return ps

    def check(cfg, project, timeout=None):
        s.timeouts.append(("check", timeout))
        return s.check.pop(0) if s.check else {}

    def rnd(cfg, project, out, quality=None, timeout=None):
        s.timeouts.append(("render", timeout))
        s.videos.append((out.name, quality))
        return {}

    monkeypatch.setattr(s7_qa, "LLM", FakeLLM)
    monkeypatch.setattr(s7_qa, "assemble", assemble)
    monkeypatch.setattr(s7_qa, "OUT", tmp_path)

    def measure(cfg, project, samples):
        s.samples.append(samples)
        if s.measure_error:
            raise StageError("no chrome")
        return [{"t": t, "shot": sid, "chars": {c: _m((400, 400, 200, 200)) for c in cids}}
                for t, sid, cids in samples]

    monkeypatch.setattr(s7_qa.preview, "measure_composition", measure)
    monkeypatch.setattr(s7_qa, "build_ctx", lambda *a: {"heads": {}})
    monkeypatch.setattr(s7_qa, "validate_plan", lambda p, ctx: _validate(p))
    monkeypatch.setattr(s7_qa.render, "snapshot", snapshot)
    monkeypatch.setattr(s7_qa.render, "check", check)
    monkeypatch.setattr(s7_qa.render, "render", rnd)
    monkeypatch.setattr(s7_qa, "downscale_and_sheet",
                        lambda frames, rd: ([f for f in frames], rd / "sheet.png"))
    monkeypatch.setattr(s7_qa, "frame_luma", lambda p: (0.3, 0.1))
    monkeypatch.setattr(s7_qa, "band_luma", lambda p: 0.1)
    yield job, s
    shutil.rmtree(d, ignore_errors=True)


def move(call, x):
    return {"pass": False, "summary": "", "issues": [issue("s2", "major", "move_character", character="a", x=x)]}


def test_run_passes_round_zero(env):
    job, s = env
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is True and len(qa["rounds"]) == 1 and qa["remaining"] == []
    assert job.read_json("plan.json") == mkplan()
    assert (job.path("qa/plan_before_qa.json")).exists()
    kw = s.asks[0][2]
    assert kw["model"] == "mq" and len(kw["images"]) == 6 and kw["schema"] is s7_qa.QA_SCHEMA
    assert s.videos == [("pytest-qa_qa0.mp4", "draft")]
    assert qa["rounds"][0]["video"].endswith("pytest-qa_qa0.mp4")


def test_run_fix_then_clean(env):
    job, s = env
    s.reviews = [lambda n: move(n, 0.3)]
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is True and len(qa["rounds"]) == 2
    assert qa["rounds"][0]["applied"][0]["changed"] == {"x": 0.3}
    assert job.read_json("plan.json")["shots"][1]["characters"][0]["x"] == 0.3
    assert job.read_json("qa/plan_before_qa.json") == mkplan()
    assert s.assembled[1]["shots"][1]["characters"][0]["x"] == 0.3
    assert len(s.videos) == 2


def test_run_never_clean_stops_at_max(env):
    job, s = env
    s.reviews = [lambda n, i=i: move(n, 0.2 + 0.1 * i) for i in range(10)]
    s7_qa.run(job, CFG)  # must not raise
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is False and len(qa["rounds"]) == 4
    assert len(qa["remaining"]) == 1 and qa["remaining"][0]["shot"] == "s2"
    assert len(s.asks) == 5  # four rounds + one review of the best mix (round 0 wins every tie)
    assert qa["best"] == {"s1": 0, "s2": 0, "s3": 0, "s4": 0}
    assert job.read_json("plan.json") == mkplan()


def test_run_reverts_when_fix_breaks_check(env):
    job, s = env
    s.reviews = [lambda n: move(n, 0.3)]
    s.check = [{}, {"lint": {"findings": [{"code": "boom", "severity": "error", "message": "bad"}]}}]
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is False and qa["rounds"][1]["reverted"] is True
    assert job.read_json("plan.json") == mkplan()
    assert len(qa["remaining"]) == 1


def test_run_stops_when_nothing_applicable(env):
    job, s = env
    s.reviews = [lambda n: {"pass": False, "summary": "", "issues": [issue("s2", "major", "none")]}]
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is False and len(qa["rounds"]) == 1 and qa["rounds"][0]["skipped"]


def test_pipeline_registers_qa_between_compose_and_render():
    from reelgen.job import STAGES
    keys = list(STAGE_MODULES)
    assert keys.index("compose") < keys.index("qa") < keys.index("render")
    assert STAGES.index("qa") == keys.index("qa")
    assert s7_qa.NAME == "qa" and s7_qa.OUTPUTS == ["qa/qa.json"]


# ---------------------------------------------------------------- measured data in the run
def test_run_passes_measured_text_and_flags(env):
    job, s = env
    s7_qa.run(job, CFG)
    assert s.samples[0][1] == (1.0, "s1", ["a"])
    v = s.asks[0][1]
    assert "Image 2 (t=1.00 s, s1): a head y 400-600 px" in v["measured"]
    assert job.read_json("qa/round_0/measured.json")["samples"][0]["chars"]["a"]["head"] == [400, 400, 200, 200]


def test_run_falls_back_when_measuring_fails(env):
    job, s = env
    s.measure_error = True
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["rounds"][0]["measure_error"] == "no chrome"
    assert "not available" in s.asks[0][1]["measured"]


# ---------------------------------------------------------------- fresh start
def _touch(path, ns):
    import os
    os.utime(path, ns=(ns, ns))


def test_fresh_start_restores_baseline_when_compose_is_older(env):
    job, s = env
    base = mkplan()
    edited = copy.deepcopy(base)
    edited["shots"][1]["characters"][0]["x"] = 0.9
    job.write_json("qa/plan_before_qa.json", base)
    job.write_json("plan.json", edited)
    job.write_json("compose.json", {})
    job.write_json("creative_qa1.json", {"settings": [], "shots": [{"id": "stale"}], "css": ""})
    _touch(job.path("compose.json"), 1_000_000_000_000_000_000)
    _touch(job.path("qa/plan_before_qa.json"), 1_100_000_000_000_000_000)
    _touch(job.path("creative_qa1.json"), 1_200_000_000_000_000_000)  # newest, yet must be ignored
    assert s7_qa.fresh_start(job) is True
    assert job.read_json("plan.json") == base
    s7_qa.run(job, CFG)
    assert s.assembled[0] == base
    assert job.read_json("qa/plan_before_qa.json") == base


def test_fresh_start_new_baseline_when_compose_reran(env):
    job, s = env
    base = mkplan()
    new = copy.deepcopy(base)
    new["shots"][0]["characters"][0]["x"] = 0.2
    job.write_json("qa/plan_before_qa.json", base)
    job.write_json("plan.json", new)
    job.write_json("compose.json", {})
    _touch(job.path("qa/plan_before_qa.json"), 1_000_000_000_000_000_000)
    _touch(job.path("compose.json"), 1_100_000_000_000_000_000)
    assert s7_qa.fresh_start(job) is False
    assert job.read_json("plan.json") == new
    assert job.read_json("qa/plan_before_qa.json") == new


def test_latest_creative_can_ignore_qa_files(env):
    job, s = env
    job.write_json("creative_r1.json", {"v": "r1"})
    job.write_json("creative_qa1.json", {"v": "qa1"})
    _touch(job.path("creative_r1.json"), 1_000_000_000_000_000_000)
    _touch(job.path("creative_r0.json"), 900_000_000_000_000_000)
    assert s7_qa.latest_creative(job)[1] == {"v": "qa1"}
    assert s7_qa.latest_creative(job, include_qa=False)[1] == {"v": "r1"}


# ---------------------------------------------------------------- keep the best version of each shot
def _snap(n, plan, creative, issues=(), flags=()):
    return s7_qa.snapshot_round(n, plan, creative, list(issues), list(flags))


def _cre(room_css="", n=0):
    return {"settings": [{"id": "room", "css": room_css, "html": ""}, {"id": "yard", "css": "", "html": ""}],
            "shots": [{"id": f"s{i}", "props": f"p{i}-{n}", "fg": "", "js": ""} for i in range(1, 5)],
            "css": f".a{n}{{color:red}}\n.shared{{x:1}}"}


def test_snapshot_counts_majors_minors_and_flags():
    sn = _snap(0, mkplan(), _cre(), [issue("s2", "major"), issue("s2", "minor"), issue("s3", "minor")],
               [{"shot": "s2", "flag": "head_clipped"}])
    assert sn["shots"]["s2"]["majors"] == 2 and sn["shots"]["s2"]["minors"] == 1
    assert sn["shots"]["s3"]["majors"] == 0 and sn["shots"]["s3"]["minors"] == 1
    assert sn["shots"]["s2"]["creative"]["props"] == "p2-0" and sn["shots"]["s1"]["plan"]["id"] == "s1"


def test_choose_best_fewest_majors_then_minors_then_earliest():
    pl = mkplan()
    snaps = [
        _snap(0, pl, _cre(n=0), [issue("s1", "major"), issue("s2", "minor"), issue("s3", "minor")]),
        _snap(1, pl, _cre(n=1), [issue("s2", "minor"), issue("s2", "minor"), issue("s3", "minor")]),
        _snap(2, pl, _cre(n=2), [issue("s1", "major"), issue("s4", "major"), issue("s3", "minor"), issue("s2", "minor")]),
    ]
    best, _ = s7_qa.choose_best(snaps)
    assert best["s1"] == 1          # fewest majors
    assert best["s2"] == 0          # same majors, fewer minors in round 0
    assert best["s3"] == 0          # exact tie: the original wins
    assert best["s4"] == 0          # round 2 is worse


def test_choose_best_setting_version_blocks_mixing():
    pl = mkplan()
    # round 1 changed the "room" setting. s1 (room) is better in round 0, s2 (room) much better in round 1.
    snaps = [
        _snap(0, pl, _cre("a{}"), [issue("s2", "major"), issue("s2", "major")]),
        _snap(1, pl, _cre("b{}", n=1), [issue("s1", "major")]),
    ]
    best, versions = s7_qa.choose_best(snaps)
    assert best["s1"] == 1 and best["s2"] == 1  # s1 cannot stay in round 0: it would mix room versions
    assert "b{}" in versions["room"]
    assert best["s3"] == 0 and best["s4"] == 1   # the yard shot is free (tie: earliest); s4 is a room shot
    plan, cre = s7_qa.build_mix(snaps, best, versions)
    assert [x for x in cre["settings"] if x["id"] == "room"][0]["css"] == "b{}"
    # reverse: the old version has fewer majors in total -> the later round's room shots go back to round 0
    snaps = [_snap(0, pl, _cre("a{}"), [issue("s2", "major")]),
             _snap(1, pl, _cre("b{}", n=1), [issue("s1", "major"), issue("s2", "major")])]
    best, _ = s7_qa.choose_best(snaps)
    assert best["s1"] == 0 and best["s2"] == 0


def test_build_mix_takes_shot_parts_and_dedupes_css():
    pl0, pl1 = mkplan(), mkplan()
    pl1["shots"][1]["characters"][0]["x"] = 0.3
    snaps = [_snap(0, pl0, _cre(n=0), [issue("s2", "major")]), _snap(1, pl1, _cre(n=1), [issue("s3", "major")])]
    best, versions = s7_qa.choose_best(snaps)
    assert best == {"s1": 0, "s2": 1, "s3": 0, "s4": 0}
    plan, cre = s7_qa.build_mix(snaps, best, versions)
    assert plan["shots"][1]["characters"][0]["x"] == 0.3 and plan["shots"][2] == pl0["shots"][2]
    assert [x["props"] for x in cre["shots"]] == ["p1-0", "p2-1", "p3-0", "p4-0"]
    assert cre["css"].count(".shared") == 1 and ".a0" in cre["css"] and ".a1" in cre["css"]


def _break_b_reviews(s):
    def r0(n):
        r = move(n, 0.3)
        r["issues"].append(issue("s3", "minor", "move_character", character="a", x=0.1))
        return r
    s.reviews = [r0,
                 lambda n: {"pass": False, "summary": "", "issues": [issue("s3", "major", "none")]}]


def test_run_mix_takes_a_from_round1_and_b_from_round0(env):
    job, s = env
    _break_b_reviews(s)
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["best"] == {"s1": 0, "s2": 1, "s3": 0, "s4": 0}
    assert len(s.asks) == 3 and len(qa["rounds"]) == 2          # round 0, round 1, ONE final review
    assert s.asks[2][2]["images"] and (job.path("qa/final/sheet.png").parent.exists())
    mix = s.assembled[-1]
    assert mix["shots"][1]["characters"][0]["x"] == 0.3
    assert mix["shots"][2] == mkplan()["shots"][2]
    assert job.read_json("plan.json") == mix
    assert job.path("creative_qa_best.json").exists()
    for f in ("review.json", "auto.json", "measured.json"):
        assert job.path(f"qa/final/{f}").exists()
    assert qa["pass"] is True and qa["final"]["majors"] == 0 and qa["remaining"] == []
    assert set(qa["final"]) == {"issues", "majors", "sheet", "video"}
    assert qa["final"]["video"].endswith("pytest-qa_qa_final.mp4")
    assert ("pytest-qa_qa_final.mp4", "draft") in s.videos


def test_run_final_review_decides_pass(env):
    job, s = env
    _break_b_reviews(s)
    s.reviews.append(lambda n: {"pass": False, "summary": "", "issues": [issue("s3", "major", "none")]})
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["pass"] is False and qa["final"]["majors"] == 1 and len(qa["remaining"]) == 1


def test_run_mix_falls_back_to_single_round_when_check_fails(env):
    job, s = env
    _break_b_reviews(s)
    s.check = [{}, {}, {"lint": {"findings": [{"code": "boom", "severity": "error", "message": "bad"}]}}]
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert qa["best"] == {"s1": 0, "s2": 0, "s3": 0, "s4": 0}   # equal totals: the earliest round
    assert job.read_json("plan.json") == mkplan()
    assert s.assembled[-1] == mkplan()
    assert len(s.asks) == 3


def test_run_no_mix_when_last_round_is_best(env):
    job, s = env
    s.reviews = [lambda n: move(n, 0.3)]
    s7_qa.run(job, CFG)
    qa = job.read_json("qa/qa.json")
    assert len(s.asks) == 2 and qa["best"]["s2"] == 1
    assert not job.path("creative_qa_best.json").exists()
    assert qa["pass"] is True and qa["final"]["sheet"] == qa["rounds"][1]["sheet"]


def test_latest_creative_considers_best_file(env):
    job, s = env
    job.write_json("creative_qa1.json", {"v": "qa1"})
    job.write_json("creative_qa_best.json", {"v": "best"})
    _touch(job.path("creative_r0.json"), 900_000_000_000_000_000)
    _touch(job.path("creative_qa1.json"), 1_000_000_000_000_000_000)
    _touch(job.path("creative_qa_best.json"), 1_100_000_000_000_000_000)
    assert s7_qa.latest_creative(job)[1] == {"v": "best"}
    assert s7_qa.latest_creative(job, include_qa=False)[0].name == "creative_r0.json"
    assert s7_qa._next_qa_index(job) == 2


# ---- sample times avoid caption fades; frame text lists props not yet entered (orchestrator) -----------
def test_shot_sample_time_lands_inside_a_fully_visible_caption():
    from reelgen.stages.s7_qa import shot_sample_time
    plan = {"captions": [{"start": 13.0, "end": 16.40, "text": "a"}, {"start": 16.40, "end": 17.6, "text": "b"}]}
    shot = {"start": 13.14, "end": 19.5}
    t = shot_sample_time(plan, shot)  # midpoint 16.32 is 0.08 s before a caption change
    assert any(g["start"] + 0.2 <= t <= g["end"] - 0.15 for g in plan["captions"])
    assert abs(t - 16.32) < 0.5


def test_shot_sample_time_falls_back_to_midpoint_without_captions():
    from reelgen.stages.s7_qa import shot_sample_time
    assert shot_sample_time({"captions": []}, {"start": 2.0, "end": 4.0}) == 3.0


def test_frame_descriptions_flag_props_not_yet_entered():
    from reelgen.stages.s7_qa import frame_descriptions
    plan = {"captions": [], "shots": [{"id": "s1", "start": 0, "end": 4, "framing": "medium",
                                       "props": [{"id": "beam", "enter_t": 1.8}, {"id": "wall", "enter_t": 0}]}]}
    txt = frame_descriptions(plan, [0.0])
    assert "props on screen by now: wall" in txt and "beam (enters at 1.80 s)" in txt


# ---------------------------------------------------------------- batching and long episodes
def longplan(n=40, per=4.5):
    shots = [mkshot(i + 1, i * per, (i + 1) * per) for i in range(n)]
    return {"fps": 30, "duration": n * per, "captions": [], "shots": shots}


def test_batch_ranges_split_evenly_in_order():
    assert s7_qa.batch_ranges(6, 10) == [(0, 6)]
    assert s7_qa.batch_ranges(10, 10) == [(0, 10)]
    r = s7_qa.batch_ranges(42, 10)
    assert len(r) == 5 and r[0][0] == 0 and r[-1][1] == 42
    assert all(b - a <= 10 for a, b in r) and all(r[i][1] == r[i + 1][0] for i in range(4))
    assert s7_qa.batch_ranges(11, 10) == [(0, 6), (6, 11)]


def test_batch_shots_context_one_either_side():
    plan = longplan()
    times = s7_qa.frame_times(plan, 30)
    assert len(times) == 42
    a, b = s7_qa.batch_ranges(42, 10)[1]
    ids = [x["id"] for x in s7_qa.batch_shots(plan, times[a:b])]
    shown = {s7_qa.shot_at(plan, t)["id"] for t in times[a:b]}
    assert shown <= set(ids) and len(ids) == len(shown) + 2
    first = [x["id"] for x in s7_qa.batch_shots(plan, times[:1])]
    assert first == ["s1", "s2"]


def test_long_review_is_batched_in_parallel_and_merged(env):
    job, s = env
    job.write_json("plan.json", longplan())
    cfg = dict(CFG, qa_batch_frames=10, qa_workers=4)

    import threading
    lock = threading.Lock()

    def ask(name, variables, **kw):
        with lock:
            s.asks.append((name, variables, kw))
        n = len(kw["images"])
        # report one minor issue at local frame 2 of every batch, tagged with the batch's first shot
        first = variables["frames"].splitlines()[0]
        return {"pass": False, "summary": f"batch of {n}",
                "issues": [issue("s1", "minor", "none", frame=2)]} if "t=0.00" in first else \
               {"pass": True, "summary": f"batch of {n}", "issues": [issue("s9", "minor", "none", frame=1)]}

    s7_qa.LLM.ask = lambda self, name, variables, **kw: ask(name, variables, **kw)
    cfg["qa_max_rounds"] = 0
    s7_qa.run(job, cfg)
    sizes = sorted(len(a[2]["images"]) for a in s.asks)
    assert len(s.asks) == 5 and max(sizes) <= 10 and sum(sizes) == 42
    for _n, v, kw in s.asks:
        k = len(kw["images"])
        assert v["frames"].count("Image ") == k and f"Image {k}:" in v["frames"] and f"Image {k + 1}:" not in v["frames"]
    rv = job.read_json("qa/round_0/review.json")
    assert rv["pass"] is False and len(rv["issues"]) == 5
    frames = sorted(i["frame"] for i in rv["issues"])
    ranges = s7_qa.batch_ranges(42, 10)
    assert 2 in frames and all(1 + a in frames for a, _ in ranges[1:])
    assert all(job.path(f"qa/round_0/review_batch_{i}.json").exists() for i in range(1, 6))
    assert not job.path("qa/round_0/review_batch_6.json").exists()


def test_short_review_is_one_call_without_batch_files(env):
    job, s = env
    s7_qa.run(job, dict(CFG, qa_batch_frames=10))
    assert len(s.asks) == 1 and len(s.asks[0][2]["images"]) == 6
    assert not job.path("qa/round_0/review_batch_1.json").exists()
    assert job.path("qa/round_0/review.json").exists()


def test_timeouts_scale_with_duration(env):
    job, s = env
    job.write_json("plan.json", longplan())          # 180 s
    s7_qa.run(job, dict(CFG, qa_max_rounds=0, qa_batch_frames=10))
    t = dict((k, v) for k, v in s.timeouts)
    assert t["check"] == 720 and t["snapshot"] == 360 and t["render"] == 1800


def test_timeouts_keep_defaults_for_short_jobs(env):
    job, s = env
    s7_qa.run(job, dict(CFG, qa_max_rounds=0))
    t = dict((k, v) for k, v in s.timeouts)
    assert t["check"] == 300 and t["snapshot"] == 300 and t["render"] == 900


# ---------------------------------------------------------------- poses
LYING = {"svg": "characters/a_lying.svg", "viewbox": [900, 600], "ground": [450, 560],
         "rig": {"head_bbox": [85, 295, 230, 250], "bbox": [85, 295, 700, 270]}}


def _posed_bible():
    b = copy.deepcopy(BIBLE)
    b["characters"][0]["poses"] = {"lying": LYING}
    return b


def test_allowed_y_per_pose():
    a = _posed_bible()["characters"][0]
    lo, hi = s7_qa.allowed_y(a, None, 1.0, "lying")
    # ground y 560, head 295-545: up_top 265, up_bot 15
    assert lo == pytest.approx((260 + 265) / 1920) and hi == pytest.approx((950 + 15) / 1920)
    lo_s, hi_s = s7_qa.allowed_y(a, None, 1.0)
    assert lo_s == pytest.approx((260 + 760) / 1920) and hi_s == pytest.approx((950 + 560) / 1920)
    assert s7_qa.allowed_y(a, [0, 0, 100, 100], 1.0, "lying")[0] == pytest.approx((260 + 560) / 1920)  # explicit box wins


def test_char_boxes_use_the_pose_viewbox_and_ground():
    a = _posed_bible()["characters"][0]
    ch = {"id": "a", "x": 0.5, "y": 0.5, "scale": 1.0, "facing": "right", "pose": "lying"}
    st = {"scale": 1.0, "ox": 540, "oy": 960, "tx": 0, "ty": 0}
    bx = s7_qa.char_boxes(ch, a, None, st)
    # left = 540 - 450 = 90, top = 960 - 560 = 400
    assert bx["head"] == [90 + 85, 400 + 295, 90 + 85 + 230, 400 + 295 + 250]
    assert bx["body"] == [175, 695, 875, 965]
    left = s7_qa.char_boxes({**ch, "facing": "left"}, a, None, st)["head"]   # mirrored about the ground x
    assert left[0] == pytest.approx(90 + (2 * 450 - 85 - 230)) and left[2] == pytest.approx(90 + (2 * 450 - 85))
    std = s7_qa.char_boxes({**ch, "pose": "standing"}, a, [200, 120, 200, 200], st)["head"]
    assert std == [540 - 300 + 200, 960 - 880 + 120, 540 - 300 + 400, 960 - 880 + 320]


def test_measured_lines_allowed_y_uses_shot_pose():
    plan = mkplan()
    plan["shots"][1]["characters"][0].update(pose="lying", scale=1.0)
    measured = [{"chars": {"a": _m((400, 100, 200, 100))}}] * 3
    bible = _posed_bible()
    line = s7_qa.measured_lines(plan, bible, {"a:lying": [85, 295, 230, 250]}, [0.0, 1.0, 3.0], measured).splitlines()[2]
    lo, hi = s7_qa.allowed_y(bible["characters"][0], [85, 295, 230, 250], 1.0, "lying")
    assert f"{lo:.2f}-{hi:.2f}" in line and "pose lying" in line
    std_line = s7_qa.measured_lines(plan, bible, {}, [0.0, 1.0, 3.0], measured).splitlines()[0]
    assert "pose" not in std_line


def test_snapshot_round_keeps_every_creative_part():
    from reelgen.stages import s7_qa
    plan = {"shots": [{"id": "a"}]}
    creative = {"shots": [{"id": "a", "props": "P", "fg": "G", "fx": "X", "js": "J"}]}
    snap = s7_qa.snapshot_round(0, plan, creative, [], [])
    assert snap["shots"]["a"]["creative"] == {"id": "a", "props": "P", "fg": "G", "fx": "X", "js": "J"}


def test_card_captions_skip_the_bright_background_check():
    # card captions (cartoon_stage) carry their own white card, so a bright floor behind them is fine
    plan = mkplan()
    times = [0.0, 1.5, 4.5, 7.0, 10.0, 11.9]
    lumas = [(0.3, 0.1)] * len(times)
    bands = [0.1, 0.1, 0.5, 0.1, 0.1, 0.1]
    card = dict(BIBLE, style=dict(BIBLE.get("style") or {}, direction="cartoon_stage"))
    names = {f["flag"] for f in s7_qa.compute_auto(plan, card, {}, times, lumas, bands)["flags"]}
    assert "bright_caption_background" not in names
    assert "bright" in s7_qa.caption_rule(BIBLE) and "NOT a problem" in s7_qa.caption_rule(card)


def test_redo_parts_keeps_every_field_of_a_redone_shot(monkeypatch):
    new = {"props": "<i class='p'></i>", "fg": "", "fx": "<div class='s-flash'></div><div class='s-black'></div>",
           "js": "k.el('.s-flash'); k.el('.s-black')", "css": ".s-black{background:#000}", "notes": ""}
    monkeypatch.setattr(s7_qa.s6_compose, "_ask_part", lambda *a, **kw: (copy.deepcopy(new), {}))
    creative = {"settings": [], "css": "", "shots": [
        {"id": "s1", "props": "", "fg": "", "fx": "<div class='s-old'>Woh yahin hai</div>", "js": "k.el('.s-old')"}]}
    out, done, failed = s7_qa.redo_parts(None, {}, "kit", creative, {"shot s1": ["make it a jump scare"]})
    shot = out["shots"][0]
    assert done == ["shot s1"] and not failed
    assert shot["fx"] == new["fx"] and shot["js"] == new["js"] and "s-black" in out["css"]
    assert "Woh yahin" in creative["shots"][0]["fx"]          # the input is not changed in place
