"""The story editor: reads a script like a viewer before the creator sees it (decided 2026-11-22).

One Claude call scores the script on nine things and lists concrete problems with fixes; it never rewrites. Code
decides whether the script passes. `write_checked` asks the writer for a script, has it reviewed, and (up to `rounds`
times) asks the writer again with the editor's notes turned into a rewrite note, keeping the best version.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from reelgen.llm import LLM

SCORES = ("makes_sense", "no_contradictions", "one_arc", "cause_and_effect", "every_line_earns",
          "ending_pays_off_hook", "sounds_spoken", "holds_attention", "would_post")
PASS_MIN = 3
STRICT_MIN = {"makes_sense": 4, "no_contradictions": 4}
SOURCE_CHARS = 3000

_SCORE = {"type": "integer", "minimum": 1, "maximum": 5}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["scores", "problems", "summary"],
    "properties": {
        "scores": {"type": "object", "additionalProperties": False, "required": list(SCORES),
                   "properties": {k: _SCORE for k in SCORES}},
        "problems": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["part", "scene", "line", "what", "fix"],
            "properties": {"part": {"type": "integer"}, "scene": {"type": "string"}, "line": {"type": "integer"},
                           "what": {"type": "string"}, "fix": {"type": "string"}}}},
        "summary": {"type": "string"},
    },
}


def _validate(data: Any) -> None:
    scores = (data or {}).get("scores") or {}
    for k in SCORES:
        v = scores.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            raise ValueError(f"score {k} must be a whole number from 1 to 5, got {v!r}")


def script_text(script: dict) -> str:
    """The script as the editor reads it: parts, scenes, numbered lines with speaker and the beat tag."""
    out: list[str] = []
    for p in script.get("parts") or []:
        out.append(f"### Part {p.get('part')}: {p.get('title', '')}")
        if isinstance(p.get("seconds"), int):
            out.append(f"Length: {p['seconds']} s" + (f" (why: {p['seconds_why']})" if p.get("seconds_why") else ""))
        if isinstance(p.get("plan"), dict):
            pl = p["plan"]
            out.append(f"Plan: promise: {pl.get('promise', '')} | value: {pl.get('value', '')} | pull: "
                       f"{pl.get('pull', '')} | re-hooks: {'; '.join(pl.get('rehooks') or []) or 'none'}")
        if p.get("hook_text"):
            out.append(f"Hook card: {p['hook_text']}")
        if p.get("send_to"):
            out.append(f"Send test: send it to {p['send_to']} ({p.get('send_reason', '')})"
                       + (f"; takeaway: {p['takeaway']}" if p.get("takeaway") else ""))
        for sc in p.get("scenes") or []:
            out.append(f"{sc.get('id')} (place: {sc.get('place', '')})")
            for i, ln in enumerate(sc.get("lines") or []):
                beat = f" <{ln['beat']}>" if ln.get("beat") else ""
                out.append(f"  {i}. [{ln.get('speaker', 'narrator')}]{beat} {ln.get('hinglish', '')}")
        if p.get("cta_text"):
            out.append(f"Closing card: {p['cta_text']}")
    return "\n".join(out)


def review(script: dict, ctx: dict, cfg: dict, llm_dir: Path) -> dict:
    """One editor read of the script: {scores, problems, summary}. `ctx`: title, genre, mood, characters (id, name,
    role), source (brief, outline or the start of the transcript), kind (the reel's kind) and length (target)."""
    source = str(ctx.get("source") or "")[:SOURCE_CHARS]
    kind = ctx.get("kind")
    variables = {
        "title": str(ctx.get("title") or ""),
        "kind": kind if isinstance(kind, str) else " / ".join(str(v) for v in (kind or {}).values()) or "story",
        "genre": str(ctx.get("genre") or ""), "mood": str(ctx.get("mood") or ""),
        "length": str(ctx.get("length") or cfg.get("part_seconds", "")) or "not set",
        "characters": ctx.get("characters") or [], "source": source or "(none)", "script": script_text(script),
        "voice_examples": _examples(kind if isinstance(kind, dict) else None, cfg),
    }
    data = LLM(cfg, Path(llm_dir)).ask(
        "studio_story_editor", variables, schema=SCHEMA, model=cfg.get("model_script", cfg["model_compose"]),
        effort=cfg.get("editor_effort", "high"), max_tokens=8000, validate=_validate, retries=1)
    return {"scores": {k: int(data["scores"][k]) for k in SCORES},
            "problems": [{"part": int(p["part"]), "scene": p.get("scene", ""), "line": int(p.get("line", -1)),
                          "what": p.get("what", ""), "fix": p.get("fix", "")} for p in data.get("problems") or []],
            "summary": data.get("summary", "")}


def _examples(kind: dict | None, cfg: dict) -> str:
    from reelgen import voice_examples as ve
    return ve.examples_text(kind, n=int(cfg.get("editor_examples_n", 2)), exclude=cfg.get("examples_exclude") or ()) \
        or "(the reel study has no reels of this kind yet)"


def passed(verdict: dict) -> bool:
    """Every score at least 3, and makes_sense and no_contradictions at least 4."""
    scores = verdict.get("scores") or {}
    if any(not isinstance(scores.get(k), int) for k in SCORES):
        return False
    return all(scores[k] >= max(PASS_MIN, STRICT_MIN.get(k, 0)) for k in SCORES)


def editor_note(verdict: dict) -> str:
    """The editor's problems as a numbered rewrite note for the writer."""
    lines = ["A story editor read this script as a viewer and found these problems. Fix each one, change nothing "
             "else that works, and keep every other rule:"]
    for i, p in enumerate(verdict.get("problems") or [], 1):
        where = f"part {p.get('part')}" + (f", scene {p['scene']}" if p.get("scene") else "") \
            + (f", line {p['line']}" if isinstance(p.get("line"), int) and p["line"] >= 0 else "")
        lines.append(f"{i}. ({where}) {p.get('what', '')} Fix: {p.get('fix', '')}")
    if len(lines) == 1:
        low = [k.replace("_", " ") for k in SCORES if (verdict.get("scores") or {}).get(k, 5) < PASS_MIN]
        lines.append(f"1. {verdict.get('summary', '')} Weakest: {', '.join(low) or 'overall story sense'}.")
    if verdict.get("summary") and len(lines) > 2:
        lines.append(f"Editor's summary: {verdict['summary']}")
    return "\n".join(lines)


def _total(verdict: dict) -> int:
    return sum(int(v) for v in (verdict.get("scores") or {}).values())


def write_checked(write: Callable[[str | None, Any], dict], ctx: dict, cfg: dict, llm_dir: Path, rounds: int = 2) -> dict:
    """`write(note, previous)` returns a script. Review it; while it doesn't pass and rounds are left, write again
    from the editor's note and the previous script. The best version (a passing one first, else the highest score
    sum, the earlier one on a tie) is returned with `script["editor"]`."""
    note: str | None = None
    previous: Any = None
    history: list[dict] = []
    best: tuple[dict, dict, bool] | None = None
    n = 0
    for n in range(1, rounds + 2):
        script = write(note, previous)
        verdict = review(script, ctx, cfg, llm_dir)
        ok = passed(verdict)
        history.append({"round": n, "scores": verdict["scores"], "passed": ok})
        if best is None or (ok, _total(verdict)) > (best[2], _total(best[1])):
            best = (script, verdict, ok)
        if ok:
            break
        note, previous = editor_note(verdict), script
    script, verdict, ok = best
    script["editor"] = {"passed": ok, "rounds": n, "verdict": verdict, "history": history}
    return script
