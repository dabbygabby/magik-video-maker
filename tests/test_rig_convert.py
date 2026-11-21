"""reelgen/rig_convert.py: rigs measured from a drawing, and the hose.js additions they need.

The drawings here are made in the test (arms built from a path, a rect and a circle, which the old element-order reader
could not have read). Tests that render need headless Chrome and node and are skipped without them.
"""
import copy
import html as _html
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from reelgen import rig as R
from reelgen import rig_convert as C
from reelgen.config import ROOT

HOSE = ROOT / "assets/kit/hose.js"


def _browser():
    try:
        from reelgen.looktrace.render import _browser as b
        p = b()
        return p if p and Path(p).exists() else None
    except Exception:  # noqa: BLE001
        return None


needs_render = pytest.mark.skipif(not (shutil.which("node") and _browser()), reason="needs node and headless Chrome")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def figure(legs=True, stripes=False, stick=False, hint=True, drop=()) -> str:
    """A plain front-view person in the cast contract. Options break it in the ways the converter must notice."""
    def arm(side, x):
        s = 1 if side == "l" else -1
        hand = f' data-hand="{x} 620"' if hint else ""
        o = f'<g id="arm-{side}" data-pivot="{x} 400"{hand}>'
        o += f'<path d="M{x - 17} 400 a17 17 0 0 1 34 0 L{x + 15} 505 L{x - 15} 505 Z" fill="#2b4a7a"/>'
        o += f'<rect x="{x - 11}" y="498" width="22" height="108" rx="10" fill="#c98a5e"/>'
        if stripes:
            o += "".join(f'<rect x="{x + dx}" y="402" width="7" height="198" fill="#f2d24b"/>' for dx in (-12, -2, 8))
        o += f'<circle cx="{x}" cy="620" r="17" fill="#c98a5e"/>'
        if stick and side == "r":
            o += f'<rect x="{x - s * 4}" y="606" width="7" height="268" fill="#6b4a2a"/>'
        return o + "</g>"

    leg = lambda side, x: (f'<g id="leg-{side}" data-pivot="{x} 600"><rect x="{x - 20}" y="596" width="40" height="252" fill="#3d4a5c"/>'  # noqa: E731
                           f'<ellipse cx="{x + (-8 if side == "l" else 8)}" cy="862" rx="30" ry="14" fill="#ffffff"/></g>')
    face = {
        "brows": '<g id="brows"><rect x="268" y="232" width="24" height="5" fill="#2a1c16"/><rect x="308" y="232" width="24" height="5" fill="#2a1c16"/></g>',
        "eyes": '<g id="eyes"><g id="eye-l"><circle cx="280" cy="256" r="11" fill="#fff"/><circle cx="281" cy="257" r="5" fill="#111"/></g>'
                '<g id="eye-r"><circle cx="320" cy="256" r="11" fill="#fff"/><circle cx="319" cy="257" r="5" fill="#111"/></g></g>',
        "mouth-closed": '<g id="mouth-closed"><rect x="284" y="298" width="32" height="5" rx="2" fill="#4a2a1e"/></g>',
        "mouth-half": '<g id="mouth-half" opacity="0"><ellipse cx="300" cy="302" rx="15" ry="7" fill="#4a1f1a"/></g>',
        "mouth-open": '<g id="mouth-open" opacity="0"><ellipse cx="300" cy="305" rx="17" ry="13" fill="#3a1612"/></g>',
    }
    body = '<ellipse cx="300" cy="882" rx="110" ry="10" fill="#cdd9de"/>'
    if legs:
        body += leg("l", 278) + leg("r", 322)
    body += '<rect x="286" y="330" width="28" height="60" fill="#b97a55"/><rect x="240" y="382" width="120" height="230" rx="16" fill="#2f6f5e"/>'
    if not legs:
        body += '<path d="M240 590 L360 590 L392 872 L208 872 Z" fill="#7a3d5c"/>'
    body += arm("l", 226) + arm("r", 374)
    body += ('<g id="head" data-pivot="300 372"><circle cx="300" cy="262" r="92" fill="#c98a5e"/><path d="M212 240 a88 88 0 0 1 176 0 Z" fill="#2a1c16"/>'
             + "".join(v for k, v in face.items() if k not in drop) + "</g>")
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body" data-pivot="300 880">{body}</g></svg>'


@pytest.fixture(scope="module")
def plain():
    return C.convert(figure(), {}, cid="plain")


@needs_render
def test_measures_a_plain_figure(plain):
    assert plain["ok"], plain["problems"]
    assert plain["legs"] is True and plain["rig"]["made_by"] == "reelgen/rig_convert.py"
    assert plain["rest_diff"] <= C.REST_MAX and plain["shape_diff"] <= C.SHAPE_MAX
    for k, x in (("l", 226), ("r", 374)):
        a = plain["rig"]["arms"][k]
        assert abs(a["shoulder"][0] - x) <= 2 and abs(a["shoulder"][1] - 400) <= 3
        assert abs(a["upper"] + a["fore"] - 203) <= 8          # the wrist is where the hand circle starts (620 - 17)
        assert abs(a["upper"] - 105) <= 8                      # the sleeve ends mid-arm: that is the elbow
        assert [r["color"] for r in a["runs"]][0] == "#2b4a7a" and a["runs"][-1]["color"] == "#c98a5e"
        assert abs(a["rest"]["shoulder"]) < 2 and abs(a["rest"]["elbow"]) < 2
        assert set(plain["rig"]["parts"]["hands"][k]) == {"rest", "fist", "point", "open", "hold"}
    for k, x in (("l", 278), ("r", 322)):
        g = plain["rig"]["legs"][k]
        assert g["hip"] == [x, 600] and abs(g["thigh"] + g["shin"] - 250) <= 12 and g["runs"][0]["color"] == "#3d4a5c"
    assert all(k in plain["rig"] for k in ("arms", "legs", "parts"))       # what reelgen.rig.load asks of a hose file
    assert all(not v.get("error") and all(m <= C.REACH_MAX for m in (v.get("miss") or {}).values()) for v in plain["poses"].values())
    assert len(plain["poses"]) > 20


@needs_render
def test_same_arm_measured_alike(plain):
    l, r = plain["rig"]["arms"]["l"], plain["rig"]["arms"]["r"]
    assert abs(l["upper"] - r["upper"]) < 1.5 and abs(l["fore"] - r["fore"]) < 1.5
    assert l["rest"]["shoulder"] == pytest.approx(r["rest"]["shoulder"], abs=1.0)


@needs_render
def test_arms_only_when_the_drawing_has_no_leg_groups():
    res = C.convert(figure(legs=False), {}, cid="skirt")
    assert res["ok"], res["problems"]
    rig = res["rig"]
    assert res["legs"] is False and rig["legless"] is True
    assert any("arms-only" in n for n in res["notes"])
    assert R.scale_of(rig) > 0.5                               # reelgen/rig.py still gets a leg length to scale poses by
    js = r"""
const Hose = require(process.argv[1]), rig = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const r = Hose.create(rig, { rest: {}, lean: { lean: 12, body_y: 0 } });
r.prefix = "k-"; r.bodyId = "body";
const m = r.pose("lean").markup();
const t = (id) => (m.match(new RegExp('id="k-' + id + '" transform="([^"]+)"')) || [])[1];
process.stdout.write(JSON.stringify({ pelvis: t("pelvis"), chest: t("chest"), legs: /id="k-leg-l"/.test(m), body: /id="k-body"/.test(m),
  hip: r.anchor("hip_l"), foot: r.anchor("foot_l") }));
"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "rig.json"
        f.write_text(json.dumps(rig))
        out = json.loads(subprocess.run(["node", "-e", js, str(HOSE), str(f)], capture_output=True, text=True, check=True).stdout)
    assert out["pelvis"] == "matrix(1 0 0 1 0 0)"              # the drawn lower body does not turn with the lean
    assert out["chest"] != out["pelvis"] and not out["legs"] and out["body"]
    assert out["hip"] and out["foot"]


@needs_render
def test_refuses_what_a_hose_cannot_draw():
    striped = C.convert(figure(stripes=True), {})
    assert not striped["ok"] and striped["rig"] is None
    assert any("loses its look" in p or "does not reproduce" in p for p in striped["problems"])
    stick = C.convert(figure(stick=True), {})
    assert not stick["ok"] and any("holds a long or big thing" in p and "arm-r" in p for p in stick["problems"])
    assert C.convert(figure(stick=True), {"rig_allow_held": True})["ok"]


def test_contract_errors_are_plain_reasons():
    res = C.convert(figure(drop=("brows",)), {})
    assert not res["ok"] and "brows" in res["problems"][0]
    res = C.convert(figure().replace('viewBox="0 0 600 900"', 'viewBox="0 0 512 512"'), {})
    assert not res["ok"] and "viewBox" in res["problems"][0]
    res = C.convert(figure().replace(' data-pivot="226 400"', ""), {})
    assert not res["ok"] and "arm-l has no data-pivot" in res["problems"][0]
    assert C.convert("<svg", {})["problems"]


@needs_render
def test_arm_without_data_hand_is_still_found():
    res = C.convert(figure(hint=False), {})
    assert res["ok"], res["problems"]
    a = res["rig"]["arms"]["l"]
    assert abs(a["upper"] + a["fore"] - 203) <= 14
    assert any("no data-hand" in n for n in res["notes"])


@needs_render
def test_ids_the_kit_looks_up(plain):
    rig = plain["rig"]
    js = r"""
const Hose = require(process.argv[1]), rig = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const out = {};
for (const p of ["s1-a-", "s2-a-"]) { const r = Hose.create(rig, { rest: {} }); r.prefix = p; r.bodyId = "body"; out[p] = r.pose("rest").markup(); }
process.stdout.write(JSON.stringify(out));
"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "rig.json"
        f.write_text(json.dumps(rig))
        out = json.loads(subprocess.run(["node", "-e", js, str(HOSE), str(f)], capture_output=True, text=True, check=True).stdout)
    both = out["s1-a-"] + out["s2-a-"]                          # two shots on one page: nothing may collide
    ids = re.findall(r'\bid="([^"]+)"', both)
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})
    for i in ("body", "head", *C.FACE_IDS, "arm-l", "arm-r", "leg-l", "leg-r", "hand-l-held", "hand-r-held"):
        assert f"s1-a-{i}" in ids
    refs = set(re.findall(r"url\(#([^)]+)\)", both))
    assert refs and refs <= set(ids)                           # every clip and gradient it points at exists, per shot
    assert all(f'id="{i}"' in rig["parts"]["head"] for i in C.FACE_IDS)


@needs_render
def test_held_prop_frame_is_the_wrist(plain):
    js = r"""
const Hose = require(process.argv[1]), rig = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const r = Hose.create(rig, { rest: {} }); r.held = { p: '<rect id="prop" width="2" height="2"/>' };
const m = r.set({ held_r: "p", hand_r: "hold" }).markup();
const t = (m.match(/id="hand-r" transform="translate\(([-\d.]+) ([-\d.]+)\) rotate\(([-\d.]+)\)/) || []).slice(1).map(Number);
process.stdout.write(JSON.stringify({ t, wrist: r.anchor("wrist_r"), held: /id="hand-r-held"><rect id="prop"/.test(m), fore: r.state.arms.r.f2 }));
"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "rig.json"
        f.write_text(json.dumps(plain["rig"]))
        out = json.loads(subprocess.run(["node", "-e", js, str(HOSE), str(f)], capture_output=True, text=True, check=True).stdout)
    assert out["held"]
    assert out["t"][0] == pytest.approx(out["wrist"][0], abs=0.02) and out["t"][1] == pytest.approx(out["wrist"][1], abs=0.02)
    assert out["t"][2] == pytest.approx(out["fore"], abs=0.02)      # +y of the hand frame runs on from the forearm


@needs_render
def test_kit_mounts_a_converted_rig(plain):
    spec = importlib.util.spec_from_file_location("kit_rig_helpers", ROOT / "tests/test_kit_rig.py")
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    reel = helpers._reel(True)
    table = R.poses_for(plain["rig"])
    table.update({"idle": {}, "explain": table["explain_r"]})
    reel["rigs"], reel["rig_poses"] = {"arjun": plain["rig"]}, {"arjun": table}
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(helpers.PAGE % {"gsap": (ROOT / "assets/vendor/gsap.min.js").as_uri(), "hose": HOSE.as_uri(),
                                        "kit": (ROOT / "assets/kit/kit.js").as_uri(), "reel": json.dumps(reel)})
        r = subprocess.run([_browser(), "--headless=new", "--disable-gpu", "--allow-file-access-from-files", f"--user-data-dir={tmp}/profile",
                            "--virtual-time-budget=4000", "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=60)
    m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
    assert m, r.stdout[:400]
    res = json.loads(_html.unescape(m.group(1)))
    assert "fatal" not in res, res
    assert res["ids"] == [] and res["errs"] == []
    assert res["idle"] != res["explain"] and res["idle"] == res["idle2"] and res["explain"] == res["explain2"]
    assert res["eye_idle"] != res["eye_blink"]                   # the kit's blink still reaches the eye inside the rig


@needs_node
def test_hand_made_rig_draws_without_the_new_keys():
    """Arjun's hand-tuned file has none of the converter's keys: it must take the old drawing path."""
    rig = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())
    assert "runs" not in rig["arms"]["l"] and "legless" not in rig and "reach_scale" not in rig
    js = r"""
const Hose = require(process.argv[1]), rig = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const m = Hose.create(rig, { rest: {} }).pose("rest").markup();
process.stdout.write(JSON.stringify({ cuff: /id="arm-l-cuff"/.test(m), fore: /id="arm-l-fore"/.test(m), legs: /id="leg-r-hose"/.test(m),
  defs: /<defs>/.test(m), clips: /clip-path/.test(m) }));
"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "rig.json"
        f.write_text(json.dumps(rig))
        out = json.loads(subprocess.run(["node", "-e", js, str(HOSE), str(f)], capture_output=True, text=True, check=True).stdout)
    assert out == {"cuff": True, "fore": True, "legs": True, "defs": False, "clips": False}


@needs_node
def test_close_reach_shortens_instead_of_missing():
    """A hand sent closer to the shoulder than a folded arm can get: the bones shorten (the arm points at the viewer)."""
    rig = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())
    big = copy.deepcopy(rig)
    for k in "lr":
        big["arms"][k]["upper"], big["arms"][k]["fore"] = 104, 112
    js = r"""
const Hose = require(process.argv[1]), rig = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const r = Hose.create(rig, { rest: {}, c: { from: "rest", reach_r: ["chest", 34, 0] }, x: { from: "rest", reach_r: ["hand_l", 70, -120] } });
const P = r.full("c");
process.stdout.write(JSON.stringify({ c: r.verify("c"), len: P.len_upper_r, x: r.verify("x"), sh: r.full("x").shoulder_r }));
"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "rig.json"
        f.write_text(json.dumps(big))
        out = json.loads(subprocess.run(["node", "-e", js, str(HOSE), str(f)], capture_output=True, text=True, check=True).stdout)
    assert out["c"]["miss"]["r"] <= 0.5 and out["c"]["limits"] == [] and 0.4 <= out["len"] < 1
    assert out["x"]["limits"] == []


@needs_render
def test_library_command_never_touches_a_hand_made_rig(tmp_path, monkeypatch):
    cast = tmp_path / "library/cast"
    for name in ("handy", "fresh", "broken"):
        (cast / name).mkdir(parents=True)
    (cast / "handy/handy.svg").write_text(figure())
    (cast / "handy/hose.json").write_text('{"id": "handy", "tuned": true}')
    (cast / "fresh/fresh.svg").write_text(figure())
    (cast / "broken/broken.svg").write_text(figure(stripes=True))
    (cast / "broken/hose.json").write_text('{"made_by": "reelgen/rig_convert.py"}')      # an earlier result that no longer passes
    (cast / "broken/rig_report.json").write_text("{}")
    monkeypatch.setattr(C, "ROOT", tmp_path)                    # no scripts/rig_sheet.py there: the sheet is skipped
    out = C.rig_library(["handy", "fresh", "broken", "nobody"], {}, force=True, log=lambda m: None)
    assert json.loads((cast / "handy/hose.json").read_text()) == {"id": "handy", "tuned": True} and out["handy"]["skipped"]
    made = json.loads((cast / "fresh/hose.json").read_text())
    assert made["made_by"] == "reelgen/rig_convert.py" and made["source"] == "library/cast/fresh/fresh.svg"
    assert json.loads((cast / "fresh/rig_report.json").read_text())["ok"] is True
    assert not (cast / "broken/hose.json").exists() and out["broken"]["ok"] is False and out["broken"]["problems"]
    assert out["nobody"]["ok"] is False


@needs_render
def test_arjun_converts_about_as_close_as_his_hand_made_rig():
    src = ROOT / "library/cast/arjun/arjun.svg"
    if not src.is_file():
        pytest.skip("library/cast/arjun is not here")
    res = C.convert(src.read_text(), {}, cid="arjun")
    hand = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())
    assert res["ok"], res["problems"]
    assert res["legs"] and res["rest_diff"] <= 0.006             # his hand-made rig: 0.0027
    for k in "lr":
        a, b = hand["arms"][k], res["rig"]["arms"][k]
        assert abs(a["shoulder"][0] - b["shoulder"][0]) <= 2 and abs(a["shoulder"][1] - b["shoulder"][1]) <= 2
        assert abs((a["upper"] + a["fore"]) - (b["upper"] + b["fore"])) <= 6 and abs(a["upper"] - b["upper"]) <= 8
        g, h = hand["legs"][k], res["rig"]["legs"][k]
        assert g["hip"] == h["hip"] and abs(g["ankle"][1] - h["ankle"][1]) <= 6 and abs(g["thigh"] - h["thigh"]) <= 4
    for n in ("head_top", "chin", "ear_l", "ear_r", "eyes"):
        assert abs(hand["head"][n][0] - res["rig"]["head"][n][0]) <= 4 and abs(hand["head"][n][1] - res["rig"]["head"][n][1]) <= 4
