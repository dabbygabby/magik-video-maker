"""API cost of one run, summed from the per-call logs a stage wrote."""
from __future__ import annotations

import json
from typing import Any

from reelgen.job import Job

# model -> (input $/Mtok, output $/Mtok, cache-read $/Mtok)
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


def _price(model: str):
    if model in PRICES:
        return PRICES[model]
    for k, v in PRICES.items():  # dated ids like claude-sonnet-5-5-20260101
        if model.startswith(k):
            return v
    return None


def run_cost(job: Job, since: float) -> dict[str, Any]:
    """Sum llm logs whose file mtime is >= since. Returns
    {"models": {model: {calls, input, output, cache_read, cache_write, cost}}, "total": float,
     "unknown": bool, "elevenlabs": {"calls": n, "seconds": s}}.
    cost is a float, or None for an unknown model (tokens only)."""
    models: dict[str, dict] = {}
    if job.llm_dir.exists():
        for p in sorted(job.llm_dir.glob("*.json")):
            try:
                if p.stat().st_mtime < since:
                    continue
                rec = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            usage = rec.get("usage") or {}
            if not usage:
                continue
            model = rec.get("served_by") or rec.get("model") or "unknown"
            if rec.get("backend") == "claude_code":
                model += " (Claude session)"    # subscription usage, not API billing
            m = models.setdefault(model, dict(calls=0, input=0, output=0, cache_read=0, cache_write=0))
            m["calls"] += 1
            m["input"] += int(usage.get("input_tokens") or 0)
            m["output"] += int(usage.get("output_tokens") or 0)
            m["cache_read"] += int(usage.get("cache_read_input_tokens") or 0)
            m["cache_write"] += int(usage.get("cache_creation_input_tokens") or 0)
    total, unknown = 0.0, False
    for model, m in models.items():
        if model.endswith(" (Claude session)"):
            m["cost"] = 0.0
            continue
        pr = _price(model)
        if pr is None:
            m["cost"], unknown = None, True
            continue
        m["cost"] = (m["input"] * pr[0] + m["output"] * pr[1] + m["cache_read"] * pr[2]) / 1e6
        total += m["cost"]

    eleven = {"calls": 0, "seconds": 0.0}
    raw = job.path("words_raw.json")
    if raw.exists() and raw.stat().st_mtime >= since:
        try:
            data = json.loads(raw.read_text())
        except (OSError, ValueError):
            data = {}
        if (data.get("settings") or {}).get("engine") == "elevenlabs":
            eleven = {"calls": 1, "seconds": float(data.get("duration") or 0.0)}
    return {"models": models, "total": total, "unknown": unknown, "elevenlabs": eleven}


def format_cost(c: dict) -> tuple[str, list[str]]:
    """(total string, detail lines)."""
    parts = []
    for model, m in c["models"].items():
        cost = "?" if m["cost"] is None else f"${m['cost']:.2f}"
        parts.append(f"{model} {m['calls']} call(s), {m['input'] + m['cache_read']:,} in / {m['output']:,} out, {cost}")
    tot = f"${c['total']:.2f}" + ("+?" if c["unknown"] else "")
    el = c["elevenlabs"]
    if el["calls"]:
        parts.append(f"ElevenLabs Scribe {el['calls']} call, {el['seconds']:.0f}s audio")
    return tot, parts
