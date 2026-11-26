"""The weekly plan's routes (under /api/channels/{cid}): plans, ideas, viewers' stories."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from reelgen import weekly_plan
from reelgen.studio import tasks

router = APIRouter(prefix="/api/channels/{cid}")


class IdeaEdits(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    brief: str | None = None
    format: str | None = None
    mechanic: str | None = None


class ViewerStory(BaseModel):
    text: str


class NewPlan(BaseModel):
    week: str | None = None


def _channel(cid: str) -> dict[str, Any]:
    from reelgen import channels
    try:
        return channels.get_channel(cid)
    except KeyError:
        raise HTTPException(404, f"There is no channel {cid!r}") from None


def _plan(cid: str, week: str) -> dict[str, Any]:
    _channel(cid)
    try:
        return weekly_plan.get_plan(cid, week)
    except KeyError:
        raise HTTPException(404, f"There is no plan for the week of {week}") from None


def _with_mix(cid: str, plan: dict[str, Any]) -> dict[str, Any]:
    genre = _channel(cid)["genre"]
    slots = weekly_plan.slots_for(genre)
    counts = {s["key"]: 0 for s in slots}
    for i in plan["ideas"]:
        k = weekly_plan.slot_of(genre, i["format"], i["mechanic"])
        if k and i["status"] != "rejected":
            counts[k] += 1
    return {**plan, "mix": [{"key": s["key"], "label": s["label"], "count": counts[s["key"]]} for s in slots]}


@router.get("/plans")
def plans_list(cid: str) -> dict[str, Any]:
    _channel(cid)
    return {"this_week": weekly_plan.week_start(), "plans": [_with_mix(cid, p) for p in weekly_plan.list_plans(cid)]}


@router.get("/plans/{week}")
def plans_get(cid: str, week: str) -> dict[str, Any]:
    return _with_mix(cid, _plan(cid, week))


@router.post("/plans")
def plans_make(cid: str, req: NewPlan | None = None):
    ch = _channel(cid)
    week = (req.week if req else None) or weekly_plan.week_start()
    return tasks.create("weekly_plan", f"Weekly plan · {ch['name']}", {"channel": cid, "week": week})


@router.post("/plans/{week}/ideas/{n}/approve")
def idea_approve(cid: str, week: str, n: int, edits: IdeaEdits | None = None) -> dict[str, str]:
    _plan(cid, week)
    try:
        return {"story_id": weekly_plan.approve(cid, week, n, edits.model_dump(exclude_none=True) if edits else None)}
    except KeyError:
        raise HTTPException(404, f"There is no idea {n}") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/plans/{week}/ideas/{n}/reject")
def idea_reject(cid: str, week: str, n: int) -> dict[str, Any]:
    _plan(cid, week)
    try:
        return weekly_plan.reject(cid, week, n)
    except KeyError:
        raise HTTPException(404, f"There is no idea {n}") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/plans/{week}/ideas/{n}/replace")
def idea_replace(cid: str, week: str, n: int):
    plan = _plan(cid, week)
    if not any(i["n"] == n for i in plan["ideas"]):
        raise HTTPException(404, f"There is no idea {n}")
    return tasks.create("weekly_plan_replace", f"Weekly plan · {_channel(cid)['name']} · idea {n}",
                        {"channel": cid, "week": week, "n": n})


@router.get("/viewer-stories")
def viewer_list(cid: str) -> list[dict[str, Any]]:
    _channel(cid)
    return weekly_plan.list_viewer_stories(cid)


@router.post("/viewer-stories")
def viewer_add(cid: str, req: ViewerStory) -> dict[str, Any]:
    _channel(cid)
    try:
        return weekly_plan.add_viewer_story(cid, req.text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
