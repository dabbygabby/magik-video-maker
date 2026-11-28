"""Reel-study numbers measured on a part, as advice next to the step's own rules (decision 0022).

The rulebook holds the reel-study lessons as rules (`study.<lesson>`); some carry a check with engine "measure":
`{"measure": "changes_per_10s", "pass": "at_least_low", "row": {"low", "high", "median", "n"}, "step": ...}`.
`rulebook.MEASURES` says which step can measure what. This module computes the values and judges them:
- `script_measures` (Retention step): first proof, words a second, turns a minute, where the payoff lands, from a
  part's estimated lines.
- `faces` (Storyboard step): from plan.json.
- `frame_changes` (Animation step): from frames one second apart, exactly as the reel study measures a reel.
`evaluate` turns values into check dicts (the RetentionCheck shape); `script_checks`, `storyboard_checks` and
`animation_checks` pick the rules of one rulebook version that apply to a reel kind. Advice only: pass or warn.
"""
from __future__ import annotations

from pathlib import Path

from reelgen import rulebook

CHANGE, STILL = 22.0, 4.0   # the reel study's thresholds (anatomy.py): a big change, and a still second


# ------------------------------------------------------------------------------------------ measuring

def script_measures(lines: list[dict], duration: float) -> dict:
    """A part's lines (start, beat, text, as `retention.estimate_timing` makes them) measured: proof_s,
    words_per_s, turns_per_min, payoff_share (None where absent)."""
    out = {"proof_s": None, "words_per_s": None, "turns_per_min": None, "payoff_share": None}
    if not lines or duration <= 0:
        return out
    out["proof_s"] = next((ln["start"] for ln in lines if ln.get("beat") == "proof"), None)
    words = sum(len(str(ln.get("hinglish") or ln.get("text") or "").split()) for ln in lines)
    out["words_per_s"] = words / duration
    out["turns_per_min"] = 60 * sum(1 for ln in lines if ln.get("beat") == "turn") / duration
    reveal = next((ln["start"] for ln in lines if ln.get("beat") == "reveal"), None)
    out["payoff_share"] = reveal / duration if reveal is not None else None
    return out


def faces(plan: dict) -> dict:
    """Faces in a planned part (plan.json): the share of its time in shots with a character (every cast drawing has
    a face) and whether one shows in the first 3 s. Reliable from the plan alone."""
    duration = float(plan.get("duration") or 0)
    shots = plan.get("shots") or []
    faced = sum(max(0.0, min(float(s["end"]), duration) - max(float(s["start"]), 0.0))
                for s in shots if s.get("characters"))
    return {"face_share": round(faced / duration, 2) if duration > 0 else 0.0,
            "face_in_first_3s": any(s.get("characters") for s in shots if float(s["start"]) < 3.0)}


def _grey(path: Path) -> list[int]:
    from PIL import Image
    with Image.open(path) as im:
        return list(im.convert("L").resize((36, 64)).tobytes())


def frame_changes(frames: list[Path]) -> dict:
    """How much the picture changes, from frames one second apart, measured exactly as the reel study measures a
    winning reel (examples/reel-study/game/anatomy.py `picture_changes`): the mean grey difference between two frames
    a second apart, at 36x64; a big change is at least CHANGE, a still second is under STILL."""
    diffs, prev = [], None
    for f in frames:
        g = _grey(Path(f))
        if prev is not None:
            diffs.append(sum(abs(a - b) for a, b in zip(g, prev)) / len(g))
        prev = g
    big = sum(1 for d in diffs if d >= CHANGE)
    longest = run = 0
    for d in diffs:
        run = run + 1 if d < STILL else 0
        longest = max(longest, run)
    span = max(1, len(frames))
    return {"seconds": len(frames), "big_changes": big, "changes_per_10s": round(10 * big / span, 2),
            "longest_still_s": longest}


# ------------------------------------------------------------------------------------------ judging

def _fmt(v: float, unit: str) -> str:
    if unit == "%":
        return f"{round(100 * v)}%"
    return f"{v:g} s" if unit == "s" else f"{v:g}"


def _shown(measure: str, v, unit: str) -> str:
    if measure == "face_in_first_3s":
        return "a face in the first 3 s" if v else "no face in the first 3 s"
    if measure == "face_share":
        return f"a face on screen {round(100 * v)}% of the time (from the storyboard)"
    if measure == "changes_per_10s":
        return f"{v:g} big picture changes per 10 s (measured on the animation)"
    if measure == "longest_still_s":
        return f"longest still stretch {v:g} s (measured on the animation)"
    if measure == "pitch_range_st":
        return f"{v:g} semitones of pitch range (measured on the voice)"
    if measure == "loudness_range_db":
        return f"{v:g} dB loudness range (measured on the voice)"
    if measure == "emphasis_per_10s":
        return f"{v:g} stressed words per 10 s (measured on the voice)"
    if measure == "pause_before_payoff_s":
        return f"{v:g} s pause before the payoff (measured on the voice)"
    if measure == "music_share":
        return f"music under {round(100 * v)}% of the reel (measured on the mix)"
    if measure == "music_under_voice":
        return f"music under {round(100 * v)}% of the speech (measured on the mix)"
    if measure == "music_level_db":
        return f"music {v:g} dB against the voice (measured on the mix)"
    if measure == "sfx_per_10s":
        return f"{v:g} sound effects per 10 s (measured on the mix)"
    if measure == "hit_on_turn_share":
        return f"a sound on {round(100 * v)}% of the turns (measured on the mix)"
    if measure == "words_per_caption":
        return f"{v:.1f} words per caption"
    if measure == "caption_band_y":
        return f"captions {round(100 * v)}% of the way down the frame"
    if measure == "caption_text_height":
        return f"caption text {round(100 * v, 1)}% of the frame height"
    if measure == "proof_s":
        return f"{v:.1f} s"
    if measure == "words_per_s":
        return f"{v:.2f} words a second"
    if measure == "turns_per_min":
        return f"{v:.1f} turns a minute"
    if measure == "payoff_share":
        return f"{round(100 * v)}% of the way"
    return _fmt(v, unit)


def _ok(kind: str, v, row: dict) -> bool:
    if kind == "at_least_low":
        return v >= row["low"]
    if kind == "at_most_high":
        return v <= row["high"]
    if kind == "within":
        return row["low"] <= v <= row["high"]
    return bool(v)


def evaluate(rules: list[dict], values: dict, version: int | None) -> list[dict]:
    """Check dicts (RetentionCheck shape) for every measure rule whose measure has a value in `values`."""
    out = []
    for r in rules:
        c = r.get("check") or {}
        if c.get("engine") != "measure":
            continue
        v = values.get(c.get("measure"))
        if v is None:
            continue
        row = c.get("row") or {}
        unit = c.get("unit", "")
        if c.get("pass") == "is_true":
            aim = "a face in the first 3 s" if c.get("measure") == "face_in_first_3s" else "true"
        else:
            aim = f"{_fmt(row['low'], unit)} to {_fmt(row['high'], unit)}"
            if row.get("median") is not None:
                aim += f" (median {_fmt(row['median'], unit)})"
        out.append({"id": "study-" + c["id"], "title": r.get("title", c["id"]),
                    "status": "pass" if _ok(c.get("pass"), v, row) else "warn",
                    "detail": f"this part: {_shown(c['measure'], v, unit)}; winning reels: {aim}",
                    "why": f"Measured on {row.get('n', '?')} reels that did well (rule {r['id']}, rulebook "
                           f"v{version}). Advice, not a rule.",
                    "line": None})
    return out


def _rules(step: str, kind: dict | None, version: int | None,
           book: dict | None = None) -> tuple[list[dict], int | None]:
    if book is None:
        try:
            book = rulebook.published(version) if version else rulebook.current()
        except FileNotFoundError:
            book = None
    if not book:
        return [], None
    rules = [r for r in rulebook.active(book, kind)
             if (r.get("check") or {}).get("engine") == "measure" and (r["check"].get("step") == step)]
    return rules, book.get("version")


def script_checks(lines: list[dict], duration: float, kind: dict | None, version: int | None = None,
                  book: dict | None = None) -> list[dict]:
    rules, v = _rules("retention", kind, version, book)
    return evaluate(rules, script_measures(lines, duration), v) if rules and lines and duration > 0 else []


def storyboard_checks(plan: dict, kind: dict | None, version: int | None = None,
                      book: dict | None = None, lines: list[dict] | None = None) -> list[dict]:
    if not plan.get("shots") or float(plan.get("duration") or 0) <= 0:
        return []
    rules, v = _rules("storyboard", kind, version, book)
    from reelgen import plan_check           # what the staged frame shows, saved with the plan (rule storyboard.plan-check)
    return evaluate(rules, faces(plan), v) + staging_checks(plan, kind, version, book, lines) \
        + plan_check.as_checks(plan, plan.get("rulebook_version") or v)


def _book(version: int | None, book: dict | None) -> dict | None:
    if book is not None:
        return book
    try:
        return rulebook.published(version) if version else rulebook.current()
    except FileNotFoundError:
        return None


def staging_checks(plan: dict, kind: dict | None, version: int | None = None,
                   book: dict | None = None, lines: list[dict] | None = None) -> list[dict]:
    """Staging measured on a planned part (decision 0039), for each rule its version publishes: the competing actions
    (two characters' big moves or gestures at once; zero is the aim), reaction shots without a held beat before the
    cut, and cards up for less than their read time. Advice next to the plan: pass or warn. `lines` (the part's
    lines.json) say who speaks when; without them the shots' speaking intervals do."""
    from reelgen import acting, readtime
    book = _book(version, book)
    if not book:
        return []
    on = {r["id"] for r in rulebook.active(book, kind)}
    cfg = rulebook.settings(book, kind)
    v = book.get("version")
    shots = plan.get("shots") or []
    why = "Principle 3 of animation, staging: one clear place to look (rule {rid}, rulebook v{v}). Advice, not a rule."
    out = []
    if "storyboard.one-focus" in on:
        comp = acting.competing_actions(shots, cfg)
        first = comp[0] if comp else None
        out.append({"id": "staging-one-focus", "title": "One focus at a time",
                    "status": "pass" if not comp else "warn",
                    "detail": "competing actions: 0" if not comp else (
                        f"competing actions: {len(comp)} (first: {first['shot']}, {first['from']:g}-{first['to']:g} s, "
                        f"{first['a']}'s {first['what_a']} and {first['b']}'s {first['what_b']})"),
                    "why": why.format(rid="storyboard.one-focus", v=v), "line": None})
    if "storyboard.hold-before-cut" in on:
        probs = acting.hold_problems(shots, lines, cfg)
        n = len(acting.reaction_shots(shots, lines, cfg))
        out.append({"id": "staging-hold-before-cut", "title": "A held beat before the cut",
                    "status": "pass" if not probs else "warn",
                    "detail": (f"{n - len(probs)} of {n} reaction shots hold still before they cut" if n else
                               "no reaction shot cuts away") + (f"; {probs[0]}" if probs else ""),
                    "why": why.format(rid="storyboard.hold-before-cut", v=v), "line": None})
    if "storyboard.card-read-time" in on:
        short = readtime.card_problems(plan.get("cards"), plan.get("hud"), cfg)
        out.append({"id": "staging-card-read-time", "title": "Cards stay up to be read three times",
                    "status": "pass" if not short else "warn",
                    "detail": "every CTA, outro and counter card can be read three times" if not short else "; ".join(
                        f"the {p['kind']} card \"{p['text']}\" is up {p['shown']:g} s, reading it three times takes "
                        f"{p['need']:g} s" for p in short[:3]),
                    "why": why.format(rid="storyboard.card-read-time", v=v), "line": None})
    return out


FRAME_H = 1920.0


def caption_measures(plan: dict, cfg: dict | None = None) -> dict:
    """Caption numbers from plan.json and the caption settings, measured the way the reel study reads a reel: average
    words per caption, where the caption's centre sits (the box top plus half its height) and the capital-letter
    height, as shares of the 1920 px frame."""
    from reelgen import kitsettings
    caps = plan.get("captions") or []
    counts = [len(c.get("words") or str(c.get("text", "")).split()) for c in caps]
    return {"words_per_caption": round(sum(counts) / len(counts), 2) if counts else None,
            "caption_band_y": round((float(kitsettings.get(cfg, "caption_band_y")) + kitsettings.CAPTION_BOX_H / 2)
                                    / FRAME_H, 3),
            "caption_text_height": round(float(kitsettings.get(cfg, "caption_font_size")) * kitsettings.CAP_HEIGHT
                                         / FRAME_H, 3)}


def animation_checks(plan: dict, measured: dict | None, kind: dict | None, version: int | None = None,
                     book: dict | None = None, cfg: dict | None = None) -> list[dict]:
    out = storyboard_checks(plan, kind, version, book)
    values = dict(measured or {})
    if plan.get("captions"):
        values.update(caption_measures(plan, cfg))
    if values:
        rules, v = _rules("animation", kind, version, book)
        out += evaluate(rules, values, v)
    return out


def voice_checks(measured: dict | None, kind: dict | None, version: int | None = None,
                 book: dict | None = None) -> list[dict]:
    """Voices step: the part's voice measured (voice_measure.json: the engine's `voice` numbers)."""
    if not measured:
        return []
    rules, v = _rules("voices", kind, version, book)
    return evaluate(rules, measured, v)


def sound_checks(measured: dict | None, kind: dict | None, version: int | None = None,
                 book: dict | None = None) -> list[dict]:
    """Sound step: the part's final mix measured (sound_measure.json: the engine's `sound` numbers)."""
    if not measured:
        return []
    rules, v = _rules("sound", kind, version, book)
    return evaluate(rules, measured, v)


# ------------------------------------------------------------------------------------------ measuring audio

def _engine():
    """The reel study's media module, or None when it (or numpy) can't be imported. Imported lazily."""
    import sys
    from reelgen.config import ROOT
    game = ROOT / "examples" / "reel-study" / "game"
    if str(game) not in sys.path:
        sys.path.append(str(game))
    try:
        import media  # noqa: PLC0415
        return media
    except Exception:  # noqa: BLE001 - advice only
        return None


def anatomy_of(part: dict, lines: list[dict]) -> dict:
    """The engine's anatomy for a part: its turn lines as turns and its reveal line as the payoff, at voiced times."""
    by = {(ln.get("scene"), ln.get("i")): ln for ln in lines}
    turns, payoff = [], None
    for sc in part.get("scenes") or []:
        for i, pl in enumerate(sc.get("lines") or []):
            ln = by.get((sc.get("id"), i))
            if ln is None or not isinstance(pl, dict):
                continue
            if pl.get("beat") == "turn":
                turns.append({"t": float(ln["start"])})
            elif pl.get("beat") == "reveal" and payoff is None:
                payoff = {"t": float(ln["start"])}
    return {"read": {"turns": turns, "payoff": payoff or {}}}


def measure_audio(wav: Path, words: dict, anatomy: dict | None, which: str) -> dict | None:
    """`which` is "voice" or "sound": the engine's numbers measured on `wav`, or None when it can't be done."""
    media = _engine()
    if media is None:
        return None
    y = media.load_audio(Path(wav))
    ws = media._words(words)
    if which == "voice":
        return media.voice(y, ws, anatomy)
    return media.sound(y, ws, anatomy, media.load_yamnet())
