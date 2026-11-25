"""Drawings in the kit (decision 0040): the drag layer's spring (floppy parts swing after a stop and settle), the
cartoony dial on it, idle that is never a mirror image, the composer's relaxed stance and twin offsets, and the
animation test's new segments."""
import json
import math
import shutil
import subprocess

import pytest

from reelgen import character_demo as cd
from reelgen import composer
from reelgen import kitsettings as ks
from reelgen import rig as R
from reelgen.config import ROOT
from tests.test_composer import _hero_info, _mini_reel, _tw, run_kit

KIT = ROOT / "assets/kit/kit.js"

SIM = r"""
const fs = require("fs"), vm = require("vm");
const spec = JSON.parse(fs.readFileSync(0, "utf8"));
const win = {};
vm.runInNewContext(fs.readFileSync(spec.kit, "utf8"), { window: win, document: {}, console });
process.stdout.write(JSON.stringify(win.kit.dragSim(spec.sm, spec.kicks, spec.o)));
"""


def _sim(px, py, qx, qy, h=1 / 15, kicks=None, **o):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    opts = {"freq": ks.DRAWING_DEFAULTS["drag_freq"], "damping": ks.DRAWING_DEFAULTS["drag_damping"],
            "gain": ks.DRAWING_DEFAULTS["drag_gain"], "max": ks.DRAWING_DEFAULTS["drag_max"], **o}
    spec = {"kit": str(KIT), "sm": {"t0": 0.0, "h": h, "px": px, "py": py, "qx": qx, "qy": qy}, "kicks": kicks or [],
            "o": opts}
    p = subprocess.run(["node", "-e", SIM], input=json.dumps(spec), capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    r = json.loads(p.stdout)
    return [(r["t0"] + i * r["dt"], a) for i, a in enumerate(r["a"])]


def _walk_then_stop(v=300.0, stop=1.2, total=2.8, h=1 / 15, hang=60.0):
    """A pivot that speeds up, walks right at v px/s and comes to a stop at `stop` s; the part hangs `hang` px below."""
    def x(t):
        n, out = 400, 0.0
        for i in range(n):
            tt = t * (i + 0.5) / n
            vv = v * tt / 0.2 if tt < 0.2 else v if tt < stop - 0.2 else v * max(0.0, stop - tt) / 0.2
            out += vv * t / n
        return out
    ts = [i * h for i in range(int(round(total / h)) + 1)]
    px = [x(t) for t in ts]
    return px, [0.0] * len(ts), list(px), [hang] * len(ts)


def _freq(d):     # kit.js dragFreq: a floppier part swings slower, a stiffer one faster
    return ks.DRAWING_DEFAULTS["drag_freq"] * 2 ** ((0.5 - d) * 1.2)


# ------------------------------------------------------------------------------------------------ the spring
def test_a_floppy_part_swings_past_after_a_stop_and_settles_within_about_0_6_s():
    stop = 1.2
    out = _sim(*_walk_then_stop(stop=stop), freq=_freq(0.6))
    walking = [a for t, a in out if 0.3 < t < 0.6]
    after = [(t, a) for t, a in out if t >= stop - 0.2]
    peak = max(abs(a) for _, a in after)
    # walking right, the tip trails to the left (+, clockwise on screen); at the stop it goes on to the right (-)
    assert max(walking) > 3
    assert min(a for _, a in after) < -5 and peak > 5
    late = [abs(a) for t, a in out if t >= stop + 0.6]
    assert max(late) < 0.1 * peak                     # settled: within a tenth of the swing 0.6 s after the stop
    assert abs(out[-1][1]) < 0.5


def test_a_floppier_part_swings_further_and_longer_a_stiffer_one_less():
    stop = 1.2
    peaks, late = {}, {}
    for d in (0.2, 0.6, 1.0):
        out = _sim(*_walk_then_stop(stop=stop), freq=_freq(d))
        peaks[d] = max(abs(a) for t, a in out if t >= stop - 0.2)
        late[d] = max(abs(a) for t, a in out if t >= stop + 0.5)
    assert peaks[0.2] < peaks[0.6] < peaks[1.0]
    assert late[0.2] < late[1.0]


def test_a_still_pivot_keeps_the_part_still_and_the_swing_never_passes_drag_max():
    n = 30
    still = _sim([100.0] * n, [50.0] * n, [100.0] * n, [110.0] * n)
    assert all(a == 0 for _, a in still)
    # a violent jerk: the part eases into its limit and never goes past it
    px = [0.0] * 10 + [400.0 * i for i in range(1, 21)]
    out = _sim(px, [0.0] * 30, list(px), [40.0] * 30, gain=4.0, max=20)
    assert max(abs(a) for _, a in out) <= 20 + 1e-6


def test_a_turn_kicks_the_part_out_the_other_way_then_it_settles():
    n = 40
    out = _sim([0.0] * n, [0.0] * n, [0.0] * n, [60.0] * n, kicks=[{"t": 0.5, "vx": 260, "vy": 0}])
    before = [a for t, a in out if t < 0.5]
    first = next(a for t, a in out if t > 0.55)
    assert all(a == 0 for a in before)
    assert first > 2                                  # turning to the right, the hanging tip swings out to the left
    assert abs(out[-1][1]) < 0.5


def test_the_part_lags_when_the_frame_it_hangs_in_turns():
    # the head tilts 10 degrees in 0.3 s: the rest direction (pivot -> tip) turns with it, the part trails behind
    h, ts = 1 / 15, [i / 15 for i in range(31)]
    ang = [math.radians(10) * min(1.0, max(0.0, (t - 0.5) / 0.3)) for t in ts]
    qx = [-60 * math.sin(a) for a in ang]
    qy = [60 * math.cos(a) for a in ang]
    out = _sim([0.0] * 31, [0.0] * 31, qx, qy, h=h)
    mid = [a for t, a in out if 0.55 < t < 0.8]
    assert min(mid) < -1                              # it stays behind (relative to its frame) while the head turns


# ------------------------------------------------------------------------------------------------ the dial
def test_the_cartoony_dial_scales_how_floppy_parts_swing():
    plain = ks.with_dial({})
    assert "drag_gain" not in plain                   # the default dial changes nothing
    rubbery, storybook = ks.with_dial({"motion_cartoon": 1.0}), ks.with_dial({"motion_cartoon": 0.0})
    d = ks.DRAWING_DEFAULTS
    assert rubbery["drag_gain"] > d["drag_gain"] > storybook["drag_gain"]
    assert rubbery["drag_max"] > d["drag_max"] > storybook["drag_max"]
    assert rubbery["drag_freq"] < d["drag_freq"] < storybook["drag_freq"]           # slower, longer swings
    assert rubbery["drag_damping"] < d["drag_damping"] < storybook["drag_damping"] <= 1.0
    assert ks.kit_overrides(rubbery)["drag_gain"] == rubbery["drag_gain"]          # and the page gets them


def test_every_drawing_setting_has_a_rulebook_setting():
    from reelgen import rulebook
    keys = {s["key"] for r in rulebook.draft()["rules"] for s in r["settings"]}
    want = {*ks.DRAWING_DEFAULTS, *R.STANCE_DEFAULTS, *R.TWIN_DEFAULTS, "cast_silhouette_max"}
    assert want <= keys, sorted(want - keys)


# ------------------------------------------------------------------------------------------------ idle
def test_idle_arms_never_sway_as_a_mirror_image():
    shot = {"id": "s1", "start": 0.0, "end": 8.0, "characters": [{"id": "hero"}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info()}}))
    left = [c for c in _tw(calls, "s1-hero-arm-l", "fromTo") if "rotation" in c["to"]][0]
    right = [c for c in _tw(calls, "s1-hero-arm-r", "fromTo") if "rotation" in c["to"]][0]
    assert abs(right["to"]["rotation"]) == pytest.approx(abs(left["to"]["rotation"]) * ks.DRAWING_DEFAULTS["idle_twin"], abs=1e-3)
    assert right["t"] == pytest.approx(left["t"] + ks.DRAWING_DEFAULTS["idle_twin_phase"], abs=1e-3)


def test_a_page_without_floppy_parts_builds_as_before():
    # the fake page has no gsap and no [data-drag] groups: the drag layer adds nothing
    shot = {"id": "s1", "start": 0.0, "end": 4.0, "characters": [{"id": "hero"}]}
    calls = run_kit(_mini_reel([shot], actors={"s1": {"hero": _hero_info()}}))
    assert not [c for c in calls if (c.get("to") or {}).get("onUpdate") is not None and c.get("id") is None]


# ------------------------------------------------------------------------------------------------ composer
def test_twin_of_the_free_arm_trails():
    stance = {"weight": "r", "hand": "hip"}
    tw = composer.twin_of(stance, {})
    assert tw == {"side": "l", "lag": R.TWIN_DEFAULTS["twin_lag"], "share": R.TWIN_DEFAULTS["twin_share"]}
    assert composer.twin_of(stance, {"twin_lag": 0, "twin_share": 0}) is None


def test_a_symmetric_gesture_is_marked_and_a_sided_one_is_not():
    shot = {"id": "s1", "start": 0, "end": 5, "characters": [{"id": "x", "acting": [
        {"t": 1.0, "do": "shrug", "dur": 0.8}, {"t": 3.0, "do": "point_r", "dur": 0.8}]}]}
    items = composer.rig_items("x", [shot], {"legs": {"l": {"thigh": 120, "shin": 120}}}, {}, 1.0, (300, 880), {})
    by = {it["pose"]: it for it in items}
    assert by["shrug"].get("symmetric") is True and "symmetric" not in by["point_r"]


# ------------------------------------------------------------------------------------------------ the animation test
def test_the_animation_test_shows_drag_the_relaxed_stance_and_symmetric_gestures():
    bchar = {"id": "meera", "name": "Meera", "personality": "proud and impatient"}
    labels = [s["label"] for s in cd.segments(bchar, True, True)]
    drag = [lab for lab in labels if lab.startswith("Drag")]
    stance = [lab for lab in labels if lab.startswith("Relaxed stance")]
    sym = [lab for lab in labels if lab.startswith("Symmetric")]
    assert drag and stance and sym
    assert "hand on the hip" in stance[0]
    plain = [s["label"] for s in cd.segments(bchar, False, False)]
    assert not any(lab.startswith(("Drag", "Relaxed stance", "Symmetric")) for lab in plain)
    seg = next(s for s in cd.segments(bchar, True, True) if s["label"].startswith("Drag"))
    assert [a["kind"] for a in seg["actions"]] == ["walk_to", "walk_to"]      # walk, stop, turn back, stop


def test_has_floppy_parts_reads_every_drawing(tmp_path):
    (tmp_path / "characters").mkdir()
    (tmp_path / "characters/a.svg").write_text('<svg><g id="body"/></svg>')
    (tmp_path / "characters/a_side.svg").write_text('<svg><g id="hair-back" data-drag="0.5" data-pivot="1 2"/></svg>')
    c = {"svg": "characters/a.svg", "views": {"front": {"svg": "characters/a.svg"}}}
    assert not cd.has_floppy_parts(tmp_path, c)
    c["views"]["side"] = {"svg": "characters/a_side.svg"}
    assert cd.has_floppy_parts(tmp_path, c)
