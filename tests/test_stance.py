"""Weight and anti-twinning (decision 0040, principle 11): the relaxed standing stance, which gestures are symmetric,
and the twin that keeps a symmetric gesture from being a mirror image. Rig numbers come from the real hose.js (node)."""
import copy
import json
import shutil
import subprocess

import pytest

from reelgen import rig as R
from tests.test_rig_side import ARJUN, HOSE

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")

NODE = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const Hose = require(spec.hose);
const rig = Hose.create(spec.rig, spec.table);
const f = new Function("Hose", "rig", "args", spec.code);
process.stdout.write(JSON.stringify(f(Hose, rig, spec.args)));
"""
LOOSE_R = {"weight": "r", "hand": "loose"}
TWIN = {"side": "l", "lag": 0.067, "share": 0.08}


def run(code, table, args=None, rig=None):
    spec = {"hose": str(HOSE), "rig": rig or ARJUN, "table": table, "args": args, "code": code}
    p = subprocess.run(["node", "-e", NODE], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


# --------------------------------------------------------------------------- the relaxed stance
@needs_node
@pytest.mark.parametrize("hand", R.STANCE_HANDS)
@pytest.mark.parametrize("weight", ["l", "r"])
def test_relaxed_stance_is_asymmetric_and_solves(hand, weight):
    pose = R.relaxed_pose(ARJUN, {"weight": weight, "hand": hand})
    assert pose and "from" not in pose
    code = """
    rig.pose("rest");
    const p = rig.state.pts, c = rig.cur;
    return { hy: [p.hip_l[1], p.hip_r[1]], sy: [p.shoulder_l[1], p.shoulder_r[1]], pelvis: p.pelvis[0],
             sh: [c.shoulder_l, c.shoulder_r], foot: [p.foot_l[0], p.foot_r[0]], report: rig.report,
             miss: rig.verify("rest").miss };"""
    r = run(code, R.poses_for(ARJUN, {"weight": weight, "hand": hand}))
    base = run(code, R.poses_for(ARJUN))
    assert r["report"] == [] and all(m <= 3 for m in r["miss"].values())
    assert abs(r["hy"][0] - r["hy"][1]) > 2                     # the weight hip is up
    assert (r["hy"][0] < r["hy"][1]) == (weight == "l")
    assert abs(base["hy"][0] - base["hy"][1]) < 0.5             # as drawn: level
    assert abs(r["pelvis"] - base["pelvis"]) > 3                 # moved over the weight leg
    assert (r["pelvis"] < base["pelvis"]) == (weight == "l")
    assert abs(r["sh"][0] - r["sh"][1]) > 3                      # the arms never hang alike


def test_relaxed_amount_zero_profile_and_legless():
    st = {"weight": "l", "hand": "hip"}
    assert R.relaxed_pose(ARJUN, st, {"stance_amount": 0}) == {}
    prof = copy.deepcopy(ARJUN)
    prof["view"] = "side"
    assert R.relaxed_pose(prof, st) == {}
    assert R.poses_for(prof, st)["standing"] == R.PROFILE
    legless = copy.deepcopy(ARJUN)
    legless["legless"] = True
    pose = R.relaxed_pose(legless, st)
    assert pose.get("lean") and "reach_l" in pose
    assert not [k for k in pose if k.startswith(("body_x", "body_y", "foot_", "splay_"))]
    half = R.relaxed_pose(ARJUN, st, {"stance_amount": 0.5})
    full = R.relaxed_pose(ARJUN, st)
    assert abs(half["lean"]) == pytest.approx(abs(full["lean"]) / 2)


def test_relaxed_pose_is_visibly_relaxed():
    pose = R.relaxed_pose(ARJUN, {"weight": "l", "hand": "loose"})
    leg = ARJUN["legs"]["l"]["thigh"] + ARJUN["legs"]["l"]["shin"]
    assert 0.03 <= abs(pose["body_x"]) / leg <= 0.05
    assert 2 <= abs(pose["lean"]) <= 4
    assert pose["body_x"] < 0 < pose["lean"]                      # weight on the viewer's left: pelvis left, left hip up
    assert "foot_x_r" in pose and "foot_x_l" not in pose          # the free foot steps out, the weight foot stays


# --------------------------------------------------------------------------- stance_of
def test_stance_of_hand_from_personality():
    assert R.stance_of({"id": "a", "personality": "A confident, bossy shopkeeper"})["hand"] == "hip"
    assert R.stance_of({"id": "a", "acting_notes": "stern and proud"})["hand"] == "hip"
    assert R.stance_of({"id": "a", "personality": "cool, laid-back teenager"})["hand"] == "pocket"
    assert R.stance_of({"id": "a", "personality": "Shy and nervous"})["hand"] == "loose"
    assert R.stance_of({"id": "a", "personality": "gentle elderly man"})["hand"] == "loose"
    assert R.stance_of(None) == {"weight": "r", "hand": "loose"}


def test_stance_of_weight_is_stable_and_varies():
    assert R.stance_of({"id": "raghav"})["weight"] == R.stance_of({"id": "raghav"})["weight"]
    sides = {R.stance_of({"id": i})["weight"] for i in ("aarav", "meera", "raghav", "kabir", "arjun", "dev", "isha", "nani", "papa", "rohan")}
    assert sides == {"l", "r"}


def test_stance_of_explicit_wins():
    bc = {"id": "a", "personality": "confident", "stance": {"weight": "l", "hand": "pocket"}}
    assert R.stance_of(bc) == {"weight": "l", "hand": "pocket"}
    assert R.stance_of({"id": "a", "stance": "pocket"})["hand"] == "pocket"
    assert R.stance_of({"id": "a", "personality": "confident", "stance": {"weight": "x", "hand": "nope"}})["hand"] == "hip"


def test_twin_side_is_the_free_arm():
    assert R.twin_side({"weight": "l", "hand": "hip"}) == "r"
    assert R.twin_side({"weight": "r", "hand": "hip"}) == "l"


# --------------------------------------------------------------------------- the pose table
def test_poses_for_without_stance_is_as_before():
    t = R.poses_for(ARJUN)
    assert t["standing"] == {} and t[R.STANCE] == {}
    assert t["explain_r"]["from"] == R.STANCE and "reach_l" not in t["explain_r"]
    assert R.poses_for(ARJUN, None, {"stance_amount": 1}) == t


def test_poses_for_with_stance_standing_and_rest_are_relaxed():
    st = {"weight": "l", "hand": "hip"}
    relaxed = R.relaxed_pose(ARJUN, st)
    t = R.poses_for(ARJUN, st)
    assert t["standing"] == relaxed and t[R.STANCE] == relaxed
    for name in ("explain_r", "shrug", "hands_on_head", "wave_l~b", "clap~b"):
        assert t[name]["from"] == R.STANCE
    # an idle arm on the weight side keeps the hand on the hip (sent there again, so it follows the gesture's tilt)
    assert t["explain_r"]["reach_l"] == relaxed["reach_l"] and "shoulder_l" not in t["explain_r"]
    # a gesture's own body tilts add to the stance's
    assert t["explain_r"]["lean"] == pytest.approx(R.library()["gestures"]["explain"]["pose"]["lean"] + relaxed["lean"])
    assert t["shrug"]["shoulder_l"] == 20             # a gesture that moves the arm takes it over


def test_sitting_stance_is_untouched():
    rig = copy.deepcopy(ARJUN)
    rig["stances"] = {"sitting": {"pose": {"body_y": 100}}}
    t = R.poses_for(rig, {"weight": "l", "hand": "hip"})
    assert t["sitting"] == {"body_y": 100}


@needs_node
def test_gesture_from_relaxed_rest_solves_and_returns():
    st = {"weight": "r", "hand": "hip"}
    table = R.poses_for(ARJUN, st)
    code = """
    const bad = [];
    for (const n of Object.keys(rig.poses)) {
      const v = rig.verify(n);
      for (const h in v.miss) if (v.miss[h] > 3) bad.push([n, h, v.miss[h]]);
    }
    return bad;"""
    assert run(code, table) == []


# --------------------------------------------------------------------------- symmetric gestures
def test_symmetric_picks_the_mirrored_gestures():
    sym = {n for n in R.library()["gestures"] if R.symmetric(n)}
    assert {"shrug", "hands_on_head", "clap", "namaste", "pleading", "tauba", "cover_ears", "clenched_fists",
            "hands_on_hips"} <= sym
    assert not ({"count", "arms_crossed", "rub_hands"} & sym)
    assert not R.symmetric("explain") and not R.symmetric("explain_r") and not R.symmetric("nonsense")


def test_track_twin_goes_on_every_key_of_a_symmetric_item():
    tw = dict(TWIN)
    keys = R.track(0.0, [{"t": 1.0, "pose": "shrug", "symmetric": True, "accent": 0.1}], {"share": 0.2, "dur": 0.1}, twin=tw)
    moving = keys[1:]
    assert len(moving) >= 4 and all(k.get("twin") == tw for k in moving)
    assert "twin" not in keys[0] and keys[1]["twin"] is not tw
    plain = R.track(0.0, [{"t": 1.0, "pose": "shrug"}], {"share": 0.2, "dur": 0.1}, twin=tw)
    assert not any("twin" in k for k in plain)
    assert R.track(0.0, [{"t": 1.0, "pose": "shrug", "symmetric": True}]) == R.track(0.0, [{"t": 1.0, "pose": "shrug"}])
    sparse = R.track(0.0, [{"t": 1.0, "pose": {"reach_l": ["chin", 0, 0]}, "symmetric": True}], twin=tw)
    assert not any("twin" in k for k in sparse)
    cyc = R.track(0.0, [{"t": 1.0, "pose": "clap", "symmetric": True, "cycle": {"pose": "clap~b", "period": 0.3}, "hold": 1.0}], twin=tw)
    assert all("twin" in k for k in cyc[1:])


@needs_node
def test_twin_makes_a_symmetric_gesture_not_a_mirror_image():
    table = R.poses_for(ARJUN, LOOSE_R)
    items = [{"t": 0.5, "pose": "shrug", "symmetric": True, "hold": 1.0}]
    code = """
    const out = {};
    for (const [name, tr] of [["twin", args.twin], ["plain", args.plain]]) {
      const at = (t) => { const c = rig.at(tr, t); return Math.abs(c.shoulder_l - c.shoulder_r) + Math.abs(c.elbow_l - c.elbow_r); };
      out[name] = { mid: at(0.5 + 0.12), done: at(1.2) };
    }
    return out;"""
    r = run(code, table, {"twin": R.track(0.0, items, twin=TWIN), "plain": R.track(0.0, items)})
    assert r["twin"]["mid"] > r["plain"]["mid"] + 1.0              # the free arm trails during the move
    assert r["twin"]["done"] > r["plain"]["done"] + 0.3            # and stops a little short
    assert r["twin"]["done"] < 12                                  # ... only a little


@needs_node
def test_twin_reaching_gesture_still_lands_both_hands():
    table = R.poses_for(ARJUN, LOOSE_R)
    for name in ("hands_on_head", "clap"):
        tr = R.track(0.0, [{"t": 0.5, "pose": name, "symmetric": True, "hold": 1.0}], twin=TWIN)
        code = """
        const at = rig.at(args.tr, 1.3); rig.set(at);
        const a = [rig.state.pts.hand_l, rig.state.pts.hand_r];
        rig.pose(args.name);
        const b = [rig.state.pts.hand_l, rig.state.pts.hand_r];
        const mid = rig.at(args.tr, 0.62), early = rig.at(args.tr, 0.5 + 0.09);
        return { d: a.map((p, i) => Math.hypot(p[0] - b[i][0], p[1] - b[i][1])),
                 lag: Math.abs(early.shoulder_l - early.shoulder_r) };"""
        r = run(code, table, {"tr": tr, "name": name})
        assert all(d < 1.0 for d in r["d"]), (name, r)
        assert r["lag"] > 0.5                                       # still on its way while the other is further along


@needs_node
def test_gesture_ends_back_on_the_relaxed_rest():
    st = {"weight": "r", "hand": "hip"}
    table = R.poses_for(ARJUN, st)
    for name, sym in (("shrug", True), ("explain_l", False), ("hands_on_head", True)):
        tr = R.track(0.0, [{"t": 0.5, "pose": name, "symmetric": sym, "hold": 0.6}], twin=TWIN)
        code = """
        const end = args.tr[args.tr.length - 1], c = rig.at(args.tr, end.t + end.dur + 1), r = rig.full("rest");
        const worst = ["shoulder", "elbow", "wrist"].reduce((m, j) => ["l", "r"].reduce((m2, s) => Math.max(m2, Math.abs(c[j + "_" + s] - r[j + "_" + s])), m), 0);
        return { worst, lean: Math.abs(c.lean - r.lean), nod: Math.abs(c.head_tilt - r.head_tilt) };"""
        r = run(code, table, {"tr": tr})
        assert r["worst"] < 0.5 and r["lean"] < 0.5 and r["nod"] < 0.5, (name, r)
