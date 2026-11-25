"""Builds game.db (SQLite) from the rulebook and the run folders; read-side queries for the page. See web/api.md."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import genres  # noqa: E402
from ledger import (HERE, ROOT, RULEBOOK, RUNS, _idnum, claim_result, closeness, entry_view,  # noqa: E402
                    is_waiting, load_rulebook, net)

DB = HERE / "game.db"
SCRIPTS = HERE.parent / "scripts"
JOBS = ROOT / "jobs"
STAT_KEYS = ("likes", "comments", "shares", "share_rate", "views_per_day", "followers", "views_per_follower",
             "posted", "language", "verified", "reposts", "like_rate", "account_type")

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE entries(id TEXT PRIMARY KEY, statement, applies_to, rank, status, source, born_from, added, note,
    wins INT, obvious INT, losses INT, shared_misses INT, cannot_tell INT, net REAL, reels_count INT, win_creators TEXT,
    waiting INT, technique TEXT, merged_into TEXT, family_of TEXT);
CREATE TABLE entry_log(entry_id, reel, round INT, t, claim, result, why);
CREATE TABLE entry_history(entry_id, date, reel, from_state, to_state, why);
CREATE TABLE reels(id TEXT PRIMARY KEY, source, creator, views INT, url, format, duration REAL, played,
    rulebook_version INT, status, rounds INT, scored_rounds TEXT, book_total REAL, twin_total REAL, lead REAL,
    book_ends REAL, twin_ends REAL, hook_book REAL, hook_twin REAL, hook_lead REAL,
    likes INT, comments INT, shares INT, share_rate REAL, views_per_day REAL, followers INT, views_per_follower REAL,
    posted TEXT, language TEXT, verified INT, reposts INT, like_rate REAL, account_type TEXT, genre TEXT);
CREATE TABLE layer_scores(reel, guesser, layer, value REAL);
CREATE TABLE rounds(reel, round INT, is_hook INT, scored INT, t0 REAL, t1 REAL, actual_said, actual_job,
    actual_summary, notes, book_expected REAL, twin_expected REAL, lead REAL, locked_at, sealed_when_locked INT,
    book_sha, twin_sha, book_reasoning, twin_reasoning, PRIMARY KEY (reel, round));
CREATE TABLE candidates(reel, round INT, guesser, idx INT, confidence INT, said, job, job_note, shown,
    on_screen_text, change, ends INT, s_job INT, s_shape INT, s_picture INT, s_topic INT, total INT,
    ends_right INT, note);
CREATE TABLE claims(reel, round INT, idx INT, entry_id, claim, follows INT, inverted INT, came_true,
    twin_had_it INT, result, why);
CREATE TABLE surprises(reel, round INT, kind, text);
CREATE TABLE shots(reel, round INT, t INT, file);
CREATE TABLE audits(reel, round INT, role, files_read INT, outside TEXT);
CREATE TABLE scripts(id TEXT PRIMARY KEY, created, title, language, seconds INT, format, production, audience,
    material, notes);
CREATE TABLE script_versions(script_id, version INT, created, status, rulebook_version INT, model, with_json TEXT,
    without_json TEXT, metrics_json TEXT, error, seconds REAL, cost_usd REAL, request_json TEXT,
    rulebook_active INT, rulebook_rules TEXT, playbook_version INT, playbook_reels INT, checks_json TEXT,
    PRIMARY KEY(script_id, version));
CREATE TABLE anatomies(reel TEXT PRIMARY KEY, made, model, format, production, duration REAL, hook_type, ending,
    ask, words_per_second REAL, first_word_s REAL, face_share REAL, text_share REAL, turns_per_min REAL,
    payoff_position REAL, changes_per_10s REAL, json TEXT, genre TEXT);
CREATE TABLE patterns(id TEXT PRIMARY KEY, aspect, applies_to, statement, number, evidence TEXT, against TEXT,
    scope_reels INT, support REAL, strength, status, added, pass INT, last_pass INT, history TEXT);
CREATE TABLE research_passes(n INT PRIMARY KEY, at, reels TEXT, new TEXT, changed TEXT, kept TEXT, dropped TEXT,
    hypotheses TEXT, findings TEXT, left_out TEXT, model, seconds REAL, cost_usd REAL);
"""
PLAYBOOK = HERE / "playbook.json"

LAYERS = ("job", "shape", "picture", "topic")
RANK_ORDER = {"core_rule": 0, "rule": 1, "hypothesis": 2}
STATUS_ORDER = {"active": 0, "bench": 1, "common_sense": 2, "technique": 3, "retired": 4}
SHOT_RE = re.compile(r"^actual_(\d+)m(\d{2})s\.jpg$")


# ------------------------------------------------------------------ helpers

def _read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _b(x):
    return None if x is None else int(bool(x))


def _r2(x):
    return None if x is None else round(float(x), 2)


def _jl(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _is_sealed(run: Path) -> bool:
    p = run / "seal.json"
    try:
        if not p.exists():
            return False
        return bool(json.loads(p.read_text(encoding="utf-8")).get("sealed"))
    except (OSError, ValueError):
        return True  # cannot tell: stay on the safe side


def _job_stats(jobs: Path) -> dict:
    """reel id -> the Instagram stats in the meta of the (latest) job that played it. Tolerates a missing folder."""
    out = {}
    try:
        folders = sorted(p for p in Path(jobs).iterdir() if p.is_dir() and p.name.startswith("job-"))
    except OSError:
        return out
    for f in folders:
        j = _read(f / "job.json")
        if not isinstance(j, dict) or not j.get("reel"):
            continue
        m = j.get("meta") if isinstance(j.get("meta"), dict) else {}
        out[str(j["reel"])] = {k: m.get(k) for k in STAT_KEYS}
    return out


def _count(x) -> int:
    return len(x) if isinstance(x, list) else int(x or 0)


# ------------------------------------------------------------------ scripts (see scriptwriter.py)

def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False


def effective_version(v: dict) -> dict:
    """A version marked writing whose writer is gone is reported as failed."""
    if v.get("status") != "writing":
        return v
    if v.get("pid"):
        live = _pid_alive(v["pid"])
    else:
        try:
            c = datetime.fromisoformat(v.get("created"))
            if c.tzinfo is None:
                c = c.astimezone()
            live = (datetime.now().astimezone() - c).total_seconds() < 60
        except (TypeError, ValueError):
            live = False
    if live:
        return v
    return {**v, "status": "failed", "error": "the writer stopped unexpectedly"}


def script_summary(request: dict, versions: list) -> dict:
    last = versions[-1] if versions else {}
    return {"id": request.get("id"), "created": request.get("created"), "title": request.get("title", ""),
            "language": request.get("language"), "seconds": request.get("seconds"),
            "format": request.get("format"), "versions": len(versions),
            "latest": {"version": last.get("version"), "status": last.get("status"),
                       "rulebook_version": last.get("rulebook_version")}}


def _insert_scripts(con, scripts: Path) -> None:
    try:
        folders = sorted(p for p in Path(scripts).iterdir()
                         if p.is_dir() and re.match(r"^script-\d{8}-\d{6}(-\d+)?$", p.name))
    except OSError:
        return
    for f in folders:
        r = _read(f / "request.json")
        if not isinstance(r, dict):
            continue
        con.execute("INSERT INTO scripts VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (f.name, r.get("created"), r.get("title", ""), r.get("language"), r.get("seconds"),
                     r.get("format"), r.get("production"), r.get("audience"), r.get("material"), r.get("notes")))
        vs = []
        for p in f.glob("v*.json"):
            m = re.fullmatch(r"v(\d+)\.json", p.name)
            v = _read(p)
            if m and isinstance(v, dict):
                vs.append((int(m.group(1)), v))
        for n, v in sorted(vs, key=lambda x: x[0]):
            v = effective_version(v)
            con.execute("INSERT INTO script_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (f.name, n, v.get("created"), v.get("status"), v.get("rulebook_version"), v.get("model"),
                         _jl(v.get("with_rules")), _jl(v.get("without_rules")), _jl(v.get("metrics")),
                         v.get("error"), v.get("seconds"), v.get("cost_usd"), _jl(v.get("request")),
                         v.get("rulebook_active"), _jl(v.get("rulebook_rules") or []), v.get("playbook_version"),
                         v.get("playbook_reels"), _jl(v.get("checks"))))


def _insert_playbook(con, runs: Path, playbook_path: Path, sealed: set) -> None:
    for p in sorted(Path(runs).glob("reel-*/anatomy.json")):
        if p.parent.name in sealed:
            continue
        a = _read(p)
        if not isinstance(a, dict):
            continue
        r, m, d = a.get("read") or {}, a.get("measured") or {}, a.get("derived") or {}
        con.execute("INSERT INTO anatomies VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (p.parent.name, a.get("made"), a.get("model"), a.get("format"), a.get("production"),
                     m.get("duration_s"), (r.get("hook") or {}).get("type"), (r.get("ending") or {}).get("type"),
                     (r.get("ending") or {}).get("ask"), m.get("words_per_second"), m.get("first_word_s"),
                     d.get("face_share"), d.get("text_share"), d.get("turns_per_min"), d.get("payoff_position"),
                     (m.get("picture") or {}).get("changes_per_10s"), _jl(a),
                     a.get("genre") or _GENRES.get(p.parent.name)))
    pb = _read(playbook_path) if Path(playbook_path).exists() else None
    if not isinstance(pb, dict):
        return
    for x in pb.get("patterns") or []:
        con.execute("INSERT INTO patterns VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (x.get("id"), x.get("aspect"), x.get("applies_to"), x.get("statement"), x.get("number"),
                     _jl(x.get("evidence") or []), _jl(x.get("against") or []), x.get("scope_reels"),
                     x.get("support"), x.get("strength"), x.get("status"), x.get("added"), x.get("pass"),
                     x.get("last_pass"), _jl(x.get("history") or [])))
    for x in pb.get("passes") or []:
        con.execute("INSERT INTO research_passes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (x.get("n"), x.get("at"), _jl(x.get("reels") or []), _jl(x.get("new") or []),
                     _jl(x.get("changed") or []), _jl(x.get("kept") or []), _jl(x.get("dropped") or []),
                     _jl(x.get("hypotheses") or []), _jl(x.get("findings") or []), _jl(x.get("left_out") or []),
                     x.get("model"), x.get("seconds"), x.get("cost_usd")))


# ------------------------------------------------------------------ build

def _insert_entries(con, book: dict) -> None:
    for e in book["entries"]:
        t = e["tally"]
        con.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (e["id"], e.get("statement", ""), e.get("applies_to"), e.get("rank"), e.get("status"),
                     e.get("source"), e.get("born_from"), e.get("added"), e.get("note"),
                     t.get("wins", 0), t.get("obvious", 0), t.get("losses", 0), t.get("shared_misses", 0),
                     t.get("cannot_tell", 0), round(net(t), 2), len(e.get("reels", [])),
                     _jl(e.get("win_creators", [])), int(is_waiting(e, book)), e.get("technique"),
                     e.get("merged_into"), _jl(e.get("family_of")) if e.get("family_of") else None))
        for x in e.get("log", []):
            con.execute("INSERT INTO entry_log VALUES (?,?,?,?,?,?,?)",
                        (e["id"], x.get("reel"), x.get("round"), x.get("t"), x.get("claim"),
                         x.get("result"), x.get("why")))
        for h in e.get("history", []):
            con.execute("INSERT INTO entry_history VALUES (?,?,?,?,?,?)",
                        (e["id"], h.get("date"), h.get("reel"), h.get("from"), h.get("to"), h.get("why")))


def _load_audit(path: Path):
    a = _read(path)
    if not isinstance(a, dict):
        return None
    return _count(a.get("files_read")), _jl(a.get("outside_its_folder") or [])


def _insert_round(con, rid: str, run: Path, rd: dict, scored: bool, born_here: set, entry_born: dict) -> None:
    k = rd["round"]
    d = run / "rounds" / f"round_{k}"
    lock = _read(d / "lock.json") or {}
    ab = _read(d / "ab.json") or {}
    gb = _read(d / "guess_book.json") or {}
    gt = _read(d / "guess_twin.json") or {}
    v1 = _read(d / "judge" / "verdict_1.json")
    v2 = _read(d / "judge" / "verdict_2.json")
    pieces = {p.get("i"): p for p in (_read(run / "vault" / "pieces.json") or {}).get("pieces", [])}
    is_hook = bool(rd.get("hook")) or k == 0
    letters = {}
    if ab.get("A") in ("book", "twin") and ab.get("B") in ("book", "twin") and ab["A"] != ab["B"]:
        letters = {ab["A"]: "A", ab["B"]: "B"}
    guesses = {"book": gb, "twin": gt}

    notes = None
    if is_hook:
        try:
            notes = (d / "judge" / "seen.md").read_text(encoding="utf-8")
        except OSError:
            notes = None

    expected = {"book": None, "twin": None}
    cand_rows = []
    for who, g in guesses.items():
        cands = g.get("candidates") or []
        scores = (v1 or {}).get(letters.get(who)) if v1 and letters else None
        if not isinstance(scores, list) or len(scores) != len(cands):
            scores = None
        if scores and cands:
            try:
                expected[who] = closeness(scores, [c.get("confidence", 0) for c in cands])["expected"]["total"]
            except (KeyError, TypeError, IndexError):
                expected[who] = None
        for i, c in enumerate(cands):
            s = scores[i] if scores else None
            tot = sum(s.get(l, 0) for l in LAYERS) if s else None
            cand_rows.append((rid, k, who, i, c.get("confidence"), c.get("said"), c.get("job"), c.get("job_note"),
                              c.get("shown"), c.get("on_screen_text"), c.get("change"), _b(c.get("ends")),
                              s.get("job") if s else None, s.get("shape") if s else None,
                              s.get("picture") if s else None, s.get("topic") if s else None, tot,
                              _b(s.get("ends_right")) if s else None, s.get("note") if s else None))
    con.executemany("INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", cand_rows)
    lead = round(expected["book"] - expected["twin"], 2) \
        if expected["book"] is not None and expected["twin"] is not None else None
    actual = (v1 or {}).get("actual") or {}
    piece = pieces.get(rd.get("predict")) or {}
    con.execute("INSERT INTO rounds VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rid, k, int(is_hook), int(scored), rd.get("t0"), rd.get("t1"), piece.get("said"),
                 actual.get("job"), actual.get("summary"), notes, expected["book"], expected["twin"], lead,
                 lock.get("locked_at"), _b(lock.get("sealed_when_locked")), lock.get("book_sha256"),
                 lock.get("twin_sha256"), gb.get("reasoning"), gt.get("reasoning")))

    if v2:
        used = {u.get("id"): u for u in gb.get("rules_used", [])}
        for i, c in enumerate(v2.get("claims", [])):
            eid = c.get("id")
            u = used.get(eid, {})
            inv = bool(c.get("inverted"))
            if entry_born.get(eid) == rid:
                res = "not_counted"
            else:
                res = claim_result(*entry_view(c.get("came_true"), bool(c.get("twin_had_it")), inv))
            con.execute("INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (rid, k, i, eid, u.get("claim"), _b(u.get("follows")), int(inv), c.get("came_true"),
                         _b(c.get("twin_had_it")), res, c.get("why")))
    if v1:
        kinds = [("both_missed", v1.get("both_missed"))]
        if letters:
            kinds += [("only_book", v1.get(f"only_{letters['book']}_got")),
                      ("only_twin", v1.get(f"only_{letters['twin']}_got"))]
        for kind, items in kinds:
            for text in items or []:
                con.execute("INSERT INTO surprises VALUES (?,?,?,?)", (rid, k, kind, text))

    shots = []
    try:
        for f in (d / "judge").iterdir():
            m = SHOT_RE.match(f.name)
            if m:
                shots.append((int(m.group(1)) * 60 + int(m.group(2)), f.name))
    except OSError:
        pass
    for t, name in sorted(shots):
        con.execute("INSERT INTO shots VALUES (?,?,?,?)", (rid, k, t, name))

    a = _load_audit(d / "judge" / "audit.json")
    if a:
        con.execute("INSERT INTO audits VALUES (?,?,?,?,?)", (rid, k, "judge", a[0], a[1]))
    tdir = run / "tables"
    try:
        tables = sorted(p for p in tdir.iterdir() if p.is_dir())
    except OSError:
        tables = []
    for t in tables:
        info = _read(t / "table.json")
        if not isinstance(info, dict) or info.get("round") != k:
            continue
        a = _load_audit(t / "audit.json")
        if a and info.get("guesser"):
            con.execute("INSERT INTO audits VALUES (?,?,?,?,?)", (rid, k, info["guesser"], a[0], a[1]))


def _scan_run(con, rid: str, run: Path, rec: dict | None, book: dict, entry_born: dict) -> None:
    reel = _read(run / "vault" / "reel.json")
    reel = reel if isinstance(reel, dict) else {}
    rds = reel.get("rounds") or []
    if rec is not None:
        status = "scored"
        scored_list = sorted(rec["scored_rounds"]) if "scored_rounds" in rec else sorted(
            r["round"] for r in rds if r.get("round") != 0)
    else:
        status = "dealt"
        scored_list = None
    _insert_reel(con, rid, reel, rec, status, scored_list, len(rds) if rds else None)
    if rec is not None:
        for who in ("book", "twin"):
            for l in LAYERS:
                v = (rec.get(who) or {}).get(l)
                if v is not None:
                    con.execute("INSERT INTO layer_scores VALUES (?,?,?,?)", (rid, who, l, _r2(v)))
        for rd in sorted(rds, key=lambda r: (not (r.get("hook") or r.get("round") == 0), r.get("round", 0))):
            if (run / "rounds" / f"round_{rd['round']}" / "lock.json").exists():
                _insert_round(con, rid, run, rd, rd["round"] in (scored_list or []), set(), entry_born)


def _insert_reel(con, rid, reel, rec, status, scored_list, n_rounds) -> None:
    rec = rec or {}
    st = _STATS.get(rid) or {}
    pick = lambda k: rec.get(k) if rec.get(k) not in (None,) else reel.get(k)  # noqa: E731
    book, twin, hook = rec.get("book") or {}, rec.get("twin") or {}, rec.get("hook") or {}
    rounds = n_rounds if n_rounds is not None else rec.get("rounds")
    con.execute("INSERT INTO reels VALUES (" + "?," * 33 + "?)",
                (rid, reel.get("source"), pick("creator"), pick("views"), pick("url"), pick("format"),
                 reel.get("duration"), rec.get("played"), pick("rulebook_version"), status, rounds,
                 _jl(scored_list) if scored_list is not None else None,
                 _r2(book.get("total")), _r2(twin.get("total")), _r2(rec.get("lead")),
                 _r2(book.get("ends")), _r2(twin.get("ends")),
                 _r2(hook.get("book")), _r2(hook.get("twin")), _r2(hook.get("lead")),
                 st.get("likes"), st.get("comments"), st.get("shares"), st.get("share_rate"), st.get("views_per_day"),
                 st.get("followers"), st.get("views_per_follower"), st.get("posted"), st.get("language"),
                 _b(st.get("verified")), st.get("reposts"), st.get("like_rate"), st.get("account_type"), _GENRES.get(rid)))


_STATS: dict = {}
_GENRES: dict = {}


def build(rulebook_path: Path = RULEBOOK, runs: Path = RUNS, db_path: Path = DB,
          playbook_path: Path | None = None) -> dict:
    rulebook_path, runs, db_path = Path(rulebook_path), Path(runs), Path(db_path)
    global _STATS, _GENRES
    _STATS = _job_stats(JOBS)
    _GENRES = genres.genres_by_reel(runs)
    book = load_rulebook(rulebook_path)
    tmp = db_path.with_name(f"{db_path.name}.{os.getpid()}.tmp")   # two processes can rebuild at once
    if tmp.exists():
        tmp.unlink()
    built_at = datetime.now().astimezone().isoformat(timespec="seconds")
    recs = {r.get("id"): r for r in book["reels"]}
    entry_born = {e["id"]: e.get("born_from") for e in book["entries"]}
    con = sqlite3.connect(tmp)
    try:
        con.executescript(SCHEMA)
        con.executemany("INSERT INTO meta VALUES (?,?)",
                        [("built_at", built_at), ("rulebook_version", str(book.get("version"))),
                         ("rulebook_updated", str(book.get("updated")))])
        _insert_entries(con, book)
        seen = set()
        sealed: set = set()
        try:
            folders = sorted(p for p in runs.iterdir() if p.is_dir() and re.match(r"^reel-\d+$", p.name))
        except OSError:
            folders = []
        for run in folders:
            rid = run.name
            seen.add(rid)
            if _is_sealed(run):
                con.execute("INSERT INTO reels(id, status) VALUES (?, 'in_play')", (rid,))
                sealed.add(rid)
                continue
            _scan_run(con, rid, run, recs.get(rid), book, entry_born)
        for rid, rec in recs.items():
            if rid not in seen:
                _insert_reel(con, rid, {}, rec, "scored",
                             sorted(rec["scored_rounds"]) if "scored_rounds" in rec else None, None)
                for who in ("book", "twin"):
                    for l in LAYERS:
                        v = (rec.get(who) or {}).get(l)
                        if v is not None:
                            con.execute("INSERT INTO layer_scores VALUES (?,?,?,?)", (rid, who, l, _r2(v)))
        _insert_scripts(con, SCRIPTS)
        # the playbook belongs to the real runs folder; a test's own runs folder has none unless it passes one
        pb_path = playbook_path or (PLAYBOOK if runs.resolve() == Path(RUNS).resolve() else runs / "no-playbook.json")
        _insert_playbook(con, runs, pb_path, sealed)
        n_reels = con.execute("SELECT COUNT(*) FROM reels").fetchone()[0]
        n_entries = con.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        n_scripts = con.execute("SELECT COUNT(*) FROM scripts").fetchone()[0]
        con.commit()
    except BaseException:
        con.close()
        if tmp.exists():
            tmp.unlink()
        raise
    con.close()
    os.replace(tmp, db_path)
    return {"built_at": built_at, "reels": n_reels, "entries": n_entries,
            "scripts": n_scripts}


def sync(rulebook_path: Path = RULEBOOK, runs: Path = RUNS, db_path: Path = DB) -> dict:
    return build(rulebook_path, runs, db_path)


# ------------------------------------------------------------------ queries

def has_column(db_path: Path, table: str, column: str) -> bool:
    """True when the table in game.db has the column (False when the db is missing or unreadable)."""
    try:
        con = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
        try:
            return any(r[1] == column for r in con.execute(f"PRAGMA table_info({table})"))
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return False


def connect(db_path: Path = DB) -> sqlite3.Connection:
    con = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _entry_dict(r) -> dict:
    return {"id": r["id"], "statement": r["statement"], "applies_to": r["applies_to"], "rank": r["rank"],
            "status": r["status"], "source": r["source"], "born_from": r["born_from"], "added": r["added"],
            "note": r["note"], "wins": r["wins"], "obvious": r["obvious"], "losses": r["losses"],
            "shared_misses": r["shared_misses"], "cannot_tell": r["cannot_tell"], "net": _r2(r["net"]),
            "reels_count": r["reels_count"], "win_creators": json.loads(r["win_creators"] or "[]"),
            "waiting": bool(r["waiting"]), "technique": r["technique"], "merged_into": r["merged_into"],
            "family_of": json.loads(r["family_of"]) if r["family_of"] else None}


def _reel_dict(r) -> dict:
    sr = r["scored_rounds"]
    return {"id": r["id"], "source": r["source"], "creator": r["creator"], "views": r["views"], "url": r["url"],
            "format": r["format"], "duration": _r2(r["duration"]), "played": r["played"],
            "rulebook_version": r["rulebook_version"], "status": r["status"], "rounds": r["rounds"],
            "scored_rounds": json.loads(sr) if sr is not None else None,
            "book_total": _r2(r["book_total"]), "twin_total": _r2(r["twin_total"]), "lead": _r2(r["lead"]),
            "book_ends": _r2(r["book_ends"]), "twin_ends": _r2(r["twin_ends"]),
            "hook_book": _r2(r["hook_book"]), "hook_twin": _r2(r["hook_twin"]), "hook_lead": _r2(r["hook_lead"]),
            "likes": r["likes"], "comments": r["comments"], "shares": r["shares"], "share_rate": _r2(r["share_rate"]),
            "views_per_day": r["views_per_day"], "followers": r["followers"],
            "views_per_follower": _r2(r["views_per_follower"]), "posted": r["posted"], "language": r["language"],
            "verified": None if r["verified"] is None else bool(r["verified"]),
            "reposts": r["reposts"], "like_rate": _r2(r["like_rate"]), "account_type": r["account_type"],
            "genre": r["genre"] if "genre" in r.keys() else None}


def overview(con) -> dict:
    meta = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM meta")}
    ver = meta.get("rulebook_version")
    counts = {"active": 0, "core_rule": 0, "rule": 0, "hypothesis": 0, "bench": 0, "common_sense": 0, "retired": 0}
    for r in con.execute("SELECT status, rank, COUNT(*) n FROM entries GROUP BY status, rank"):
        if r["status"] == "active":
            counts["active"] += r["n"]
            if r["rank"] in counts:
                counts[r["rank"]] += r["n"]
        elif r["status"] in counts:
            counts[r["status"]] += r["n"]
    counts["reels_scored"] = con.execute("SELECT COUNT(*) FROM reels WHERE status='scored'").fetchone()[0]
    counts["reels_in_play"] = con.execute("SELECT COUNT(*) FROM reels WHERE status='in_play'").fetchone()[0]
    reels = [_reel_dict(r) for r in con.execute("SELECT * FROM reels")]
    reels.sort(key=lambda r: r["id"], reverse=True)
    moves = [{"date": r["date"], "reel": r["reel"], "entry_id": r["entry_id"], "statement": r["statement"],
              "from_state": r["from_state"], "to_state": r["to_state"], "why": r["why"]}
             for r in con.execute(
                 "SELECT h.rowid rid, h.*, e.statement FROM entry_history h JOIN entries e ON e.id = h.entry_id "
                 "ORDER BY h.date DESC, h.rowid DESC LIMIT 20")]
    return {"meta": {"built_at": meta.get("built_at"),
                     "rulebook_version": int(ver) if ver and ver.lstrip("-").isdigit() else ver,
                     "rulebook_updated": meta.get("rulebook_updated")},
            "counts": counts, "reels": reels, "movements": moves}


def entries(con) -> list:
    out = [_entry_dict(r) for r in con.execute("SELECT * FROM entries")]
    out.sort(key=lambda e: (STATUS_ORDER.get(e["status"], 9),
                            RANK_ORDER.get(e["rank"], 9) if e["status"] == "active" else 0,
                            _idnum(e["id"]), e["id"]))
    return out


def entry(con, eid: str) -> dict | None:
    r = con.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
    if r is None:
        return None
    log = [{"reel": x["reel"], "round": x["round"], "t": x["t"], "claim": x["claim"], "result": x["result"],
            "why": x["why"]} for x in con.execute("SELECT * FROM entry_log WHERE entry_id=? ORDER BY rowid", (eid,))]
    hist = [{"date": x["date"], "reel": x["reel"], "from_state": x["from_state"], "to_state": x["to_state"],
             "why": x["why"]} for x in con.execute("SELECT * FROM entry_history WHERE entry_id=? ORDER BY rowid", (eid,))]
    return {"entry": _entry_dict(r), "log": log, "history": hist}


def _candidate(r) -> dict:
    return {"idx": r["idx"], "confidence": r["confidence"], "said": r["said"], "job": r["job"],
            "job_note": r["job_note"], "shown": r["shown"], "on_screen_text": r["on_screen_text"],
            "change": r["change"], "ends": None if r["ends"] is None else bool(r["ends"]),
            "s_job": r["s_job"], "s_shape": r["s_shape"], "s_picture": r["s_picture"], "s_topic": r["s_topic"],
            "total": r["total"], "ends_right": None if r["ends_right"] is None else bool(r["ends_right"]),
            "note": r["note"]}


def _round_dict(con, rid: str, r) -> dict:
    k = r["round"]
    cands = {"book": [], "twin": []}
    for c in con.execute("SELECT * FROM candidates WHERE reel=? AND round=? ORDER BY idx", (rid, k)):
        cands[c["guesser"]].append(_candidate(c))
    claims = [{"entry_id": c["entry_id"], "claim": c["claim"],
               "follows": None if c["follows"] is None else bool(c["follows"]),
               "inverted": bool(c["inverted"]), "came_true": c["came_true"],
               "twin_had_it": None if c["twin_had_it"] is None else bool(c["twin_had_it"]),
               "result": c["result"], "why": c["why"]}
              for c in con.execute("SELECT * FROM claims WHERE reel=? AND round=? ORDER BY idx", (rid, k))]
    surprises = {"both_missed": [], "only_book": [], "only_twin": []}
    for s in con.execute("SELECT * FROM surprises WHERE reel=? AND round=? ORDER BY rowid", (rid, k)):
        surprises[s["kind"]].append(s["text"])
    shots = [{"t": s["t"], "url": f"/shots/{rid}/{k}/{s['file']}"}
             for s in con.execute("SELECT * FROM shots WHERE reel=? AND round=? ORDER BY t", (rid, k))]
    audits = [{"role": a["role"], "files_read": a["files_read"], "outside": json.loads(a["outside"] or "[]")}
              for a in con.execute("SELECT * FROM audits WHERE reel=? AND round=? ORDER BY rowid", (rid, k))]
    return {"round": k, "is_hook": bool(r["is_hook"]), "scored": bool(r["scored"]), "t0": _r2(r["t0"]),
            "t1": _r2(r["t1"]), "actual_said": r["actual_said"], "actual_job": r["actual_job"],
            "actual_summary": r["actual_summary"], "notes": r["notes"],
            "book_expected": _r2(r["book_expected"]), "twin_expected": _r2(r["twin_expected"]),
            "lead": _r2(r["lead"]), "locked_at": r["locked_at"],
            "sealed_when_locked": None if r["sealed_when_locked"] is None else bool(r["sealed_when_locked"]),
            "book_sha": r["book_sha"], "twin_sha": r["twin_sha"], "book_reasoning": r["book_reasoning"],
            "twin_reasoning": r["twin_reasoning"], "candidates": cands, "claims": claims,
            "surprises": surprises, "shots": shots, "audits": audits}


def reel(con, rid: str) -> dict | None:
    r = con.execute("SELECT * FROM reels WHERE id=?", (rid,)).fetchone()
    if r is None:
        return None
    layers = None
    rounds: list = []
    if r["status"] == "scored":
        rows = con.execute("SELECT * FROM layer_scores WHERE reel=?", (rid,)).fetchall()
        if rows:
            layers = {"book": {}, "twin": {}}
            for x in rows:
                layers[x["guesser"]][x["layer"]] = _r2(x["value"])
        rounds = [_round_dict(con, rid, x) for x in con.execute(
            "SELECT * FROM rounds WHERE reel=? ORDER BY is_hook DESC, round", (rid,))]
    return {"reel": _reel_dict(r), "layers": layers, "rounds": rounds}


def _version_dict(r) -> dict:
    def j(x):
        return json.loads(x) if x else None
    return {"version": r["version"], "created": r["created"], "status": r["status"], "request": j(r["request_json"]),
            "rulebook_version": r["rulebook_version"], "rulebook_active": r["rulebook_active"],
            "rulebook_rules": j(r["rulebook_rules"]) or [], "model": r["model"],
            "with_rules": j(r["with_json"]), "without_rules": j(r["without_json"]),
            "metrics": j(r["metrics_json"]) or {"with_rules": None, "without_rules": None},
            "playbook_version": r["playbook_version"], "playbook_reels": r["playbook_reels"],
            "checks": j(r["checks_json"]),
            "error": r["error"], "seconds": r["seconds"], "cost_usd": r["cost_usd"]}


def _script_request(r) -> dict:
    return {"id": r["id"], "created": r["created"], "title": r["title"], "material": r["material"],
            "language": r["language"], "seconds": r["seconds"], "format": r["format"],
            "production": r["production"], "audience": r["audience"], "notes": r["notes"]}


def _versions_of(con, sid: str) -> list:
    return [_version_dict(v) for v in con.execute(
        "SELECT * FROM script_versions WHERE script_id=? ORDER BY version", (sid,))]


def scripts(con) -> list:
    out = [script_summary(_script_request(r), _versions_of(con, r["id"]))
           for r in con.execute("SELECT * FROM scripts")]
    out.sort(key=lambda x: (x["created"] or "", x["id"]), reverse=True)
    return out


def script(con, sid: str) -> dict | None:
    r = con.execute("SELECT * FROM scripts WHERE id=?", (sid,)).fetchone()
    if r is None:
        return None
    return {"request": _script_request(r), "versions": _versions_of(con, sid)}


if __name__ == "__main__":
    print(json.dumps(sync(), indent=2))


METRICS = {"share_rate": "Share rate (shares per 1,000 views)", "views_per_day": "Views per day",
           "views_per_follower": "Views per follower"}
_HELD, _FAILED = ("win", "obvious"), ("loss", "shared_miss")


def _side(counts: dict) -> dict:
    held, scored = counts["held"], counts["scored"]
    return {"held": held, "scored": scored, "reels": len(counts["reels"]),
            "held_rate": round(held / scored, 2) if scored else None}


def performance(con, metric: str = "share_rate") -> dict:
    """For each belief: how often it held on the better-performing reels versus the worse-performing ones."""
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric!r}")
    scored_total = con.execute("SELECT COUNT(*) FROM reels WHERE status='scored'").fetchone()[0]
    rows = con.execute(f"SELECT * FROM reels WHERE status='scored' AND {metric} IS NOT NULL "
                       f"ORDER BY {metric}, id").fetchall()
    out = {"metric": metric, "label": METRICS[metric], "reels_with_metric": len(rows),
           "reels_scored": scored_total, "enough_reels": len(rows) >= 4, "median": None, "reels": [],
           "beliefs": [], "lead_by_side": {"better": None, "worse": None}}
    if not out["enough_reels"]:
        return out
    n = len(rows)
    half = n // 2
    worse, better = rows[:half], rows[n - half:]
    vals = [r[metric] for r in rows]
    out["median"] = round(vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2, 2)
    side_of = {r["id"]: "worse" for r in worse} | {r["id"]: "better" for r in better}
    out["reels"] = [{"id": r["id"], "creator": r["creator"], "value": _r2(r[metric]), "side": side_of[r["id"]],
                     "lead": _r2(r["lead"]), "hook_lead": _r2(r["hook_lead"])}
                    for r in sorted(worse + better, key=lambda r: -r[metric])]
    for s in ("better", "worse"):
        leads = [x["lead"] for x in out["reels"] if x["side"] == s and x["lead"] is not None]
        out["lead_by_side"][s] = round(sum(leads) / len(leads), 2) if leads else None
    tally: dict = {}
    for r in con.execute("SELECT entry_id, reel, result FROM entry_log"):
        side = side_of.get(r["reel"])
        if side is None or r["result"] not in _HELD + _FAILED:
            continue
        c = tally.setdefault(r["entry_id"], {s: {"held": 0, "scored": 0, "reels": set()} for s in ("better", "worse")})[side]
        c["scored"] += 1
        c["held"] += r["result"] in _HELD
        c["reels"].add(r["reel"])
    beliefs = []
    for e in con.execute("SELECT * FROM entries WHERE status IN ('active','common_sense','retired')"):
        t = tally.get(e["id"]) or {s: {"held": 0, "scored": 0, "reels": set()} for s in ("better", "worse")}
        b, w = _side(t["better"]), _side(t["worse"])
        diff = round(b["held_rate"] - w["held_rate"], 2) if b["held_rate"] is not None and w["held_rate"] is not None else None
        if min(b["reels"], w["reels"]) < 2 or min(b["scored"], w["scored"]) < 5 or diff is None:
            verdict = "not enough data"
        elif diff >= 0.20:
            verdict = "goes with doing well"
        elif diff <= -0.20:
            verdict = "goes with doing worse"
        else:
            verdict = "no difference"
        beliefs.append({"id": e["id"], "statement": e["statement"], "rank": e["rank"], "status": e["status"],
                        "better": b, "worse": w, "difference": diff, "verdict": verdict})
    beliefs.sort(key=lambda x: (x["verdict"] == "not enough data", -(x["difference"] or 0), _idnum(x["id"]), x["id"]))
    out["beliefs"] = beliefs
    return out
