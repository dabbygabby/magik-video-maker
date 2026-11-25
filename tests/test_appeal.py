"""Appeal check: characters of one cast must not be near-twins (body, head, build, palette). Renders with headless
Chrome (no mocks). The library tests read library/cast and skip without it."""
import importlib.util
from pathlib import Path

import pytest

from reelgen import appeal

ROOT = Path(__file__).resolve().parents[1]
CAST = ROOT / "library/cast"


def _calibrate():
    spec = importlib.util.spec_from_file_location("appeal_calibrate", ROOT / "scripts/appeal_calibrate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _svg(i):
    return (CAST / i / f"{i}.svg").read_text(encoding="utf-8")


def person(fill="#c33", arm_deg=0, head_w=60, head_h=60, body_w=120, body_h=420, other="#222"):
    """A figure with the contract's groups: #head, a body, two arms pivoting at the shoulders."""
    y0 = 880 - body_h
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body">'
            f'<rect x="{300 - body_w / 2}" y="{y0}" width="{body_w}" height="{body_h}" fill="{fill}"/>'
            f'<g id="arm-l" data-pivot="{300 - body_w / 2} {y0 + 20}"><g transform="rotate({arm_deg} {300 - body_w / 2} {y0 + 20})">'
            f'<rect x="{300 - body_w / 2 - 40}" y="{y0 + 20}" width="40" height="240" fill="{fill}"/></g></g>'
            f'<g id="arm-r" data-pivot="{300 + body_w / 2} {y0 + 20}"><rect x="{300 + body_w / 2}" y="{y0 + 20}" width="40" height="240" fill="{fill}"/></g>'
            f'<g id="head"><ellipse cx="300" cy="{y0 - head_h + 10}" rx="{head_w}" ry="{head_h}" fill="{fill}"/>'
            f'<circle cx="{300 - head_w / 3}" cy="{y0 - head_h}" r="8" fill="{other}"/>'
            f'<circle cx="{300 + head_w / 3}" cy="{y0 - head_h}" r="8" fill="{other}"/></g></g></svg>')


def fig(fill="#c33", arm_x=330, shadow=False, w=120, h=500, y0=300, round_=False):
    shape = (f'<ellipse cx="300" cy="{y0 + h / 2}" rx="{w}" ry="{h / 2}" fill="{fill}"/>' if round_ else
             f'<rect x="{300 - w / 2}" y="{y0}" width="{w}" height="{h}" fill="{fill}"/>')
    sh = '<ellipse cx="300" cy="880" rx="280" ry="20" fill="#000"/>' if shadow else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body">' + sh + shape +
            f'<circle cx="300" cy="{y0 - 60}" r="60" fill="{fill}"/>'
            f'<rect x="{arm_x}" y="400" width="40" height="200" fill="{fill}"/></g></svg>')


def test_recoloured_twin_is_flagged():
    a, b = fig("#c33"), fig("#39c")
    r = appeal.cast_overlaps({"a": a, "b": b})
    assert r["pairs"][0]["overlap"] >= 0.89  # same shape; only the colours lower it, by at most 10 %
    assert len(r["alike"]) == 1


def test_small_change_is_flagged():
    r = appeal.cast_overlaps({"a": fig(arm_x=330), "b": fig(arm_x=345)})
    assert r["alike"]


def test_distinct_pair_is_not_flagged():
    tall = fig(w=60, h=560, y0=250)
    short = fig(w=200, h=240, y0=560, round_=True)
    r = appeal.cast_overlaps({"tall": tall, "short": short})
    assert r["pairs"][0]["overlap"] < appeal.limit(None) and not r["alike"]


def test_shadow_is_ignored():
    a = appeal.silhouette(fig())
    b = appeal.silhouette(fig(shadow=True))
    assert appeal.overlap(a, b) >= 0.98


def test_pairs_once_sorted_with_names():
    svgs = {"a": fig("#c33"), "b": fig("#39c"), "c": fig(w=200, h=240, y0=560, round_=True)}
    r = appeal.cast_overlaps(svgs, names={"a": "Asha", "b": "Bala"})
    assert len(r["pairs"]) == 3
    ov = [p["overlap"] for p in r["pairs"]]
    assert ov == sorted(ov, reverse=True)
    assert "Asha and Bala look alike" in r["alike"][0]["text"] and "keep it under" in r["alike"][0]["text"]
    assert set(r["pairs"][0]["parts"]) == {"body", "head", "build", "palette"}
    assert appeal.cast_overlaps({"a": fig()}) == {"limit": appeal.limit(None), "pairs": [], "alike": []}


def test_limit_reads_cfg():
    assert appeal.limit({"cast_silhouette_max": 0.7}) == 0.7
    assert appeal.limit(None) == appeal.limit(None)


def test_defaults_are_overridable():
    assert {"cast_silhouette_max", "cast_alike_body", "cast_alike_head", "cast_alike_build", "cast_alike_palette"} <= set(
        appeal.APPEAL_DEFAULTS)
    r = appeal.cast_overlaps({"a": person(), "b": person(head_w=70)}, {"cast_silhouette_max": 0.99})
    assert r["limit"] == 0.99 and not r["alike"]


def test_one_arm_swung_20_degrees_is_still_flagged():
    r = appeal.cast_overlaps({"a": person(), "b": person(arm_deg=20)})
    assert r["alike"] and r["pairs"][0]["overlap"] > 0.95


def test_other_head_and_build_in_the_same_colours_is_not_flagged():
    a = person(head_w=50, head_h=50, body_w=120, body_h=420)
    b = person(head_w=95, head_h=70, body_w=230, body_h=300)
    r = appeal.cast_overlaps({"a": a, "b": b})
    assert not r["alike"] and r["pairs"][0]["parts"]["palette"] > 0.9


@pytest.mark.skipif(not CAST.is_dir(), reason="no library/cast")
def test_library_false_alarms_of_the_old_measure_are_quiet():
    # unrelated people of one look that the whole-silhouette IoU scored 0.86-0.91 (limit 0.85)
    for x, y in (("raghav", "sanya"), ("kabir", "priya"), ("priya", "verma_sir")):
        r = appeal.cast_overlaps({x: _svg(x), y: _svg(y)})
        assert not r["alike"], (x, y, r["pairs"])


@pytest.mark.skipif(not CAST.is_dir(), reason="no library/cast")
def test_library_near_twins_are_flagged():
    cal = _calibrate()
    for i in ("sharma_uncle", "raghav", "ammi"):
        svg = _svg(i)
        for name, twin in cal.twins(svg).items():
            r = appeal.cast_overlaps({i: svg, "twin": twin})
            assert r["alike"], (i, name, r["pairs"])


@pytest.mark.skipif(not CAST.is_dir(), reason="no library/cast")
def test_library_unrelated_people_are_quiet():
    r = appeal.cast_overlaps({i: _svg(i) for i in ("ammi", "raghav", "kabir", "meera", "sanya")})
    assert not r["alike"], r["pairs"]
