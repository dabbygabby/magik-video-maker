"""Rigged actors in assets/kit/kit.js: node tests with a stub Hose, plus one headless-Chrome test with the real hose.js."""
import copy
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from reelgen.config import ROOT

FIX = ROOT / "tests/fixtures/rig"

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const calls = [], errors = [], mounts = [], creates = [];
const els = {};
function el(id) {
  if (!els[id]) els[id] = { id: id, querySelector: () => el(id + "|q"), querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }) };
  return els[id];
}
const document = { getElementById: (id) => el(id), querySelectorAll: () => [] };
let now = 0;
const tl = {};
for (const m of ["fromTo", "to", "set", "from"]) tl[m] = function (target, a, b, c) {
  const id = typeof target === "string" ? target : target && target.id;
  const isDummy = !!(target && target.p !== undefined && !target.id);
  const rec = m === "fromTo" ? { m, id, from: a, to: b, t: c } : { m, id, to: a, t: b };
  if (isDummy) rec.dummy = true;
  calls.push(rec);
  return tl;
};
tl.time = function (t) { if (t === undefined) return now; now = t; return tl; };
const Hose = { create: (rig, poses) => { creates.push([rig, poses]);
  return { at: (track, t) => ({ t }), set: () => {}, mount: (e, o) => { mounts.push({ id: e.id, opts: o }); } }; } };
const win = spec.withHose ? { Hose } : {};
const con = { error: (m) => errors.push(String(m)), warn: () => {}, log: () => {} };
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document, console: con });
win.kit.build(tl, spec.reel, {});
process.stdout.write(JSON.stringify({ calls, errors, mounts, creates }));
"""


def run_node(reel, with_hose=True):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    spec = {"kit": str(ROOT / "assets/kit/kit.js"), "reel": reel, "withHose": with_hose}
    r = subprocess.run(["node", "-e", HARNESS], input=json.dumps(spec), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


PIVOTS = {"body": [300, 880], "head": [300, 350], "arm-l": [242, 382], "arm-r": [358, 382], "leg-l": [271, 640], "leg-r": [329, 640]}
HELD = {"inst": "phone1", "hand": "r", "markup": '<g id="s1-prop-phone1"><rect x="-10" y="0" width="20" height="40"/></g>'}


def _reel(rig, acting=None, extra=None):
    variant = {"id": "s1-arjun", "view": "front", "pose": "standing", "facing": "right", "origin": "300px 880px", "pivots": PIVOTS}
    info = {"start": [0.5, 0.8], "scale": 1.0, "appear": 0, "events": [], "variants": [variant]}
    if rig:
        variant["rig"] = True
        variant["held"] = [HELD]
        info["track"] = [{"t": 0, "pose": "idle"}, {"t": 2.0, "pose": "explain", "dur": 0.32, "ease": "back"}]
    shot = {"id": "s1", "start": 0, "end": 4, "camera": {"type": "static"},
            "characters": [{"id": "arjun", "scale": 1, "facing": "right", "acting": acting or []}]}
    reel = {"plan": {"duration": 4, "shots": [shot], "captions": []}, "mouths": {}, "blinks": {"s1": {"arjun": [1.0]}},
            "palette": {}, "pivots": {}, "actors": {"s1": {"arjun": info}}, "hosts": {}, "trans": {}, "props": {}}
    if rig:
        reel["rigs"] = {"arjun": {"id": "arjun"}}
        reel["rig_poses"] = {"arjun": {"idle": {}, "explain": {"shoulder_r": 34}}}
    reel.update(extra or {})
    return reel


def test_plain_actor_unchanged_by_rig_keys():
    base = run_node(_reel(False))
    with_keys = _reel(False, extra={"rigs": {"x": {}}, "rig_poses": {"x": {}}})
    other = run_node(with_keys)
    assert base["calls"] == other["calls"]
    assert not any(c.get("dummy") for c in base["calls"])
    assert base["mounts"] == [] and base["errors"] == []


def test_driver_added_once_per_rigged_variant():
    out = run_node(_reel(True))
    assert out["errors"] == []
    assert len([c for c in out["calls"] if c.get("dummy")]) == 1
    assert len(out["mounts"]) == 1
    m = out["mounts"][0]
    assert m["id"] == "s1-arjun-rigmount"
    assert m["opts"]["prefix"] == "s1-arjun-" and m["opts"]["bodyId"] == "body" and "phone1" in m["opts"]["held"]


def test_missing_runtime_logs_and_skips():
    out = run_node(_reel(True), with_hose=False)
    assert any("could not be mounted" in e for e in out["errors"])
    assert not any(c.get("dummy") for c in out["calls"])


def test_arm_actions_do_nothing_on_rigged_actor():
    act = [{"t": 1.0, "do": "arm_raise_r"}, {"t": 1.5, "do": "point_l"}]
    rigged = run_node(_reel(True, acting=act))
    plain = run_node(_reel(False, acting=act))
    rot = lambda o: [c for c in o["calls"] if c["m"] == "fromTo" and "rotation" in (c["from"] or {}) and c["id"] in ("s1-arjun-arm-r", "s1-arjun-arm-l")
                     and (c["to"].get("rotation") in (-70, 85))]
    assert rot(plain), "plain actors still get the arm tween"
    assert rot(rigged) == []


def test_gesture_and_reach_are_not_unknown():
    out = run_node(_reel(True, acting=[{"t": 1.0, "do": "gesture"}, {"t": 2.0, "do": "reach"}]))
    assert not [e for e in out["errors"] if "unknown acting action" in e]


# ---------------------------------------------------------------- real browser
PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script>
window.__errs = [];
window.onerror = function (m) { window.__errs.push("onerror: " + m); };
var _ce = console.error; console.error = function () { window.__errs.push(Array.prototype.join.call(arguments, " ")); };
</script>
<script src="%(gsap)s"></script></head><body>
<div id="s1"><div class="set"></div><div class="props"></div><div class="fg"></div><div class="fx"></div>
<div id="s1-probe" style="position:absolute;left:0;top:0;width:100px;height:100px"></div>
<div id="s1-cam"><div id="s1-arjun"><div id="s1-arjun-var"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900" width="600" height="900"><g id="s1-arjun-rigmount"></g></svg></div></div></div></div>
<pre id="out">pending</pre>
<script src="%(hose)s"></script><script src="%(kit)s"></script>
<script>window.REEL = %(reel)s; window.REEL_SHOTS = {};</script>
<script>
try {
  const tl = gsap.timeline({ paused: true });
  kit.build(tl, window.REEL, window.REEL_SHOTS);
  const q = (id) => document.getElementById(id);
  const d = () => q("s1-arjun-arm-r-upper").getAttribute("d");
  const res = {};
  tl.time(1.0, false); res.idle = d(); res.eye_idle = q("s1-arjun-eye-l").getAttribute("transform");
  tl.time(3.0, false); res.explain = d();
  tl.time(1.0, false); res.idle2 = d();
  tl.time(1.03, false); res.eye_blink = q("s1-arjun-eye-l").getAttribute("transform");
  tl.time(3.0, false); res.explain2 = d();
  res.ids = ["s1-arjun-body", "s1-arjun-eye-l", "s1-arjun-mouth-open", "s1-arjun-arm-l", "s1-arjun-leg-r", "s1-prop-phone1"].filter((i) => !q(i));
  res.anchor = null;
  res.errs = window.__errs;
  q("out").textContent = JSON.stringify(res);
} catch (e) { q = null; document.getElementById("out").textContent = JSON.stringify({ fatal: String(e && e.stack || e), errs: window.__errs }); }
</script></body></html>"""


def test_rig_in_real_browser():
    try:
        from reelgen.looktrace.render import _browser
        browser = _browser()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no browser: {e}")
    if not browser or not Path(browser).exists():
        pytest.skip("no browser")
    rig = json.loads((FIX / "arjun_rig.json").read_text())
    poses = json.loads((FIX / "poses.json").read_text())
    reel = _reel(True)
    reel["rigs"] = {"arjun": rig}
    reel["rig_poses"] = {"arjun": poses}
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "page.html"
        html.write_text(PAGE % {"gsap": (ROOT / "assets/vendor/gsap.min.js").as_uri(), "hose": (ROOT / "assets/kit/hose.js").as_uri(),
                                "kit": (ROOT / "assets/kit/kit.js").as_uri(), "reel": json.dumps(reel)})
        cmd = [browser, "--headless=new", "--disable-gpu", "--allow-file-access-from-files", f"--user-data-dir={tmp}/profile",
               "--virtual-time-budget=4000", "--dump-dom", html.as_uri()]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    import re
    m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
    assert m, r.stdout[:500]
    import html as _h
    res = json.loads(_h.unescape(m.group(1)))
    assert "fatal" not in res, res
    assert res["ids"] == []
    assert res["errs"] == []
    assert res["idle"] and res["explain"] and res["idle"] != res["explain"]
    assert res["idle"] == res["idle2"] and res["explain"] == res["explain2"]
    assert res["eye_idle"] != res["eye_blink"]
