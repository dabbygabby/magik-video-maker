import copy
import json
import re

import pytest

from reelgen import composer, render
from reelgen.config import ROOT, load_config
from reelgen.job import Job

FIX = ROOT / "tests/fixtures"
PLAN = json.loads((FIX / "plan_sample.json").read_text())
CREATIVE = json.loads((FIX / "creative_sample.json").read_text())


def _env(values, fps=30):
    return {"fps": fps, "values": values}


def test_mouth_tracks_closed_outside_follows_inside():
    plan = {"fps": 30, "shots": [{"id": "a", "start": 1.0, "end": 3.0, "characters": [
        {"id": "x", "speaking": [{"start": 1.5, "end": 2.0}]}, {"id": "y", "speaking": []}]}]}
    values = [0.0] * 90
    for i in range(45, 60):       # 1.5-2.0 s loud
        values[i] = 0.9
    tr = composer.mouth_tracks(plan, _env(values))["a"]
    assert tr["y"] == [[1.0, 0]]
    assert tr["x"][0] == [1.0, 0]
    assert [1.5, 2] in tr["x"] and tr["x"][-1] == [2.0, 0]
    assert all(1.0 <= t <= 2.0 for t, _ in tr["x"])


def test_mouth_tracks_fixture_real_envelope():
    job = Job.load("lucknow-p1")
    tr = composer.mouth_tracks(PLAN, job.read_json("envelope.json"))
    assert tr["s2"]["mohit"] == [[4.0, 0]]
    s1 = tr["s1"]["mohit"]
    assert s1[0] == [0.0, 0] and s1[-1][1] == 0 and s1[-1][0] <= 3.6
    assert any(s == 2 for _, s in s1)


def test_blink_times_seeded_and_bounded():
    a = composer.blink_times("s1", "mohit", 0.0, 30.0)
    assert a == composer.blink_times("s1", "mohit", 0.0, 30.0)
    assert a != composer.blink_times("s2", "mohit", 0.0, 30.0)
    assert a and all(0.0 <= t < 29.7 for t in a)
    gaps = [b - x for x, b in zip(a, a[1:])]
    assert gaps and all(1.99 <= g <= 5.01 for g in gaps)
    assert all(4 <= t <= 7 for t in composer.blink_times("q", "c", 4.0, 7.0))


def test_static_problems_fixture_clean():
    assert composer.static_problems(CREATIVE, PLAN) == []


def _with(**shot0):
    c = copy.deepcopy(CREATIVE)
    c["shots"][0].update(shot0)
    return c


@pytest.mark.parametrize("field,text,needle", [
    ("js", "var r = Math.random();", "Math.random"),
    ("js", "var d = Date.now();", "Date"),
    ("js", "setTimeout(function(){}, 5);", "setTimeout"),
    ("js", "setInterval(f, 5);", "setInterval"),
    ("js", "requestAnimationFrame(f);", "requestAnimationFrame"),
    ("js", "fetch('a');", "fetch("),
    ("js", "new XMLHttpRequest();", "XMLHttpRequest"),
    ("js", "eval('1');", "eval("),
    ("js", "var f = new Function('1');", "new Function"),
    ("js", "tl.to('.a', {x: 1, repeat: -1});", "repeat: -1"),
    ("js", "var u = 'https://x.y';", "http"),
    ("js", "tl.to('.flip', {x: 1});", ".flip"),
    ("js", "tl.to('#captions', {x: 1});", "#captions"),
    ("js", "tl.to('.cam', {x: 1});", ".cam"),
    ("js", "tl.to(k.cam, {x: 1});", "k.cam"),
    ("props", '<img src="a.png">', "<img>"),
    ("props", '<div onclick="x()"></div>', "on*="),
    ("fg", "<svg><text>hi</text></svg>", "<text>"),
    ("fg", '<div style="background:url(a.png)"></div>', "url("),
    ("fg", "<script>1</script>", "<script>"),
    ("fg", "<iframe></iframe>", "<iframe>"),
])
def test_static_problems_catches(field, text, needle):
    probs = composer.static_problems(_with(**{field: text}), PLAN)
    assert any(needle in p for p in probs), probs


def test_static_problems_url_hash_ok_and_css_banned():
    assert composer.static_problems(_with(fg='<rect fill="url(#g)"/>'), PLAN) == []
    c = copy.deepcopy(CREATIVE)
    c["settings"][0]["css"] += " @import 'x.css';"
    assert any("@import" in p for p in composer.static_problems(c, PLAN))


def test_static_problems_settings_and_shot_ids():
    c = copy.deepcopy(CREATIVE)
    c["settings"] = c["settings"][:1]
    c["settings"].append({"id": "extra", "css": "", "html": ""})
    c["shots"] = c["shots"][:3] + [{"id": "s9", "props": "", "fg": "", "js": ""}]
    probs = "\n".join(composer.static_problems(c, PLAN))
    assert "forest_edge_path" in probs and "extra" in probs
    assert "'s4'" in probs and "'s9'" in probs


def test_static_problems_css_scoping():
    c = copy.deepcopy(CREATIVE)
    c["settings"][0]["css"] += " .loose { color: red }"
    c["css"] = "body { margin: 0 } #s1 .a { color: red } .set-dream_forest .b { color: red }"
    probs = composer.static_problems(c, PLAN)
    assert any(".loose" in p for p in probs)
    assert any("'body'" in p for p in probs)
    assert not any("#s1 .a" in p for p in probs)


def test_part_problems_clean_fixture_parts():
    for st in CREATIVE["settings"]:
        assert composer.part_problems("setting", st["id"], st) == []
    for sh in CREATIVE["shots"]:
        assert composer.part_problems("shot", sh["id"], sh) == []


def test_part_problems_shot():
    bad = {"props": "<img src='a'>", "fg": "", "js": "Math.random(); tl.to('.cam',{x:1});",
           "css": "#s1 .ok{} .loose{}"}
    probs = "\n".join(composer.part_problems("shot", "s1", bad))
    assert "shot s1 props" in probs and "<img>" in probs
    assert "Math.random" in probs and ".cam" in probs
    assert "'.loose'" in probs and "#s1 .ok" not in probs
    assert any(p.startswith("shot s1 js: syntax error")
               for p in composer.part_problems("shot", "s1", {"js": "tl.to(;"}))
    assert any("'#s10 .a'" in p for p in composer.part_problems("shot", "s1", {"css": "#s10 .a{}"}))


def test_part_problems_setting():
    probs = composer.part_problems("setting", "dream_forest", {
        "html": "<svg><text>x</text></svg>", "css": ".set-dream_forest .a{} .set-other .b{} .c{}"})
    j = "\n".join(probs)
    assert "setting 'dream_forest' html" in j and "<text>" in j
    assert "'.set-other .b'" in j and "'.c'" in j and "'.set-dream_forest .a'" not in j
    with pytest.raises(ValueError):
        composer.part_problems("nope", "x", {})


def test_static_problems_js_syntax_error_names_shot():
    probs = composer.static_problems(_with(js="tl.to(k.el('.a'), {x: 1;"), PLAN)
    assert any(p.startswith("shot s1 js: syntax error") for p in probs), probs


@pytest.fixture(scope="module")
def assembled(tmp_path_factory):
    out = tmp_path_factory.mktemp("proj") / "composition"
    job = Job.load("lucknow-p1")
    composer.assemble(job, load_config(), PLAN, job.read_json("bible.json"), CREATIVE, out)
    return out


def test_assemble_files_and_html(assembled):
    for f in ("index.html", "assets/audio.wav", "assets/vendor/gsap.min.js", "assets/kit/kit.js",
              "assets/textures/grain.png", "assets/fonts/Poppins-ExtraBold.ttf", "assets/fonts/NotoSansDevanagari.ttf"):
        assert (assembled / f).exists(), f
    assert (assembled / "assets/textures/grain.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    html = (assembled / "index.html").read_text()
    for s in PLAN["shots"]:
        assert f'id="{s["id"]}"' in html and f'id="{s["id"]}-cam"' in html
        for c in s["characters"]:
            assert f'id="{s["id"]}-{c["id"]}"' in html
            assert f'id="{s["id"]}-{c["id"]}-mouth-open"' in html
    for c in PLAN["captions"]:
        assert f'id="{c["id"]}"' in html
    assert 'window.__timelines["main"] = tl' in html
    assert "Math.random(" not in html
    assert "http" not in html.replace("http://www.w3.org/2000/svg", "")
    assert 'class="em"' in html
    assert html.index("assets/kit/kit.js") < html.index("window.REEL =") < html.index("window.REEL_SHOTS") < html.index("kit.build")


def test_assemble_deterministic(tmp_path):
    job = Job.load("lucknow-p1")
    cfg, bible = load_config(), job.read_json("bible.json")
    a = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "a")
    b = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "b")
    assert (a / "index.html").read_text() == (b / "index.html").read_text()
    assert (a / "assets/textures/grain.png").read_bytes() == (b / "assets/textures/grain.png").read_bytes()


@pytest.mark.render
def test_assembled_fixture_passes_check(assembled):
    errs, warns = render.findings(render.check(load_config(), assembled))
    assert errs == []
    assert not [w for w in warns if w["code"] == "outside_safe_zone"]


def _shot_probs(js):
    return composer.part_problems("shot", "s1", {"props": "", "fg": "", "js": js})


@pytest.mark.parametrize("js", [
    "tl.to(k.actor('a'),{y:-400,duration:1},k.start);",
    "tl.to(k.actor('a'),{x:300,duration:1},k.start);",
    "var acts=k.all('.actor');for(var i=0;i<acts.length;i++){tl.to(acts[i],{y:'-=560',duration:0.01},k.start);}",
    "tl.fromTo(k.el('.actor'),{x:0},{x:200,duration:1},k.start);",
    "var a=k.actor('mohit');tl.to(a,{y:'+=150',duration:1},k.start);",
])
def test_part_problems_blocks_big_actor_moves(js):
    probs = _shot_probs(js)
    assert any("move characters in the plan, not in choreography" in p and "±120" in p for p in probs), probs


@pytest.mark.parametrize("js", [
    "tl.to(k.actor('a'),{x:'+=40',y:'-=100',duration:.5},k.start);",
    "tl.to(k.actor('a'),{x:-120,duration:.5},k.start);",
    "tl.to(k.el('.dust'),{y:-900,duration:1},k.start);",
    "tl.to(k.part('a','arm-l'),{rotation:-60,y:-300,duration:1},k.start);",
    "tl.fromTo(k.actor('a'),{x:0},{x:100,duration:1},k.start);",
])
def test_part_problems_allows_small_or_non_actor_moves(js):
    assert not [p for p in _shot_probs(js) if "move characters" in p]
