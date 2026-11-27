"""Side-view rigs (decision 0033): the converter's profile mode, the profile gesture table, the walk gait in hose.js
(planted feet, knees forward, the trailing foot closing up), rigging a story's side view, the composer's per-angle rig
keys and the kit handing a side walk to the rig. Tests that render need headless Chrome; gait tests need node."""
import copy
import json
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from reelgen import composer, design
from reelgen import rig as R
from reelgen import rig_convert as C
from reelgen.config import ROOT, load_config
from tests.test_rig_convert import needs_render

HOSE = ROOT / "assets/kit/hose.js"
ARJUN = json.loads((ROOT / "tests/fixtures/rig/arjun_rig.json").read_text())
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def side_rig() -> dict:
    """The fixture rig, posed as a profile (its numbers are a person's; the gait only needs legs and a pelvis)."""
    rig = copy.deepcopy(ARJUN)
    rig["view"] = "side"
    return rig


def profile_figure(both_eyes: bool = False) -> str:
    """A plain person in profile facing right, in the cast contract: legs one behind the other with shoes pointing
    forward, the far arm drawn behind the torso, one eye (eye-l empty) and the mouth on the face's right."""
    def leg(side, x, shade):
        return (f'<g id="leg-{side}" data-pivot="{x} 600"><rect x="{x - 20}" y="596" width="40" height="252" fill="{shade}"/>'
                f'<ellipse cx="{x + 14}" cy="862" rx="34" ry="13" fill="#ffffff"/></g>')

    def arm(side, x, sleeve):
        return (f'<g id="arm-{side}" data-pivot="{x} 400" data-hand="{x} 620">'
                f'<path d="M{x - 17} 400 a17 17 0 0 1 34 0 L{x + 15} 505 L{x - 15} 505 Z" fill="{sleeve}"/>'
                f'<rect x="{x - 11}" y="498" width="22" height="108" rx="10" fill="#c98a5e"/>'
                f'<circle cx="{x}" cy="620" r="17" fill="#c98a5e"/></g>')

    eye_l = ('<circle cx="318" cy="256" r="9" fill="#fff"/><circle cx="320" cy="257" r="4" fill="#111"/>' if both_eyes else "")
    head = ('<g id="head" data-pivot="300 372"><circle cx="300" cy="262" r="88" fill="#c98a5e"/>'
            '<path d="M214 240 a86 86 0 0 1 150 -30 L300 214 Z" fill="#2a1c16"/>'
            '<g id="brows"><rect x="330" y="232" width="26" height="5" fill="#2a1c16"/></g>'
            f'<g id="eyes"><g id="eye-l">{eye_l}</g><g id="eye-r"><circle cx="344" cy="256" r="11" fill="#fff"/>'
            '<circle cx="349" cy="257" r="5" fill="#111"/></g></g>'
            '<g id="mouth-closed"><rect x="350" y="300" width="22" height="5" rx="2" fill="#4a2a1e"/></g>'
            '<g id="mouth-half" opacity="0"><ellipse cx="362" cy="303" rx="10" ry="6" fill="#4a1f1a"/></g>'
            '<g id="mouth-open" opacity="0"><ellipse cx="362" cy="305" rx="11" ry="10" fill="#3a1612"/></g></g>')
    body = ('<ellipse cx="300" cy="882" rx="90" ry="10" fill="#cdd9de"/>' + leg("l", 292, "#34404f") + leg("r", 306, "#3d4a5c")
            + arm("l", 290, "#24405f") + '<rect x="286" y="330" width="28" height="60" fill="#b97a55"/>'
            '<rect x="250" y="382" width="100" height="230" rx="16" fill="#2f6f5e"/>' + arm("r", 304, "#2b4a7a") + head)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body" data-pivot="300 880">{body}</g></svg>'


# ------------------------------------------------------------------------------------------------ the converter
@pytest.fixture(scope="module")
def profile_res():
    return C.convert(profile_figure(), {}, cid="side_guy", view="side")


@needs_render
def test_a_profile_rigs_with_legs_and_plays_the_walk(profile_res):
    res = profile_res
    assert res["ok"], res["problems"]
    assert res["legs"] and res["rig"]["view"] == "side"
    walks = {n: v for n, v in res["poses"].items() if n.startswith("walk ")}
    assert len(walks) == C.WALK_CHECK["samples"] + 1
    assert all("error" not in v for v in walks.values())
    assert 'id="eye-l"' in res["rig"]["parts"]["head"]                     # the empty eye keeps its id for the kit
    a = res["rig"]["head"]
    assert a["ear_l"] == a["ear_r"]                                         # one ear seen from the side


@needs_render
def test_the_front_converter_still_wants_both_eyes():
    res = C.convert(profile_figure(), {}, cid="x")
    assert not res["ok"] and any("eye-l draws nothing" in p for p in res["problems"])


def test_only_the_front_and_the_side_can_be_rigged():
    with pytest.raises(ValueError, match="side"):
        C.convert(profile_figure(), {}, view="back")


# ------------------------------------------------------------------------------------------------ profile gestures
def test_a_side_rig_knows_every_gesture_and_does_them_forward():
    front, side = R.poses_for(ARJUN), R.poses_for(side_rig())
    stances = set(R.stance_names(ARJUN)) - {"standing"}                     # a side view is only ever standing
    assert set(front) - stances <= set(side)                                # one pose track plays on every rig
    assert side[R.STANCE] == side["standing"] == {"facing": "right"}
    s = R.scale_of(ARJUN)
    g = R.library()["gestures"]["point"]["pose"]
    assert side["point_r"]["shoulder_r"] == g["shoulder_r"]                # + is forward on the right arm
    assert side["point_l"]["shoulder_l"] == -g["shoulder_r"]               # the left arm points forward too
    assert side["slump"]["head_nod"] == R._scaled(R.library()["gestures"]["slump"]["pose"], s)["head_nod"]
    assert side["shrug"]["elbow_l"] == -side["shrug"]["elbow_r"]
    assert R.profile_pose({"lean": 3, "shoulder_l": 20, "reach_l": ["ear_l", 24, 8]}) == {
        "lean": 3, "shoulder_l": -20, "reach_l": ["ear_l", 24, 8]}


# ------------------------------------------------------------------------------------------------ the gait
GAIT_JS = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(0, "utf8"));
const r = Hose.create(job.rig, { rest: { facing: "right" } }), rest = r.full("rest"), w = job.walk, out = [];
for (const t of job.times) {
  const P = r.walk(rest, w, t); r.set(P);
  const s = w.dist * Hose.walkEase((t - w.t) / w.dur), st = r.state.pts;
  out.push({ t, s, same: P === rest, body_y: P.body_y, fx: [P.foot_x_l, P.foot_x_r], fy: [P.foot_y_l, P.foot_y_r],
             knee: [st.knee_l, st.knee_r], hip: [st.hip_l, st.hip_r], foot: [st.foot_l, st.foot_r] });
}
const steps = job.dists.map((d) => Hose.walkSteps(job.rig, d, job.stepdur));
process.stdout.write(JSON.stringify({ out, steps, gait: Hose.GAIT }));
"""


def gait(times, walk, dists=(), stepdur=1.6) -> dict:
    job = {"rig": side_rig(), "walk": walk, "times": times, "dists": list(dists), "stepdur": stepdur}
    p = subprocess.run(["node", "-e", GAIT_JS, str(HOSE)], input=json.dumps(job), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def _leg() -> float:
    return sum(ARJUN["legs"][k]["thigh"] + ARJUN["legs"][k]["shin"] for k in "lr") / 2


@needs_node
def test_planted_feet_stay_put_on_the_ground_while_the_body_goes_on():
    w = {"t": 1.0, "dur": 1.8, "steps": 3, "settle": 0.12, "dist": 0.62 * _leg() * 3}
    sd = w["dur"] / w["steps"]
    for i in range(w["steps"]):                      # inside each step: the foot that is down does not move
        a, b = w["t"] + i * sd + 0.02, w["t"] + (i + 1) * sd - 0.02
        got = gait([a + (b - a) * k / 6 for k in range(7)], w)["out"]
        world = [[o["fx"][j] + o["s"] for o in got] for j in (0, 1)]
        down = [j for j in (0, 1) if all(abs(o["fy"][j]) < 1e-6 for o in got)]
        assert len(down) == 1
        assert max(world[down[0]]) - min(world[down[0]]) < 0.5        # planted where it landed
        assert min(o["fy"][1 - down[0]] for o in got) < -5              # the other one lifts in an arc


@needs_node
def test_the_walk_bobs_bends_the_knees_forward_and_closes_up():
    w = {"t": 1.0, "dur": 1.8, "steps": 3, "settle": 0.12, "dist": 0.62 * _leg() * 3}
    got = gait([0.5, 1.0, 1.45, 1.9, 2.79, 2.86, 2.92, 3.5], w)["out"]
    before, start, mid, mid2, _, closing, end, after = got
    assert before["same"] and start["same"] and after["same"]            # outside the walk: the pose as it was
    assert end["same"]                                                   # t + dur + settle: feet together again
    assert max(o["body_y"] for o in (mid, mid2)) > 2                     # the pelvis drops to let both legs reach
    for o in (mid, mid2):
        for j in (0, 1):
            h, k, f = o["hip"][j], o["knee"][j], o["foot"][j]
            line_x = h[0] + (f[0] - h[0]) * (k[1] - h[1]) / (f[1] - h[1])
            assert k[0] >= line_x - 0.5                                  # a bent knee points the way it walks
    assert closing["fy"] != [0, 0] and not closing["same"]               # the trailing foot steps up beside the other


@needs_node
def test_steps_follow_the_distance_within_a_walking_pace():
    L = _leg()
    steps = gait([], {"t": 0, "dur": 1, "steps": 1, "dist": 1}, dists=[0.6 * L, 2 * L, 4 * L, 12 * L], stepdur=1.6)["steps"]
    assert steps == sorted(steps) and steps[0] == 3                      # 1.6 s is at least three steps
    assert steps[-1] <= int(1.6 / 0.3)                                   # never faster than GAIT.step_min a step


# ------------------------------------------------------------------------------------------------ a story's side view
def _bible(tmp_path) -> Path:
    (tmp_path / "characters").mkdir()
    (tmp_path / "characters/ravi_side.svg").write_text(profile_figure())
    bp = tmp_path / "bible.json"
    bp.write_text(json.dumps({"characters": [{"id": "ravi", "svg": "characters/ravi.svg",
                                              "views": {"side": {"svg": "characters/ravi_side.svg"}}}]}))
    return bp


def _views(bp) -> dict:
    return json.loads(bp.read_text())["characters"][0]["views"]


def test_rig_view_keeps_a_rig_with_legs_and_reports_one_without(tmp_path, monkeypatch):
    bp = _bible(tmp_path)
    good = {"ok": True, "rig": {"view": "side", "legs": {}}, "legs": True, "problems": [], "notes": []}
    monkeypatch.setattr(C, "convert", lambda svg, cfg, cid=None, view="front": dict(good))
    assert design.rig_view(bp, {}, "ravi", "side")["ok"]
    e = _views(bp)["side"]
    assert e["hose"] == {"file": "characters/ravi_side_hose.json"} and e["hose_report"]["ok"]
    saved = json.loads((tmp_path / e["hose"]["file"]).read_text())
    assert saved["view"] == "side" and saved["drawing_sha1"]               # stamped with the drawing it came from
    assert design.rig_view(bp, {}, "ravi", "side") is None                   # rigged already: nothing to do
    arms_only = {**good, "legs": False, "notes": ["legs are kept as drawn (arms-only rig): 2 % differed"]}
    monkeypatch.setattr(C, "convert", lambda svg, cfg, cid=None, view="front": dict(arms_only))
    rep = design.rig_view(bp, {}, "ravi", "side", force=True)
    assert not rep["ok"] and "cannot walk with joints" in rep["problems"][0]
    assert "hose" not in _views(bp)["side"] and not (tmp_path / "characters/ravi_side_hose.json").exists()


def test_rig_view_never_fails_the_drawing(tmp_path, monkeypatch):
    bp = _bible(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("chrome went away")

    monkeypatch.setattr(C, "convert", boom)
    rep = design.rig_view(bp, {}, "ravi", "side")
    assert not rep["ok"] and "could not be measured" in rep["problems"][0]
    assert design.rig_view(bp, {}, "nobody", "side") is None


def test_the_cast_page_says_whether_the_side_view_walks_with_joints():
    from reelgen.studio import story_design as sd
    assert sd._joints_text({"hose": {"file": "x"}}) == "Walks with joints"
    assert sd._joints_text({"hose_report": {"problems": ["eye-l draws nothing"]}}) == "Walks as a drawing: eye-l draws nothing"
    assert sd._joints_text({}) is None


# ------------------------------------------------------------------------------------------------ composer and kit
def test_the_composer_mounts_the_side_views_own_rig(tmp_path):
    from reelgen.job import Job
    from tests.test_composer import PLAN2, _reel, creative2, v2_bible
    job_ = Job.load("lucknow-p1")
    bible = copy.deepcopy(v2_bible(job_))
    hero = next(c for c in bible["characters"] if c["id"] == "hero")
    hero["views"] = {"side": {"svg": hero.get("svg") or "characters/hero.svg", "hose": {"file": "characters/hero_side_hose.json"}}}
    # a side rig is made after the front one (rig_view), and acting.rig_key, the one rule, asks for the front rig too
    hero["hose"] = {"file": "characters/hero_hose.json"}
    plan = copy.deepcopy(PLAN2)
    shot = next(s for s in plan["shots"] if any(c["id"] == "hero" for c in s["characters"]))
    next(c for c in shot["characters"] if c["id"] == "hero")["view"] = "side"
    with mock.patch.object(composer.rigmod, "load", return_value=side_rig()):
        composer.assemble(job_, load_config(), plan, bible, creative2(plan), tmp_path / "composition")
    reel = _reel((tmp_path / "composition/index.html").read_text())
    vs = [v for a in reel["actors"].values() for cid, x in a.items() if cid == "hero" for v in x["variants"]]
    side = [v for v in vs if v["view"] == "side"]
    assert side and all(v["rig"] and v["rig_key"] == "hero/side" for v in side)
    assert reel["rigs"]["hero/side"]["view"] == "side"
    assert reel["rig_poses"]["hero/side"]["standing"] == {"facing": "right"}


KIT_JS = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const real = require(spec.hose), calls = [], updaters = [], sets = [], walks = [];
const els = {};
function el(id) { if (!els[id]) els[id] = { id, querySelector: () => el(id + "|q"), querySelectorAll: () => [],
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }) }; return els[id]; }
const document = { getElementById: (id) => el(id), querySelectorAll: () => [] };
let now = 0;
const tl = {};
for (const m of ["fromTo", "to", "set", "from"]) tl[m] = function (target, a, b, c) {
  const id = typeof target === "string" ? target : target && target.id;
  if (m === "fromTo" && b && typeof b.onUpdate === "function") updaters.push(b.onUpdate);
  calls.push(m === "fromTo" ? { m, id, from: a, to: b, t: c, ease: typeof (b && b.ease) } : { m, id, to: a, t: b });
  return tl;
};
tl.time = function (t) { if (t === undefined) return now; now = t; return tl; };
const Hose = Object.assign({}, real, { create: (rig) => ({ at: (track, t) => ({ t }), mount: () => {},
  set: (P) => { sets.push(P); }, walk: (P, w, t) => { walks.push({ w, t }); return Object.assign({}, P, { walked: true }); } }) });
const win = { Hose };
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document, console });
win.kit.build(tl, spec.reel, {});
for (const t of [0.5, 2.0]) { now = t; updaters.forEach((u) => u()); }
process.stdout.write(JSON.stringify({ calls, sets, walks }));
"""


def test_the_kit_hands_a_side_walk_to_the_rig():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    piv = {"body": [300, 880], "head": [300, 350], "arm-l": [300, 382], "arm-r": [300, 382], "leg-l": [300, 640], "leg-r": [300, 640]}
    vs = [{"id": "s1-hero", "view": "front", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv},
          {"id": "s1-hero-v1", "view": "side", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv,
           "rig": True, "rig_key": "hero/side", "held": []}]
    info = {"start": [0.25, 0.8], "scale": 0.5, "appear": 0, "variants": vs, "track": [{"t": 0, "pose": "rest"}],
            "events": [{"t": 1.0, "from": 0, "to": 1, "kind": "turn"}]}
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [
        {"id": "hero", "actions": [{"do": "walk_to", "x": 0.65, "y": 0.8, "t": 1.0, "dur": 2.0}]}]}
    reel = {"plan": {"duration": 6, "shots": [shot], "captions": []}, "mouths": {}, "blinks": {}, "palette": {}, "pivots": {},
            "actors": {"s1": {"hero": info}}, "hosts": {}, "trans": {}, "props": {},
            "rigs": {"hero/side": side_rig()}, "rig_poses": {"hero/side": {"standing": {"facing": "right"}}}}
    spec = {"kit": str(ROOT / "assets/kit/kit.js"), "hose": str(HOSE), "reel": reel}
    p = subprocess.run(["node", "-e", KIT_JS], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    move = [c for c in out["calls"] if c.get("id") == "s1-hero" and c["m"] == "fromTo" and (c["to"] or {}).get("duration") == 2.0]
    assert move and move[0]["ease"] == "function"                        # the gait's own speed curve, not power1.inOut
    assert not [c for c in out["calls"] if c.get("id") in ("s1-hero-v1-leg-l", "s1-hero-v1-leg-r")]   # no group swings
    w = out["walks"][0]["w"]
    assert w["vi"] == 1 and w["dist"] == pytest.approx(0.4 * 1080 / 0.5) and w["steps"] >= 2
    assert any(s.get("walked") for s in out["sets"])                      # the rig drew the walk
