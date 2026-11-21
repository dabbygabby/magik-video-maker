"""The queue worker: downloads queued link jobs (two at a time) and plays waiting jobs one at a time, oldest first.

    python queue_worker.py        one worker at a time (jobs/queue.pid); exits after 60 s with nothing to do
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import runner  # noqa: E402

JOBS = runner.JOBS
RUNS = runner.RUNS
FETCH_AT_ONCE = 2
IDLE_EXIT = 60
TICK = 2

_fetching: dict[str, threading.Thread] = {}
_playing: dict[str, subprocess.Popen] = {}


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    return True


def worker_running(jobs: Path = JOBS) -> int | None:
    try:
        pid = int((Path(jobs) / "queue.pid").read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if _alive(pid) else None


def spawn_runner(job_id: str, jobs: Path = JOBS):   # tests replace it
    d = Path(jobs) / job_id
    log = open(d / "runner.log", "ab")
    try:
        return subprocess.Popen([sys.executable, str(HERE / "runner.py"), "start", job_id], stdout=log, stderr=log,
                                start_new_session=True)
    finally:
        log.close()


def fetch_one(job_id: str, jobs: Path = JOBS) -> None:   # tests replace it
    runner.fetch_job(job_id, jobs)


def _read_jobs(jobs: Path) -> list[dict]:
    out = []
    for p in Path(jobs).glob("*/job.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda j: (j.get("created", ""), j.get("id", "")))


def _fetch_thread(job_id: str, jobs: Path) -> None:
    try:
        fetch_one(job_id, jobs)
    except Exception as exc:  # noqa: BLE001
        try:
            job = runner.Job(jobs, job_id)

            def bad(d):
                d["status"], d["error"] = "failed", f"{type(exc).__name__}: {str(exc)[:200]}"
            job.change(bad)
        except Exception:  # noqa: BLE001
            pass


def status(jobs: Path = JOBS) -> dict:
    rows = _read_jobs(jobs)
    fetching = [j for j, t in _fetching.items() if t.is_alive()]
    playing = [j for j, p in _playing.items() if p.poll() is None]
    return {"queued": sum(1 for r in rows if r.get("status") == "queued"),
            "waiting": sum(1 for r in rows if r.get("status") == "waiting"),
            "fetching": fetching, "playing": playing[0] if playing else None}


def tick(jobs: Path = JOBS, runs: Path = RUNS) -> dict:
    jobs = Path(jobs)
    did = {"fetch": [], "play": None}
    for j in [j for j, t in _fetching.items() if not t.is_alive()]:
        del _fetching[j]
    for j in [j for j, p in _playing.items() if p.poll() is not None]:
        del _playing[j]
    rows = _read_jobs(jobs)
    for r in rows:
        if r.get("status") != "queued" or r["id"] in _fetching:
            continue
        if len(_fetching) >= FETCH_AT_ONCE:
            break
        t = threading.Thread(target=_fetch_thread, args=(r["id"], jobs), daemon=True)
        _fetching[r["id"]] = t
        t.start()
        did["fetch"].append(r["id"])
    running = any(r.get("status") == "running" and r.get("pid") and _alive(r["pid"]) for r in rows)
    if not running and not _playing:
        nxt = next((r for r in rows if r.get("status") == "waiting"), None)
        if nxt:
            _playing[nxt["id"]] = spawn_runner(nxt["id"], jobs)
            did["play"] = nxt["id"]
    return did


def main() -> int:
    if worker_running(JOBS):
        print("a queue worker is already running")
        return 0
    JOBS.mkdir(parents=True, exist_ok=True)
    pidfile = JOBS / "queue.pid"
    pidfile.write_text(str(os.getpid()))
    idle_since = time.time()
    try:
        while True:
            tick(JOBS, RUNS)
            s = status(JOBS)
            if s["queued"] or s["waiting"] or s["fetching"] or s["playing"]:
                idle_since = time.time()
            elif time.time() - idle_since >= IDLE_EXIT:
                break
            time.sleep(TICK)
    finally:
        try:
            pidfile.unlink()
        except FileNotFoundError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
