"""The game's API as plain functions: server.py (the old page, retired) and the ReelGen studio (reelgen/studio/reel_study.py) both call these. Errors are ApiError(status, message)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import db  # noqa: E402
from ledger import HERE, ROOT, RULEBOOK, RUNS  # noqa: E402

# module-level settings (tests point these at a temp folder)
DB = db.DB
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

REFRESH_WINDOW = 120      # seconds a refresh counts as running without a live process to prove it
REFRESH_STALE = 600       # seconds after which a refresh with no live process is shown as stopped
_refresh_pids: dict = {}


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra

    def payload(self) -> dict:
        return {"error": self.message, **self.extra}


def sync() -> dict:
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


def read_job(job_id: str):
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


def job_ids() -> list:
    root = Path(JOBS)
    if not root.is_dir():
        return []
    return sorted((p.name for p in root.iterdir() if p.is_dir() and JOB_RE.match(p.name)), reverse=True)


def running_job():
    """The id of a job whose runner is alive, or None."""
    for jid in job_ids():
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


def worker_pid():
    try:
        import queue_worker  # noqa: PLC0415
        pid = queue_worker.worker_running(JOBS)
    except Exception:  # noqa: BLE001
        return None
    return pid if isinstance(pid, int) else None


def ensure_worker() -> None:
    """Start the queue worker unless it is already running."""
    if worker_pid() is None:
        spawn_queue_worker()


def raw_job(jid: str):
    try:
        job = json.loads((Path(JOBS) / jid / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return job if isinstance(job, dict) else None


def write_job(jid: str, job: dict) -> None:
    f = Path(JOBS) / jid / "job.json"
    tmp = f.with_name("job.json.tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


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


def task_running(kind: str):
    import anatomy  # noqa: PLC0415
    return anatomy.task_running(kind, Path(TASKS))


def job_video(job: dict):
    try:
        rel = job["video"]["file"]
        f = (Path(ROOT) / rel).resolve()
    except (KeyError, TypeError, OSError):
        return None
    if Path(INPUT).resolve() not in f.parents or not f.is_file():
        return None
    return f


# ---------------------------------------------------------------- reads

def connect():
    has_column = getattr(db, "has_column", None)
    if not Path(DB).exists() or (has_column is not None and not has_column(DB, "reels", "genre")):
        sync()      # a game.db from before the genre column is rebuilt once
    return db.connect(DB)


def _reel_jobs() -> dict:
    """reel id -> id of the newest job that scored it."""
    out: dict = {}
    for jid in job_ids():
        reel = (raw_job(jid) or {}).get("reel")
        if reel and reel not in out:
            out[reel] = jid
    return out


def overview() -> dict:
    con = connect()
    try:
        out = db.overview(con)
    finally:
        con.close()
    by_reel = _reel_jobs()
    for row in out.get("reels") or []:
        row["job_id"] = by_reel.get(row.get("id"))
    return out


def entries() -> list:
    con = connect()
    try:
        return db.entries(con)
    finally:
        con.close()


def entry(eid: str) -> dict:
    con = connect()
    try:
        out = db.entry(con, eid)
    finally:
        con.close()
    if not out:
        raise ApiError(404, "no such entry")
    return out


def reel(rid: str) -> dict:
    con = connect()
    try:
        out = db.reel(con, rid)
    finally:
        con.close()
    if not out:
        raise ApiError(404, "no such reel")
    if isinstance(out.get("reel"), dict):
        out["reel"]["job_id"] = _reel_jobs().get(out["reel"].get("id", rid))
    run = Path(RUNS) / rid
    if REEL_RE.match(rid) and run.is_dir() and not _sealed(run):
        for key in ("media", "captions"):      # measured later (sound, voice, movement; captions read from screenshots)
            f = run / f"{key}.json"
            if f.exists():
                try:
                    out[key] = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pass
    return out


def reel_file(rid: str, kind: str) -> dict:
    run = Path(RUNS) / rid
    if not REEL_RE.match(rid) or not run.is_dir():
        raise ApiError(404, "no such reel")
    f = run / f"{kind}.json"
    if _sealed(run) or not f.exists():
        raise ApiError(404, f"no {kind} yet")
    return json.loads(f.read_text(encoding="utf-8"))


def performance(metric: str | None = None) -> dict:
    metric = metric or "share_rate"
    if metric not in db.METRICS:
        raise ApiError(400, "unknown metric", metrics=list(db.METRICS))
    con = connect()
    try:
        return db.performance(con, metric)
    finally:
        con.close()


def playbook(fmt: str | None = None) -> dict:
    import playbook as pb  # noqa: PLC0415
    out = pb.page_data(fmt, RULEBOOK_PATH, PLAYBOOK_PATH, RUNS)
    out["research"]["running"] = task_running("research")
    out["anatomy"]["running"] = task_running("anatomy")
    out["advice"]["running"] = task_running("advice")
    return out


def wanted() -> list:
    import anatomy, ledger as L, playbook as pb  # noqa: PLC0415,E401
    return pb.wanted(L.load_rulebook(RULEBOOK_PATH), anatomy.load_all(RUNS))


def jobs() -> list:
    out = []
    for jid in job_ids():
        job = read_job(jid)
        if job is None:
            continue
        rounds = job.pop("rounds", None) or []
        job.pop("log", None)
        meta = job.get("meta") if isinstance(job.get("meta"), dict) else {}
        job["meta"] = {k: meta.get(k) for k in ("creator", "creator_name", "likes", "shares", "views", "format")}
        job["rounds_done"] = sum(1 for r in rounds if isinstance(r, dict) and r.get("judge") == "done")
        out.append(job)
    return out


def job(jid: str) -> dict:
    out = read_job(jid)
    if not out:
        raise ApiError(404, "no such job")
    return out


def queue_info() -> dict:
    queued = waiting = 0
    playing = None
    fetching = []
    for jid in job_ids():
        j = read_job(jid)
        if j is None:
            continue
        st = j.get("status")
        if st == "queued":
            queued += 1
            stages = j.get("stages") or []
            if any(isinstance(x, dict) and x.get("key") == "fetch" and x.get("status") == "running" for x in stages):
                fetching.append(jid)
        elif st == "waiting":
            waiting += 1
        elif st == "running" and playing is None:
            playing = jid
    pid = worker_pid()
    return {"worker": {"running": pid is not None, "pid": pid}, "queued": queued, "waiting": waiting,
            "playing": playing, "fetching": fetching}


# ---------------------------------------------------------------- scripts

def scripts() -> list:
    import scriptwriter  # noqa: PLC0415
    return scriptwriter.list_scripts(Path(SCRIPTS))


def script(sid: str) -> dict:
    import scriptwriter  # noqa: PLC0415
    if not SCRIPT_RE.match(sid or ""):
        raise ApiError(404, "no such script")
    try:
        out = scriptwriter.load_script(sid, Path(SCRIPTS))
    except (FileNotFoundError, KeyError, LookupError):
        out = None
    if not out:
        raise ApiError(404, "no such script")
    return out


def new_script(body: dict) -> dict:
    import scriptwriter  # noqa: PLC0415
    try:
        made = scriptwriter.new_script(body, Path(SCRIPTS))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from exc
    spawn_writer(made["id"], made.get("version", 1))
    return scriptwriter.load_script(made["id"], Path(SCRIPTS))


def new_version(sid: str, body: dict | None) -> dict:
    import scriptwriter  # noqa: PLC0415
    if not SCRIPT_RE.match(sid or ""):
        raise ApiError(404, "no such script")
    try:
        made = scriptwriter.new_version(sid, body or None, Path(SCRIPTS))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from exc
    except RuntimeError as exc:
        raise ApiError(409, str(exc)) from exc
    except (FileNotFoundError, KeyError, LookupError) as exc:
        raise ApiError(404, "no such script") from exc
    spawn_writer(made["id"], made["version"])
    return scriptwriter.load_script(made["id"], Path(SCRIPTS))


# ---------------------------------------------------------------- tasks, uploads, links

def start_task(kind: str) -> dict:
    other = task_running(kind)
    if other:
        raise ApiError(409, f"a {kind} run is already going", pid=other.get("pid"))
    if kind == "research" and running_job():
        raise ApiError(409, "a reel is being played; its last step runs the research pass when one is "
                            "due, or press again once it is done")
    pid = spawn_task(kind)
    return {"ok": True, "kind": kind, "pid": pid}


def check_upload(filename: str, size: int, query: dict) -> tuple:
    """Validate an upload; returns (name, ext, meta). `query` is the parsed query string minus `filename`."""
    q = query or {}
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    ext = os.path.splitext(name)[1].lower()
    if not name or ext not in VIDEO_EXT:
        raise ApiError(400, "that is not a video file (use .mp4, .mov, .m4v, .webm or .mkv)")
    if size <= 0:
        raise ApiError(400, "no video was sent")
    if size > MAX_UPLOAD:
        raise ApiError(400, "the video is too big (300 MB at most)")
    views = None
    if q.get("views", "").strip():
        try:
            views = int(q["views"].strip())
        except ValueError as exc:
            raise ApiError(400, "views must be a whole number") from exc
    meta = {"creator": q.get("creator", ""), "views": views, "format": q.get("format", ""), "url": q.get("url", "")}
    return name, ext, meta


def upload_part() -> Path:
    Path(INPUT).mkdir(parents=True, exist_ok=True)
    return Path(INPUT) / f".upload-{os.getpid()}-{time.time_ns()}.part"


def finish_upload(part: Path, name: str, ext: str, meta: dict) -> dict:
    try:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = Path(INPUT) / f"upload-{stamp}{ext}"
        n = 1
        while dest.exists():
            n += 1
            dest = Path(INPUT) / f"upload-{stamp}-{n}{ext}"
        os.replace(part, dest)
    except OSError as exc:
        Path(part).unlink(missing_ok=True)
        raise ApiError(500, f"could not save the video: {exc}") from exc
    try:
        import runner  # noqa: PLC0415
        return runner.new_job(dest, name, meta, JOBS)
    except Exception as exc:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise ApiError(500 if isinstance(exc, ImportError) else 400,
                       f"could not set up the game for this video: {exc}") from exc


def add_links(text) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "paste at least one Instagram reel or YouTube Shorts link")
    import fetch  # noqa: PLC0415
    found = fetch.find_links(text)
    if not found:
        raise ApiError(400, "no Instagram reel link or YouTube Shorts link found in that text")
    known = {}
    for jid in job_ids():
        j = raw_job(jid) or {}
        code = (j.get("source") or {}).get("shortcode") if isinstance(j.get("source"), dict) else None
        # reels added before links existed were uploaded with their link typed in by hand
        for c in [code] + [c for _, c in fetch.find_links(str((j.get("meta") or {}).get("url") or ""))]:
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
            j = runner.new_link_job(url, code, JOBS)
        except Exception as exc:  # noqa: BLE001
            skipped.append({"url": url, "why": f"could not add it: {exc}"})
            continue
        added.append(j["id"])
    if added:
        ensure_worker()
    return {"added": added, "skipped": skipped}


# ---------------------------------------------------------------- job actions

def _job_start(jid: str) -> dict:
    j = read_job(jid)
    if j.get("status") not in ("ready", "failed", "cancelled"):
        raise ApiError(409, "this reel is already playing, queued or finished")
    raw = raw_job(jid) or {}
    is_link = isinstance(raw.get("source"), dict) and raw["source"].get("kind") == "link"
    raw["status"] = "queued" if is_link and not raw.get("video") else "waiting"
    raw["error"] = None
    raw["pid"] = None
    write_job(jid, raw)
    (Path(JOBS) / jid / "cancel").unlink(missing_ok=True)
    ensure_worker()
    return read_job(jid) or {}


def _job_refresh(jid: str) -> dict:
    raw = raw_job(jid) or {}
    if not _ig_link(raw):
        raise ApiError(400, "this reel has no Instagram link")
    if raw.get("refreshing"):
        age = _age(raw.get("refresh_started"))
        if _pid_alive(_refresh_pids.get(jid)) or (age is not None and age < REFRESH_WINDOW):
            raise ApiError(409, "Instagram is already being read for this reel")
    raw["refreshing"] = True
    raw["refresh_error"] = None
    raw["refresh_started"] = datetime.now().astimezone().isoformat(timespec="seconds")
    write_job(jid, raw)
    try:
        _refresh_pids[jid] = spawn_refresh(jid)
    except Exception as exc:  # noqa: BLE001
        raw["refreshing"] = False
        raw["refresh_error"] = f"could not start: {exc}"
        write_job(jid, raw)
    return read_job(jid) or {}


def _job_cancel(jid: str) -> dict:
    (Path(JOBS) / jid / "cancel").touch()
    return read_job(jid) or {}


def _job_discard(jid: str) -> dict:
    j = read_job(jid)
    if j.get("status") != "ready":
        raise ApiError(409, "only a reel that has not been started can be discarded")
    f = job_video(j)
    if f is not None:
        f.unlink(missing_ok=True)
    shutil.rmtree(Path(JOBS) / jid, ignore_errors=True)
    return {"ok": True}


def _need_job(jid: str) -> None:
    if not JOB_RE.match(jid or "") or read_job(jid) is None:
        raise ApiError(404, "no such job")


def job_action(jid: str, action: str) -> dict:
    _need_job(jid)
    fn = {"start": _job_start, "cancel": _job_cancel, "discard": _job_discard, "refresh": _job_refresh}.get(action)
    if fn is None:
        raise ApiError(404, "not found")
    return fn(jid)


def job_details(jid: str, body: dict) -> dict:
    _need_job(jid)
    upd = {}
    if "views" in body:
        v = body["views"]
        if isinstance(v, str):
            v = v.strip().replace(",", "")
            v = None if v == "" else (int(v) if v.isdigit() else "bad")
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
            raise ApiError(400, "views must be a whole number, 0 or more")
        upd["views"] = v
    if "creator" in body:
        c = body["creator"]
        c = "" if c is None else c
        if not isinstance(c, str) or len(c.strip()) > 60:
            raise ApiError(400, "the creator must be 60 characters or fewer")
        upd["creator"] = c.strip()
    if "url" in body:
        u = body["url"]
        u = "" if u is None else u
        if not isinstance(u, str) or (u.strip() and not re.match(r"^https?://\S+$", u.strip())):
            raise ApiError(400, "the link must start with http:// or https://")
        upd["url"] = u.strip()
    if "format" in body:
        f = body["format"]
        f = "" if f is None else f
        if not isinstance(f, str) or len(f.strip()) > 40:
            raise ApiError(400, "the type must be 40 characters or fewer")
        upd["format"] = f.strip()
    has_followers = "followers" in body
    followers = None
    if has_followers:
        fv = body["followers"]
        if isinstance(fv, str):
            fv = fv.strip().replace(",", "")
            fv = None if fv == "" else (int(fv) if fv.isdigit() else "bad")
        if fv is not None and (isinstance(fv, bool) or not isinstance(fv, int) or fv < 0):
            raise ApiError(400, "followers must be a whole number, 0 or more")
        followers = fv
    raw = raw_job(jid) or {}
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    meta.update(upd)
    raw["meta"] = meta
    write_job(jid, raw)
    creator = str(meta.get("creator") or "").strip()
    if has_followers and creator:
        import runner  # noqa: PLC0415
        runner.set_creator_followers(creator, followers, JOBS)
        runner.apply_followers(creator, JOBS)
    reel_id = raw.get("reel")
    if reel_id and REEL_RE.match(str(reel_id)):
        kw = {k: upd[k] for k in ("creator", "views", "url") if k in upd}
        if kw:
            try:
                import ledger  # noqa: PLC0415
                ledger.update_reel_info(reel_id, **kw)
            except SystemExit:
                pass   # not scored yet: the runner records the details when it scores
            try:
                sync()
            except Exception:  # noqa: BLE001
                pass
    return read_job(jid) or {}


# ---------------------------------------------------------------- files

def shot_file(reel: str, rnd: str, name: str):
    if not (REEL_RE.match(reel or "") and ROUND_RE.match(rnd or "") and FILE_RE.match(name or "")):
        return None
    run = Path(RUNS) / reel
    if _sealed(run):
        return None
    f = (run / "rounds" / f"round_{int(rnd)}" / "judge" / name).resolve()
    if Path(RUNS).resolve() not in f.parents:
        return None
    return f if f.is_file() else None


def video_file(jid: str):
    j = read_job(jid)
    if not j:
        return None
    reel_id = j.get("reel")
    if reel_id and (not REEL_RE.match(str(reel_id)) or _sealed(Path(RUNS) / str(reel_id))):
        return None
    if j.get("status") == "running" and not reel_id:
        return None
    return job_video(j)


# ---------------------------------------------------------------- genre reel finder

FINDER_DIR = None      # None = the finder's own folder; tests point it at a temp folder
SETTING_KEYS = ("search_words", "seed_instagram", "seed_youtube", "weekly_cap")


def _finder():
    import finder  # noqa: PLC0415
    return finder


def _comments_mod():
    import comments  # noqa: PLC0415
    return comments


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _need_channel(cid: str):
    f = _finder()
    ch = f.channel(cid) if isinstance(cid, str) and f.CHANNEL_RE.match(cid) else None
    if not ch:
        raise ApiError(404, "no such channel")
    return f, ch


def _finder_root(f, cid: str) -> Path:
    return Path(FINDER_DIR if FINDER_DIR is not None else f.FINDER) / cid


def _comments_state(cid: str, cand_id: str) -> str:
    f = _finder()
    p = Path(f.comments_path(cid, cand_id, finder_dir=FINDER_DIR))
    if p.exists():
        return "done"
    try:
        st = json.loads(p.with_name(p.name + ".status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "none"
    if not isinstance(st, dict):
        return "none"
    if st.get("state") == "fetching" and _pid_alive(st.get("pid")):
        return "fetching"
    return "failed"


def _comments_summary(path: Path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    return {"count": d.get("count"), "why_counts": d.get("why_counts"), "summary": d.get("summary")}


def _channel_view(f, ch: dict, profile: dict) -> dict:
    cid = ch.get("id")
    state = f.load_state(cid, finder_dir=FINDER_DIR) or {}
    settings = f.settings_of(ch)
    cands = state.get("candidates") or []
    counts = {k: sum(1 for c in cands if c.get("status", "new") == k) for k in ("new", "approved", "rejected")}
    counts["screened_out"] = len(state.get("screened_out") or {})
    defaults = ch.get("defaults") if isinstance(ch.get("defaults"), dict) else {}
    return {"id": cid, "name": ch.get("name") or cid, "language": ch.get("language"), "genre": ch.get("genre"),
            "production": defaults.get("production"),
            "settings": {k: settings.get(k) for k in SETTING_KEYS},
            "research": profile, "counts": counts, "week": f.week(state, settings),
            "last_run": state.get("last_run"), "run": f.run_status(cid, finder_dir=FINDER_DIR),
            "updated_at": state.get("updated_at")}


def finder_channels() -> list:
    f = _finder()
    profile = f.research_profile()
    return [_channel_view(f, ch, profile) for ch in f.load_channels()]


def finder_candidates(cid: str) -> dict:
    f, ch = _need_channel(cid)
    state = f.load_state(cid, finder_dir=FINDER_DIR) or {}
    cands = []
    for c in state.get("candidates") or []:
        c = dict(c)
        cand_id = c.get("id")
        path = Path(f.comments_path(cid, cand_id, finder_dir=FINDER_DIR))
        c["comments_state"] = _comments_state(cid, cand_id)
        c["comments_summary"] = _comments_summary(path) if c["comments_state"] == "done" else None
        c["thumb_url"] = (f"{PREFIX_FINDER}/{cid}/frames/{cand_id}/2"
                          if f.frame_path(cid, cand_id, 2, finder_dir=FINDER_DIR) else c.get("thumbnail"))
        cands.append(c)
    out = [{"id": k, "title": v.get("title"), "url": v.get("url"), "why": v.get("why"), "at": v.get("at")}
           for k, v in (state.get("screened_out") or {}).items() if isinstance(v, dict)]
    out.sort(key=lambda x: x.get("at") or "", reverse=True)
    return {"channel": _channel_view(f, ch, f.research_profile()), "candidates": cands, "screened_out": out[:300]}


PREFIX_FINDER = "/api/reel-study/finder"


def spawn_finder(cid: str) -> int:
    """Start `finder.py run <channel>` in the background (tests replace it)."""
    f = _finder()
    d = _finder_root(f, cid)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "run.log", "ab") as log:
        proc = subprocess.Popen([sys.executable, str(HERE / "finder.py"), "run", cid], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid


def finder_run(cid: str) -> dict:
    f, _ = _need_channel(cid)
    cur = f.run_status(cid, finder_dir=FINDER_DIR)
    if isinstance(cur, dict) and cur.get("state") == "running":
        raise ApiError(409, "the finder is already running for this channel")
    pid = spawn_finder(cid)
    run_file = _finder_root(f, cid) / "run.json"
    try:
        mine = json.loads(run_file.read_text(encoding="utf-8")).get("pid") == pid
    except (OSError, ValueError, AttributeError):
        mine = False
    if not mine:      # the child writes its own; this avoids showing the last run's result for a moment
        run_file.parent.mkdir(parents=True, exist_ok=True)
        run_file.write_text(json.dumps({"state": "running", "pid": pid, "started": _now(), "ended": None,
                                        "stage": "Starting", "progress": None, "log": [], "summary": None,
                                        "error": None}, ensure_ascii=False, indent=1), encoding="utf-8")
    return f.run_status(cid, finder_dir=FINDER_DIR) or {"state": "running", "pid": pid}


def _ids(ids) -> list:
    if (not isinstance(ids, list) or not ids or len(ids) > 50
            or not all(isinstance(i, str) and i for i in ids)):
        raise ApiError(400, "send 1 to 50 reel ids")
    return ids


def finder_approve(cid: str, ids) -> dict:
    f, _ = _need_channel(cid)
    ids = _ids(ids)
    out = f.approve(cid, ids, jobs=JOBS, finder_dir=FINDER_DIR)
    approved = {a.get("id") for a in out.get("approved") or [] if isinstance(a, dict)}
    if approved:
        state = f.load_state(cid, finder_dir=FINDER_DIR) or {}
        for c in state.get("candidates") or []:
            if c.get("id") in approved and c.get("platform") == "youtube" and c.get("url") \
                    and not Path(f.comments_path(cid, c["id"], finder_dir=FINDER_DIR)).exists():
                spawn_comments(cid, c["id"], c["url"])
        ensure_worker()
    return out


def finder_reject(cid: str, ids, undo: bool = False) -> dict:
    f, _ = _need_channel(cid)
    return f.reject(cid, _ids(ids), undo=bool(undo), finder_dir=FINDER_DIR)


def spawn_comments(cid: str, cand_id: str, url: str) -> int:
    """Start `comments.py fetch` in the background and note it in the status file (tests replace it)."""
    f = _finder()
    out = Path(f.comments_path(cid, cand_id, finder_dir=FINDER_DIR))
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out.with_name(out.name + ".log"), "ab") as log:
        proc = subprocess.Popen([sys.executable, str(HERE / "comments.py"), "fetch", url, "--out", str(out)],
                                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    out.with_name(out.name + ".status.json").write_text(
        json.dumps({"state": "fetching", "pid": proc.pid, "error": None, "at": _now()}), encoding="utf-8")
    return proc.pid


def _need_candidate(cid: str, cand_id: str):
    f, _ = _need_channel(cid)
    if not isinstance(cand_id, str) or not f.CAND_RE.match(cand_id):
        raise ApiError(404, "no such reel")
    for c in (f.load_state(cid, finder_dir=FINDER_DIR) or {}).get("candidates") or []:
        if c.get("id") == cand_id:
            return f, c
    raise ApiError(404, "no such reel")


def finder_fetch_comments(cid: str, cand_id: str) -> dict:
    f, c = _need_candidate(cid, cand_id)
    if c.get("platform") != "youtube":
        raise ApiError(400, "comments are read for YouTube Shorts only")
    if _comments_state(cid, cand_id) == "fetching":
        raise ApiError(409, "the comments are already being read")
    spawn_comments(cid, cand_id, c.get("url") or "")
    return {"state": "fetching"}


def finder_comments(cid: str, cand_id: str) -> dict:
    f, _ = _need_candidate(cid, cand_id)
    p = Path(f.comments_path(cid, cand_id, finder_dir=FINDER_DIR))
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ApiError(404, "no comments read yet") from None


def finder_frame(cid: str, cand_id: str, n: int):
    f, _ = _need_channel(cid)
    if not isinstance(cand_id, str) or not f.CAND_RE.match(cand_id) or n not in (1, 2, 3):
        return None
    return f.frame_path(cid, cand_id, n, finder_dir=FINDER_DIR)
