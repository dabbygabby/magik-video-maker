"""The playbook: everything the script writer is given, as two kinds of knowledge kept apart.

1. Proven rules: rulebook entries the prediction game ranks rule or core rule. They are true of winning reels and a
   writer would not do them by itself (the player with the rulebook beat the one without on them).
2. What good reels do: true of most reels, whether or not a writer would do it anyway:
   - patterns found across the reels' anatomies by the research passes (research.py), each naming the reels that
     show it and the ones that go against it;
   - beliefs the game confirmed but could not rank because a writer expects them (common sense), and retired beliefs
     that still held in most of their many checks;
   - numbers measured on every reel's anatomy (median and middle half), for all reels and per format;
   - the most common choices (hook types, endings, asks ...).
3. Being tested: active hypotheses, unproven.

    python playbook.py show [--format list]     # the Markdown the writer gets
    python playbook.py numbers [--format list]

The playbook's own state (patterns and research passes) lives in game/playbook.json; GAME/PLAYBOOK.md is the readable
copy. The numbers and choices are recomputed from runs/*/anatomy.json every time.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import ledger  # noqa: E402

PLAYBOOK = HERE / "playbook.json"
FORMATS = [f for f in anatomy.FORMATS if f != "other"]
MIN_FORMAT_REELS = 3          # a format gets its own column of numbers once this many reels of it are taken apart
HELD_CHECKS = 20              # a retired belief stays in the playbook if it was checked this often ...
HELD_SHARE = 0.70             # ... and held (a win or an obvious hit) at least this share of the time

# id, where in an anatomy, label, unit ("s", "%" for a 0-1 share, "" for a plain number)
NUMBERS = [
    ("N01", ("measured", "first_word_s"), "First spoken word starts at", "s"),
    ("N02", ("derived", "promise_clear_s"), "The viewer knows what they will get by", "s"),
    ("N03", ("derived", "first_proof_s"), "First proof of the hook's claim at", "s"),
    ("N04", ("measured", "words_per_second"), "Words a second", ""),
    ("N05", ("derived", "beat_length_s"), "Average beat length", "s"),
    ("N06", ("derived", "turns_per_min"), "Turns a minute", ""),
    ("N07", ("measured", "picture", "changes_per_10s"), "Big picture changes per 10 s (measured)", ""),
    ("N08", ("measured", "picture", "longest_still_s"), "Longest stretch with no visible change", "s"),
    ("N09", ("derived", "face_share"), "Seconds with a face on screen", "%"),
    ("N10", ("derived", "text_share"), "Seconds with text on screen", "%"),
    ("N11", ("derived", "payoff_position"), "The biggest payoff lands at (share of the length)", "%"),
    ("N12", ("derived", "devices_per_min"), "Retention devices a minute", ""),
    ("N13", ("measured", "duration_s"), "Length", "s"),
    ("N14", ("measured", "silent_share"), "Time in pauses over 0.6 s", "%"),
    ("N15", ("media", "sound", "music_share"), "Share of the reel with music or an instrument", "%"),
    ("N16", ("media", "sound", "music_under_voice"), "Share of the speech that has music under it", "%"),
    ("N17", ("media", "sound", "music_level_db"), "Music-only moments are louder than the speech by", "dB"),
    # N18 (sound effects per 10 s) and N19 (turns with a hit) stay out until effects under speech are detected
    # reliably: tuned on 5 ReelGen reels (21 Nov 2026) the detector found ~1 in 6 effects under speech and ~40% of
    # what it reported was real. media.json still records them (sound.sfx_per_10s, sound.hit_on_turn_share).
    ("N20", ("media", "voice", "pitch_range_st"), "Voice pitch range (semitones)", "st"),
    ("N21", ("media", "voice", "loudness_range_db"), "Voice loudness range (loud words minus quiet words)", "dB"),
    ("N22", ("media", "voice", "emphasis_per_10s"), "Emphasised words per 10 s", ""),
    ("N23", ("media", "voice", "pause_before_payoff_s"), "Pause right before the payoff", "s"),
    ("N24", ("media", "movement", "cuts_per_10s"), "Cuts per 10 s (measured on the picture)", ""),
    ("N25", ("media", "movement", "zooms_per_10s"), "Zooms per 10 s", ""),
    ("N26", ("media", "movement", "pans_per_10s"), "Pans per 10 s", ""),
    ("N27", ("media", "movement", "camera_move_share"), "Seconds with a zoom or pan", "%"),
    ("N28", ("captions", "words_per_caption"), "Words on screen at once in the captions", ""),
    ("N29", ("captions", "band_y"), "Captions sit this far down the frame", "%"),
    ("N30", ("captions", "text_height"), "Caption letter height (share of the frame)", "%"),
]
CHOICES = [
    ("Hook type", ("read", "hook", "type")),
    ("How it is made", ("read", "production")),
    ("Ending", ("read", "ending", "type")),
    ("Ask", ("read", "ending", "ask")),
    ("Text on screen", ("read", "on_screen_text_style")),
    ("Voice", ("read", "sound", "voice")),
    ("Music", ("read", "sound", "music")),
    ("Face in the first 3 s", ("derived", "face_in_first_3s")),
    ("Text in the first 3 s", ("derived", "text_in_first_3s")),
    ("Loops back to the start", ("read", "ending", "loops")),
]
STRENGTH = [(0.8, "nearly all"), (0.6, "most"), (0.0, "about half")]


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ------------------------------------------------------------------ the playbook's own state

def load(path: Path = PLAYBOOK) -> dict:
    p = Path(path)
    if not p.exists():
        return {"version": 0, "updated": None, "patterns": [], "passes": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save(pb: dict, path: Path = PLAYBOOK) -> None:
    p = Path(path)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(pb, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def strength(share: float) -> str:
    return next(label for cut, label in STRENGTH if share >= cut)


def active_patterns(pb: dict, fmt: str | None = None) -> list[dict]:
    out = [p for p in pb.get("patterns") or [] if p.get("status") == "active"]
    if fmt and fmt != "auto":
        out = [p for p in out if p.get("applies_to") in ("all", "hook", fmt)]
    return out


# ------------------------------------------------------------------ numbers and choices from the anatomies

def _get(an: dict, path: tuple):
    x = an
    for k in path:
        if not isinstance(x, dict):
            return None
        x = x.get(k)
    return x


def in_scope(anatomies: dict, fmt: str | None) -> dict:
    if not fmt or fmt in ("all", "auto", "hook"):
        return anatomies
    return {r: a for r, a in anatomies.items() if a.get("format") == fmt}


def _spread(vals: list[float]) -> dict:
    vals = sorted(vals)
    n = len(vals)
    if n >= 4:
        q1, _, q3 = statistics.quantiles(vals, n=4, method="inclusive")
    else:
        q1, q3 = vals[0], vals[-1]
    return {"n": n, "median": round(statistics.median(vals), 2), "low": round(q1, 2), "high": round(q3, 2),
            "min": round(vals[0], 2), "max": round(vals[-1], 2)}


def numbers(anatomies: dict, fmt: str | None = None) -> dict:
    scope = in_scope(anatomies, fmt)
    rows = []
    for nid, path, label, unit in NUMBERS:
        vals = [float(v) for v in (_get(a, path) for a in scope.values()) if isinstance(v, (int, float))
                and not isinstance(v, bool)]
        row = {"id": nid, "label": label, "unit": unit, "n": len(vals)}
        if vals:
            row.update(_spread(vals))
        rows.append(row)
    return {"scope": fmt if fmt and fmt not in ("auto", "all") else "all", "reels": len(scope), "rows": rows}


LANG_CODES = {"english": {"eng", "en"}, "hindi": {"hin", "hi"}, "hinglish": {"hin", "hi"}}


def in_language(anatomies: dict, language: str | None) -> dict:
    codes = LANG_CODES.get(language or "", set())
    return {r: a for r, a in anatomies.items() if (a.get("measured") or {}).get("language") in codes}


def script_numbers(anatomies: dict, fmt: str | None, language: str | None) -> dict:
    """The numbers a script is checked against: the format's (all reels when it has too few), with the pace (N04)
    measured only on reels in the script's language; with fewer than MIN_FORMAT_REELS of those, pace is not checked
    (Hindi and Hinglish are spoken slower than English, so an English pace would be the wrong target)."""
    fmt = fmt if fmt and len(in_scope(anatomies, fmt)) >= MIN_FORMAT_REELS else None
    nums = numbers(anatomies, fmt)
    same = in_language(anatomies, language)
    pace = numbers(same)["rows"] if len(same) >= MIN_FORMAT_REELS else None
    for i, row in enumerate(nums["rows"]):
        if row["id"] != "N04":
            continue
        if pace:
            nums["rows"][i] = {**next(r for r in pace if r["id"] == "N04"),
                               "label": f"Words a second ({language} reels)"}
            nums["pace_note"] = f"pace measured on {len(same)} {language} reels"
        else:
            nums["rows"][i] = {"id": "N04", "label": row["label"], "unit": "", "n": 0}
            nums["pace_note"] = (f"pace not checked: only {len(same)} {language} reels taken apart "
                                 f"(the rest are in other languages)")
    return nums


def choices(anatomies: dict, fmt: str | None = None) -> list[dict]:
    scope = in_scope(anatomies, fmt)
    out = []
    for label, path in CHOICES:
        counts: dict = {}
        for a in scope.values():
            v = _get(a, path)
            v = {True: "yes", False: "no"}.get(v, v) if isinstance(v, bool) else v
            if v is None:
                continue
            counts[str(v)] = counts.get(str(v), 0) + 1
        out.append({"label": label, "counts": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])),
                    "reels": len(scope)})
    return out


def formats_present(anatomies: dict) -> list[tuple[str, int]]:
    counts: dict = {}
    for a in anatomies.values():
        counts[a.get("format")] = counts.get(a.get("format"), 0) + 1
    return sorted(((f, n) for f, n in counts.items() if f), key=lambda kv: (-kv[1], kv[0]))


def show_value(v: float | None, unit: str) -> str:
    if v is None:
        return "-"
    if unit == "%":
        return f"{round(100 * v)}%"
    if unit == "s":
        return f"{v:g} s"
    if unit in ("dB", "st"):
        return f"{v:g} {unit}"
    return f"{v:g}"


def _number_line(row: dict) -> str:
    if not row.get("n"):
        return f"- **{row['id']}** {row['label']}: not measured yet"
    u = row["unit"]
    return (f"- **{row['id']}** {row['label']}: median {show_value(row['median'], u)} "
            f"(middle half {show_value(row['low'], u)} to {show_value(row['high'], u)}; "
            f"{row['n']} reels)")


# ------------------------------------------------------------------ beliefs from the rulebook

def held(e: dict) -> tuple[int, float]:
    t = e.get("tally") or {}
    good = int(t.get("wins", 0)) + int(t.get("obvious", 0))
    checks = good + int(t.get("losses", 0)) + int(t.get("shared_misses", 0))
    return checks, (good / checks if checks else 0.0)


def confirmed(book: dict, fmt: str | None = None) -> list[dict]:
    """Common-sense entries, and unranked entries (active hypotheses or retired) that held in most of their many
    checks: true of winning reels even where they do not beat plain Claude."""
    out = []
    for e in book["entries"]:
        checks, share = held(e)
        unranked = e.get("status") == "retired" or (e.get("status") == "active" and e.get("rank") == "hypothesis")
        keep = e.get("status") == "common_sense" or (unranked and checks >= HELD_CHECKS and share >= HELD_SHARE)
        if not keep:
            continue
        if fmt and fmt != "auto" and e.get("applies_to") not in ("all", "hook", fmt):
            continue
        out.append({**e, "checks": checks, "held_share": round(share, 2)})
    return out


def techniques(book: dict, fmt: str | None = None) -> list[dict]:
    """Moves winning reels used that are too specific to test (status technique), for the writer as ideas."""
    out = [e for e in book["entries"] if e.get("status") == "technique"]
    if fmt and fmt != "auto":
        out = [e for e in out if ledger.entry_kind(e) in ("all", "hook", fmt)]
    return sorted(out, key=lambda e: (ledger.entry_kind(e), ledger._idnum(e["id"])))


def wanted(book: dict, anatomies: dict) -> list[dict]:
    """Kinds of reel the game and the playbook are short of: hypotheses waiting for one, or too few taken apart."""
    waiting: dict[str, list[str]] = {}
    for e in book["entries"]:
        if ledger.is_waiting(e, book):
            waiting.setdefault(ledger.entry_kind(e), []).append(e["id"])
    played: dict[str, int] = {}
    for r in book["reels"]:
        played[r.get("format") or "?"] = played.get(r.get("format") or "?", 0) + 1
    apart = dict(formats_present(anatomies))
    out = []
    for f in FORMATS:
        ids, n_apart = waiting.get(f, []), apart.get(f, 0)
        short = 0 < n_apart < MIN_FORMAT_REELS or (n_apart == 0 and played.get(f, 0) > 0)
        if not ids and not short:
            continue
        why = []
        if ids:
            why.append(f"{len(ids)} hypothes{'is' if len(ids) == 1 else 'es'} wait{'s' if len(ids) == 1 else ''} "
                       f"for {'an' if f[0] in 'aeiou' else 'a'} {f} reel to be tested")
        if n_apart < MIN_FORMAT_REELS:
            why.append(f"the playbook needs {MIN_FORMAT_REELS} {f} reels for its own numbers (has {n_apart})")
        out.append({"format": f, "waiting": ids, "played": played.get(f, 0), "taken_apart": n_apart,
                    "why": "; ".join(why)})
    return sorted(out, key=lambda x: (-len(x["waiting"]), x["taken_apart"], x["format"]))


def proven(book: dict, fmt: str | None = None) -> list[dict]:
    out = [e for e in ledger.active_entries(book) if e.get("rank") in ("rule", "core_rule")]
    if fmt and fmt != "auto":
        out = [e for e in out if e.get("applies_to") in ("all", "hook", fmt)]
    return out


def testing(book: dict, fmt: str | None = None) -> list[dict]:
    shown = {e["id"] for e in confirmed(book)}
    out = [e for e in ledger.active_entries(book) if e.get("rank") == "hypothesis" and e["id"] not in shown]
    if fmt and fmt != "auto":
        out = [e for e in out if e.get("applies_to") in ("all", "hook", fmt)]
    return out


# ------------------------------------------------------------------ what the writer gets

ASPECT_TITLES = {
    "hook": "Hook", "promise_proof": "Promise and proof", "structure": "Structure", "pacing": "Pacing",
    "turns": "Turns", "visuals": "Visuals", "on_screen_text": "On-screen text", "sound": "Sound",
    "ending_ask": "Ending and ask", "emotion": "Emotion and tone", "language": "Language and delivery",
}


def _pattern_line(p: dict) -> str:
    num = f" Target: {p['number']}." if p.get("number") else ""
    return (f"- **{p['id']}** [{p['applies_to']}] {p['statement']}{num} "
            f"({strength(p['support'])}: {len(p['evidence'])} of {p['scope_reels']} reels"
            + (f", {len(p['against'])} against" if p.get("against") else "") + ")")


def writer_view(book: dict, pb: dict, anatomies: dict, fmt: str | None = None,
                language: str | None = None) -> tuple[str, list[str]]:
    """The playbook as the writer reads it, and the ids it may cite."""
    fmt = None if fmt in (None, "", "auto") else fmt
    ids: list[str] = []
    L = [f"# The playbook (version {pb.get('version', 0)}; {len(anatomies)} winning reels taken apart; "
         f"rulebook version {book.get('version')})", "",
         "Two kinds of knowledge, both learnt from real reels that did well. Cite the id of every item a beat uses.", ""]

    L += ["## 1. Proven rules", "",
          "The prediction game shows these are true of winning reels and that a writer would not do them by itself. "
          "Follow them unless the material makes it impossible.", ""]
    pr = proven(book, fmt)
    if pr:
        for e in pr:
            L.append(f"- **{e['id']}** [{e['applies_to']}] {e['statement']}")
            ids.append(e["id"])
    else:
        L.append("None yet: no belief has passed the game's test.")
    L.append("")

    L += ["## 2. What good reels do", "",
          "True of most of the reels taken apart, whether or not it is obvious. Do these by default; break one only "
          "for a reason you can name in the note.", ""]
    pats = active_patterns(pb, fmt)
    if pats:
        L += ["### Patterns found across the reels", ""]
        by_aspect: dict = {}
        for p in pats:
            by_aspect.setdefault(p["aspect"], []).append(p)
        for asp, title in ASPECT_TITLES.items():
            if asp in by_aspect:
                L.append(f"**{title}**")
                for p in sorted(by_aspect[asp], key=lambda p: -p["support"]):
                    L.append(_pattern_line(p))
                    ids.append(p["id"])
                L.append("")
    conf = confirmed(book, fmt)
    if conf:
        L += ["### Confirmed by the game (a writer expects these, so they earn no rank, but they hold)", ""]
        for e in conf:
            L.append(f"- **{e['id']}** [{e['applies_to']}] {e['statement']} "
                     f"(held in {round(100 * e['held_share'])}% of {e['checks']} checks)")
            ids.append(e["id"])
        L.append("")
    if anatomies:
        cols = [None] + ([fmt] if fmt and len(in_scope(anatomies, fmt)) >= MIN_FORMAT_REELS else [])
        for c in cols:
            nums = numbers(anatomies, c)
            L += [f"### Numbers measured on {nums['reels']} reels" + (f" ({c})" if c else " (all formats)"), ""]
            for row in nums["rows"]:
                line = _number_line(row)
                if row["id"] == "N04" and language and row.get("n"):
                    same = in_language(in_scope(anatomies, c), language)
                    if len(same) < MIN_FORMAT_REELS:
                        line += (f" Measured on reels in other languages: not a target for {language}, which is "
                                 "spoken slower; keep to the length and pace you were asked for.")
                L.append(line)
                if c is None:
                    ids.append(row["id"])
            L.append("")
        L += ["### Most common choices", ""]
        for ch in choices(anatomies, fmt if fmt and len(in_scope(anatomies, fmt)) >= MIN_FORMAT_REELS else None):
            L.append(f"- {ch['label']}: " + ", ".join(f"{v} {n}" for v, n in ch["counts"][:5])
                     + f" (of {ch['reels']})")
        L.append("")

    tech = techniques(book, fmt)
    if tech:
        L += ["## 3. Techniques seen in winning reels (ideas, not rules)", "",
              "Moves single winning reels used. Too specific to be rules; use one when it fits this reel.", ""]
        kind = None
        for e in tech:
            if ledger.entry_kind(e) != kind:
                kind = ledger.entry_kind(e)
                L.append(f"**{kind}**")
            L.append(f"- **{e['id']}** {e.get('technique') or e['statement']}")
            ids.append(e["id"])
        L.append("")
    tst = testing(book, fmt)
    if tst:
        L += [f"## {4 if tech else 3}. Being tested (unproven)", "",
              "Hypotheses the game is still testing. Use one only where it plainly fits this reel.", ""]
        for e in tst:
            L.append(f"- **{e['id']}** [{e['applies_to']}] {e['statement']}")
            ids.append(e["id"])
        L.append("")
    return "\n".join(L).rstrip() + "\n", list(dict.fromkeys(ids))


# ------------------------------------------------------------------ checking a script against the numbers

def misses(checks: list[dict] | None) -> list[dict]:
    return [c for c in checks or [] if not c.get("ok")]


def retry_text(missed: list[dict]) -> str:
    """What the writer is told when its script misses the winners' numbers."""
    lines = [f"- {c['id']} {c['label']}: your script has {c['script']}; the winning reels have {c['winners']} "
             f"({c['verdict']})" for c in missed]
    return ("Your script misses these numbers measured on the winning reels:\n" + "\n".join(lines) +
            "\n\nWrite the whole script again so that it hits them, keeping everything that already works and the same "
            "length. Change what is said and shown, not only the labels: a beat marked proof must really back the "
            "hook's claim with something concrete; a beat marked turn must really change direction. If the material "
            "makes one of them impossible, keep it and say why in that beat's note.")


def check_script(script: dict, nums: dict) -> list[dict]:
    """How a written script compares with the measured numbers (middle half of the winning reels)."""
    beats = script.get("beats") or []
    if not beats:
        return []
    rows = {r["id"]: r for r in nums.get("rows") or []}
    length = float(beats[-1].get("t1") or 0) or 1.0
    words = sum(len(str(b.get("said") or "").split()) for b in beats)
    proof = next((float(b["t0"]) for b in beats if b.get("job") == "proof"), None)
    payoff = next((float(b["t0"]) for b in beats if b.get("job") == "payoff"), None)
    turns = sum(1 for b in beats if b.get("job") == "turn")
    first_said = next((float(b["t0"]) for b in beats if str(b.get("said") or "").strip()), None)
    got = {"N01": first_said, "N03": proof, "N04": round(words / length, 2),
           "N05": round(length / len(beats), 2), "N06": round(60 * turns / length, 2),
           "N11": round(payoff / length, 2) if payoff is not None else None}
    out = []
    for nid, value in got.items():
        r = rows.get(nid)
        if not r or not r.get("n"):
            continue
        u = r["unit"]
        if value is None:
            ok, verdict = False, "none in the script"
        elif nid in ("N01", "N03"):
            ok = value <= r["high"]
            verdict = "in line" if ok else "later than most winners"
        elif nid == "N06":
            ok = value >= r["low"]
            verdict = "in line" if ok else "fewer than most winners"
        else:
            ok = r["low"] <= value <= r["high"]
            verdict = "in line" if ok else ("lower" if value < r["low"] else "higher") + " than most winners"
        out.append({"id": nid, "label": r["label"], "script": show_value(value, u) if value is not None else "-",
                    "winners": f"{show_value(r['low'], u)} to {show_value(r['high'], u)} "
                               f"(median {show_value(r['median'], u)})",
                    "ok": ok, "verdict": verdict})
    return out


# ------------------------------------------------------------------ readable copy

def readable(book: dict, pb: dict, anatomies: dict) -> str:
    text, _ = writer_view(book, pb, anatomies)
    hist = ["", "## Research passes", ""]
    for p in reversed(pb.get("passes") or []):
        hist.append(f"- Pass {p['n']} ({p['at'][:16].replace('T', ' ')}): {len(p['reels'])} reels; "
                    f"{len(p.get('new') or [])} new patterns, {len(p.get('changed') or [])} changed, "
                    f"{len(p.get('dropped') or [])} dropped; hypotheses for the game: "
                    + (", ".join(p.get("hypotheses") or []) or "none"))
    if len(hist) == 3:
        hist.append("None yet.")
    return text + "\n".join(hist) + "\n"


def write_readable(book: dict | None = None, pb: dict | None = None, path: Path = PLAYBOOK) -> None:
    book = book or ledger.load_rulebook(ledger.RULEBOOK)
    pb = pb or load(path)
    Path(path).with_name("PLAYBOOK.md").write_text(readable(book, pb, anatomy.load_all()), encoding="utf-8")


# ------------------------------------------------------------------ the page

def _entry_brief(e: dict) -> dict:
    checks, share = held(e)
    return {"id": e["id"], "statement": e["statement"], "applies_to": e.get("applies_to"), "rank": e.get("rank"),
            "status": e.get("status"), "source": e.get("source"), "born_from": e.get("born_from"),
            "added": e.get("added"), "tally": e.get("tally") or {}, "checks": checks, "held_share": round(share, 2)}


def page_data(fmt: str | None = None, rulebook: Path = ledger.RULEBOOK, path: Path = PLAYBOOK,
              runs: Path = anatomy.RUNS) -> dict:
    """Everything the page's Playbook tab shows (see web/api.md)."""
    import research  # noqa: PLC0415
    fmt = None if fmt in (None, "", "all", "auto") else fmt
    book, pb, ans = ledger.load_rulebook(rulebook), load(path), anatomy.load_all(runs)
    view, ids = writer_view(book, pb, ans, fmt)
    played = anatomy.played_reels(runs)
    return {"version": pb.get("version", 0), "updated": pb.get("updated"), "format": fmt or "all",
            "reels": len(ans), "formats": [{"format": f, "reels": n} for f, n in formats_present(ans)],
            "min_format_reels": MIN_FORMAT_REELS,
            "proven": [_entry_brief(e) for e in proven(book, fmt)],
            "patterns": active_patterns(pb, fmt),
            "dropped": [p for p in pb.get("patterns") or [] if p.get("status") == "dropped"],
            "confirmed": [_entry_brief(e) for e in confirmed(book, fmt)],
            "testing": [{**_entry_brief(e), "waiting": ledger.is_waiting(e, book)} for e in testing(book, fmt)],
            "techniques": [{**_entry_brief(e), "technique": e.get("technique") or e["statement"],
                            "merged_into": e.get("merged_into")} for e in techniques(book, fmt)],
            "families": [{**_entry_brief(e), "family_of": e["family_of"]} for e in book["entries"]
                         if e.get("family_of") and e.get("status") in ("active", "bench")],
            "wanted": wanted(book, ans),
            "numbers": numbers(ans, fmt), "numbers_all": numbers(ans), "choices": choices(ans, fmt),
            "passes": list(reversed(pb.get("passes") or [])),
            "research": {**research.due(pb, ans), "running": research.running(), "aspects": research.ASPECTS},
            "anatomy": {"made": sorted(ans), "missing": [r for r in played if r not in ans],
                        "running": anatomy.running()},
            "writer_view": view, "citable": ids,
            "advice": advice_data(pb, runs, ans)}


def advice_data(pb: dict, runs: Path, anatomies: dict) -> dict:
    """Creator advice for the page: which reels teach content creation, every piece of advice with what it backs or
    clashes with and the research verdict, and for each pattern or belief the advice that backs it."""
    import advice as adv   # noqa: PLC0415
    all_adv = adv.load_all(runs)
    verdicts = pb.get("advice_verdicts") or {}
    items, backing = [], {}
    for r, rec in sorted(all_adv.items()):
        for it in rec.get("items") or []:
            items.append({**it, "reel": r, "verdict": verdicts.get(it["id"])})
            for b in it.get("agrees") or []:
                backing.setdefault(b, []).append(it["id"])
    return {"checked": len(all_adv), "missing": sorted(set(anatomies) - set(all_adv)),
            "teaching": [{"reel": r, "teaches_p": rec.get("teaches_p"), "items": len(rec.get("items") or [])}
                         for r, rec in sorted(all_adv.items()) if rec.get("teaches")],
            "items": items, "backing": backing,
            "leads_waiting": [x["id"] for x in adv.leads(all_adv, verdicts)]}


# ------------------------------------------------------------------ export for ReelGen

LANGUAGES = ("english", "hindi", "hinglish")


def _row(r: dict) -> dict | None:
    if not r.get("n"):
        return None
    return {k: r[k] for k in ("median", "low", "high", "min", "max", "n")}


def export(book: dict, pb: dict, anatomies: dict) -> dict:
    """Everything ReelGen's Script improvements page reviews, in one self-contained JSON (no paths, no reel files).
    Each item has an id, a kind (proven | pattern | confirmed | number | technique | hypothesis), its text, what it
    applies to and the evidence behind it; numbers carry their middle half for all reels, per format and per
    language (only where at least MIN_FORMAT_REELS reels were taken apart)."""
    items: list[dict] = []
    for e in proven(book):
        t = e["tally"]
        items.append({"id": e["id"], "kind": "proven", "aspect": "", "applies_to": e["applies_to"],
                      "text": e["statement"], "target": "",
                      "evidence": f"{t['wins']} wins against {t['losses']} losses on {len(e['win_creators'])} creators"})
    for p in active_patterns(pb):
        items.append({"id": p["id"], "kind": "pattern", "aspect": p["aspect"], "applies_to": p["applies_to"],
                      "text": p["statement"], "target": p.get("number") or "",
                      "evidence": f"{strength(p['support'])}: {len(p['evidence'])} of {p['scope_reels']} reels"})
    for e in confirmed(book):
        items.append({"id": e["id"], "kind": "confirmed", "aspect": "", "applies_to": e["applies_to"],
                      "text": e["statement"], "target": "",
                      "evidence": f"held in {round(100 * e['held_share'])}% of {e['checks']} checks"})
    fmts = [f for f, n in formats_present(anatomies) if n >= MIN_FORMAT_REELS]
    langs = [lang for lang in LANGUAGES if len(in_language(anatomies, lang)) >= MIN_FORMAT_REELS]
    all_rows = numbers(anatomies)["rows"]
    by_fmt = {f: {r["id"]: r for r in numbers(anatomies, f)["rows"]} for f in fmts}
    by_lang = {lang: {r["id"]: r for r in numbers(in_language(anatomies, lang))["rows"]} for lang in langs}
    for r in all_rows:
        if not r.get("n"):
            continue
        items.append({"id": r["id"], "kind": "number", "aspect": "", "applies_to": "all", "text": r["label"],
                      "target": f"middle half {show_value(r['low'], r['unit'])} to {show_value(r['high'], r['unit'])}",
                      "evidence": f"median {show_value(r['median'], r['unit'])} on {r['n']} reels", "unit": r["unit"],
                      "all": _row(r),
                      "by_format": {f: x for f in fmts if (x := _row(by_fmt[f][r["id"]]))},
                      "by_language": {lang: x for lang in langs if (x := _row(by_lang[lang][r["id"]]))}})
    for e in techniques(book):
        items.append({"id": e["id"], "kind": "technique", "aspect": "", "applies_to": ledger.entry_kind(e),
                      "text": e.get("technique") or e["statement"], "target": "",
                      "evidence": f"seen in {e.get('born_from')}"})
    for e in testing(book):
        t = e["tally"]
        items.append({"id": e["id"], "kind": "hypothesis", "aspect": "", "applies_to": e["applies_to"],
                      "text": e["statement"], "target": "",
                      "evidence": f"unproven: {t['wins']} wins, {t['losses']} losses so far"})
    lang_counts: dict = {}
    for a in anatomies.values():
        code = (a.get("measured") or {}).get("language") or "?"
        lang_counts[code] = lang_counts.get(code, 0) + 1
    return {"exported_at": _now(), "playbook_version": pb.get("version", 0), "rulebook_version": book.get("version"),
            "reels": len(anatomies), "formats": dict(formats_present(anatomies)), "languages": lang_counts,
            "number_languages": langs, "items": items}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "numbers"):
        s = sub.add_parser(name)
        s.add_argument("--format", default=None)
    ex = sub.add_parser("export", help="the playbook as one JSON for ReelGen's Script improvements page")
    ex.add_argument("--out", default=None)
    a = ap.parse_args()
    ans = anatomy.load_all()
    if a.cmd == "export":
        data = json.dumps(export(ledger.load_rulebook(ledger.RULEBOOK), load(), ans), indent=2, ensure_ascii=False)
        if a.out:
            Path(a.out).write_text(data, encoding="utf-8")
        else:
            print(data)
        return
    if a.cmd == "show":
        text, ids = writer_view(ledger.load_rulebook(ledger.RULEBOOK), load(), ans, a.format)
        print(text)
        print(f"({len(ids)} citable ids)")
    else:
        print(json.dumps(numbers(ans, a.format), indent=2))


if __name__ == "__main__":
    main()
