"""Templates' routes: winning reels whose skeleton stories follow (docs/templates.md)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from reelgen.studio import tasks

router = APIRouter(prefix="/api/templates")


class TemplatePatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    channels: list[str] | None = None
    notes: str | None = None


class AddTemplates(BaseModel):
    links: list[str] = Field(min_length=1, max_length=10)
    channels: list[str] = Field(min_length=1)


def _mod():
    from reelgen import templates
    return templates


def _load(tid: str) -> dict[str, Any]:
    try:
        return _mod().load(tid)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, f"There is no template {tid!r}") from None


def _with_loop(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each template with its loop state (reelgen/loop.py): its uses take by take, whether it rests, and for our own
    winners whether the remake is due. Never fails the page: on an error the state is left out."""
    from reelgen import loop
    from reelgen.config import load_config
    try:
        st = loop.states(rows, load_config())
    except Exception:  # noqa: BLE001
        return rows
    return [{**t, "loop": st.get(t["id"])} for t in rows]


@router.get("")
def templates_list(channel: str | None = None, genre: str | None = None) -> list[dict[str, Any]]:
    return _with_loop(_mod().list_templates(channel=channel, genre=genre))


@router.post("")
def templates_add(req: AddTemplates):
    links = [x.strip() for x in req.links if x.strip()]
    if not links:
        raise HTTPException(400, "Give at least one link")
    return tasks.create("templates_add", f"Templates · {len(links)} reels",
                        {"links": links, "channels": req.channels})


@router.get("/{tid}")
def templates_get(tid: str) -> dict[str, Any]:
    return _with_loop([_load(tid)])[0]


@router.patch("/{tid}")
def templates_patch(tid: str, req: TemplatePatch) -> dict[str, Any]:
    _load(tid)
    return _mod().update(tid, req.model_dump(exclude_none=True))


@router.delete("/{tid}")
def templates_delete(tid: str) -> dict[str, bool]:
    _load(tid)
    _mod().delete(tid)
    return {"ok": True}


@router.post("/{tid}/reread")
def templates_reread(tid: str):
    t = _load(tid)
    return tasks.create("template_reread", f"Template · {t.get('name') or tid}", {"id": tid})
