"""The dealer of the reel prediction game.

Cuts a broken-down reel into 3-second pieces, builds for every round a "table" folder holding
only what a guesser may see, locks the rest away with file permissions, fingerprints the guesses
and builds the judge's folders.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # examples/reel-study
RUNS = ROOT / "runs"
PIECE = 3  # seconds per piece
WINDOW = 9  # seconds a guesser may remember
MIN_TAIL = 1.0  # a last piece shorter than this is merged into the one before
BRIEFER_SHOTS = 20  # most screenshots the briefer gets
JOBS = ["hook", "promise", "proof", "list_item", "turn", "explain", "story", "payoff", "ask", "other"]


# ---------------------------------------------------------------- small helpers

def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _dump(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def mmss(t: float) -> str:
    s = int(t)
    return f"{s // 60}:{s % 60:02d}"


def shot_name(t: int, prefix: str = "shot") -> str:
    t = int(t)
    return f"{prefix}_{t // 60}m{t % 60:02d}s.jpg"


# ---------------------------------------------------------------- pieces and rounds

def build_pieces(words: list[dict], frames: list[dict], duration: float,
                 piece: int = PIECE, min_tail: float = MIN_TAIL) -> list[dict]:
    starts: list[float] = []
    k = 0
    while k * piece < duration:
        starts.append(float(k * piece))
        k += 1
    if not starts:
        starts = [0.0]
    if len(starts) > 1 and duration - starts[-1] < min_tail:
        starts.pop()
    out: list[dict] = []
    for i, t0 in enumerate(starts):
        last = i == len(starts) - 1
        t1 = round(float(duration), 2) if last else t0 + piece
        if last:
            ws = [w for w in words if w["start"] >= t0]
            fs = [f for f in frames if f["t"] >= t0]
        else:
            ws = [w for w in words if (t0 <= w["start"] < t1) or (i == 0 and w["start"] < t1)]
            fs = [f for f in frames if t0 <= f["t"] < t1]
        out.append({
            "i": i, "t0": t0, "t1": t1,
            "said": " ".join(w["w"] for w in ws),
            "words": ws, "frames": fs, "ends_reel": last,
        })
    return out


def round_plan(n_pieces: int, piece: int = PIECE, window: int = WINDOW) -> list[dict]:
    back = window // piece
    return [{"round": k, "predict": k, "sees": list(range(max(0, k - back), k))}
            for k in range(1, n_pieces)]


def _words_line(piece: dict) -> str | None:
    if not piece["words"]:
        return None
    return "Word times: " + " · ".join(f"{w['start']:.2f} {w['w']}" for w in piece["words"])


def _shots_line(piece: dict, prefix: str = "shot") -> str:
    return "Screenshots, one per second: " + ", ".join(
        f"{shot_name(f['t'], prefix)} ({mmss(f['t'])})" for f in piece["frames"])


def seen_markdown(pieces: list[dict], sees: list[int], window: int = WINDOW) -> str:
    seen = [pieces[i] for i in sees]
    now_t = seen[-1]["t1"]
    now = mmss(now_t)
    lines = [
        "# What you have seen", "",
        "You are watching a short vertical video (a reel). It started at 0:00. "
        f"The time is now {now}.",
    ]
    if seen[0]["i"] == 0:
        lines.append(f"You have seen everything so far: 0:00 to {now}.")
    else:
        lines.append(f"You only remember the last {window} seconds: {mmss(seen[0]['t0'])} to {now}. "
                     "Earlier seconds are gone.")
    for p in seen:
        lines += ["", f"## {mmss(p['t0'])} to {mmss(p['t1'])}"]
        lines.append(f'Said: "{p["said"]}"' if p["said"] else "Said: (nothing was said)")
        wl = _words_line(p)
        if wl:
            lines.append(wl)
        lines.append(_shots_line(p))
    lines += ["", "## What to predict", f"The next {PIECE} seconds: {now} to {mmss(now_t + PIECE)}.", ""]
    return "\n".join(lines)


def actual_markdown(piece: dict) -> str:
    lines = [f"# What really came next: {mmss(piece['t0'])} to {mmss(piece['t1'])}", ""]
    lines.append(f'Said: "{piece["said"]}"' if piece["said"] else "Said: (nothing was said)")
    wl = _words_line(piece)
    if wl:
        lines.append(wl)
    lines.append(_shots_line(piece, "actual"))
    if piece["ends_reel"]:
        lines.append(f"The video ENDED at {piece['t1']:.2f} s, inside these {PIECE} seconds.")
    else:
        lines.append(f"The video continued after {mmss(piece['t1'])}.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- hook round helpers

def thin_seconds(seconds: list[int], limit: int = BRIEFER_SHOTS) -> list[int]:
    seconds = list(seconds)
    n = len(seconds)
    if n <= limit:
        return seconds
    if limit <= 1:
        return seconds[:1]
    idx = sorted({round(i * (n - 1) / (limit - 1)) for i in range(limit)})
    return [seconds[i] for i in idx]


def body_markdown(pieces: list[dict], shot_seconds: list[int], duration: float) -> str:
    body = [p for p in pieces if p["i"] >= 1]
    lines = [
        "# The reel after its opening", "",
        "This is a short vertical video (a reel). You are shown everything from "
        f"{mmss(body[0]['t0'])} to the end. The opening seconds are deliberately left out.",
    ]
    for p in body:
        lines += ["", f"## {mmss(p['t0'])} to {mmss(p['t1'])}"]
        lines.append(f'Said: "{p["said"]}"' if p["said"] else "Said: (nothing was said)")
    lines += ["", "## Screenshots",
              ", ".join(f"{shot_name(t)} ({mmss(t)})" for t in shot_seconds), "",
              f"The video ends at {mmss(duration)}; it is {duration:.1f} seconds long in total.", ""]
    return "\n".join(lines)


def _is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_brief(data: object) -> list[str]:
    if not isinstance(data, dict):
        return ["the brief is not a JSON object"]
    problems = []
    for key in ("subject", "format", "on_screen", "ending"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            problems.append(f"'{key}' must be a non-empty string")
    if not _is_num(data.get("length_seconds")) or data["length_seconds"] <= 0:
        problems.append("'length_seconds' must be a number above 0")
    d = data.get("delivers")
    if (not isinstance(d, list) or not 2 <= len(d) <= 8
            or not all(isinstance(x, str) and x.strip() for x in d)):
        problems.append("'delivers' must be a list of 2 to 8 non-empty strings")
    return problems


def brief_markdown(brief: dict) -> str:
    ln = brief["length_seconds"]
    ln = int(ln) if float(ln).is_integer() else ln
    lines = [
        "# What you know about the reel", "",
        "You have not seen any of this short vertical video (a reel). These notes were written by "
        "someone who watched everything after the opening seconds. They never saw the opening.", "",
        f"- Subject: {brief['subject']}",
        f"- Format: {brief['format']}",
        f"- Length: {ln} seconds",
        f"- On screen: {brief['on_screen']}",
        "- What it delivers, in order:",
    ]
    lines += [f"  {n}. {x}" for n, x in enumerate(brief["delivers"], 1)]
    lines += [f"- How it ends: {brief['ending']}", "", "## What to predict",
              f"The first {PIECE} seconds: 0:00 to 0:03.", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- guess validation

def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_guess(data: object, guesser: str, rule_ids: set[str]) -> list[str]:
    if not isinstance(data, dict):
        return ["the guess is not a JSON object"]
    problems: list[str] = []
    cands = data.get("candidates")
    if not isinstance(cands, list) or not 1 <= len(cands) <= 3 or not all(isinstance(c, dict) for c in cands):
        problems.append("candidates must be a list of 1 to 3 objects")
    else:
        total = 0
        for n, c in enumerate(cands, 1):
            tag = f"candidate {n}"
            for key in ("confidence", "said", "job", "job_note", "shown", "on_screen_text", "change", "ends"):
                if key not in c:
                    problems.append(f"{tag} is missing '{key}'")
            conf = c.get("confidence")
            if "confidence" in c:
                if not _is_int(conf) or not 1 <= conf <= 100:
                    problems.append(f"{tag}: confidence must be a whole number from 1 to 100")
                else:
                    total += conf
            for key in ("said", "job_note", "on_screen_text", "change"):
                if key in c and not isinstance(c[key], str):
                    problems.append(f"{tag}: '{key}' must be a string")
            if "shown" in c and (not isinstance(c["shown"], str) or not c["shown"].strip()):
                problems.append(f"{tag}: 'shown' must be a non-empty string")
            if "job" in c and c["job"] not in JOBS:
                problems.append(f"{tag}: job must be one of {', '.join(JOBS)}")
            if "ends" in c and not isinstance(c["ends"], bool):
                problems.append(f"{tag}: 'ends' must be true or false")
        if total != 100:
            problems.append(f"confidences must add up to exactly 100 (they add up to {total})")
    reasoning = data.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        problems.append("reasoning must be a non-empty string")
    fo = data.get("files_opened")
    if not isinstance(fo, list) or not all(isinstance(x, str) for x in fo):
        problems.append("files_opened must be a list of strings")
    ru = data.get("rules_used")
    if not isinstance(ru, list):
        problems.append("rules_used must be a list")
    elif guesser == "twin":
        if ru:
            problems.append("the twin has no rulebook, so rules_used must be empty")
    else:
        if len(ru) > 8:
            problems.append("rules_used may hold at most 8 items")
        seen_ids: set[str] = set()
        for n, r in enumerate(ru, 1):
            if not isinstance(r, dict):
                problems.append(f"rules_used item {n} is not an object")
                continue
            rid = r.get("id")
            if rid not in rule_ids:
                problems.append(f"rules_used item {n}: unknown rule id {rid!r}")
            elif rid in seen_ids:
                problems.append(f"rules_used item {n}: rule {rid} is used twice")
            else:
                seen_ids.add(rid)
            if not isinstance(r.get("claim"), str) or not r["claim"].strip():
                problems.append(f"rules_used item {n}: 'claim' must be a non-empty string")
            if not isinstance(r.get("follows"), bool):
                problems.append(f"rules_used item {n}: 'follows' must be true or false")
    return problems


# ---------------------------------------------------------------- the physical lock

def _seal_path(run: Path) -> Path:
    return run / "seal.json"


def _read_seal(run: Path) -> dict | None:
    p = _seal_path(run)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _is_sealed(run: Path) -> bool:
    s = _read_seal(run)
    return bool(s and s.get("sealed"))


def seal(run: Path) -> None:
    run = Path(run)
    if _is_sealed(run):
        return
    reel = json.loads((run / "vault" / "reel.json").read_text(encoding="utf-8"))
    targets: list[tuple[Path, int]] = [(Path(reel["breakdown"]), 0o000)]
    if reel.get("video") and Path(reel["video"]).exists():
        targets.append((Path(reel["video"]), 0o000))
    targets.append((run / "tables", 0o100))
    targets.append((run / "rounds", 0o000))   # earlier rounds' judge folders hold the reel's words and shots
    targets.append((run / "vault", 0o000))
    recorded = []
    for path, _ in targets:
        if path.exists():
            recorded.append({"path": str(path.absolute()), "mode": os.stat(path).st_mode & 0o777})
    _dump(_seal_path(run), {"sealed": True, "since": _now(), "paths": recorded})
    for path, mode in targets:
        if path.exists():
            os.chmod(path, mode)


def unseal(run: Path) -> None:
    run = Path(run)
    s = _read_seal(run)
    if not s or not s.get("sealed"):
        return
    for entry in s.get("paths", []):
        p = Path(entry["path"])
        if p.exists():
            os.chmod(p, entry["mode"])
    s["sealed"] = False
    s["unsealed_at"] = _now()
    _dump(_seal_path(run), s)


# ---------------------------------------------------------------- deal


def _next_reel_id(runs: Path) -> str:
    n = 1
    while (runs / f"reel-{n:03d}").exists():
        n += 1
    return f"reel-{n:03d}"


def _copy_shots(breakdown: Path, pieces: list[dict], idxs: list[int], dest: Path, prefix: str = "shot") -> None:
    for i in idxs:
        for f in pieces[i]["frames"]:
            shutil.copyfile(breakdown / f["file"], dest / shot_name(f["t"], prefix))


def add_hook_round(run: Path) -> Path:
    run = Path(run)
    if _is_sealed(run):
        raise SystemExit("unseal the run first")
    vault = run / "vault"
    reel = json.loads((vault / "reel.json").read_text(encoding="utf-8"))
    pieces = json.loads((vault / "pieces.json").read_text(encoding="utf-8"))["pieces"]
    tables = json.loads((vault / "tables.json").read_text(encoding="utf-8"))
    if not any(r["round"] == 0 for r in reel["rounds"]):
        reel["rounds"].insert(0, {"round": 0, "predict": 0, "sees": [], "t0": 0.0,
                                  "t1": pieces[0]["t1"], "hook": True})
        _dump(vault / "reel.json", reel)
    for t in tables:
        if t["guesser"] == "briefer":
            return run / t["path"]
    files = {f["t"]: f["file"] for p in pieces[1:] for f in p["frames"]}
    chosen = thin_seconds(sorted(files))
    name = secrets.token_hex(4)
    while (run / "tables" / name).exists():
        name = secrets.token_hex(4)
    bdir = run / "tables" / name
    bdir.mkdir()
    (bdir / "body.md").write_text(body_markdown(pieces, chosen, float(reel["duration"])), encoding="utf-8")
    for t in chosen:
        shutil.copyfile(Path(reel["breakdown"]) / files[t], bdir / shot_name(t))
    _dump(bdir / "table.json", {"reel": reel["id"], "round": 0, "guesser": "briefer",
                                "predict_from": 0.0, "rule_ids": []})
    tables.append({"round": 0, "guesser": "briefer", "path": f"tables/{name}"})
    _dump(vault / "tables.json", tables)
    return bdir


def build_hook_tables(run: Path, briefer: Path, rulebook_md: str, rule_ids: list[str]) -> list[dict]:
    run = Path(run)
    briefer = Path(briefer)
    bp = briefer / "brief_of_reel.json"
    try:
        brief = json.loads(bp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise SystemExit(f"missing or invalid brief: {bp}")
    problems = validate_brief(brief)
    if problems:
        raise SystemExit("bad brief " + str(bp) + ": " + "; ".join(problems))
    reel_id = json.loads((briefer / "table.json").read_text(encoding="utf-8"))["reel"]
    tables_dir = run / "tables"
    seal_info = _read_seal(run)
    was_sealed = bool(seal_info and seal_info.get("sealed"))
    if was_sealed:
        for entry in seal_info.get("paths", []):
            if Path(entry["path"]) == tables_dir.absolute():
                os.chmod(tables_dir, entry["mode"])
    try:
        for tdir in tables_dir.iterdir():
            tj = tdir / "table.json"
            if tj.exists():
                m = json.loads(tj.read_text(encoding="utf-8"))
                if m.get("round") == 0 and m.get("guesser") in ("book", "twin"):
                    raise SystemExit("hook tables already built")
        out = []
        for guesser in ("book", "twin"):
            name = secrets.token_hex(4)
            while (tables_dir / name).exists():
                name = secrets.token_hex(4)
            tdir = tables_dir / name
            tdir.mkdir()
            (tdir / "seen.md").write_text(brief_markdown(brief), encoding="utf-8")
            _dump(tdir / "table.json", {"reel": reel_id, "round": 0, "guesser": guesser,
                                        "predict_from": 0.0,
                                        "rule_ids": list(rule_ids) if guesser == "book" else []})
            if guesser == "book":
                (tdir / "rulebook.md").write_text(rulebook_md, encoding="utf-8")
            out.append({"round": 0, "guesser": guesser, "path": str(tdir.absolute())})
        return out
    finally:
        if was_sealed:
            os.chmod(tables_dir, 0o100)


def deal(breakdown: Path, runs: Path, rulebook_md: str, rule_ids: list[str], rulebook_snapshot: dict,
         creator: str = "", views: int | None = None, url: str = "", seal_it: bool = True,
         input_dir: Path | None = None, hook: bool = True) -> dict:
    breakdown = Path(breakdown).resolve()
    runs = Path(runs)
    transcript = json.loads((breakdown / "transcript.json").read_text(encoding="utf-8"))
    frames = json.loads((breakdown / "frames" / "index.json").read_text(encoding="utf-8"))
    duration = float(transcript["duration"])
    pieces = build_pieces(transcript.get("words", []), frames, duration)
    if len(pieces) < 2:
        raise SystemExit("reel too short to play")
    plan = round_plan(len(pieces))

    runs.mkdir(parents=True, exist_ok=True)
    reel_id = _next_reel_id(runs)
    run = runs / reel_id
    vault = run / "vault"
    vault.mkdir(parents=True)
    tables_dir = run / "tables"
    tables_dir.mkdir()

    source = transcript.get("source", "")
    video = None
    if input_dir is not None and source and (Path(input_dir) / source).exists():
        video = str((Path(input_dir) / source).resolve())

    tables_index = []
    result_tables = []
    for r in plan:
        piece = pieces[r["predict"]]
        for guesser in ("book", "twin"):
            name = secrets.token_hex(4)
            while (tables_dir / name).exists():
                name = secrets.token_hex(4)
            tdir = tables_dir / name
            tdir.mkdir()
            (tdir / "seen.md").write_text(seen_markdown(pieces, r["sees"]), encoding="utf-8")
            _copy_shots(breakdown, pieces, r["sees"], tdir)
            _dump(tdir / "table.json", {
                "reel": reel_id, "round": r["round"], "guesser": guesser,
                "predict_from": piece["t0"],
                "rule_ids": list(rule_ids) if guesser == "book" else [],
            })
            if guesser == "book":
                (tdir / "rulebook.md").write_text(rulebook_md, encoding="utf-8")
            tables_index.append({"round": r["round"], "guesser": guesser, "path": f"tables/{name}"})
            result_tables.append({"round": r["round"], "guesser": guesser, "path": str(tdir.absolute())})

    _dump(vault / "reel.json", {
        "id": reel_id, "source": source, "breakdown": str(breakdown), "video": video,
        "duration": duration, "piece_seconds": PIECE, "window_seconds": WINDOW,
        "creator": creator, "views": views, "url": url, "format": "", "dealt": _now(),
        "rulebook_version": rulebook_snapshot.get("version"),
        "rounds": [{"round": r["round"], "predict": r["predict"], "sees": r["sees"],
                    "t0": pieces[r["predict"]]["t0"], "t1": pieces[r["predict"]]["t1"]} for r in plan],
    })
    _dump(vault / "pieces.json", {"pieces": pieces})
    _dump(vault / "rulebook_snapshot.json", rulebook_snapshot)
    _dump(vault / "tables.json", tables_index)

    briefer = str(add_hook_round(run).absolute()) if hook else None
    if seal_it:
        seal(run)
    return {"reel": reel_id, "run": str(run), "rounds": len(plan), "tables": result_tables,
            "briefer": briefer}


# ---------------------------------------------------------------- lock

def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sorted_guess(g: dict) -> dict:
    g = dict(g)
    g["candidates"] = sorted(g["candidates"], key=lambda c: -c["confidence"])
    return g


def lock(run: Path) -> list[str]:
    run = Path(run)
    tables_dir = run / "tables"
    rounds_dir = run / "rounds"
    seal_info = _read_seal(run)
    was_sealed = bool(seal_info and seal_info.get("sealed"))
    if was_sealed:   # reopened only inside this call; shut again below if any guess fails
        for entry in seal_info.get("paths", []):
            if Path(entry["path"]) in (tables_dir.absolute(), rounds_dir.absolute()):
                os.chmod(entry["path"], entry["mode"])

    problems: list[str] = []
    found: dict[int, dict[str, dict]] = {}
    for tdir in sorted(p for p in tables_dir.iterdir() if p.is_dir()):
        try:
            meta = json.loads((tdir / "table.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            problems.append(f"no readable table.json in {tdir.absolute()}")
            continue
        k, who = meta["round"], meta["guesser"]
        if who == "briefer":
            continue
        if (run / "rounds" / f"round_{k}" / "lock.json").exists():
            continue
        tag = f"round {k} {who}: "
        gp = tdir / "guess.json"
        if not gp.exists():
            problems.append(f"{tag}no guess.json in {tdir.absolute()}")
            found.setdefault(k, {})[who] = None
            continue
        raw = gp.read_bytes()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            problems.append(f"{tag}guess.json is not valid JSON in {tdir.absolute()}")
            found.setdefault(k, {})[who] = None
            continue
        for pr in validate_guess(data, who, set(meta.get("rule_ids", []))):
            problems.append(tag + pr)
        found.setdefault(k, {})[who] = {"data": data, "raw": raw, "table": f"tables/{tdir.name}"}

    for k, g in sorted(found.items()):
        for have, miss in (("book", "twin"), ("twin", "book")):
            if have in g and miss not in g:
                problems.append(f"round {k}: only the {have} table exists")
    if problems:
        if was_sealed:
            os.chmod(tables_dir, 0o100)
            if rounds_dir.exists():
                os.chmod(rounds_dir, 0o000)
        return problems

    for k, g in sorted(found.items()):
        rdir = run / "rounds" / f"round_{k}"
        rdir.mkdir(parents=True, exist_ok=True)
        _dump(rdir / "guess_book.json", _sorted_guess(g["book"]["data"]))
        _dump(rdir / "guess_twin.json", _sorted_guess(g["twin"]["data"]))
        _dump(rdir / "lock.json", {
            "round": k, "locked_at": _now(), "sealed_when_locked": was_sealed,
            "book_sha256": _sha(g["book"]["raw"]), "twin_sha256": _sha(g["twin"]["raw"]),
            "book_table": g["book"]["table"], "twin_table": g["twin"]["table"],
        })
    unseal(run)
    return []


# ---------------------------------------------------------------- reveal

def _rule_statement(snapshot: object, rid: str) -> str:
    entries = snapshot.get("entries", []) if isinstance(snapshot, dict) else snapshot
    if isinstance(entries, list):
        for e in entries:
            if isinstance(e, dict) and e.get("id") == rid:
                for key in ("statement", "rule", "text"):
                    if isinstance(e.get(key), str):
                        return e[key]
    return ""


def reveal(run: Path) -> list[Path]:
    run = Path(run)
    if _is_sealed(run):
        raise SystemExit(f"{run.name} is still sealed; run lock first")
    vault = run / "vault"
    reel = json.loads((vault / "reel.json").read_text(encoding="utf-8"))
    pieces = json.loads((vault / "pieces.json").read_text(encoding="utf-8"))["pieces"]
    snapshot = json.loads((vault / "rulebook_snapshot.json").read_text(encoding="utf-8"))
    breakdown = Path(reel["breakdown"])
    for r in reel["rounds"]:
        if not (run / "rounds" / f"round_{r['round']}" / "lock.json").exists():
            raise SystemExit(f"round {r['round']} is not locked yet")

    out: list[Path] = []
    for r in reel["rounds"]:
        k = r["round"]
        rdir = run / "rounds" / f"round_{k}"
        lk = json.loads((rdir / "lock.json").read_text(encoding="utf-8"))
        book = json.loads((rdir / "guess_book.json").read_text(encoding="utf-8"))
        twin = json.loads((rdir / "guess_twin.json").read_text(encoding="utf-8"))
        judge = rdir / "judge"
        judge.mkdir(parents=True, exist_ok=True)

        table = run / lk["book_table"]
        if r.get("hook") or k == 0:
            shutil.copyfile(table / "seen.md", judge / "seen.md")
        else:
            (judge / "seen.md").write_text(seen_markdown(pieces, r["sees"]), encoding="utf-8")
            for i in r["sees"]:
                for f in pieces[i]["frames"]:
                    shutil.copyfile(table / shot_name(f["t"]), judge / shot_name(f["t"]))
        piece = pieces[r["predict"]]
        (judge / "actual.md").write_text(actual_markdown(piece), encoding="utf-8")
        for f in piece["frames"]:
            shutil.copyfile(breakdown / f["file"], judge / shot_name(f["t"], "actual"))

        book_is_a = int(lk["book_sha256"][:8], 16) % 2 == 0
        if not (rdir / "ab.json").exists():
            _dump(rdir / "ab.json", {"A": "book", "B": "twin"} if book_is_a else {"A": "twin", "B": "book"})
        ab = json.loads((rdir / "ab.json").read_text(encoding="utf-8"))
        by = {"book": book, "twin": twin}
        _dump(judge / "guess_A.json", {"candidates": by[ab["A"]]["candidates"]})
        _dump(judge / "guess_B.json", {"candidates": by[ab["B"]]["candidates"]})
        claims = [{"id": u["id"], "rule": _rule_statement(snapshot, u["id"]), "claim": u["claim"]}
                  for u in book.get("rules_used", [])]
        _dump(judge / "claims.json", {"claims": claims,
                                      "other_guessers_top_guess": twin["candidates"][0]})
        out.append(judge)
    return out


# ---------------------------------------------------------------- CLI

def _status_one(run: Path) -> str:
    sealed = _is_sealed(run)
    tables = [p for p in (run / "tables").iterdir()
              if p.is_dir() and '"briefer"' not in (p / "table.json").read_text(encoding="utf-8")
              ] if not sealed and (run / "tables").exists() else []
    parts = [run.name + ":"]
    if sealed:
        parts.append("sealed; guesses: sealed")
    else:
        parts.append("not sealed")
        parts.append(f"guesses {sum(1 for t in tables if (t / 'guess.json').exists())}/{len(tables)}")
    try:
        reel = json.loads((run / "vault" / "reel.json").read_text(encoding="utf-8"))
        parts.append("hook round: " + ("yes" if any(r["round"] == 0 for r in reel["rounds"]) else "no"))
    except OSError:
        parts.append("hook round: unknown while sealed")
    if sealed:
        parts.append("rounds: sealed")
        return " | ".join(parts)
    parts.append("round 0 locked: " + ("yes" if (run / "rounds" / "round_0" / "lock.json").exists() else "no"))
    rounds = sorted((run / "rounds").glob("round_*")) if (run / "rounds").exists() else []
    parts.append(f"locked rounds {sum(1 for r in rounds if (r / 'lock.json').exists())}")
    parts.append(f"verdict_1 {sum(1 for r in rounds if (r / 'judge' / 'verdict_1.json').exists())}")
    parts.append(f"verdict_2 {sum(1 for r in rounds if (r / 'judge' / 'verdict_2.json').exists())}")
    return " | ".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="deal")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name)
        p.add_argument("--runs", default=str(RUNS))
        return p

    p = add("deal")
    p.add_argument("breakdown")
    p.add_argument("--creator", default="")
    p.add_argument("--views", type=int, default=None)
    p.add_argument("--url", default="")
    p.add_argument("--no-seal", action="store_true")
    p.add_argument("--rulebook", default=None)
    p.add_argument("--no-hook", action="store_true")
    add("add-hook").add_argument("reel")
    p = add("hook")
    p.add_argument("reel")
    p.add_argument("--briefer", required=True)
    p.add_argument("--rulebook", default=None)
    for name in ("lock", "reveal", "seal", "unseal"):
        add(name).add_argument("reel")
    add("status").add_argument("reel", nargs="?")
    args = ap.parse_args(argv)
    runs = Path(args.runs)

    if args.cmd == "deal":
        sys.path.insert(0, str(Path(__file__).parent))
        from ledger import load_rulebook, guesser_view, active_entries  # noqa: E402
        book = load_rulebook(Path(args.rulebook)) if args.rulebook else load_rulebook()
        res = deal(Path(args.breakdown), runs, guesser_view(book), [e["id"] for e in active_entries(book)],
                   book, creator=args.creator, views=args.views, url=args.url,
                   seal_it=not args.no_seal, input_dir=ROOT / "input", hook=not args.no_hook)
        print(json.dumps(res, indent=2))
    elif args.cmd == "add-hook":
        b = add_hook_round(runs / args.reel)
        seal(runs / args.reel)
        print(Path(b).absolute())
    elif args.cmd == "hook":
        sys.path.insert(0, str(Path(__file__).parent))
        from ledger import load_rulebook, guesser_view, active_entries  # noqa: E402
        book = load_rulebook(Path(args.rulebook)) if args.rulebook else load_rulebook()
        res = build_hook_tables(runs / args.reel, Path(args.briefer),
                                guesser_view(book, exclude_born_from=args.reel),
                                [e["id"] for e in active_entries(book) if e.get("born_from") != args.reel])
        print(json.dumps(res, indent=2))
    elif args.cmd == "lock":
        before = _locked_count(runs / args.reel)
        probs = lock(runs / args.reel)
        if probs:
            for pr in probs:
                print(pr)
            return 1
        print(f"locked {_locked_count(runs / args.reel) - before} new round(s); vault open")
    elif args.cmd == "reveal":
        for j in reveal(runs / args.reel):
            print(j)
    elif args.cmd == "seal":
        seal(runs / args.reel)
    elif args.cmd == "unseal":
        unseal(runs / args.reel)
    elif args.cmd == "status":
        if args.reel:
            print(_status_one(runs / args.reel))
        elif runs.exists():
            for r in sorted(p for p in runs.iterdir() if p.is_dir() and p.name.startswith("reel-")):
                print(_status_one(r))
    if args.cmd != "status" and runs.resolve() == RUNS.resolve() and not getattr(args, "rulebook", None):
        sync_db()
    return 0


def _locked_count(run: Path) -> int:
    rounds = run / "rounds"
    return sum(1 for r in rounds.glob("round_*") if (r / "lock.json").exists()) if rounds.exists() else 0


def sync_db() -> None:
    """Rebuild game.db after a step on the real runs folder (the page reads it). Never fails the step."""
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import db  # noqa: E402
        db.sync()
    except Exception as exc:  # noqa: BLE001
        print(f"(game.db not updated: {exc})")


if __name__ == "__main__":
    sys.exit(main())
