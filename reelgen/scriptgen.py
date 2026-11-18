"""Script-first mode, step 1: adapt a whole story into a 3-part series script (storyboard included).

    reelgen script --transcript input/captions.srt --bible work/lucknow-p1/bible.json --story lucknow-series

Writes work/<story>/script.json (machine-readable) and script.md (for the creator to read and edit).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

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
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["title", "logline", "parts"],
    "properties": {
        "title": _STR, "logline": _STR,
        "parts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["part", "title", "hook", "cliffhanger", "scenes"],
            "properties": {
                "part": {"type": "integer"}, "title": _STR, "hook": _STR, "cliffhanger": _STR,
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
                            "required": ["speaker", "hinglish", "devanagari", "delivery", "picture"],
                            "properties": {"speaker": _STR, "hinglish": _STR, "devanagari": _STR,
                                           "delivery": _STR, "picture": _STR}}},
                    }}},
            }}},
    },
}


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zऀ-ॿ']+", text)


def part_words(part: dict) -> int:
    return sum(len(words(ln["hinglish"])) for sc in part["scenes"] for ln in sc["lines"])


def make_validator(char_ids: set[str], wmin: int, wmax: int):
    def check(data: dict) -> None:
        errs = []
        parts = data.get("parts") or []
        if len(parts) != 3:
            errs.append(f"Write exactly 3 parts (you wrote {len(parts)}).")
        for p in parts:
            n = part_words(p)
            if not wmin <= n <= wmax:
                errs.append(f"Part {p['part']}: {n} words of narration; it must be {wmin}-{wmax} "
                            f"({'cut lines' if n > wmax else 'add a beat'}).")
            if not 4 <= len(p["scenes"]) <= 6:
                errs.append(f"Part {p['part']}: {len(p['scenes'])} scenes; use 4-6.")
            for sc in p["scenes"]:
                if not 2 <= len(sc["lines"]) <= 6:
                    errs.append(f"Part {p['part']} {sc['id']}: {len(sc['lines'])} lines; use 2-6 per scene.")
                for c in sc["characters"]:
                    if c not in char_ids:
                        errs.append(f"{sc['id']}: unknown character {c!r}; use {', '.join(sorted(char_ids))}.")
                for i, ln in enumerate(sc["lines"]):
                    if ln["speaker"] != "narrator" and ln["speaker"] not in char_ids:
                        errs.append(f"{sc['id']} line {i}: speaker {ln['speaker']!r} must be 'narrator' or a character id.")
                    nw = len(words(ln["hinglish"]))
                    if not 2 <= nw <= 18:
                        errs.append(f"{sc['id']} line {i}: {nw} words; keep lines 4-16 words (one breath).")
                    hard = [w for w in words(ln["hinglish"].lower()) if w in HARD_WORDS]
                    for w in hard:
                        errs.append(f"{sc['id']} line {i}: '{w}' is too formal; say '{HARD_WORDS[w]}' (easy spoken Hinglish).")
                    if not re.search(r"[ऀ-ॿ]", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: `devanagari` must be the same line in Devanagari script.")
                for fx in sc["sfx"]:
                    if not 0 <= fx["line"] < len(sc["lines"]):
                        errs.append(f"{sc['id']}: sfx line index {fx['line']} doesn't exist (0-{len(sc['lines']) - 1}).")
        if errs:
            raise ValueError("\n".join(errs))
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


def make_script(transcript: Path, bible_path: Path, story: str, cfg: dict) -> Path:
    segs = load_transcript(transcript)
    bible = json.loads(Path(bible_path).read_text())
    chars = [{"id": c["id"], "name": c["name"], "role": c["role"], "look": c["look"][:200]} for c in bible["characters"]]
    wmin, wmax = int(cfg.get("script_words_min", 135)), int(cfg.get("script_words_max", 170))
    out_dir = WORK / story
    out_dir.mkdir(parents=True, exist_ok=True)
    data = LLM(cfg, out_dir / "llm").ask(
        "s0_script",
        {"title": Path(transcript).stem if not bible.get("story") else bible["story"]["title"],
         "minutes": f"{segs[-1]['end'] / 60:.0f}", "transcript": " ".join(s["text"] for s in segs),
         "characters": chars, "words_min": str(wmin), "words_max": str(wmax),
         "genre": (bible.get("story") or {}).get("genre", "horror"), "mood": (bible.get("story") or {}).get("mood", "")},
        schema=SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=48000, validate=make_validator({c["id"] for c in chars}, wmin, wmax), retries=2)
    data["source"] = {"transcript": str(Path(transcript)), "bible": str(Path(bible_path))}
    (out_dir / "script.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    (out_dir / "script.md").write_text(to_markdown(data))
    return out_dir / "script.json"


# --------------------------------------------------------------------------- hooks + CTAs (Instagram punch-up)
_LINE = {"type": "object", "additionalProperties": False,
         "required": ["speaker", "hinglish", "devanagari", "delivery", "picture"],
         "properties": {"speaker": _STR, "hinglish": _STR, "devanagari": _STR, "delivery": _STR, "picture": _STR}}
HOOKS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parts"],
    "properties": {"parts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["part", "replace_first", "opening", "hook_text", "cta", "cta_text", "why"],
        "properties": {"part": {"type": "integer"}, "replace_first": {"type": "integer"},
                       "opening": {"type": "array", "items": _LINE}, "hook_text": _STR,
                       "cta": _LINE, "cta_text": _STR, "why": _STR}}}},
}


def _script_text(s: dict) -> str:
    out = []
    for p in s["parts"]:
        out.append(f"### Part {p['part']}: {p['title']}")
        for sc in p["scenes"]:
            out.append(f"{sc['id']} ({sc['place']}; on screen: {', '.join(sc['characters'])})")
            out += [f"  {i}. [{ln['speaker']}] {ln['hinglish']}  — picture: {ln['picture']}" for i, ln in enumerate(sc["lines"])]
    return "\n".join(out)


def hooks_validator(script: dict, char_ids: set[str]):
    def check(data: dict) -> None:
        errs = []
        by = {p["part"]: p for p in data.get("parts") or []}
        for p in script["parts"]:
            h = by.get(p["part"])
            if h is None:
                errs.append(f"Part {p['part']} is missing.")
                continue
            first = p["scenes"][0]["lines"]
            if not 0 <= h["replace_first"] <= len(first):
                errs.append(f"Part {p['part']}: replace_first must be 0-{len(first)}.")
            if not 1 <= len(h["opening"]) <= 2 and not (h["replace_first"] == 0 and not h["opening"]):
                errs.append(f"Part {p['part']}: write 1-2 opening lines.")
            if h["replace_first"] == len(first) and not h["opening"]:
                errs.append(f"Part {p['part']}: the first scene would have no lines.")
            if h["opening"] and len(words(h["opening"][0]["hinglish"])) > 9:
                errs.append(f"Part {p['part']}: the first opening line has {len(words(h['opening'][0]['hinglish']))} words; at most 9.")
            if not 2 <= len(words(h["hook_text"])) <= 6:
                errs.append(f"Part {p['part']}: hook_text must be 2-6 words.")
            if not 6 <= len(words(h["cta"]["hinglish"])) <= 13:
                errs.append(f"Part {p['part']}: the cta line must be 6-13 words.")
            if not 1 <= len(words(h["cta_text"])) <= 5:
                errs.append(f"Part {p['part']}: cta_text must be 2-5 words.")
            for ln in h["opening"] + [h["cta"]]:
                if ln["speaker"] != "narrator" and ln["speaker"] not in char_ids:
                    errs.append(f"Part {p['part']}: speaker {ln['speaker']!r} must be 'narrator' or a character id.")
                if not re.search(r"[ऀ-ॿ]", ln["devanagari"]):
                    errs.append(f"Part {p['part']}: `devanagari` must be the line in Devanagari script.")
                for w in words(ln["hinglish"].lower()):
                    if w in HARD_WORDS:
                        errs.append(f"Part {p['part']}: '{w}' is too formal; say '{HARD_WORDS[w]}'.")
        if errs:
            raise ValueError("\n".join(errs))
    return check


def apply_hooks(script: dict, hooks: dict) -> dict:
    """Splice each part's new opening into its first scene (shifting that scene's sfx line numbers), append the CTA
    line to its last scene, and record hook_text / cta_text on the part."""
    s = json.loads(json.dumps(script))
    by = {h["part"]: h for h in hooks["parts"]}
    for p in s["parts"]:
        h = by[p["part"]]
        sc = p["scenes"][0]
        k, new = h["replace_first"], list(h["opening"])
        sc["lines"] = new + sc["lines"][k:]
        fx = []
        for f in sc["sfx"]:
            i = f["line"] - k + len(new) if f["line"] >= k else 0
            if not any(g["line"] == i for g in fx):
                fx.append(dict(f, line=i))
        sc["sfx"] = fx
        p["scenes"][-1]["lines"].append(dict(h["cta"]))
        p["hook"] = new[0]["hinglish"] if new else p["hook"]
        p["hook_text"], p["cta_text"] = h["hook_text"].strip(), h["cta_text"].strip()
    return s


def punch_up(story: str, bible_path: Path, cfg: dict) -> Path:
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
    hooks = LLM(cfg, out_dir / "llm").ask(
        "s0_hooks", {"script": _script_text(script), "genre": story_info.get("genre", ""), "mood": story_info.get("mood", ""),
                     "characters": ", ".join(f"{c['id']} ({c['name']}, {c['role'][:60]})" for c in bible["characters"])},
        schema=HOOKS_SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=24000, validate=hooks_validator(script, ids), retries=2)
    new = apply_hooks(script, hooks)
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


def flow_validator(script: dict):
    def check(data: dict) -> None:
        errs = []
        by = {p["part"]: p for p in data.get("parts") or []}
        for p in script["parts"]:
            q = by.get(p["part"])
            if q is None:
                errs.append(f"Part {p['part']} is missing.")
                continue
            qs = {s["id"]: s for s in q["scenes"]}
            new_words = 0
            for sc in p["scenes"]:
                s2 = qs.get(sc["id"])
                if s2 is None or len(s2["lines"]) != len(sc["lines"]):
                    errs.append(f"Part {p['part']} {sc['id']}: keep exactly {len(sc['lines'])} lines.")
                    continue
                for i, ln in enumerate(s2["lines"]):
                    nw = len(words(ln["hinglish"]))
                    new_words += nw
                    if not 3 <= nw <= 18:
                        errs.append(f"{sc['id']} line {i}: {nw} words; keep 4-18.")
                    if not re.search(r"[ऀ-ॿ]", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: `devanagari` must be in Devanagari script.")
                    if re.search(r"\d", ln["devanagari"]):
                        errs.append(f"{sc['id']} line {i}: write numbers in `devanagari` as words.")
                    for w in words(ln["hinglish"].lower()):
                        if w in HARD_WORDS:
                            errs.append(f"{sc['id']} line {i}: '{w}' is too formal; say '{HARD_WORDS[w]}'.")
            old = part_words(p)
            if old and not 0.9 * old <= new_words <= 1.1 * old:
                errs.append(f"Part {p['part']}: {new_words} words; stay within ±10% of {old}.")
            first = (qs.get(p["scenes"][0]["id"]) or {}).get("lines") or []
            if first and len(words(first[0]["hinglish"])) > 9:
                errs.append(f"Part {p['part']}: the first line (the hook) must stay at most 9 words.")
        if errs:
            raise ValueError("\n".join(errs))
    return check


def polish_flow(story: str, bible_path: Path, cfg: dict) -> Path:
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
        "s0_flow", {"script": _script_text(script), "genre": story_info.get("genre", ""), "mood": story_info.get("mood", "")},
        schema=FLOW_SCHEMA, model=cfg.get("model_script", cfg["model_compose"]), effort=cfg.get("script_effort", "medium"),
        max_tokens=48000, validate=flow_validator(script), retries=2)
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
