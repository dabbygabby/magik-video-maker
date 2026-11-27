"""Match a reel's sound to the reference reels' (phase 6): turn a sound profile (`sound_profile.py`) into mix numbers,
the places hits go, how the bed moves, a music ranking, and a side-by-side of reference and ours.

Pure functions, no files and no network. The numbers that are choices (clamps, gaps, tolerances) are rulebook numbers
read from `cfg`; `DEFAULTS` holds the value used when a rulebook has not got the key yet.
"""
from __future__ import annotations

import math
import re
from typing import Any

DEFAULTS: dict[str, float] = {
    "match_music_db_min": -32.0, "match_music_db_max": -6.0, "match_duck_db_max": 15.0,
    "match_sfx_db_min": -24.0, "match_sfx_db_max": 0.0, "match_hit_peak_offset_db": 8.0,
    "match_hits_per_10s_max": 3.0, "match_hit_gap_min": 1.2, "match_contour_max_db": 6.0,
    "match_dropout_min_share": 0.3, "match_dropout_max_s": 1.0, "match_dropout_depth_db": 18.0,
    "match_riser_max_s": 3.0, "match_level_tolerance_lu": 2.0, "match_end_cut_after_s": 0.15,
    "match_correct_passes": 1, "match_study_reels": 3, "match_correct_max_db": 6.0,
}

BEATS = ("hook", "turn", "reveal", "cta", "rehook")
MOOD_MIN = 0.1     # a mood YAMNet hears less than this share of the time is not named


def num(cfg: dict | None, key: str) -> float:
    v = (cfg or {}).get(key)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else DEFAULTS[key]


def _n(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _pooled(profile: dict | None) -> dict:
    return (profile or {}).get("pooled") or {}


# ------------------------------------------------------------------------------------------------ mix numbers


def settings(profile: dict | None, cfg: dict) -> dict:
    """The mix numbers the reference sets, only for what it measured."""
    p = _pooled(profile)
    bed, hits, end = p.get("bed") or {}, p.get("hits") or {}, p.get("ending") or {}
    out: dict[str, float] = {}
    if bed.get("kind") != "none" and _n(bed.get("in_pauses_lu")):
        out["mix_music_db"] = round(_clamp(bed["in_pauses_lu"], num(cfg, "match_music_db_min"),
                                           num(cfg, "match_music_db_max")), 1)
    if _n(bed.get("duck_db")):
        out["mix_duck_db"] = round(_clamp(bed["duck_db"], 0, num(cfg, "match_duck_db_max")), 1)
    if _n(hits.get("level_lu")):
        out["mix_hit_db"] = round(_clamp(hits["level_lu"] - num(cfg, "match_hit_peak_offset_db"),
                                         num(cfg, "match_sfx_db_min"), num(cfg, "match_sfx_db_max")), 1)
    if end.get("kind") == "fade_out" and _n(end.get("fade_s")):
        out["mix_music_fade_out"] = round(_clamp(end["fade_s"], 0.5, 4.0), 1)
    return out


def use_music(profile: dict | None) -> bool:
    """False only when the reference has nothing under the voice."""
    return _pooled(profile).get("bed", {}).get("kind") != "none"


# ------------------------------------------------------------------------------------------------ words


def _share(v: Any) -> str:
    return f"{round(float(v) * 100)}%"


def _kind_words(kinds: dict, plural: bool = True) -> str:
    names = {"whoosh": "whooshes", "impact": "impacts", "pop": "pops", "ding": "dings", "glitch": "glitches",
             "riser": "risers", "other": "other sounds"}
    items = sorted(((k, v) for k, v in (kinds or {}).items() if _n(v) and v > 0), key=lambda kv: -kv[1])
    return ", ".join(f"{names.get(k, k + 's')} {_share(v)}" for k, v in items[:4])


def _moods(bed: dict) -> str:
    labels = []
    for m in bed.get("moods") or []:
        lab = (m.get("label") or "").lower().replace("music", "").strip()
        if lab and lab not in labels and _zero(m.get("share")) >= MOOD_MIN:
            labels.append(lab)
    for g in bed.get("genres") or []:
        lab = g.lower().replace("music", "").strip()
        if lab and lab not in labels and len(labels) < 3:
            labels.append(lab)
    return ", ".join(labels[:3])


def _tempo_words(bed: dict) -> str | None:
    if bed.get("kind") != "music":
        return None
    if bed.get("steady_beat") and _n(bed.get("tempo_bpm")):
        return f"about {round(bed['tempo_bpm'])} BPM with a steady beat"
    if bed.get("steady_beat") is None:      # not measurable under the voice: say nothing rather than guess
        return None
    return "no steady beat: a drone or pad"


def _ending_words(end: dict) -> str | None:
    k = end.get("kind")
    return {"sting": "cuts to silence after a sting", "cut_to_silence": "cuts to silence",
            "fade_out": "the bed fades out" + (f" over about {end['fade_s']:.1f} s" if _n(end.get("fade_s")) else ""),
            "music_tail": "the music rings on after the last word",
            "voice_to_end": "the voice runs to the very end"}.get(k)


def _lands(h: dict) -> str:
    parts = []
    for key, text in (("on_cut_share", "on picture cuts"), ("on_line_share", "on a new line"),
                      ("on_beat_share", "on story beats")):
        if _n(h.get(key)):
            parts.append(f"{_share(h[key])} {text}")
    return ", ".join(parts)


def reference_text(profile: dict | None) -> str:
    """A markdown block for the sound-plan prompt: what the reference reels sound like, in plain English."""
    if not profile:
        return ""
    p = _pooled(profile)
    bed, hits, end = p.get("bed") or {}, p.get("hits") or {}, p.get("ending") or {}
    lines = ["## The reference reels (measured from their audio)", ""]
    kind = bed.get("kind")
    if kind == "none":
        lines.append("- Under the voice: nothing. The voice is alone.")
    elif kind:
        what = "Music" if kind == "music" else "Ambience"
        s = f"- Under the voice: {what.lower()}"
        if _n(bed.get("in_pauses_lu")):
            s += f", {bed['in_pauses_lu']:.0f} LU against the voice between lines"
        if _n(bed.get("under_voice_lu")):
            s += f" and {bed['under_voice_lu']:.0f} LU under the voice"
        if _n(bed.get("duck_db")):
            s += (f"; ducked about {bed['duck_db']:.0f} dB while the voice speaks" if bed["duck_db"] >= 1
                  else "; it does not duck under the voice")
        lines.append(s + ".")
    t = _tempo_words(bed)
    if t:
        lines.append(f"- Tempo: {t}.")
    m = _moods(bed)
    if m:
        lines.append(f"- Mood: {m}.")
    if _n(hits.get("per_10s")):
        s = f"- Hits: {hits['per_10s']:g} every 10 s"
        kw = _kind_words(hits.get("kinds") or {})
        if kw:
            s += f" ({kw})"
        ld = _lands(hits)
        if ld:
            s += f"; {ld}"
        lines.append(s + ".")
    if _n(hits.get("riser_per_10s")) and hits["riser_per_10s"] > 0:
        s = f"- Risers: {hits['riser_per_10s']:g} every 10 s"
        if _n(hits.get("riser_into_beat_share")):
            s += f", {_share(hits['riser_into_beat_share'])} leading into a beat"
        lines.append(s + ".")
    if _n(hits.get("dropout_before_hit_share")) and hits["dropout_before_hit_share"] > 0:
        s = f"- Drops to silence before a hit: {_share(hits['dropout_before_hit_share'])} of hits"
        if _n(hits.get("dropout_s")):
            s += f", about {hits['dropout_s']:.1f} s"
        lines.append(s + ".")
    e = _ending_words(end)
    if e:
        lines.append(f"- Ending: {e}.")
    label = (profile.get("source") or {}).get("label")
    if label:
        lines.append(f"- Measured from {label}.")
    return "\n".join(lines) + "\n\n"


# ------------------------------------------------------------------------------------------------ music fit


def _octave_distance(bpm: float, ref: float) -> float:
    return min(abs(math.log2(bpm * 2 ** k / ref)) for k in (-1, 0, 1))


_DARK = ("scary", "sad", "angry", "tender", "tense", "dark", "ominous", "eerie", "creepy", "suspense")
_BRIGHT = ("happy", "exciting", "funny", "bright", "playful", "light")

# What each genre's music bed is like when no same-genre reference says otherwise: words for the search, whether a beat
# is wanted (None: left open) and the tone. A channel can replace the words (`sound.bed_words` in its file). A genre
# not listed here gets no words: the story's mood alone shapes the search.
GENRE_BED: dict[str, dict] = {
    "horror": {"words": "dark ambient drone, low and slow, unsettling texture", "beat": False, "tone": "dark"},
    "mystery": {"words": "moody suspense underscore, sparse and slow", "beat": False, "tone": "dark"},
    "drama": {"words": "soft emotional piano or strings underscore", "beat": False, "tone": None},
    "comedy": {"words": "light playful bouncy instrumental", "beat": None, "tone": "bright"},
    "tech": {"words": "modern light electronic, clean and curious", "beat": None, "tone": None},
    "business": {"words": "calm modern instrumental, steady and confident", "beat": None, "tone": None},
    "finance": {"words": "calm modern instrumental, steady and confident", "beat": None, "tone": None},
    "education": {"words": "gentle curious light instrumental", "beat": None, "tone": "bright"},
    "science": {"words": "gentle curious light instrumental", "beat": None, "tone": None},
    "lifestyle": {"words": "warm relaxed acoustic instrumental", "beat": None, "tone": "bright"},
    "health": {"words": "warm calm acoustic instrumental", "beat": None, "tone": None},
    "news": {"words": "serious understated instrumental", "beat": None, "tone": None},
}

_BEAT_RE = re.compile(r"\b(beats?|grooves?|hip[- ]?hop|edm|techno|trap|disco|house|dance|drums?|percussion|808|funk)\b")
_CALM_RE = re.compile(r"\b(drones?|ambient|ambience|atmosphere|atmospheric|atmo|pads?|textures?|soundscapes?)\b")


def _ref_bed(profile: dict | None) -> dict:
    return _pooled(profile).get("bed") or {}


def bed_style(genre: str | None, mood: str | None, profile: dict | None, channel_words: str | None = None) -> dict:
    """What the music bed should be like, from the story's own genre and mood. A beat is wanted only when a reference
    of the same genre has one (a reference whose style was left out says nothing); else the genre's default."""
    base = GENRE_BED.get((genre or "").lower(), {})
    bed = _ref_bed(profile)
    beat = base.get("beat")
    if not bed.get("style_from_story") and bed.get("kind") == "music" and isinstance(bed.get("steady_beat"), bool):
        beat = bed["steady_beat"]
    return {"genre": genre or "", "mood": (mood or "").strip(), "words": (channel_words or "").strip() or base.get("words", ""),
            "beat": beat, "tone": base.get("tone"),
            "bpm": bed.get("tempo_bpm") if beat and not bed.get("style_from_story") else None}


def style_text(style: dict | None) -> str:
    """A markdown block for the sound-plan prompt: the bed's style, which wins over a reference's music."""
    st = style or {}
    if not (st.get("mood") or st.get("words")):
        return ""
    lines = ["## The music bed's style (from this story's own genre and mood; it wins over the reference reels' music)", ""]
    gm = ", ".join(x for x in (f"genre {st['genre']}" if st.get("genre") else "",
                               f"mood {st['mood']}" if st.get("mood") else "") if x)
    if gm:
        lines.append(f"- The story: {gm}.")
    if st.get("words"):
        lines.append(f"- Kind of music: {st['words']}.")
    if st.get("beat") is False:
        lines.append("- No steady beat: a drone, pad or texture. Do not ask for a beat, pulse, groove or drums.")
    elif st.get("beat"):
        lines.append("- A steady beat is welcome" + (f", about {round(st['bpm'])} BPM" if st.get("bpm") else "") + ".")
    return "\n".join(lines) + "\n\n"


def style_words(style: dict | None) -> str:
    """The same style in a few words, for the judge's description of the bed."""
    st = style or {}
    parts = [st.get("words") or ""]
    if st.get("beat") is False:
        parts.append("no steady beat")
    return ", ".join(p for p in parts if p)


def _text(c: dict) -> str:
    return " ".join([str(c.get("name") or ""), " ".join(str(t) for t in c.get("tags") or []),
                     str(c.get("description") or "")]).lower()


def _kind_fit(c: dict, beat: bool | None) -> float | None:
    """How well a candidate's own words say it is the kind of music wanted: a drone for 'no beat', a beat for 'beat'."""
    if beat is None:
        return None
    t = _text(c)
    has_beat, calm = bool(_BEAT_RE.search(t)), bool(_CALM_RE.search(t))
    if beat is False:
        return 1.0 if calm and not has_beat else 0.5 if calm else 0.4 if not has_beat else 0.0
    return 1.0 if has_beat else 0.5 if calm else 0.6


def fit(c: dict, profile: dict | None, style: dict | None = None) -> tuple[float, str]:
    """How well a Freesound music candidate fits the measured bed (0..1) and why, in a few words. With the story's
    `style` its kind of music counts more than tempo (twice as much), so a drone beats a beat loop for a story that
    wants no beat, whatever the reference's tempo."""
    bed = _ref_bed(profile)
    parts: list[tuple[float, float]] = []
    why: list[str] = []
    style = style or {}
    want_beat = style.get("beat")
    kf = _kind_fit(c, want_beat)
    if kf is not None:
        parts.append((0.4, kf))
        if want_beat is False:
            why.append("no beat wanted: " + ("fits" if kf >= 0.9 else "has a beat" if kf == 0.0 else "unclear"))
        else:
            why.append("beat wanted" + (": has one" if kf == 1.0 else ""))
    bpm, ref = c.get("bpm"), bed.get("tempo_bpm")
    if _n(ref) and ref > 0 and _n(bpm) and bpm > 0 and want_beat is not False:
        parts.append((0.2 if kf is not None else 0.4, 1 - min(1.0, _octave_distance(bpm, ref) / 0.25)))
        why.append(f"{round(bpm)} BPM (ref {round(ref)})")
    if bed.get("steady_beat") is False:
        conf = c.get("bpm_confidence")
        parts.append((0.15, 1.0 if (not _n(bpm) or (_n(conf) and conf < 0.5)) else 0.3))
    moods = bed.get("moods") or []
    top = (moods[0].get("label") or "").lower() if moods else ""
    dark = any(w in top for w in _DARK) or (not top and style.get("tone") == "dark")
    bright = any(w in top for w in _BRIGHT) or (not top and style.get("tone") == "bright")
    if moods or style.get("tone"):
        ton = (c.get("tonality") or "").lower()
        minor, major = "minor" in ton, "major" in ton
        if (dark and minor) or (bright and major):
            s = 1.0
        elif (dark and major) or (bright and minor):
            s = 0.3
        else:
            s = 0.6
        parts.append((0.2, s))
        if c.get("tonality"):
            why.append(str(c["tonality"]))
    if "loopable" in c:
        parts.append((0.15, 1.0 if c.get("loopable") else 0.5))
        if c.get("loopable"):
            why.append("loops")
    cat = c.get("category")
    if cat is not None:
        is_music = str(cat).lower() == "music"
        parts.append((0.1, 1.0 if (is_music if bed.get("kind") not in ("ambience", "none") else not is_music) else 0.6))
    if not parts:
        return 0.5, ""
    tot = sum(w for w, _ in parts)
    return round(sum(w * s for w, s in parts) / tot, 4), ", ".join(why)


def rank(cands: list[dict], profile: dict | None, style: dict | None = None) -> list[dict]:
    out = []
    for c in cands:
        score, why = fit(c, profile, style)
        out.append({**c, "_fit": score, "_fit_reason": why})
    return sorted(out, key=lambda c: -c["_fit"])


# ------------------------------------------------------------------------------------------------ hit places


def moments(part: dict, lines: list[dict], shots: list[dict] | None, total: float) -> list[dict]:
    """Every place a hit could go in one voiced part: line starts, picture cuts and the end."""
    n = part.get("part", 1)
    beats: dict[tuple[str, int], dict] = {}
    for sc in part.get("scenes") or []:
        for i, ln in enumerate(sc.get("lines") or []):
            beats[(sc.get("id"), i)] = ln
    rows = sorted(lines, key=lambda r: r.get("start", 0))
    out: list[dict] = []
    for r in rows:
        src = beats.get((r.get("scene"), r.get("i")), {})
        beat = r.get("beat") or src.get("beat") or ""
        out.append({"key": f"p{n}:{r.get('scene')}:{r.get('i')}", "t": float(r["start"]), "beat": beat,
                    "text": r.get("hinglish") or src.get("hinglish") or "", "picture": src.get("picture") or "",
                    "scene": r.get("scene"), "line": r.get("i")})

    def playing(t: float) -> dict | None:
        if not rows:
            return None
        for r in rows:
            if r["start"] <= t < r["end"]:
                return r
        return min(rows, key=lambda r: min(abs(r["start"] - t), abs(r["end"] - t)))

    for s in shots or []:
        t = float(s.get("start", 0))
        if 0.3 <= t <= total - 0.5:
            r = playing(t)
            out.append({"key": f"p{n}:cut:{s.get('id')}", "t": t, "beat": "cut", "text": (r or {}).get("hinglish") or "",
                        "picture": "", "scene": (r or {}).get("scene"), "line": None, "shot": s.get("id")})
    if rows:
        last = rows[-1]
        out.append({"key": f"p{n}:end", "t": float(last["end"]), "beat": "end", "text": "", "picture": "",
                    "scene": last.get("scene"), "line": None})
    return sorted(out, key=lambda m: m["t"])


def _zero(v: Any) -> float:
    return float(v) if _n(v) else 0.0


def _score(m: dict, hits: dict, end: dict) -> float:
    b = m["beat"]
    s = {"reveal": 100.0, "turn": 80.0, "rehook": 55.0, "proof": 35.0, "item": 35.0, "cta": 30.0,
         "hook": 20 + 50 * _zero(hits.get("start_hit_share")),
         "cut": 25 + 50 * _zero(hits.get("on_cut_share")),
         "end": 20 + 70 * _zero((end.get("kinds") or {}).get("sting"))}.get(b)
    if s is None:
        s = 15 + 40 * _zero(hits.get("on_line_share"))
    if b in BEATS:
        s += 30 * _zero(hits.get("on_beat_share"))
    return s


def place_hits(profile: dict | None, part: dict, lines: list[dict], shots: list[dict] | None, total: float,
               cfg: dict) -> list[dict] | None:
    """Where the hits go: as many as the reference has per 10 s, on its favourite kinds of place, spaced apart."""
    p = _pooled(profile)
    hits, end = p.get("hits") or {}, p.get("ending") or {}
    per = hits.get("per_10s")
    if not _n(per):
        return None
    gap = num(cfg, "match_hit_gap_min")
    n = round(per * total / 10)
    n = min(n, math.floor(num(cfg, "match_hits_per_10s_max") * total / 10), int(total // gap) + 1 if gap > 0 else n)
    if n < 1:
        return []
    ms = moments(part, lines, shots, total)
    for m in ms:
        m["score"] = _score(m, hits, end)
    merged: list[dict] = []
    for m in ms:  # ms is sorted by t
        if merged and m["t"] - merged[-1]["t"] < 0.35:
            a = merged[-1]
            hi, lo = (m, a) if m["score"] > a["score"] else (a, m)
            hi = {**hi, "score": hi["score"] + 10, "also": [*hi.get("also", []), lo["key"], *lo.get("also", [])]}
            merged[-1] = hi
        else:
            merged.append(m)
    picked: list[dict] = []

    def take(m: dict) -> None:
        if all(abs(m["t"] - q["t"]) >= gap for q in picked):
            picked.append(m)

    reveal = [m for m in merged if m["beat"] == "reveal"]
    if reveal:
        take(max(reveal, key=lambda m: (m["score"], -m["t"])))
    if end.get("kind") == "sting":        # most of the reference reels end on a sting: so does ours
        for m in merged:
            if m["beat"] == "end":
                take(m)
    for m in sorted(merged, key=lambda m: (-m["score"], m["t"])):
        if len(picked) >= n:
            break
        if m not in picked:
            take(m)
    return sorted(picked[:n], key=lambda m: m["t"])


# ------------------------------------------------------------------------------------------------ the bed


def bed_moves(profile: dict | None, lines: list[dict], total: float, cfg: dict) -> dict:
    """How the bed moves through the part: a level contour, a dip before the reveal, where it ends."""
    p = _pooled(profile)
    bed, hits, end = p.get("bed") or {}, p.get("hits") or {}, p.get("ending") or {}
    contour: list = []
    cdb = bed.get("contour_db") or []
    if bed.get("kind") == "music" and any(_n(v) for v in cdb):
        mx = num(cfg, "match_contour_max_db")
        contour = [[round((k + 0.5) / 10 * total, 2), round(_clamp(v, -mx, mx), 2)]
                   for k, v in enumerate(cdb) if _n(v)]
    dips: list = []
    reveal = next((ln for ln in lines if ln.get("beat") == "reveal"), None)
    if reveal and _zero(hits.get("dropout_before_hit_share")) >= num(cfg, "match_dropout_min_share") \
            and _n(hits.get("dropout_before_hit_share")):
        d = _clamp(hits.get("dropout_s") if _n(hits.get("dropout_s")) else 0.4, 0.2, num(cfg, "match_dropout_max_s"))
        t = float(reveal["start"])
        dips = [[round(t - d, 3), round(t, 3), num(cfg, "match_dropout_depth_db")]]
    last_end = max((float(ln["end"]) for ln in lines), default=None)
    bed_end = None
    if end.get("kind") in ("cut_to_silence", "sting") and last_end is not None:
        bed_end = round(last_end + num(cfg, "match_end_cut_after_s"), 3)
    end_fade = None
    if end.get("kind") == "fade_out" and _n(end.get("fade_s")):
        end_fade = round(_clamp(end["fade_s"], 0.5, 4.0), 2)
    return {"contour": contour, "dips": dips, "bed_end": bed_end, "end_fade": end_fade,
            "riser_lead": _zero(hits.get("riser_per_10s")) > 0 and _zero(hits.get("riser_into_beat_share")) >= 0.5}


# ------------------------------------------------------------------------------------------------ the check


def corrections(pooled: dict | None, ours: dict | None, cfg: dict) -> dict:
    """How far to move our levels toward the reference after a first mix (only past the tolerance)."""
    pooled, ours = pooled or {}, ours or {}
    rb, ob = pooled.get("bed") or {}, ours.get("bed") or {}
    rh, oh = pooled.get("hits") or {}, ours.get("hits") or {}
    out: dict[str, float] = {}
    if _n(rb.get("in_pauses_lu")) and _n(ob.get("in_pauses_lu")):
        out["mix_music_db"] = rb["in_pauses_lu"] - ob["in_pauses_lu"]
    if _n(rh.get("level_lu")) and _n(oh.get("level_lu")) and len(ours.get("events") or []) >= 2:
        out["mix_hit_db"] = rh["level_lu"] - oh["level_lu"]
    if rb.get("duck_confidence") == "high" and ob.get("duck_confidence") == "high" \
            and _n(rb.get("duck_db")) and _n(ob.get("duck_db")):
        out["mix_duck_db"] = rb["duck_db"] - ob["duck_db"]
    tol, cap = num(cfg, "match_level_tolerance_lu"), num(cfg, "match_correct_max_db")
    # a bigger gap than the cap means the measure is reading something else (a long effect in the pauses, say)
    return {k: round(_clamp(v, -cap, cap), 1) for k, v in out.items() if abs(v) > tol}


def _val(v: Any, unit: str) -> str:
    return "—" if not _n(v) else f"{round(v):d} {unit}"


def _bed_words(kind: Any) -> str:
    return {"music": "music", "ambience": "ambience", "none": "nothing"}.get(kind, "—")


def _diff_ok(a: Any, b: Any, tol: float) -> bool | None:
    return abs(a - b) <= tol if _n(a) and _n(b) else None


def compare(pooled: dict | None, ours: dict | None) -> list[dict]:
    """Rows for the studio: the reference next to ours, with whether they agree."""
    pooled, ours = pooled or {}, ours or {}
    rb, ob = pooled.get("bed") or {}, ours.get("bed") or {}
    rh, oh = pooled.get("hits") or {}, ours.get("hits") or {}
    re_, oe = pooled.get("ending") or {}, ours.get("ending") or {}
    rows: list[dict] = []

    def add(id_: str, label: str, ref: Any, our: Any, ok: bool | None) -> None:
        rows.append({"id": id_, "label": label, "reference": ref, "ours": our, "ok": ok})

    if rb.get("kind"):
        add("bed", "What plays under the voice", _bed_words(rb.get("kind")), _bed_words(ob.get("kind")),
            (rb["kind"] == ob.get("kind")) if ob.get("kind") else None)
    for id_, label, key in (("in_pauses", "Bed between lines (vs the voice)", "in_pauses_lu"),
                            ("under_voice", "Bed under the voice", "under_voice_lu"),
                            ("duck", "Ducking under the voice", "duck_db")):
        if _n(rb.get(key)):
            add(id_, label, _val(rb[key], "dB" if key == "duck_db" else "LU"),
                _val(ob.get(key), "dB" if key == "duck_db" else "LU"), _diff_ok(rb[key], ob.get(key), 3))
    if rb.get("kind") == "music" and rb.get("steady_beat") is not None:
        def tw(b: dict) -> str:
            if b.get("steady_beat") and _n(b.get("tempo_bpm")):
                return f"{round(b['tempo_bpm'])} BPM"
            return "no steady beat" if b.get("kind") == "music" and b.get("steady_beat") is False else "—"
        ok: bool | None = None
        if ob.get("kind") == "music":
            if rb.get("steady_beat") and ob.get("steady_beat") and _n(rb.get("tempo_bpm")) and _n(ob.get("tempo_bpm")):
                ok = _octave_distance(ob["tempo_bpm"], rb["tempo_bpm"]) <= math.log2(1.08)
            elif not rb.get("steady_beat") and not ob.get("steady_beat"):
                ok = True
            else:
                ok = False
        add("tempo", "Tempo", tw(rb), tw(ob), ok)
    if rb.get("moods"):
        def mw(b: dict) -> str:
            return _moods(b) or "—"
        add("mood", "Mood", mw(rb), mw(ob), None)
    if _n(rh.get("per_10s")):
        o = oh.get("per_10s")
        add("hits", "Hits per 10 s", f"{rh['per_10s']:g}", f"{o:g}" if _n(o) else "—",
            _diff_ok(rh["per_10s"], o, max(0.5, 0.4 * rh["per_10s"])))
    for id_, label, key in (("on_cuts", "Hits on picture cuts", "on_cut_share"),
                            ("on_beats", "Hits on story beats", "on_beat_share")):
        if _n(rh.get(key)):
            add(id_, label, _share(rh[key]), _share(oh[key]) if _n(oh.get(key)) else "—",
                _diff_ok(rh[key], oh.get(key), 0.25))
    if _n(rh.get("level_lu")):
        add("hit_level", "Hit loudness (vs the voice)", _val(rh["level_lu"], "LU"), _val(oh.get("level_lu"), "LU"),
            _diff_ok(rh["level_lu"], oh.get("level_lu"), 3))
    if re_.get("kind"):
        add("ending", "How it ends", _ending_words(re_) or "—", _ending_words(oe) or "—",
            (re_["kind"] == oe.get("kind")) if oe.get("kind") else None)
    return rows


def describe(profile: dict | None) -> list[dict]:
    """Short label/value rows for the Sound step and the look page. Only what is known."""
    if not profile:
        return []
    p = _pooled(profile)
    bed, hits, end = p.get("bed") or {}, p.get("hits") or {}, p.get("ending") or {}
    rows: list[dict] = []
    label = (profile.get("source") or {}).get("label")
    if label:
        rows.append({"label": "Learnt from", "value": label})
    note = (profile.get("source") or {}).get("bed_note")
    if note:
        rows.append({"label": "Music style", "value": note})
    kind = bed.get("kind")
    if kind == "none":
        rows.append({"label": "Under the voice", "value": "nothing: the voice is alone"})
    elif kind:
        s = "music" if kind == "music" else "ambience"
        if _n(bed.get("in_pauses_lu")):
            s += f" at {bed['in_pauses_lu']:.0f} LU between lines"
        if _n(bed.get("duck_db")):
            s += (f", ducked {bed['duck_db']:.0f} dB while the voice speaks" if bed["duck_db"] >= 1
                  else ", not ducked under the voice")
        rows.append({"label": "Under the voice", "value": s})
    t = _tempo_words(bed)
    if t:
        rows.append({"label": "Tempo", "value": t})
    m = _moods(bed)
    if m:
        rows.append({"label": "Mood", "value": m})
    if _n(hits.get("per_10s")):
        s = f"{hits['per_10s']:g} every 10 s"
        kw = _kind_words(hits.get("kinds") or {})
        if kw:
            s += f": {kw}"
        if _n(hits.get("on_cut_share")):
            s += f"; {_share(hits['on_cut_share'])} on cuts"
        rows.append({"label": "Hits", "value": s})
    e = _ending_words(end)
    if e:
        rows.append({"label": "Ending", "value": e})
    return rows
