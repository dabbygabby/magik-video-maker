"""The studio's Rules page (decision 0022): view and edit the rulebook's draft, publish versions, show a step's prompt.

Every rule a step follows lives in `reelgen.rulebook`; this module is the thin API around it. Edits go to the draft
(rules/rulebook/draft.json) and reach the steps only when a version is published. The reel study feeds
the rulebook through proposals (`reelgen.studio.proposals`, stage 3), approved here into the draft.
"""
from __future__ import annotations

import copy
from typing import Any

from fastapi import APIRouter, HTTPException

from reelgen import rulebook
from reelgen.studio import proposals
from reelgen.studio.schemas import (ApproveProposalRequest, PublishRulesRequest, Rule, RulePrompts, RulesView,
                                    StartRuleTrialRequest, Task)

router = APIRouter(prefix="/api/rules")


def _state(r: dict, base: dict | None, changed: set[str]) -> str:
    if r.get("status") == "retired":
        return "retired"
    if r["id"] not in changed:
        return ""
    old = {x["id"] for x in (base or {}).get("rules") or []}
    return "edited" if r["id"] in old else "new"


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
                     kind_values={d: list(v) for d, v in rulebook.vocab().items()},
                     open_proposals=proposals.open_count())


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
    proposals.maybe_refresh()          # a new research pass in the reel study starts the proposals by itself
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
def step_prompt(step: str, format: str | None = None, production: str | None = None,  # noqa: A002 - query name
                language: str | None = None) -> RulePrompts:
    """The step's prompts as the draft makes them, for one kind of reel when any part of a kind is given."""
    if step not in rulebook.STEPS:
        raise HTTPException(404, f"No step {step}")
    kind = None
    if format or production or language:
        kind = {"format": format, "production": production, "language": language}
        for dim, value in kind.items():
            if value is not None and value not in rulebook.vocab()[dim]:
                raise HTTPException(400, f"Unknown {dim} {value!r}")
    book = rulebook.draft()
    return RulePrompts(step=step, prompts=[{"name": n, "text": t}
                                           for n, t in rulebook.step_prompts(step, book, kind)])


# ------------------------------------------------------------------------------------------ the reel study's proposals

def _decided(fn, *args) -> dict:
    try:
        fn(*args)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return proposals.view()


@router.get("/proposals")
def get_proposals() -> dict:
    proposals.maybe_refresh()
    return proposals.view()


@router.post("/proposals/refresh")
def refresh_proposals() -> dict:
    proposals.start_refresh()
    return proposals.view()


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str, req: ApproveProposalRequest | None = None) -> dict:
    return _decided(proposals.approve, proposal_id, req.model_dump() if req else None)


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str) -> dict:
    return _decided(proposals.reject, proposal_id)


@router.post("/proposals/{proposal_id}/reopen")
def reopen_proposal(proposal_id: str) -> dict:
    return _decided(proposals.reopen, proposal_id)


@router.post("/trials", response_model=Task)
def start_trial(req: StartRuleTrialRequest) -> Task:
    try:
        return proposals.start_trial(req.story_id, req.proposals)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/trials/{trial_id}")
def get_trial(trial_id: str) -> dict:
    return proposals.trial(trial_id)
