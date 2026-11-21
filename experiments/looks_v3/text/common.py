"""Shared by the text experiment's scripts: the two looks' type subjects, and Claude / Jev with answers cached on disk."""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.looktrace import jev  # noqa: E402

LOOKS = ("in_a_nutshell", "paper_editorial")
CACHE = HERE / "cache"
SPEND = HERE / "spend.json"


def trace_dir(look: str) -> Path:
    return ROOT / "library" / "looks" / look / "trace"


def subjects(look: str) -> list[dict]:
    return json.loads((trace_dir(look) / "subjects.json").read_text())


def clean_png(look: str, ref: int) -> Path:
    return trace_dir(look) / "refs" / f"{ref}_clean.png"


def type_subjects(look: str, ref: int | None = None) -> list[dict]:
    return [s for s in subjects(look) if s["kind"] == "type" and (ref is None or s["ref"] == ref)]


def _spend(kind: str, seconds: float, what: str) -> None:
    data = json.loads(SPEND.read_text()) if SPEND.is_file() else {"claude": 0, "jev": 0, "log": []}
    data[kind] += 1
    data["log"].append({"kind": kind, "what": what, "seconds": round(seconds, 1), "at": time.strftime("%H:%M:%S")})
    SPEND.write_text(json.dumps(data, indent=1))


def spent() -> dict:
    data = json.loads(SPEND.read_text()) if SPEND.is_file() else {"claude": 0, "jev": 0}
    return {"claude": data["claude"], "jev": data["jev"]}


class CachedLLM:
    """`reelgen.llm.LLM` with the answers kept on disk. Counts one Claude call per attempt the real LLM logged."""

    def __init__(self, tag: str):
        self.cfg = load_config()
        self.log_dir = HERE / "llm" / tag
        self.real = None

    def ask(self, name, variables, *, images=None, schema=None, model=None, validate=None, **kw):
        real = self.real or LLM(self.cfg, self.log_dir)
        self.real = real
        h = hashlib.sha256()
        h.update(real.render_prompt(name, variables).encode())
        h.update(json.dumps(schema, sort_keys=True).encode())
        h.update(str(model).encode() + str(kw.get("effort")).encode())
        for p in images or []:
            h.update(hashlib.sha256(Path(p).read_bytes()).digest())
        path = CACHE / f"claude_{name}_{h.hexdigest()[:16]}.json"
        if path.is_file():
            data = json.loads(path.read_text())
            if validate:
                validate(data)
            return data
        before = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
        t = time.time()
        try:
            data = real.ask(name, variables, images=images, schema=schema, model=model, validate=validate, **kw)
        finally:
            after = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
            for _ in range(max(1, after - before)):
                _spend("claude", time.time() - t, name)
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
        return data


def cached_ask(state: dict, questions: dict, **kw) -> dict:
    """`jev.ask` with the answers kept on disk (keyed by the pictures' bytes and the questions)."""
    h = hashlib.sha256()

    def walk(v):
        if isinstance(v, jev.IMG):
            h.update(v.data.encode())
        elif isinstance(v, dict):
            for k in sorted(v):
                h.update(str(k).encode())
                walk(v[k])
        elif isinstance(v, list):
            for x in v:
                walk(x)
        else:
            h.update(str(v).encode())
    walk(state)
    walk(questions)
    path = CACHE / f"jev_{h.hexdigest()[:16]}.json"
    if path.is_file():
        return json.loads(path.read_text())
    t = time.time()
    try:
        reply = jev.ask(state, questions, **kw)
    finally:
        _spend("jev", time.time() - t, f"{len(questions)} questions")
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(reply, indent=1))
    return reply


def model_for(cfg: dict) -> str:
    return cfg.get("model_look") or cfg["model_compose"]
