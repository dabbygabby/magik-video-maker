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
    monkeypatch.setattr(s6_compose.render, "check", lambda cfg, project: s.check_results.pop(0))
    monkeypatch.setattr(s6_compose.render, "snapshot",
                        lambda cfg, project, times, out: [out / f"f{i}.png" for i in range(len(times))])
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
    assert len(c["snapshots"]) == 2
    r0 = job.read_json("creative_r0.json")
    assert [x["id"] for x in r0["shots"]] == ["s1", "s2"] and r0["settings"][0]["id"] == "forest"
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
    assert stub.kept == [0, 1]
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


def test_global_error_goes_to_every_shot(job, stub):
    stub.check_results = [_err("body"), OK]
    s6_compose.run(job, CFG)
    fixes = [a for a in stub.asks if a[0] == "s6_fix_part"]
    assert sorted(f[1]["part"] for f in fixes) == ["shot s1", "shot s2"]


def test_errors_persist(job, stub):
    stub.check_results = [ERR, ERR, ERR]
    with pytest.raises(StageError, match="kaput"):
        s6_compose.run(job, CFG)
    assert [a[1]["part"] for a in stub.asks if a[0] == "s6_fix_part"] == ["shot s2", "shot s2"]
    assert stub.kept == [0, 1, 2]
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
    assert set(s6_compose.SHOT_SCHEMA["properties"]) == {"props", "fg", "js", "css", "notes"}


def test_render_stage(job, monkeypatch, capsys):
    out = WORK / "pytest-compose" / "x.mp4"
    monkeypatch.setattr(s8_render.render, "render",
                        lambda cfg, proj, o: {"path": out, "seconds": 12.0, "summary": {}})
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
