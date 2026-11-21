"""Script-first mode, step 1: adapt a whole story into a 3-part series script (storyboard included), or one
standalone reel with --parts 1.

    reelgen script --transcript input/captions.srt --bible work/lucknow-p1/bible.json --story lucknow-series

Writes work/<story>/script.json (machine-readable) and script.md (for the creator to read and edit).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from reelgen import language as lang, rulebook
from reelgen.config import ROOT
from reelgen.job import WORK, StageError
from reelgen.llm import LLM
from reelgen.transcript import load_transcript

TRANSITIONS = ["cut", "match_cut", "whip_pan", "zoom_through", "cross_dissolve", "flash", "dip_to_black"]

# Literary / Sanskritised words the creator doesn't want ("easy spoken Hinglish"), with the easy word to use.
HARD_WORDS = {"vyakti": "aadmi", "parantu": "lekin", "atyant": "bahut", "drishya": "nazaara", "kintu": "lekin",
              "tatha": "aur", "evam": "aur", "ashcharya": "hairani", "prateet": "laga", "sthaan": "jagah",
              "uprant": "baad", "turant": "fauran/ekdum", "avashya": "zaroor", "kshan": "pal", "vishal": "bada",
              "bhayanak": "darawna", "andhkaar": "andhera", "pashchat": "baad", "sambhav": "ho sakta"}

_STR = {"type": "string"}
SEND_REASONS = ["funny", "useful", "outrage", "awe", "so_you"]
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["title", "logline", "parts"],
    "properties": {
        "title": _STR, "logline": _STR,
        "parts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["part", "title", "hook", "cliffhanger", "send_to", "send_reason", "takeaway", "hud", "scenes"],
            "properties": {
                "part": {"type": "integer"}, "title": _STR, "hook": _STR, "cliffhanger": _STR,
                "send_to": _STR, "send_reason": {"type": "string", "enum": SEND_REASONS}, "takeaway": _STR,
                "hud": {"type": "object", "additionalProperties": False, "required": ["label", "total"],
                        "properties": {"label": _STR, "total": {"type": "integer"}}},
                "scenes": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["id", "place", "characters", "transition_in", "ambience", "sfx", "lines"],
                    "properties": {
                        "id": _STR, "place": _STR, "characters": {"type": "array", "items": _STR},
                        "transition_in": {"type": "string", "enum": TRANSITIONS}, "ambience": _STR,
                        "sfx": {"type": "array", "items": {
                            "type": "object", "additionalProperties": False, "required": ["line", "sound"],
                            "properties": {"line": {"type": "integer"}, "sound": _STR}}},
                        "lines": {"type": "array", "items": {
                            "type": "object", "additionalProperties": False,
                            "required": ["speaker", "hinglish", "devanagari", "delivery", "picture", "beat"],
                            "properties": {"speaker": _STR, "hinglish": _STR, "devanagari": _STR,
                                           "delivery": _STR, "picture": _STR,
                                           "beat": {"type": "string", "enum": ["", "turn", "proof", "item", "reveal"]}}}},
                    }}},
            }}},
    },
}


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zऀ-ॿ']+", text)


def line_tokens(text: str) -> list[str]:
    """Words of a spoken line, numbers and amounts included."""
    return re.findall(r"[A-Za-z0-9\u0900-\u097F'₹$][\w,.'₹$\u0900-\u097F]*", text)


# Accepted in every language (reelgen/language.py): a turn may open with "lekin", "but" or "लेकिन".
TURN_STARTS = lang.TURN_STARTS
BANNED_STARTS = lang.BANNED_STARTS
RELATIVE = lang.RELATIVE
PART_REF = re.compile(r"\b(part|episode|ep)\s*\d+\b|(पार्ट|एपिसोड)\s*\d+", re.I)
RECAP = lang.RECAP
# English is spoken faster than Hinglish: more words fit the same seconds (config script_words_min_<language> wins)
WORDS_FACTOR = {"hinglish": 1.0, "hindi": 1.0, "english": 1.15}


def word_budget(cfg: dict, language: str | None = None) -> tuple[int, int]:
    language = lang.normalise(language)
    f = WORDS_FACTOR[language]
    wmin = cfg.get(f"script_words_min_{language}") or round(int(cfg.get("script_words_min", 135)) * f)
    wmax = cfg.get(f"script_words_max_{language}") or round(int(cfg.get("script_words_max", 170)) * f)
    return int(wmin), int(wmax)


def _lead(text: str, phrases: tuple[str, ...]) -> str | None:
    t = re.sub(r"^[\W_]+", "", text.lower())
    for ph in sorted(phrases, key=len, reverse=True):
        if re.match(re.escape(ph) + lang.BOUNDARY, t):
            return ph
    return None


def starts_with_turn(text: str) -> bool:
    return _lead(text, TURN_STARTS) is not None


def starts_banned(text: str) -> str | None:
    return _lead(text, BANNED_STARTS)


class Errs(list):
    """A list of problem messages; `append(rule="script.turn-chain", msg=...)` tags the problem with the rulebook rule it
    enforces (a plain `append(msg)` is a structural problem, always enforced). Items stay plain strings."""
    def append(self, msg=None, rule=None):
        super().append(Problem(msg, rule))


class Problem(str):
    rule: str | None = None

    def __new__(cls, msg, rule=None):
        o = super().__new__(cls, msg)
        o.rule = rule
        return o


def strengths_of(cfg: dict | None, kind: dict | None = None) -> dict[str, str]:
    """{rule id: strength} of the active rules of the config's rulebook (the newest published one when the config
    carries none); {} when there is none, so every check stays a must."""
    try:
        book = (cfg or {}).get("rulebook") or rulebook.current()
    except FileNotFoundError:
        return {}
    return {r["id"]: r.get("strength", "must") for r in rulebook.active(book, kind or (cfg or {}).get("reel_kind"))}


def split_problems(errs: list, strengths: dict[str, str] | None, part_of=None) -> tuple[list[str], list[dict]]:
    """(must problems that send the answer back, advice for the should / idea ones). A problem with no rule, or whose
    rule the rulebook does not list, is a must."""
    hard, advice = [], []
    for e in errs:
        rid = getattr(e, "rule", None)
        st = (strengths or {}).get(rid, "must") if rid else "must"
        if st == "must":
            hard.append(str(e))
            continue
        try:
            title = rulebook.rule(rulebook.current(), rid)["title"]
        except (KeyError, FileNotFoundError):
            title = rid
        m = re.match(r"Part (\d+)", str(e))
        advice.append({"rule": rid, "title": title, "problem": str(e), "part": int(m.group(1)) if m else None})
    return hard, advice


def check_story_rules(part: dict, max_gap: int = 22, proof_by: int = 12, language: str | None = None) -> list[str]:
    """Retention rules for one part: a turn every ~5-8 s, proof of the hook's promise early, the reveal last,
    tracked lists only, no recaps. The words of every language are accepted; the messages use the story's own."""
    L = lang.spec(language)
    n, errs = part.get("part"), Errs()
    lines = [ln for sc in part["scenes"] for ln in sc["lines"] if ln.get("beat") not in ("hook", "cta", "rehook")]
    pos, total = [], 0
    for ln in lines:
        pos.append(total)
        total += len(line_tokens(ln["hinglish"]))
    for i, ln in enumerate(lines):
        t = ln["hinglish"]
        b = starts_banned(t)
        if b:
            errs.append(rule="script.turn-chain", msg=f"Part {n}: a line starts with {b!r} ({' '.join(t.split()[:5])}...); open it with "
                        f"{L['turn_words']} and a new problem or consequence instead.")
        if RECAP.search(t):
            errs.append(rule="script.context-inside-conflict", msg=f"Part {n}: no {L['recap_words']} recaps ({' '.join(t.split()[:5])}...); each part must stand alone.")
        if ln.get("beat") == "turn" and not starts_with_turn(t):
            errs.append(rule="script.turn-chain", msg=f"Part {n}: the [turn] line {' '.join(t.split()[:5])!r}... must open with a turn word "
                        f"({L['turn_words']}).")
    send_to = (part.get("send_to") or "").strip()
    nst = len(line_tokens(send_to))
    if not 3 <= nst <= 18 or not RELATIVE.search(send_to):
        errs.append(rule="script.send-fields", msg=f"Part {n}: send_to {send_to!r} must name ONE specific person the viewer would send this to, as a "
                    f"3-18 word clause with {L['relative_words']} (e.g. {L['send_to_example']}).")
    takeaway = (part.get("takeaway") or "").strip()
    nt = len(line_tokens(takeaway))
    if nt > 25:
        errs.append(rule="script.send-fields", msg=f"Part {n}: takeaway is {nt} words; at most 25.")
    if part.get("send_reason") == "useful" and not 3 <= nt <= 25:
        errs.append(rule="script.send-fields", msg=f"Part {n}: send_reason is 'useful' so takeaway is required (3-25 words): the free alternative, "
                    "the saving or the trick the viewer can use.")
    for sc in part["scenes"]:
        for ln in sc["lines"]:
            if PART_REF.search(ln["hinglish"]):
                errs.append(rule="script.shareability-send-test", msg=f"Part {n}: a line mentions a part number ({' '.join(ln['hinglish'].split()[:5])}...); each part "
                            "must stand alone: never refer to 'Part N' in the narration.")
    proofs = [pos[i] for i, ln in enumerate(lines) if ln.get("beat") == "proof"]
    if not proofs:
        errs.append(rule="script.proof-early", msg=f"Part {n}: no line has beat 'proof'; prove the hook's promise with a proof line within the first {proof_by} words.")
    elif proofs[0] > proof_by:
        errs.append(rule="script.proof-early", msg=f"Part {n}: the first proof line starts at word {proofs[0]}; it must start by word {proof_by} (about 5 s).")
    turns = [i for i, ln in enumerate(lines) if ln.get("beat") == "turn"]
    marks = [(0, None)] + [(pos[i], i) for i in turns] + [(total, None)]
    for (a, ia), (b, ib) in zip(marks, marks[1:]):
        if b - a > max_gap:
            where = ("the start" if ia is None else f"the turn at {' '.join(lines[ia]['hinglish'].split()[:4])!r}")
            to = ("the end" if ib is None else f"the turn at {' '.join(lines[ib]['hinglish'].split()[:4])!r}")
            errs.append(rule="script.turn-chain", msg=f"Part {n}: {b - a} words pass between {where} and {to} with no turn (max {max_gap}); "
                        f"add a [turn] line ({L['turn_words']}) in between.")
    if lines and lines[-1].get("beat") != "reveal":
        errs.append(rule="script.reveal-last", msg=f"Part {n}: the last line must have beat 'reveal' (the biggest number or twist).")
    items = sum(1 for ln in lines if ln.get("beat") == "item")
    hud = part.get("hud") or {}
    if items:
        if items < 2:
            errs.append(rule="script.tracked-lists", msg=f"Part {n}: only 1 'item' line; a tracked list needs 2-5 items (or make it a turn).")
        if hud.get("total") != items:
            errs.append(rule="script.tracked-lists", msg=f"Part {n}: hud.total is {hud.get('total')} but {items} lines have beat 'item'; make them equal.")
        if not 1 <= len(hud.get("label") or "") <= 14:
            errs.append(rule="script.tracked-lists", msg=f"Part {n}: hud.label must be 1-14 characters (e.g. 'LOOT').")
    elif hud.get("total"):
        errs.append(rule="script.tracked-lists", msg=f"Part {n}: hud.total is {hud.get('total')} but no line has beat 'item'; set hud to total 0.")
    return errs


def part_words(part: dict) -> int:
    return sum(len(words(ln["hinglish"])) for sc in part["scenes"] for ln in sc["lines"])


def make_validator(char_ids: set[str], wmin: int, wmax: int, smin: int = 4, smax: int = 6,
                   part_nos: list[int] | None = None, max_gap: int | None = None, proof_by: int | None = None,
                   language: str | None = None, strengths: dict[str, str] | None = None):
    def check(data: dict) -> None:
        errs = Errs()
        parts = data.get("parts") or []
        want = part_nos or [1, 2, 3]
        if sorted(p.get("part") for p in parts) != sorted(want):
            errs.append(f"Write exactly parts {', '.join(map(str, want))} (you wrote {len(parts)}).")
        for p in parts:
            n = part_words(p)
            if not wmin <= n <= wmax:
                errs.append(rule="script.word-budget", msg=f"Part {p['part']}: {n} words of narration; it must be {wmin}-{wmax} "
                            f"({'cut lines' if n > wmax else 'add a beat'}).")
            if max_gap is not None:
                errs.extend(check_story_rules(p, max_gap, proof_by or 12, language))
            if not smin <= len(p["scenes"]) <= smax:
                errs.append(rule="script.scene-split", msg=f"Part {p['part']}: {len(p['scenes'])} scenes; use {smin}-{smax}.")
            for sc in p["scenes"]:
                if not 2 <= len(sc["lines"]) <= 6:
                    errs.append(rule="script.lines-per-scene", msg=f"Part {p['part']} {sc['id']}: {len(sc['lines'])} lines; use 2-6 per scene.")
                for c in sc["characters"]:
                    if c not in char_ids:
                        errs.append(f"{sc['id']}: unknown character {c!r}; use {', '.join(sorted(char_ids))}.")
                for i, ln in enumerate(sc["lines"]):
                    if ln["speaker"] != "narrator" and ln["speaker"] not in char_ids:
                        errs.append(f"{sc['id']} line {i}: speaker {ln['speaker']!r} must be 'narrator' or a character id.")
                    nw = len(words(ln["hinglish"]))
                    if not 2 <= nw <= 18:
                        errs.append(rule="script.lines-per-scene", msg=f"{sc['id']} line {i}: {nw} words; keep lines 4-16 words (one breath).")
                    hard = [w for w in words(ln["hinglish"].lower()) if w in HARD_WORDS]
                    for w in hard:
                        errs.append(f"{sc['id']} line {i}: '{w}' is too formal; say '{HARD_WORDS[w]}' (easy spoken Hinglish).")
                    if not re.search(r"[ऀ-ॿ]", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: `devanagari` must be the same line in Devanagari script.")
                for fx in sc["sfx"]:
                    if not 0 <= fx["line"] < len(sc["lines"]):
                        errs.append(f"{sc['id']}: sfx line index {fx['line']} doesn't exist (0-{len(sc['lines']) - 1}).")
        hard, check.advice = split_problems(errs, strengths)
        if hard:
            raise ValueError("\n".join(hard))
    check.advice = []
    return check


def to_markdown(s: dict) -> str:
    out = [f"# {s['title']}", "", f"_{s['logline']}_", ""]
    for p in s["parts"]:
        out += [f"## Part {p['part']}: {p['title']}  ({part_words(p)} words)", "",
                f"**Hook:** {p['hook']}  ", f"**Cliffhanger:** {p['cliffhanger']}", ""]
        if p.get("hook_text") or p.get("cta_text"):
            out += [f"**On-screen hook:** {p.get('hook_text', '')}  ", f"**On-screen CTA:** {p.get('cta_text', '')}", ""]
        for sc in p["scenes"]:
            out += [f"### {sc['id']} · {sc['place']} · enter: {sc['transition_in']}",
                    f"_on screen: {', '.join(sc['characters']) or 'nobody'} · sound: {sc['ambience']}_", ""]
            fx = {f["line"]: f["sound"] for f in sc["sfx"]}
            for i, ln in enumerate(sc["lines"]):
                who = "" if ln["speaker"] == "narrator" else f"**[{ln['speaker']}]** "
                out.append(f"{i + 1}. {who}{ln['hinglish']}  \n   _({ln['delivery']}) {ln['picture']}_"
                           + (f"  \n   🔊 {fx[i]}" if i in fx else ""))
            out.append("")
    return "\n".join(out)


def series_wording(parts: int, seconds) -> dict:
    """Prompt wording for a series of `parts` reels (3 by default) or one standalone reel (parts=1)."""
    if parts == 1:
        return {"series": f"**ONE standalone vertical reel (YouTube Shorts / Instagram Reels), about {seconds} seconds**: "
                          "write exactly one part (`part` 1); there is no series, so never set up a next part",
                "tight_parts": "one tight, fast part",
                "ending": "It ends there on its payoff: the line people screenshot and send, not a cliffhanger."}
    return {"series": f"a **{parts}-part series of vertical reels (YouTube Shorts / Instagram Reels), about {seconds} "
                      "seconds each**",
            "tight_parts": f"{parts} tight, fast parts",
            "ending": (f"Parts 1-{parts - 1} end there on a cliffhanger; Part {parts} ends on its payoff or a short line "
                       "that stays with you.") if parts > 2 else
                      "Part 1 ends there on a cliffhanger; Part 2 ends on its payoff or a short line that stays with you."}


def _series_name(script: dict) -> str:
    n = len(script.get("parts") or [])
    return f"{n}-part series" if n > 1 else "one-reel (a single standalone part)"


def draft_script(transcript: Path, bible_path: Path, cfg: dict, parts: int, llm_dir: Path, note: str | None = None,
                 previous: Any = None, language: str = "hinglish") -> dict:
    """One script answer from the s0_script prompt, not written anywhere (make_script writes it; the Rules page's
    "Try on a story" writes trial parts with two rulebooks, through `cfg["rulebook"]`)."""
    segs = load_transcript(transcript)
    bible = json.loads(Path(bible_path).read_text())
    chars = [{"id": c["id"], "name": c["name"], "role": c["role"], "look": c["look"][:200]} for c in bible["characters"]]
    wmin, wmax = word_budget(cfg, language)
    smin, smax = int(cfg.get("script_scenes_min", 4)), int(cfg.get("script_scenes_max", 6))
    check = make_validator({c["id"] for c in chars}, wmin, wmax, smin, smax, list(range(1, parts + 1)),
                           int(cfg.get("turn_max_gap_words", 22)), int(cfg.get("proof_by_words", 12)), language,
                           strengths_of(cfg))
    data = LLM(cfg, llm_dir).ask(
        "s0_script",
        {"title": Path(transcript).stem if not bible.get("story") else bible["story"]["title"],
         "minutes": f"{segs[-1]['end'] / 60:.0f}", "transcript": " ".join(s["text"] for s in segs),
         "characters": chars, "words_min": str(wmin), "words_max": str(wmax),
         "scenes_min": str(smin), "scenes_max": str(smax), "part_seconds": str(cfg.get("part_seconds", 60)),
         "genre": (bible.get("story") or {}).get("genre", "horror"), "mood": (bible.get("story") or {}).get("mood", ""),
         **lang.prompt_vars(language), **series_wording(parts, cfg.get("part_seconds", 60))},
        schema=SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=48000, validate=check, retries=3, note=note,
        previous=previous)
    data["advice"] = list(check.advice)       # should / idea rules the answer broke (never sent back)
    data["rulebook_version"] = (cfg.get("rulebook") or {}).get("version") or rulebook.version()   # decision 0022
    data["reel_kind"] = cfg.get("reel_kind")         # and the kind of reel they were chosen for
    data["language"] = lang.normalise(language)
    return data


def editor_context(transcript: Path, bible_path: Path, cfg: dict) -> dict:
    """What the story editor needs to read a script like a viewer (reelgen.story_editor.review)."""
    bible = json.loads(Path(bible_path).read_text())
    story = bible.get("story") or {}
    source = " ".join(s["text"] for s in load_transcript(transcript))
    return {"title": story.get("title", ""), "genre": story.get("genre", ""), "mood": story.get("mood", ""),
            "characters": [{"id": c["id"], "name": c["name"], "role": c["role"]} for c in bible["characters"]],
            "source": source[:3000], "kind": cfg.get("reel_kind") or {},
            "length": cfg.get("length_s") or cfg.get("part_seconds")}


def make_script(transcript: Path, bible_path: Path, story: str, cfg: dict, parts: int = 3, note: str | None = None,
                previous: Any = None, language: str = "hinglish", editor: bool = True) -> Path:
    """Write the script; with the story editor on (default, config `story_editor`), it is read like a viewer and
    rewritten from the editor's notes (up to `editor_rounds`, default 2) before anyone sees it (decision 0022)."""
    out_dir = WORK / story
    out_dir.mkdir(parents=True, exist_ok=True)

    def write(editor_note: str | None, prev: Any) -> dict:
        both = "\n\n".join(x for x in (note, editor_note) if x) or None
        return draft_script(transcript, bible_path, cfg, parts, out_dir / "llm", both,
                            prev if prev is not None else previous, language)
    if editor and cfg.get("story_editor", True):
        from reelgen import story_editor
        data = story_editor.write_checked(write, editor_context(transcript, bible_path, cfg), cfg, out_dir / "llm",
                                          rounds=int(cfg.get("editor_rounds", 2)))
    else:
        data = write(None, None)
    data["source"] = {"transcript": str(Path(transcript)), "bible": str(Path(bible_path))}
    (out_dir / "script.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    (out_dir / "script.md").write_text(to_markdown(data))
    return out_dir / "script.json"


# --------------------------------------------------------------------------- condense (old long parts -> part_seconds)
CONDENSE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["parts"],
                   "properties": {"parts": SCHEMA["properties"]["parts"]}}


def condense_parts(src_story: str, story: str, part_nos: list[int], bible_path: Path, cfg: dict) -> Path:
    """reelgen condense: rewrite some parts of a finished (long) series to today's part length, keeping their beats,
    places, characters and numbers, and dropping their old opening hook and CTA (`reelgen hooks` writes new ones).
    The part before the first one is given as context, so the new parts still follow what was already posted.
    Output: work/<story>/script.json (only the chosen parts)."""
    src = json.loads((WORK / src_story / "script.json").read_text())
    for p in src["parts"]:                # scripts punched up before beats existed: first line = hook, last = CTA
        lines = [ln for sc in p["scenes"] for ln in sc["lines"]]
        if p.get("cta_text") and lines and not any(ln.get("beat") for ln in lines):
            lines[0]["beat"], lines[-1]["beat"] = "hook", "cta"
    by = {p["part"]: p for p in src["parts"]}
    missing = [n for n in part_nos if n not in by]
    if missing:
        raise StageError(f"work/{src_story}/script.json has no part {missing[0]}")
    bible = json.loads(Path(bible_path).read_text())
    chars = [{"id": c["id"], "name": c["name"], "role": c["role"]} for c in bible["characters"]]
    wmin, wmax = int(cfg.get("script_words_min", 135)), int(cfg.get("script_words_max", 170))
    smin, smax = int(cfg.get("script_scenes_min", 4)), int(cfg.get("script_scenes_max", 6))
    before = by.get(min(part_nos) - 1)
    out_dir = WORK / story
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in ("script_before_hooks.json", "script_before_flow.json", "hooks.json"):
        (out_dir / old).unlink(missing_ok=True)
    data = LLM(cfg, out_dir / "llm").ask(
        "s0_condense",
        {"previous": _script_text({"parts": [before]}) if before else "(none: these parts open the series)",
         "parts": _script_text({"parts": [by[n] for n in part_nos]}), "characters": chars,
         "words_min": str(wmin), "words_max": str(wmax), "scenes_min": str(smin), "scenes_max": str(smax),
         "part_seconds": str(cfg.get("part_seconds", 60)), "part_nos": ", ".join(map(str, part_nos)),
         "genre": (bible.get("story") or {}).get("genre", ""), "mood": (bible.get("story") or {}).get("mood", "")},
        schema=CONDENSE_SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=32000, validate=make_validator({c["id"] for c in chars}, wmin, wmax, smin, smax, part_nos,
                                int(cfg.get("turn_max_gap_words", 22)), int(cfg.get("proof_by_words", 12))), retries=3)
    new = {"title": src["title"], "logline": src["logline"], "source": src.get("source"), "condensed_from": src_story,
           "parts": sorted(data["parts"], key=lambda p: p["part"])}
    if src.get("voice_id"):
        new["voice_id"] = src["voice_id"]
    path = out_dir / "script.json"
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2))
    (out_dir / "script.md").write_text(to_markdown(new))
    return path


# --------------------------------------------------------------------------- hooks + CTAs (Instagram punch-up)
_LINE = {"type": "object", "additionalProperties": False,
         "required": ["speaker", "hinglish", "devanagari", "delivery", "picture"],
         "properties": {"speaker": _STR, "hinglish": _STR, "devanagari": _STR, "delivery": _STR, "picture": _STR}}
HOOKS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parts"],
    "properties": {"parts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["part", "replace_first", "opening", "hook_text", "cta", "cta_kind", "cta_text", "why"],
        "properties": {"part": {"type": "integer"}, "replace_first": {"type": "integer"},
                       "opening": {"type": "array", "items": _LINE}, "hook_text": _STR,
                       "cta": _LINE, "cta_kind": {"type": "string", "enum": ["send", "question", "vote"]},
                       "cta_text": _STR, "why": _STR}}}},
}

# Vague quantities that made weak hooks ("hazaaron ka software"); the first line should name a real number or pain.
VAGUE_WORDS = {"hazaaron", "hazaron", "hazaro", "laakhon", "lakhon", "lakho", "karodon", "croron", "kai",
               *lang.VAGUE_WORDS_EXTRA}
_BEAT_TAG = {"hook": " [HOOK]", "rehook": " [RE-HOOK]", "cta": " [CTA]", "turn": " [TURN]", "proof": " [PROOF]",
             "item": " [ITEM]", "reveal": " [REVEAL]"}


def _script_text(s: dict) -> str:
    out = []
    for p in s["parts"]:
        out.append(f"### Part {p['part']}: {p['title']}")
        if "send_to" in p and "send_reason" in p:
            out.append(f"Send test: send it to {p['send_to']} · why: {p['send_reason']}"
                       + (f" · takeaway: {p['takeaway']}" if p.get("takeaway") else ""))
        for sc in p["scenes"]:
            out.append(f"{sc['id']} ({sc['place']}; on screen: {', '.join(sc['characters'])})")
            out += [f"  {i}. [{ln['speaker']}]{_BEAT_TAG.get(ln.get('beat'), '')} {ln['hinglish']}  — picture: {ln['picture']}"
                    for i, ln in enumerate(sc["lines"])]
    return "\n".join(out)


def _card_tokens(text: str) -> list[str]:
    """Words of an on-screen card, numbers and amounts included ("₹15,000 → $10" is 2)."""
    return re.findall(r"[A-Za-z0-9₹$ऀ-ॿ][\w,.₹$'ऀ-ॿ]*", text)


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d[\d,.]*", text)


_ASK_FAMILIES = {"follow": r"\bfollow|फ़ॉलो|फॉलो", "comment": r"\bcomment|कमेंट", "send": r"\b(bhej|share|send|tag)|भेज|शेयर|टैग",
                 "subscribe": r"\bsubscri|सब्सक्राइब"}


def hooks_validator(script: dict, char_ids: set[str], max_words: int | None = None, allow_vote: bool = False,
                    language: str | None = None, strengths: dict[str, str] | None = None):
    L = lang.spec(language)
    def check(data: dict) -> None:
        errs = Errs()
        by = {p["part"]: p for p in data.get("parts") or []}
        for p in script["parts"]:
            h = by.get(p["part"])
            if h is None:
                errs.append(f"Part {p['part']} is missing.")
                continue
            first = p["scenes"][0]["lines"]
            k = h["replace_first"]
            if not 0 <= k <= len(first):
                errs.append(f"Part {p['part']}: replace_first must be 0-{len(first)}.")
                continue
            if not 1 <= len(h["opening"]) <= 2 and not (k == 0 and not h["opening"]):
                errs.append(rule="hooks.opening", msg=f"Part {p['part']}: write 1-2 opening lines.")
            if k == len(first) and not h["opening"]:
                errs.append(f"Part {p['part']}: the first scene would have no lines.")
            if h["opening"] and not 5 <= len(line_tokens(h["opening"][0]["hinglish"])) <= 10:
                errs.append(rule="hooks.opening", msg=f"Part {p['part']}: the first opening line has {len(line_tokens(h['opening'][0]['hinglish']))} "
                            "words; use 5-10.")
            if not 3 <= len(_card_tokens(h["hook_text"])) <= 7:
                errs.append(rule="hooks.hook-text", msg=f"Part {p['part']}: hook_text must be 3-7 words.")
            spoken = {n.replace(",", "") for ln in h["opening"] for n in _numbers(ln["hinglish"])}
            unsaid = [n for n in _numbers(h["hook_text"]) if n.replace(",", "") not in spoken]
            if len(_numbers(h["hook_text"])) > 2:
                errs.append(rule="hooks.hook-text", msg=f"Part {p['part']}: hook_text {h['hook_text']!r} has {len(_numbers(h['hook_text']))} numbers; "
                            "use one claim with at most one before→after pair.")
            elif unsaid:
                errs.append(rule="hooks.hook-text", msg=f"Part {p['part']}: hook_text says {unsaid[0]} but the opening voice doesn't: the card must make "
                            "the same claim as the voice. Write every card number in the opening's `hinglish` as digits "
                            "(e.g. '2 din ka kaam... 30 second mein'), or drop it from the card.")
            for label, text in (("hook_text", h["hook_text"]), ("the first opening line", (h["opening"] or [{"hinglish": ""}])[0]["hinglish"])):
                vague = ([w for w in words(text.lower()) if w in VAGUE_WORDS]
                         + re.findall(r"\bbahut\s+saar[ei]\b|\ba\s+lot\s+of\b|बहुत\s+सार[ेी]", text.lower()))
                if vague:
                    errs.append(rule="hooks.numbers-specific", msg=f"Part {p['part']}: {label} says {vague[0]!r}; name the real number or the real pain instead.")
            # the proof line must survive and come early (about 8 s)
            rest = first[k:]
            lead = sum(len(line_tokens(ln["hinglish"])) for ln in h["opening"])
            proof_at = None
            for sc_i, sc in enumerate(p["scenes"]):
                for ln in (rest if sc_i == 0 else sc["lines"]):
                    if ln.get("beat") == "proof":
                        proof_at = lead
                        break
                    lead += len(line_tokens(ln["hinglish"]))
                if proof_at is not None:
                    break
            if proof_at is None:
                errs.append(rule="hooks.numbers-twenty-seconds", msg=f"Part {p['part']}: don't replace the [PROOF] line (replace_first={k} removes it).")
            elif proof_at > 20:
                errs.append(rule="hooks.numbers-twenty-seconds", msg=f"Part {p['part']}: the [PROOF] line starts at word {proof_at} with your opening; it must start "
                            "by word 20 (about 8 s): shorten the opening or replace more lines before it.")
            # CTA
            kind = h["cta_kind"]
            ctext, cline = h["cta_text"], h["cta"]["hinglish"]
            if kind == "vote" and not allow_vote:
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: cta_kind 'vote' is not allowed here; use 'send' or 'question'.")
            if re.match(r"\s*comment\b", ctext, re.I):
                errs.append(rule="hooks.cta-text", msg=f"Part {p['part']}: cta_text {ctext!r}: Instagram treats comment-a-keyword asks as engagement "
                            f"bait. Use {L['cta_card_examples']}.")
            if not 2 <= len(_card_tokens(ctext)) <= 5:
                errs.append(rule="hooks.cta-text", msg=f"Part {p['part']}: cta_text must be 2-5 words.")
            if not 6 <= len(words(cline)) <= 13:
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: the cta line must be 6-13 words.")
            fam = [f for f, rx in _ASK_FAMILIES.items() if re.search(rx, cline, re.I)]
            if len(fam) > 1:
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: the cta line asks for {' and '.join(fam)}; ask for ONE thing.")
            if kind == "send" and "send" not in fam:
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: a 'send' cta line must ask to send it to a friend {L['send_line_rule']}")
            if PART_REF.search(cline) or PART_REF.search(ctext):
                errs.append(rule="hooks.numbers-standalone", msg=f"Part {p['part']}: the CTA must not mention 'Part N'; each part stands alone.")
            if (kind == "send" or re.search(r"\bshare\b", cline, re.I)) and not RELATIVE.search(cline):
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: the send CTA must name the specific friend with {L['relative_words']}, "
                            f"never a generic ask {L['send_line_rule']}")
            if kind == "question" and "?" not in cline:
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: a 'question' cta line must be a question (contain '?').")
            if kind == "vote" and not ("?" in cline and re.search(r"\b(ya|or)\b|(?<![\u0900-\u097F])या(?![\u0900-\u097F])", cline, re.I)):
                errs.append(rule="hooks.cta", msg=f"Part {p['part']}: a 'vote' cta line must be a two-option question ({L['vote_example']}).")
            if max_words:
                total = (sum(len(words(ln["hinglish"])) for ln in h["opening"]) + sum(len(words(ln["hinglish"])) for ln in rest)
                         + sum(len(words(ln["hinglish"])) for sc in p["scenes"][1:] for ln in sc["lines"])
                         + len(words(cline)))
                if total > max_words:
                    errs.append(rule="hooks.opening", msg=f"Part {p['part']}: with your opening and CTA the part has {total} words "
                                f"(over {max_words}, about {max_words / 2.5:.0f} s); replace more of the first lines "
                                "or shorten your lines.")
            for ln in h["opening"] + [h["cta"]]:
                if ln["speaker"] != "narrator" and ln["speaker"] not in char_ids:
                    errs.append(f"Part {p['part']}: speaker {ln['speaker']!r} must be 'narrator' or a character id.")
                if not re.search(r"[\u0900-\u097F]", ln["devanagari"]):
                    errs.append(f"Part {p['part']}: `devanagari` must be the line in Devanagari script.")
                for w in words(ln["hinglish"].lower()):
                    if w in HARD_WORDS:
                        errs.append(f"Part {p['part']}: '{w}' is too formal; say '{HARD_WORDS[w]}'.")
        hard, check.advice = split_problems(errs, strengths)
        if hard:
            raise ValueError("\n".join(hard))
    check.advice = []
    return check


def apply_hooks(script: dict, hooks: dict) -> dict:
    """Insert each part's legacy re-hook line (old hooks.json only) (before line `before_line` of scene `scene`, in the original numbering), splice
    its new opening into the first scene, append the CTA line to its last scene (shifting sfx line numbers), mark the
    lines' `beat` (hook / rehook / cta) and record hook_text / cta_text on the part."""
    s = json.loads(json.dumps(script))
    by = {h["part"]: h for h in hooks["parts"]}
    for p in s["parts"]:
        h = by[p["part"]]
        rh = h.get("rehook")
        if rh:
            sc = p["scenes"][rh["scene"]]
            i = rh["before_line"]
            sc["lines"].insert(i, dict(rh["line"], beat="rehook"))
            sc["sfx"] = [dict(f, line=f["line"] + 1) if f["line"] >= i else f for f in sc["sfx"]]
        sc = p["scenes"][0]
        k, new = h["replace_first"], [dict(ln) for ln in h["opening"]]
        if new:
            new[0]["beat"] = "hook"
        sc["lines"] = new + sc["lines"][k:]
        fx = []
        for f in sc["sfx"]:
            i = f["line"] - k + len(new) if f["line"] >= k else 0
            if not any(g["line"] == i for g in fx):
                fx.append(dict(f, line=i))
        sc["sfx"] = fx
        p["scenes"][-1]["lines"].append(dict(h["cta"], beat="cta"))
        p["hook"] = new[0]["hinglish"] if new else p["hook"]
        p["hook_text"], p["cta_text"] = h["hook_text"].strip(), h["cta_text"].strip()
        p["cta_kind"] = h.get("cta_kind", "")
    return s


def punch_up(story: str, bible_path: Path, cfg: dict, note: str | None = None, previous: Any = None,
             language: str | None = None) -> Path:
    """reelgen hooks: rewrite each part's opening for Reels and add a CTA (work/<story>/script.json; the previous
    version is kept as script_before_hooks.json)."""
    out_dir = WORK / story
    path = out_dir / "script.json"
    script = json.loads(path.read_text())
    if any(p.get("cta_text") for p in script["parts"]):
        script = json.loads((out_dir / "script_before_hooks.json").read_text())   # redo from the original
    else:
        (out_dir / "script_before_hooks.json").write_text(json.dumps(script, ensure_ascii=False, indent=2))
    bible = json.loads(Path(bible_path).read_text())
    ids = {c["id"] for c in bible["characters"]}
    story_info = bible.get("story") or {}
    language = lang.normalise(language or script.get("language"))
    check = hooks_validator(script, ids, cfg.get("part_words_max"), allow_vote=bool(cfg.get("cta_vote", False)),
                            language=language, strengths=strengths_of(cfg))
    hooks = LLM(cfg, out_dir / "llm").ask(
        "s0_hooks", {"script": _script_text(script), "genre": story_info.get("genre", ""), "mood": story_info.get("mood", ""),
                     **lang.prompt_vars(language),
                     "series": _series_name(script),
                     "part_seconds": str(cfg.get("part_seconds", 60)),
                     "cta_vote": "yes" if cfg.get("cta_vote") else "no",
                     "characters": ", ".join(f"{c['id']} ({c['name']}, {c['role'][:60]})" for c in bible["characters"])},
        schema=HOOKS_SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=24000, validate=check, retries=2, note=note, previous=previous)
    new = apply_hooks(script, hooks)
    new["hooks_rulebook_version"] = (cfg.get("rulebook") or {}).get("version") or rulebook.version()
    new["hooks_reel_kind"] = cfg.get("reel_kind")
    new["hooks_advice"] = list(check.advice)
    (out_dir / "hooks.json").write_text(json.dumps(hooks, ensure_ascii=False, indent=2))
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2))
    (out_dir / "script.md").write_text(to_markdown(new))
    return path


# --------------------------------------------------------------------------- spoken-flow polish
_FLOW_LINE = {"type": "object", "additionalProperties": False, "required": ["hinglish", "devanagari", "delivery"],
              "properties": {"hinglish": _STR, "devanagari": _STR, "delivery": _STR}}
FLOW_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parts"],
    "properties": {"parts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["part", "scenes"],
        "properties": {"part": {"type": "integer"}, "scenes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "lines"],
            "properties": {"id": _STR, "lines": {"type": "array", "items": _FLOW_LINE}}}}}}}},
}


def flow_validator(script: dict, max_gap: int = 22, proof_by: int = 12):
    """Polish may only reword: same lines, short lines, turn words kept, and a part that met the story rules
    (a turn every `max_gap` words, proof early, reveal last) must still meet them with the new wording."""
    def check(data: dict) -> None:
        errs = []
        by = {p["part"]: p for p in data.get("parts") or []}
        for p in script["parts"]:
            q = by.get(p["part"])
            if q is None:
                errs.append(f"Part {p['part']} is missing.")
                continue
            qs = {s["id"]: s for s in q["scenes"]}
            new_words, complete = 0, True
            for sc in p["scenes"]:
                s2 = qs.get(sc["id"])
                if s2 is None or len(s2["lines"]) != len(sc["lines"]):
                    errs.append(f"Part {p['part']} {sc['id']}: keep exactly {len(sc['lines'])} lines.")
                    complete = False
                    continue
                for i, ln in enumerate(s2["lines"]):
                    nw = len(words(ln["hinglish"]))
                    new_words += nw
                    if not 3 <= nw <= 18:
                        errs.append(f"{sc['id']} line {i}: {nw} words; keep 4-18.")
                    old_ln = sc["lines"][i]
                    if old_ln.get("beat") == "turn" and not starts_with_turn(ln["hinglish"]):
                        errs.append(f"{sc['id']} line {i}: the [TURN] line must keep a turn word at the start "
                                    "(lekin / isliye / tabhi / par / magar / achanak).")
                    bad = starts_banned(ln["hinglish"])
                    if bad:
                        errs.append(f"{sc['id']} line {i}: don't start a line with {bad!r}; use lekin / isliye / tabhi.")
                    if old_ln.get("beat") == "rehook" and nw > 12:
                        errs.append(f"{sc['id']} line {i}: the [RE-HOOK] line has {nw} words; keep it a sharp turn of at most 12.")
                    if not re.search(r"[ऀ-ॿ]", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: `devanagari` must be in Devanagari script.")
                    if re.search(r"\d", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: write numbers in `devanagari` as words.")
                    for w in words(ln["hinglish"].lower()):
                        if w in HARD_WORDS:
                            errs.append(f"{sc['id']} line {i}: '{w}' is too formal; say '{HARD_WORDS[w]}'.")
            old = part_words(p)
            if old and not 0.9 * old <= new_words <= 1.05 * old:
                errs.append(f"Part {p['part']}: {new_words} words; stay between {round(0.9 * old)} and "
                            f"{int(1.05 * old)} (today {old}): the part must stay short.")
            first = (qs.get(p["scenes"][0]["id"]) or {}).get("lines") or []
            if first and len(words(first[0]["hinglish"])) > 9:
                errs.append(f"Part {p['part']}: the first line (the hook) must stay at most 9 words.")
            if complete and not check_story_rules(p, max_gap, proof_by):
                reworded = json.loads(json.dumps(p))
                for sc in reworded["scenes"]:
                    for ln, new in zip(sc["lines"], qs[sc["id"]]["lines"]):
                        ln["hinglish"] = new["hinglish"]
                errs += check_story_rules(reworded, max_gap, proof_by)
        if errs:
            raise ValueError("\n".join(errs))
    return check


def polish_flow(story: str, bible_path: Path, cfg: dict, note: str | None = None, previous: Any = None) -> Path:
    """reelgen polish: rewrite every line's wording for natural spoken storytelling (same scenes, lines, speakers and
    pictures). The previous version is kept as script_before_flow.json; re-running starts from it."""
    out_dir = WORK / story
    path = out_dir / "script.json"
    backup = out_dir / "script_before_flow.json"
    if backup.exists():
        script = json.loads(backup.read_text())
    else:
        script = json.loads(path.read_text())
        backup.write_text(json.dumps(script, ensure_ascii=False, indent=2))
    story_info = (json.loads(Path(bible_path).read_text()).get("story") or {})
    data = LLM(cfg, out_dir / "llm").ask(
        "s0_flow", {"script": _script_text(script), "genre": story_info.get("genre", ""), "mood": story_info.get("mood", ""),
                    "series": _series_name(script)},
        schema=FLOW_SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=48000, validate=flow_validator(script, int(cfg.get("turn_max_gap_words", 22)), int(cfg.get("proof_by_words", 12))),
        retries=2, note=note, previous=previous)
    new = json.loads(json.dumps(script))
    by = {p["part"]: {s["id"]: s for s in p["scenes"]} for p in data["parts"]}
    for p in new["parts"]:
        for sc in p["scenes"]:
            for ln, q in zip(sc["lines"], by[p["part"]][sc["id"]]["lines"]):
                ln.update(hinglish=q["hinglish"].strip(), devanagari=q["devanagari"].strip(), delivery=q["delivery"].strip())
        p["hook"] = p["scenes"][0]["lines"][0]["hinglish"]
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2))
    (out_dir / "script.md").write_text(to_markdown(new))
    return path
