"""The genre of every studied reel (horror, tech, finance ...), so lessons carry across channels by kind.

    python genres.py backfill [--runs DIR] [--out DIR] [--force]   # every reel without a genre (one Sonnet call each)
    python genres.py show [--runs DIR]

New reels get their genre from the anatomy (`anatomy.py`, field `genre`). Reels taken apart before that get it from a
backfill, which reads the anatomy and the start of the transcript, writes `genre` into `runs/<reel>/anatomy.json` and
keeps an audit list in `runs/genres.json` (genre, why, model, when). A reel whose anatomy has no genre yet falls back to
the audit list. The base list matches ReelGen's `reelgen.rulebook.GENRES`; a channel file
(`library/channels/<id>.json`, folder overridable with REEL_STUDY_CHANNELS) may add its own genre.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

GENRES = ["horror", "mystery", "tech", "business", "finance", "education", "science", "comedy", "drama", "lifestyle",
          "health", "news", "other"]
CHANNELS_DIR = Path(os.environ.get("REEL_STUDY_CHANNELS") or (Path(__file__).resolve().parents[3] / "library" / "channels"))
AUDIT_NAME = "genres.json"
MODEL = "claude-sonnet-5-5"

import claude_call  # noqa: E402
import deal  # noqa: E402

RUNS = deal.RUNS
CALL = claude_call.ask  # tests replace it: CALL(blocks, schema, model=...) -> {"data", "model", "cost_usd"}
MEANINGS = {
    "horror": "ghost, haunting, fear and scary stories", "mystery": "unsolved cases, crime, puzzles, true-crime",
    "tech": "software, gadgets, AI, apps, how technology works", "business": "companies, startups, work, marketing, careers",
    "finance": "money, investing, saving, tax, markets", "education": "teaching, study help, exams, how-to lessons",
    "science": "physics, nature, space, the body, how the world works", "comedy": "jokes, skits, memes, the joke is the point",
    "drama": "human stories, relationships, family, emotional tales", "lifestyle": "food, travel, fashion, home, daily life",
    "health": "fitness, medicine, mind, wellbeing", "news": "current events and what happened this week",
    "other": "none of the above",
}
BRIEF = (
    "Decide the genre of one short video from its anatomy and its words. Pick exactly one genre from the list. "
    "Judge the subject, not the style: a funny reel about money is finance unless the comedy is the point; a ghost "
    "story told as a joke is comedy."
)


def _read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _slug(x) -> str:
    return str(x or "").strip().lower()


def all_genres(channels_dir: Path | None = None) -> list[str]:
    """The base genres plus any genre a channel file names that is not in it yet ("other" stays last)."""
    out = [g for g in GENRES if g != "other"]
    folder = Path(channels_dir or CHANNELS_DIR)
    try:
        files = sorted(folder.glob("*.json"))
    except OSError:
        files = []
    for f in files:
        ch = _read(f)
        g = _slug(ch.get("genre")) if isinstance(ch, dict) else ""
        if g and g not in out and g != "other":
            out.append(g)
    return out + ["other"]


def load_audit(runs: Path) -> dict[str, dict]:
    """reel -> its audit entry from runs/genres.json ({} when there is none)."""
    data = _read(Path(runs) / AUDIT_NAME)
    rows = data.get("reels") if isinstance(data, dict) else None
    return {r["reel"]: r for r in rows or [] if isinstance(r, dict) and r.get("reel") and r.get("genre")}


def genre_of(run_dir: Path, audit: dict | None = None) -> str | None:
    """A reel's genre: its anatomy's, else the backfill audit's, else None."""
    run_dir = Path(run_dir)
    an = _read(run_dir / "anatomy.json")
    if isinstance(an, dict) and an.get("genre"):
        return str(an["genre"])
    if audit is None:
        audit = load_audit(run_dir.parent)
    g = (audit.get(run_dir.name) or {}).get("genre")
    return str(g) if g else None


def _sealed(run: Path) -> bool:
    p = run / "seal.json"
    try:
        return p.exists() and bool(json.loads(p.read_text(encoding="utf-8")).get("sealed"))
    except (OSError, ValueError):
        return True


def genres_by_reel(runs: Path) -> dict[str, str]:
    """reel -> genre for every reel folder that is not being played and has one."""
    runs = Path(runs)
    audit = load_audit(runs)
    out: dict[str, str] = {}
    try:
        folders = sorted(p for p in runs.iterdir() if p.is_dir() and p.name.startswith("reel-"))
    except OSError:
        return out
    for run in folders:
        if _sealed(run):
            continue
        g = genre_of(run, audit)
        if g:
            out[run.name] = g
    return out


# ------------------------------------------------------------------ classify and backfill

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _words(run: Path, limit: int = 250) -> str:
    import anatomy  # here, not on top: anatomy imports this module
    try:
        tr = anatomy.transcript(run)
    except Exception:  # noqa: BLE001  (no transcript in this checkout)
        return ""
    words = [str(w.get("w") or w.get("word") or "") for w in tr.get("words") or [] if isinstance(w, dict)]
    if not any(words):
        words = " ".join(str(p.get("text") or "") for p in tr.get("phrases") or [] if isinstance(p, dict)).split()
    return " ".join([w for w in words if w][:limit])


def classify(reel: str, runs: Path, call=None) -> dict:
    """One call: the genre of one reel, from its anatomy and the start of its words."""
    call = call or CALL
    run = Path(runs) / reel
    an = _read(run / "anatomy.json") or {}
    r = an.get("read") or {}
    allowed = all_genres()
    lines = [f"- {g}: {MEANINGS.get(g, 'a genre the channels use')}" for g in allowed]
    facts = [f"format: {an.get('format')}", f"production: {an.get('production')}", f"topic: {r.get('topic')}",
             f"audience: {r.get('audience')}", f"structure: {r.get('structure')}",
             f"hook said: {(r.get('hook') or {}).get('said')}", f"emotions: {', '.join(r.get('emotions') or [])}",
             f"last line: {(r.get('ending') or {}).get('last_line')}"]
    blocks = [{"type": "text", "text": BRIEF}, {"type": "text", "text": "## Genres\n" + "\n".join(lines)},
              {"type": "text", "text": "## The reel's anatomy\n" + "\n".join(facts)}]
    words = _words(run)
    if words:
        blocks.append({"type": "text", "text": "## The first words\n" + words})
    schema = {"type": "object", "additionalProperties": False, "required": ["genre", "why"],
              "properties": {"genre": {"type": "string", "enum": allowed}, "why": {"type": "string"}}}
    res = call(blocks, schema, model=MODEL)
    data = res.get("data") or {}
    genre = _slug(data.get("genre"))
    if genre not in allowed:
        raise ValueError(f"{reel}: {data.get('genre')!r} is not one of the genres")
    return {"genre": genre, "why": str(data.get("why") or ""), "model": res.get("model") or MODEL,
            "cost_usd": res.get("cost_usd")}


def _set_genre(path: Path, genre: str) -> bool:
    """Put genre into an anatomy.json right after "production" (same JSON formatting). True when it changed."""
    an = _read(path)
    if not isinstance(an, dict) or an.get("genre") == genre:
        return False
    if "genre" in an:
        an["genre"] = genre
    else:
        new = {}
        for k, v in an.items():
            new[k] = v
            if k == "production":
                new["genre"] = genre
        if "genre" not in new:
            new["genre"] = genre
        an = new
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(an, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return True


def backfill(runs: Path = RUNS, out: Path | None = None, force: bool = False, workers: int = 4, log=print) -> dict:
    """Give every reel a genre; `runs` is read, `out` (default: runs) is written."""
    runs = Path(runs)
    out = Path(out) if out else runs
    audit = load_audit(out)
    known_audit = load_audit(runs)
    reels = [p.parent for p in sorted(runs.glob("reel-*/anatomy.json")) if not _sealed(p.parent)]
    result: dict = {"done": [], "reused": [], "failed": {}}
    entries: dict[str, dict] = dict(audit)
    todo: list[Path] = []
    found: dict[str, dict] = {}
    for run in reels:
        g = None
        for folder in (out, runs):
            an = _read(folder / run.name / "anatomy.json")
            if isinstance(an, dict) and an.get("genre"):
                g = ("anatomy", str(an["genre"]), None)
                break
        if g is None:
            e = audit.get(run.name) or known_audit.get(run.name)
            if e:
                g = ("backfill", str(e["genre"]), e)
        if g and not force:
            found[run.name] = {"source": g[0], "genre": g[1], "entry": g[2]}
            result["reused"].append(run.name)
        else:
            todo.append(run)

    def one(run: Path):
        return run.name, classify(run.name, runs)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [(run, pool.submit(one, run)) for run in todo]
        for run, fut in futures:
            try:
                reel, c = fut.result()
            except Exception as exc:  # noqa: BLE001
                result["failed"][run.name] = str(exc)
                log(f"{run.name}: failed ({exc})")
                continue
            entries[reel] = {"reel": reel, "genre": c["genre"], "why": c["why"], "model": c["model"], "at": _now(),
                             "source": "backfill"}
            found[reel] = {"source": "backfill", "genre": c["genre"], "entry": entries[reel]}
            result["done"].append(reel)
            log(f"{reel}: {c['genre']}")
    for reel, f in found.items():
        if f["source"] == "anatomy" and reel not in entries:
            entries[reel] = {"reel": reel, "genre": f["genre"], "why": "", "model": None, "at": _now(),
                             "source": "anatomy"}
        elif f["source"] == "backfill" and reel not in entries and f["entry"]:
            entries[reel] = f["entry"]
        target = out / reel / "anatomy.json"
        if target.exists():
            _set_genre(target, f["genre"])
    out.mkdir(parents=True, exist_ok=True)
    doc = {"version": 1, "genres": all_genres(), "updated": _now(),
           "reels": [entries[k] for k in sorted(entries)]}
    tmp = out / (AUDIT_NAME + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out / AUDIT_NAME)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bf = sub.add_parser("backfill")
    bf.add_argument("--runs", type=Path, default=RUNS)
    bf.add_argument("--out", type=Path, default=None)
    bf.add_argument("--force", action="store_true")
    bf.add_argument("--workers", type=int, default=4)
    sh = sub.add_parser("show")
    sh.add_argument("--runs", type=Path, default=RUNS)
    a = ap.parse_args()
    if a.cmd == "backfill":
        print(json.dumps(backfill(a.runs, a.out, force=a.force, workers=a.workers), indent=2))
    else:
        got = genres_by_reel(a.runs)
        counts: dict[str, int] = {}
        for reel, g in got.items():
            print(reel, g)
            counts[g] = counts.get(g, 0) + 1
        print(json.dumps(dict(sorted(counts.items(), key=lambda kv: -kv[1]))))


if __name__ == "__main__":
    main()
