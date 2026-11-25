"""The genre reel finder's routes (under /api/reel-study/finder): shortlist, run, approve, reject, comments, frames.
They call the engine's service functions and pass its JSON through."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/finder")


class FinderIdsRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)
    undo: bool = False


def _call(fn: str, *args: Any) -> Any:
    from reelgen.studio import reel_study  # noqa: PLC0415 - avoids an import cycle
    g = reel_study.game()
    try:
        return getattr(g, fn)(*args)
    except g.ApiError as exc:
        raise HTTPException(exc.status, exc.message) from None


@router.get("/channels")
def channels() -> list:
    return _call("finder_channels")


@router.get("/{cid}")
def candidates(cid: str) -> dict:
    return _call("finder_candidates", cid)


@router.post("/{cid}/run", status_code=202)
def run(cid: str) -> dict:
    return _call("finder_run", cid)


@router.post("/{cid}/approve")
def approve(cid: str, req: FinderIdsRequest) -> dict:
    return _call("finder_approve", cid, req.ids)


@router.post("/{cid}/reject")
def reject(cid: str, req: FinderIdsRequest) -> dict:
    return _call("finder_reject", cid, req.ids, req.undo)


@router.post("/{cid}/comments/{cand}", status_code=202)
def fetch_comments(cid: str, cand: str) -> dict:
    return _call("finder_fetch_comments", cid, cand)


@router.get("/{cid}/comments/{cand}")
def comments(cid: str, cand: str) -> dict:
    return _call("finder_comments", cid, cand)


@router.get("/{cid}/frames/{cand}/{n}")
def frame(cid: str, cand: str, n: int) -> FileResponse:
    f = _call("finder_frame", cid, cand, n)
    if f is None:
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})
