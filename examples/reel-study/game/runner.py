"""Plays one reel from start to finish: breakdown, deal, notes and guesses, lock, judges, score, new hypotheses.

    python runner.py start <job-id>
    python runner.py new <video> [--creator S] [--views N] [--format S] [--url S] [--start]

Every step first checks whether its output already exists, so a failed or cancelled job resumes where it stopped.
The job's state lives in jobs/<id>/job.json (see web/api.md); every Claude call is saved in jobs/<id>/calls/.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import captions  # noqa: E402
import media  # noqa: E402
import claude_call  # noqa: E402
import db  # noqa: E402
import deal  # noqa: E402
import jev_judge  # noqa: E402
import ledger  # noqa: E402

ROOT = HERE.parent
JOBS = ROOT / "jobs"
BRIEFS = HERE / "briefs"
RUNS = deal.RUNS
RULEBOOK = ledger.RULEBOOK
WORKERS = 8
MAX_ATTEMPTS = 3
JEV = jev_judge.judge_round  # tests replace it: JEV(round_dir, hook, ended, out_dir) -> {"usage_tokens", ...}
SURE = 0.8  # a Jev probability above this (or below 1 - this) needs no second opinion
JEV_PRICE_PER_MTOK = 0.042
CALL = claude_call.ask  # tests replace it: CALL(blocks, schema) -> {"data", "seconds", "model", "cost_usd", "usage"}

STAGES = [("fetch", "Downloading the reel and its stats"), ("breakdown", "Breaking the reel down"), ("deal", "Locking the reel away"),
          ("notes", "Note-taker writes notes for the hook round"), ("guesses", "Guessing every round"),
          ("lock", "Fingerprinting the guesses and unlocking the reel"), ("judges", "Judging every round (Jev; Opus re-checks the claims Jev is unsure of)"),
          ("anatomy", "Taking the whole reel apart (this also names its format)"),
          ("media", "Measuring how it sounds, is voiced and moves"),
          ("advice", "Does it teach content creation? (Jev) If so, noting its advice"),
          ("score", "Scoring and moving the beliefs"), ("propose", "New hypotheses from this reel (off: research passes make them)"),
          ("research", "Research pass across all reels (every 5 reels)")]


class Cancelled(Exception):
    pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- breakdown

def run_breakdown(video: Path, out_dir: Path) -> Path:
    p = subprocess.run([sys.executable, str(ROOT / "breakdown.py"), str(video), "--out", str(out_dir)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        failed = [ln.strip() for ln in (p.stdout or "").splitlines() if ln.startswith("❌")]
        raise RuntimeError("breakdown failed: " + ("; ".join(failed) if failed
                                                   else ((p.stdout or "") + (p.stderr or ""))[-600:]))
    m = re.search(r"Run folder: (.+)", p.stdout)
    if not m:
        raise RuntimeError("breakdown printed no run folder: " + p.stdout[-600:])
    return Path(m.group(1).strip())


# ---------------------------------------------------------------- estimate and new job

def estimate(duration: float) -> dict:
    rounds = len(deal.build_pieces([], [], float(duration))) - 1
    # notes, guesses, at most one Opus re-check per round, proposer, anatomy (a research pass every 5 reels is extra)
    calls = 1 + 2 * (rounds + 1) + (rounds + 1) + 1 + 1
    return {"rounds": rounds, "calls": calls, "minutes": math.ceil(calls / 8),
            "jev_requests": 2 * (rounds + 1)}


def _probe_duration(video: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError as exc:
        raise ValueError(f"cannot read the length of {video}: {p.stderr[-200:]}") from exc


def _stage_list(rounds: int) -> list[dict]:
    totals = {"fetch": 1, "breakdown": 1, "deal": 1, "notes": 1, "guesses": 2 * (rounds + 1), "lock": 1,
              "judges": rounds + 1, "score": 1, "propose": 1, "anatomy": 1, "media": 1, "advice": 1, "research": 1}
    return [{"key": k, "label": label, "status": "pending", "done": 0, "total": totals[k],
             "started": None, "ended": None} for k, label in STAGES]


def _make_job_dir(jobs: Path) -> str:
    jobs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    job_id, n = f"job-{stamp}", 1
    while (jobs / job_id).exists():
        n += 1
        job_id = f"job-{stamp}-{n}"
    (jobs / job_id).mkdir()
    return job_id


def _write_job(jobs: Path, data: dict) -> None:
    tmp = jobs / data["id"] / "job.json.tmp"
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, jobs / data["id"] / "job.json")


def new_link_job(url: str, code: str, jobs: Path = JOBS, extra: dict | None = None) -> dict:
    """A queued job for an Instagram or YouTube link; the queue worker downloads the reel (fetch_job) and plays it.
    `extra` is merged into the job's source (platform, channel, finder id, a prefetched comments file...)."""
    jobs = Path(jobs)
    job_id = _make_job_dir(jobs)
    data = {"id": job_id, "created": _now(), "status": "queued",
            "source": {"kind": "link", "url": url, "shortcode": code, **(extra or {})},
            "video": None, "meta": {"creator": "", "views": None, "format": "auto", "url": url},
            "estimate": None, "reel": None, "pid": None, "stage": None, "stages": _stage_list(0),
            "rounds": [], "log": [], "error": None, "result": None, "calls_made": 0, "cost_usd": 0.0,
            "jev_requests": 0, "jev_tokens": 0, "jev_cost_usd": 0.0}
    _write_job(jobs, data)
    return data


# ---------------------------------------------------------------- instagram stats

def _derive(meta: dict, fetched_at: str, followers: int | None) -> dict:
    views = meta.get("views")
    age = None
    try:
        age = round((datetime.fromisoformat(fetched_at) - datetime.fromisoformat(meta["posted_at"])).total_seconds()
                    / 86400, 1)
    except (KeyError, TypeError, ValueError):
        pass

    def rate(n):
        return round(n / views * 1000, 1) if views and n is not None else None
    return {"age_days": age,
            "views_per_day": int(views / max(age, 1)) if views and age is not None else None,
            "share_rate": rate(meta.get("shares")), "like_rate": rate(meta.get("likes")),
            "comment_rate": rate(meta.get("comments")), "followers": followers,
            "views_per_follower": round(views / followers, 2) if views and followers else None,
            "stats_fetched_at": fetched_at}


def _full_meta(m: dict, caption: str, fmt: str, url: str, fetched_at: str, followers: int | None) -> dict:
    out = {k: v for k, v in m.items() if k not in ("caption", "url", "format")}
    out["creator"] = out.get("creator") or ""
    out["creator_name"] = out.get("creator_name") or ""
    out.update(_derive(out, fetched_at, followers))
    out.update({"caption": caption, "format": fmt, "url": url})
    return out


def _snapshot(meta: dict) -> dict:
    return {"fetched_at": meta.get("stats_fetched_at"), **{k: meta.get(k) for k in
            ("views", "likes", "comments", "shares", "reposts", "followers")}}


def _save_raw(jobs: Path, job_id: str, raw: dict | None) -> None:
    if not raw:
        return
    folder = Path(jobs) / job_id / "instagram"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"media-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(raw, indent=1, ensure_ascii=False), encoding="utf-8")


def _creators(jobs: Path) -> dict:
    try:
        d = json.loads((Path(jobs) / "creators.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def creator_followers(handle: str | None, jobs: Path = JOBS) -> int | None:
    n = (_creators(jobs).get((handle or "").lstrip("@").lower()) or {}).get("followers")
    return n if isinstance(n, int) and not isinstance(n, bool) else None


def set_creator_followers(handle: str, n: int, jobs: Path = JOBS) -> None:
    jobs = Path(jobs)
    jobs.mkdir(parents=True, exist_ok=True)
    data = _creators(jobs)
    data[(handle or "").lstrip("@").lower()] = {"followers": n, "set_at": _now()}
    tmp = jobs / "creators.json.tmp"
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, jobs / "creators.json")


def apply_followers(handle: str, jobs: Path = JOBS) -> int:
    """Recompute followers and views_per_follower in every job of this creator; returns how many changed."""
    jobs, key, n, changed = Path(jobs), (handle or "").lstrip("@").lower(), None, 0
    n = creator_followers(key, jobs)
    for f in sorted(jobs.glob("*/job.json")):
        try:
            job = Job(jobs, f.parent.name)
        except (OSError, ValueError):
            continue
        meta = job.data.get("meta") or {}
        if (meta.get("creator") or "").lstrip("@").lower() != key:
            continue

        def upd(d, n=n):
            m = d["meta"]
            m["followers"] = n
            v = m.get("views")
            m["views_per_follower"] = round(v / n, 2) if v and n else None
        job.change(upd)   # re-reads nothing: Job loaded the file a moment ago and writes it back atomically
        changed += 1
    return changed


def refresh_job(job_id: str, jobs: Path = JOBS) -> dict:
    """Read the media details again (no download) and keep the new numbers; never raises."""
    import tempfile  # noqa: PLC0415

    import fetch  # noqa: PLC0415
    job = Job(jobs, job_id)
    src = job.data.get("source") or {}
    url = src.get("url") if src.get("kind") == "link" or src.get("url") else None
    links = fetch.find_links(url or (job.data.get("meta") or {}).get("url") or "")
    job.change(lambda d: d.update(refreshing=True, refresh_error=None))
    try:
        if not links:
            raise ValueError("this job has no reel link")
        link, code = (url, src.get("shortcode")) if url and src.get("shortcode") else links[0]
        if not link:
            link, code = links[0]
        with tempfile.TemporaryDirectory(prefix="reel-refresh-") as tmp:
            res = fetch.fetch_reel(link, code, Path(tmp), download=False)
        if not res.get("raw") and fetch.platform(link) == "instagram":
            raise ValueError("Instagram's media details were not in the response")
        m, fetched = res["meta"], _now()
        followers = creator_followers(m.get("creator"), jobs)
        _save_raw(jobs, job_id, res.get("raw"))
        old = job.data.get("meta") or {}

        def upd(d):
            d["meta"] = _full_meta(m, m.get("caption") or old.get("caption") or "", old.get("format") or "auto",
                                   old.get("url") or link, fetched, followers)
            d.setdefault("stats_history", []).append(_snapshot(d["meta"]))
        job.change(upd)
        job.log(f"Refreshed: @{m.get('creator') or '?'}, {m.get('views')} views, {m.get('likes')} likes, "
                f"{m.get('shares')} shares")
        reel = job.data.get("reel")
        if reel and any(r.get("id") == reel for r in ledger.load_rulebook().get("reels", [])):
            try:
                ledger.update_reel_info(reel, creator=m.get("creator") or None, views=m.get("views"))
            except SystemExit:
                job.log("The scored reel's record was not updated")
            try:
                db.sync()
            except Exception as exc:  # noqa: BLE001
                job.log(f"Database sync failed: {exc}")
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        job.change(lambda d: d.update(refresh_error=msg))
        job.log(f"Refresh failed: {msg}")
    finally:
        job.change(lambda d: d.update(refreshing=False))
    return job.data


def fetch_job(job_id: str, jobs: Path = JOBS, input_dir: Path | None = None) -> dict:
    """Download a queued link job's reel and its details; the job becomes waiting (or failed)."""
    import fetch  # noqa: PLC0415
    job = Job(jobs, job_id)
    src = job.get("source") or {}
    input_dir = Path(input_dir) if input_dir else ROOT / "input"

    def start(d):
        d["error"] = None
        s = next((x for x in d["stages"] if x["key"] == "fetch"), None)
        if s:
            s["status"], s["started"], s["ended"] = "running", _now(), None
        d["stage"] = "fetch"
    job.change(start)
    try:
        res = fetch.fetch_reel(src["url"], src["shortcode"], input_dir)
        file = Path(res["file"]).resolve()
        duration = _probe_duration(file)
        try:
            rel = str(file.relative_to(Path(ROOT).resolve()))
        except ValueError:
            rel = str(file)
        m = res["meta"]
        est = estimate(duration)
        fetched = _now()
        followers = creator_followers(m.get("creator"), jobs)
        _save_raw(jobs, job_id, res.get("raw"))

        def ok(d):
            d["video"] = {"original_name": file.name, "file": rel, "size": file.stat().st_size,
                          "duration": round(duration, 2)}
            d["estimate"] = est
            d["meta"] = _full_meta(m, m.get("caption") or "", "auto", m.get("url") or src["url"], fetched, followers)
            d.setdefault("stats_history", []).append(_snapshot(d["meta"]))
            d["status"] = "waiting"
            d["stage"] = None
            for s in d["stages"]:
                if s["key"] == "fetch":
                    s["status"], s["done"], s["ended"] = "done", s["total"], _now()
        job.change(ok)
        mins, secs = divmod(int(round(duration)), 60)
        counts = [f"{m[k]:,} {k}" for k in ("views", "likes", "comments", "shares") if isinstance(m.get(k), int)]
        job.log(f"Downloaded: @{m.get('creator') or '?'}, {', '.join(counts + [f'{mins}:{secs:02d}'])}")
    except (fetch.FetchError, ValueError) as exc:
        msg = str(exc)

        def bad(d):
            d["status"] = "failed"
            d["error"] = msg
            d["stage"] = None
            for s in d["stages"]:
                if s["key"] == "fetch":
                    s["status"] = "failed"
        job.change(bad)
        job.log(f"Failed: {msg}")
    return job.data


def new_job(video: Path, original_name: str, meta: dict, jobs: Path = JOBS) -> dict:
    video = Path(video).resolve()
    duration = _probe_duration(video)
    jobs = Path(jobs)
    job_id = _make_job_dir(jobs)
    try:
        rel = str(video.relative_to(ROOT.resolve()))
    except ValueError:
        rel = str(video)
    est = estimate(duration)
    stages = _stage_list(est["rounds"])
    stages[0].update(status="done", done=1)
    data = {"id": job_id, "created": _now(), "status": "ready", "source": {"kind": "upload"},
            "video": {"original_name": original_name, "file": rel, "size": video.stat().st_size,
                      "duration": round(duration, 2)},
            "meta": {"creator": meta.get("creator") or "", "views": meta.get("views"),
                     "format": meta.get("format") or "", "url": meta.get("url") or ""},
            "estimate": est, "reel": None, "pid": None, "stage": None, "stages": stages,
            "rounds": [], "log": [], "error": None, "result": None, "calls_made": 0, "cost_usd": 0.0,
            "jev_requests": 0, "jev_tokens": 0, "jev_cost_usd": 0.0}
    _write_job(jobs, data)
    return data


# ---------------------------------------------------------------- job state

class Job:
    def __init__(self, jobs: Path, job_id: str):
        self.dir = Path(jobs) / job_id
        self.path = self.dir / "job.json"
        self.lock = threading.Lock()
        self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        tmp = self.dir / "job.json.tmp"
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def change(self, fn) -> None:
        with self.lock:
            fn(self.data)
            self._save()

    def get(self, key):
        with self.lock:
            return self.data[key]

    def log(self, text: str) -> None:
        def f(d):
            d["log"].append({"t": _now(), "text": text})
            del d["log"][:-200]
        self.change(f)

    def stage(self, key: str) -> dict:
        return next(s for s in self.data["stages"] if s["key"] == key)

    def stage_status(self, key: str) -> str:
        with self.lock:
            s = next((x for x in self.data["stages"] if x["key"] == key), None)
            return s["status"] if s else "done"   # old jobs have no fetch stage

    def stage_start(self, key: str, done: int | None = None) -> None:
        def f(d):
            s = self.stage(key)
            s["status"] = "running"
            s["started"] = s["started"] or _now()
            s["ended"] = None
            if done is not None:
                s["done"] = done
            d["stage"] = key
        self.change(f)

    def stage_progress(self, key: str, add: int = 1) -> None:
        def f(d):
            s = self.stage(key)
            s["done"] = min(s["total"], s["done"] + add)
        self.change(f)

    def stage_done(self, key: str) -> None:
        def f(d):
            s = self.stage(key)
            s["status"] = "done"
            s["done"] = s["total"]
            s["ended"] = _now()
            running = [x["key"] for x in d["stages"] if x["status"] == "running"]
            d["stage"] = running[-1] if running else None
        self.change(f)

    def round_set(self, k: int, **kw) -> None:
        def f(d):
            next(r for r in d["rounds"] if r["round"] == k).update(kw)
        self.change(f)

    def add_call(self, res: dict) -> None:
        def f(d):
            d["calls_made"] += 1
            d["cost_usd"] = round(d["cost_usd"] + float(res.get("cost_usd") or 0.0), 6)
        self.change(f)

    def add_jev(self, res: dict) -> None:
        def f(d):
            tokens = int(res.get("usage_tokens") or 0)
            d["jev_requests"] = d.get("jev_requests", 0) + int(res.get("requests") or 0)
            d["jev_tokens"] = d.get("jev_tokens", 0) + tokens
            d["jev_cost_usd"] = round(d.get("jev_cost_usd", 0.0) + tokens * JEV_PRICE_PER_MTOK / 1e6, 6)
        self.change(f)

    def cancel_requested(self) -> bool:
        return (self.dir / "cancel").exists()


# ---------------------------------------------------------------- briefs and blocks

PREFIXES = ("BOOK ONLY:", "ROUND ONLY:", "HOOK ONLY:")


def render_brief(name: str, keep: set[str] = frozenset()) -> str:
    """The text under the first '---' line of a brief; paragraphs with a prefix in `keep` stay (prefix stripped),
    other prefixed paragraphs are dropped."""
    src = (BRIEFS / name).read_text(encoding="utf-8")
    body = src.split("\n---\n", 1)[1].strip()
    out = []
    for para in re.split(r"\n\s*\n", body):
        pref = next((p for p in PREFIXES if para.startswith(p)), None)
        if pref:
            if pref not in keep:
                continue
            para = para[len(pref):].strip()
        out.append(para)
    return "\n\n".join(out) + "\n"


def _text(s: str) -> dict:
    return {"type": "text", "text": s}


def _shot_key(p: Path) -> int:
    m = re.search(r"_(\d+)m(\d+)s", p.name)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _shot_blocks(folder: Path, prefix: str, files_read: list[str]) -> list[dict]:
    blocks = []
    for p in sorted(Path(folder).glob(f"{prefix}_*.jpg"), key=_shot_key):
        t = _shot_key(p)
        blocks += [_text(f"{p.name} ({deal.mmss(t)}):"), {"type": "image", "path": str(p)}]
        files_read.append(p.name)
    return blocks


def _dump(path: Path, data: object) -> None:
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def ask_checked(job: Job, label: str, blocks: list[dict], schema: dict, validate, give_up: str = "raise") -> dict:
    """Call, validate, retry up to MAX_ATTEMPTS with the problems appended; save calls/<label>.json.
    give_up="return" hands back the last answer instead of raising when it is still wrong (the caller filters it)."""
    extra: list[dict] = []
    attempts = 0
    total_seconds = 0.0
    while True:
        attempts += 1
        res = CALL(blocks + extra, schema)
        job.add_call(res)
        total_seconds += float(res.get("seconds") or 0.0)
        problems = validate(res["data"])
        if not problems:
            break
        if attempts >= MAX_ATTEMPTS:
            if give_up == "return":
                break
            raise RuntimeError(f"{label}: the answer was still wrong after {attempts} tries: " + "; ".join(problems))
        extra = [_text("Your last answer had these problems; fix them:\n" + "\n".join(f"- {p}" for p in problems))]
    calls = job.dir / "calls"
    calls.mkdir(exist_ok=True)
    _dump(calls / f"{label}.json", {
        "label": label,
        "prompt_text": "\n\n".join(b["text"] for b in blocks if b["type"] == "text"),
        "images": [Path(b["path"]).name for b in blocks if b["type"] == "image"],
        "answer": res["data"], "seconds": round(total_seconds, 2), "model": res.get("model"),
        "cost_usd": res.get("cost_usd") or 0.0, "attempts": attempts})
    return res["data"]


# ---------------------------------------------------------------- schemas

def _s(**kw) -> dict:
    return {"type": "string", **kw}


def guess_schema(rule_ids: list[str] | None, twin: bool) -> dict:
    cand = {"type": "object", "additionalProperties": False,
            "required": ["confidence", "said", "job", "job_note", "shown", "on_screen_text", "change", "ends"],
            "properties": {"confidence": {"type": "integer", "minimum": 1, "maximum": 100}, "said": _s(),
                           "job": {"type": "string", "enum": list(deal.JOBS)}, "job_note": _s(), "shown": _s(),
                           "on_screen_text": _s(), "change": _s(), "ends": {"type": "boolean"}}}
    rid = _s(enum=list(rule_ids)) if (rule_ids and not twin) else _s()
    rules = {"type": "array", "maxItems": 0 if twin else 8,
             "items": {"type": "object", "additionalProperties": False, "required": ["id", "claim", "follows"],
                       "properties": {"id": rid, "claim": _s(), "follows": {"type": "boolean"}}}}
    return {"type": "object", "additionalProperties": False,
            "required": ["candidates", "reasoning", "rules_used", "files_opened"],
            "properties": {"candidates": {"type": "array", "minItems": 1, "maxItems": 3, "items": cand},
                           "reasoning": _s(), "rules_used": rules,
                           "files_opened": {"type": "array", "items": _s()}}}


BRIEF_SCHEMA = {"type": "object", "additionalProperties": False,
                "required": ["subject", "format", "length_seconds", "on_screen", "delivers", "ending"],
                "properties": {"subject": _s(), "format": _s(), "length_seconds": {"type": "number"},
                               "on_screen": _s(), "delivers": {"type": "array", "minItems": 2, "maxItems": 8,
                                                              "items": _s()},
                               "ending": _s()}}


def claims_schema(ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False,
            "required": ["id", "inverted", "came_true", "twin_had_it", "why"],
            "properties": {"id": _s(enum=list(ids)), "inverted": {"type": "boolean"},
                           "came_true": {"type": "string", "enum": ["yes", "no", "cannot_tell"]},
                           "twin_had_it": {"type": "boolean"}, "why": _s()}}
    return {"type": "object", "additionalProperties": False, "required": ["claims"],
            "properties": {"claims": {"type": "array", "items": item}}}


def proposals_schema(limit: int) -> dict:
    item = {"type": "object", "additionalProperties": False, "required": ["statement", "applies_to", "source"],
            "properties": {"statement": _s(), "applies_to": _s(), "source": _s()}}
    return {"type": "object", "additionalProperties": False, "required": ["proposals"],
            "properties": {"proposals": {"type": "array", "maxItems": limit, "items": item}}}


# ---------------------------------------------------------------- validators

def _v2_problems(data: object, ids: list[str]) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        return ["the answer must be an object with a 'claims' list"]
    got = [c.get("id") if isinstance(c, dict) else None for c in data["claims"]]
    if got != ids:
        return [f"claims must have the ids {ids} in this order (you gave {got})"]
    problems = []
    for c in data["claims"]:
        if c.get("came_true") not in ("yes", "no", "cannot_tell"):
            problems.append(f"{c['id']}: came_true must be yes, no or cannot_tell")
        if not isinstance(c.get("inverted"), bool) or not isinstance(c.get("twin_had_it"), bool):
            problems.append(f"{c['id']}: inverted and twin_had_it must be true or false")
    return problems


QUOTE_RUN = 5   # this many words in a row from the reel's own transcript make a belief a quote of its reel
                # (5, not 4: on reels 1-5 it caught every belief tied to its reel and none of the general ones)


def _words_of(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", (text or "").lower().replace("’", "'"))


COMMON = set("""a an the and or but so if then than that this these those it its it's is are was were be been being
am i you he she we they me him her us them my your his our their to of in on at by for with from as into out up down
over about just very can could will would should do does did done have has had not no yes there here what which who how
when where why all any some each every one two can't don't won't isn't aren't i'm you're it'll i'll""".split())


def quoted_runs(statement: str, transcript: list[str], n: int = QUOTE_RUN) -> list[str]:
    """Runs of n or more words of the statement that appear word for word in the reel's transcript. A run made of
    everyday words with fewer than two others ("and it can be fixed") is a common phrase, not a quote."""
    grams = {tuple(transcript[i:i + n]) for i in range(len(transcript) - n + 1)}
    words = _words_of(statement)
    runs = {" ".join(words[i:i + n]) for i in range(len(words) - n + 1) if tuple(words[i:i + n]) in grams}
    return sorted(r for r in runs if sum(w not in COMMON for w in r.split()) >= 2)


def _one_proposal_problems(p: object, i: int, transcript: list[str], creator: str) -> list[str]:
    if not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k].strip()
                                         for k in ("statement", "applies_to", "source")):
        return [f"proposal {i} needs a statement, applies_to and source, all non-empty strings"]
    out = []
    runs = quoted_runs(p["statement"], transcript)
    if runs:
        out.append(f"proposal {i} quotes this reel ('{runs[0]}'); a belief must hold for other creators' reels: "
                   "describe the pattern in general words, with placeholders like [the promise] or [the product], "
                   "never this reel's own lines")
    who = (creator or "").strip().lower().lstrip("@")
    if who and len(who) > 2 and who in p["statement"].lower():
        out.append(f"proposal {i} names this reel's creator; state it for any creator")
    return out


def _proposal_problems(data: object, limit: int, transcript: list[str] | None = None, creator: str = "") -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("proposals"), list):
        return ["the answer must be an object with a 'proposals' list"]
    problems = []
    if len(data["proposals"]) > limit:
        problems.append(f"at most {limit} proposals")
    for i, p in enumerate(data["proposals"], 1):
        problems += _one_proposal_problems(p, i, transcript or [], creator)
    return problems


# ---------------------------------------------------------------- the steps

def _plan_rounds(breakdown: Path) -> list[dict]:
    tr = _load(breakdown / "transcript.json")
    frames = _load(breakdown / "frames" / "index.json")
    pieces = deal.build_pieces(tr.get("words", []), frames, float(tr["duration"]))
    plan = deal.round_plan(len(pieces))
    base = {"book": "pending", "twin": "pending", "judge": "pending", "book_said": None, "twin_said": None,
            "actual_said": None, "book_total": None, "twin_total": None, "lead": None}
    rounds = [{"round": 0, "hook": True, "t0": 0.0, "t1": pieces[0]["t1"], **base}]
    for r in plan:
        p = pieces[r["predict"]]
        rounds.append({"round": r["round"], "hook": False, "t0": p["t0"], "t1": p["t1"], **base})
    return rounds


def _top(guess: dict) -> dict:
    return max(guess["candidates"], key=lambda c: c["confidence"])


def _guess_blocks(tdir: Path, meta: dict, hook: bool, with_book: bool, files_read: list[str]) -> list[dict]:
    brief = render_brief("hook_guesser.md" if hook else "guesser.md", {"BOOK ONLY:"} if with_book else set())
    files_read.append("brief.md")
    seen = (tdir / "seen.md").read_text(encoding="utf-8")
    files_read.append("seen.md")
    blocks = [_text(brief), _text(("## The notes\n" if hook else "## What you have seen\n") + seen)]
    if with_book:
        blocks.append(_text("## The rulebook\n" + (tdir / "rulebook.md").read_text(encoding="utf-8")))
        files_read.append("rulebook.md")
    if not hook:
        blocks += _shot_blocks(tdir, "shot", files_read)
    return blocks


def _ensure_hook_tables(job: Job, run: Path, state: dict, book: dict, reel: str) -> None:
    if state.get("hook_tables"):
        return
    exclude = [e["id"] for e in ledger.active_entries(book) if e.get("born_from") != reel]
    tables = deal.build_hook_tables(run, Path(state["briefer"]), ledger.guesser_view(book, exclude_born_from=reel),
                                    exclude)
    state["hook_tables"] = tables
    _dump(job.dir / "tables.json", state)


def _stage_guesses(job: Job, run: Path, state: dict, book: dict, reel: str) -> bool:
    """Notes and every guess in one pool. Returns True when cancelled."""
    abort = threading.Event()
    cancelled = threading.Event()
    futs: list = []
    flock = threading.Lock()
    briefer = Path(state["briefer"])

    def alive() -> bool:
        if job.cancel_requested():
            cancelled.set()
        return not abort.is_set() and not cancelled.is_set()

    def finish_guess(k: int, who: str, data: dict) -> None:
        job.round_set(k, **{who: "done", f"{who}_said": _top(data)["said"]})
        job.stage_progress("guesses")
        name = "with the rulebook" if who == "book" else "without it"
        job.log(f"Round {k}, {name}: guessed")

    def guess(t: dict) -> None:
        if not alive():
            return
        tdir = Path(t["path"])
        if (tdir / "guess.json").exists():
            return
        meta = _load(tdir / "table.json")
        k, who = t["round"], t["guesser"]
        hook, with_book = k == 0, who == "book"
        rule_ids = meta.get("rule_ids", [])
        job.round_set(k, **{who: "running"})
        files_read: list[str] = []
        blocks = _guess_blocks(tdir, meta, hook, with_book, files_read)
        schema = guess_schema(rule_ids, twin=not with_book)
        data = ask_checked(job, f"r{k:02d}-{who}", blocks, schema,
                           lambda d: deal.validate_guess(d, who, set(rule_ids)))
        _dump(tdir / "guess.json", data)
        _dump(tdir / "audit.json", {"mode": "runner", "tool_calls": [], "outside_its_folder": [],
                                    "files_read": files_read})
        finish_guess(k, who, data)

    def submit(fn, *args) -> None:
        with flock:
            futs.append(ex.submit(guess_task, fn, *args))

    def guess_task(fn, *args) -> None:
        try:
            fn(*args)
        except BaseException:
            abort.set()
            raise

    def notes() -> None:
        if not alive():
            return
        if not (briefer / "brief_of_reel.json").exists():
            files_read = ["brief.md", "body.md"]
            blocks = [_text(render_brief("briefer.md")),
                      _text("## The words after the opening\n" + (briefer / "body.md").read_text(encoding="utf-8"))]
            blocks += _shot_blocks(briefer, "shot", files_read)
            data = ask_checked(job, "briefer", blocks, BRIEF_SCHEMA, deal.validate_brief)
            _dump(briefer / "brief_of_reel.json", data)
            _dump(briefer / "audit.json", {"mode": "runner", "tool_calls": [], "outside_its_folder": [],
                                           "files_read": files_read})
        job.stage_done("notes")
        job.log("Note-taker: notes for the hook round written")
        build_and_submit_hooks()

    def build_and_submit_hooks() -> None:
        if not alive():
            return
        _ensure_hook_tables(job, run, state, book, reel)
        for t in state["hook_tables"]:
            submit(guess, t)

    ex = ThreadPoolExecutor(WORKERS)
    try:
        # progress on resume
        existing = 0
        for t in state["tables"] + state.get("hook_tables", []):
            gp = Path(t["path"]) / "guess.json"
            if gp.exists():
                existing += 1
                data = _load(gp)
                job.round_set(t["round"], **{t["guesser"]: "done", f"{t['guesser']}_said": _top(data)["said"]})
        job.stage_start("guesses", done=existing)
        if job.stage_status("notes") != "done":
            job.stage_start("notes")
            submit(notes)
        else:
            build_and_submit_hooks()
        for t in state["tables"]:
            if alive():
                submit(guess, t)
        while True:
            with flock:
                pending = [f for f in futs if not f.done()]
            if not pending:
                break
            wait(pending)
        for f in futs:
            f.result()
    finally:
        ex.shutdown(wait=True)
    return cancelled.is_set() or job.cancel_requested()


def _round_totals(run: Path, k: int) -> dict:
    rdir = run / "rounds" / f"round_{k}"
    ab = _load(rdir / "ab.json")
    v1 = _load(rdir / "judge" / "verdict_1.json")
    guesses = {"book": _load(rdir / "guess_book.json"), "twin": _load(rdir / "guess_twin.json")}
    out = {}
    for letter in ("A", "B"):
        who = ab[letter]
        cl = ledger.closeness(v1[letter], [c["confidence"] for c in guesses[who]["candidates"]])
        out[who] = cl["expected"]["total"]
    return {"book_total": out["book"], "twin_total": out["twin"], "lead": round(out["book"] - out["twin"], 2)}


def _unsure_ids(claims: list[dict]) -> list[str]:
    """Claims where Jev's probabilities sit in the doubtful middle; claims without them count as sure."""
    out = []
    for c in claims:
        pt = c.get("p_true")
        unsure = isinstance(pt, dict) and bool(pt) and max(pt.values()) < SURE
        for key in ("p_other", "p_inverted"):
            v = c.get(key)
            if isinstance(v, (int, float)) and 1 - SURE < v < SURE:
                unsure = True
        if unsure:
            out.append(c["id"])
    return out


def _stage_judges(job: Job, run: Path) -> bool:
    pieces = _load(run / "vault" / "pieces.json")["pieces"]
    rounds = [r["round"] for r in job.get("rounds")]
    abort = threading.Event()
    cancelled = threading.Event()

    def alive() -> bool:
        if job.cancel_requested():
            cancelled.set()
        return not abort.is_set() and not cancelled.is_set()

    def judge(k: int) -> None:
        if not alive():
            return
        rdir = run / "rounds" / f"round_{k}"
        jdir = rdir / "judge"
        hook = k == 0
        v1p, v2p = jdir / "verdict_1.json", jdir / "verdict_2.json"
        files_read: list[str] = []
        if not (v1p.exists() and v2p.exists()):
            job.round_set(k, judge="running")
            result = JEV(rdir, hook=(k == 0), ended=bool(pieces[k].get("ends_reel")), out_dir=jdir)
            job.add_jev(result)
            files_read += ["seen.md", "guess_A.json", "guess_B.json"]
        v2 = _load(v2p)
        claims_all = v2.get("claims", [])
        if not v2.get("rechecked"):
            job.round_set(k, judge="running")
            unsure = _unsure_ids(claims_all)
            if unsure:
                actual = (jdir / "actual.md").read_text(encoding="utf-8")
                claims_doc = _load(jdir / "claims.json")
                claims = [c for c in claims_doc.get("claims", []) if c["id"] in unsure]
                ids = [c["id"] for c in claims]
                blocks = [_text(render_brief("judge_claims.md")),
                          _text("## What really came next\n" + actual)]
                files_read += ["brief.md", "actual.md"]
                blocks += _shot_blocks(jdir, "actual", files_read)
                blocks.append(_text("## The claims\n" + json.dumps(claims, indent=2, ensure_ascii=False)))
                blocks.append(_text("## The other player's top guess\n" + json.dumps(
                    claims_doc.get("other_guessers_top_guess"), indent=2, ensure_ascii=False)))
                files_read.append("claims.json")
                data = ask_checked(job, f"r{k:02d}-claims", blocks, claims_schema(ids),
                                   lambda d: _v2_problems(d, ids))
                answers = {c["id"]: c for c in data["claims"]}
            else:
                ids, answers = [], {}
            for c in claims_all:
                if c["id"] in answers:
                    a = answers[c["id"]]
                    c["came_true"], c["twin_had_it"], c["inverted"] = a["came_true"], a["twin_had_it"], a["inverted"]
                    c["why"] = f"Opus (Jev was unsure: {c.get('why', '')}): {a['why']}"
                    c["judged_by"] = "opus"
                else:
                    c["judged_by"] = "jev"
            v2["claims"] = claims_all
            v2["rechecked"] = True
            v2["rechecked_ids"] = ids
            _dump(v2p, v2)
            who = f"Round {k}" if not hook else "The opening"
            if ids:
                job.log(f"{who} judged by Jev; Opus re-checked {len(ids)} of {len(claims_all)} claims")
            else:
                job.log(f"{who} judged by Jev; all {len(claims_all)} claims were clear")
        if files_read:
            prior = []
            if (jdir / "audit.json").exists():
                prior = _load(jdir / "audit.json").get("files_read", [])
            merged = prior + [f for f in files_read if f not in prior]
            _dump(jdir / "audit.json", {"mode": "runner", "tool_calls": [], "outside_its_folder": [],
                                        "files_read": merged})
        tot = _round_totals(run, k)
        job.round_set(k, judge="done", actual_said=pieces[k]["said"], **tot)
        job.stage_progress("judges")
        if hook:
            job.log(f"Round {k} judged (the opening): with the rulebook {tot['book_total']:.2f}, "
                    f"without it {tot['twin_total']:.2f}")
        else:
            job.log(f"Round {k} judged: with the rulebook {tot['book_total']:.2f}, without it {tot['twin_total']:.2f}")

    def judge_task(k: int) -> None:
        try:
            judge(k)
        except BaseException:
            abort.set()
            raise

    with ThreadPoolExecutor(WORKERS) as ex:
        futs = [ex.submit(judge_task, k) for k in rounds]
        wait(futs)
    for f in futs:
        f.result()
    return cancelled.is_set() or job.cancel_requested()


def _rounds_digest(job: Job, run: Path) -> str:
    pieces = _load(run / "vault" / "pieces.json")["pieces"]
    out = []
    for r in job.get("rounds"):
        k = r["round"]
        rdir = run / "rounds" / f"round_{k}"
        ab = _load(rdir / "ab.json")
        v1 = _load(rdir / "judge" / "verdict_1.json")
        letter = {v: key for key, v in ab.items()}
        span = f"{deal.mmss(r['t0'])}-{deal.mmss(r['t1'])}"
        lines = [f"### The opening ({span})" if k == 0 else f"### Round {k} ({span})",
                 f'- Really said: "{pieces[k]["said"]}"',
                 f"- What these seconds did: {(v1.get('actual') or {}).get('job', '')}"]
        for who, name in (("book", "with"), ("twin", "without")):
            g = _load(rdir / f"guess_{who}.json")
            top = _top(g)
            sc = v1[letter[who]][g["candidates"].index(top)]
            lines.append(
                f'- Player {name} the rulebook, top guess: "{top["said"]}" (shown: {top["shown"]}; on screen: '
                f'"{top["on_screen_text"]}") \u2014 ' + ", ".join(f"{layer} {float(sc[layer]):.1f}" for layer in ledger.LAYERS)
                + " of 3")
        for text in v1.get("both_missed", []):
            lines.append(f"- Neither player saw coming: {text}")
        for text in v1.get(f"only_{letter['book']}_got", []):
            lines.append(f"- Only the player with the rulebook got: {text}")
        for text in v1.get(f"only_{letter['twin']}_got", []):
            lines.append(f"- Only the player without the rulebook got: {text}")
        out.append("\n".join(lines))
    return "\n\n".join(out)


def _stage_propose(job: Job, run: Path, state: dict, reel: str, rulebook: Path) -> None:
    book = ledger.load_rulebook(rulebook)
    limit = int(book["thresholds"].get("max_new_per_reel", 3))
    if limit <= 0:   # since 21 Nov 2026 new hypotheses come from the research passes, which need 3+ reels of evidence
        job.log("No hypotheses from this reel alone: new ones come from the research passes across all reels")
        return
    brief = _load(Path(state["briefer"]) / "brief_of_reel.json")
    blocks = [_text(render_brief("proposer.md")),
              _text("## The reel\n" + deal.brief_markdown(brief)),
              _text("## The rounds\n" + _rounds_digest(job, run)),
              _text("## The rulebook (active)\n" + ledger.guesser_view(book))]
    pieces = _load(run / "vault" / "pieces.json")["pieces"]
    transcript = _words_of(" ".join(pc.get("said", "") for pc in pieces))
    creator = (job.get("meta") or {}).get("creator", "")
    data = ask_checked(job, "propose", blocks, proposals_schema(limit),
                       lambda d: _proposal_problems(d, limit, transcript, creator), give_up="return")
    kept = []
    for i, p in enumerate((data.get("proposals") if isinstance(data, dict) else None) or [], 1):
        bad = _one_proposal_problems(p, i, transcript, creator)
        if bad:
            job.log("Dropped a proposed hypothesis: " + bad[0])
        else:
            kept.append(p)
    new = []
    for p in kept[:limit]:
        e = ledger.add_entry(book, p["statement"], p["applies_to"], source=p["source"], born_from=reel,
                             note="proposed by Claude after " + reel)
        new.append({"id": e["id"], "statement": e["statement"]})
    ledger.save_rulebook(book, rulebook)
    (Path(rulebook).parent / "RULEBOOK.md").write_text(ledger.readable(book), encoding="utf-8")

    def f(d):
        d["result"] = {**(d["result"] or {}), "new_entries": new}
    job.change(f)
    for e in new:
        job.log(f"New hypothesis {e['id']}: {e['statement']}")


ANATOMY = anatomy.make            # tests replace it: ANATOMY(reel, runs, log=...) -> dict
MEDIA = media.write               # tests replace it: MEDIA(reel, runs, log=...) -> dict
CAPTIONS = captions.read          # tests replace it: CAPTIONS(reel, runs, log=...) -> dict


def _advice(reel: str, runs: Path, rulebook: Path, log):
    import advice
    return advice.make(reel, runs, rulebook, log=log)


ADVICE = _advice                   # tests replace it: ADVICE(reel, runs, rulebook, log) -> dict


def _comments_for_reel(*a, **k):
    import comments  # noqa: PLC0415
    return comments.for_reel(*a, **k)


COMMENTS = _comments_for_reel         # tests replace it: COMMENTS(url, dest, prefetched=None, log=print)


def _attach_comments(job: Job, runs: Path, reel: str) -> None:
    """A YouTube reel's top comments, sorted by why people wrote them -> runs/<reel>/comments.json. Never fails the reel."""
    import fetch  # noqa: PLC0415
    try:
        src = job.get("source") or {}
        url = src.get("url") or (job.get("meta") or {}).get("url") or ""
        if fetch.platform(url) != "youtube":
            return
        dest = Path(runs) / reel / "comments.json"
        if dest.exists():
            return
        COMMENTS(url, dest, prefetched=src.get("comments_file"), log=job.log)
    except Exception as exc:  # noqa: BLE001
        job.log(f"Comments not read: {exc}")


def _stage_advice(job: Job, runs: Path, rulebook: Path, reel: str) -> None:
    try:
        rec = ADVICE(reel, runs, rulebook, job.log)
        job.change(lambda d: d.update(teaches=bool(rec.get("teaches"))))
    except Exception as exc:  # noqa: BLE001
        job.log(f"(advice check skipped: {type(exc).__name__}: {str(exc)[:200]}; run it later with: "
                f"python game/advice.py make {reel})")


def _research(log, runs: Path, rulebook: Path):
    import research
    return research.run(runs=runs, rulebook=rulebook, log=log)


RESEARCH = _research               # tests replace it: RESEARCH(log, runs, rulebook) -> record or None


def anatomy_format(meta: dict, an_format: str | None) -> str | None:
    """The reel's one format label: the anatomy's (it sees the whole reel and picks from a fixed list), unless the
    creator set a format by hand or the anatomy could only say "other"."""
    set_by_hand = (meta.get("format") or "auto") != "auto" and not meta.get("format_source")
    if set_by_hand or not an_format or an_format == "other":
        return None
    return an_format


def _stage_anatomy(job: Job, runs: Path, reel: str) -> None:
    try:
        an = ANATOMY(reel, runs, log=lambda *_: None)
        r = an.get("read") or {}
        job.log(f"Anatomy: {r.get('format')}, {r.get('production')}, {len(r.get('beats') or [])} beats, "
                f"hook {((r.get('hook') or {}).get('type'))}, ending {((r.get('ending') or {}).get('type'))}")
        job.change(lambda d: d.update(anatomy=True))
        meta = job.get("meta") or {}
        fmt = anatomy_format(meta, an.get("format") or r.get("format"))
        if fmt:
            before = meta.get("format")
            job.change(lambda d: d["meta"].update(format=fmt, format_source="anatomy",
                                                  format_notes=before if before != fmt else d["meta"].get("format_notes")))
            if before != fmt:
                job.log(f"Format: {fmt} (from the anatomy; the note-taker's word was {before})")
    except Exception as exc:  # noqa: BLE001
        job.log(f"(anatomy skipped: {type(exc).__name__}: {str(exc)[:200]}; make it later with: "
                f"python game/anatomy.py make {reel})")


def _stage_media(job: Job, runs: Path, reel: str) -> None:
    try:
        MEDIA(reel, runs, log=lambda *_: None)
        job.log("Media measured: sound, voice and movement")
    except Exception as exc:  # noqa: BLE001
        job.log(f"(media skipped: {type(exc).__name__}: {str(exc)[:200]}; make it later with: "
                f"python game/media.py {reel})")
    try:
        CAPTIONS(reel, runs, log=lambda *_: None)
        job.log("Captions read from screenshots")
    except Exception as exc:  # noqa: BLE001
        job.log(f"(captions skipped: {type(exc).__name__}: {str(exc)[:200]}; read them later with: "
                f"python game/captions.py {reel})")


def _stage_research(job: Job, runs: Path, rulebook: Path) -> None:
    try:
        rec = RESEARCH(job.log, runs, rulebook)
        if rec:
            job.change(lambda d: d.update(research_pass=rec["n"]))
    except Exception as exc:  # noqa: BLE001
        job.log(f"(research pass skipped: {type(exc).__name__}: {str(exc)[:200]})")


def _sync_db(job: Job) -> None:
    try:
        db.sync()
    except Exception as exc:  # noqa: BLE001
        job.log(f"(game.db not updated: {exc})")


FORMAT_WORDS = [("list", "list"), ("story", "story"), ("explain", "explainer"), ("demo", "demo"),
                ("tutorial", "demo"), ("skit", "skit"), ("sketch", "skit"), ("opinion", "opinion"),
                ("rant", "opinion"), ("news", "news")]


def format_from_notes(text: str) -> str:
    low = (text or "").lower()
    for key, name in FORMAT_WORDS:
        if key in low:
            return name
    return (text or "").strip()[:40]


def _auto_format(job: Job, state: dict) -> None:
    meta = job.get("meta") or {}
    if (meta.get("format") or "auto") != "auto":
        return
    path = Path(state["briefer"]) / "brief_of_reel.json"
    if not path.exists():
        return
    said = str(_load(path).get("format") or "")
    fmt = format_from_notes(said)
    job.change(lambda d: d["meta"].update(format=fmt, format_source="notes"))
    job.log(f"Format: {fmt} (the note-taker called it: {said}; the anatomy names it after the judges)")


def _check_free(jobs: Path, job_id: str) -> None:
    for p in Path(jobs).glob("*/job.json"):
        if p.parent.name == job_id:
            continue
        try:
            other = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pid = other.get("pid")
        if other.get("status") == "running" and pid:
            try:
                os.kill(int(pid), 0)
            except (OSError, ValueError):
                continue
            raise RuntimeError(f"{other.get('id', p.parent.name)} is already running (pid {pid})")


KEEP_FILES = os.environ.get("REEL_GAME_KEEP_FILES") == "1"   # set to 1 to keep videos and full-size screenshots
SMALL_SHOT = 540                                                # judges' screenshots are kept at this width


def make_small(src: Path, dest: Path) -> str | None:
    """dest = src at 360 px wide, 12 fps, no sound (what the movement measures read); None, or the error text."""
    tmp = dest.with_name("small.tmp.mp4")
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-an", "-vf", "fps=12,scale=360:-2",
                        "-c:v", "libx264", "-crf", "32", "-pix_fmt", "yuv420p", str(tmp)],
                       capture_output=True, text=True)
    if p.returncode == 0:
        tmp.replace(dest)
        return None
    tmp.unlink(missing_ok=True)
    return p.stderr[-150:]


def keep_media(job: Job, runs: Path, dry_run: bool = False) -> None:
    """Before the video and the breakdown's audio go: keep runs/<reel>/media/audio.wav (a copy) and small.mp4 (360 px
    wide, 12 fps, no sound) so the reel's sound, voice and movement can be measured again later. Never fails the
    clean-up; an existing file is not made again."""
    reel = job.get("reel")
    if dry_run or KEEP_FILES or not reel or not (Path(runs) / reel).exists():
        return
    out = Path(runs) / reel / "media"
    try:
        out.mkdir(exist_ok=True)
        bfile = job.dir / "breakdown.json"
        audio = Path(_load(bfile)["folder"]) / "audio.wav" if bfile.exists() else None
        if audio and audio.is_file() and not (out / "audio.wav").exists():
            shutil.copyfile(audio, out / "audio.wav")
        video = (job.get("video") or {}).get("file")
        src = (ROOT / video) if video else None
        if src and src.is_file() and not (out / "small.mp4").exists():
            err = make_small(src, out / "small.mp4")
            if err:
                job.log(f"(small.mp4 not kept: {err})")
    except Exception as exc:  # noqa: BLE001
        job.log(f"(media not kept: {exc})")


def cleanup_job(job_id: str, jobs: Path = JOBS, runs: Path = RUNS, dry_run: bool = False) -> dict:
    """After a reel is done, delete what was only needed to play it: the downloaded or uploaded video copy, the
    breakdown's audio and full-size screenshots, the guessers' screenshot copies and the judges' copies of earlier
    screenshots; shrink the judges' screenshots of what really happened (the page shows those) to SMALL_SHOT wide.
    Kept: the transcript, the contact sheet, the notes, every guess, verdict, report and Instagram response.
    Videos the creator put in input/ by hand (not named ig-* or upload-*) are never touched."""
    job = Job(Path(jobs), job_id)
    if job.get("status") != "done":
        raise RuntimeError(f"{job_id} is not done; nothing is cleaned while a reel can still need its files")
    sizes: dict[str, int] = {}

    def gone(kind: str, f: Path) -> None:
        if f.is_file():
            sizes[kind] = sizes.get(kind, 0) + f.stat().st_size
            if not dry_run:
                f.unlink()

    keep_media(job, Path(runs), dry_run)
    video = (job.get("video") or {}).get("file")
    if video:
        f = (ROOT / video).resolve()
        if f.parent == (ROOT / "input").resolve() and re.match(r"^(ig|upload)-", f.name):
            gone("the video", f)
    bfile = job.dir / "breakdown.json"
    if bfile.exists():
        folder = Path(_load(bfile)["folder"])
        gone("the audio", folder / "audio.wav")
        for f in (folder / "frames").glob("*.jpg"):
            gone("full-size screenshots", f)
    reel = job.get("reel")
    if reel and (Path(runs) / reel).exists():
        run = Path(runs) / reel
        if deal._is_sealed(run):
            raise RuntimeError(f"{reel} is sealed")
        for f in (run / "tables").glob("*/shot_*.jpg"):
            gone("the guessers' screenshot copies", f)
        for f in (run / "rounds").glob("round_*/judge/shot_*.jpg"):
            gone("the judges' copies of earlier screenshots", f)
        if not dry_run:
            from PIL import Image
            for f in (run / "rounds").glob("round_*/judge/actual_*.jpg"):
                before = f.stat().st_size
                with Image.open(f) as im:
                    if im.width <= SMALL_SHOT:
                        continue
                    small = im.convert("RGB").resize((SMALL_SHOT, round(im.height * SMALL_SHOT / im.width)))
                small.save(f, "JPEG", quality=82)
                sizes["screenshot size"] = sizes.get("screenshot size", 0) + before - f.stat().st_size
    freed = sum(sizes.values())
    summary = {"at": _now(), "freed_mb": round(freed / 1e6, 1), "removed": sorted(sizes), "dry_run": dry_run}
    if not dry_run:
        job.change(lambda d: d.update(cleaned=summary))
        job.log(f"Freed {summary['freed_mb']} MB: " + ", ".join(sorted(sizes)) if sizes else "Nothing to clean")
    return summary


def run_job(job_id: str, jobs: Path = JOBS, runs: Path = RUNS, rulebook: Path = RULEBOOK) -> dict:
    jobs, runs, rulebook = Path(jobs), Path(runs), Path(rulebook)
    _check_free(jobs, job_id)
    job = Job(jobs, job_id)
    if (job.data.get("source") or {}).get("kind") == "link" and not job.data.get("video"):
        fetch_job(job_id, jobs)   # a link job that was never downloaded (resume)
        job = Job(jobs, job_id)
        if job.data.get("status") == "failed":
            return job.data

    def start(d):
        d["pid"] = os.getpid()
        d["status"] = "running"
        d["error"] = None
    job.change(start)
    run: Path | None = None
    try:
        meta = job.get("meta")
        reel = job.get("reel")
        if reel:
            run = runs / reel

        # 1. breakdown
        if job.stage_status("breakdown") != "done":
            job.stage_start("breakdown")
            bpath = job.dir / "breakdown.json"
            if not bpath.exists():
                folder = run_breakdown(ROOT / job.get("video")["file"], ROOT / "out")
                _dump(bpath, {"folder": str(folder)})
            folder = Path(_load(bpath)["folder"])
            tr = _load(folder / "transcript.json")
            n_shots = len(_load(folder / "frames" / "index.json"))
            job.log(f"Breakdown done: {float(tr['duration']):.1f} s, {n_shots} screenshots, "
                    f"{len(tr.get('words', []))} words")
            job.stage_done("breakdown")

        # 2. deal
        book = ledger.load_rulebook(rulebook)
        if not reel:
            job.stage_start("deal")
            folder = Path(_load(job.dir / "breakdown.json")["folder"])
            rounds = _plan_rounds(folder)
            res = deal.deal(folder, runs, ledger.guesser_view(book), [e["id"] for e in ledger.active_entries(book)],
                            book, creator=meta.get("creator") or "", views=meta.get("views"),
                            url=meta.get("url") or "", seal_it=True, input_dir=ROOT / "input", hook=True)
            reel = res["reel"]
            run = Path(res["run"])
            state = {"breakdown": str(folder), "tables": res["tables"], "briefer": res["briefer"],
                     "hook_tables": []}
            _dump(job.dir / "tables.json", state)

            def dealt(d):
                d["reel"] = reel
                d["rounds"] = rounds
                s = job.stage("guesses")
                s["total"] = 2 * len(rounds)
                job.stage("judges")["total"] = len(rounds)
            job.change(dealt)
            job.stage_done("deal")
            job.log(f"Dealt {reel}: {len(rounds) - 1} rounds and the opening, locked away")
            _sync_db(job)
        state = _load(job.dir / "tables.json")
        run = runs / reel

        # 3. notes and guesses
        if job.stage_status("guesses") != "done":
            if job.stage_status("lock") != "done":
                deal.seal(run)  # a resumed job re-closes what a stop opened
            if _stage_guesses(job, run, state, book, reel):
                raise Cancelled()
            job.stage_done("notes")
            job.stage_done("guesses")
        if job.cancel_requested():
            raise Cancelled()
        _auto_format(job, state)
        meta = job.get("meta")

        # 4. lock
        if job.stage_status("lock") != "done":
            job.stage_start("lock")
            problems = deal.lock(run)
            if problems:
                raise RuntimeError("the guesses could not be locked: " + "; ".join(problems))
            job.stage_done("lock")
            job.log("Guesses fingerprinted; the reel is unlocked")

        # 5. judges
        if job.stage_status("judges") != "done":
            job.stage_start("judges", done=sum(1 for r in job.get("rounds") if r["judge"] == "done"))
            deal.reveal(run)
            if _stage_judges(job, run):
                raise Cancelled()
            job.stage_done("judges")

        # 6. anatomy (it also names the reel's format, used from here on; a failure never fails the reel)
        if job.stage_status("anatomy") != "done":
            job.stage_start("anatomy")
            _stage_anatomy(job, runs, reel)
            job.stage_done("anatomy")
        if job.stage_status("media") != "done":
            job.stage_start("media")
            _stage_media(job, runs, reel)
            job.stage_done("media")
        meta = job.get("meta")
        if job.stage_status("advice") != "done":
            job.stage_start("advice")
            _stage_advice(job, runs, rulebook, reel)
            job.stage_done("advice")
        _attach_comments(job, runs, reel)

        # 7. score
        if job.stage_status("score") != "done":
            job.stage_start("score")
            res = ledger.score_reel(run, rulebook, fmt=meta.get("format") or None)

            def scored(d):
                d["result"] = {"lead": res["lead"], "hook_lead": (res.get("hook") or {}).get("lead"),
                               "book_total": res["book"]["total"], "twin_total": res["twin"]["total"],
                               "movements": res["movements"], "new_entries": []}
            job.change(scored)
            for m in res["movements"]:
                job.log(f"{m['id']}: {m['from']} to {m['to']} ({m['why']})")
            job.stage_done("score")
            job.log(f"Scored: lead {res['lead']:+.2f}")

        # 8. propose
        if job.stage_status("propose") != "done":
            job.stage_start("propose")
            _stage_propose(job, run, state, reel, rulebook)
            job.stage_done("propose")

        # 9. every few reels, a research pass (it never fails a played reel)
        if job.stage_status("research") != "done":
            job.stage_start("research")
            _stage_research(job, runs, rulebook)
            job.stage_done("research")

        _sync_db(job)

        def done(d):
            d["status"] = "done"
            d["pid"] = None
            d["stage"] = None
        job.change(done)
        job.log("Done")
        if not KEEP_FILES:
            try:
                cleanup_job(job_id, jobs, runs)
            except Exception as exc:  # noqa: BLE001  (a failed clean-up never fails a played reel)
                job.log(f"(clean-up skipped: {exc})")
        return Job(Path(jobs), job_id).data   # re-read: the clean-up wrote through its own handle
    except Cancelled:
        if run is not None and run.exists():
            deal.unseal(run)

        def cancelled(d):
            d["status"] = "cancelled"
            d["pid"] = None
            d["stage"] = None
            for s in d["stages"]:
                if s["status"] == "running":
                    s["status"] = "pending"
        job.change(cancelled)
        job.log("Cancelled")
        try:
            (job.dir / "cancel").unlink()
        except FileNotFoundError:
            pass
        return job.data
    except BaseException as exc:
        traceback.print_exc(file=sys.stderr)
        if run is not None and run.exists():
            try:
                deal.unseal(run)
            except Exception:  # noqa: BLE001
                pass
        one = (str(exc).strip().splitlines() or [""])[0][:300]
        msg = f"{type(exc).__name__}: {one}" if one else type(exc).__name__

        def failed(d):
            d["status"] = "failed"
            d["error"] = msg
            d["pid"] = None
            for s in d["stages"]:
                if s["status"] == "running":
                    s["status"] = "failed"
        job.change(failed)
        job.log(f"Failed: {msg}")
        raise


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start").add_argument("job_id")
    sub.add_parser("refresh").add_argument("job_id")
    c = sub.add_parser("cleanup", help="delete a done reel's video and spare screenshots")
    c.add_argument("job_id", nargs="?")
    c.add_argument("--all-done", action="store_true")
    c.add_argument("--dry-run", action="store_true")
    n = sub.add_parser("new")
    n.add_argument("video", type=Path)
    n.add_argument("--creator", default="")
    n.add_argument("--views", type=int, default=None)
    n.add_argument("--format", default="")
    n.add_argument("--url", default="")
    n.add_argument("--start", action="store_true")
    args = ap.parse_args()
    if args.cmd == "start":
        run_job(args.job_id)
    elif args.cmd == "refresh":
        refresh_job(args.job_id)
    elif args.cmd == "cleanup":
        ids = sorted(p.name for p in JOBS.iterdir() if (p / "job.json").exists()) if args.all_done else [args.job_id]
        total = 0.0
        for jid in ids:
            if args.all_done and _load(JOBS / jid / "job.json").get("status") != "done":
                continue
            res = cleanup_job(jid, dry_run=args.dry_run)
            total += res["freed_mb"]
            print(f"{jid}: {'would free' if args.dry_run else 'freed'} {res['freed_mb']} MB ({', '.join(res['removed'])})")
        print(f"total {round(total, 1)} MB")
    else:
        job = new_job(args.video, args.video.name, {"creator": args.creator, "views": args.views,
                                                    "format": args.format, "url": args.url})
        print(job["id"])
        if args.start:
            run_job(job["id"])


if __name__ == "__main__":
    main()
