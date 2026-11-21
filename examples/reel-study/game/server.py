"""Serves the game page and its read-only JSON API (see web/api.md). python server.py [--port 4110]"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db  # noqa: E402
from ledger import HERE, ROOT, RULEBOOK, RUNS  # noqa: E402

# module-level settings (tests point these at a temp folder)
DB = db.DB
WEB = HERE / "web" / "index.html"
RULEBOOK_PATH = RULEBOOK
JOBS = ROOT / "jobs"
SCRIPTS = ROOT / "scripts"
PLAYBOOK_PATH = HERE / "playbook.json"
TASKS = HERE / "research"          # logs and pid files of the background anatomy and research runs
MAX_SCRIPT_BODY = 200 * 1024
INPUT = ROOT / "input"
MAX_UPLOAD = 300 * 1024 * 1024
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

REEL_RE = re.compile(r"^reel-\d{3}$")
ROUND_RE = re.compile(r"^\d+$")
FILE_RE = re.compile(r"^actual_\d+m\d{2}s\.jpg$")
JOB_RE = re.compile(r"^job-\d{8}-\d{6}(-\d+)?$")
SCRIPT_RE = re.compile(r"^script-\d{8}-\d{6}(-\d+)?$")
VIDEO_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".m4v": "video/x-m4v",
               ".webm": "video/webm", ".mkv": "video/x-matroska"}


def _sync() -> dict:
    return db.sync(RULEBOOK_PATH, RUNS, DB)


def _sealed(run: Path) -> bool:
    try:
        p = run / "seal.json"
        return p.exists() and bool(json.loads(p.read_text(encoding="utf-8")).get("sealed"))
    except (OSError, ValueError):
        return True


def _pid_alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_job(job_id: str):
    """The job.json as the page should see it, or None. A running job whose runner is gone is reported as failed."""
    if not JOB_RE.match(job_id or ""):
        return None
    try:
        job = json.loads((Path(JOBS) / job_id / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(job, dict):
        return None
    if job.get("status") == "running" and not _pid_alive(job.get("pid")):
        job["status"] = "failed"
        job["error"] = "the runner stopped unexpectedly"
    if job.get("refreshing") and not _pid_alive(_refresh_pids.get(job_id)):
        age = _age(job.get("refresh_started"))
        if age is not None and age > REFRESH_STALE:
            job["refreshing"] = False   # the refresh process died without clearing it
    return job


def _job_ids() -> list:
    root = Path(JOBS)
    if not root.is_dir():
        return []
    return sorted((p.name for p in root.iterdir() if p.is_dir() and JOB_RE.match(p.name)), reverse=True)


def _running_job():
    """The id of a job whose runner is alive, or None."""
    for jid in _job_ids():
        try:
            raw = json.loads((Path(JOBS) / jid / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict) and raw.get("status") == "running" and _pid_alive(raw.get("pid")):
            return jid
    return None


def spawn_queue_worker() -> int:
    Path(JOBS).mkdir(parents=True, exist_ok=True)
    with open(Path(JOBS) / "queue.log", "ab") as log:
        proc = subprocess.Popen([sys.executable, str(HERE / "queue_worker.py")], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid


def _worker_pid():
    try:
        import queue_worker  # noqa: PLC0415
        pid = queue_worker.worker_running(JOBS)
    except Exception:  # noqa: BLE001
        return None
    return pid if isinstance(pid, int) else None


def ensure_worker() -> None:
    """Start the queue worker unless it is already running."""
    if _worker_pid() is None:
        spawn_queue_worker()


def _raw_job(jid: str):
    try:
        job = json.loads((Path(JOBS) / jid / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return job if isinstance(job, dict) else None


def _write_job(jid: str, job: dict) -> None:
    f = Path(JOBS) / jid / "job.json"
    tmp = f.with_name("job.json.tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


REFRESH_WINDOW = 120      # seconds a refresh counts as running without a live process to prove it
REFRESH_STALE = 600       # seconds after which a refresh with no live process is shown as stopped
_refresh_pids: dict = {}


def spawn_refresh(job_id: str) -> int:
    d = Path(JOBS) / job_id
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "refresh.log", "ab") as log:
        proc = subprocess.Popen([sys.executable, str(HERE / "runner.py"), "refresh", job_id], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid


def _age(stamp):
    """Seconds since an ISO time, or None."""
    try:
        t = datetime.fromisoformat(stamp)
        if t.tzinfo is None:
            t = t.astimezone()
        return (datetime.now().astimezone() - t).total_seconds()
    except (TypeError, ValueError):
        return None


def _ig_link(job: dict) -> bool:
    src = job.get("source") if isinstance(job.get("source"), dict) else {}
    meta = job.get("meta") if isinstance(job.get("meta"), dict) else {}
    return bool(src.get("url")) or "instagram.com" in str(meta.get("url") or "")


def spawn_writer(script_id: str, n: int) -> int:
    d = Path(SCRIPTS) / script_id
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "writer.log", "ab") as log:
        proc = subprocess.Popen([sys.executable, str(HERE / "scriptwriter.py"), "write", script_id, str(n)], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid


def spawn_task(kind: str) -> int:
    """Start `anatomy.py all` (kind "anatomy") or `research.py run --force` (kind "research") in the background."""
    Path(TASKS).mkdir(parents=True, exist_ok=True)
    cmd = {"anatomy": [sys.executable, str(HERE / "anatomy.py"), "all"],
           "advice": [sys.executable, str(HERE / "advice.py"), "all"],
           "research": [sys.executable, str(HERE / "research.py"), "run", "--force"]}[kind]
    with open(Path(TASKS) / f"{kind}.log", "ab") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid


def _task_running(kind: str):
    import anatomy  # noqa: PLC0415
    return anatomy.task_running(kind, Path(TASKS))


def _job_video(job: dict):
    try:
        rel = job["video"]["file"]
        f = (Path(ROOT) / rel).resolve()
    except (KeyError, TypeError, OSError):
        return None
    if Path(INPUT).resolve() not in f.parents or not f.is_file():
        return None
    return f


class Handler(BaseHTTPRequestHandler):
    server_version = "ReelGame/1"

    def log_message(self, fmt, *args):  # noqa: A003
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _not_found(self, msg: str = "not found") -> None:
        self._json({"error": msg}, 404)

    def _con(self):
        if not Path(DB).exists():
            _sync()
        return db.connect(DB)

    def do_GET(self):  # noqa: N802
        path = unquote(urlsplit(self.path).path)
        try:
            if path in ("/", "/index.html"):
                try:
                    body = Path(WEB).read_bytes()
                except OSError:
                    return self._not_found("no page")
                return self._send(200, body, "text/html; charset=utf-8")
            if path.startswith("/shots/"):
                return self._shot(path)
            if path.startswith("/videos/"):
                return self._video(path)
            if path.startswith("/api/"):
                return self._api(path)
            return self._not_found()
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc)}, 500)

    def _api(self, path: str) -> None:
        parts = path[len("/api/"):].strip("/").split("/")
        if parts and parts[0] == "jobs":
            return self._jobs_get(parts)
        if parts and parts[0] == "scripts":
            return self._scripts_get(parts)
        if parts == ["queue"]:
            return self._json(self._queue_info())
        if parts == ["wanted"]:
            import anatomy, ledger as L, playbook  # noqa: PLC0415,E401
            return self._json(playbook.wanted(L.load_rulebook(RULEBOOK_PATH), anatomy.load_all(RUNS)))
        if parts == ["playbook"]:
            import playbook  # noqa: PLC0415
            fmt = (parse_qs(urlsplit(self.path).query).get("format") or [None])[0]
            out = playbook.page_data(fmt, RULEBOOK_PATH, PLAYBOOK_PATH, RUNS)
            out["research"]["running"] = _task_running("research")
            out["anatomy"]["running"] = _task_running("anatomy")
            out["advice"]["running"] = _task_running("advice")
            return self._json(out)
        if len(parts) == 3 and parts[0] == "reels" and parts[2] in ("anatomy", "advice"):
            run = Path(RUNS) / parts[1]
            if not REEL_RE.match(parts[1]) or not run.is_dir():
                return self._json({"error": "no such reel"}, 404)
            f = run / f"{parts[2]}.json"
            if _sealed(run) or not f.exists():
                return self._json({"error": f"no {parts[2]} yet"}, 404)
            return self._json(json.loads(f.read_text(encoding="utf-8")))
        con = self._con()
        try:
            if parts == ["overview"]:
                return self._json(db.overview(con))
            if parts == ["entries"]:
                return self._json(db.entries(con))
            if parts == ["performance"]:
                metric = (parse_qs(urlsplit(self.path).query).get("metric") or ["share_rate"])[0]
                if metric not in db.METRICS:
                    return self._json({"error": "unknown metric", "metrics": list(db.METRICS)}, 400)
                return self._json(db.performance(con, metric))
            if len(parts) == 2 and parts[0] == "entries":
                out = db.entry(con, parts[1])
                return self._json(out) if out else self._json({"error": "no such entry"}, 404)
            if len(parts) == 2 and parts[0] == "reels":
                out = db.reel(con, parts[1])
                return self._json(out) if out else self._json({"error": "no such reel"}, 404)
        finally:
            con.close()
        self._not_found()

    def _jobs_get(self, parts: list) -> None:
        if parts == ["jobs"]:
            out = []
            for jid in _job_ids():
                job = _read_job(jid)
                if job is None:
                    continue
                rounds = job.pop("rounds", None) or []
                job.pop("log", None)
                meta = job.get("meta") if isinstance(job.get("meta"), dict) else {}
                job["meta"] = {k: meta.get(k) for k in ("creator", "creator_name", "likes", "shares", "views", "format")}
                job["rounds_done"] = sum(1 for r in rounds if isinstance(r, dict) and r.get("judge") == "done")
                out.append(job)
            return self._json(out)
        if len(parts) == 2:
            job = _read_job(parts[1])
            return self._json(job) if job else self._not_found("no such job")
        self._not_found()

    def _queue_info(self) -> dict:
        queued = waiting = 0
        playing = None
        fetching = []
        for jid in _job_ids():
            job = _read_job(jid)
            if job is None:
                continue
            st = job.get("status")
            if st == "queued":
                queued += 1
                stages = job.get("stages") or []
                if any(isinstance(x, dict) and x.get("key") == "fetch" and x.get("status") == "running" for x in stages):
                    fetching.append(jid)
            elif st == "waiting":
                waiting += 1
            elif st == "running" and playing is None:
                playing = jid
        pid = _worker_pid()
        return {"worker": {"running": pid is not None, "pid": pid}, "queued": queued, "waiting": waiting,
                "playing": playing, "fetching": fetching}

    def _scripts_get(self, parts: list) -> None:
        import scriptwriter  # noqa: PLC0415
        if parts == ["scripts"]:
            return self._json(scriptwriter.list_scripts(Path(SCRIPTS)))
        if len(parts) == 2 and SCRIPT_RE.match(parts[1]):
            try:
                out = scriptwriter.load_script(parts[1], Path(SCRIPTS))
            except (FileNotFoundError, KeyError, LookupError):
                out = None
            return self._json(out) if out else self._not_found("no such script")
        if len(parts) == 2:
            return self._not_found("no such script")
        self._not_found()

    def _body_json(self, optional: bool = False):
        """The JSON object in the request body, or None after sending a 400."""
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size > MAX_SCRIPT_BODY:
            left = min(size, 8 * 1024 * 1024)   # read what was sent so the client sees the answer, not a reset
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            self._json({"error": "that is too much text (200 KB at most)"}, 400)
            return None
        raw = self.rfile.read(size) if size > 0 else b""
        if not raw.strip():
            if optional:
                return {}
            self._json({"error": "nothing was sent"}, 400)
            return None
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json({"error": "the request was not valid JSON"}, 400)
            return None
        if not isinstance(body, dict):
            self._json({"error": "the request must be a JSON object"}, 400)
            return None
        return body

    def _script_new(self) -> None:
        body = self._body_json()
        if body is None:
            return
        import scriptwriter  # noqa: PLC0415
        try:
            made = scriptwriter.new_script(body, Path(SCRIPTS))
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        spawn_writer(made["id"], made.get("version", 1))
        self._json(scriptwriter.load_script(made["id"], Path(SCRIPTS)))

    def _script_version(self, sid: str) -> None:
        body = self._body_json(optional=True)
        if body is None:
            return
        import scriptwriter  # noqa: PLC0415
        try:
            made = scriptwriter.new_version(sid, body or None, Path(SCRIPTS))
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"error": str(exc)}, 409)
        except (FileNotFoundError, KeyError, LookupError):
            return self._not_found("no such script")
        spawn_writer(made["id"], made["version"])
        self._json(scriptwriter.load_script(made["id"], Path(SCRIPTS)))

    def _video(self, path: str) -> None:
        jid = path[len("/videos/"):]
        job = _read_job(jid)
        if not job:
            return self._not_found()
        reel = job.get("reel")
        if reel and (not REEL_RE.match(str(reel)) or _sealed(Path(RUNS) / str(reel))):
            return self._not_found()
        if job.get("status") == "running" and not reel:
            return self._not_found()
        f = _job_video(job)
        if f is None:
            return self._not_found()
        size = f.stat().st_size
        ctype = VIDEO_TYPES.get(f.suffix.lower()) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"^bytes=(\d*)-(\d*)$", rng.strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _shot(self, path: str) -> None:
        parts = path[len("/shots/"):].split("/")
        if len(parts) != 3 or not (REEL_RE.match(parts[0]) and ROUND_RE.match(parts[1]) and FILE_RE.match(parts[2])):
            return self._not_found()
        reel, rnd, name = parts
        run = Path(RUNS) / reel
        if _sealed(run):
            return self._not_found()
        f = (run / "rounds" / f"round_{int(rnd)}" / "judge" / name).resolve()
        root = Path(RUNS).resolve()
        if root not in f.parents:
            return self._not_found()
        try:
            body = f.read_bytes()
        except OSError:
            return self._not_found()
        self._send(200, body, "image/jpeg", "max-age=3600")

    def do_POST(self):  # noqa: N802
        try:
            self._post()
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc)}, 500)

    def _post(self) -> None:
        url = urlsplit(self.path)
        path = url.path
        if path == "/api/sync":
            try:
                out = _sync()
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 500)
            return self._json({"ok": True, "built_at": out["built_at"]})
        if path == "/api/upload":
            return self._upload(url.query)
        parts = path.strip("/").split("/")
        if path == "/api/scripts":
            return self._script_new()
        if len(parts) == 4 and parts[:2] == ["api", "scripts"] and parts[3] == "versions":
            if not SCRIPT_RE.match(parts[2]):
                return self._not_found("no such script")
            return self._script_version(parts[2])
        if path == "/api/links":
            return self._links()
        if path in ("/api/research", "/api/anatomy", "/api/advice"):
            return self._task(path.rsplit("/", 1)[1])
        if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] in ("start", "cancel", "discard", "details", "refresh"):
            if not JOB_RE.match(parts[2]) or _read_job(parts[2]) is None:
                return self._not_found("no such job")
            return {"start": self._job_start, "cancel": self._job_cancel, "discard": self._job_discard,
                    "details": self._job_details, "refresh": self._job_refresh}[parts[3]](parts[2])
        self._not_found()

    def _task(self, kind: str) -> None:
        other = _task_running(kind)
        if other:
            return self._json({"error": f"a {kind} run is already going", "pid": other.get("pid")}, 409)
        if kind == "research" and _running_job():
            return self._json({"error": "a reel is being played; its last step runs the research pass when one is "
                                        "due, or press again once it is done"}, 409)
        pid = spawn_task(kind)
        return self._json({"ok": True, "kind": kind, "pid": pid}, 202)

    def _upload(self, query: str) -> None:
        q = {k: v[0] for k, v in parse_qs(query, keep_blank_values=True).items()}
        name = os.path.basename(q.get("filename", "").replace("\\", "/")).strip()
        ext = os.path.splitext(name)[1].lower()
        if not name or ext not in VIDEO_EXT:
            return self._json({"error": "that is not a video file (use .mp4, .mov, .m4v, .webm or .mkv)"}, 400)
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = 0
        if size <= 0:
            return self._json({"error": "no video was sent"}, 400)
        if size > MAX_UPLOAD:
            return self._json({"error": "the video is too big (300 MB at most)"}, 400)
        views = None
        if q.get("views", "").strip():
            try:
                views = int(q["views"].strip())
            except ValueError:
                return self._json({"error": "views must be a whole number"}, 400)
        meta = {"creator": q.get("creator", ""), "views": views, "format": q.get("format", ""), "url": q.get("url", "")}
        Path(INPUT).mkdir(parents=True, exist_ok=True)
        tmp = Path(INPUT) / f".upload-{os.getpid()}-{time.time_ns()}.part"
        try:
            left = size
            with open(tmp, "wb") as fh:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    fh.write(chunk)
                    left -= len(chunk)
            if left > 0:
                tmp.unlink(missing_ok=True)
                return self._json({"error": "the upload was cut short"}, 400)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = Path(INPUT) / f"upload-{stamp}{ext}"
            n = 1
            while dest.exists():
                n += 1
                dest = Path(INPUT) / f"upload-{stamp}-{n}{ext}"
            os.replace(tmp, dest)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            return self._json({"error": f"could not save the video: {exc}"}, 500)
        try:
            import runner  # noqa: PLC0415
            job = runner.new_job(dest, name, meta, JOBS)
        except Exception as exc:  # noqa: BLE001
            dest.unlink(missing_ok=True)
            return self._json({"error": f"could not set up the game for this video: {exc}"}, 500 if isinstance(exc, ImportError) else 400)
        self._json(job)

    def _links(self) -> None:
        body = self._body_json()
        if body is None:
            return
        text = body.get("links")
        if not isinstance(text, str) or not text.strip():
            return self._json({"error": "paste at least one Instagram reel link"}, 400)
        import fetch  # noqa: PLC0415
        found = fetch.find_links(text)
        if not found:
            return self._json({"error": "no Instagram reel link found in that text"}, 400)
        known = {}
        for jid in _job_ids():
            job = _raw_job(jid) or {}
            code = (job.get("source") or {}).get("shortcode") if isinstance(job.get("source"), dict) else None
            # reels added before links existed were uploaded with their link typed in by hand
            for c in [code] + [c for _, c in fetch.find_links(str((job.get("meta") or {}).get("url") or ""))]:
                if c:
                    known.setdefault(c, jid)
        added, skipped, seen = [], [], set()
        import runner  # noqa: PLC0415
        for url, code in found:
            if code in seen:
                skipped.append({"url": url, "why": "repeated in what you pasted"})
                continue
            seen.add(code)
            if code in known:
                skipped.append({"url": url, "why": f"already added (job {known[code]})"})
                continue
            try:
                job = runner.new_link_job(url, code, JOBS)
            except Exception as exc:  # noqa: BLE001
                skipped.append({"url": url, "why": f"could not add it: {exc}"})
                continue
            added.append(job["id"])
        if added:
            ensure_worker()
        self._json({"added": added, "skipped": skipped})

    def _job_start(self, jid: str) -> None:
        job = _read_job(jid)
        if job.get("status") not in ("ready", "failed", "cancelled"):
            return self._json({"error": "this reel is already playing, queued or finished"}, 409)
        raw = _raw_job(jid) or {}
        is_link = isinstance(raw.get("source"), dict) and raw["source"].get("kind") == "link"
        raw["status"] = "queued" if is_link and not raw.get("video") else "waiting"
        raw["error"] = None
        raw["pid"] = None
        _write_job(jid, raw)
        (Path(JOBS) / jid / "cancel").unlink(missing_ok=True)
        ensure_worker()
        self._json(_read_job(jid) or {})

    def _job_refresh(self, jid: str) -> None:
        raw = _raw_job(jid) or {}
        if not _ig_link(raw):
            return self._json({"error": "this reel has no Instagram link"}, 400)
        if raw.get("refreshing"):
            age = _age(raw.get("refresh_started"))
            if _pid_alive(_refresh_pids.get(jid)) or (age is not None and age < REFRESH_WINDOW):
                return self._json({"error": "Instagram is already being read for this reel"}, 409)
        raw["refreshing"] = True
        raw["refresh_error"] = None
        raw["refresh_started"] = datetime.now().astimezone().isoformat(timespec="seconds")
        _write_job(jid, raw)
        try:
            _refresh_pids[jid] = spawn_refresh(jid)
        except Exception as exc:  # noqa: BLE001
            raw["refreshing"] = False
            raw["refresh_error"] = f"could not start: {exc}"
            _write_job(jid, raw)
        self._json(_read_job(jid) or {})

    def _job_details(self, jid: str) -> None:
        body = self._body_json()
        if body is None:
            return
        upd = {}
        if "views" in body:
            v = body["views"]
            if isinstance(v, str):
                v = v.strip().replace(",", "")
                v = None if v == "" else (int(v) if v.isdigit() else "bad")
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
                return self._json({"error": "views must be a whole number, 0 or more"}, 400)
            upd["views"] = v
        if "creator" in body:
            c = body["creator"]
            c = "" if c is None else c
            if not isinstance(c, str) or len(c.strip()) > 60:
                return self._json({"error": "the creator must be 60 characters or fewer"}, 400)
            upd["creator"] = c.strip()
        if "url" in body:
            u = body["url"]
            u = "" if u is None else u
            if not isinstance(u, str) or (u.strip() and not re.match(r"^https?://\S+$", u.strip())):
                return self._json({"error": "the link must start with http:// or https://"}, 400)
            upd["url"] = u.strip()
        if "format" in body:
            f = body["format"]
            f = "" if f is None else f
            if not isinstance(f, str) or len(f.strip()) > 40:
                return self._json({"error": "the type must be 40 characters or fewer"}, 400)
            upd["format"] = f.strip()
        has_followers = "followers" in body
        followers = None
        if has_followers:
            fv = body["followers"]
            if isinstance(fv, str):
                fv = fv.strip().replace(",", "")
                fv = None if fv == "" else (int(fv) if fv.isdigit() else "bad")
            if fv is not None and (isinstance(fv, bool) or not isinstance(fv, int) or fv < 0):
                return self._json({"error": "followers must be a whole number, 0 or more"}, 400)
            followers = fv
        raw = _raw_job(jid) or {}
        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        meta.update(upd)
        raw["meta"] = meta
        _write_job(jid, raw)
        creator = str(meta.get("creator") or "").strip()
        if has_followers and creator:
            import runner  # noqa: PLC0415
            runner.set_creator_followers(creator, followers, JOBS)
            runner.apply_followers(creator, JOBS)
        reel = raw.get("reel")
        if reel and REEL_RE.match(str(reel)):
            kw = {k: upd[k] for k in ("creator", "views", "url") if k in upd}
            if kw:
                try:
                    import ledger  # noqa: PLC0415
                    ledger.update_reel_info(reel, **kw)
                except SystemExit:
                    pass   # not scored yet: the runner records the details when it scores
                try:
                    _sync()
                except Exception:  # noqa: BLE001
                    pass
        self._json(_read_job(jid) or {})

    def _job_cancel(self, jid: str) -> None:
        (Path(JOBS) / jid / "cancel").touch()
        self._json(_read_job(jid) or {})

    def _job_discard(self, jid: str) -> None:
        job = _read_job(jid)
        if job.get("status") != "ready":
            return self._json({"error": "only a reel that has not been started can be discarded"}, 409)
        f = _job_video(job)
        if f is not None:
            f.unlink(missing_ok=True)
        shutil.rmtree(Path(JOBS) / jid, ignore_errors=True)
        self._json({"ok": True})


def make_server(host: str = "127.0.0.1", port: int = 4110) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reel game page and API")
    ap.add_argument("--port", type=int, default=4110)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)
    try:
        _sync()
    except Exception as exc:  # noqa: BLE001
        print(f"could not rebuild the database, serving the existing one: {exc}")
    srv = make_server(a.host, a.port)
    print(f"serving on http://{a.host}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
