"""The reel study (examples/reel-study) inside the studio: adding and playing reels, the rulebook, the playbook, research
passes and the script writer (decision 0021).

The engine stays in its own folder; these routes call its `service` module (the same functions its old page used), so
the JSON is the engine's own, documented in examples/reel-study/game/web/api.md. Long work (fetching, playing a reel,
research, anatomy, advice, writing a script) runs in the engine's own background processes, so restarting the studio
never stops a game.
"""
from __future__ import annotations

import sys
from functools import cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from reelgen.config import ROOT
from reelgen.studio.schemas import StudyJobDetailsRequest, StudyLinksRequest, StudyScriptRequest

GAME = ROOT / "examples" / "reel-study" / "game"
PREFIX = "/api/reel-study"
SHOTS = "/shots/"

router = APIRouter(prefix=PREFIX)


@cache
def game():
    """The engine's service module. Its folder goes at the end of the path, so it never shadows anything."""
    if str(GAME) not in sys.path:
        sys.path.append(str(GAME))
    import service  # noqa: PLC0415
    return service


def _call(fn: str, *args: Any) -> Any:
    g = game()
    try:
        return getattr(g, fn)(*args)
    except g.ApiError as exc:
        raise HTTPException(exc.status, exc.message) from None


def _studio_shots(detail: dict) -> dict:
    """Screenshot links in a reel's rounds point at the old page's /shots/; serve them from here instead."""
    for rnd in detail.get("rounds") or []:
        for shot in rnd.get("shots") or []:
            url = shot.get("url") or ""
            if url.startswith(SHOTS):
                shot["url"] = f"{PREFIX}{url}"
    return detail


# ------------------------------------------------------------------------------------------ reels, rulebook, playbook

@router.get("/overview")
def overview() -> dict:
    return _call("overview")


@router.get("/entries")
def entries() -> list:
    return _call("entries")


@router.get("/entries/{entry_id}")
def entry(entry_id: str) -> dict:
    return _call("entry", entry_id)


@router.get("/reels/{reel_id}")
def reel(reel_id: str) -> dict:
    return _studio_shots(_call("reel", reel_id))


@router.get("/reels/{reel_id}/{kind}")
def reel_file(reel_id: str, kind: str) -> dict:
    if kind not in ("anatomy", "advice"):
        raise HTTPException(404, "not found")
    return _call("reel_file", reel_id, kind)


@router.get("/performance")
def performance(metric: str = "share_rate") -> dict:
    return _call("performance", metric)


@router.get("/playbook")
def playbook(format: str | None = None) -> dict:  # noqa: A002 - the engine's own query name
    return _call("playbook", format or None)


@router.get("/wanted")
def wanted() -> list:
    return _call("wanted")


@router.post("/sync")
def sync() -> dict:
    try:
        out = game().sync()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"could not rebuild the reel study's data: {exc}") from None
    return {"ok": True, "built_at": out["built_at"]}


def _task_route(kind: str) -> None:
    """POST /research, /anatomy, /advice: start a research pass, the missing anatomies or the advice check."""
    @router.post(f"/{kind}", status_code=202, name=f"reel_study_{kind}")
    def start() -> dict:
        return _call("start_task", kind)


for _kind in ("research", "anatomy", "advice"):
    _task_route(_kind)


# ------------------------------------------------------------------------------------------ adding and playing reels

@router.get("/jobs")
def jobs() -> list:
    return _call("jobs")


@router.get("/jobs/{job_id}")
def job(job_id: str) -> dict:
    return _call("job", job_id)


@router.post("/jobs/{job_id}/details")
def job_details(job_id: str, req: StudyJobDetailsRequest) -> dict:
    return _call("job_details", job_id, req.model_dump(exclude_unset=True))


@router.post("/jobs/{job_id}/{action}")
def job_action(job_id: str, action: str) -> dict:
    if action not in ("start", "cancel", "discard", "refresh"):
        raise HTTPException(404, "not found")
    return _call("job_action", job_id, action)


@router.post("/links")
def add_links(req: StudyLinksRequest) -> dict:
    return _call("add_links", req.links)


@router.get("/queue")
def queue() -> dict:
    return _call("queue_info")


@router.post("/upload")
async def upload(request: Request) -> dict:
    """The raw video as the body; its name and details in the query string (as the engine's own page sent it)."""
    g = game()
    q = dict(request.query_params)
    name = q.pop("filename", "")
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        size = 0
    try:
        name, ext, meta = g.check_upload(name, size, q)
    except g.ApiError as exc:
        raise HTTPException(exc.status, exc.message) from None
    part: Path = g.upload_part()
    got = 0
    try:
        with part.open("wb") as fh:
            async for chunk in request.stream():
                got += len(chunk)
                if got > size:
                    break
                fh.write(chunk)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise HTTPException(500, f"could not save the video: {exc}") from None
    if got != size:
        part.unlink(missing_ok=True)
        raise HTTPException(400, "the upload was cut short")
    try:
        return await run_in_threadpool(g.finish_upload, part, name, ext, meta)
    except g.ApiError as exc:
        raise HTTPException(exc.status, exc.message) from None


@router.get("/videos/{job_id}")
def video(job_id: str) -> FileResponse:
    g = game()
    f = g.video_file(job_id)
    if f is None:
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type=g.VIDEO_TYPES.get(f.suffix.lower(), "application/octet-stream"),
                        headers={"Cache-Control": "no-store"})


@router.get("/shots/{reel_id}/{rnd}/{name}")
def shot(reel_id: str, rnd: str, name: str) -> FileResponse:
    f = game().shot_file(reel_id, rnd, name)
    if f is None:
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


# ------------------------------------------------------------------------------------------ writing scripts

@router.get("/scripts")
def scripts() -> list:
    return _call("scripts")


@router.get("/scripts/{script_id}")
def script(script_id: str) -> dict:
    return _call("script", script_id)


@router.post("/scripts")
def new_script(req: StudyScriptRequest) -> dict:
    return _call("new_script", req.model_dump(exclude_unset=True))


@router.post("/scripts/{script_id}/versions")
def new_version(script_id: str, req: StudyScriptRequest | None = None) -> dict:
    return _call("new_version", script_id, req.model_dump(exclude_unset=True) if req else None)
