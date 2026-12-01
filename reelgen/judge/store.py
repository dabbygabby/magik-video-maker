"""Where a judge lives.

In git, `judges/<id>/`: `judge.json` (what it judges, its creators, its bar rule), `clips.json` (ids, titles,
views and labels, never what anyone said), `test.json` (the
test has started), `calibration.json`, `bar.json`, `ledger.json` (every run: seed, names, a hash of
the words, scores) and `controls/` (the creator's own loved and hated script). On this machine only, `library/judges/<id>/` (git-ignored):
`texts.json` (what the clips say), `answers/`, `scripts/`, `runs/`, `verdicts.json`, `llm/`."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from reelgen.config import ROOT

SHARED = ROOT / "judges"
LOCAL = ROOT / "library" / "judges"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,59}$")
TOLD = ("dialogue", "narration", "mixed")
RULES = ("top_tier", "percentile", "fixed")
RATINGS = ("keep", "meh", "bad")


class JudgeError(ValueError):
    """Anything the person can fix, said plainly."""


def check_id(jid: str) -> str:
    if not isinstance(jid, str) or not ID_RE.match(jid):
        raise JudgeError("a judge id is 2-40 lowercase letters, digits and dashes")
    return jid


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise JudgeError(f"a script name is letters, digits, dashes and underscores, not {name!r}")
    return name


def shared(jid: str) -> Path:
    return SHARED / check_id(jid)


def local(jid: str) -> Path:
    return LOCAL / check_id(jid)


def read(p: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except ValueError as exc:
        raise JudgeError(f"{p} is not readable JSON: {exc}") from exc


def write(p: Path, data: Any) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def lock(jid: str, what: str = "", wait: bool = True) -> Iterator[None]:
    """One change to a judge (or one process on one run, `what`) at a time, across processes."""
    d = local(jid)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f".lock{'-' + check_name(what) if what else ''}", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise JudgeError(f"{what} is being asked by another process right now") from None
        yield


DEFAULT_BAR = {"rule": "percentile", "q": 0.8, "screen_n": 5, "confirm_n": 10, "second_n": 5, "control_gap": 5}


def validate(d: dict[str, Any]) -> dict[str, Any]:
    from reelgen import rulebook
    out = dict(d)
    check_id(out.get("id"))
    if not str(out.get("name") or "").strip():
        raise JudgeError("a judge needs a name")
    if out.get("language") not in rulebook.LANGUAGES:
        raise JudgeError(f"the language is one of {', '.join(rulebook.LANGUAGES)}")
    if out.get("told") not in TOLD:
        raise JudgeError(f"told is one of {', '.join(TOLD)}")
    out.setdefault("genre", "other")
    out.setdefault("judge", "claude-opus-5-5")
    out.setdefault("second", "claude-sonnet-5-5")
    for k in ("judge", "second"):
        if not re.match(r"^[a-z0-9][a-z0-9.-]{1,59}$", str(out[k])):
            raise JudgeError(f"not a model name: {out[k]!r}")
    if out["judge"] == out["second"]:
        raise JudgeError("the second model has to be another model")
    out.setdefault("rounds", [3, 2])
    out.setdefault("trust_auc", 0.70)
    if not 0.5 < float(out["trust_auc"]) <= 1:
        raise JudgeError("trust_auc is above 0.5 (a coin) and at most 1")
    bar = {**DEFAULT_BAR, **(out.get("bar") or {})}
    if bar["rule"] not in RULES:
        raise JudgeError(f"the bar's rule is one of {', '.join(RULES)}")
    if bar["rule"] == "top_tier" and not out.get("top_views"):
        raise JudgeError("the top_tier bar needs top_views")
    if bar["rule"] == "fixed" and not isinstance(bar.get("line"), (int, float)):
        raise JudgeError("a fixed bar needs its line")
    if not 0 < float(bar["q"]) < 1:
        raise JudgeError("the bar's q is between 0 and 1")
    if any(int(bar[k]) < 1 for k in ("screen_n", "confirm_n", "second_n")):
        raise JudgeError("a stage needs at least one jury")
    out["bar"] = bar
    out.setdefault("creators", [])
    out.setdefault("filters", {})
    return out


def load(jid: str) -> dict[str, Any]:
    d = read(shared(jid) / "judge.json")
    if not d:
        raise JudgeError(f"there is no judge {jid!r} (judges/ has: {', '.join(ids()) or 'none'})")
    return validate(d)


def save(d: dict[str, Any]) -> dict[str, Any]:
    d = validate(d)
    write(shared(d["id"]) / "judge.json", d)
    return d


def ids() -> list[str]:
    return sorted(p.parent.name for p in SHARED.glob("*/judge.json")) if SHARED.is_dir() else []


def for_kind(language: str, genre: str, told: str) -> list[str]:
    """The judges a kind of reel may use: the same language, genre and way of telling. A judge is never borrowed by
    another kind."""
    return [i for i in ids() if (d := load(i))["language"] == language and d["genre"] == genre and d["told"] == told]


def ledger(jid: str) -> list[dict[str, Any]]:
    return (read(shared(jid) / "ledger.json") or {}).get("runs") or []


def record(jid: str, entry: dict[str, Any]) -> None:
    """Every run in git, by seed: a seed or a script's words can't be used again from another checkout or machine."""
    rows = [r for r in ledger(jid) if r["run"] != entry["run"]] + [entry]
    write(shared(jid) / "ledger.json", {"runs": rows})


def control_path(jid: str, name: str) -> Path:
    return shared(jid) / "controls" / f"{check_name(name)}.txt"


def clips(jid: str) -> list[dict[str, Any]]:
    return (read(shared(jid) / "clips.json") or {}).get("clips") or []


def texts(jid: str) -> dict[str, str]:
    return read(local(jid) / "texts.json") or {}


def items(jid: str) -> list[dict[str, Any]]:
    """The set with its words, in the set's order. Every clip must have words: a jury drawn from a part of the set
    would not be the calibrated judge."""
    cs, tx = clips(jid), texts(jid)
    missing = [c["id"] for c in cs if not tx.get(c["id"])]
    if not cs:
        raise JudgeError(f"judge {jid} has no clips yet (reelgen judge build {jid})")
    if missing:
        raise JudgeError(f"{len(missing)} of {len(cs)} clips have no words on this machine (reelgen judge fetch {jid})")
    return [{**c, "text": tx[c["id"]]} for c in cs]


def fingerprint(jid: str) -> str:
    """What calibration and the bar belong to: the clips, their labels and words, the models and the question asked."""
    d = load(jid)
    h = hashlib.sha256()
    for p in items(jid):
        h.update(json.dumps([p["id"], p["ch"], p["label"], p["views"], p["text"]], ensure_ascii=False).encode())
    h.update(json.dumps([d["judge"], d["second"], d["language"], d["told"], d.get("what"), d.get("spread"), d.get("question"),
                         (ROOT / "prompts" / "judge_clips.md").read_text(encoding="utf-8")]).encode())
    return h.hexdigest()[:16]


def script_path(jid: str, name: str) -> Path:
    return local(jid) / "scripts" / f"{check_name(name)}.txt"


def run_files(jid: str) -> list[Path]:
    d = local(jid) / "runs"
    return sorted(d.glob("*.json")) if d.is_dir() else []
