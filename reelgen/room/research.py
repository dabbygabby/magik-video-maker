"""Writers' room stage 1: research the subject on the web (facts with sources, real situations, the audience's words)."""
from __future__ import annotations

from reelgen.room import common

_S = {"type": "string"}


def _list(**props):
    return {"type": "array", "items": {"type": "object", "properties": {k: _S for k in props},
                                       "required": list(props), "additionalProperties": False}}


SCHEMA = {
    "type": "object",
    "properties": {
        "topic": _S,
        "facts": _list(fact=0, source=0, use=0),
        "situations": _list(situation=0, source=0),
        "terms": _list(term=0, meaning=0),
        "risks": _list(risk=0, source=0),
        "searched": {"type": "array", "items": _S},
    },
    "required": ["topic", "facts", "situations", "terms", "risks", "searched"],
    "additionalProperties": False,
}


def validate(data: dict) -> None:
    errs = []
    facts = data.get("facts") or []
    if len(facts) < 3:
        errs.append(f"give at least 3 facts, got {len(facts)}")
    for i, f in enumerate(facts, 1):
        if not str(f.get("fact", "")).strip():
            errs.append(f"fact {i} is empty")
        if not str(f.get("source", "")).strip().startswith(("http://", "https://")):
            errs.append(f"fact {i} needs a source that is a web address (http:// or https://)")
    for i, s in enumerate(data.get("situations") or [], 1):
        if not str(s.get("situation", "")).strip():
            errs.append(f"situation {i} is empty")
    for i, t in enumerate(data.get("terms") or [], 1):
        if not str(t.get("term", "")).strip() or not str(t.get("meaning", "")).strip():
            errs.append(f"term {i} is empty")
    if errs:
        raise ValueError("\n".join(errs))


def run(story: str, cfg: dict, inp: dict) -> dict:
    model, effort = common.model_for(cfg, "research")
    variables = {
        "source_kind": inp["source_kind"],
        "source": inp["source"][:12000],
        "telling": inp.get("telling") or "(none)",
        "audience": common.audience(cfg, inp),
        "kind": common.kind_text(inp["kind"]),
    }
    data = common.llm(cfg, story).ask("room_research", variables, schema=SCHEMA, model=model, effort=effort,
                                      max_tokens=12000, validate=validate, retries=2, web=True)
    common.write(story, "research.json", data)
    return data
