import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reelgen import rig as R

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests/fixtures/rig/arjun_rig.json"


@pytest.fixture(scope="module")
def arjun():
    return R.load(FIX)


def test_stances(arjun):
    assert R.stance_names(arjun) == ["standing", "sitting"]
    t = R.poses_for(arjun)
    assert t["sitting"] == arjun["stances"]["sitting"]["pose"] and t["rest"] == {} and t["standing"] == {}
    assert all(t[n]["from"] == R.STANCE for n in R.gesture_names() + list(R.LEGACY))


def test_gesture_help():
    h = R.gesture_help()
    for n in ("explain", "fist_pump", "phone", "hold_up"):
        assert f"{n}_l" in h and f"{n}_r" in h and n not in h
        assert h[f"{n}_l"].endswith("(left arm)") and h[f"{n}_r"].endswith("(right arm)")
    for n in R.LEGACY + ("point", "arm_raise"):
        assert n not in h
    assert "shrug" in h and R.gesture_names() == list(h)
    assert set(R.spot_names()) == {"head", "ear", "chin", "chest", "hip", "mouth", "forehead", "heart"}   # + decision 0038


def test_poses_for(arjun):
    t = R.poses_for(arjun)
    assert t[R.STANCE] == {}
    assert set(R.LEGACY) <= set(t) and set(R.gesture_names()) <= set(t)
    assert R.scale_of(arjun) == pytest.approx(1.0, abs=1e-3)
    big = copy.deepcopy(arjun)
    for k in ("thigh", "shin"):
        big["legs"]["l"][k] *= 1.2
    s = R.scale_of(big)
    assert s == pytest.approx(1.2, abs=1e-3)
    tb = R.poses_for(big)
    assert tb["shrug"]["shrug"] == pytest.approx(R.library()["gestures"]["shrug"]["pose"]["shrug"] * s, abs=0.01)
    assert tb["shrug"]["shoulder_l"] == t["shrug"]["shoulder_l"]
    assert tb["explain_l"]["head_tilt"] == -tb["explain_r"]["head_tilt"]


def test_mirror_roundtrip():
    p = {"shoulder_r": 30, "lean": 4, "hand_l": "fist", "reach_r": ["ear_r", 24, 8], "face": {"mouth": "half"}, "body_x": 5}
    m = R.mirror(p)
    assert m["shoulder_l"] == 30 and m["lean"] == -4 and m["hand_r"] == "fist" and m["body_x"] == -5
    assert m["reach_l"] == ["ear_l", -24, 8]
    assert R.mirror(m) == p
    assert R.mirror({"reach_l": [10, 20]}) == {"reach_r": [10, 20]}


def test_spot_reach(arjun):
    r = R.spot_reach("ear", "r", arjun)
    assert r["reach_r"][0] == "ear_r" and r["hand_r"] == "open"
    l = R.spot_reach("ear", "l", arjun)
    assert l["reach_l"] == ["ear_l", -r["reach_r"][1], r["reach_r"][2]]
    with pytest.raises(ValueError):
        R.spot_reach("nose", "r", arjun)
    with pytest.raises(ValueError):
        R.spot_reach("ear", "x", arjun)
    assert R.point_reach(1.26, 2.0, "l", "point") == {"reach_l": [1.3, 2.0], "hand_l": "point"}


def test_track():
    t = R.track(1.0, [{"t": 5.0, "pose": "shrug", "hold": 1.0}, {"t": 3.0, "pose": "explain_r", "hold": 0.1}])
    assert [k["t"] for k in t] == sorted(k["t"] for k in t)
    assert t[0] == {"t": 1.0, "pose": R.STANCE}
    assert t[1] == {"t": 3.0, "pose": "explain_r", "dur": 0.3, "ease": "back"}
    assert t[2] == {"t": 3.5, "pose": R.STANCE, "dur": 0.4, "ease": "inOut"}   # hold clamped to 0.2
    assert t[3]["t"] == 5.0 and t[4]["t"] == 6.3
    # next item starts before the out-key: no out-key
    t = R.track(0, [{"t": 2.0, "pose": "shrug"}, {"t": 2.5, "pose": {"reach_r": [1, 2]}}])
    assert [k["t"] for k in t] == [0, 2.0, 2.5, 3.6]
    assert t[2]["ease"] == "inOut"
    # before start moves to start
    assert R.track(2.0, [{"t": 0.5, "pose": "shrug"}])[1]["t"] == 2.0


def test_load_junk(tmp_path):
    assert R.load(None) is None and R.load("") is None and R.load(tmp_path / "no.json") is None
    (tmp_path / "a.json").write_text("not json")
    (tmp_path / "b.json").write_text("[1]")
    (tmp_path / "c.json").write_text('{"arms": {}}')
    for n in "abc":
        assert R.load(tmp_path / f"{n}.json") is None


JS = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const j = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
function check(table, tag) {
  const rig = Hose.create(j.rig, table), bad = [];
  for (const n of Object.keys(table)) {
    rig.pose(n);
    for (const s of ["l", "r"]) {
      const rc = table[n]["reach_" + s];
      if (!rc) continue;
      const base = typeof rc[0] === "string" ? rig.anchor(rc[0]) : [0, 0];
      const q = 1 - (rig.cur.squash || 0);        // an offset on the body is squashed with it (x by 1/q, y by q)
      const t = typeof rc[0] === "string" ? [base[0] + rc[1] / q, base[1] + rc[2] * q] : rc;
      const h = rig.anchor("hand_" + s), d = Math.hypot(h[0] - t[0], h[1] - t[1]);
      if (d > 3) bad.push([tag, n, s, Math.round(d * 10) / 10]);
    }
  }
  return { rig, bad };
}
const a = check(j.poses, "std");
const seated = Object.assign({}, j.poses); seated.rest = j.poses.sitting;
const b = check(seated, "sit");
a.rig.at(j.track, 1.15);
const r2 = Hose.create(j.rig, seated); r2.set(r2.at(j.track, 1.15));
r2.pose("explain_r");
const body = r2.cur.body_y, sh = r2.cur.shoulder_r;
const r3 = Hose.create(j.rig, seated); r3.pose("rest");
process.stdout.write(JSON.stringify({ bad: a.bad.concat(b.bad), n: Object.keys(j.poses).length, body, sit_body: j.poses.sitting.body_y,
  moved: Math.abs(sh - r3.cur.shoulder_r) > 10 }));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node missing")
def test_hose_runs_every_pose(tmp_path, arjun):
    table = R.poses_for(arjun)
    table.update({f"spot_{s}_{h}": R.spot_reach(s, h, arjun) for s in R.spot_names() for h in "lr"})
    trk = R.track(0, [{"t": 1, "pose": "shrug"}, {"t": 3, "pose": R.spot_reach("chest", "r", arjun)}])
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"rig": arjun, "poses": table, "track": trk}))
    p = subprocess.run(["node", "-e", JS, str(ROOT / "assets/kit/hose.js"), str(job)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    res = json.loads(p.stdout)
    assert res["n"] > 20
    assert res["bad"] == [], res["bad"]
    assert res["body"] == res["sit_body"] and res["moved"]    # a gesture keeps the seated body, the arm still moves
