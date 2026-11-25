"""The motion grammar (decision 0037): anticipation, follow-through, squash and stretch, arcs, impacts and the per-look cartoony dial, each checked in the kit (node, fake timeline) and the rig (node, real hose.js)."""
import copy
import json
import re
import shutil
import subprocess

import pytest

from reelgen import character_demo as cd
from reelgen import composer, look_motion, styles
from reelgen import kitsettings as ks
from reelgen import rig as R
from reelgen.config import ROOT, load_config
from reelgen.stages import s5_plan
from reelgen.studio import looks
from tests.test_composer import HARNESS, _hero_info, _mini_reel, _swap_info, _tw, run_kit  # noqa: F401
from tests.test_moved_settings import _html
from tests.test_rig_side import ARJUN, HOSE, _leg, side_rig
from test_studio_looks import ANSWER  # noqa: F401
from test_studio_stories import env  # noqa: F401  (fixture)

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")
KIT = ROOT / "assets/kit/kit.js"
# the fake page has no mouth to copy a "scared" o from: report these elements as missing so the kit skips them
NO_GASP = [f"s1-hero{v}-mouth-gasp" for v in ("", "-v1", "-v2")]


# ------------------------------------------------------------------------------------------------ helpers
def _shot(acting=None, actions=None, end=6.0, start=0.0) -> dict:
    ch = {"id": "hero"}
    if acting:
        ch["acting"] = [{"t": t, "do": do, "dur": dur} for t, do, dur in acting]
    if actions:
        ch["actions"] = actions
    return {"id": "s1", "start": start, "end": end, "characters": [ch]}


def _kit(shot, info=None, props=None, settings=None, plan_extra=None):
    reel = _mini_reel([shot], actors={"s1": {"hero": info or _hero_info()}}, props=props, plan_extra=plan_extra)
    if settings:
        reel["settings"] = settings
    return run_kit(reel, missing=NO_GASP)


def _walk(x, y, t, dur) -> dict:
    return {"do": "walk_to", "x": x, "y": y, "t": t, "dur": dur}


def _actor(calls, m="fromTo"):
    return _tw(calls, "s1-hero", m)


def _head(calls, key):
    return [c for c in _tw(calls, "s1-hero-head", "fromTo") if key in c["to"]]


NODE_RIG = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const Hose = require(spec.hose);
const rig = Hose.create(spec.rig, spec.table);
if (spec.motion) rig.motion = spec.motion;
const f = new Function("Hose", "rig", "args", spec.code);
process.stdout.write(JSON.stringify(f(Hose, rig, spec.args)));
"""


def run_rig(code, args=None, motion=None, rig=None, table=None):
    """Run `code` in node with the real hose.js: `Hose`, `rig` (Hose.create(rig, table), with rig.motion) and `args` in scope."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    rig = rig if rig is not None else ARJUN
    spec = {"hose": str(HOSE), "rig": rig, "table": table if table is not None else R.poses_for(ARJUN),
            "motion": motion, "args": args, "code": code}
    p = subprocess.run(["node", "-e", NODE_RIG], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


# the same fake timeline as tests.test_composer.HARNESS, but every vars object is deep-copied with functions turned
# into "fn:<name>" (JSON.stringify drops them, and the rig walk's ease is a function); optional real hose.js
HARNESS_FN = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const calls = [];
const els = {};
function el(id) {
  if (!els[id]) els[id] = { id: id, querySelector: () => el(id + "|q"), querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }) };
  return els[id];
}
const document = { getElementById: (id) => (spec.missing || []).includes(id) ? null : el(id), querySelectorAll: () => [] };
function clean(v) {
  if (typeof v === "function") return "fn:" + (v.name || "anon");
  if (Array.isArray(v)) return v.map(clean);
  if (v && typeof v === "object") { const o = {}; for (const k in v) o[k] = clean(v[k]); return o; }
  return v;
}
let now = 0;
const tl = {};
for (const m of ["fromTo", "to", "set", "from"]) tl[m] = function (target, a, b, c) {
  const id = typeof target === "string" ? target : target && target.id;
  calls.push(m === "fromTo" ? { m, id, from: clean(a), to: clean(b), t: c } : { m, id, to: clean(a), t: b });
  return tl;
};
tl.time = function (t) { if (t === undefined) return now; now = t; return tl; };
const win = {};
if (spec.hose) {
  const real = require(spec.hose);
  win.Hose = Object.assign({}, real, { create: () => ({ at: (track, t) => ({ t }), mount: () => {}, set: () => {},
    walk: (P) => P }) });
}
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document, console });
win.kit.build(tl, spec.reel, {});
process.stdout.write(JSON.stringify({ calls }));
"""


def run_kit_fn(reel, hose=False) -> list:
    if not shutil.which("node"):
        pytest.skip("node not installed")
    spec = {"kit": str(KIT), "reel": reel, "hose": str(HOSE) if hose else None, "missing": NO_GASP}
    p = subprocess.run(["node", "-e", HARNESS_FN], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["calls"]


def _scale_vars(calls):
    """(id, vars) of every recorded from/to vars object that has both scaleX and scaleY."""
    out = []
    for c in calls:
        for v in (c.get("from"), c.get("to")):
            if isinstance(v, dict) and "scaleX" in v and "scaleY" in v:
                out.append((c.get("id"), v))
    return out


# ================================================================================================ anticipation
def test_rig_track_winds_up_before_every_move():
    """Anticipation: every pose move in a rig track is preceded by a short counter-move key (part < 0)."""
    antic = {"share": 0.15, "dur": 0.13}
    keys = R.track(0.0, [{"t": 1.0, "pose": "shrug"}, {"t": 3.0, "pose": "explain_r"}], antic=antic)
    moves = [k for k in keys if k["pose"] != "rest" and "part" not in k]
    assert [m["pose"] for m in moves] == ["shrug", "explain_r"]
    for m in moves:
        wind = [k for k in keys if k["pose"] == m["pose"] and k.get("part") == pytest.approx(-0.15)]
        assert len(wind) == 1
        assert wind[0]["dur"] == pytest.approx(0.13) and wind[0]["ease"] == "inOut"
        assert wind[0]["t"] == pytest.approx(m["t"] - 0.13)
    assert [k["t"] for k in keys] == sorted(k["t"] for k in keys)
    # a move too close to the start is pushed back so its wind-up fits
    early = R.track(0.0, [{"t": 0.05, "pose": "shrug"}], antic=antic)
    move = next(k for k in early if k["pose"] == "shrug" and "part" not in k)
    wind = next(k for k in early if k.get("part") is not None)
    assert move["t"] == pytest.approx(0.13) and wind["t"] == pytest.approx(0.0)
    # no antic: the old track
    plain = R.track(0.0, [{"t": 1.0, "pose": "shrug"}, {"t": 3.0, "pose": "explain_r"}])
    assert not [k for k in plain if "part" in k]


@needs_node
def test_hose_anticipation_key_goes_the_other_way_then_the_move_lands():
    """Anticipation: a key with part -0.15 puts the body 15 % of the move the other way before the move itself."""
    track = [{"t": 0, "pose": "rest"},
             {"t": 0.87, "pose": "explain_r", "dur": 0.13, "ease": "inOut", "part": -0.15},
             {"t": 1.0, "pose": "explain_r", "dur": 0.3, "ease": "back"}]
    got = run_rig("return {rest: rig.full('rest'), tg: rig.full('explain_r'), a: rig.at(args, 1.0), b: rig.at(args, 1.31),"
                  " c: rig.at(args, 0.8)};", args=track)
    rest, tg = got["rest"], got["tg"]
    for ch in ("lean", "shoulder_r"):
        assert tg[ch] != rest[ch]
        assert (got["a"][ch] - rest[ch]) / (tg[ch] - rest[ch]) == pytest.approx(-0.15, abs=0.01)
    assert got["b"]["shoulder_r"] == pytest.approx(tg["shoulder_r"], abs=1e-6)   # back ease ends exactly on the pose
    assert got["c"]["shoulder_r"] == pytest.approx(rest["shoulder_r"], abs=1e-9)
    assert got["c"]["lean"] == pytest.approx(rest["lean"], abs=1e-9)


def test_kit_pulse_winds_up_before_a_head_tilt_and_a_lean():
    """Anticipation: a drawn head tilt and lean first go 15 % the other way for 0.13 s, then land on time past the peak."""
    calls = _kit(_shot(acting=[(2.0, "head_tilt_right", 0.8)]))
    h = _head(calls, "rotation")
    assert h[0]["t"] == pytest.approx(1.87) and h[0]["to"]["rotation"] == pytest.approx(-1.2)
    assert h[0]["to"]["duration"] == pytest.approx(0.13)
    assert h[1]["t"] == pytest.approx(2.0) and h[1]["from"]["rotation"] == pytest.approx(-1.2)
    assert h[1]["to"]["rotation"] == 8 and h[1]["to"]["ease"].startswith("back.out")
    lean = [c for c in _actor(_kit(_shot(acting=[(2.0, "lean_in", 0.8)]))) if "rotation" in c["to"]]
    assert lean[0]["t"] == pytest.approx(1.87) and lean[0]["to"]["rotation"] == pytest.approx(-0.75)


def test_kit_walks_wind_up_leaning_back_and_sinking():
    """Anticipation: a drawn walk leans back (away from where it goes) and sinks, area kept, then lets go on its first step."""
    calls = _kit(_shot(actions=[_walk(0.65, 0.8, 1.0, 2.0)], end=8.0))
    wind = [c for c in _actor(calls) if c["t"] == pytest.approx(0.87)][0]["to"]
    assert wind["rotation"] == -3 and wind["scaleY"] < 1
    assert wind["scaleX"] * wind["scaleY"] == pytest.approx(1, abs=0.02)
    let_go = [c for c in _actor(calls) if c["t"] == pytest.approx(1.0) and c["from"].get("rotation") == -3][0]
    assert let_go["to"]["rotation"] == 0 and let_go["to"]["scaleX"] == let_go["to"]["scaleY"] == 1


@needs_node
def test_hose_gait_winds_up_before_the_first_step():
    """Anticipation: Rig.walk leans the body back and sinks it for `antic` s before the walk starts; without antic it does not."""
    L = _leg()
    w = {"t": 1.0, "dur": 1.8, "steps": 3, "settle": 0.12, "dist": 0.62 * L * 3, "antic": 0.13, "lean_back": 3, "dip": 0.03}
    code = ("const P = rig.full('rest'), w = args.w, plain = Object.assign({}, w, {antic: 0});"
            "const a = rig.walk(P, w, 1.0), b = rig.walk(P, w, 0.8), c = rig.walk(P, plain, 1.0);"
            "return {lean: P.lean, body_y: P.body_y, a: {lean: a.lean, body_y: a.body_y, same: a === P}, b_same: b === P,"
            " c_same: c === P};")
    got = run_rig(code, args={"w": w}, table={"rest": {"facing": "right"}}, rig=side_rig())
    assert got["a"]["lean"] == pytest.approx(got["lean"] - 3) and got["a"]["body_y"] > got["body_y"]
    assert got["b_same"] and got["c_same"]


def test_the_eyes_lead_the_head_and_look_the_way_a_turn_goes():
    """Anticipation: the eyes move 0.08 s before the head's wind-up; before a turn they look the way it turns."""
    calls = _kit(_shot(acting=[(2.0, "head_tilt_right", 0.8)]))
    eyes = [c for c in _tw(calls, "s1-hero-eyes", "fromTo") if "x" in c["to"]]
    assert eyes[0]["t"] == pytest.approx(2.0 - 0.13 - 0.08) and eyes[0]["to"]["x"] == 3
    assert eyes[0]["t"] < _head(calls, "rotation")[0]["t"]
    turn = run_kit(_mini_reel([{"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero"}]}],
                              actors={"s1": {"hero": _swap_info()}}))
    lead = [c for c in _tw(turn, "s1-hero-eyes", "fromTo") if "x" in c["to"]][0]
    assert lead["t"] == pytest.approx(1.92) and lead["to"]["x"] == -4     # front -> three-quarter facing left
    back = [c for c in _tw(turn, "s1-hero-eyes", "set") if c["to"].get("x") == 0]
    assert back and back[0]["t"] == pytest.approx(2.08)


def test_an_orbit_swap_is_not_a_turn_the_eyes_stay():
    """Anticipation: when the camera orbits (the swap is the camera's, `by: camera`) the eyes don't look ahead."""
    info = _swap_info()
    info["events"][0]["by"] = "camera"
    calls = run_kit(_mini_reel([{"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero"}]}],
                               actors={"s1": {"hero": info}}))
    assert not [c for c in _tw(calls, "s1-hero-eyes", "fromTo") if "x" in c["to"]]
    assert _tw(calls, "s1-hero-var", "fromTo")                 # the swap itself still plays


# ================================================================================================ follow-through
@needs_node
def test_hose_joints_down_an_arm_arrive_later_and_overshoot_more():
    """Follow-through: shoulder, elbow and wrist trail the body by rig.motion.lag a step and overshoot more each step."""
    track = [{"t": 0, "pose": "rest"}, {"t": 1.0, "pose": "explain_r", "dur": 0.3, "ease": "back"}]
    code = ("const out = [], n = Math.round(0.6 * 300);"
            "for (let i = 0; i <= n; i++) out.push(rig.at(args, 1.0 + i / 300));"
            "const t = 1.0 + 0.3 + 3 * 0.033 + 0.01;"
            "return {rest: rig.full('rest'), tg: rig.full('explain_r'), out, end: rig.at(args, t), chans: Hose.channels};")
    chans = ("lean", "shoulder_r", "elbow_r", "wrist_r")
    got = run_rig(code, args=track, motion={"lag": 0.033, "overshoot": 0.15})
    rest, tg = got["rest"], got["tg"]
    prog = {c: [(p[c] - rest[c]) / (tg[c] - rest[c]) for p in got["out"]] for c in chans}
    first = {c: next(i for i, v in enumerate(prog[c]) if v >= 0.5) / 300 for c in chans}
    assert first["lean"] <= first["shoulder_r"] <= first["elbow_r"] <= first["wrist_r"]
    assert first["wrist_r"] - first["lean"] >= 0.066 - 1e-9
    peak = {c: max(prog[c]) for c in chans}
    assert peak["wrist_r"] > peak["elbow_r"] > peak["shoulder_r"] > peak["lean"] - 1e-9
    assert peak["wrist_r"] > 1.0
    for ch in got["chans"]:
        if isinstance(tg.get(ch), (int, float)):
            assert got["end"][ch] == pytest.approx(tg[ch], abs=1e-6), ch
    # without rig.motion every channel moves together
    flat = run_rig(code, args=track)
    fprog = {c: [(p[c] - rest[c]) / (tg[c] - rest[c]) for p in flat["out"]] for c in chans}
    ff = [next(i for i, v in enumerate(fprog[c]) if v >= 0.5) / 300 for c in chans]
    assert max(ff) - min(ff) <= 1 / 300 + 1e-9


def test_kit_head_trails_a_lean_goes_past_and_settles():
    """Follow-through: the head turns against a lean, goes past when the body stops, settles; the same coming back."""
    calls = _kit(_shot(acting=[(2.0, "lean_in", 0.8)]))
    h = _head(calls, "rotation")
    assert len(h) == 6
    out, back = h[:3], h[3:]
    assert [c["to"]["rotation"] for c in out[:2]] == [pytest.approx(-1.75), pytest.approx(1.05)]
    assert out[0]["t"] == pytest.approx(2.0) and out[2]["to"]["rotation"] == 0 and out[2]["to"]["ease"].startswith("back.out")
    assert [c["to"]["rotation"] for c in back[:2]] == [pytest.approx(1.75), pytest.approx(-1.05)]
    assert back[0]["t"] == pytest.approx(2.0 + 0.25 + 0.8) and back[2]["to"]["rotation"] == 0
    assert back[2]["to"]["ease"].startswith("back.out")
    assert all(c["to"]["svgOrigin"] == "300 350" for c in h)


def test_kit_a_walks_stop_leans_past_and_settles():
    """Follow-through: at the end of a drawn walk the body leans +3 degrees past the way it went and settles back."""
    calls = _kit(_shot(actions=[_walk(0.65, 0.8, 1.0, 2.0)], end=8.0))
    past = [c for c in _actor(calls) if c["t"] == pytest.approx(2.96)][0]
    assert past["to"]["rotation"] == 3
    settle = [c for c in _actor(calls) if c["t"] == pytest.approx(3.08) and c["from"].get("rotation") == 3][0]
    assert settle["to"]["rotation"] == 0 and settle["to"]["ease"].startswith("back.out")


def test_walks_in_a_row_go_on_without_stopping_between_them():
    """Follow-through / anticipation: a walk straight into another (gap < 0.3 s) neither leans past a stop nor winds up again."""
    calls = _kit(_shot(actions=[_walk(0.45, 0.8, 1.0, 1.0), _walk(0.65, 0.8, 2.1, 1.0)], end=8.0))
    rot = [(c["t"], c["to"]["rotation"]) for c in _actor(calls) if "rotation" in c["to"]]
    assert (0.87, -3) in rot                                   # the first walk winds up
    assert not [r for r in rot if 1.9 < r[0] < 2.2]           # no stop at 2.0, no wind-up before 2.1
    assert (3.06, 3) in rot                                    # the last one stops: it leans past and settles


GAIT_W = {"t": 1.0, "dur": 1.8, "steps": 3, "settle": 0.12, "antic": 0.13, "lean_back": 3, "dip": 0.03}


def _gait_w(**extra) -> dict:
    return {**GAIT_W, "dist": 0.62 * _leg() * 3, **extra}


@needs_node
def test_hose_gait_head_nods_after_the_stop_with_follow_head():
    """Follow-through: the spec's walk {follow: 0, follow_head: 4.5, follow_dur: 0.35} nods the head after the stop."""
    w = _gait_w(follow=0, follow_head=4.5, follow_dur=0.35, lag=0.033)
    code = ("const P = rig.full('rest'), w = args.w, end = w.t + w.dur, out = [];"
            "for (let t = end; t <= end + 0.36; t += 0.01) out.push(rig.walk(P, w, t).head_tilt);"
            "const late = rig.walk(P, w, end + 0.35 + 0.001);"
            "return {head: P.head_tilt, out, late_same: late === P};")
    got = run_rig(code, args={"w": w}, table={"rest": {"facing": "right"}}, rig=side_rig())
    assert max(got["out"]) > got["head"] + 0.1 and got["late_same"]


@needs_node
def test_hose_gait_follow_through_leans_past_and_nods_then_stops():
    """Follow-through: with `follow` set, Rig.walk leans past and nods the head after the stop, then returns the pose itself."""
    w = _gait_w(follow=3, follow_dur=0.35, lag=0.033)
    code = ("const P = rig.full('rest'), w = args.w, end = w.t + w.dur, lean = [], head = [];"
            "for (let t = end + 0.14; t <= end + 0.34; t += 0.01) { const o = rig.walk(P, w, t); lean.push(o.lean); head.push(o.head_tilt); }"
            "const late = rig.walk(P, w, end + 0.35), inside = rig.walk(P, w, end + 0.3);"
            "return {lean: P.lean, head: P.head_tilt, lean_s: lean, head_s: head, late_same: late === P, inside_same: inside === P};")
    got = run_rig(code, args={"w": w}, table={"rest": {"facing": "right"}}, rig=side_rig())
    assert max(got["lean_s"]) > got["lean"] + 0.5 and max(got["head_s"]) > got["head"] + 0.1
    assert got["late_same"] and not got["inside_same"]


@needs_node
def test_hose_gait_forearms_come_after_the_upper_arms():
    """Follow-through (overlapping action): with `lag` the forearm is 2 x lag behind the upper arm; no lag, no delay."""
    L = _leg()
    code = ("const P = rig.full('rest'), w = args.w, nolag = Object.assign({}, w, {lag: 0}), t = args.t, out = {};"
            "out.lag = rig.walk(P, w, t); out.none = rig.walk(P, nolag, t); out.back = rig.walk(P, nolag, t - 0.066);"
            "return {lag: {s: out.lag.shoulder_r, e: out.lag.elbow_r}, none: {s: out.none.shoulder_r, e: out.none.elbow_r},"
            " back: {e: out.back.elbow_r}};")
    w = {"t": 1.0, "dur": 1.8, "steps": 3, "settle": 0.12, "dist": 0.62 * L * 3, "lag": 0.033}
    for t in (1.55, 1.9, 2.2):
        got = run_rig(code, args={"w": w, "t": t}, table={"rest": {"facing": "right"}}, rig=side_rig())
        assert got["lag"]["s"] == pytest.approx(got["none"]["s"], abs=1e-6)          # the upper arm leads
        assert got["lag"]["e"] == pytest.approx(got["back"]["e"], abs=0.5)           # the forearm is 0.066 s late


# ================================================================================================ squash and stretch
def _all_moves_reel():
    info = _swap_info()
    for v in info["variants"]:
        v["pivots"] = copy.deepcopy(_hero_info()["variants"][0]["pivots"])
    info["events"] = [{"t": 12.0, "from": 0, "to": 1, "kind": "turn"}, {"t": 14.0, "from": 1, "to": 2, "kind": "pose_to"}]
    shot = _shot(acting=[(1.0, "flinch", 0.5), (3.0, "scared", 1.5), (5.0, "brows_raise", 0.6), (5.0, "eyes_wide", 0.6)],
                 actions=[_walk(0.65, 0.8, 7.0, 2.0), _walk(0.3, 0.8, 10.0, 0.4)], end=20.0)
    props = {"s1": {"cow": {"id": "cow", "held_by": None, "enter_t": 16.0, "motion": "slide_in", "pivots": {}, "anchors": []},
                    "box": {"id": "box", "held_by": None, "enter_t": 16.0, "motion": "pop", "pivots": {}, "anchors": []}}}
    return _mini_reel([shot], actors={"s1": {"hero": info}}, props=props)


def test_every_kit_squash_and_stretch_keeps_the_area():
    """Squash and stretch: every tween that sets both scaleX and scaleY keeps scaleX * scaleY = 1; no uniform shrink."""
    calls = run_kit(_all_moves_reel(), missing=NO_GASP)
    pairs = _scale_vars(calls)
    assert pairs
    for cid, v in pairs:
        assert v["scaleX"] * v["scaleY"] == pytest.approx(1, abs=0.02), (cid, v)
    ids = {cid for cid, _ in pairs}
    assert "s1-hero" in ids and "s1-hero-head" in ids
    assert any(i.endswith("-var") for i in ids)
    assert any(i.startswith("s1-prop-") for i in ids)
    for c in _actor(calls) + _actor(calls, "to"):
        for v in (c.get("from"), c.get("to")):
            if isinstance(v, dict) and "scale" in v:
                assert v["scale"] == 1, c


def test_flinch_squashes_at_full_speed_and_drops_keeping_volume():
    """Squash and stretch / slow in-slow out: a flinch squashes the body (area kept) on expo.out and drops 8 px with it."""
    calls = _kit(_shot(acting=[(1.0, "flinch", 0.5)]))
    first = [c for c in _actor(calls) if "scaleX" in c["to"]][0]
    assert first["t"] == 1.0 and first["to"]["scaleX"] > 1 > first["to"]["scaleY"]
    assert first["to"]["scaleX"] * first["to"]["scaleY"] == pytest.approx(1, abs=0.01)
    assert first["to"]["ease"] == "expo.out" and first["to"]["duration"] == pytest.approx(0.08)
    drops = [c for c in _actor(calls, "to") if isinstance(c["to"].get("y"), str)]
    assert (drops[0]["t"], drops[0]["to"]["y"]) == (1.0, "+=8")
    assert drops[1]["to"]["y"] == "-=8" and drops[1]["t"] > 1.0


@needs_node
def test_hose_squash_keeps_the_area():
    """Squash and stretch: the rig's squash scales the figure so that area stays 1 (squash and stretch)."""
    code = ("const out = {};"
            "for (const q of [0.1, -0.05]) { rig.set(Object.assign({}, rig.full('rest'), {squash: q}));"
            " out[q] = [rig.state.rootM[0], rig.state.rootM[3]]; }"
            "return out;")
    got = run_rig(code)
    for q in ("0.1", "-0.05"):
        assert got[q][0] * got[q][1] == pytest.approx(1, abs=1e-9)
    assert got["0.1"][1] < 1 < got["0.1"][0] and got["-0.05"][1] > 1


def test_fast_moves_stretch_and_slow_ones_do_not():
    """Squash and stretch: a dash stretches along the way it goes, a slow walk of the same distance does not; props slide stretched."""
    dash = _kit(_shot(actions=[_walk(0.55, 0.8, 1.0, 0.4)]))
    # at the walk's t the wind-up lets go (scale 1) and the stretch starts; the stretch is the one that leaves scale 1
    s = [c for c in _actor(dash) if c["t"] == 1.0 and c["to"].get("scaleX", 1) != 1][0]["to"]
    assert s["scaleX"] > 1 > s["scaleY"] and s["scaleX"] == pytest.approx(1.06, abs=0.005)
    assert s["scaleX"] * s["scaleY"] == pytest.approx(1, abs=0.02)
    slow = _kit(_shot(actions=[_walk(0.55, 0.8, 1.0, 2.0)], end=8.0))
    # a slow walk only squashes a little as each foot lands (contact squash 3 %); it never reaches the stretch
    sx = [c["to"]["scaleX"] for c in _actor(slow) if "scaleX" in c["to"]]
    assert sx and max(sx) < 1.05
    props = {"s1": {"cow": {"id": "cow", "held_by": None, "enter_t": 2.0, "motion": "slide_in", "pivots": {}, "anchors": []}}}
    pc = _kit(_shot(), props=props)
    first = [c for c in _tw(pc, "s1-prop-cow", "fromTo") if "scaleX" in c["to"]][0]["to"]
    assert first["scaleX"] > 1 > first["scaleY"]


def test_the_face_squashes_then_stretches_once():
    """Squash and stretch: on surprise the head squashes, stretches as it pops, then settles, once however many cues."""
    calls = _kit(_shot(acting=[(2.0, "brows_raise", 0.6), (2.0, "eyes_wide", 0.6)]))
    h = _head(calls, "scaleY")
    assert len(h) == 3
    assert h[0]["t"] == pytest.approx(1.87) and h[0]["to"]["scaleY"] < 1
    assert h[1]["to"]["scaleY"] > 1
    assert h[2]["to"]["scaleY"] == 1 and h[2]["to"]["ease"].startswith("back.out")


# ================================================================================================ arcs
def test_a_step_rides_an_arc():
    """Arcs: a step lifts mid-way (y up then down) while it slides 2 % past its end and settles back."""
    calls = _kit(_shot(acting=[(1.0, "step_forward", 0.7)]))
    tos = _actor(calls, "to")
    x = [c for c in tos if isinstance(c["to"].get("x"), str)]
    assert (x[0]["t"], x[0]["to"]["x"], x[0]["to"]["duration"]) == (1.0, "+=40.8", 0.5)
    assert (x[1]["t"], x[1]["to"]["x"]) == (1.5, "+=-0.8")
    y = [c for c in tos if isinstance(c["to"].get("y"), str) and c["to"]["y"] != "+=8"]
    assert (y[0]["t"], y[0]["to"]["y"], y[0]["to"]["duration"]) == (1.0, "-=3.2", 0.25)
    assert (y[1]["t"], y[1]["to"]["y"]) == (1.25, "+=3.2")


def test_an_eye_look_curves():
    """Arcs: an eye look travels on a curve, a y bump out and back while x goes across."""
    calls = _kit(_shot(acting=[(1.0, "look_left", 0.6)]))
    eyes = _tw(calls, "s1-hero-eyes", "fromTo")
    assert [c for c in eyes if c["to"].get("x") == -7][0]["t"] == 1.0
    bump = [c for c in eyes if "y" in c["to"]]
    assert (bump[0]["t"], bump[0]["from"]["y"], bump[0]["to"]["y"]) == (1.0, 0, 1.4)
    assert bump[0]["to"]["duration"] == pytest.approx(0.125)
    assert bump[1]["t"] == pytest.approx(1.125) and bump[1]["from"]["y"] == 1.4 and bump[1]["to"]["y"] == 0


# ================================================================================================ slow in and slow out
def test_impacts_hit_at_full_speed_and_land_past_rest():
    """Slow in / slow out: a scare hits on expo.out; a pose change accelerates into the landing then settles past rest."""
    scared = _kit(_shot(acting=[(1.0, "scared", 1.5)]))
    eyes = [c for c in _tw(scared, "s1-hero-eyes", "fromTo") if c["t"] == 1.0 and "scale" in c["to"]][0]
    assert eyes["to"]["ease"] == "expo.out"
    swap = run_kit(_mini_reel([{"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero"}]}],
                              actors={"s1": {"hero": _swap_info()}}), missing=NO_GASP)
    old = [c for c in _tw(swap, "s1-hero-v1-var", "fromTo") if c["t"] == 4.0][0]
    new = _tw(swap, "s1-hero-v2-var", "fromTo")[0]
    assert old["to"]["ease"] == "power2.in" and new["to"]["ease"].startswith("back.out")


ALL_ACTING = ["brows_raise", "brows_furrow", "eyes_wide", "eyes_narrow", "look_left", "look_right", "look_up", "look_down",
              "head_tilt_left", "head_tilt_right", "nod", "head_shake", "flinch", "shiver", "arm_raise_l", "arm_raise_r",
              "point_l", "point_r", "lean_in", "step_back", "step_forward", "scared", "freeze"]
NO_EASE = ("none", "linear", "power0", "power0.none")


def _lint_ease(calls):
    """Every fromTo / to on the hero: (is a shiver tween, offending call or None)."""
    bad, shivers = [], 0
    for c in calls:
        if c["m"] not in ("fromTo", "to") or not str(c.get("id") or "").startswith("s1-hero"):
            continue
        ease = (c["to"] or {}).get("ease")
        if (c["m"] == "to" and (c["to"] or {}).get("duration") == 0.04 and ease == "none"
                and isinstance(c["to"].get("x"), str) and c["to"]["x"].startswith("+=")):
            shivers += 1
            continue
        if not ease or (isinstance(ease, str) and not ease.startswith("fn:") and ease in NO_EASE):
            bad.append(c)
    return bad, shivers


def test_lint_no_linear_ease_on_any_drawn_character_move():
    """Slow in / slow out (lint): nothing a drawn character does is on a linear or missing ease, except a shiver."""
    acting = [{"t": 2.0 * i + 1.0, "do": do, "dur": 0.8} for i, do in enumerate(ALL_ACTING)]
    shot = {"id": "s1", "start": 0.0, "end": 60.0, "characters": [{"id": "hero", "acting": acting,
            "actions": [_walk(0.65, 0.8, 50.0, 2.0)]}]}
    reel = _mini_reel([shot], actors={"s1": {"hero": _hero_info()}}, plan_extra={"duration": 60})
    calls = run_kit_fn(reel)
    assert [c for c in calls if c["m"] == "fromTo" and str(c["id"]).startswith("s1-hero")]
    bad, shivers = _lint_ease(calls)
    assert shivers >= 2                                   # the exception is exercised
    assert not bad, bad[:3]


def test_lint_no_linear_ease_on_a_rigged_side_walk():
    """Slow in / slow out (lint): a rigged side walk moves the actor on the gait's own function ease, never linear."""
    piv = {"body": [300, 880], "head": [300, 350], "arm-l": [300, 382], "arm-r": [300, 382], "leg-l": [300, 640], "leg-r": [300, 640]}
    vs = [{"id": "s1-hero", "view": "front", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv},
          {"id": "s1-hero-v1", "view": "side", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": piv,
           "rig": True, "rig_key": "hero/side", "held": []}]
    info = {"start": [0.25, 0.8], "scale": 0.5, "appear": 0, "variants": vs, "track": [{"t": 0, "pose": "rest"}],
            "events": [{"t": 1.0, "from": 0, "to": 1, "kind": "turn"}]}
    shot = {"id": "s1", "start": 0.0, "end": 6.0, "characters": [{"id": "hero", "actions": [_walk(0.65, 0.8, 1.0, 2.0)]}]}
    reel = {"plan": {"duration": 6, "shots": [shot], "captions": []}, "mouths": {}, "blinks": {}, "palette": {}, "pivots": {},
            "actors": {"s1": {"hero": info}}, "hosts": {}, "trans": {}, "props": {},
            "rigs": {"hero/side": side_rig()}, "rig_poses": {"hero/side": {"standing": {"facing": "right"}}}}
    calls = run_kit_fn(reel, hose=True)
    move = [c for c in calls if c.get("id") == "s1-hero" and c["m"] == "fromTo" and c["to"].get("duration") == 2.0]
    assert move and move[0]["to"]["ease"].startswith("fn:")
    bad, _ = _lint_ease(calls)
    assert not bad, bad[:3]


# ================================================================================================ the dial
def test_with_dial_scales_the_amounts_but_not_the_timings():
    """The dial: 0 grounds the amounts (x0.4), 0.5 leaves them, 1 exaggerates them (x1.8); timings are never scaled."""
    d = ks.GRAMMAR_DEFAULTS
    low = ks.with_dial({"motion_cartoon": 0})
    assert low["motion_anticipation"] == pytest.approx(0.06) and low["motion_squash"] == pytest.approx(0.032)
    for cfg in ({}, {"motion_cartoon": 0.5}):
        mid = ks.with_dial(cfg)
        assert all(ks.get(mid, k) == d[k] for k in ks.DIAL_SCALED)
    high = ks.with_dial({"motion_cartoon": 1})
    assert high["motion_squash"] == pytest.approx(0.08 * 1.8) and high["motion_anticipation"] == pytest.approx(0.27)
    for cfg in (low, high):
        for k in ("motion_anticipation_dur", "motion_settle", "motion_lag"):
            assert ks.get(cfg, k) == d[k]
    assert ks.anticipation({"motion_cartoon": 1}) == {"share": 0.27, "dur": 0.13}
    assert ks.dial_factor(0.25) == pytest.approx(0.7)


def test_the_page_gets_the_dial_scaled_numbers(tmp_path):
    """The dial: the composition's REEL.settings carry the scaled amounts; a default config sends no grammar settings."""
    def reel(cfg, sub):
        h = _html(tmp_path / sub, cfg)
        return json.loads(re.search(r"window\.REEL = (\{.*?\});</script>", h, re.S).group(1).replace("<\\/", "</"))
    loud = reel({**load_config(), "motion_cartoon": 1.0}, "a")
    assert loud["settings"]["motion_squash"] == pytest.approx(0.144)
    assert loud["settings"]["motion_anticipation"] == pytest.approx(0.27)
    plain = reel(load_config(), "b")
    assert not [k for k in (plain.get("settings") or {}) if k in ks.GRAMMAR_DEFAULTS]


def _look(name, style=None, md=None):
    d = styles.LIB_LOOKS / name
    d.mkdir(parents=True)
    if style is not None:
        (d / "style.json").write_text(json.dumps({"style": style}))
    if md is not None:
        (d / "look.md").write_text(md)
    return name


def test_look_dial_sources(env):  # noqa: F811
    """The dial: set by the look's style, else built in, else read from its Motion notes (characters only), else none."""
    _look("set_by_style", style={"cartoon": 0.9})
    assert look_motion.cartoon("set_by_style") == (0.9, "set by the look")
    assert look_motion.cartoon("dark_storybook") == (0.25, "the built-in look")
    assert look_motion.cartoon("cartoon_stage")[0] == 0.75
    _look("bouncy", md="# Look\n\n## Motion\n- Characters act with squash and stretch, bouncy and snappy.\n")
    v, src = look_motion.cartoon("bouncy")
    assert v > 0.5 and src == "read from its motion notes"
    _look("calm", md="# Look\n\n## Motion\n- The characters move slowly, gentle and deadpan.\n")
    assert look_motion.cartoon("calm")[0] < 0.5
    _look("cam_only", md="# Look\n\n## Motion\n- The camera pushes in slowly.\n")
    assert look_motion.cartoon("cam_only") is None
    assert look_motion.apply({}, "set_by_style")["motion_cartoon"] == 0.9
    assert look_motion.apply({}, None) == {}
    assert look_motion.read_dial("") is None


@pytest.mark.parametrize("value", [0, 0.4, 1])
def test_validate_look_accepts_a_dial_in_range(value):
    """The dial: validate_look accepts style.cartoon from 0 to 1."""
    a = copy.deepcopy(ANSWER)
    a["style"]["cartoon"] = value
    looks.validate_look(a)


def test_validate_look_accepts_a_missing_dial_and_rejects_bad_ones():
    """The dial: a missing cartoon is fine; out of range, text and booleans are rejected (so the look writer retries)."""
    looks.validate_look(copy.deepcopy(ANSWER))
    for bad in (1.5, -0.1, "x", True):
        a = copy.deepcopy(ANSWER)
        a["style"]["cartoon"] = bad
        with pytest.raises(ValueError):
            looks.validate_look(a)


# ================================================================================================ the animation test
RAVI = {"id": "ravi", "name": "Ravi", "svg": "characters/ravi.svg"}


@pytest.mark.parametrize("rigged", [True, False])
def test_the_animation_test_has_a_segment_for_every_principle(rigged):
    """The animation test: Anticipation, Follow-through, Squash and stretch and Arcs segments play, in order, valid actions only."""
    labels = [s["label"] for s in cd.segments(RAVI, rigged)]
    idx = [next(i for i, lab in enumerate(labels) if lab.startswith(p))
           for p in ("Anticipation", "Follow-through", "Squash and stretch", "Arcs")]
    assert idx == sorted(idx) and len(set(idx)) == 4
    plan, _ = cd.build_plan(RAVI, rigged, "story")
    assert all(a["do"] in s5_plan.ACTIONS for ch in plan["shots"][0]["characters"] for a in ch["acting"])


def test_the_drawn_animation_test_plays_no_rig_only_gesture():
    """The animation test: a character without a rig is only given moves the kit draws (not the rig's gestures)."""
    rig_only = set(R.gesture_names()) - set(R.LEGACY)
    played = {do for s in cd.segments(RAVI, False) for do, _, _ in s.get("acting") or []}
    assert not played & rig_only
    rigged = {do for s in cd.segments(RAVI, True) for do, _, _ in s.get("acting") or []}
    assert rigged & rig_only
