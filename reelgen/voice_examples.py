"""How winning reels talk: pick study transcripts as writer examples and measure how a text speaks."""

from __future__ import annotations

import json
import re
import statistics
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from reelgen.config import ROOT

STUDY = ROOT / "examples" / "reel-study" / "runs"
GENRE_MIN = 2   # a genre leads the pick only when the study has at least this many usable reels of it
LANG = {"hinglish": "hin", "hindi": "hin", "english": "eng"}  # our story language -> the study's code

_END = re.compile(r"[.?!।…][\"'”’)\]]*$")
_WORD = re.compile(r"[^\W_]", re.UNICODE)


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _words(words: list) -> list[str]:
    out = []
    for w in words:
        t = w.get("w") or w.get("word") or w.get("text") if isinstance(w, dict) else w
        if isinstance(t, str) and t.strip():
            out.append(t.strip())
    return out


def _tokens(reel: dict, folder: Path) -> list[str]:
    bd = reel.get("breakdown")
    if bd:
        tj = Path(bd) / "transcript.json"
        if tj.is_file():
            toks = _words(_json(tj).get("words") or [])
            if toks:
                return toks
    pieces = folder / "vault" / "pieces.json"
    if pieces.is_file():
        words = []
        for p in _json(pieces).get("pieces") or []:
            words.extend(p.get("words") or [])
        return _words(words)
    return []


def study_genres(runs: Path) -> dict[str, str]:
    """The study's audit list of genres, {reel: genre} (`<runs>/genres.json`); {} when it is missing or bad."""
    try:
        rows = _json(Path(runs) / "genres.json").get("reels") or []
        return {str(r["reel"]): str(r["genre"]).strip().lower() for r in rows
                if isinstance(r, dict) and r.get("reel") and r.get("genre")}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def reel_genre(folder: Path, anatomy: dict, audit: dict[str, str]) -> str:
    """A reel's genre: its anatomy's, else the audit list's, else ""."""
    g = anatomy.get("genre") if isinstance(anatomy, dict) else None
    if isinstance(g, str) and g.strip():
        return g.strip().lower()
    return audit.get(Path(folder).name, "")


@lru_cache(maxsize=None)
def _load(runs: str) -> list[dict]:
    reels = []
    audit = study_genres(Path(runs))
    for folder in sorted(Path(runs).glob("*")):
        try:
            anatomy = _json(folder / "anatomy.json")
            meta = _json(folder / "vault" / "reel.json")
            tokens = _tokens(meta, folder)
        except (OSError, ValueError):
            continue
        if not tokens:
            continue
        measured = anatomy.get("measured") or {}
        lang = str(measured.get("language") or "")
        reels.append({
            "id": folder.name,
            "creator": meta.get("creator") or "",
            "views": int(meta.get("views") or 0),
            "format": anatomy.get("format") or "",
            "production": anatomy.get("production") or "",
            "genre": reel_genre(folder, anatomy, audit),
            "language": "hin" if lang.startswith("hi") else lang,
            "duration": float(measured.get("duration_s") or meta.get("duration") or 0),
            "text": " ".join(tokens),
            "tokens": tokens,
        })
    return reels


def load_reels(runs: Path = STUDY) -> list[dict]:
    """Every study reel with its words (cached per runs path)."""
    return _load(str(runs))


load_reels.cache_clear = _load.cache_clear  # type: ignore[attr-defined]


def pick(kind: dict | None, n: int = 3, exclude: Iterable[str] = (), runs: Path = STUDY,
         min_words: int = 40) -> list[dict]:
    """The n study reels that best match `kind`: format, then language, then production, then views. When the kind has
    a genre and the study has at least GENRE_MIN usable reels of it, the genre comes first."""
    kind = kind or {}
    skip = set(exclude)
    lang = LANG.get(kind.get("language") or "", kind.get("language"))
    reels = [r for r in load_reels(runs) if r["id"] not in skip and len(r["tokens"]) >= min_words]
    genre = kind.get("genre") or ""
    lead = bool(genre) and sum(r["genre"] == genre for r in reels) >= GENRE_MIN
    reels.sort(key=lambda r: ((r["genre"] == genre,) if lead else ()) + (
        bool(kind.get("format")) and r["format"] == kind["format"],
        bool(lang) and r["language"] == lang,
        bool(kind.get("production")) and r["production"] == kind["production"],
        r["views"],
    ), reverse=True)
    return reels[:n]


def examples_text(kind: dict | None, n: int = 3, max_words: int = 320, exclude: Iterable[str] = (),
                  runs: Path = STUDY) -> str:
    """The picked reels as a prompt block, or "" when there are none."""
    blocks = []
    for i, r in enumerate(pick(kind, n, exclude, runs), 1):
        toks = r["tokens"]
        text = " ".join(toks[:max_words]) + " …" if len(toks) > max_words else r["text"]
        lang = "Hindi" if r["language"] == "hin" else "English"
        blocks.append(
            f"### Example {i}: a {r['format']} reel ({r['production']}, {lang}), {r['views']:,} views, "
            f"about {r['duration']:.0f} s\n<words>\n{text}\n</words>"
        )
    return "\n\n".join(blocks)


def _is_word(t: str) -> bool:
    return bool(_WORD.search(t))


def sentences(tokens: list[str]) -> list[list[str]]:
    """Split tokens into sentences at . ? ! । … (punctuation-only tokens are dropped)."""
    out, cur = [], []
    for t in tokens:
        if not _is_word(t):
            continue
        cur.append(t)
        if _END.search(t):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def speech(lines: list[str] | str) -> dict:
    """How a text speaks: sentence length, fragments and numbers."""
    chunks = [lines] if isinstance(lines, str) else list(lines)
    sents = []
    for chunk in chunks:
        sents.extend(sentences(chunk.split()))
    lens = [len(s) for s in sents]
    words = sum(lens)
    if not lens:
        return {"words": 0, "sentences": 0, "words_per_sentence": 0.0, "median_words_per_sentence": 0.0,
                "fragment_share": 0.0, "numbers": 0}
    return {
        "words": words,
        "sentences": len(lens),
        "words_per_sentence": round(words / len(lens), 1),
        "median_words_per_sentence": float(statistics.median(lens)),
        "fragment_share": round(sum(1 for n in lens if n <= 4) / len(lens), 2),
        "numbers": sum(1 for s in sents for t in s if any(c.isdigit() for c in t)),
    }


def numbers_per_min(numbers: int, seconds: float) -> float:
    """Numbers spoken per minute (0.0 without a duration)."""
    return round(numbers * 60 / seconds, 1) if seconds > 0 else 0.0


def norms(kind: dict | None, runs: Path = STUDY, min_reels: int = 4) -> dict:
    """The study's speech numbers for reels of the same format (all reels when too few share it)."""
    reels = load_reels(runs)
    if not reels:
        return {"n": 0}
    fmt = (kind or {}).get("format")
    same = [r for r in reels if fmt and r["format"] == fmt]
    used, label = (same, fmt) if len(same) >= min_reels else (reels, "all")
    stats = [(speech(r["text"]), r["duration"]) for r in used]     # one text: a list would make each token a line

    def q(vals: list[float], i: int) -> float:
        return round(statistics.quantiles(vals, n=4, method="inclusive")[i], 2) if len(vals) > 1 else round(vals[0], 2)

    return {
        "n": len(used),
        "format": label,
        "fragment_share_q3": q([s["fragment_share"] for s, _ in stats], 2),
        "numbers_per_min_q3": q([numbers_per_min(s["numbers"], d) for s, d in stats], 2),
        "median_words_q1": q([s["median_words_per_sentence"] for s, _ in stats], 0),
    }
