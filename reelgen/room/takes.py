"""Writers' room stage 3: three takes on the story; the creator chooses (and may edit) one."""
from __future__ import annotations

import re

from reelgen import language
from reelgen.room import common

_S = {"type": "string"}
# who in the channel's audience wants this (docs/kallaway-methods.md phase 5, reelgen/loop.py): graded later against
# the posted numbers
PULL = {"type": "object", "properties": {"level": {"type": "string", "enum": ["everyone", "most", "niche"]}, "why": _S},
        "required": ["level", "why"], "additionalProperties": False}
NO_CAST = "Not made yet: the characters and places are made from the take the creator picks."
_FIELDS = ["title", "angle", "tone", "story", "point", "value", "send_to", "uses", "shape"]
SCHEMA = {
    "type": "object",
    "properties": {
        "takes": {"type": "array", "items": {
            "type": "object",
            "properties": {**{k: _S for k in _FIELDS}, "uses": {"type": "array", "items": _S}, "pull": PULL},
            "required": _FIELDS + ["pull"], "additionalProperties": False}},
        "recommended": {"type": "integer"},
        "why": _S,
    },
    "required": ["takes", "recommended", "why"],
    "additionalProperties": False,
}


T_SCHEMA = {**SCHEMA, "properties": {**SCHEMA["properties"], "takes": {"type": "array", "items": {
    "type": "object",
    "properties": {**SCHEMA["properties"]["takes"]["items"]["properties"], "template": _S, "map": _S},
    "required": _FIELDS + ["pull", "template", "map"], "additionalProperties": False}}}}


def validate_templates(model: dict):
    ids = list((model or {}).get("templates") or [])

    def v(data: dict) -> None:
        errs = []
        try:
            validate(data)
        except ValueError as exc:
            errs.append(str(exc))
        for i, t in enumerate(data.get("takes") or []):
            if i < len(ids) and t.get("template") != ids[i]:
                errs.append(f"take {i + 1}: template must be {ids[i]!r}, got {t.get('template')!r}")
            if not str(t.get("map", "")).strip():
                errs.append(f"take {i + 1}: map is empty")
        if errs:
            raise ValueError("\n".join(errs))
    return v


def pull_problems(pull) -> list[str]:
    """A pull, when given (takes written before it existed have none): a level and a reason."""
    if pull is None:
        return []
    if not isinstance(pull, dict) or pull.get("level") not in ("everyone", "most", "niche"):
        return ["pull.level must be everyone, most or niche"]
    return [] if str(pull.get("why") or "").strip() else ["pull.why is empty"]


def validate(data: dict) -> None:
    errs = []
    takes = data.get("takes") or []
    if len(takes) != 3:
        errs.append(f"give exactly 3 takes, got {len(takes)}")
    titles = [str(t.get("title", "")).strip().lower() for t in takes]
    if len(set(titles)) != len(titles):
        errs.append("the takes need different titles")
    for i, t in enumerate(takes, 1):
        for k in _FIELDS:
            if k == "uses":
                if not [u for u in t.get("uses") or [] if str(u).strip()]:
                    errs.append(f"take {i}: uses is empty")
            elif not str(t.get(k, "")).strip():
                errs.append(f"take {i}: {k} is empty")
        errs += [f"take {i}: {e}" for e in pull_problems(t.get("pull"))]
    r = data.get("recommended")
    if not isinstance(r, int) or isinstance(r, bool) or not 0 <= r <= 2:
        errs.append("recommended must be 0, 1 or 2")
    if not str(data.get("why", "")).strip():
        errs.append("why is empty")
    named = {int(n) for n in re.findall(r"\btake\s+([1-3])\b", str(data.get("why", "")), re.I)}
    if isinstance(r, int) and not isinstance(r, bool) and named and r + 1 not in named:
        # 2026-11-25: a why that praised "Take 2" came with recommended 2 (the third take), so the third was made
        errs.append(f"why names take {', '.join(map(str, sorted(named)))} but recommended is {r}, the take numbered "
                    f"{r + 1}: recommended counts from 0 (the first take is 0); name the take by its title in why")
    if errs:
        raise ValueError("\n".join(errs))


def run(story: str, cfg: dict, inp: dict, research: dict, model: dict, note: str | None = None,
        previous=None) -> dict:
    variables = {
        "source_kind": inp["source_kind"],
        "source": inp["source"][:12000],
        "telling": inp.get("telling") or "(none)",
        "audience": common.audience(cfg, inp),
        "kind": common.kind_text(inp["kind"]),
        "language": language.normalise(inp["kind"].get("language")),
        "length": common.length_text(cfg, inp.get("length_s")),
        "research": common.research_text(research),
        "model": common.model_text(model),
        "cast": inp.get("cast") or NO_CAST,
        "wave": common.wave_text(inp, True),
    }
    prompt, schema, check = "room_takes", SCHEMA, validate
    if common.template_mode(inp):
        from reelgen import templates
        variables.pop("model")
        ids = list(model["templates"])
        from reelgen.room import analyst_room

        def block(i: int, tid: str) -> str:
            a = analyst_room.analysis_text(tid, cfg)
            return (f"## Template {i} ({tid})\n" + templates.skeleton_text(templates.load(tid))
                    + (f"\n\n### How it works (four analysts)\n{a}" if a else ""))

        variables["templates"] = "\n\n".join(block(i, tid) for i, tid in enumerate(ids, 1))
        lr = analyst_room.learnings_text(inp, None, cfg)
        variables["learnings"] = analyst_room.LEARN_HEAD + lr if lr else ""
        prompt, schema, check = "room_t_takes", T_SCHEMA, validate_templates(model)
    m, effort = common.model_for(cfg, "write")
    ans = common.llm(cfg, story).ask(prompt, variables, schema=schema, model=m, effort=effort,
                                     max_tokens=12000, validate=check, retries=2, note=note, previous=previous)
    data = {**ans, "chosen": None, "edited": None}
    common.write(story, "takes.json", data)
    return data


def choose(story: str, index: int, edited: str | None = None) -> dict:
    data = common.read(story, "takes.json")
    if not data:
        raise ValueError("there are no takes yet")
    if not isinstance(index, int) or not 0 <= index < len(data["takes"]):
        raise ValueError(f"take {index} does not exist")
    data["chosen"] = index
    data["edited"] = (edited or "").strip() or None
    common.write(story, "takes.json", data)
    return data
