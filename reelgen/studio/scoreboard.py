"""The scoreboard's routes (under /api/scoreboard): channels, recordings, posts, the board, YouTube import."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from reelgen.scoreboard import jobs, store
from reelgen.studio.schemas import Task

router = APIRouter(prefix="/api/scoreboard", tags=["scoreboard"])


class GlobalSettingsPatch(BaseModel):
    watch_folder: str | None = None
    pattern: str | None = None


class ReadRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=50)
    channel: str | None = None


class IgnoreRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=50)
    undo: bool = False


class SettingsPatch(BaseModel):
    instagram: dict | None = None
    youtube: dict | None = None
    test: dict | None = None
    bar: dict | None = None


class BarRequest(BaseModel):
    test_started: str | None = None


class PostInput(BaseModel):
    title: str | None = None
    story: str | None = None
    job: str | None = None
    format: str | None = None
    mechanic: str | None = None
    before_test: bool | None = None
    posted_at: str | None = None
    instagram: dict | None = None
    youtube: dict | None = None
    notes: str | None = None


class AssignRequest(BaseModel):
    post: str | None = None


class PostedRequest(BaseModel):
    """A story's reel marked posted (Phase 5 of docs/kallaway-methods.md)."""
    channel: str | None = None
    post: str | None = None
    instagram_url: str | None = None
    youtube: str | None = None
    posted_at: str | None = None


def _post_body(body: PostInput) -> dict[str, Any]:
    return body.model_dump(exclude_unset=True)


def _channel_row(c: dict[str, Any]) -> dict[str, Any]:
    """The ScoreChannel shape, built from the files without computing the board."""
    cid = c["id"]
    st = store.settings(cid)
    ig = [r.get("recorded_at") for r in store.ig_reads(cid) if r.get("recorded_at")]
    yt = [r.get("read_at") for r in store.yt_reads(cid) if r.get("read_at")]
    return {"id": cid, "name": c["name"], "genre": c.get("genre"), "instagram": st["instagram"]["handle"],
            "youtube_channel_id": st["youtube"]["channel_id"], "youtube_browser": st["youtube"]["browser"],
            "posts": len(store.posts(cid)), "last_ig_read": max(ig, default=None), "last_yt_read": max(yt, default=None)}


# ---- static routes first: they must come before /{cid}

@router.get("/channels")
def channels() -> list[dict]:
    return [_channel_row(c) for c in store.channels()]


@router.get("/settings")
def get_settings() -> dict:
    return store.global_settings()


@router.put("/settings")
def put_settings(body: GlobalSettingsPatch) -> dict:
    patch = body.model_dump(exclude_none=True)
    if "watch_folder" in patch and not patch["watch_folder"].strip():
        raise ValueError("The recordings folder can't be empty")
    if "pattern" in patch and not patch["pattern"].strip():
        raise ValueError("The file pattern can't be empty")
    return store.save_global_settings(patch)


@router.get("/recordings")
def recordings() -> dict:
    return jobs.scan()


@router.post("/recordings/read")
def read_recordings(body: ReadRequest) -> list[Task]:
    if body.channel:
        store.channel(body.channel)
    paths = [jobs.allowed_path(p) for p in body.paths]   # all checked before any starts
    return [jobs.start_read(p, body.channel) for p in paths]


@router.post("/recordings/ignore")
def ignore_recordings(body: IgnoreRequest) -> dict:
    jobs.ignore(body.paths, body.undo)
    return {"ok": True}


def _safe_name(name: str) -> str:
    base = Path((name or "").replace("\\", "/")).name.strip()
    if not base or base.startswith(".") or Path(base).suffix.lower() not in jobs.RECORDING_EXTS:
        raise HTTPException(400, "A recording is an .mp4 or .mov file")
    return base


@router.post("/recordings/upload")
async def upload(request: Request, filename: str = "", channel: str | None = None) -> Task:
    """The raw video as the body; its name in the query string."""
    name = _safe_name(filename)
    if channel:
        store.channel(channel)
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        size = 0
    if size <= 0:
        raise HTTPException(400, "The upload has no size")
    if size > jobs.MAX_UPLOAD:
        raise HTTPException(400, f"A recording can be at most {jobs.MAX_UPLOAD // (1024 * 1024)} MB")
    folder = jobs.uploads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / name
    if dest.is_file() and dest.stat().st_size == size:   # the same recording again
        return jobs.start_read(dest, channel)
    part = folder / f"{name}.part"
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
        raise HTTPException(500, f"Could not save the recording: {exc}") from None
    if got != size:
        part.unlink(missing_ok=True)
        raise HTTPException(400, "The upload was cut short")
    part.replace(dest)
    return await run_in_threadpool(jobs.start_read, dest, channel)


@router.get("/youtube/import")
def youtube_import_page() -> HTMLResponse:
    from reelgen.scoreboard import youtube
    return HTMLResponse(youtube.IMPORT_HTML)


@router.get("/youtube/snippet")
def youtube_snippet(origin: str) -> dict:
    from reelgen.scoreboard import youtube
    return {"js": youtube.snippet(origin), "bookmarklet": youtube.bookmarklet(origin),
            "version": youtube.SNIPPET_VERSION}


@router.post("/youtube/import")
def youtube_import(body: dict) -> dict:
    from reelgen.scoreboard import youtube
    return youtube.record_import(body)


# ---- a story's posts (the story page's "Mark posted")


def _story_view(sid: str) -> dict:
    st = store.story(sid)
    if st is None:
        raise HTTPException(404, f"No story {sid}")
    linked = store.story_posts(sid)
    cid = st.get("channel") or (linked[0]["channel"] if linked else None)
    return {"story": {k: st.get(k) for k in ("id", "title", "channel", "archived", "template")},
            "posts": linked,
            "candidates": store.link_candidates(sid, cid) if cid else [],
            "channels": [{"id": c["id"], "name": c["name"]} for c in store.channels()]}


@router.get("/story/{sid}")
def story_posts(sid: str) -> dict:
    return _story_view(sid)


@router.post("/story/{sid}/posted")
def mark_posted(sid: str, body: PostedRequest) -> dict:
    if store.story(sid) is None:
        raise HTTPException(404, f"No story {sid}")
    store.mark_posted(sid, **body.model_dump())
    return _story_view(sid)


# ---- one channel

@router.get("/{cid}")
def board(cid: str) -> dict:
    store.channel(cid)
    from reelgen.scoreboard import board as board_mod
    return board_mod.board(cid)


@router.put("/{cid}/settings")
def put_channel_settings(cid: str, body: SettingsPatch) -> dict:
    store.channel(cid)
    return store.save_settings(cid, body.model_dump(exclude_none=True))


@router.post("/{cid}/bar")
def set_bar(cid: str, body: BarRequest) -> dict:
    store.channel(cid)
    from reelgen.scoreboard import board as board_mod
    return board_mod.set_bar(cid, body.test_started)


@router.post("/{cid}/posts")
def create_post(cid: str, body: PostInput) -> dict:
    store.channel(cid)
    data = _post_body(body)
    if not (data.get("title") or "").strip():
        raise HTTPException(400, "A post needs a title")
    return store.create_post(cid, data)


@router.put("/{cid}/posts/{pid}")
def update_post(cid: str, pid: str, body: PostInput) -> dict:
    store.channel(cid)
    return store.update_post(cid, pid, _post_body(body))


@router.delete("/{cid}/posts/{pid}")
def delete_post(cid: str, pid: str) -> dict:
    store.channel(cid)
    store.delete_post(cid, pid)
    return {"ok": True}


@router.post("/{cid}/posts/{pid}/template")
def post_template(cid: str, pid: str) -> Task:
    """Read one of our posts that broke out into an own template (reelgen/loop.py): the analysts run, the lessons
    pool, and the weekly plan and waves propose its remake once it is due."""
    store.channel(cid)
    from reelgen import loop
    from reelgen.studio import tasks
    post = store.get_post(cid, pid)
    if not loop.post_link(post):
        raise HTTPException(400, "This post has no Instagram or YouTube link to read the reel from")
    return tasks.create("scoreboard_template", f"Template · {post.get('title') or pid}", {"channel": cid, "post": pid})


@router.get("/{cid}/instagram/{rid}")
def instagram_read(cid: str, rid: str) -> dict:
    store.channel(cid)
    return store.ig_read(cid, rid)


@router.get("/{cid}/instagram/{rid}/files/{path:path}")
def instagram_file(cid: str, rid: str, path: str) -> FileResponse:
    store.channel(cid)
    folder = store.ig_read_dir(cid, rid).resolve()
    f = (folder / path).resolve()
    if not f.is_relative_to(folder) or not f.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@router.post("/{cid}/instagram/{rid}/reels/{key}/post")
def assign_reel(cid: str, rid: str, key: str, body: AssignRequest) -> dict:
    store.channel(cid)
    return store.assign_ig_reel(cid, rid, key, body.post)


@router.post("/{cid}/youtube/refresh")
def youtube_refresh(cid: str) -> Task:
    store.channel(cid)
    from reelgen.scoreboard import youtube
    return youtube.start_refresh(cid)
