"""Bed moves in the mix: contour, dips, bed end, end fade."""
from __future__ import annotations

import math

from reelgen import sound


def ev(expr: str, t: float) -> float:
    def lt(a, b):
        return a < b
    env = {"t": t, "lt": lt, "pow": math.pow, "clip": lambda x, a, b: max(a, min(b, x)),
           "min": min, "max": max}
    return eval(expr.replace("if(", "iff("), {**env, "iff": lambda c, a, b: a if c else b})


AMBS = [{"file": "m.wav", "start": 0, "end": 10, "fade_in": 1, "fade_out": 1, "applied_db": -20.0, "music": True},
        {"file": "a.wav", "start": 0, "end": 10, "fade_in": 1, "fade_out": 1, "applied_db": -20.0}]
SFX = [{"file": "s.wav", "start": 1, "dur": 1, "applied_db": -8.0}]


def test_curve_expr():
    e = sound.curve_expr([[1, -6], [3, 0], [5, -12]])
    db = lambda t: 20 * math.log10(ev(e, t))  # noqa: E731
    assert abs(db(0) + 6) < 0.01 and abs(db(2) + 3) < 0.01 and abs(db(3)) < 0.01
    assert abs(db(4) + 6) < 0.01 and abs(db(9) + 12) < 0.01
    assert abs(20 * math.log10(ev(sound.curve_expr([[2, -3]]), 7)) + 3) < 0.01


def test_dips_expr():
    assert sound.dips_expr([], None) == "1"
    e = sound.dips_expr([[2, 4, 6]], 8)
    assert abs(ev(e, 1) - 1) < 1e-6 and abs(ev(e, 3) - 10 ** (-6 / 20)) < 1e-3
    assert abs(ev(e, 5) - 1) < 1e-6 and ev(e, 8.5) < 1e-6 and ev(e, 7) > 0.99


def test_graph_unchanged_without_moves():
    for ambs, sfxs in [([], []), (AMBS, []), (AMBS, SFX), (AMBS[1:], SFX)]:
        base = sound.build_mix(480000, "v.wav", ambs, sfxs, [(1.0, 2.0)])
        assert sound.build_mix(480000, "v.wav", ambs, sfxs, [(1.0, 2.0)], moves=None) == base
        assert sound.build_mix(480000, "v.wav", ambs, sfxs, [(1.0, 2.0)], moves={}) == base
        assert sound.build_mix(480000, "v.wav", ambs, sfxs, [(1.0, 2.0)],
                               moves={"contour": [], "dips": [], "bed_end": None}) == base


def test_moves_in_graph():
    mv = {"contour": [[0, -3], [5, 0]], "dips": [[2, 3, 6]], "bed_end": 9.0}
    _, fc = sound.build_mix(480000, "v.wav", AMBS, SFX, [(1.0, 2.0)], moves=mv)
    parts = fc.split(";")
    music, amb = [p for p in parts if p.startswith("[1:a]")][0], [p for p in parts if p.startswith("[2:a]")][0]
    assert music.count("eval=frame") == 1 and "eval=frame" not in amb
    assert music.index("dB,volume='") > 0
    assert [p for p in parts if p.startswith("[ambsum]")][0].count("eval=frame") == 2
