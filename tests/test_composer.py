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
    assert composer.static_problems(_with(fg='<rect class="leaf" fill="url(#g)"/>'), PLAN) == []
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
        ctx = composer.shot_context(PLAN, CREATIVE["settings"], sh["id"])
        assert composer.part_problems("shot", sh["id"], sh, **ctx) == []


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
              "assets/textures/grain.png", "assets/fonts/BricolageGrotesque.ttf", "assets/fonts/NotoSansDevanagari.ttf",
              "assets/fonts/Caveat.ttf", "assets/kit/kit_motion.js"):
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
    assert 'class="w em"><i></i>' in html and 'class="w"' in html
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


# ---------------------------------------------------------------- poses
LYING_SVG = FIX / "lying_character.svg"


def _reel(html):
    m = re.search(r"window\.REEL = (\{.*?\});</script>", html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def _pose_plan_and_bible():
    job = Job.load("lucknow-p1")
    bible = job.read_json("bible.json")
    bible["characters"][0]["poses"] = {"lying": {
        "svg": str(LYING_SVG), "viewbox": [900, 600], "ground": [450, 560],
        "rig": {"head_bbox": [85, 295, 230, 250], "bbox": [85, 295, 700, 270]}}}
    plan = copy.deepcopy(PLAN)
    c = plan["shots"][0]["characters"][0]
    assert c["id"] == "mohit"
    c.update(pose="lying", x=0.5, y=0.5, scale=1.0, facing="right")
    return job, bible, plan


def test_assemble_places_lying_actor_with_its_own_box(tmp_path):
    job, bible, plan = _pose_plan_and_bible()
    out = composer.assemble(job, load_config(), plan, bible, CREATIVE, tmp_path / "c")
    html = (out / "index.html").read_text()
    m = re.search(r'<div id="s1-mohit" class="actor[^"]*" style="([^"]*)"', html)
    style = dict(kv.split(":") for kv in m.group(1).rstrip(";").split(";"))
    # ground point (450, 560) of the 900x600 box lands on x*W, y*H: left = 540 - 450, top = 960 - 560
    assert style == {"left": "90.0px", "top": "400.0px", "width": "900.0px", "height": "600.0px"}
    # the lying drawing is the one inlined (it has a viewBox of 900x600), the standing one is untouched
    assert 'viewBox="0 0 900 600"' in html.split('id="s1-mohit"')[1].split('id="s2"')[0]
    s2 = re.search(r'<div id="s2-mohit" class="actor[^"]*" style="([^"]*)"', html).group(1)
    assert "width:600.0px;height:900.0px" in s2.replace(" ", "")


def test_assemble_flip_mirrors_about_the_ground_point(tmp_path):
    job, bible, plan = _pose_plan_and_bible()
    plan["shots"][0]["characters"][0]["facing"] = "left"
    html = (composer.assemble(job, load_config(), plan, bible, CREATIVE, tmp_path / "c") / "index.html").read_text()
    assert 'class="flip left" style="transform-origin:450.0px 50%"' in html


def test_assemble_pivots_per_shot_and_pose(tmp_path):
    job, bible, plan = _pose_plan_and_bible()
    html = (composer.assemble(job, load_config(), plan, bible, CREATIVE, tmp_path / "c") / "index.html").read_text()
    piv = _reel(html)["pivots"]
    assert set(piv) == {s["id"] for s in plan["shots"]}                     # keyed by shot id first
    assert piv["s1"]["mohit"]["body"] == [450, 560] and piv["s1"]["mohit"]["head"] == [310, 450]
    assert piv["s2"]["mohit"]["body"] == [300, 880]                          # standing in the next shot
    assert piv["s2"]["mohit"] != piv["s1"]["mohit"]
    assert "tall_figure" in piv["s2"] and "tall_figure" not in piv["s1"]


def test_assemble_unknown_pose_is_a_clear_error(tmp_path):
    job, bible, plan = _pose_plan_and_bible()
    plan["shots"][0]["characters"][0]["pose"] = "sitting"
    with pytest.raises(composer.StageError, match="pose 'sitting'"):
        composer.assemble(job, load_config(), plan, bible, CREATIVE, tmp_path / "c")


def test_kit_reads_pivots_per_shot_with_old_shape_fallback():
    js = (ROOT / "assets/kit/kit.js").read_text()
    assert "function pivotOf(REEL, sid, cid, p)" in js
    assert "P[sid] && P[sid][cid]) || P[cid]" in js                           # per-shot first, old per-character after
    assert js.count("pivotOf(REEL,") == 4                                     # definition, makeAct pivot, breathing body pivot, idle sway pivot
    assert "REEL.pivots[cid]" not in js


def test_kit_pivot_lookup_in_node():
    """Run the kit's own lookup against both REEL shapes (extracted from the source, no DOM needed)."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = (ROOT / "assets/kit/kit.js").read_text()
    fn = re.search(r"function pivotOf\(REEL, sid, cid, p\) \{.*?\n  \}", js, re.S).group(0)
    script = fn + """
    const a = {pivots: {s1: {mo: {head: [1, 2]}}, s2: {mo: {head: [3, 4]}}}};
    const old = {pivots: {mo: {head: [5, 6]}}};
    console.log(JSON.stringify([pivotOf(a, "s1", "mo", "head"), pivotOf(a, "s2", "mo", "head"),
      pivotOf(old, "s1", "mo", "head"), pivotOf({}, "s1", "mo", "head"), pivotOf(a, "s1", "zz", "head")]));
    """
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert json.loads(r.stdout) == [[1, 2], [3, 4], [5, 6], None, None]


# ================================================================ kit v2
import json as _json
import shutil as _shutil
import subprocess as _subprocess
from html.parser import HTMLParser

V2 = FIX / "v2"
PLAN2 = _json.loads((V2 / "plan_v2.json").read_text())


def v2_bible(job):
    """The job's bible plus the fixture hero (front / three_quarter / kneeling), props and set angles."""
    b = job.read_json("bible.json")
    s = _json.loads((V2 / "bible_snippet.json").read_text())

    def absu(e):
        e["svg"] = str(V2 / e["svg"])

    for c in s["characters"]:
        absu(c)
        for v in list(c["views"].values()) + list(c["poses"].values()):
            absu(v)
    for p in s["props"].values():
        absu(p)
    for st in s["settings"]:
        for a in st["angles"].values():
            absu(a)
    b["characters"] += s["characters"]
    b["props"] = s["props"]
    b["settings"] += s["settings"]
    return b


def creative2(plan=PLAN2):
    return {"settings": [{"id": "pasture", "css": "", "html": ""}],
            "shots": [{"id": s["id"], "props": "", "fg": "", "fx": "", "js": ""} for s in plan["shots"]]}


class _Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []

    @property
    def id(self):
        return self.attrs.get("id")

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()

    def classes(self):
        return (self.attrs.get("class") or "").split()

    def within(self, other):
        n = self.parent
        while n is not None:
            if n is other:
                return True
            n = n.parent
        return False


class _Tree(HTMLParser):
    VOID = {"meta", "link", "br", "img", "hr", "input"}

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#doc", [], None)
        self.cur = self.root
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        n = _Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in self.VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(_Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def by_id(self):
        return {n.id: n for n in self.root.walk() if n.id}


@pytest.fixture(scope="module")
def v2(tmp_path_factory):
    out = tmp_path_factory.mktemp("v2proj") / "composition"
    job = Job.load("lucknow-p1")
    composer.assemble(job, load_config(), PLAN2, v2_bible(job), creative2(), out)
    html = (out / "index.html").read_text()
    t = _Tree(html)
    return {"out": out, "html": html, "tree": t, "ids": t.by_id(), "reel": _reel(html)}


def _child_classes(node):
    return [c.classes()[0] if c.classes() else c.tag for c in node.kids]


def test_v2_layers_in_order(v2):
    cam = v2["ids"]["s2-cam"]
    kinds = _child_classes(cam)
    assert kinds == ["probe", "set", "props", "actors", "fx", "fg-set", "fg"], kinds
    assert "set-angle" in cam.kids[1].classes() and "fg-edge" in cam.kids[-1].classes()
    # angle shots have no creative set markup: the angle svg is the background (sized 1296x2304 by CSS)
    assert 'id="s2-bg-sky"' in v2["html"] and 'id="s2-fr-fg-left"' in v2["html"]


def test_v2_angle_layers_split_back_and_front(v2):
    ids = v2["ids"]
    for g in ("sky", "far", "mid", "ground"):
        assert "display" not in ids[f"s1-bg-{g}"].attrs
        assert ids[f"s1-fr-{g}"].attrs.get("display") == "none"
    for g in ("fg-left", "fg-right"):
        assert ids[f"s1-bg-{g}"].attrs.get("display") == "none"
        assert "display" not in ids[f"s1-fr-{g}"].attrs
    # the two copies of a shot's angle never share an id, nor do two shots
    assert 'id="s1-bg-skyg"' in v2["html"] and 'id="s1-fr-skyg"' in v2["html"]
    all_ids = [n.id for n in v2["tree"].root.walk() if n.id]
    assert len(all_ids) == len(set(all_ids))
    # reverse angle for s2, wide for s1
    assert "#1d2a36" in v2["html"] and "#3a2418" in v2["html"]


def test_v2_held_prop_inside_the_arm_group(v2):
    ids = v2["ids"]
    for host in ("s1", "s2", "s5"):
        held = ids[f"{host}-prop-phone"]
        assert held.within(ids[f"{host}-hero-arm-r"]), host
        assert not held.within(ids[f"{host}-hero-arm-l"])
        assert f"{host}-prop-phone-anchor-beam" in ids and f"{host}-prop-phone-anchor-grip" in ids
    # the grip lands on the arm's data-hand point (387,655): x = 387 - 45*0.9, y = 655 - 105*0.9
    nested = next(n for n in ids["s1-prop-phone"].kids if n.tag == "svg")
    assert float(nested.attrs["x"]) == pytest.approx(387 - 45 * 0.9, abs=0.01)
    assert float(nested.attrs["y"]) == pytest.approx(655 - 105 * 0.9, abs=0.01)
    assert float(nested.attrs["width"]) == pytest.approx(90 * 0.9)
    # a held prop is not also a ground prop
    assert "prop" not in ids["s1-prop-phone"].classes()


def test_v2_held_prop_in_every_drawing_with_own_ids(v2):
    ids = v2["ids"]
    # s2's hero has three drawings (front, three-quarter facing left, kneeling): each holds its own phone copy
    for suffix in ("", "-v1", "-v2"):
        assert f"s2-prop-phone{suffix}" in ids, suffix
    assert ids["s2-prop-phone-v1"].within(ids["s2-hero-v1-arm-r"])
    assert ids["s2-prop-phone-v2"].within(ids["s2-hero-v2-arm-r"])


def test_v2_depth_order_by_ground_y(v2):
    ids = v2["ids"]
    for host, order in (("s1", ["s1-prop-cow", "s1-hero"]), ("s2", ["s2-prop-cow", "s2-hero"])):
        actors = ids[host + "-cam"].kids[[c.classes()[0] if c.classes() else "" for c in ids[host + "-cam"].kids].index("actors")]
        assert [c.id for c in actors.kids] == order       # cow (farther, smaller y) is drawn first
    cow = ids["s1-prop-cow"]
    assert "left" in cow.kids[0].classes() and "tail" not in cow.id
    assert "s1-prop-cow-tail" in ids and "s1-prop-cow-head" in ids


def test_v2_continuous_shots_are_merged(v2):
    ids, reel = v2["ids"], v2["reel"]
    assert "s3" not in ids and "s4" not in ids and "s3-cam" not in ids
    assert reel["hosts"] == {"s3": "s2", "s4": "s2"}
    assert float(ids["s2"].attrs["data-start"]) == 3.0
    # the merged group runs 3.0 .. 14.0, plus 0.35 s overlap for the whip pan into s5
    assert float(ids["s2"].attrs["data-duration"]) == pytest.approx(11.35)
    ev = reel["actors"]["s2"]["hero"]["events"]
    assert [(e["t"], e["kind"]) for e in ev] == [(8.0, "turn"), (11.2, "pose_to")]
    vs = reel["actors"]["s2"]["hero"]["variants"]
    assert [(v["view"], v["pose"], v["facing"]) for v in vs] == [
        ("front", "standing", "right"), ("three_quarter", "standing", "left"), ("three_quarter", "kneeling", "left")]
    # the three-quarter drawing (cheek patch) is the one in the second .var
    var1 = ids["s2-hero-v1-var"]
    assert "#d0907a" in v2["html"].split('id="s2-hero-v1-var"')[1].split('id="s2-hero-v2-var"')[0]
    assert var1.attrs["style"].endswith("opacity:0") and "style" not in ids["s2-hero-var"].attrs


def test_v2_tracks_alternate_and_overlap(v2):
    ids, reel = v2["ids"], v2["reel"]
    host_ids = ["s1", "s2", "s5", "s6", "s7", "s8"]
    assert [ids[h].attrs["data-track-index"] for h in host_ids] == ["1", "2", "1", "2", "1", "2"]
    spans = {h: (float(ids[h].attrs["data-start"]), float(ids[h].attrs["data-start"]) + float(ids[h].attrs["data-duration"]))
             for h in host_ids}
    # each clip is extended by the overlap of the transition into the next group
    assert spans["s1"][1] == pytest.approx(3.6)       # cross_dissolve 0.6
    assert spans["s2"][1] == pytest.approx(14.35)     # whip_pan 0.35
    assert spans["s5"][1] == pytest.approx(18.5)      # zoom_through 0.5
    assert spans["s6"][1] == pytest.approx(20.5)      # flash: no overlap
    assert spans["s7"][1] == pytest.approx(23.0)      # dip_to_black: no overlap
    assert spans["s8"][1] == pytest.approx(26.0)
    for a, b in zip(host_ids, host_ids[1:]):
        if spans[a][1] > spans[b][0]:                 # overlapping clips are on different tracks
            assert ids[a].attrs["data-track-index"] != ids[b].attrs["data-track-index"]
    assert {h: (t["type"], t["dur"], t["overlap"], t["from"]) for h, t in reel["trans"].items()} == {
        "s2": ("cross_dissolve", 0.6, 0.6, "s1"), "s5": ("whip_pan", 0.35, 0.35, "s2"),
        "s6": ("zoom_through", 0.5, 0.5, "s5"), "s7": ("flash", 0.15, 0.0, "s6"),
        "s8": ("dip_to_black", 0.6, 0.0, "s7")}
    assert ids["captions"].attrs["data-track-index"] == "3"      # off the shots' tracks
    assert "flash" in ids


def test_v2_anchors_and_prop_pivots_exposed(v2):
    rp = v2["reel"]["props"]["s2"]
    assert rp["phone"]["held_by"] == "hero" and {"beam", "grip"} <= set(rp["phone"]["anchors"])
    assert rp["cow"]["pivots"]["tail"] == [84, 190]
    assert v2["reel"]["actors"]["s1"]["hero"]["variants"][0]["pivots"]["leg-l"] == [271, 640]


def test_v2_actors_have_legs_and_hand_points(v2):
    ids = v2["ids"]
    assert "s2-hero-leg-l" in ids and "s2-hero-leg-r" in ids
    assert v2["html"].count("data-hand=") >= 2


def test_v2_walk_target_is_in_the_reel_plan(v2):
    hero = [c for c in v2["reel"]["plan"]["shots"][1]["characters"] if c["id"] == "hero"][0]
    assert hero["actions"][0] == {"do": "walk_to", "x": 0.6, "y": 0.8, "t": 3.6, "dur": 2.0}
    assert v2["reel"]["actors"]["s2"]["hero"]["start"] == [0.25, 0.8]


def test_v2_fg_clip_and_creative_layer_order(tmp_path):
    job = Job.load("lucknow-p1")
    cre = creative2()
    cre["shots"][0].update(props='<i id="pp"></i>', fg='<i id="ff"></i>', fx='<i id="xx"></i>')
    html = (composer.assemble(job, load_config(), PLAN2, v2_bible(job), cre, tmp_path / "c") / "index.html").read_text()
    t = _Tree(html)
    ids = t.by_id()
    kids = _child_classes(ids["s1-cam"])
    assert kids.index("props") < kids.index("actors") < kids.index("fx") < kids.index("fg-set") < kids.index("fg")
    assert ids["s1-pp"].within(ids["s1-cam"].kids[kids.index("props")])
    assert ids["s1-xx"].within(ids["s1-cam"].kids[kids.index("fx")])
    assert "fg-edge" in ids["s1-cam"].kids[kids.index("fg")].classes()
    assert "clip-path:polygon(0% 0%,18% 0%" in html


def test_v2_creative_markup_of_continuous_shots_is_wrapped_and_css_expanded(tmp_path):
    job = Job.load("lucknow-p1")
    cre = creative2()
    cre["shots"][2].update(fx='<i class="glow"></i>', props='<i class="rock"></i>')
    cre["css"] = "#s3 .glow { opacity: .5 } #s1 .a { color: red }"
    html = (composer.assemble(job, load_config(), PLAN2, v2_bible(job), cre, tmp_path / "c") / "index.html").read_text()
    ids = _Tree(html).by_id()
    assert ids["s3-fxw"].within(ids["s2-cam"]) and ids["s3"].within(ids["s2-cam"])   # wrappers inside the host's DOM
    assert "#s3 .glow, #s3-fgw .glow, #s3-fxw .glow" in html
    assert "#s1 .a" in html


def test_v2_missing_held_by_is_a_clear_error(tmp_path):
    job = Job.load("lucknow-p1")
    plan = copy.deepcopy(PLAN2)
    plan["shots"][0]["props"][0]["held_by"] = "nobody"
    with pytest.raises(composer.StageError, match="nobody"):
        composer.assemble(job, load_config(), plan, v2_bible(job), creative2(plan), tmp_path / "c")


def test_v1_plan_has_no_v2_dom_or_reel_keys(assembled):
    html = (assembled / "index.html").read_text()
    reel = _reel(html)
    assert not ({"hosts", "trans", "actors", "props"} & set(reel))
    for marker in ('class="var"', 'class="fx"', 'class="fg-set"', 'class="probe"', 'id="flash"', "fg-edge\""):
        assert marker not in html, marker
    assert html.count('data-track-index="1"') == len(PLAN["shots"])
    assert 'id="captions" class="clip" data-start="0" data-duration="30.0" data-track-index="2"' in html
    # creative props stay in front of the actors in v1, exactly as before
    assert html.index('class="actors"') < html.index('class="props"') < html.index('class="fg"')


def test_shot_groups_normalisation():
    plan = {"shots": [
        {"id": "a", "start": 0, "end": 2, "setting": "x", "angle": "w"},
        {"id": "b", "start": 2, "end": 4, "setting": "x", "angle": "w", "transition_in": "continuous"},
        {"id": "c", "start": 4, "end": 6, "setting": "x", "angle": "r", "transition_in": "continuous"},   # angle differs: a cut
        {"id": "d", "start": 6, "end": 8, "setting": "x", "angle": "r", "transition_in": "bogus"},          # unknown: a cut
        {"id": "e", "start": 8, "end": 10, "setting": "x", "angle": "r", "transition_in": "fade"},          # alias
        {"id": "f", "start": 10, "end": 12, "setting": "x", "angle": "r"}]}                                  # legacy
    g = composer.shot_groups(plan)
    assert [[s["id"] for s in x["shots"]] for x in g] == [["a", "b"], ["c"], ["d"], ["e"], ["f"]]
    assert [x["in"] for x in g] == [None, "cut", "cut", "cross_dissolve", None]
    assert [x["clip_end"] for x in g] == [4, 6, 8.6, 10, 12]      # e's dissolve extends d; f is legacy


def test_actor_plan_implicit_swaps_from_later_shots():
    shots = [{"id": "a", "start": 0, "end": 2, "characters": [{"id": "h", "facing": "right"}]},
             {"id": "b", "start": 2, "end": 4, "characters": [{"id": "h", "facing": "left", "pose": "sitting",
              "actions": [{"do": "turn", "facing": "right", "t": 3.0}]}]}]
    ap = composer.actor_plan(shots)["h"]
    assert ap["variants"] == [("front", "standing", "right"), ("front", "sitting", "left"), ("front", "sitting", "right")]
    assert [(e["t"], e["from"], e["to"], e["kind"]) for e in ap["events"]] == [(2, 0, 1, "pose_to"), (3.0, 1, 2, "turn")]


def test_insert_into_group_handles_nesting_and_self_closing():
    svg = '<svg><g id="a" x="1"><g><path/></g><g id="b"/></g><g id="c"></g></svg>'
    out, ok = composer._insert_into_group(svg, "a", "<X/>")
    assert ok and out == '<svg><g id="a" x="1"><g><path/></g><g id="b"/><X/></g><g id="c"></g></svg>'
    out, ok = composer._insert_into_group('<svg><g id="b"/></svg>', "b", "<X/>")
    assert ok and out == '<svg><g id="b"><X/></g></svg>'
    assert composer._insert_into_group(svg, "zz", "<X/>") == (svg, False)


# ---------------------------------------------------------------- kit.js in node (fake gsap timeline recorder)
HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const calls = [];
const rect = spec.rects || {};
const els = {};
function el(id) {
  if (!els[id]) els[id] = { id: id, querySelector: () => el(id + "|q"), querySelectorAll: () => [],
    getBoundingClientRect: () => rect[id] || { left: 0, top: 0, width: 100, height: 100 } };
  return els[id];
}
const requested = [];
const document = { getElementById: (id) => { requested.push(id); return (spec.missing || []).includes(id) ? null : el(id); }, querySelectorAll: () => [] };
let now = 0;
const tl = {};
for (const m of ["fromTo", "to", "set", "from"]) tl[m] = function (target, a, b, c) {
  const id = typeof target === "string" ? target : target && target.id;
  calls.push(m === "fromTo" ? { m, id, from: a, to: b, t: c } : { m, id, to: a, t: b });
  return tl;
};
tl.time = function (t) { if (t === undefined) return now; calls.push({ m: "time", t }); now = t; return tl; };
const win = {};
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document, console });
const shotsFns = {};
for (const [sid, body] of Object.entries(spec.js || {})) shotsFns[sid] = new Function("tl", "k", body);
win.kit.build(tl, spec.reel, shotsFns);
process.stdout.write(JSON.stringify({ calls, requested }));
"""


class _Calls(list):
    requested: list


def run_kit(reel, js=None, rects=None, missing=None):
    if not _shutil.which("node"):
        pytest.skip("node not installed")
    spec = {"kit": str(ROOT / "assets/kit/kit.js"), "reel": reel, "js": js or {}, "rects": rects or {}, "missing": missing or []}
    r = _subprocess.run(["node", "-e", HARNESS], input=_json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = _json.loads(r.stdout)
    calls = _Calls(out["calls"])
    calls.requested = out["requested"]
    return calls


def _mini_reel(shots, trans=None, hosts=None, actors=None, props=None, plan_extra=None):
    reel = {"plan": {"duration": 30, "shots": shots, "captions": [], **(plan_extra or {})}, "mouths": {}, "blinks": {},
            "palette": {}, "pivots": {}}
    if actors is not None:
        reel.update(actors=actors, hosts=hosts or {}, trans=trans or {}, props=props or {})
    return reel


def _hero_info(variants=None, events=None, start=(0.25, 0.8), legs=True):
    piv = {"body": [300, 880], "head": [300, 350], "arm-l": [242, 382], "arm-r": [358, 382]}
    if legs:
        piv.update({"leg-l": [271, 640], "leg-r": [329, 640]})
    vs = variants or [{"id": "s1-hero", "view": "front", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv}]
    return {"start": list(start), "scale": 1.0, "appear": 0, "events": events or [], "variants": vs}


def _tw(calls, id=None, m=None):
    return [c for c in calls if (id is None or c.get("id") == id) and (m is None or c["m"] == m)]


def test_kit_walk_to_swings_legs_in_alternation():
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [
        {"id": "hero", "actions": [{"do": "walk_to", "x": 0.65, "y": 0.8, "t": 1.0, "dur": 2.0}]}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info()}}))
    move = [c for c in _tw(calls, "s1-hero", "fromTo") if c["to"].get("x") not in (None,) and c["to"].get("duration") == 2.0][0]
    walk = (0.65 - 0.25) * 1080
    assert move["t"] == 1.0 and move["to"]["x"] == pytest.approx(walk * 1.02) and move["to"]["y"] == 0
    assert move["to"]["ease"] == "power1.inOut"                      # eased at both ends
    # it slides 2 % past and settles back on its mark (decision 0037)
    back = [c for c in _tw(calls, "s1-hero", "fromTo") if c["t"] == 3.0 and "x" in c["to"]][0]
    assert back["from"]["x"] == pytest.approx(walk * 1.02) and back["to"]["x"] == pytest.approx(walk)
    ll, lr = _tw(calls, "s1-hero-leg-l", "fromTo"), _tw(calls, "s1-hero-leg-r", "fromTo")
    assert len(ll) == len(lr) == 4                                   # 2 s at 2 steps/s
    # facing the camera the legs swing only +-8 (decision 0032: a bigger sideways swing waddled) and settle
    assert [c["to"]["rotation"] for c in ll] == [8, -8, 8, 0]
    assert [c["to"]["rotation"] for c in lr] == [-8, 8, -8, 0]       # the other leg in alternation
    assert [c["t"] for c in ll] == [1.0, 1.5, 2.0, 2.5]
    assert ll[0]["to"]["svgOrigin"] == "271 640" and lr[0]["to"]["svgOrigin"] == "329 640"
    bob = [c for c in _tw(calls, "s1-hero-body", "fromTo") if c["to"].get("y") is not None]
    assert len(bob) == 8 and bob[0]["to"]["y"] == -6 and bob[1]["to"]["y"] == 0


def test_kit_walk_in_profile_strides_and_swings_the_arms():
    """Decision 0032: in the side view the legs swing +-24 forward and back, each arm against its own leg, and the
    step count follows the distance (a stride of 0.8 leg lengths), bounded by 0.28-0.6 s a step."""
    piv = {"body": [300, 880], "head": [300, 350], "arm-l": [300, 382], "arm-r": [300, 382],
           "leg-l": [300, 640], "leg-r": [300, 640]}
    side = [{"id": "s1-hero", "view": "side", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv}]
    shot = {"id": "s1", "start": 0.0, "end": 8.0, "characters": [
        {"id": "hero", "actions": [{"do": "walk_to", "x": 0.85, "y": 0.8, "t": 1.0, "dur": 3.0}]}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info(variants=side)}}))
    ll, al, ar = ([c for c in _tw(calls, f"s1-hero-{p}", "fromTo") if c["t"] >= 1.0]       # the walk's own swings
                  for p in ("leg-l", "arm-l", "arm-r"))
    assert len(ll) == 5                       # 648 px at a 192 px stride, but at most 0.6 s a step: 5 steps in 3 s
    assert [c["to"]["rotation"] for c in ll] == [24, -24, 24, -24, 0]
    assert [c["to"]["rotation"] for c in al] == [-18, 18, -18, 18, 0]  # against the leg on its side
    assert [c["to"]["rotation"] for c in ar] == [18, -18, 18, -18, 0]


def test_kit_walk_without_legs_only_bobs_and_chains_walks():
    shot = {"id": "s1", "start": 0.0, "end": 8.0, "characters": [{"id": "hero", "actions": [
        {"do": "walk_to", "x": 0.5, "y": 0.8, "t": 1.0, "dur": 1.0}, {"do": "walk_to", "x": 0.3, "y": 0.9, "t": 4.0, "dur": 1.0}]}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info(legs=False)}}), missing=["s1-hero-leg-l", "s1-hero-leg-r"])
    assert not [c for c in calls if "leg" in (c.get("id") or "")]
    assert _tw(calls, "s1-hero-body", "fromTo")
    moves = [c for c in _tw(calls, "s1-hero", "fromTo") if c["to"].get("duration") == 1.0]
    assert moves[1]["from"]["x"] == pytest.approx(0.25 * 1080)                         # chained from where it settled
    assert moves[0]["to"]["x"] == pytest.approx(0.25 * 1080 * 1.02)                    # ... after sliding 2 % past
    assert moves[1]["to"]["x"] == pytest.approx(0.05 * 1080 - 0.02 * 0.2 * 1080) and moves[1]["to"]["y"] == pytest.approx(0.1 * 1920)


def _swap_info():
    v = [{"id": "s1-hero", "view": "front", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": {}},
         {"id": "s1-hero-v1", "view": "three_quarter", "pose": "standing", "facing": "left", "origin": "300px 880px", "pivots": {}},
         {"id": "s1-hero-v2", "view": "three_quarter", "pose": "kneeling", "facing": "left", "origin": "300px 880px", "pivots": {}}]
    return _hero_info(v, [{"t": 2.0, "from": 0, "to": 1, "kind": "turn"}, {"t": 4.0, "from": 1, "to": 2, "kind": "pose_to"}])


def test_kit_turn_and_pose_to_swap_drawings():
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero"}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _swap_info()}}))
    # squash the old drawing, swap on one frame, unsquash the new one (never both half visible)
    out, inc = _tw(calls, "s1-hero-var", "fromTo")[0], _tw(calls, "s1-hero-v1-var", "fromTo")[0]
    sx, sy = out["to"]["scaleX"], out["to"]["scaleY"]
    assert out["t"] == 2.0 and out["to"]["duration"] == 0.06 and sy < 1 < sx      # turn: it dips (decision 0037) ...
    assert sx * sy == pytest.approx(1, abs=0.02)                                  # ... keeping its area
    assert inc["t"] == 2.06 and inc["from"]["scaleY"] < 1 and inc["to"]["scaleX"] == inc["to"]["scaleY"] == 1
    assert inc["to"]["ease"].startswith("back.out")                               # the new drawing settles past rest
    hide = [c for c in _tw(calls, "s1-hero-var", "set") if c.get("to", c.get("vars", {})).get("opacity") == 0 or
            c.get("vars", {}).get("opacity") == 0]
    show = [c for c in _tw(calls, "s1-hero-v1-var", "set")]
    assert hide and show and hide[0]["t"] == show[0]["t"] == 2.06
    out2, inc2 = _tw(calls, "s1-hero-v1-var", "fromTo")[1], _tw(calls, "s1-hero-v2-var", "fromTo")[0]
    assert out2["t"] == 4.0 and out2["to"]["duration"] == 0.08 and inc2["t"] == 4.08          # pose change: 0.16 s
    assert out2["to"]["scaleY"] < sy and inc2["from"]["scaleY"] < 1                                   # a landing: deeper
    assert out2["to"]["scaleX"] * out2["to"]["scaleY"] == pytest.approx(1, abs=0.02)
    assert out2["to"]["ease"] == "power2.in"                                      # it hits at full speed


def test_kit_acting_follows_the_visible_drawing_and_mouths_cover_all_drawings():
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero", "acting": [
        {"t": 1.0, "do": "brows_raise"}, {"t": 5.0, "do": "brows_raise"}]}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _swap_info()}})
    reel["mouths"] = {"s1": {"hero": [[0.0, 0], [1.5, 2]]}}
    calls = run_kit(reel)
    assert [c["t"] for c in _tw(calls, "s1-hero-brows")][:2] == [0.87, 1.0]   # wind-up, raise: the first drawing
    assert {c["id"] for c in _tw(calls, m="fromTo") if c["id"].endswith("-brows")} == {"s1-hero-brows", "s1-hero-v2-brows"}
    assert any(c["id"] == "s1-hero-v2-brows" and c["t"] == 5.0 for c in calls)   # after pose_to: the kneeling drawing
    sets = {c["id"] for c in _tw(calls, m="set") if "mouth" in c["id"]}
    assert {f"s1-hero{v}-mouth-open" for v in ("", "-v1", "-v2")} <= sets


@pytest.mark.parametrize("kind,dur,check", [
    ("cross_dissolve", 0.6, lambda c: [(x["id"], x["to"].get("opacity"), x["t"]) for x in _tw(c, "s2-in", "fromTo")] == [("s2-in", 1, 5.0)]
        and not _tw(c, "s1-in")),
    ("whip_pan", 0.35, None), ("zoom_through", 0.5, None), ("flash", 0.15, None), ("dip_to_black", 0.6, None),
    ("cut", 0, None), ("match_cut", 0, None)])
def test_kit_transitions(kind, dur, check):
    s1 = {"id": "s1", "start": 0.0, "end": 5.0, "camera": {"focus_x": 0.3, "focus_y": 0.4}, "characters": []}
    s2 = {"id": "s2", "start": 5.0, "end": 9.0, "characters": []}
    tr = {"s2": {"type": kind, "dur": dur, "overlap": 0 if kind in ("flash", "dip_to_black", "cut", "match_cut") else dur, "t": 5.0, "from": "s1"}}
    calls = run_kit(_mini_reel([s1, s2], trans=tr, actors={"s1": {}, "s2": {}}))
    a, b = _tw(calls, "s1-in", "fromTo"), _tw(calls, "s2-in", "fromTo")
    if kind == "cross_dissolve":
        assert not a and len(b) == 1 and b[0]["t"] == 5.0 and b[0]["to"]["duration"] == 0.6
        assert (b[0]["from"]["opacity"], b[0]["to"]["opacity"]) == (0, 1)       # the incoming fades in over the outgoing one
    elif kind == "whip_pan":
        assert (a[0]["to"]["x"], a[0]["from"]["x"]) == (-1080, 0) and (b[0]["from"]["x"], b[0]["to"]["x"]) == (1080, 0)
        assert a[0]["t"] == b[0]["t"] == 5.0 and a[0]["to"]["duration"] == b[0]["to"]["duration"] == 0.35
        assert a[0]["to"]["ease"] == b[0]["to"]["ease"]                         # same ease: the two stay glued
        assert a[0]["to"]["filter"].startswith("blur(") and b[0]["from"]["filter"] == a[0]["to"]["filter"]
    elif kind == "zoom_through":
        assert a[0]["to"]["scale"] > 1.5 and a[0]["from"]["transformOrigin"] == "30% 40%"    # into the outgoing focus
        sc = [x for x in b if "scale" in x["from"]][0]
        assert (sc["from"]["scale"], sc["to"]["scale"], sc["to"]["duration"]) == (1.15, 1, 0.5)
    elif kind == "flash":
        f = _tw(calls, "#flash", "fromTo")
        assert [(x["t"], x["to"]["opacity"], x["to"]["duration"]) for x in f] == [(4.95, 1, 0.05), (5.0, 0, 0.1)]
    elif kind == "dip_to_black":
        d = _tw(calls, "#dip", "fromTo")
        assert [(x["t"], x["to"]["opacity"], x["to"]["duration"]) for x in d] == [(4.7, 1, 0.3), (5.0, 0, 0.3)]
    else:
        assert not a and not b and not _tw(calls, "#dip") and not _tw(calls, "#flash")


def test_kit_legacy_transition_out_still_works_without_v2_keys():
    s1 = {"id": "s1", "start": 0.0, "end": 5.0, "transition_out": "fade", "characters": []}
    s2 = {"id": "s2", "start": 5.0, "end": 9.0, "transition_out": "dip_to_black", "characters": []}
    s3 = {"id": "s3", "start": 9.0, "end": 12.0, "characters": []}
    calls = run_kit(_mini_reel([s1, s2, s3]))
    fade_out = _tw(calls, "s1-in", "fromTo")[0]
    assert fade_out["t"] == 4.7 and fade_out["to"]["opacity"] == 0 and fade_out["to"]["duration"] == 0.3
    assert _tw(calls, "s2-in", "fromTo")[0]["from"]["opacity"] == 0 and _tw(calls, "s2-in", "fromTo")[0]["t"] == 5.0
    assert [(c["t"], c["to"]["opacity"]) for c in _tw(calls, "#dip", "fromTo")] == [(8.75, 1), (9.0, 0)]


def test_kit_continuous_shots_only_add_a_camera_move():
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "camera": {"type": "push_in", "from": 1.0, "to": 1.1}, "characters": [{"id": "hero"}]}
    s2 = {"id": "s2", "start": 4.0, "end": 7.0, "transition_in": "continuous", "characters": [{"id": "hero"}],
          "camera": {"type": "push_in", "from": 1.2, "to": 1.3}}
    s3 = {"id": "s3", "start": 7.0, "end": 9.0, "transition_in": "continuous", "characters": [{"id": "hero"}]}
    reel = _mini_reel([s1, s2, s3], hosts={"s2": "s1", "s3": "s1"}, actors={"s1": {"hero": _hero_info()}}, trans={})
    calls = run_kit(reel, missing=["s2-cam", "s3-cam", "s2-in", "s3-in", "s2", "s3", "s2-fgw", "s2-fxw", "s3-fgw", "s3-fxw"])
    cam = _tw(calls, "s1-cam", "fromTo")
    assert [c["t"] for c in cam] == [0.0, 4.0, 4.5, 7.0, 7.5]
    assert cam[1]["to"]["duration"] == 0.5 and cam[1]["to"]["ease"] == "power2.inOut"     # the 0.5 s eased move at the boundary
    assert cam[1]["from"]["scale"] == pytest.approx(cam[0]["to"]["scale"])                 # starts where the last framing ended
    assert cam[1]["to"]["scale"] == pytest.approx(1.2) and cam[2]["to"]["scale"] == pytest.approx(1.3)
    assert cam[3]["to"]["duration"] == 0.5                                                 # s3: no camera -> keeps the framing
    assert not [c for c in calls if (c.get("id") or "").startswith(("s2-", "s3-")) and c["id"] not in ("s2-hero",)]
    # blinks / breathing / mouths run once, on the host's drawing
    assert len([c for c in _tw(calls, "s1-hero-body", "fromTo") if c["to"].get("scaleY") == 1.012]) == 1


def test_kit_continuous_newcomer_fades_in_and_walk_merges():
    s1 = {"id": "s1", "start": 0.0, "end": 4.0, "characters": [{"id": "hero"}]}
    s2 = {"id": "s2", "start": 4.0, "end": 8.0, "transition_in": "continuous", "characters": [
        {"id": "hero", "actions": [{"do": "walk_to", "x": 0.5, "y": 0.8, "t": 5.0, "dur": 1.0}]}, {"id": "elder"}]}
    actors = {"s1": {"hero": _hero_info(), "elder": dict(_hero_info(), variants=[dict(_hero_info()["variants"][0], id="s1-elder")])}}
    calls = run_kit(_mini_reel([s1, s2], hosts={"s2": "s1"}, actors=actors), missing=["s2-cam"])
    fade = _tw(calls, "s1-elder", "fromTo")[0]
    assert fade["t"] == 4.0 and fade["from"]["opacity"] == 0 and fade["to"]["opacity"] == 1
    assert any(c["id"] == "s1-hero" and c["to"].get("duration") == 1.0 and c["t"] == 5.0 for c in _tw(calls, m="fromTo"))


def test_kit_props_enter_and_anchor():
    s1 = {"id": "s1", "start": 2.0, "end": 8.0, "characters": [{"id": "hero"}]}
    props = {"s1": {"cow": {"id": "cow", "held_by": None, "enter_t": 4.0, "motion": "slide_in", "pivots": {"tail": [84, 190]}, "anchors": ["grip"]},
                    "phone": {"id": "phone", "held_by": "hero", "enter_t": 5.0, "motion": "fade", "pivots": {}, "anchors": ["beam"]},
                    "rock": {"id": "rock", "held_by": None, "enter_t": 2.0, "motion": "fade", "pivots": {}, "anchors": []}}}
    js = {"s1": "var a = k.anchor('phone','beam', 6.0); tl.set('.x', {x: a.x, y: a.y}, 6.0);"
                "tl.to(k.part('cow','tail'), {rotation: 10}, 3.0); tl.set('.p', {v: k.pivot('cow','tail')}, 3.0);"
                "tl.set('.n', {v: String(k.anchor('phone','nothing', 6.0))}, 3.0);"}
    rects = {"s1-prop-phone-anchor-beam": {"left": 300, "top": 500, "width": 4, "height": 4}, "s1-probe": {"left": 100, "top": 200, "width": 200, "height": 200}}
    calls = run_kit(_mini_reel([s1], actors={"s1": {"hero": _hero_info(start=(0.5, 0.8))}}, props=props), js=js, rects=rects,
                    missing=["s1-prop-phone-anchor-nothing", "s1-cow-tail"])
    cow = _tw(calls, "s1-prop-cow", "fromTo")[0]
    assert cow["t"] == 4.0 and cow["from"]["x"] == 120 and cow["to"]["x"] == 0
    assert not _tw(calls, "s1-prop-rock")                                             # present from the start: no tween
    assert _tw(calls, "s1-prop-phone", "fromTo")[0]["t"] == 5.0                       # held: fades with the hand
    x = _tw(calls, ".x", "set")[0]["to"]
    assert x == {"x": (302 - 100) / 2.0, "y": (502 - 200) / 2.0}                      # centre of the marker, in stage units (probe scale 2)
    seeks = [c for c in calls if c["m"] == "time"]
    assert [s["t"] for s in seeks][:2] == [6.0, 0]                                    # measured at t, then restored
    assert _tw(calls, "s1-prop-cow-tail", "to")[0]["to"]["rotation"] == 10            # k.part falls back to a prop's named group
    assert _tw(calls, ".p", "set")[0]["to"]["v"] == "84 190"
    assert _tw(calls, ".n", "set")[0]["to"]["v"] == "null"


def test_kit_anchor_follows_the_visible_drawing_of_the_holder():
    v = _swap_info()
    s1 = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero"}]}
    props = {"s1": {"phone": {"id": "phone", "held_by": "hero", "enter_t": 0, "motion": "fade", "pivots": {}, "anchors": ["beam"]}}}
    js = {"s1": "k.anchor('phone','beam', 1.0); k.anchor('phone','beam', 3.0); k.anchor('phone','beam', 5.0);"}
    calls = run_kit(_mini_reel([s1], actors={"s1": {"hero": v}}, props=props), js=js)
    assert [c["t"] for c in calls if c["m"] == "time"] == [1.0, 0, 3.0, 0, 5.0, 0]
    # the marker measured is the one inside the drawing visible at that time (front, three-quarter, kneeling)
    markers = [i for i in calls.requested if "-anchor-beam" in i]
    assert markers == ["s1-prop-phone-anchor-beam", "s1-prop-phone-v1-anchor-beam", "s1-prop-phone-v2-anchor-beam"]


def _psnr(a, b):
    """PSNR between two PNGs via ffmpeg (inf when identical)."""
    r = _subprocess.run(["ffmpeg", "-hide_banner", "-i", str(a), "-i", str(b), "-lavfi", "psnr", "-f", "null", "-"],
                        capture_output=True, text=True, timeout=60)
    m = re.search(r"average:(\S+)", r.stderr)
    assert m, r.stderr[-300:]
    return float("inf") if m.group(1) == "inf" else float(m.group(1))


@pytest.mark.render
def test_v2_fixture_renders_and_transitions_overlap(tmp_path):
    """Smoke: the v2 fixture passes `check` with 0 errors; stills around each transition and during the walk exist
    and differ the way they should (look at them in tmp: dissolve = both shots visible, whip = blurred sideways
    slide, walk = legs alternate, phone stays in the hand when the arm rotates, fg only at the edges)."""
    job = Job.load("lucknow-p1")
    cfg = load_config()
    cre = creative2()
    cre["shots"][1].update(fx='<div class="beamdot" style="position:absolute;left:0;top:0;width:24px;height:24px;'
                              'margin:-12px 0 0 -12px;border-radius:50%;background:#ff3b3b"></div>',
                           js='var a = k.anchor("phone","beam",5.0); if (a) tl.set(k.el(".beamdot"), {x: a.x, y: a.y}, 5.0);'
                              'tl.to(k.part("cow","tail"), {rotation: 12, svgOrigin: k.pivot("cow","tail"), duration: .6}, 4.0);')
    proj = composer.assemble(job, cfg, PLAN2, v2_bible(job), cre, tmp_path / "composition")
    errs, _ = render.findings(render.check(cfg, proj))
    assert errs == []
    times = [2.9, 3.3, 3.9, 4.3, 4.55, 7.9, 8.4, 11.1, 11.6, 13.2, 13.9, 14.2, 14.6, 20.4, 20.52, 22.8, 23.0, 23.6]
    frames = dict(zip(times, render.snapshot(cfg, proj, times, tmp_path / "qa")))
    assert all(p.exists() and p.stat().st_size > 5000 for p in frames.values())
    assert _psnr(frames[3.3], frames[2.9]) < 40 and _psnr(frames[3.3], frames[3.9]) < 40     # mid-dissolve is neither shot
    assert _psnr(frames[4.3], frames[4.55]) < 40                                              # the walk moves
    assert _psnr(frames[14.2], frames[13.9]) < 30 and _psnr(frames[14.2], frames[14.6]) < 30  # mid-whip differs from both ends
    assert _psnr(frames[8.4], frames[7.9]) < 40                                               # the turn changed the drawing
    assert _psnr(frames[20.52], frames[20.4]) < 20                                            # white flash
    assert _psnr(frames[23.0], frames[22.8]) < 20                                             # black dip


def test_same_prop_in_a_continuous_shot_is_one_object_that_moves():
    from reelgen.composer import lib_props
    bible = {"props": {"taxi": {"svg": "props/taxi.svg"}}}
    a = {"id": "a", "start": 0, "props": [{"id": "taxi", "x": 0.3, "y": 0.7}]}
    b = {"id": "b", "start": 2, "props": [{"id": "taxi", "x": 0.55, "y": 0.7}]}
    out = lib_props([a, b], bible)
    assert len(out) == 1 and out[0]["moves"] == [{"t": 2, "x": 0.55, "y": 0.7, "dur": 0.8}]


def test_hud_markup_only_with_hud():
    assert composer._hud_html({}) == ""
    h = composer._hud_html({"hud": {"label": "A<B", "total": 2, "ticks": [1, 2]}})
    assert 'id="hud"' in h and "A&lt;B" in h and h.count("<b>") == 3 and "/2" in h


# ================================================================ hardening: origins, placeholders, selectors, text
def _hard_probs(**part):
    return composer.part_problems("shot", "s1", {"js": "", **part})


@pytest.mark.parametrize("js", [
    "tl.fromTo(e, {scale: 0, svgOrigin: null}, {scale: 1, duration: 1}, 1);",
    "tl.to(e, {rotation: 5, transformOrigin: ''}, 1);",
    "tl.to(e, {rotation: 5, 'svgOrigin': undefined}, 1);",
])
def test_part_problems_rejects_null_origins(js):
    probs = _hard_probs(js=js)
    assert any("shot s1 js" in p and "Origin" in p and "'50% 50%'" in p for p in probs), probs


def test_part_problems_accepts_valid_origins():
    js = "tl.fromTo(e, {rotation: 0, svgOrigin: '238 312'}, {rotation: 5, transformOrigin: '50% 100%', duration: 1}, 1);"
    assert _hard_probs(js=js) == []


@pytest.mark.parametrize("field,text", [("fx", "PLACEHOLDER"), ("props", "TODO"), ("fg", "..."), ("fx", "(see above)"),
                                        ("css", "/* PLACEHOLDER */ .a{}")])
def test_part_problems_rejects_placeholders(field, text):
    probs = _hard_probs(**{field: text})
    assert any(f"shot s1 {field}: is a placeholder" in p for p in probs), probs


def test_part_problems_rejects_placeholder_setting():
    probs = composer.part_problems("setting", "dark_room", {"html": "PLACEHOLDER", "css": ""})
    assert any("setting 'dark_room' html: is a placeholder" in p for p in probs)


def test_part_problems_missing_literal_selector():
    probs = _hard_probs(fx='<div class="a"></div>', js="var r = k.el('.ripple'); var q = k.all(\".a\"); k.m.pop('#nope', 1);")
    assert any("'.ripple'" in p and "finds nothing" in p for p in probs), probs
    assert any("'#nope'" in p for p in probs)
    assert not any("'.a'" in p for p in probs)


def test_part_problems_selector_checks_skip_dynamic_and_kit_elements():
    fx = '<div class="p-e0"></div><div id="tag" class="card"></div>'
    js = ("for (var j = 0; j < 3; j++) { var e = k.el('.p-e' + j); }\n"
          "var c = k.el('.card'); var t = k.el('#tag'); var s = k.el('.set .fog'); var w = k.all('.card .w');\n"
          "var a = k.el(`.x${j}`);")
    assert _hard_probs(fx=fx, js=js) == []
    # JS that builds elements itself is not judged
    assert _hard_probs(js="var d = document.createElement('div'); d.className = 'z'; k.fx.appendChild(d); k.el('.z');") == []


def test_part_problems_text_rule():
    ok = '<div class="card"><b>3 DAYS</b> <i>MRR · 872 PAYING</i></div><svg><path d="M0 0"/></svg>'
    assert _hard_probs(fx=ok) == []
    probs = _hard_probs(fx='<div class="card">your account is gone now</div>')
    assert any("shot s1 fx" in p and "at most 3 words" in p for p in probs), probs
    assert any("<text>" in p for p in _hard_probs(fx='<svg><text>hi</text></svg>'))


def test_part_problems_rupee_round0_regressions():
    c = json.loads((ROOT / "work/1-rupee-p1/creative_r0.json").read_text()) if (ROOT / "work/1-rupee-p1/creative_r0.json").exists() else None
    if not c:
        pytest.skip("work/1-rupee-p1 not present")
    flagged = {s["id"] for s in c["shots"] if any(
        n in p for p in composer.part_problems("shot", s["id"], s) for n in ("is a placeholder", "finds nothing", "crashes GSAP"))}
    assert flagged == {"p1s1_c", "p1s1_d"}


def test_kit_safe_timeline_drops_null_origins_in_node():
    """Run the kit's own tween-var sanitiser (extracted from the source) against a fake timeline."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = (ROOT / "assets/kit/kit.js").read_text()
    block = re.search(r"  var ORIGIN_KEYS = .*?\n(?=  function build\()", js, re.S).group(0)
    script = block + """
    const calls = [];
    const tl = {}; ["to", "from", "fromTo", "set", "add"].forEach(n => tl[n] = function () { calls.push([n, [...arguments]]); return this; });
    const s = safeTl(tl);
    s.fromTo("e", {scale: 0, svgOrigin: null, transformOrigin: "50% 50%"}, {scale: 1, svgOrigin: undefined, transformOrigin: ""}, 1)
     .to("e", {x: 1, svgOrigin: "10 20"}, 2).from("e", {y: 1, svgOrigin: ""}).set("e", {transformOrigin: null});
    console.log(JSON.stringify(calls.map(c => c[1].filter(a => a && typeof a === "object")).map(a => a.map(o => Object.keys(o).sort()))));
    console.log(JSON.stringify(calls[1][1][1]));
    """
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    lines = r.stdout.strip().splitlines()
    assert json.loads(lines[0]) == [[["scale", "transformOrigin"], ["scale"]], [["svgOrigin", "x"]], [["y"]], [[]]]
    assert json.loads(lines[1]) == {"x": 1, "svgOrigin": "10 20"}


def test_kit_attributes_shot_errors():
    js = (ROOT / "assets/kit/kit.js").read_text()
    assert 'var msg = "shot " + sid + ": "' in js
    assert 'throw new Error(shotErrors.join(" | "))' in js


# ---------------------------------------------------------------- code-made textures
import io as _io
import struct as _struct
import zlib as _zlib

import numpy as _np

from reelgen import styles as _styles


def _decode_png(b: bytes) -> _np.ndarray:
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h, ct = 8, b"", 0, 0, 0
    while pos < len(b):
        n, tag = _struct.unpack(">I4s", b[pos:pos + 8])
        data = b[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h, _, ct = _struct.unpack(">IIBB", data[:10])
        elif tag == b"IDAT":
            idat += data
        pos += 12 + n
    ch = 1 if ct == 0 else 2
    raw = _np.frombuffer(_zlib.decompress(idat), _np.uint8).reshape(h, 1 + w * ch)
    assert (raw[:, 0] == 0).all()
    return raw[:, 1:].reshape(h, w, ch).astype(float)


@pytest.mark.parametrize("kind", ["paper", "halftone", "hatch", "riso"])
def test_texture_png_valid_deterministic_and_tiles(kind):
    a = composer.texture_png(kind)
    assert a == composer.texture_png(kind)
    px = _decode_png(a)
    assert px.shape[:2] == (512, 512)
    assert composer.texture_png(kind, size=128).__len__() > 0 and _decode_png(composer.texture_png(kind, size=128)).shape[:2] == (128, 128)
    v = px[..., -1] if px.shape[2] == 2 else px[..., 0]   # alpha for LA tiles, grey for paper
    seam = (_np.abs(v[:, 0] - v[:, -1]).mean() + _np.abs(v[0] - v[-1]).mean()) / 2
    typical = (_np.abs(_np.diff(v, axis=1)).mean() + _np.abs(_np.diff(v, axis=0)).mean()) / 2
    assert seam <= typical * 2 + 3   # the wrap edge is no rougher than any neighbouring columns


def test_texture_png_unknown_kind():
    with pytest.raises(ValueError):
        composer.texture_png("sparkle")


def test_texture_layer_none_and_zero_strength():
    assert composer.texture_layer({}) == ("", "", {})
    assert composer.texture_layer({"texture": {"kind": "none", "strength": 0.5}}) == ("", "", {})
    assert composer.texture_layer({"texture": {"kind": "paper", "strength": 0}}) == ("", "", {})


def test_texture_layer_css_and_files():
    html_, css, files = composer.texture_layer({"texture": {"kind": "halftone", "strength": 0.3, "scale": 1.5, "blend": "overlay"}})
    assert html_ == '<div id="texture" data-layout-ignore></div>'
    assert 'url("assets/textures/halftone.png")' in css and "768px 768px" in css
    assert "opacity:0.3" in css and "mix-blend-mode:overlay" in css and "pointer-events:none" in css
    assert list(files) == ["assets/textures/halftone.png"] and files["assets/textures/halftone.png"][:4] == b"\x89PNG"
    bad = composer.texture_layer({"texture": {"kind": "hatch", "strength": 9, "scale": 99, "blend": "bogus"}})[1]
    assert "mix-blend-mode:multiply" in bad and "opacity:1;" in bad and "2048px" in bad


def test_assemble_texture_from_look_and_builtin_has_none(tmp_path, monkeypatch):
    job = Job.load("lucknow-p1")
    cfg, bible = load_config(), copy.deepcopy(job.read_json("bible.json"))
    plain = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "plain")
    assert 'id="texture"' not in (plain / "index.html").read_text()
    assert not (plain / "assets/textures/paper.png").exists()

    look = tmp_path / "looks" / "papery"
    look.mkdir(parents=True)
    (look / "look.md").write_text("## Render\nx\n")
    (look / "look.json").write_text('{"status": "ready"}')
    (look / "render.json").write_text('{"texture": {"kind": "paper", "strength": 0.4, "scale": 1, "blend": "multiply"}}')
    monkeypatch.setattr(_styles, "LIB_LOOKS", tmp_path / "looks")
    monkeypatch.setattr(_styles, "direction", lambda b: "papery")
    out = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "paper")
    page = (out / "index.html").read_text()
    assert (out / "assets/textures/paper.png").read_bytes()[:4] == b"\x89PNG"
    assert '<div id="texture" data-layout-ignore></div>' in page and "#texture {" in page
    assert page.index('id="texture"') < page.index('id="captions"')


def test_font_problems_name_only_fonts_the_render_cannot_load():
    css = '#s1 .t{font-family:"Baloo 2","Arial Rounded MT Bold",sans-serif} #s1 .u{font-family:"ReelHead",sans-serif}'
    probs = composer.font_problems("shot s1 css", css, "css")
    assert [p.split("'")[1] for p in probs] == ["arial rounded mt bold", "baloo 2"]
    assert composer.font_problems("x", 'font-family:"ReelHand",cursive !important;font-family:Nunito,Arial', "css") == []
    html = """<div style="font-family:'BangHead';opacity:0">0 GB</div><style>#s1 b{font-family:"Comic Neue"}</style>"""
    assert [p.split("'")[1] for p in composer.font_problems("shot s1 fg", html, "html")] == ["banghead", "comic neue"]
    assert composer.font_problems("shot s1 fg", '<div class="t">font-family: Baloo</div>', "html") == []   # text, not style
    js = 'k.el(".t").style.fontFamily = "Baloo 2, sans-serif"; tl.set(x, {fontFamily: "ReelCaption"}, k.start)'
    assert [p.split("'")[1] for p in composer.font_problems("shot s1 js", js, "js")] == ["baloo 2"]
    assert composer.font_problems("x", "font-family: var(--f, Baloo)", "css") == []


def test_part_problems_reports_a_shots_unloadable_font():
    shot = {"props": "", "fg": "", "fx": "", "js": "", "css": '#s1 .t{font-family:"Baloo 2",sans-serif}'}
    probs = composer.part_problems("shot", "s1", shot, check_selectors=False)
    assert any(p.startswith("shot s1 css: font 'baloo 2'") for p in probs)
