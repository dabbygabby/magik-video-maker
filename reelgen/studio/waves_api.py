"""The Waves page's routes: a topic and proof reels become angles, each a story whose script is approved here."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from reelgen import waves
from reelgen.studio import stories, tasks

router = APIRouter(prefix="/api/waves")


class NewWave(BaseModel):
    channel: str
    topic: str
    proofs: list[str]


def _load(wid: str) -> dict[str, Any]:
    try:
        return waves.load(wid)
    except KeyError:
        raise HTTPException(404, f"There is no wave {wid!r}") from None


@router.get("")
def wave_list(channel: str | None = None) -> list[dict[str, Any]]:
    return [waves.summary(w) for w in waves.list_waves(channel)]


@router.get("/{wid}")
def wave_get(wid: str) -> dict[str, Any]:
    return waves.detail(_load(wid))


@router.post("")
def wave_new(body: NewWave) -> dict[str, Any]:
    try:
        wave = waves.create_stub(body.channel, body.topic, body.proofs)
    except KeyError:
        raise HTTPException(404, f"There is no channel {body.channel!r}") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    task = tasks.create("wave_new", f"Wave · {wave['topic']}", {"wave": wave["id"]})
    return {"wave": waves.detail(wave), "task": task}


def _decide(wid: str, n: int, decision: str) -> dict[str, Any]:
    _load(wid)
    try:
        return waves.detail(waves.decide(wid, n, decision))
    except KeyError:
        raise HTTPException(404, f"Wave {wid!r} has no angle {n}") from None
    except (ValueError, stories.Conflict) as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/{wid}/angles/{n}/approve")
def angle_approve(wid: str, n: int) -> dict[str, Any]:
    return _decide(wid, n, "approve")


@router.post("/{wid}/angles/{n}/reject")
def angle_reject(wid: str, n: int) -> dict[str, Any]:
    return _decide(wid, n, "reject")
