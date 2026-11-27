"""The compose step's cheaper fix path: errors go only to the parts that cause them, fonts and CSS scope are mended in
code, finished parts are reused when their prompt is unchanged, the page can be rebuilt without the model."""
import copy
import json
import shutil
import sys
import threading
import types

import pytest

from reelgen import composer
from reelgen.job import WORK, Job, StageError
from reelgen.stages import s6_compose, s7_qa

PLAN = {"fps": 30, "duration": 12.0, "title": "T", "shots": [
    {"id": "s1", "start": 0.0, "end": 4.0, "setting": "forest", "beat": "a", "characters": [{"id": "mohit"}]},
    {"id": "s2", "start": 4.0, "end": 8.0, "setting": "forest", "beat": "b", "characters": [{"id": "mohit"}]},
    {"id": "s3", "start": 8.0, "end": 12.0, "setting": "forest", "beat": "c", "characters": [{"id": "mohit"}]}],
    "captions": [{"text": "hi", "start": 0.1, "end": 1.0}]}
BIBLE = {"story": {"title": "t"}, "style": {"ground": "#000000"},
         "characters": [{"id": "mohit", "name": "Mohit", "role": "r", "look": "l", "outfit": "o", "accessories": [],
                         "palette": {}, "acting_notes": "a", "gestures": [], "scale": 1.0, "svg": "x.svg", "rig": {}}],
         "settings": [{"id": "forest", "name": "Forest"}]}
CFG = {"model_compose": "m", "compose_fix_rounds": 2, "compose_effort": "medium"}
OK = {"lint": {"findings": []}}


@pytest.fixture
def job():
    d = WORK / "pytest-compose-fixes"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    j = Job(id="pytest-compose-fixes")
    j.write_json("plan.json", PLAN)
    j.write_json("bible.json", BIBLE)
    j.write_json("envelope.json", {"duration": 12.0, "values": []})
    yield j
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def stub(monkeypatch):
    """A fake model that counts its calls (the whole prompt is the cache key), a fake shell and check."""
    s = types.SimpleNamespace(asks=[], checks=[], snaps=0, lock=threading.Lock(), answers={})

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def render_prompt(self, name, variables):
            return name + json.dumps(variables, sort_keys=True, default=str)

        def ask(self, name, variables, **kw):
            with s.lock:
                s.asks.append((name, variables.get("shot_id") or variables.get("setting_id") or variables.get("part")))
                n = len(s.asks)
            if kw["schema"] is s6_compose.SETTING_SCHEMA:
                d = {"css": "", "html": "<svg/>", "notes": f"a{n}"}
            else:
                d = {"props": "", "fg": "", "fx": "", "js": f"// answer {n}", "css": "", "notes": f"a{n}"}
            kw["validate"](d)
            return d

    def assemble(job, cfg, plan, bible, creative, out_dir, shifts=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text("<html/>")
        return out_dir

    def snapshot(cfg, project, times, out, timeout=None):
        s.snaps += 1
        out.mkdir(parents=True, exist_ok=True)
        paths = [out / f"frame-{i:02d}.png" for i in range(len(times))]
        for p in paths:
            p.write_bytes(b"png")
        return paths

    mod = types.ModuleType("reelgen.composer")
    mod.assemble = assemble
    mod.part_problems = lambda kind, pid, part: []
    mod.static_problems = lambda c, p: []
    monkeypatch.setitem(sys.modules, "reelgen.composer", mod)
    monkeypatch.setattr(s6_compose, "LLM", FakeLLM)
    monkeypatch.setattr(s6_compose.render, "check", lambda cfg, project, timeout=None: s.checks.pop(0) if s.checks else OK)
    monkeypatch.setattr(s6_compose.render, "snapshot", snapshot)
    return s


def _model_calls(stub, name=None):
    return [a for a in stub.asks if name is None or a[0] == name]


def _change_acting(job, sid, do):
    """A change only that shot's own prompt sees (its beat would also reach its neighbours and the setting)."""
    plan = job.read_json("plan.json")
    next(s for s in plan["shots"] if s["id"] == sid)["characters"][0]["acting"] = [{"t": 0.5, "do": do}]
    job.write_json("plan.json", plan)


# ---------------------------------------------------------------- reuse of finished parts
def test_second_run_asks_only_for_the_parts_whose_prompt_changed(job, stub):
    job.extra["compose_reuse"] = "auto"
    s6_compose.run(job, CFG)
    assert len(_model_calls(stub)) == 4                       # one setting, three shots
    stub.asks.clear()
    _change_acting(job, "s3", "nod")
    s6_compose.run(job, CFG)
    assert [a[1] for a in _model_calls(stub)] == ["s3"]
    c = job.read_json("compose.json")
    assert c["reused"] == 3 and c["parts"]["shot s1"].get("cached") and not c["parts"]["shot s3"].get("cached")
    stub.asks.clear()
    plan = job.read_json("plan.json")
    plan["shots"][2]["beat"] = "new beat"                      # a beat is in the setting's and s2's prompts too
    job.write_json("plan.json", plan)
    s6_compose.run(job, CFG)
    assert sorted(a[1] for a in _model_calls(stub)) == ["forest", "s2", "s3"]


def test_auto_with_nothing_changed_redoes_everything(job, stub):
    job.extra["compose_reuse"] = "auto"
    s6_compose.run(job, CFG)
    stub.asks.clear()
    s6_compose.run(job, CFG)
    assert len(_model_calls(stub)) == 4


def test_all_reuses_even_when_nothing_changed_and_none_always_redoes(job, stub):
    s6_compose.run(job, CFG)
    stub.asks.clear()
    job.extra["compose_reuse"] = "all"
    s6_compose.run(job, CFG)
    assert _model_calls(stub) == []
    job.extra["compose_reuse"] = "none"
    _change_acting(job, "s1", "x")
    s6_compose.run(job, CFG)
    assert len(_model_calls(stub)) == 4


def test_unset_keeps_the_terminal_meaning(job, stub):
    s6_compose.run(job, CFG)                       # finished: the next unset run is fresh, even after a change
    stub.asks.clear()
    _change_acting(job, "s3", "y")
    s6_compose.run(job, CFG)
    assert len(_model_calls(stub)) == 4
    stub.asks.clear()
    (job.path("compose_parts") / "_complete").unlink()     # a run that died part-way: its parts are picked up
    s6_compose.run(job, CFG)
    assert _model_calls(stub) == []


def test_a_fixed_part_is_reused_as_fixed(job, stub):
    job.extra["compose_reuse"] = "auto"
    err = {"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-cam", "time": 5.0,
                                  "message": "kaput"}]}}
    stub.checks = [err, OK]
    s6_compose.run(job, CFG)
    fixed = job.read_json("compose_parts/shot_s2.json")
    assert fixed["fixed"] and fixed["checked"] and _model_calls(stub, "s6_fix_part") == [("s6_fix_part", "shot s2")]
    stub.asks.clear()
    _change_acting(job, "s3", "z")                 # s2 keeps its fixed version, no new call and no new fix
    s6_compose.run(job, CFG)
    assert [a[1] for a in _model_calls(stub)] == ["s3"]
    r0 = {s["id"]: s for s in job.read_json("creative_r0.json")["shots"]}
    assert r0["s2"]["js"] == fixed["data"]["js"]


def test_the_part_a_failed_run_still_blames_is_asked_afresh(job, stub):
    job.extra["compose_reuse"] = "auto"
    err = {"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-cam", "time": 5.0,
                                  "message": "kaput"}]}}
    stub.checks = [err, err, err]
    with pytest.raises(StageError):
        s6_compose.run(job, CFG)
    assert not job.path("compose_parts/shot_s2.json").exists() and job.path("compose_parts/shot_s1.json").exists()
    stub.asks.clear()
    s6_compose.run(job, CFG)
    assert [a[1] for a in _model_calls(stub)] == ["s2"]


# ---------------------------------------------------------------- stills
def test_stills_are_taken_once_per_round(job, stub):
    s6_compose.run(job, CFG)
    assert stub.snaps == 1                         # the clean round's stills are copied to composition/qa
    c = job.read_json("compose.json")
    assert len(c["snapshots"]) == 3 and all(job.path(p).is_file() for p in c["snapshots"])
    assert all("composition/qa/" in p for p in c["snapshots"])


def test_a_failed_rounds_stills_do_not_hold_up_its_fix_calls(job, stub, monkeypatch):
    order = []
    gate = threading.Event()
    real = s6_compose._keep_iteration

    def slow_keep(job_, cfg, project, rnd, *a):
        if rnd == 0:
            gate.wait(5)
        order.append(f"stills r{rnd}")
        return real(job_, cfg, project, rnd, *a)

    real_ask = s6_compose._ask_part

    def ask(llm, name, *a, **kw):
        if name == "s6_fix_part":
            order.append("fix call")
            gate.set()
        return real_ask(llm, name, *a, **kw)

    monkeypatch.setattr(s6_compose, "_keep_iteration", slow_keep)
    monkeypatch.setattr(s6_compose, "_ask_part", ask)
    stub.checks = [{"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s1-x", "time": 1.0,
                                           "message": "m"}]}}, OK]
    s6_compose.run(job, CFG)
    assert order == ["fix call", "stills r0", "stills r1"]


# ---------------------------------------------------------------- the no-model rebuild
def test_rebuild_page_uses_the_newest_creative_and_no_model(job, stub):
    s6_compose.run(job, CFG)
    stub.asks.clear()
    newer = job.read_json("creative_r0.json")
    newer["shots"][0]["js"] = "// reanimated"
    job.write_json("creative_qa1.json", newer)
    seen = []
    sys.modules["reelgen.composer"].assemble = lambda j, c, plan, bible, creative, out, shifts=None: (
        seen.append((plan["title"], creative["shots"][0]["js"])), out.mkdir(parents=True, exist_ok=True))
    plan = job.read_json("plan.json")
    plan["title"] = "New title"
    job.write_json("plan.json", plan)
    out = s6_compose.rebuild_page(job, CFG)
    assert out["ok"] and out["creative"] == "creative_qa1.json" and out["missing_shots"] == []
    assert seen == [("New title", "// reanimated")] and stub.asks == []
    assert job.read_json("compose.json")["rebuilt"]["from"] == "creative_qa1.json"


def test_rebuild_page_reports_errors_and_shots_it_has_no_code_for(job, stub):
    s6_compose.run(job, CFG)
    plan = job.read_json("plan.json")
    plan["shots"].append({"id": "s4", "start": 12.0, "end": 13.0, "setting": "forest"})
    job.write_json("plan.json", plan)
    stub.checks = [{"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "x", "message": "m"}]}}]
    out = s6_compose.rebuild_page(job, CFG)
    assert not out["ok"] and out["missing_shots"] == ["s4"] and out["errors"][0]["code"] == "boom"


def test_rebuild_page_needs_a_creative(job):
    with pytest.raises(StageError):
        s6_compose.rebuild_page(job, CFG)


# ---------------------------------------------------------------- which part an error belongs to
SHOTS = ["p1s1_a", "p1s7_f", "p1s8_a"]
APLAN = {"shots": [{"id": "p1s1_a", "start": 0, "end": 3}, {"id": "p1s7_f", "start": 3, "end": 6},
                   {"id": "p1s8_a", "start": 6, "end": 9}]}
APARTS = {"shot p1s1_a": {"css": '#p1s1_a .t{font-family:"ReelHead"}', "js": "", "props": ""},
          "shot p1s7_f": {"css": '#p1s7_f .n{font:900 300px/1 "Arial Black",Impact,sans-serif}', "js": ""},
          "shot p1s8_a": {"css": "", "js": 'tl.set(x, {fontFamily: "Baloo 2"})'}}


def _f(code, sel, msg, t=None):
    return {"code": code, "selector": sel, "message": msg, **({"time": t} if t is not None else {})}


def test_a_font_error_goes_to_the_parts_that_name_the_font():
    errs = [_f("font_family_without_font_face", "[data-composition-id]",
               "Font families used without @font-face declaration: impact, baloo 2. These are not in the list.", 0.0)]
    by, glob = s6_compose._error_parts(errs, SHOTS, [], parts=APARTS, plan=APLAN)
    assert sorted(by) == ["shot p1s7_f", "shot p1s8_a"] and glob == []


def test_a_dom_path_goes_to_the_shot_it_sits_in():
    page = ('<html><body><div id="root"><div id="shots">'
            '<div id="p1s1_a" class="shot"><div id="p1s1_a-in"><div class="fx"><div><b>x</b></div></div></div></div>'
            '<div id="p1s7_f" class="shot"><div id="p1s7_f-in"><div class="fx"><div><b>y</b></div><div><b>z</b></div>'
            '</div></div><div id="p1s8_a" class="cont"><span class="n">1</span></div></div>'
            '</div></div></body></html>')
    errs = [_f("contrast_aa_failure", "div > div.fx > div:nth-of-type(2) > b", "Contrast is 1.9:1", 4.0),
            _f("text_occluded", "div.cont > span.n", "hidden", 7.0)]
    by, glob = s6_compose._error_parts(errs, SHOTS, [], plan=APLAN, page=page)
    assert by == {"shot p1s7_f": [s6_compose._problem_lines([errs[0]])[0]],
                  "shot p1s8_a": [s6_compose._problem_lines([errs[1]])[0]]} and glob == []


def test_an_error_with_only_a_time_goes_to_the_shot_on_screen_and_runtime_ones_stay_global():
    errs = [_f("contrast_aa_failure", "div > span:nth-of-type(9)", "low", 7.5),
            _f("check_runtime_failure", "[data-composition-id]", "TypeError", 0.0)]
    by, glob = s6_compose._error_parts(errs, SHOTS, [], plan=APLAN, page="<html></html>")
    assert list(by) == ["shot p1s8_a"] and len(glob) == 1
    targets = s6_compose.fix_targets(by, glob, SHOTS)
    assert sorted(targets) == sorted(f"shot {s}" for s in SHOTS)          # a runtime crash: every shot
    by2, glob2 = s6_compose._error_parts(errs[:1], SHOTS, [], plan=APLAN)
    assert s6_compose.fix_targets(by2, glob2, SHOTS) == {"shot p1s8_a": by2["shot p1s8_a"]}


# ---------------------------------------------------------------- fonts and CSS mended in code
def test_font_shorthand_is_checked_and_repaired():
    css = '#a .b{font:900 300px/1 "Arial Black",Impact,sans-serif}'
    assert [p.split("'")[1] for p in composer.font_problems("x", css, "css")] == ["impact"]
    assert composer.repair_fonts(css, "css") == '#a .b{font:900 300px/1 "Arial Black", sans-serif}'
    html = '<div style="font:700 50px Baloo 2">x</div><svg><g font-family="Impact"/></svg>'
    fixed = composer.repair_fonts(html, "html")
    assert composer.font_problems("x", fixed, "html") == [] and 'style="font:700 50px ReelHead, ReelDeva, sans-serif"' in fixed
    js = ('el.style.font = "700 40px Mangal"; tl.set(x, {fontFamily: "Baloo 2, cursive"}); '
          'y.innerHTML = \'<b style="font-family:Impact">1</b>\'')
    fixed = composer.repair_fonts(js, "js")
    assert composer.font_problems("x", fixed, "js") == []
    assert '"700 40px ReelDeva, sans-serif"' in fixed and '"ReelHand, cursive"' in fixed and 'font-family:ReelHead' in fixed
    keep = '#a .e{font: inherit} #a .f{font-family: var(--x, Baloo)} #a .g{font:700 40px/1.1 "ReelHead",sans-serif !important}'
    assert composer.repair_fonts(keep, "css") == keep
    assert composer.repair_fonts('<div class="t">font-family: Baloo</div>', "html") == '<div class="t">font-family: Baloo</div>'


def test_shot_css_is_scoped_but_page_wide_and_other_shot_selectors_are_left_for_the_check():
    css = ".x{a:1} @media (min-width:1px){.y, #s1 .z{b:2}} html{c:3} #s2 .q{d:4} @keyframes k{from{e:0}} #s1-fgw .w{f:5}"
    out = composer.scope_css(css, "#s1")
    assert "#s1 .x{a:1}" in out and "#s1 .y, #s1 .z{b:2}" in out and "@keyframes k{from{e:0}}" in out
    assert "html{c:3}" in out and "#s2 .q{d:4}" in out and "#s1-fgw .w{f:5}" in out
    assert composer.scope_css("#s1 .x{a:1}", "#s1") == "#s1 .x{a:1}"
    part = {"props": "", "fg": "", "fx": "", "js": "", "css": ".cold{font:900 60px Impact} body{x:1}"}
    composer.tidy_part("shot", "p1s3_d", part)
    assert part["css"].startswith("#p1s3_d .cold{font:900 60px ReelHead")
    probs = composer.part_problems("shot", "p1s3_d", part, check_selectors=False)
    assert probs == ["shot p1s3_d css: scope selector 'body' under #p1s3_d"]
    st = composer.tidy_part("setting", "room", {"css": ".lamp{a:1}", "html": ""})
    assert st["css"] == ".set-room .lamp{a:1}"


def test_ask_part_mends_fonts_and_scope_before_the_check():
    class LLM1:
        def render_prompt(self, name, v):
            return name

        def ask(self, name, variables, **kw):
            d = {"props": "", "fg": "", "fx": "", "js": "", "css": '.n{font:900 80px "Impact"}', "notes": ""}
            kw["validate"](d)
            return d
    data, meta = s6_compose._ask_part(LLM1(), "s6_shot", {}, s6_compose.SHOT_SCHEMA, CFG, "shot", "s1",
                                      lambda k, p, d: composer.part_problems(k, p, d, check_selectors=False))
    assert data["css"] == "#s1 .n{font:900 80px ReelHead, ReelDeva, sans-serif}" and meta["attempts"] == 1


def test_qa_redo_gets_the_shots_real_css_and_replaces_it():
    creative = {"settings": [], "css": "#s1 .a{color:red}\n#s2 .b{color:blue}", "shots": [
        {"id": "s1", "props": "", "fg": "", "fx": "<i class='a'></i>", "js": ""}]}
    prev = s7_qa._part_of(creative, "shot s1")
    assert prev["css"] == "#s1 .a{color:red}" and prev["fx"] == "<i class='a'></i>"
    seen = {}

    def ask(llm, name, v, *a, **kw):
        seen.update(v)
        return {"props": "", "fg": "", "fx": "<i class='a'></i>", "js": "", "css": "#s1 .a{color:#1b130d}"}, {}
    orig = s7_qa.s6_compose._ask_part
    s7_qa.s6_compose._ask_part = ask
    try:
        out, done, failed = s7_qa.redo_parts(None, {}, "kit", copy.deepcopy(creative), {"shot s1": ["dark text"]})
    finally:
        s7_qa.s6_compose._ask_part = orig
    assert seen["previous"]["css"] == "#s1 .a{color:red}"
    assert "color:red" not in out["css"] and "#s1 .a{color:#1b130d}" in out["css"] and "#s2 .b{color:blue}" in out["css"]
