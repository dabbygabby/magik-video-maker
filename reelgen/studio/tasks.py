"""Long-running studio jobs, each run by its own worker process so a server reload never kills them.

Layout: `library/.tasks/<task_id>/task.json` (Task fields plus private `params` and `pid`), `log.txt`, `llm/`.
"""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from reelgen.config import ROOT
from reelgen.studio import library
from reelgen.studio.schemas import Task

PRIVATE = ("params", "pid")
DEAD_MESSAGE = "The worker stopped unexpectedly"


def tasks_dir(lib: Path | None = None) -> Path:
    return (lib or library.LIB) / ".tasks"


def task_dir(task_id: str, lib: Path | None = None) -> Path:
    if Path(task_id).name != task_id:
        raise KeyError(task_id)
    return tasks_dir(lib) / task_id


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


_UPDATE_LOCK = threading.Lock()   # a worker may report progress from several threads (parts traced in parallel)


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # one temp file per writer: with a shared name two threads interleaved their bytes and the task record was
    # left as broken JSON (first real trace_look run, 20 Nov 2026)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_raw(task_id: str, lib: Path | None = None) -> dict[str, Any]:
    """The full task.json including private fields; KeyError when missing."""
    path = task_dir(task_id, lib) / "task.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise KeyError(task_id) from None


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False
    except ChildProcessError:
        pass
    except OSError:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def update(task_id: str, lib: Path | None = None, **fields: Any) -> dict[str, Any]:
    """Atomically merge fields into task.json (safe from several threads of the worker, and against the server,
    which marks a dead worker's task failed: a file lock beside it)."""
    folder = task_dir(task_id, lib)
    if not folder.is_dir():
        raise KeyError(task_id)
    with _UPDATE_LOCK, open(folder / "task.json.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            raw = {**read_raw(task_id, lib), **fields}
            _write(folder / "task.json", raw)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    return raw


def _public(raw: dict[str, Any]) -> Task:
    return Task(**{k: v for k, v in raw.items() if k not in PRIVATE})


def create(action: str, label: str, params: dict[str, Any], lib: Path | None = None) -> Task:
    """Write a queued task and start its worker process."""
    task_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    folder = task_dir(task_id, lib)
    raw = {"id": task_id, "action": action, "label": label, "status": "queued", "step": "Waiting to start",
           "created_at": _now(), "finished_at": None, "error": None, "result": None, "params": params, "pid": None}
    _write(folder / "task.json", raw)
    env = {**os.environ, "REELGEN_LIBRARY": str(lib or library.LIB)}
    with open(folder / "log.txt", "ab") as log:
        proc = subprocess.Popen([sys.executable, "-m", "reelgen.studio.worker", task_id], cwd=ROOT,
                                start_new_session=True, stdout=log, stderr=log, env=env)
    raw = update(task_id, lib, pid=proc.pid)
    return _public(raw)


def register(action: str, label: str, params: dict[str, Any], lib: Path | None = None) -> Task:
    """A task this process runs itself (the CLI's make-it): no worker; it is marked failed if this process dies."""
    task_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    raw = {"id": task_id, "action": action, "label": label, "status": "running", "step": "Starting",
           "created_at": _now(), "finished_at": None, "error": None, "result": None, "params": params,
           "pid": os.getpid()}
    _write(task_dir(task_id, lib) / "task.json", raw)
    return _public(raw)


def get(task_id: str, lib: Path | None = None) -> Task:
    raw = read_raw(task_id, lib)
    if raw.get("status") in ("queued", "running") and not _alive(raw.get("pid")):
        raw = update(task_id, lib, status="failed", error=DEAD_MESSAGE, finished_at=_now())
    return _public(raw)


def list_tasks(limit: int = 20, lib: Path | None = None) -> list[Task]:
    base = tasks_dir(lib)
    ids = sorted((p.name for p in base.iterdir() if (p / "task.json").is_file()), reverse=True) if base.exists() else []
    out: list[Task] = []
    for task_id in ids[:limit]:
        try:
            out.append(get(task_id, lib))
        except (KeyError, ValueError):   # gone, or written by an older version (e.g. a Polish step's result)
            continue
    return out
