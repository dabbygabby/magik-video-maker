import json
import shutil
import sys
import threading
import types

import pytest

from reelgen.job import WORK, Job, StageError
from reelgen.pipeline import run_pipeline
from reelgen.stages import s6_compose, s8_render

PLAN = {"fps": 30, "duration": 10.0, "shots": [
    {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "characters": [{"id": "mohit"}]},
    {"id": "s2", "start": 4.0, "end": 10.0, "setting": "forest", "characters": [{"id": "mohit"}]}],
    "captions": [{"text": "hi", "start": 0.1, "end": 1.0}]}
BIBLE = {"story": {"title": "t"}, "style": {"ground": "#000000"},
         "characters": [{"id": "mohit", "name": "Mohit", "role": "r", "look": "l", "outfit": "o",
                         "accessories": [], "palette": {}, "acting_notes": "a", "gestures": [],
                         "scale": 1.0, "svg": "x.svg", "rig": {}}],
         "settings": [{"id": "forest", "name": "Forest"}, {"id": "unused", "name": "U"}]}


@pytest.fixture
def job():
    d = WORK / "pytest-compose"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    j = Job(id="pytest-compose")
    j.write_json("plan.json", PLAN)
    j.write_json("bible.json", BIBLE)
    j.write_json("envelope.json", {"duration": 10.0, "values": []})
    j.write_json("select.json", {"start": 65.0, "end": 75.0})
    yield j
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def stub(monkeypatch):
    s = types.SimpleNamespace(asks=[], check_results=[], assembled=0, kept=[], creatives=[], lock=threading.Lock())

    class FakeLLM:
        def render_prompt(self, name, variables):
            return name + repr(sorted(variables.items(), key=lambda kv: kv[0]))[:2000]

        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            with s.lock:
                s.asks.append((name, variables, kw))
            if kw["schema"] is s6_compose.SETTING_SCHEMA:
                return {"css": ".set-forest{}", "html": "<svg/>", "notes": name}
            return {"props": "", "fg": "", "js": "", "css": "", "notes": name}

    def assemble(job, cfg, plan, bible, creative, out_dir):
        s.assembled += 1
        s.creatives.append(creative)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text("<html/>")
        return out_dir

    mod = types.ModuleType("reelgen.composer")
    mod.assemble = assemble
    mod.part_problems = lambda kind, pid, part: []
    mod.static_problems = lambda c, p: []
    monkeypatch.setitem(sys.modules, "reelgen.composer", mod)
    monkeypatch.setattr(s6_compose, "LLM", FakeLLM)
    monkeypatch.setattr(s6_compose.render, "check", lambda cfg, project, timeout=None: s.check_results.pop(0))
    monkeypatch.setattr(s6_compose.render, "snapshot",
                        lambda cfg, project, times, out, timeout=None: [out / f"f{i}.png" for i in range(len(times))])
    real_keep = s6_compose._keep_iteration

    def keep(job, cfg, project, rnd, *a):
        s.kept.append(rnd)
        return real_keep(job, cfg, project, rnd, *a)

    monkeypatch.setattr(s6_compose, "_keep_iteration", keep)
    return s


CFG = {"model_compose": "m", "compose_fix_rounds": 2, "compose_effort": "medium"}


def _err(selector, message="kaput"):
    return {"lint": {"findings": [{"code": "boom", "severity": "error", "selector": selector,
                                   "time": 5.0, "message": message}]}}


ERR = _err("#s2-cam")
OK = {"lint": {"findings": [{"code": "w1", "severity": "warning", "message": "meh"}]}}


def _names(stub):
    return sorted(a[0] for a in stub.asks)


def test_clean_first_round(job, stub):
    stub.check_results = [OK]
    s6_compose.run(job, CFG)
    assert _names(stub) == ["s6_setting", "s6_shot", "s6_shot"]
    assert all(a[2]["effort"] == "medium" for a in stub.asks)
    setting_call = next(a for a in stub.asks if a[0] == "s6_setting")
    assert setting_call[1]["setting_id"] == "forest" and len(setting_call[1]["shots"]) == 2
    shot_calls = {a[1]["shot_id"]: a[1] for a in stub.asks if a[0] == "s6_shot"}
    assert set(shot_calls) == {"s1", "s2"}
    assert shot_calls["s1"]["characters"][0].get("svg") is None
    assert shot_calls["s1"]["setting_html"] == "<svg/>"
    assert shot_calls["s2"]["neighbours"]["previous"]["id"] == "s1"
    c = job.read_json("compose.json")
    assert c["rounds"] == 0 and c["errors"] == [] and c["warnings"][0]["code"] == "w1"
    assert set(c["parts"]) == {"setting forest", "shot s1", "shot s2"}
    assert c["parts"]["shot s1"]["attempts"] >= 1 and "seconds" in c["parts"]["shot s1"]
    # a page that passes the first time takes no stills (nobody reads them); its check result is still kept
    assert c["snapshots"] == [] and stub.kept == []
    assert job.read_json("iterations/r0/check.json")["round"] == 0
    r0 = job.read_json("creative_r0.json")
    assert [x["id"] for x in r0["shots"]] == ["s1", "s2"] and r0["settings"][0]["id"] == "forest"


def test_clean_first_round_stills_when_asked(job, stub):
    stub.check_results = [OK]
    s6_compose.run(job, {**CFG, "compose_stills": "always"})
    assert len(job.read_json("compose.json")["snapshots"]) == 2
    assert stub.kept == [0]


def test_shot_error_fixes_only_that_shot(job, stub):
    stub.check_results = [ERR, OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert len(fixes) == 1
    assert fixes[0][1]["part"] == "shot s2"
    probs = fixes[0][1]["problems"]
    assert "boom" in probs and "#s2-cam" in probs and "kaput" in probs
    assert job.path("creative_r1.json").exists()
    assert job.read_json("compose.json")["rounds"] == 1
    assert stub.kept == [0]                     # the page that passed takes no stills
    assert job.read_json("compose.json")["parts"]["shot s2"]["attempts"] >= 2


def test_console_message_names_shot(job, stub):
    stub.check_results = [_err("", "shot s1: ReferenceError"), OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert [f[1]["part"] for f in fixes] == ["shot s1"]


def test_setting_error_fixes_setting(job, stub):
    stub.check_results = [_err(".set-forest .branch"), OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert [f[1]["part"] for f in fixes] == ["setting forest"]
    assert fixes[0][2]["schema"] is s6_compose.SETTING_SCHEMA


def test_page_wide_error_goes_to_the_shot_on_screen(job, stub):
    stub.check_results = [_err("body"), OK]          # no part in the selector, but t=5.0 is inside s2
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert sorted(f[1]["part"] for f in fixes) == ["shot s2"]


def test_runtime_error_that_cant_be_placed_goes_to_every_shot(job, stub):
    crash = {"lint": {"findings": [{"code": "check_runtime_failure", "severity": "error",
                                    "selector": "[data-composition-id]", "time": 0.0,
                                    "message": "HyperFrames runtime failed: TypeError: x is null"}]}}
    stub.check_results = [crash, OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert sorted(f[1]["part"] for f in fixes) == ["shot s1", "shot s2"]


def test_a_part_still_blamed_after_the_last_round_plays_plain(job, stub):
    stub.check_results = [ERR, ERR, ERR, OK]
    s6_compose.run(job, CFG)
    assert [a[1]["part"] for a in stub.asks if a[0] == "s6_fix_part"] == ["shot s2", "shot s2"]
    assert stub.kept == [0, 1, 2]
    c = job.read_json("compose.json")
    assert [w["part"] for w in c["part_warnings"]] == ["shot s2"] and "kaput" in c["part_warnings"][0]["reason"]
    assert c["warnings"][0]["code"] == "part_fallback"
    last = stub.creatives[-1]["shots"]
    assert next(s for s in last if s["id"] == "s2")["js"] == ""


def test_errors_that_stay_with_the_part_plain_fail_the_page(job, stub):
    stub.check_results = [ERR] * 5
    with pytest.raises(StageError, match="kaput"):
        s6_compose.run(job, CFG)
    assert [a[1]["part"] for a in stub.asks if a[0] == "s6_fix_part"] == ["shot s2", "shot s2"]
    assert not job.path("compose.json").exists()
    assert job.path("composition/index.html").exists()


def _closed(schema):
    if schema.get("type") == "object":
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        for v in schema["properties"].values():
            _closed(v)
    elif schema.get("type") == "array":
        _closed(schema["items"])


def test_schema_closed():
    for sch in (s6_compose.CREATIVE_SCHEMA, s6_compose.SETTING_SCHEMA, s6_compose.SHOT_SCHEMA):
        _closed(sch)
    assert set(s6_compose.SETTING_SCHEMA["properties"]) == {"css", "html", "notes"}
    assert set(s6_compose.SHOT_SCHEMA["properties"]) == {"props", "fg", "fx", "js", "css", "notes"}


def test_render_stage(job, monkeypatch, capsys):
    out = WORK / "pytest-compose" / "x.mp4"
    monkeypatch.setattr(s8_render.render, "render",
                        lambda cfg, proj, o, timeout=None: {"path": out, "seconds": 12.0, "summary": {}})
    monkeypatch.setattr(s8_render.render, "verify_output", lambda p, d, cfg: {"duration": d})
    s8_render.run(job, {})
    r = job.read_json("render.json")
    assert r["seconds"] == 12.0 and r["verify"]["duration"] == 10.0
    text = capsys.readouterr().out
    assert "01:05" in text and "Mohit" in text and "shots: 2" in text


def test_pipeline_gap(job):
    ran = []
    mods = {}
    for name, out in (("compose", "composition/index.html"), ("render", "render.json")):
        def run(j, cfg, name=name, out=out):
            ran.append(name)
            j.path(out).parent.mkdir(parents=True, exist_ok=True)
            j.path(out).write_text("{}")
        mods[name] = types.SimpleNamespace(NAME=name, OUTPUTS=[out], run=run)
    res = run_pipeline(job, {}, modules=mods)
    assert ran == ["compose", "render"]
    assert [n for n, _, _ in res] == ["compose", "render"]


def test_part_calls_use_configured_workers(job, stub, monkeypatch):
    seen = []
    real = s6_compose.ThreadPoolExecutor

    def spy(max_workers=None, **kw):
        seen.append(max_workers)
        return real(max_workers=max_workers, **kw)

    monkeypatch.setattr(s6_compose, "ThreadPoolExecutor", spy)
    stub.check_results = [OK]
    s6_compose.run(job, {**CFG, "compose_workers": 1})
    assert seen and set(seen) == {1}
    seen.clear()
    stub.check_results = [OK]
    s6_compose.run(job, {**CFG, "compose_workers": 8})
    assert set(seen) == {1, 2}          # min(8, n): one setting, two shots


# ---------------------------------------------------------------- kit v2: set angles skip the setting call
def _v2_job(job, plan_shots, bible_settings, props=None):
    plan = dict(PLAN, shots=plan_shots)
    job.write_json("plan.json", plan)
    bible = dict(BIBLE, settings=bible_settings, props=props or {})
    job.write_json("bible.json", bible)


ANG = {"wide": {"svg": "a.svg", "viewbox": [1296, 2304]}, "reverse": {"svg": "b.svg", "viewbox": [1296, 2304]}}


def test_setting_call_skipped_when_all_used_angles_exist(job, stub):
    _v2_job(job, [
        {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "angle": "wide", "characters": [{"id": "mohit"}],
         "props": [{"id": "cow"}]},
        {"id": "s2", "start": 4.0, "end": 10.0, "setting": "forest", "angle": "reverse", "transition_in": "continuous",
         "characters": [{"id": "mohit"}]}],
        [{"id": "forest", "name": "Forest", "angles": ANG}, {"id": "unused", "name": "U"}],
        props={"cow": {"svg": "cow.svg", "name": "Cow", "parts": ["tail", "head"], "secret": "x"}})
    stub.check_results = [OK]
    s6_compose.run(job, CFG)
    assert _names(stub) == ["s6_shot", "s6_shot"]                       # no s6_setting
    calls = {a[1]["shot_id"]: a[1] for a in stub.asks}
    assert "drawn by the kit" in calls["s1"]["setting_html"] and calls["s1"]["angle"] == "wide"
    assert json.loads(calls["s1"]["props_library"]) == {"cow": {"name": "Cow", "parts": ["tail", "head"]}}
    assert calls["s1"]["continues"] == "no"
    # s2 has the same setting but another angle: a cut, not a continuation (the composer groups by setting AND angle)
    assert calls["s2"]["continues"] == "no" and calls["s2"]["props_library"] == "{}"
    # the composer still gets a (blank) entry for the setting, so the static checks are satisfied
    assert stub.creatives[0]["settings"] == [{"id": "forest", "css": "", "html": ""}]
    c = job.read_json("compose.json")
    assert c["parts"]["setting forest"] == {"seconds": 0, "attempts": 0, "skipped": True}


def test_setting_call_kept_when_an_angle_is_missing(job, stub):
    _v2_job(job, [
        {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "angle": "wide", "characters": [{"id": "mohit"}]},
        {"id": "s2", "start": 4.0, "end": 10.0, "setting": "forest", "angle": "nope", "characters": [{"id": "mohit"}]}],
        [{"id": "forest", "name": "Forest", "angles": ANG}])
    stub.check_results = [OK]
    s6_compose.run(job, CFG)
    assert _names(stub) == ["s6_setting", "s6_shot", "s6_shot"]


def test_mixed_settings_only_angle_ones_are_skipped_and_continuation_is_flagged(job, stub):
    _v2_job(job, [
        {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "angle": "wide", "characters": [{"id": "mohit"}]},
        {"id": "s2", "start": 4.0, "end": 7.0, "setting": "forest", "angle": "wide", "transition_in": "continuous",
         "characters": [{"id": "mohit"}]},
        {"id": "s3", "start": 7.0, "end": 10.0, "setting": "hut", "characters": [{"id": "mohit"}]}],
        [{"id": "forest", "name": "Forest", "angles": ANG}, {"id": "hut", "name": "Hut"}])
    stub.check_results = [OK]
    s6_compose.run(job, CFG)
    assert _names(stub) == ["s6_setting", "s6_shot", "s6_shot", "s6_shot"]
    assert [a[1]["setting_id"] for a in stub.asks if a[0] == "s6_setting"] == ["hut"]
    calls = {a[1]["shot_id"]: a[1] for a in stub.asks if a[0] == "s6_shot"}
    assert calls["s2"]["continues"] == "s1" and calls["s3"]["angle"] == "none"
    assert calls["s3"]["setting_html"] == "<svg/>"


def test_error_on_skipped_setting_goes_to_shots_not_the_setting(job, stub):
    _v2_job(job, [{"id": "s1", "start": 0.0, "end": 10.0, "setting": "forest", "angle": "wide", "characters": [{"id": "mohit"}]}],
            [{"id": "forest", "name": "Forest", "angles": ANG}])
    stub.check_results = [_err(".set-forest .x"), OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert [f[1]["part"] for f in fixes] == ["shot s1"]


def test_kit_overlays_tell_a_shot_where_the_cards_are():
    plan = {"duration": 30.0, "cards": [{"kind": "hook", "text": "HOOK", "start": 0.0, "end": 3.5},
                                        {"kind": "cta", "text": "SEND", "start": 27.0, "end": 30.0}],
            "hud": {"start": 5.0, "end": 20.0}}
    first = json.loads(s6_compose.kit_overlays(plan, {"start": 0.0, "end": 4.0}, {"card_y": 210}))
    assert [o["what"] for o in first] == ["hook card"] and first[0]["box"] == [40, 190, 1040, 480]
    assert s6_compose.kit_overlays(plan, {"start": 21.0, "end": 26.0}) == "none"
    mid = json.loads(s6_compose.kit_overlays(plan, {"start": 4.0, "end": 8.0}, {"hud_y": 190}))
    assert [o["what"] for o in mid] == ["counter"]
    assert [o["what"] for o in json.loads(s6_compose.kit_overlays(plan, {"start": 26.0, "end": 30.0}))] == ["cta card"]


def test_a_fix_that_answers_markup_with_a_placeholder_keeps_the_markup():
    prev = {"props": "", "fg": "", "fx": '<div class="s-fbd"><i class="s-puff"></i></div>', "js": "k.el('.s-fbd')"}
    for placeholder in ("See the fx markup above.", "\\"):
        new = {"props": "", "fg": "", "fx": placeholder, "js": "k.el('.s-fbd')"}
        s6_compose._keep_markup(new, prev)
        assert new["fx"] == prev["fx"]
    emptied = {"props": "", "fg": "", "fx": "", "js": ""}       # an empty field is a choice: it stays empty
    s6_compose._keep_markup(emptied, prev)
    assert emptied["fx"] == ""
    rewritten = {"fx": '<div class="s-new"></div>'}
    s6_compose._keep_markup(rewritten, prev)
    assert rewritten["fx"] == '<div class="s-new"></div>'
