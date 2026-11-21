"""Retention rules as data: the rulebook's rules with a retention check (decision 0022, `reelgen.rulebook.retention`,
formerly rules/retention.json) are read fresh on every call, and each names a `kind` here.

The studio's retention check runs before the voice exists, so line times come from `estimate_timing` (script words at
`voice_wps` plus the pauses the voice step adds). Nothing about a rule (threshold, pattern, wording, label value) is
hard-coded in this module: change it on the Rules page, publish, and the next check uses it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable


RULES_PATH: Path | None = None   # a retention rules JSON to read instead of the rulebook (tests, experiments)
STATUSES = ("fail", "warn")


# ------------------------------------------------------------------------------------------------------ the lines


class Ctx:
    """What a kind sees: the part's lines (dicts with beat/start/end/hinglish), its duration and the labels."""

    def __init__(self, lines: list[dict], duration: float, labels: dict | None, rules: dict):
        self.lines, self.duration, self.labels, self.rules = lines, duration, labels or {}, rules
        self.hook = next((ln for ln in lines if ln["beat"] == "hook"), lines[0] if lines else None)
        self.body = [ln for ln in lines if ln is not self.hook and ln["beat"] != "cta"]
        self.cta = next((ln for ln in lines if ln["beat"] == "cta"), None)


def _words(text: str) -> int:
    return len(text.split())


ACRONYM_LETTER_WORDS = 0.6   # an acronym (UPI, OTT) is spelled letter by letter: ~0.6 spoken word per letter (calibrated 2026-11-20)
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ACRONYM = re.compile(r"^[^\w]*([A-Z]{2,5})[^\w]*$")


def _int_words(n: int) -> int:
    """Words the Hindi narrator needs to read an integer: 1-99 are one word; bigger numbers are read in crore, lakh,
    hazaar, sau groups (count word + unit word each) plus a 1-99 remainder."""
    if n < 100:
        return 1
    words = 0
    for unit in (10**7, 10**5, 1000, 100):
        q, n = divmod(n, unit)
        if q:
            words += _int_words(q) + 1
    return words + (1 if n else 0)


def _number_words(tok: str) -> float:
    """'5,996' -> 5, '1,00,000' -> 2, '2.5' -> 3 (integer part + 'point' + one word per decimal digit)."""
    tok = tok.rstrip(",")
    whole, _, frac = tok.partition(".")
    digits = whole.replace(",", "")
    n = _int_words(int(digits)) if digits else 0
    return n + (1 + len(frac) if frac else 0)


def spoken_words(text: str) -> float:
    """Words as the narrator speaks them, not as written. Numbers use the Indian reading (see _int_words); a rupee sign
    or "Rs" adds "rupaye", "%" adds "percent", "10x" is number + 1; an all-caps 2-5 letter token is spelled out
    (letters x ACRONYM_LETTER_WORDS); punctuation-only tokens count 0; every other token is 1."""
    total = 0.0
    for tok in text.split():
        core = tok.strip("\"'()[]{}!?.,;:-–—…")
        if re.fullmatch(r"(?i)rs\.?", tok.strip("(\"'")):
            total += 1                                         # "Rs 500": the unit word, the number follows as its own token
            continue
        extra = 0
        if "₹" in tok:
            extra += 1
        if "%" in tok:
            extra += 1
        m = _NUM.search(tok)
        if m:
            total += _number_words(m.group(0)) + extra
            rest = (tok[:m.start()] + tok[m.end():]).replace("₹", "").replace("%", "")
            if re.search(r"[A-Za-z]", rest):                   # "10x", "5L": the suffix is a spoken word
                total += 1
            continue
        a = _ACRONYM.match(tok)
        if a:
            total += len(a.group(1)) * ACRONYM_LETTER_WORDS
        elif extra:
            total += extra
        elif re.search(r"\w", core):
            total += 1
    return total


Result = tuple[bool, str, "dict | None"]   # (ok, detail, line to point at when not ok)


def _beat(ln: dict | None) -> str:
    return (ln["beat"] if ln else "") or "plain"


def _beat_after_hook(p: dict, c: Ctx, rule: dict) -> Result:
    first = c.body[0] if c.body else None
    if first is None:
        return False, "There is no line after the hook", None
    if first["beat"] != p["beat"]:
        return False, (f"The line after the hook is a {_beat(first)} line, not the {p['beat']} "
                       f"(rule: a {p['beat']} by {p['by_s']:g} s)"), first
    ok = first["start"] <= p["by_s"]
    return ok, f"The {p['beat']} starts at ≈{first['start']:.1f} s (rule: by {p['by_s']:g} s)", first


def _label_text(rules: dict, name: str, value: str) -> str:
    d = rules["labels"][name]
    return f"{d['question']}: {d.get('values', {}).get(value, value)}"


def _label(p: dict, c: Ctx, rule: dict) -> Result:
    name = p["label"]
    value = c.labels.get(name, "")
    d = c.rules["labels"][name]
    about = p.get("about") or d.get("about")
    if about is None:
        about = "hook" if "hook" in d["question"].lower() and "after the hook" not in d["question"].lower() else "after_hook"
    line = c.hook if about == "hook" else (c.body[0] if c.body else None)
    return value in p["pass"], _label_text(c.rules, name, value), line


def _no_patterns_before(p: dict, c: Ctx, rule: dict) -> Result:
    pats = [re.compile(x, re.I) for x in p["patterns"]]
    hit = next((ln for ln in c.lines if ln["start"] < p["before_s"] and any(r.search(ln["hinglish"]) for r in pats)), None)
    if hit:
        return False, f"Setup wording at ≈{hit['start']:.1f} s: \"{hit['hinglish']}\" (rule: none before {p['before_s']:g} s)", hit
    return True, f"No setup wording before {p['before_s']:g} s", None


def _length_range(p: dict, c: Ctx, rule: dict) -> Result:
    d = c.duration
    wps = sum(spoken_words(ln["hinglish"]) for ln in c.lines) / d if d else 0.0
    detail = f"The part is ≈{d:.1f} s long at {wps:.2f} words/s (rule: {p['min_s']:g}-{p['max_s']:g} s)"
    return p["min_s"] <= d <= p["max_s"], detail, None


def _length_status(p: dict, c: Ctx, rule: dict) -> str:
    return p.get("under", rule["broken"]) if c.duration < p["min_s"] else rule["broken"]


def _label_line_outside(p: dict, c: Ctx, rule: dict) -> Result:
    by_key = {ln["key"]: ln for ln in c.lines}
    ln = by_key.get(c.labels.get(p["label"]) or "")
    a, b = p["not_in_s"]
    if ln is None:
        return True, "No line names it", None
    if a <= ln["start"] <= b:
        return False, f"Named at ≈{ln['start']:.1f} s (rule: not between {a:g} and {b:g} s)", ln
    return True, f"First named at ≈{ln['start']:.1f} s", None


def _max_beat_length(p: dict, c: Ctx, rule: dict) -> Result:
    ln = next((x for x in c.lines if x["beat"] == p["beat"]), None)
    if ln is None:
        return True, f"There is no {p['beat']} line", None
    n = ln["end"] - ln["start"]
    return n <= p["max_s"], f"The {p['beat']} lasts ≈{n:.1f} s (rule: at most {p['max_s']:.1f} s)", ln


def _last_body_beat(p: dict, c: Ctx, rule: dict) -> Result:
    last = c.body[-1] if c.body else None
    if last and last["beat"] == p["beat"]:
        return True, f"The last story line is the {p['beat']}", last
    return False, f"The last story line is a {_beat(last)} line, not the {p['beat']}", last


def _no_beat_after(p: dict, c: Ctx, rule: dict) -> Result:
    late = next((x for x in c.lines if x["beat"] == p["beat"] and x["start"] > p["after_s"]), None)
    if late:
        return False, f"A {p['beat']} starts at ≈{late['start']:.1f} s (rule: none after {p['after_s']:g} s)", late
    return True, f"No {p['beat']} after {p['after_s']:g} s", None


def _max_beat_gap(p: dict, c: Ctx, rule: dict) -> Result:
    body = c.body
    gap = None
    if body:
        marks = [body[0]["start"]] + [x["start"] for x in body[1:] if x["beat"] == p["beat"]] + [body[-1]["end"]]
        pairs = list(zip(marks, marks[1:]))
        worst = max(pairs, key=lambda q: q[1] - q[0]) if pairs else None
        if worst and worst[1] - worst[0] > p["max_s"]:
            gap = worst
    if gap:
        near = next((x for x in body if x["start"] >= gap[0]), None)
        return False, f"No {p['beat']} between ≈{gap[0]:.1f} s and ≈{gap[1]:.1f} s (rule: one every {p['max_s']:g} s)", near
    return True, f"A {p['beat']} lands at least every {p['max_s']:g} s", None


KINDS: dict[str, Callable[[dict, Ctx, dict], Result]] = {
    "beat_after_hook": _beat_after_hook, "label": _label, "no_patterns_before": _no_patterns_before,
    "length_range": _length_range, "label_line_outside": _label_line_outside, "max_beat_length": _max_beat_length,
    "last_body_beat": _last_body_beat, "no_beat_after": _no_beat_after, "max_beat_gap": _max_beat_gap,
}
LABEL_KINDS = ("label", "label_line_outside")


# --------------------------------------------------------------------------------------------------------- rules


def load_rules(path: Path | None = None, kind: dict | None = None) -> dict:
    """Read and validate the retention rules: from the newest published rulebook, or from `path` / RULES_PATH
    (fresh every call, so a newly published rulebook applies at once)."""
    path = path or RULES_PATH
    if path is None:
        from reelgen import rulebook
        rules = rulebook.retention(kind=kind)
    else:
        try:
            rules = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ValueError(f"Can't read the retention rules {path}: {e}") from e
    if not isinstance(rules, dict) or not isinstance(rules.get("version"), int) or isinstance(rules["version"], bool):
        raise ValueError("Retention rules: `version` must be an integer")
    labels = rules.setdefault("labels", {})
    seen: set[str] = set()
    for r in rules.get("rules") or []:
        rid = r.get("id")
        if not rid or rid in seen:
            raise ValueError(f"Retention rules: missing or duplicate rule id {rid!r}")
        seen.add(rid)
        if r.get("kind") not in KINDS:
            raise ValueError(f"Retention rules: {rid} has unknown kind {r.get('kind')!r}")
        if r.get("broken") not in STATUSES:
            raise ValueError(f"Retention rules: {rid} `broken` must be fail or warn")
        if not r.get("why"):
            raise ValueError(f"Retention rules: {rid} needs a `why`")
        if r["kind"] in LABEL_KINDS:
            name = (r.get("params") or {}).get("label")
            if name not in labels:
                raise ValueError(f"Retention rules: {rid} names unknown label {name!r}")
    rules.setdefault("rules", [])
    return rules


def enabled_rules(rules: dict) -> list[dict]:
    return [r for r in rules["rules"] if r.get("enabled", True)]


# ------------------------------------------------------------------------------------------------------ timing


def estimate_timing(part: dict, cfg: dict) -> tuple[list[dict], float]:
    """Line times estimated from the script (words / voice_wps + pauses), as the voice step will roughly lay them out."""
    wps = float(cfg.get("voice_wps", 2.95))
    ellipsis = float(cfg.get("voice_ellipsis_pause", 0.0))
    t = float(cfg.get("voice_lead_in", 0.2))
    line_gap, scene_gap = float(cfg.get("voice_line_gap", 0.15)), float(cfg.get("voice_scene_gap", 0.45))
    rows: list[dict] = []
    scenes = part.get("scenes") or []
    for si, sc in enumerate(scenes):
        lines = sc.get("lines") or []
        for i, ln in enumerate(lines):
            text = ln.get("hinglish") or ""
            dur = max(0.4, spoken_words(text) / wps) + ellipsis * text.count("...")
            rows.append({"key": f"p{part['part']}:{sc['id']}:{i}", "scene": sc["id"], "i": i,
                         "beat": (ln.get("beat") or "").strip().lower(), "speaker": ln.get("speaker", "narrator"),
                         "hinglish": text, "start": t, "end": t + dur})
            t += dur
            last_in_scene = i == len(lines) - 1
            if not last_in_scene:
                t += line_gap
            elif si < len(scenes) - 1:
                t += scene_gap
    return rows, t + float(cfg.get("voice_tail", 0.6))


# ----------------------------------------------------------------------------------------------------- checking


def check_part(rules: dict, lines: list[dict], duration: float, labels: dict | None = None) -> list[dict]:
    ctx = Ctx(lines, duration, labels, rules)
    out = []
    for r in enabled_rules(rules):
        if r["kind"] in LABEL_KINDS and labels is None:
            continue
        p = r.get("params") or {}
        ok, detail, line = KINDS[r["kind"]](p, ctx, r)
        status = "pass" if ok else (_length_status(p, ctx, r) if r["kind"] == "length_range" else r["broken"])
        out.append({"id": r["id"], "title": r.get("title", r["id"]), "status": status, "detail": detail,
                    "why": r["why"],
                    "line": {"scene": line["scene"], "line": line.get("line", line.get("i"))} if line and status != "pass" else None})
    return out


# ------------------------------------------------------------------------------------------------------ prompt


def fixable_ids(rules: dict) -> list[str]:
    return [r["id"] for r in enabled_rules(rules) if r.get("fix")]


def labels_schema(rules: dict) -> dict:
    props: dict[str, Any] = {"part": {"type": "integer"}}
    for name, d in rules["labels"].items():
        props[name] = {"type": "string"} if d.get("line") else {"type": "string", "enum": list(d.get("values") or {})}
    ids = fixable_ids(rules)
    props["fixes"] = {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["key", "check", "hinglish", "devanagari", "why"],
        "properties": {"key": {"type": "string"}, "check": {"type": "string", **({"enum": ids} if ids else {})},
                       "hinglish": {"type": "string"}, "devanagari": {"type": "string"}, "why": {"type": "string"}}}}
    return {"type": "object", "additionalProperties": False, "required": ["parts"],
            "properties": {"parts": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": list(props), "properties": props}}}}


def prompt_variables(rules: dict, parts_text: str, failures_text: str, timing_note: str) -> dict[str, str]:
    labels = []
    for name, d in rules["labels"].items():
        if d.get("line"):
            labels.append(f"- `{name}`: {d['question']}")
        else:
            vals = ", ".join(f"`{k}` ({v})" for k, v in (d.get("values") or {}).items())
            labels.append(f"- `{name}`: {d['question']}: {vals}")
    fix_rules = [f"- {r['id']} ({r.get('title', r['id'])}): {r['fix']}" for r in enabled_rules(rules) if r.get("fix")]
    return {"version": str(rules["version"]), "evidence": "\n".join(f"- {s}" for s in rules.get("summary") or []),
            "labels": "\n".join(labels), "rules": "\n".join(fix_rules), "parts": parts_text,
            "failures": failures_text, "timing_note": timing_note}
