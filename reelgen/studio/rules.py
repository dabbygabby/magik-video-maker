"""The studio's Rules page (decision 0022): view and edit the rulebook's draft, publish versions, show a step's prompt.

Every rule a step follows lives in `reelgen.rulebook`; this module is the thin API around it. Edits go to the draft
(rules/rulebook/draft.json) and reach the steps only when a version is published. The reel study's published
playbook is shown read-only next to the rules it steers, until the study feeds the rulebook directly (stage 3).
"""
from __future__ import annotations

import copy
from typing import Any

from fastapi import APIRouter, HTTPException

from reelgen import playbook, rulebook
from reelgen.studio.schemas import PublishRulesRequest, Rule, RulePrompts, RulesView

router = APIRouter(prefix="/api/rules")


def _state(r: dict, base: dict | None, changed: set[str]) -> str:
    if r.get("status") == "retired":
        return "retired"
    if r["id"] not in changed:
        return ""
    old = {x["id"] for x in (base or {}).get("rules") or []}
    return "edited" if r["id"] in old else "new"


def _playbook() -> dict:
    pub = playbook.published()
    if not pub:
        return {"version": None, "items": []}
    hooks = {i["id"] for i in pub["items"] if i["kind"] == "proven" or i.get("aspect") in playbook.HOOK_ASPECTS
             or i["id"] in playbook.HOOK_NUMBERS}
    items = []
    for i in pub["items"]:
        steps = ["script"] + (["hooks"] if i["id"] in hooks else []) + \
            (["storyboard"] if playbook.for_storyboard(i) else []) + \
            (["animation"] if i["id"] in ("N07", "N08") else [])
        items.append({"id": i["id"], "kind": i["kind"], "text": i["text"], "target": i.get("target") or "",
                      "steps": steps})
    return {"version": pub["version"], "items": items}


def view() -> RulesView:
    book = rulebook.draft()
    base = rulebook.published()
    changed = set(rulebook.changed(book, base))
    rules = [dict(copy.deepcopy(r), steps=rulebook.steps_of(r, book), state=_state(r, base, changed))
             for r in book.get("rules") or []]
    sections = {k: {"prompt": s["prompt"], "step": s["step"], "title": s.get("title") or k}
                for k, s in (book.get("sections") or {}).items()}
    return RulesView(draft_version=book.get("version", 0), published_version=(base or {}).get("version"),
                     published_at=(base or {}).get("published_at", ""), changed=sorted(changed),
                     steps=list(rulebook.STEPS), sections=sections, rules=rules, versions=rulebook.versions(),
                     playbook=_playbook())


def _save(book: dict) -> RulesView:
    try:
        rulebook.save_draft(book)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return view()


def _rule_dict(rule: Rule) -> dict[str, Any]:
    return rule.model_dump()


def _index(book: dict, rule_id: str) -> int:
    for i, r in enumerate(book.get("rules") or []):
        if r["id"] == rule_id:
            return i
    raise HTTPException(404, f"No rule {rule_id}")


@router.get("", response_model=RulesView)
def get_rules() -> RulesView:
    return view()


@router.put("/{rule_id}", response_model=RulesView)
def save_rule(rule_id: str, rule: Rule) -> RulesView:
    if rule.id != rule_id:
        raise HTTPException(400, "A rule's id can't change")
    book = rulebook.draft()
    i = _index(book, rule_id)
    new = _rule_dict(rule)
    new["history"] = book["rules"][i].get("history") or []     # history is written by publishing, not by edits
    book["rules"][i] = new
    return _save(book)


@router.post("", response_model=RulesView)
def add_rule(rule: Rule) -> RulesView:
    book = rulebook.draft()
    if any(r["id"] == rule.id for r in book.get("rules") or []):
        raise HTTPException(409, f"A rule {rule.id} already exists")
    new = _rule_dict(rule)
    new["history"], new["status"] = [], "active"
    book.setdefault("rules", []).append(new)
    return _save(book)


@router.delete("/{rule_id}", response_model=RulesView)
def retire_rule(rule_id: str) -> RulesView:
    book = rulebook.draft()
    i = _index(book, rule_id)
    base = rulebook.published() or {}
    if any(r["id"] == rule_id for r in base.get("rules") or []):
        book["rules"][i]["status"] = "retired"
    else:
        del book["rules"][i]                                   # only ever in the draft: just remove it
    return _save(book)


@router.post("/{rule_id}/restore", response_model=RulesView)
def restore_rule(rule_id: str) -> RulesView:
    book = rulebook.draft()
    book["rules"][_index(book, rule_id)]["status"] = "active"
    return _save(book)


@router.post("/discard", response_model=RulesView)
def discard() -> RulesView:
    base = rulebook.published()
    if base is None:
        raise HTTPException(400, "Nothing is published yet")
    book = copy.deepcopy(base)
    book.pop("published_at", None)
    book["note"] = ""
    return _save(book)


@router.post("/publish", response_model=RulesView)
def publish(req: PublishRulesRequest) -> RulesView:
    try:
        rulebook.publish(req.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return view()


@router.get("/prompt/{step}", response_model=RulePrompts)
def step_prompt(step: str) -> RulePrompts:
    if step not in rulebook.STEPS:
        raise HTTPException(404, f"No step {step}")
    book = rulebook.draft()
    return RulePrompts(step=step, prompts=[{"name": n, "text": t} for n, t in rulebook.step_prompts(step, book)])
