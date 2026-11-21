"""The optional retention check, right after Hooks and CTA (before anything is drawn or voiced): the script's parts checked against the creator's retention rules
(`rules/retention.json`, data that is read fresh on every run, see `reelgen/retention.py`) on estimated line times,
plus Claude's reading of what the lines do and its line rewrites.

Deterministic rules run on times estimated from the script; Claude labels what timing can't tell (the labels the rules
file defines) and proposes single-line fixes. Output: `work/<story>/retention.json`. Applying fixes only edits the
script lines (the voice comes after this step) and checks again.
"""
from __future__ import annotations

from typing import Any, Callable

from reelgen import language as lang, retention, rule_checks, rulebook, story_length
from reelgen.llm import LLM
from reelgen.studio import stories, story_views
from reelgen.studio.schemas import (
    CheckLine,
    LineEdit,
    RetentionCheck,
    RetentionFix,
    RetentionPart,
    StoryRetention,
)

Step = Callable[[str], None]

FILE = "retention.json"


def _script(story_id: str) -> dict[str, Any]:
    script = stories.read_json(stories.story_dir(story_id) / "script.json")
    if not isinstance(script, dict) or not script.get("parts"):
        raise ValueError("Write the script first")
    return script


def _checks(raw: list[dict]) -> list[RetentionCheck]:
    return [RetentionCheck(**{**c, "line": CheckLine(**c["line"]) if c.get("line") else None}) for c in raw]


def _parts_text(story_parts: list[tuple[dict, list[dict], float]]) -> str:
    blocks = []
    for part, lines, dur in story_parts:
        words = sum(len(ln["hinglish"].split()) for ln in lines)
        rows = [f"{ln['key']} · {ln['beat'] or '-'} · {ln['speaker']} · {ln['start']:.1f}–{ln['end']:.1f} s · "
                f"{ln['hinglish']}" for ln in lines]
        blocks.append(f"Part {part['part']} · ≈{dur:.1f} s · {(words / dur if dur else 0):.2f} words/s\n" + "\n".join(rows))
    return "\n\n".join(blocks)


def _failures_text(rules: dict, story_parts: list[tuple[dict, list[dict], float]]) -> str:
    out = []
    for part, lines, dur in story_parts:
        for c in retention.check_part(rules, lines, dur):
            if c["status"] != "pass":
                out.append(f"Part {part['part']} {c['id']} {c['title']}: {c['detail']}")
    return "\n".join(out) or "none"


def _validator(rules: dict, parts: list[dict], keys: dict[int, set[str]]) -> Callable[[Any], None]:
    wanted = [p["part"] for p in parts]
    ids = retention.fixable_ids(rules)
    line_labels = [n for n, d in rules["labels"].items() if d.get("line")]

    def validate(data: Any) -> None:
        got = [p.get("part") for p in data.get("parts", [])]
        if sorted(got) != sorted(wanted):
            raise ValueError(f"Return every part exactly once: {wanted}, got {got}")
        for p in data["parts"]:
            n = p["part"]
            for name in line_labels:
                if p.get(name) and p[name] not in keys[n]:
                    raise ValueError(f"part {n}: {name} {p[name]!r} is not a line key of that part")
            for f in p.get("fixes") or []:
                if f.get("key") not in keys[n]:
                    raise ValueError(f"part {n}: unknown line key {f.get('key')!r}")
                if f.get("check") not in ids:
                    raise ValueError(f"part {n}: unknown check {f.get('check')!r}")
    return validate


def _parse_key(key: str) -> tuple[int, str, int]:
    head, scene, line = key.split(":")
    return int(head[1:]), scene, int(line)


def _timing_note(cfg: dict) -> str:
    return f"line times are estimated from the script at {cfg.get('voice_wps', 2.65)} words/s plus pauses"


def _check_story(raw: dict[str, Any], cfg: dict, note: str | None, step: Step) -> None:
    story_id = raw["id"]
    script = _script(story_id)
    rules = story_length.scale_retention(retention.load_rules(kind=cfg.get("reel_kind")), cfg)
    step("Checking the script")
    story_parts = []
    for part in script["parts"]:
        lines, dur = retention.estimate_timing(part, cfg)
        story_parts.append((part, lines, dur))
    keys = {part["part"]: {ln["key"] for ln in lines} for part, lines, _ in story_parts}
    llm = LLM(cfg, stories.story_dir(story_id) / "llm")
    data = llm.ask("studio_retention",
                   {**retention.prompt_variables(rules, _parts_text(story_parts), _failures_text(rules, story_parts),
                                                 _timing_note(cfg)), **lang.prompt_vars(raw.get("language"))},
                   schema=retention.labels_schema(rules), model=cfg["model_default"], effort="medium",
                   max_tokens=16000, validate=_validator(rules, script["parts"], keys), retries=2, note=note)
    answers = {p["part"]: p for p in data["parts"]}
    out = []
    for part, lines, dur in story_parts:
        n = part["part"]
        answer = answers[n]
        labels = {name: answer.get(name, "") for name in rules["labels"]}
        checks = retention.check_part(rules, lines, dur, labels) + rule_checks.script_checks(lines, dur, cfg.get("reel_kind"))
        current = {ln["key"]: ln["hinglish"] for ln in lines}
        fixes = []
        for k, f in enumerate(answer.get("fixes") or [], 1):
            if f["hinglish"].strip() == current[f["key"]].strip():
                continue
            pn, scene, idx = _parse_key(f["key"])
            fixes.append(RetentionFix(id=f"p{n}-{k}", check=f["check"], part=pn, scene=scene, line=idx,
                                      before=current[f["key"]], hinglish=f["hinglish"].strip(),
                                      devanagari=f["devanagari"].strip(), why=f["why"]))
        out.append(RetentionPart(part=n, title=part.get("title") or f"Part {n}", duration=round(dur, 2),
                                 checks=_checks(checks), fixes=fixes))
    stories.write_json(stories.story_dir(story_id) / FILE, {
        "checked_at": stories.now(), "rules_version": rules["version"], "rules_updated": rules.get("updated", ""),
        "rules_source": rules.get("source", ""), "estimated": True, "parts": [p.model_dump() for p in out],
        "rulebook_version": rulebook.version(),
        "reel_kind": cfg.get("reel_kind")})


def run_retention(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    story_id = raw["id"]
    _script(story_id)
    if item and item.get("kind") == "fixes":
        saved = stories.read_json(stories.story_dir(story_id) / FILE)
        if not isinstance(saved, dict):
            raise ValueError("Run the retention check first")
        stored = {f["id"]: f for p in saved.get("parts") or [] for f in p.get("fixes") or []}
        ids = list(item.get("ids") or [])
        for fid in ids:
            if fid not in stored:
                raise KeyError(f"fix {fid}")
        step(f"Applying {len(ids)} fixes")
        for fid in ids:
            f = stored[fid]
            story_views.edit_line(story_id, LineEdit(part=f["part"], scene=f["scene"], line=f["line"],
                                                     hinglish=f["hinglish"], devanagari=f["devanagari"]))
        note = None
    _check_story(raw, cfg, note, step)


def retention_view(story_id: str) -> StoryRetention:
    saved = stories.read_json(stories.story_dir(story_id) / FILE)
    if isinstance(saved, dict) and saved.get("parts") is not None:
        return StoryRetention(checked=True, checked_at=saved.get("checked_at"), estimated=saved.get("estimated", True),
                              rules_version=saved.get("rules_version", 0), rules_updated=saved.get("rules_updated", ""),
                              rules_source=saved.get("rules_source", ""),
                              parts=[RetentionPart(**p) for p in saved["parts"]])
    from reelgen import config as _config
    cfg = stories.story_cfg(_config.load_config(), stories.load_raw(story_id))
    rules = story_length.scale_retention(retention.load_rules(kind=cfg["reel_kind"]), cfg)
    script = stories.read_json(stories.story_dir(story_id) / "script.json")
    parts = []
    for part in (script or {}).get("parts") or []:
        _, dur = retention.estimate_timing(part, cfg)
        parts.append(RetentionPart(part=part["part"], title=part.get("title") or f"Part {part['part']}",
                                   duration=round(dur, 2)))
    return StoryRetention(parts=parts, rules_version=rules["version"], rules_updated=rules.get("updated", ""),
                          rules_source=rules.get("source", ""))
