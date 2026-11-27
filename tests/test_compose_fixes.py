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
from reelgen.llm import LLM, LLMError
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
            who = variables.get("shot_id") or variables.get("setting_id") or variables.get("part")
            last = None
            for _attempt in range(2):           # like llm.ask: a rejected answer is retried once, then it gives up
                if kw["schema"] is s6_compose.SETTING_SCHEMA:
                    d = {"css": "", "html": "<svg/>", "notes": f"a{n}"}
                else:
                    d = {"props": "", "fg": "", "fx": "", "js": f"// answer {n}", "css": "", "notes": f"a{n}"}
                if who in s.answers:            # a scripted answer for this part (it may also raise)
                    d = s.answers[who](d, name)
                try:
                    kw["validate"](d)
                    return d
                except ValueError as e:
                    last = e
            raise LLMError(f"{name}: model output failed validation after 2 attempts: {last}")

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
    mod.part_problems = lambda kind, pid, part, **kw: s.problems(kind, pid, part)
    s.problems = lambda kind, pid, part: []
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


def test_the_part_the_last_check_still_blames_is_asked_afresh(job, stub):
    job.extra["compose_reuse"] = "auto"
    err = {"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-cam", "time": 5.0,
                                  "message": "kaput"}]}}
    stub.checks = [err, err, err]               # then the page passes with s2 plain
    s6_compose.run(job, CFG)
    assert [w["part"] for w in job.read_json("compose.json")["part_warnings"]] == ["shot s2"]
    assert not job.path("compose_parts/shot_s2.json").exists() and job.path("compose_parts/shot_s1.json").exists()
    stub.asks.clear()
    s6_compose.run(job, CFG)
    assert [a[1] for a in _model_calls(stub)] == ["s2"]


# ---------------------------------------------------------------- stills
def test_stills_are_taken_once_per_round(job, stub):
    s6_compose.run(job, {**CFG, "compose_stills": "always"})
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
    assert order == ["fix call", "stills r0"]     # the page that passed takes none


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


# ---------------------------------------------------------------- one bad part never stops the step
def _bad_js(d, name):
    return {**d, "js": "BAD " + d["js"]}


def _reject_bad(kind, pid, part):
    return [f"shot {pid} js: BAD code"] if "BAD" in (part.get("js") or "") else []


def test_a_shot_that_keeps_failing_its_check_plays_plain_and_the_step_finishes(job, stub):
    job.extra["compose_reuse"] = "auto"
    stub.answers["s2"] = _bad_js
    stub.problems = _reject_bad
    s6_compose.run(job, CFG)                                   # finishes: one shot never fails the step
    c = job.read_json("compose.json")
    assert [(w["part"], w["fallback"]) for w in c["part_warnings"]] == [("shot s2", "played plain")]
    assert "BAD code" in c["part_warnings"][0]["reason"] and c["warnings"][0]["code"] == "part_fallback"
    shots = {s["id"]: s for s in job.read_json("creative_r0.json")["shots"]}
    assert shots["s2"]["js"] == "" and shots["s2"]["fx"] == "" and shots["s1"]["js"].startswith("// answer")
    kept = json.loads(job.path(c["part_warnings"][0]["rejected"].removeprefix(f"work/{job.id}/")).read_text())
    assert kept["data"]["js"].startswith("BAD") and kept["problems"] == ["shot s2 js: BAD code"]
    assert job.path("composition/index.html").exists()
    assert not job.path("compose_parts/shot_s2.json").exists()      # a fallback is never reused: asked again
    stub.asks.clear()
    del stub.answers["s2"]
    s6_compose.run(job, CFG)
    assert [a[1] for a in _model_calls(stub)] == ["s2"]


def test_a_lookup_of_a_missing_class_gets_an_empty_stand_in_instead_of_plain(job, stub):
    js = ("var warm = k.el('.s2-warm');\nvar t = k.start;\nwhile (t < k.end) { tl.to(warm, {opacity: 0.2}, t); t += 0.5; }\n"
          "tl.fromTo(k.el('.s2-dust'), {opacity: 0}, {opacity: 1, duration: 1}, k.start);")
    stub.answers["s2"] = lambda d, name: {**d, "fx": '<div class="s2-dust"></div>', "js": js}

    def problems(kind, pid, part):
        if pid == "s2" and 'class="s2-warm"' not in (part.get("fx") or ""):
            return ["shot s2 js: k lookup '.s2-warm' finds nothing: .s2-warm is not in this shot's props/fg/fx markup "
                    "(add the element there, or drop the lookup)"]
        return []
    stub.problems = problems
    s6_compose.run(job, CFG)
    c = job.read_json("compose.json")
    # found nowhere: the stand-in would hide something the model meant to draw, so it is asked again first
    assert [w["part"] for w in c["part_warnings"]] == ["shot s2"] and "stand-ins" in c["part_warnings"][0]["fallback"]
    s2 = next(s for s in job.read_json("creative_r0.json")["shots"] if s["id"] == "s2")
    assert s2["js"] == js and s2["fx"] == '<div class="s2-dust"></div><i class="s2-warm" aria-hidden="true"></i>'


MISS = ("shot s2 js: k lookup '{0}' finds nothing: {0} is not in this shot's props/fg/fx markup "
        "(add the element there, or drop the lookup)")
JS_WARM = "var w = k.el('.s2-warm'); tl.to(w, {opacity: 0.2}, k.start);"


def _missing_problems(*lookups):
    """A part check that reports each looked-up class its fx lacks (and any extra problem in `extra`)."""
    def problems(kind, pid, part):
        if pid != "s2":
            return []
        fx = part.get("fx") or ""
        out = [MISS.format(l) for l in lookups if f'class="{l[1:]}"' not in fx]
        if "WRONG" in (part.get("js") or ""):
            out.append("shot s2 js: something else is wrong")
        return out
    return problems


def test_a_class_only_the_answers_css_styles_is_drawn_as_a_div_and_not_asked_again(job, stub):
    stub.answers["s2"] = lambda d, name: {**d, "js": JS_WARM, "css": ".s2-warm{opacity:.5}"}
    stub.problems = _missing_problems(".s2-warm")
    s6_compose.run(job, CFG)
    c = job.read_json("compose.json")
    w = c["part_warnings"][0]
    assert w["fallback"] == "mended" and w["part"] == "shot s2"
    assert w["reason"] == "Shot s2: added the missing element .s2-warm (it was styled but never drawn)"
    s2 = next(s for s in job.read_json("creative_r0.json")["shots"] if s["id"] == "s2")
    assert s2["fx"] == '<div class="s2-warm"></div>'
    assert len([a for a in stub.asks if a[1] == "s2"]) == 1
    assert job.path("compose_parts/shot_s2.json").exists()          # the mended answer is what is kept


def test_a_mended_part_is_reused_on_the_next_run(job, stub):
    stub.answers["s2"] = lambda d, name: {**d, "js": JS_WARM, "css": ".s2-warm{opacity:.5}"}
    stub.problems = _missing_problems(".s2-warm")
    s6_compose.write_shots(job, CFG)
    stub.asks.clear()
    s6_compose.write_shots(job, CFG)
    assert [a for a in stub.asks if a[1] == "s2"] == []
    assert job.read_json(s6_compose.SHOTS_FILE)["shots"]["s2"]["fx"].endswith('<div class="s2-warm"></div>')


def test_an_id_lookup_is_not_mended_but_retried(job, stub):
    def problems(kind, pid, part):
        return ["shot s2 js: k lookup '#glow' finds nothing: #glow is not in this shot's props/fg/fx markup (add)"] \
            if pid == "s2" else []
    stub.problems = problems
    s6_compose.run(job, CFG)
    assert len([a for a in stub.asks if a[1] == "s2"]) == 1          # (the stub counts asks, a retry is inside one)
    c = job.read_json("compose.json")
    assert [(w["part"], w["fallback"]) for w in c["part_warnings"]] == [("shot s2", "played plain")]


def test_mixed_problems_are_retried_not_mended():
    ok = lambda kind, pid, d: []  # noqa: E731
    probs = [MISS.format(".a"), "shot s2 js: something else is wrong"]
    assert s6_compose.mend_lookups("shot", "s2", {"fx": "", "js": "x"}, probs, ok) is None
    assert s6_compose.mend_lookups("shot", "s2", {"fx": ""}, [MISS.format("#a")], ok) is None
    assert s6_compose.mend_lookups("setting", "room", {"html": ""}, [MISS.format(".a")], ok) is None
    refuses = lambda kind, pid, d: ["still bad"]  # noqa: E731
    assert s6_compose.mend_lookups("shot", "s2", {"fx": ""}, [MISS.format(".a")], refuses) is None


def test_mend_lookups_names_what_it_added():
    ok = lambda kind, pid, d: []  # noqa: E731
    data, added = s6_compose.mend_lookups(
        "shot", "s2", {"fx": "<b/>", "css": "#s2 .a{x:1}"}, [MISS.format(".a"), MISS.format(".b")], ok)
    assert data["fx"] == '<b/><div class="a"></div><i class="b" aria-hidden="true"></i>'
    assert added == [{"class": ".a", "styled": True}, {"class": ".b", "styled": False}]
    assert s6_compose.mend_note("s2", added) == (
        "Shot s2: added the missing elements .a (it was styled but never drawn); .b (it was looked up but never "
        "drawn or styled, so an empty stand-in)")


def test_salvage_stubs_only_classes_and_falls_back_to_plain_otherwise():
    ok = lambda kind, pid, d: []  # noqa: E731
    miss = "shot s js: k lookup '{0}' finds nothing: {1} is not in this shot's props/fg/fx markup (add ...)"
    data, how = s6_compose.salvage_part("shot", "s", {"fx": "", "js": "x"}, [miss.format(".a .b", ".a, .b")], ok)
    assert how == "stubbed" and data["fx"] == '<i class="a" aria-hidden="true"><i class="b" aria-hidden="true"></i></i>'
    data, how = s6_compose.salvage_part("shot", "s", {"fx": "", "js": "x"}, [miss.format("#glow", "#glow")], ok)
    assert how == "plain" and data["js"] == "" and data["fx"] == ""
    data, how = s6_compose.salvage_part("shot", "s", {"js": "x"}, [miss.format(".a", ".a"), "shot s js: other"], ok)
    assert how == "plain"
    data, how = s6_compose.salvage_part("setting", "room", {"html": "<svg/>"}, ["anything"], ok)
    assert how == "plain" and data == {"css": "", "html": "", "notes": "plain (anything)"}


def test_a_call_that_fails_outright_plays_plain_but_a_model_that_cant_be_reached_fails(job, stub):
    def boom(d, name):
        raise LLMError("connection reset")
    stub.answers["s3"] = boom
    s6_compose.run(job, CFG)
    c = job.read_json("compose.json")
    assert [(w["part"], w["reason"]) for w in c["part_warnings"]] == [("shot s3", "connection reset")]
    for sid in ("forest", "s1", "s2"):
        stub.answers[sid] = boom
    job.extra["compose_reuse"] = "none"
    with pytest.raises(StageError, match="no part could be asked"):
        s6_compose.run(job, CFG)


def test_a_setting_that_keeps_failing_plays_plain(job, stub):
    stub.answers["forest"] = lambda d, name: {**d, "html": "BAD"}
    stub.problems = lambda kind, pid, part: ["setting forest html: BAD"] if part.get("html") == "BAD" else []
    s6_compose.run(job, CFG)
    c = job.read_json("compose.json")
    assert [w["part"] for w in c["part_warnings"]] == ["setting forest"]
    assert job.read_json("creative_r0.json")["settings"][0]["html"] == ""


def test_a_fix_call_that_fails_keeps_the_version_it_was_asked_to_fix(job, stub):
    err = {"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-cam", "time": 5.0,
                                  "message": "kaput"}]}}
    stub.checks = [err, OK]
    stub.answers["shot s2"] = _bad_js                        # the fix call ("part": "shot s2") keeps failing
    stub.problems = _reject_bad
    s6_compose.run(job, CFG)
    r1 = {s["id"]: s for s in job.read_json("creative_r1.json")["shots"]}
    r0 = {s["id"]: s for s in job.read_json("creative_r0.json")["shots"]}
    assert r1["s2"]["js"] == r0["s2"]["js"] and job.path("compose_parts/rejected/shot_s2.json").exists()


def test_a_worker_exception_is_one_parts_problem(job, stub):
    def crash(d, name):
        raise KeyError("oops")
    stub.answers["s1"] = crash
    s6_compose.run(job, CFG)
    assert [w["part"] for w in job.read_json("compose.json")["part_warnings"]] == ["shot s1"]


def test_a_plain_shot_assembles_on_a_real_job(tmp_path):
    from reelgen.config import ROOT, load_config
    if not (WORK / "lucknow-p1" / "job.json").exists():
        pytest.skip("needs work/lucknow-p1")
    fix = ROOT / "tests/fixtures"
    plan = json.loads((fix / "plan_sample.json").read_text())
    creative = json.loads((fix / "creative_sample.json").read_text())
    sid = creative["shots"][0]["id"]
    creative["shots"][0] = {"id": sid, **s6_compose.plain_part("shot", "test")}
    j = Job.load("lucknow-p1")
    out = composer.assemble(j, load_config(), plan, j.read_json("bible.json"), creative, tmp_path / "c")
    page = (out / "index.html").read_text()
    assert f'id="{sid}"' in page and f'"{sid}": function (tl, k) {{\n\n}}' in page


# ---------------------------------------------------------------- the shared prompt prefix
def _bare_llm():
    llm = LLM.__new__(LLM)        # render_prompt needs no backend
    llm.cfg = {}
    return llm


def test_prompt_split_shares_the_kit_and_story_and_keeps_the_text():
    llm = _bare_llm()
    base = {"kit": "KIT DOC", "story": "THE STORY", "style": "THE STYLE", "motion_rules": "M"}
    one = dict(base, characters=[], setting_html="", angle="a", props_library="{}", continues="no", shot={"id": "s1"},
               neighbours={}, captions=[], overlays="none", turns="[]", start=0, end=1, dur="1", shot_id="s1")
    two = dict(one, shot={"id": "s2"}, shot_id="s2", angle="b")
    s1, o1 = s6_compose.prompt_split(llm, "s6_shot", one)
    s2, o2 = s6_compose.prompt_split(llm, "s6_shot", two)
    assert s1 == s2 and "KIT DOC" in s1 and "THE STORY" in s1 and "THE STYLE" in s1 and '"s1"' not in s1
    assert s1 + o1 == llm.render_prompt("s6_shot", one) and o1.startswith("Characters in this shot")
    fs, fo = s6_compose.prompt_split(llm, "s6_fix_part", {"kit": "KIT DOC", "part": "shot s1", "problems": "p",
                                                           "previous": {}})
    assert "KIT DOC" in fs and "shot s1" not in fs and "shot s1" in fo
    ss, so = s6_compose.prompt_split(llm, "s6_setting", dict(base, setting={"id": "x"}, setting_id="x", shots=[]))
    assert "THE STYLE" in ss and ".set-x" not in ss and ss + so == llm.render_prompt(
        "s6_setting", dict(base, setting={"id": "x"}, setting_id="x", shots=[]))


def test_the_kits_own_faint_title_is_a_warning_not_an_error():
    """No part draws #label, so its contrast on a bright set must not start fix rounds or fail the page."""
    label = {"code": "contrast_aa_failure", "selector": "#label", "message": "Contrast is 2.26:1; WCAG AA requires 3:1."}
    card = {"code": "contrast_aa_failure", "selector": ".s2-card", "message": "Contrast is 2:1"}
    errors, warnings = s6_compose.kit_advisories([label, card], [{"code": "w"}])
    assert errors == [card] and warnings == [{"code": "w"}, label]
    assert s6_compose.kit_advisories([], []) == ([], [])
