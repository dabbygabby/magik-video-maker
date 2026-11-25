"""Smears (decision 0042, principle 7): on a frame where a hand, a drawn arm, a held prop or the whole character moves
faster than the look's threshold, the kit draws half-transparent copies of it along the path it just came.

The maths (strength from speed, where the copies go) runs in node on kit.js itself. The layer runs in headless Chrome on
real library characters (library/cast, read only), built exactly like a reel by the animation test's page builder:
a smear shows only on frames measured above the threshold, never on a still frame, and nothing at all while the rule
is not published. Skips without node, Chrome or the library."""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from reelgen import character_demo as cd
from reelgen import kitsettings as ks
from reelgen import scriptgen
from reelgen.config import ROOT, load_config

KIT = ROOT / "assets/kit/kit.js"
CAST = ROOT / "library/cast"

NODE = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const win = {};
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document: {}, console });
const out = spec.calls.map((c) => win.kit[c.fn].apply(null, c.args));
process.stdout.write(JSON.stringify(out));
"""


def _kit(*calls):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    spec = {"kit": str(KIT), "calls": [{"fn": f, "args": a} for f, a in calls]}
    p = subprocess.run(["node", "-e", NODE], input=json.dumps(spec), capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


# ------------------------------------------------------------------------------------------------ the maths
def test_no_smear_up_to_the_threshold_then_it_fades_in_to_full():
    thr = 1000
    got = _kit(*[("smearStrength", [v, thr, 2]) for v in (0, 500, 1000, 1250, 1500, 2000, 5000)])
    assert got[:3] == [0, 0, 0]                       # still, slow, exactly at the threshold: nothing
    assert 0 < got[3] < got[4] < 1 and got[5] == 1 and got[6] == 1


IDENT = [1, 0, 0, 1, 0, 0]
O = {"copies": 3, "style": "stretch", "opacity": 0.45, "max": 3}


def _mat(dx, dy):
    return [1, 0, 0, 1, dx, dy]


def test_a_still_part_or_no_strength_gives_no_copies():
    out = _kit(("smearCopies", [IDENT, IDENT, [0, 0], [0, 0], [-10, -10, 10, 10], [0, 0], 1, O]),
               ("smearCopies", [_mat(-60, 0), IDENT, [0, 0], [0, 0], [-10, -10, 10, 10], [60, 0], 0, O]))
    assert out == [[], []]


def test_multiples_go_back_along_the_path_and_fade():
    o = dict(O, style="multiples")
    (copies,) = _kit(("smearCopies", [_mat(-60, 0), IDENT, [0, 0], [0, 0], [-10, -10, 10, 10], [60, 0], 1, o]))
    xs = [c["m"][4] for c in copies]
    assert xs == pytest.approx([-20, -40, -60])       # where it was 1/3, 2/3 and all of the path ago
    assert all(c["m"][:4] == pytest.approx([1, 0, 0, 1]) for c in copies)    # not stretched
    ops = [c["op"] for c in copies]
    assert ops[0] == pytest.approx(0.45) and ops[0] > ops[1] > ops[2] > 0


def test_stretch_copies_fill_the_path_behind_the_part_as_one_streak():
    (copies,) = _kit(("smearCopies", [_mat(-60, 0), IDENT, [0, 0], [0, 0], [-10, -10, 10, 10], [60, 0], 1, O]))
    assert len(copies) == 3
    spans = []
    for c in copies:
        a, b, cc, d, e, f = c["m"]
        assert a == pytest.approx(1 + 60 / 3 / 20) and d == pytest.approx(1) and b == cc == pytest.approx(0)
        assert c["op"] <= 0.45
        spans.append((a * -10 + e, a * 10 + e))       # where the copy's box lands
    # copies 1/6, 1/2 and 5/6 of the way back, each stretched back from its leading edge: one streak from where the
    # part was (its box at -70..-50) to where it is, never ahead of it
    assert [hi for _, hi in spans] == pytest.approx([0, -20, -40])
    assert min(lo for lo, _ in spans) <= -70 and max(hi for _, hi in spans) <= 10


def test_a_part_turning_round_its_pivot_gets_a_fan_not_a_stretch():
    import math
    rot = lambda deg: [math.cos(math.radians(deg)), math.sin(math.radians(deg)), -math.sin(math.radians(deg)),
                       math.cos(math.radians(deg)), 0, 0]
    (copies,) = _kit(("smearCopies", [rot(0), rot(90), [0, 0], [0, 100], [-10, 0, 10, 100], [-100, 100], 1, dict(O, pivot=True)]))
    assert len(copies) == 6                           # twice as many, fainter
    for c in copies:
        a, b, cc, d, e, f = c["m"]
        assert a * a + b * b == pytest.approx(1) and a * d - b * cc == pytest.approx(1)     # turned, not stretched
        assert abs(e) < 1e-6 and abs(f) < 1e-6                                              # still on its shoulder
    assert max(c["op"] for c in copies) < 0.45 * 0.6


def test_a_rotating_part_smears_round_its_pivot():
    # an arm swinging 90 degrees about its shoulder (0, 0): the copies turn the short way and stay on the shoulder
    import math
    rot = lambda deg: [math.cos(math.radians(deg)), math.sin(math.radians(deg)), -math.sin(math.radians(deg)),
                       math.cos(math.radians(deg)), 0, 0]
    o = dict(O, style="multiples")
    (copies,) = _kit(("smearCopies", [rot(0), rot(90), [0, 0], [0, 100], [-10, 0, 10, 100], [-100, 100], 1, o]))
    angles = [round(math.degrees(math.atan2(c["m"][1], c["m"][0]))) for c in copies]
    assert angles == [60, 30, 0]
    assert all(abs(c["m"][4]) < 1e-6 and abs(c["m"][5]) < 1e-6 for c in copies)


def test_the_dial_makes_a_storybook_look_barely_smear_and_a_rubbery_one_smear_sooner():
    d = ks.SMEAR_DEFAULTS
    story, rubber = ks.with_dial({"motion_cartoon": 0.0}), ks.with_dial({"motion_cartoon": 1.0})
    assert story["smear_limb"] > d["smear_limb"] * 2 > rubber["smear_limb"] * 2
    assert story["smear_body"] > d["smear_body"] > rubber["smear_body"]
    assert story["smear_opacity"] < d["smear_opacity"] < rubber["smear_opacity"] <= 0.9
    assert "smear_limb" not in ks.with_dial({})       # the default dial changes nothing


def test_every_smear_fidget_and_look_alike_number_is_a_rulebook_setting_with_the_codes_value():
    from reelgen import appeal, fidgets, rulebook
    book = rulebook.draft()
    got = {s["key"]: s["value"] for r in book["rules"] for s in r["settings"]}
    want = {**ks.SMEAR_DEFAULTS, **ks.FIDGET_KIT_DEFAULTS, **fidgets.FIDGET_DEFAULTS, **appeal.APPEAL_DEFAULTS}
    assert {k: got.get(k) for k in want} == want
    owner = {s["key"]: r["id"] for r in book["rules"] for s in r["settings"]}
    assert {owner[k] for k in ks.SMEAR_DEFAULTS} == {"animation.smears"}
    assert {owner[k] for k in {**fidgets.FIDGET_DEFAULTS, **ks.FIDGET_KIT_DEFAULTS}} == {"animation.fidgets"}
    assert {owner[k] for k in appeal.APPEAL_DEFAULTS} == {"cast.distinct-silhouettes"}


# ------------------------------------------------------------------------------------------------ in Chrome
def _browser():
    try:
        from reelgen.looktrace.render import _browser as b
        path = b()
    except Exception:  # noqa: BLE001
        return None
    return path if path and Path(path).exists() else None


needs_chrome = pytest.mark.skipif(not (_browser() and shutil.which("node")), reason="needs node and headless Chrome")


def _bible(tmp: Path, cid: str) -> Path:
    """A one-character story folder made from a library character (copied: the library stays read only)."""
    src = CAST / cid
    if not (src / f"{cid}.svg").exists():
        pytest.skip(f"library/cast/{cid} is not in this checkout")
    (tmp / "characters").mkdir(parents=True)
    shutil.copy(src / f"{cid}.svg", tmp / "characters" / f"{cid}.svg")
    c = {**json.loads((src / "spec.json").read_text()), "id": cid, "svg": f"characters/{cid}.svg"}
    if (src / "hose.json").exists():
        shutil.copy(src / "hose.json", tmp / "characters" / f"{cid}_hose.json")
        c["hose"] = {"file": f"characters/{cid}_hose.json", "stances": []}
    bible = {"story": {"title": "smear test"}, "style": {}, "characters": [c], "settings": []}
    (tmp / "bible.json").write_text(json.dumps(bible))
    return tmp / "bible.json"


SEGS = [   # (label, dur, acting [(do, at, dur, speed)], actions)
    ("snap", 2.0, [("ARM", 0.5, 0.5, "snap")], []),
    ("slow", 2.0, [("ARM", 0.2, 0.6, "slow")], []),
    ("still", 3.0, [], []),
    ("flinch", 1.5, [("flinch", 0.3, 0.4, "snap")], []),
    ("dash", 2.5, [], [{"kind": "walk_to", "t": 0.3, "dur": 0.25, "x": cd.WALK_X, "y": cd.FEET_Y},
                       {"kind": "walk_to", "t": 1.3, "dur": 0.25, "x": 0.5, "y": cd.FEET_Y}]),
]


def _segments(arm):
    out = []
    for label, dur, acts, actions in SEGS:
        out.append({"label": label, "dur": dur, "acting": [(arm if d == "ARM" else d, at, du) for d, at, du, _ in acts],
                    "choice": {"speed": acts[0][3]} if acts else {}, "actions": actions})
    return out


PROBE = r"""<pre id="out"></pre><script>
try {
  const tl = window.__timelines.main, N = Math.round(tl.duration() * 30), shown = [];
  const boxes = Array.prototype.slice.call(document.querySelectorAll("[data-smear]"));
  for (let k = 0; k <= N; k++) {
    tl.time(k / 30, false);
    boxes.forEach((b, i) => {
      const on = b.tagName.toLowerCase() === "div" ? b.style.display !== "none" : b.getAttribute("display") !== "none";
      if (on) shown.push([k, i, b.children.length, b.firstElementChild ? (b.firstElementChild.getAttribute("opacity") || b.firstElementChild.style.opacity) : null]);
    });
  }
  document.getElementById("out").textContent = JSON.stringify({ stats: kit.smears, boxes: boxes.length, shown: shown });
} catch (e) { document.getElementById("out").textContent = JSON.stringify({ fatal: String(e && e.stack || e) }); }
</script></body>"""


def _run(tmp_path, monkeypatch, cid, arm, rules=("animation.smears",)):
    monkeypatch.setattr(scriptgen, "rule_on", lambda st, rid: rid in rules)
    bp = _bible(tmp_path / "story", cid)
    bible = json.loads(bp.read_text())
    plan, talk = cd.build_plan(bible["characters"][0], False, "smear-test", segs=_segments(arm))
    job, project = cd.page(bp, cid, load_config(), plan, talk, job_id=f"pytest-smears-{cid}")
    try:
        index = project / "index.html"
        index.write_text(index.read_text().replace("</body>", PROBE), encoding="utf-8")
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([_browser(), "--headless=new", "--disable-gpu", "--allow-file-access-from-files",
                                f"--user-data-dir={prof}", "--virtual-time-budget=20000", "--dump-dom", index.as_uri()],
                               capture_output=True, text=True, timeout=180)
    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
    m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
    assert m, r.stdout[-800:] + r.stderr[-800:]
    res = json.loads(html.unescape(m.group(1)))
    assert "fatal" not in res, res
    return plan, res


def _window(plan, label):
    caps = {c["text"]: c for c in plan["captions"]}
    c = caps[label]
    return c["start"] - 0.05, c["end"] + 0.1


def _check(plan, res):
    stats = res["stats"]
    assert stats, "no smear parts were measured"
    frames = {(s["part"], k) for s in stats for k in s["frames"]}
    # every smear frame is above its part's threshold; every part measured, each knows its threshold
    for s in stats:
        for k in s["frames"]:
            assert s["speed"][str(k)] > s["thr"], (s["part"], k)
    # still frames and slow moves never smear
    for label in ("still", "slow"):
        a, b = _window(plan, label)
        assert not [f for f in frames if a * 30 <= f[1] <= b * 30], (label, sorted(frames))
    # a copy is on screen exactly on the measured frames, behind the part, half-transparent
    shown = {k for k, _i, _n, _op in res["shown"]}
    assert shown == {k for _p, k in frames}
    assert all(n >= 1 and op is not None and 0 < float(op) <= 0.9 for _k, _i, n, op in res["shown"])
    return frames


@needs_chrome
def test_a_drawn_characters_snap_and_dash_smear_its_still_and_slow_moves_never(tmp_path, monkeypatch):
    plan, res = _run(tmp_path, monkeypatch, "mohit", "arm_raise_r")
    frames = _check(plan, res)
    a, b = _window(plan, "snap")
    assert [f for f in frames if f[0].endswith("arm-r") and a * 30 <= f[1] <= b * 30], sorted(frames)
    a, b = _window(plan, "dash")
    assert [f for f in frames if f[0] == "body" and a * 30 <= f[1] <= b * 30], sorted(frames)


@needs_chrome
def test_a_rigged_hand_smears_on_a_snap_gesture(tmp_path, monkeypatch):
    plan, res = _run(tmp_path, monkeypatch, "kavita", "point_r")
    frames = _check(plan, res)
    a, b = _window(plan, "snap")
    assert [f for f in frames if "hand-" in f[0] and a * 30 <= f[1] <= b * 30], sorted(frames)


@needs_chrome
def test_nothing_smears_while_the_rule_is_not_published(tmp_path, monkeypatch):
    plan, res = _run(tmp_path, monkeypatch, "mohit", "arm_raise_r", rules=())
    assert res["stats"] == [] and res["boxes"] == 0 and res["shown"] == []
