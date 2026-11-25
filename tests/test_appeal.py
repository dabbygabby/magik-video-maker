"""Appeal check: silhouettes of one cast must not be near-twins. Renders with headless Chrome (no mocks)."""
from reelgen import appeal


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
    assert r["pairs"][0]["overlap"] >= 0.99
    assert len(r["alike"]) == 1


def test_small_change_is_flagged():
    r = appeal.cast_overlaps({"a": fig(arm_x=330), "b": fig(arm_x=345)})
    assert r["alike"]


def test_distinct_pair_is_not_flagged():
    tall = fig(w=60, h=560, y0=250)
    short = fig(w=200, h=240, y0=560, round_=True)
    r = appeal.cast_overlaps({"tall": tall, "short": short})
    assert r["pairs"][0]["overlap"] < appeal.SILHOUETTE_MAX and not r["alike"]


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
    assert "Asha and Bala look alike in silhouette" in r["alike"][0]["text"]
    assert appeal.cast_overlaps({"a": fig()}) == {"limit": appeal.SILHOUETTE_MAX, "pairs": [], "alike": []}


def test_limit_reads_cfg():
    assert appeal.limit({"cast_silhouette_max": 0.7}) == 0.7
    assert appeal.limit(None) == appeal.SILHOUETTE_MAX
