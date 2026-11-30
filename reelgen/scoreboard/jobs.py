"""Scoreboard background work: scanning the recordings folder, reading recordings (one at a time), ignoring files."""
from __future__ import annotations

import fcntl
import fnmatch
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.scoreboard import store
from reelgen.studio import tasks
from reelgen.studio.schemas import Task

RECORDING_EXTS = (".mp4", ".mov")
LIST_TIMEOUT = 4.0      # seconds to wait for the watch folder's listing
MAX_UPLOAD = 600 * 1024 * 1024


def watch_folder() -> Path:
    return Path(str(store.global_settings()["watch_folder"])).expanduser()


def uploads_dir() -> Path:
    return store.perf_dir() / "_uploads"


def _is_recording(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() in RECORDING_EXTS


def _recorded_at(name: str, mtime: float) -> datetime:
    try:
        from reelgen.scoreboard import instagram
        return instagram.recorded_at_from_name(name, mtime)
    except Exception:  # noqa: BLE001 - the file's own time is a fine fallback
        return datetime.fromtimestamp(mtime)


def _status(entry: dict[str, Any]) -> tuple[str, str | None]:
    """The ledger status; a read whose task died shows as failed."""
    status, error = entry.get("status") or "new", entry.get("error")
    if status == "reading":
        try:
            alive = tasks.get(entry.get("task") or "").status in ("queued", "running")
        except KeyError:
            alive = False
        if not alive:
            return "failed", "The read stopped unexpectedly"
    return status, error


def scan() -> dict[str, Any]:
    """The recordings page: files in the watch folder matching the pattern, plus every upload."""
    folder = watch_folder()
    pattern = str(store.global_settings()["pattern"]).lower()
    found: list[tuple[Path, str]] = []
    error = None
    exists = False
    # macOS asks before a process may look in ~/Downloads; until someone answers, listing it blocks. A daemon thread
    # lists it so the page gets an answer after a few seconds and a blocked listing never holds up a reload or exit.
    box: dict[str, Any] = {}

    def listing() -> None:
        try:
            box["exists"] = folder.is_dir()
            box["names"] = [p for p in folder.iterdir()
                            if p.is_file() and fnmatch.fnmatch(p.name.lower(), pattern)] if box["exists"] else []
        except OSError as exc:
            box["error"] = exc

    t = threading.Thread(target=listing, daemon=True)
    t.start()
    t.join(LIST_TIMEOUT)
    if t.is_alive():
        exists = True
        error = (f"The studio can't look in {folder} yet. macOS may be asking whether it may open that folder: "
                 "allow it, or use Upload a recording.")
    elif "error" in box:
        error = f"Couldn't open {folder}: {box['error']}"
    else:
        exists = box["exists"]
        found += [(p, "folder") for p in box["names"]]
    up = uploads_dir()
    if up.is_dir():
        found += [(p, "upload") for p in up.iterdir() if _is_recording(p)]
    ledger = store.ledger()
    files = []
    for p, source in found:
        try:
            st = p.stat()
        except OSError:
            continue
        entry = ledger.get(f"{p.name}|{st.st_size}", {})
        status, error = _status(entry)
        files.append({"name": p.name, "path": str(p), "size": st.st_size,
                      "mtime": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                      "recorded_at": _recorded_at(p.name, st.st_mtime).isoformat(timespec="seconds"),
                      "source": source, "status": status, "read": entry.get("read"), "error": error,
                      "task": entry.get("task")})
    files.sort(key=lambda f: f["recorded_at"], reverse=True)
    return {"folder": str(folder), "pattern": store.global_settings()["pattern"], "exists": exists,
            "error": error, "files": files}


def allowed_path(p: str) -> Path:
    """A recording inside the watch folder or the uploads folder; ValueError otherwise."""
    folder = watch_folder()
    try:
        path = Path(p).expanduser().resolve()
        roots = [folder.resolve(), uploads_dir().resolve()]
        if path.is_file() and path.suffix.lower() in RECORDING_EXTS and any(path.is_relative_to(r) for r in roots):
            return path
    except (OSError, ValueError):
        pass
    raise ValueError(f"That file isn't a recording in {folder}")


def start_read(path: Path, channel: str | None) -> Task:
    """Queue a read of one recording."""
    path = Path(path)
    task = tasks.create("scoreboard_read", f"Reading {path.name}", {"path": str(path), "channel": channel})
    store.ledger_set(store.ledger_key(path), status="reading", task=task.id, error=None, path=str(path))
    return task


def run_read_task(raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """Worker: read one recording, one at a time across processes."""
    from reelgen.scoreboard import instagram

    params = raw.get("params") or {}
    path, channel = Path(params["path"]), params.get("channel")
    store.perf_dir().mkdir(parents=True, exist_ok=True)
    with open(store.perf_dir() / ".reading.lock", "a") as fh:
        waiting = False
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if not waiting:
                    step("Waiting for another recording to finish")
                    waiting = True
                time.sleep(3)
        try:
            key = store.ledger_key(path)
            try:
                read = instagram.read_recording(path, channel, cfg, step)
            except Exception as exc:
                store.ledger_set(key, status="failed", error=str(exc))
                raise
            store.ledger_set(key, status="read", read=f"{read['channel']}/{read['id']}", error=None)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    return {"channel": read["channel"], "read_id": read["id"], "reels": len(read.get("reels") or [])}


def run_youtube_task(raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    from reelgen.scoreboard import youtube

    return youtube.run_refresh_task(raw, cfg, step)


def ignore(paths: list[str], undo: bool = False) -> None:
    """Mark recordings ignored (or new again)."""
    for p in paths:
        path = allowed_path(p)
        store.ledger_set(store.ledger_key(path), status="new" if undo else "ignored", path=str(path))


def run_template_task(raw: dict[str, Any], cfg: dict[str, Any], step: Callable[[str], None]) -> dict[str, Any]:
    """One of our winners read into an own template (reelgen/loop.py)."""
    from reelgen import loop
    p = raw["params"]
    t = loop.make_template(p["channel"], p["post"], cfg, step)
    return {"kind": "template", "id": t["id"]}
