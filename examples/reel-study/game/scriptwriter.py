"""Writes reel scripts for a creator's request, twice: with the playbook (proven rules, what good reels do, the
numbers measured on them, the hypotheses being tested; see playbook.py) and without it. See web/api.md."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anatomy  # noqa: E402
import claude_call  # noqa: E402
import db  # noqa: E402
import deal  # noqa: E402
import ledger  # noqa: E402
import playbook  # noqa: E402
from ledger import RULEBOOK  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
BRIEF = HERE / "briefs" / "writer.md"
CALL = claude_call.ask  # tests replace it
LANGS = ("english", "hindi", "hinglish")
PACE = {"english": 2.8, "hindi": 2.5, "hinglish": 2.5}
MAX_ATTEMPTS = 3
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
ID_RE = re.compile(r"^script-\d{8}-\d{6}(-\d+)?$")


# ------------------------------------------------------------------ files

def _dump(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _text(s: str) -> dict:
    return {"type": "text", "text": s}


# ------------------------------------------------------------------ request

def _clean(fields: dict, base: dict | None = None) -> dict:
    """Merge fields over base and validate; ValueError with a plain message."""
    r = dict(base or {"format": "auto", "production": "any", "audience": "", "notes": ""})
    for k in ("material", "language", "seconds", "format", "production", "audience", "notes"):
        if k in fields and fields[k] is not None:
            r[k] = fields[k]
    material = r.get("material")
    if not isinstance(material, str) or not (20 <= len(material.strip()) <= 20000):
        raise ValueError("the material must be between 20 and 20,000 characters")
    r["material"] = material.strip()
    if r.get("language") not in LANGS:
        raise ValueError("the language must be english, hindi or hinglish")
    sec = r.get("seconds")
    if isinstance(sec, bool):
        raise ValueError("the length must be a whole number of seconds between 10 and 180")
    if isinstance(sec, str) and sec.strip().isdigit():
        sec = int(sec.strip())
    if not isinstance(sec, int) or not (10 <= sec <= 180):
        raise ValueError("the length must be a whole number of seconds between 10 and 180")
    r["seconds"] = sec
    for k, d in (("format", "auto"), ("production", "any"), ("audience", ""), ("notes", "")):
        v = r.get(k, d)
        r[k] = v.strip() if isinstance(v, str) and v.strip() else d
    return r


def _versions(folder: Path) -> list[tuple[int, Path]]:
    out = []
    for p in Path(folder).glob("v*.json"):
        m = re.fullmatch(r"v(\d+)\.json", p.name)
        if m:
            out.append((int(m.group(1)), p))
    return sorted(out)


def _blank_version(n: int, request: dict) -> dict:
    return {"version": n, "created": _now(), "status": "writing", "request": request,
            "rulebook_version": None, "rulebook_active": None, "rulebook_rules": [], "model": None,
            "with_rules": None, "without_rules": None, "metrics": {"with_rules": None, "without_rules": None},
            "playbook_version": None, "playbook_reels": None, "playbook_patterns": [], "checks": None,
            "error": None, "seconds": None, "cost_usd": None, "pid": None}


def new_script(fields: dict, scripts: Path = SCRIPTS) -> dict:
    req = _clean(fields)
    scripts = Path(scripts)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    sid, i = f"script-{stamp}", 1
    while (scripts / sid).exists():
        i += 1
        sid = f"script-{stamp}-{i}"
    folder = scripts / sid
    folder.mkdir(parents=True)
    request = {"id": sid, "created": _now(), "title": "", **req}
    _dump(folder / "request.json", request)
    _dump(folder / "v1.json", _blank_version(1, request))
    return {"id": sid, "version": 1}


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False


def _is_writing(v: dict) -> bool:
    if v.get("status") != "writing":
        return False
    return _is_live(v)


def _is_live(v: dict) -> bool:
    if v.get("pid"):
        return _alive(v["pid"])
    try:
        created = datetime.fromisoformat(v.get("created"))
        if created.tzinfo is None:
            created = created.astimezone()
        return datetime.now().astimezone() - created < timedelta(seconds=60)
    except (TypeError, ValueError):
        return False


def _effective(v: dict) -> dict:
    return db.effective_version(v)


def new_version(script_id: str, changes: dict | None = None, scripts: Path = SCRIPTS) -> dict:
    folder = Path(scripts) / script_id
    if not ID_RE.match(script_id) or not (folder / "request.json").is_file():
        raise ValueError("no such script")
    vs = _versions(folder)
    for _, p in vs:
        try:
            if _is_writing(_load(p)):
                raise RuntimeError("a version is still writing")
        except (OSError, ValueError):
            continue
    request = _load(folder / "request.json")
    if changes:
        merged = _clean(changes, request)
        request = {**request, **merged}
        _dump(folder / "request.json", request)
    n = (vs[-1][0] if vs else 0) + 1
    _dump(folder / f"v{n}.json", _blank_version(n, request))
    return {"id": script_id, "version": n}


def load_script(script_id: str, scripts: Path = SCRIPTS) -> dict:
    folder = Path(scripts) / script_id
    request = _load(folder / "request.json")
    versions = []
    for _, p in _versions(folder):
        try:
            versions.append(_effective(_load(p)))
        except (OSError, ValueError):
            continue
    return {"request": request, "versions": versions}


def list_scripts(scripts: Path = SCRIPTS) -> list[dict]:
    out = []
    try:
        folders = [p for p in Path(scripts).iterdir() if p.is_dir() and ID_RE.match(p.name)]
    except OSError:
        return []
    for f in folders:
        try:
            s = load_script(f.name, scripts)
        except (OSError, ValueError):
            continue
        out.append(db.script_summary(s["request"], s["versions"]))
    out.sort(key=lambda x: (x["created"] or "", x["id"]), reverse=True)
    return out


# ------------------------------------------------------------------ schema and metrics

def script_schema(rule_ids: list[str] | None) -> dict:
    s = {"type": "string"}
    if rule_ids:
        ids = {"type": "string", "enum": list(rule_ids)}
        rules = {"type": "array", "items": ids}
        followed = {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                               "properties": {"id": ids, "how": s}, "required": ["id", "how"]}}
        not_followed = {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                   "properties": {"id": ids, "why": s}, "required": ["id", "why"]}}
    else:
        rules = {"type": "array", "items": s, "maxItems": 0}
        followed = {"type": "array", "items": {"type": "object"}, "maxItems": 0}
        not_followed = {"type": "array", "items": {"type": "object"}, "maxItems": 0}
    beat_props = {"t0": {"type": "number"}, "t1": {"type": "number"},
                  "job": {"type": "string", "enum": list(deal.JOBS)},
                  "said": s, "said_roman": s, "on_screen": s, "picture": s, "camera": s, "sound": s,
                  "delivery": s, "note": s, "rules": rules}
    return {"type": "object", "additionalProperties": False,
            "properties": {"title": s, "logline": s, "cover_text": s,
                           "beats": {"type": "array", "minItems": 1,
                                     "items": {"type": "object", "additionalProperties": False,
                                               "properties": beat_props, "required": list(beat_props)}},
                           "rules_followed": followed, "rules_not_followed": not_followed,
                           "director_notes": s},
            "required": ["title", "logline", "cover_text", "beats", "rules_followed", "rules_not_followed",
                         "director_notes"]}


def metrics(script: dict, language: str, rule_ids: set[str] | None, asked_seconds: int) -> dict:
    beats = script.get("beats") or []
    words = sum(len(str(b.get("said") or "").split()) for b in beats)
    seconds = float(beats[-1].get("t1") or 0) if beats else 0.0
    spoken = words / PACE.get(language, 2.5)
    spoken_list = " ".join(str(b.get("said") or "") for b in beats).split()
    cited: dict = {}
    jobs: dict = {}
    for b in beats:
        for r in b.get("rules") or []:
            cited[r] = cited.get(r, 0) + 1
        j = b.get("job")
        jobs[j] = jobs.get(j, 0) + 1
    problems = []
    if not beats:
        problems.append("the script has no beats")
    prev = None
    for i, b in enumerate(beats, 1):
        t0, t1 = float(b.get("t0") or 0), float(b.get("t1") or 0)
        if t1 <= t0 or (prev is not None and t0 < float(prev.get("t0") or 0)):
            problems.append(f"beat {i} is not in time order ({t0} to {t1})")
        if prev is not None:
            gap = t0 - float(prev.get("t1") or 0)
            if abs(gap) > 0.3:
                problems.append(f"beat {i} starts at {t0} s but beat {i - 1} ends at {prev.get('t1')} s "
                                f"({'gap' if gap > 0 else 'overlap'} of {abs(gap):.1f} s)")
        prev = b
    if beats and float(beats[0].get("t0") or 0) > 0.3:
        problems.append(f"the first beat starts at {beats[0].get('t0')} s, not 0")
    if beats and asked_seconds and abs(seconds - asked_seconds) > 0.15 * asked_seconds:
        problems.append(f"the script ends at {seconds:g} s but {asked_seconds} s were asked for")
    if asked_seconds and abs(spoken - asked_seconds) > 0.25 * asked_seconds:
        problems.append(f"the spoken words ({words}) take about {spoken:.0f} s but {asked_seconds} s were asked for")
    if rule_ids is not None:
        for r in sorted(cited):
            if r not in rule_ids:
                problems.append(f"{r} is cited but is not in the playbook")
    for i, b in enumerate(beats, 1):
        said = str(b.get("said") or "")
        if language == "hindi" and said.strip():
            if not DEVANAGARI.search(said):
                problems.append(f"beat {i}: the line must be in Devanagari")
            if not str(b.get("said_roman") or "").strip():
                problems.append(f"beat {i}: said_roman is empty")
        if language == "hinglish" and DEVANAGARI.search(said):
            problems.append(f"beat {i}: Hinglish lines must be in Roman script, not Devanagari")
    return {"beats": len(beats), "words": words, "seconds": seconds, "spoken_seconds": round(spoken, 1),
            "words_per_second": round(words / seconds, 2) if seconds else 0.0,
            "first_words": " ".join(spoken_list[:8]), "rules_cited": cited, "jobs": jobs, "problems": problems}


# ------------------------------------------------------------------ writing

def render_brief(keep_book: bool) -> str:
    src = BRIEF.read_text(encoding="utf-8")
    body = src.split("\n---\n", 1)[1].strip()
    out = []
    for para in re.split(r"\n\s*\n", body):
        if para.startswith("BOOK ONLY:"):
            if not keep_book:
                continue
            para = para[len("BOOK ONLY:"):].strip()
        out.append(para)
    return "\n\n".join(out) + "\n"


def _request_text(req: dict) -> str:
    return "\n".join(["## The creator's request", "",
                      f"Language: {req['language']}", f"Length: {req['seconds']} seconds",
                      f"Format: {req.get('format', 'auto')}", f"Kind of video: {req.get('production', 'any')}",
                      f"Audience: {req.get('audience') or '(not given)'}",
                      f"Notes: {req.get('notes') or '(none)'}", "", "Material:", req["material"]])


def _one(script_id: str, n: int, folder: Path, req: dict, view: str | None, rule_ids: list[str] | None,
         nums: dict | None = None) -> dict:
    """One half: `view` is the playbook as the writer reads it (None for the half without it). With `nums` (the
    playbook half only), a script that misses the winners' numbers is sent back once with the misses listed; the
    rewrite is kept only if it has no problems and misses fewer numbers."""
    label = "with" if view is not None else "without"
    text = render_brief(view is not None) + "\n" + _request_text(req)
    if view is not None:
        text += "\n\n## The playbook\n" + view
    blocks = [_text(text)]
    schema = script_schema(rule_ids)
    idset = set(rule_ids) if view is not None else None
    extra: list[dict] = []
    attempts, seconds, cost = 0, 0.0, 0.0
    while True:
        attempts += 1
        res = CALL(blocks + extra, schema)
        seconds += float(res.get("seconds") or 0.0)
        cost += float(res.get("cost_usd") or 0.0)
        m = metrics(res["data"], req["language"], idset, req["seconds"])
        if not m["problems"] or attempts >= MAX_ATTEMPTS:
            break
        extra = [_text("Your last script had these problems; fix them:\n" + "\n".join(f"- {p}" for p in m["problems"]))]
    retry = None
    if view is not None and nums and not m["problems"]:
        first = playbook.check_script(res["data"], nums)
        missed = playbook.misses(first)
        if missed:
            extra = [_text(playbook.retry_text(missed))]
            res2 = CALL(blocks + [_text("Your script:\n" + json.dumps(res["data"], ensure_ascii=False))] + extra, schema)
            attempts += 1
            seconds += float(res2.get("seconds") or 0.0)
            cost += float(res2.get("cost_usd") or 0.0)
            m2 = metrics(res2["data"], req["language"], idset, req["seconds"])
            missed2 = playbook.misses(playbook.check_script(res2["data"], nums)) if not m2["problems"] else None
            keep = missed2 is not None and len(missed2) < len(missed)
            retry = {"missed_before": [c["id"] for c in missed],
                     "missed_after": [c["id"] for c in missed2] if missed2 is not None else None,
                     "problems_after": m2["problems"], "kept": "rewrite" if keep else "first"}
            if keep:
                res, m = res2, m2
    _dump(folder / "calls" / f"v{n}-{label}.json", {
        "label": f"v{n}-{label}", "prompt_text": text + ("\n\n" + extra[0]["text"] if extra else ""),
        "answer": res["data"], "seconds": round(seconds, 2), "model": res.get("model"),
        "cost_usd": cost, "attempts": attempts, "number_retry": retry})
    return {"script": res["data"], "metrics": m, "seconds": seconds, "cost": cost, "number_retry": retry}


def write_version(script_id: str, n: int, scripts: Path = SCRIPTS, rulebook: Path = RULEBOOK,
                  playbook_path: Path | None = None, runs: Path | None = None) -> dict:
    playbook_path = playbook_path or playbook.PLAYBOOK   # read at call time, so tests can point them elsewhere
    runs = runs or anatomy.RUNS
    folder = Path(scripts) / script_id
    path = folder / f"v{n}.json"
    v = _load(path)
    v["pid"] = os.getpid()
    req = _load(folder / "request.json") if not v.get("request") else v["request"]
    v["request"] = req
    started = time.time()
    book = ledger.load_rulebook(rulebook)
    active = ledger.active_entries(book)
    v["rulebook_version"] = book.get("version")
    v["rulebook_active"] = len(active)
    v["rulebook_rules"] = [e["id"] for e in active if e.get("rank") in ("rule", "core_rule")]
    v["model"] = claude_call.MODEL
    pb = playbook.load(playbook_path)
    anatomies = anatomy.load_all(runs)
    fmt = req.get("format") if req.get("format") in playbook.FORMATS else None
    view, ids = playbook.writer_view(book, pb, anatomies, fmt, req.get("language"))
    v["playbook_version"] = pb.get("version", 0)
    v["playbook_reels"] = len(anatomies)
    v["playbook_patterns"] = [p["id"] for p in playbook.active_patterns(pb, fmt)]
    _dump(path, v)
    nums = playbook.script_numbers(anatomies, fmt, req.get("language"))
    results, errors = {}, {}

    def run(key, vw, rid):
        try:
            results[key] = _one(script_id, n, folder, req, vw, rid, nums if vw is not None and anatomies else None)
        except Exception as exc:  # noqa: BLE001
            errors[key] = f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(run, "with_rules", view, ids), pool.submit(run, "without_rules", None, None)]
        for f in futs:
            f.result()
    v["checks"] = {"scope": nums["scope"], "reels": nums["reels"], "pace_note": nums.get("pace_note"),
                   "with_rules": None, "without_rules": None,
                   "retry": (results.get("with_rules") or {}).get("number_retry")}
    for key in ("with_rules", "without_rules"):
        r = results.get(key)
        v[key] = r["script"] if r else None
        v["metrics"][key] = r["metrics"] if r else None
        v["checks"][key] = playbook.check_script(r["script"], nums) if r and anatomies else None
    v["cost_usd"] = round(sum(r["cost"] for r in results.values()), 4)
    v["seconds"] = round(time.time() - started, 1)
    if len(errors) == 2:
        v["status"] = "failed"
        v["error"] = "; ".join(f"{k} half failed: {e}" for k, e in errors.items())
    else:
        v["status"] = "done"
        v["error"] = "; ".join(f"{k} half failed: {e}" for k, e in errors.items()) or None
    v["pid"] = None
    if v["with_rules"] and not (_load(folder / "request.json").get("title") or "").strip():
        r = _load(folder / "request.json")
        r["title"] = v["with_rules"].get("title") or ""
        _dump(folder / "request.json", r)
    _dump(path, v)
    try:
        db.sync()
    except Exception:  # noqa: BLE001
        pass
    return v


# ------------------------------------------------------------------ command line

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("script_id")
    w.add_argument("n", type=int)
    nw = sub.add_parser("new")
    nw.add_argument("--material-file", required=True)
    nw.add_argument("--language", required=True)
    nw.add_argument("--seconds", type=int, required=True)
    for k in ("format", "production", "audience", "notes"):
        nw.add_argument(f"--{k}")
    nw.add_argument("--write", action="store_true")
    a = ap.parse_args()
    if a.cmd == "write":
        v = write_version(a.script_id, a.n)
        print(v["status"], v.get("error") or "")
        return
    fields = {"material": Path(a.material_file).read_text(encoding="utf-8"), "language": a.language,
              "seconds": a.seconds, **{k: getattr(a, k) for k in ("format", "production", "audience", "notes")}}
    try:
        res = new_script(fields)
    except ValueError as exc:
        sys.exit(str(exc))
    print(json.dumps(res))
    if a.write:
        write_version(res["id"], res["version"])


if __name__ == "__main__":
    main()
