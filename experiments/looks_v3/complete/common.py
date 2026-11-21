"""Shared by the complete experiment's scripts: Claude with answers cached on disk, and the spend counter."""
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

CACHE = HERE / "cache"
SPEND = HERE / "spend.json"
CASES = (("in_a_nutshell", "r5-clown"), ("in_a_nutshell", "r5-gas-tank"), ("in_a_nutshell", "r1-creature"),
         ("in_a_nutshell", "r4-chicken"), ("paper_editorial", "r3-phone"))


def spent() -> dict:
    return json.loads(SPEND.read_text()) if SPEND.is_file() else {"claude": 0, "log": []}


class CachedLLM:
    """`reelgen.llm.LLM` with the answers kept on disk; one real call is counted per attempt the LLM logged."""

    def __init__(self, tag: str):
        self.cfg = load_config()
        self.log_dir = HERE / "llm" / tag
        self.real = None

    def ask(self, name, variables, *, images=None, schema=None, model=None, validate=None, **kw):
        self.real = self.real or LLM(self.cfg, self.log_dir)
        h = hashlib.sha256()
        h.update(self.real.render_prompt(name, variables).encode())
        h.update(json.dumps(schema, sort_keys=True).encode() + str(model).encode())
        for p in images or []:
            h.update(hashlib.sha256(Path(p).read_bytes()).digest())
        path = CACHE / f"{name}_{h.hexdigest()[:16]}.json"
        if path.is_file():
            data = json.loads(path.read_text())
            if validate:
                validate(data)
            return data
        before = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
        t = time.time()
        try:
            data = self.real.ask(name, variables, images=images, schema=schema, model=model, validate=validate, **kw)
        finally:
            after = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
            log = spent()
            log["claude"] += max(1, after - before)
            log["log"].append({"what": name, "seconds": round(time.time() - t, 1), "at": time.strftime("%H:%M:%S")})
            SPEND.write_text(json.dumps(log, indent=1))
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
        return data


def look_rows(look: str) -> tuple[Path, list[dict]]:
    td = ROOT / "library/looks" / look / "trace"
    return td, json.loads((td / "subjects.json").read_text())
