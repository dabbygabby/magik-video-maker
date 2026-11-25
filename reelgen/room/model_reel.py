"""Writers' room stage 2: pick the winning study reel whose shape the new reel follows."""
from __future__ import annotations

from pathlib import Path

from reelgen import voice_examples
from reelgen.room import common
from reelgen.voice_examples import STUDY


def _read(reel_id: str, runs: Path) -> dict:
    p = Path(runs) / reel_id / "anatomy.json"
    if not p.is_file():
        return {}
    import json
    return (json.loads(p.read_text(encoding="utf-8")).get("read") or {})


def candidates(kind: dict, exclude=(), n: int = 12, runs: Path = STUDY) -> list[dict]:
    skip = set(exclude)
    lang = voice_examples.LANG.get((kind or {}).get("language") or "", (kind or {}).get("language"))
    fmt = (kind or {}).get("format")
    reels = [r for r in voice_examples.load_reels(runs)
             if r["id"] not in skip and len(r["tokens"]) >= 40 and (Path(runs) / r["id"] / "anatomy.json").is_file()]
    reels.sort(key=lambda r: (bool(fmt) and r["format"] == fmt, bool(lang) and r["language"] == lang, r["views"]),
               reverse=True)
    out = []
    for r in reels[:n]:
        read = _read(r["id"], runs)
        out.append({"id": r["id"], "format": r["format"], "production": r["production"], "language": r["language"],
                    "views": r["views"], "duration": r["duration"], "topic": read.get("topic") or "",
                    "format_detail": read.get("format_detail") or "", "structure": read.get("structure") or ""})
    return out


SCHEMA = {
    "type": "object",
    "properties": {"reel": {"type": "string"}, "why": {"type": "string"},
                   "also": {"type": "array", "items": {"type": "string"}}},
    "required": ["reel", "why", "also"],
    "additionalProperties": False,
}


def _validator(ids: set[str]):
    def validate(data: dict) -> None:
        errs = []
        if data.get("reel") not in ids:
            errs.append(f"reel must be one of the listed ids: {sorted(ids)}")
        also = data.get("also") or []
        if len(also) > 2:
            errs.append("name at most 2 runners-up")
        for a in also:
            if a not in ids:
                errs.append(f"runner-up {a!r} is not a listed id")
            if a == data.get("reel"):
                errs.append("a runner-up cannot be the chosen reel")
        if errs:
            raise ValueError("\n".join(errs))
    return validate


def _block(c: dict) -> str:
    return (f"### {c['id']}\n{c['format']} reel ({c['production']}, {c['language']}), {int(c['views']):,} views, "
            f"{float(c['duration'] or 0):.0f} s\nAbout: {c['topic']}\nFormat: {c['format_detail']}\n"
            f"How it is built: {c['structure']}")


def build(reel_id: str, why: str, also: list[str], runs=STUDY) -> dict:
    reel = next((r for r in voice_examples.load_reels(runs) if r["id"] == reel_id), None)
    if reel is None:
        raise ValueError(f"no study reel {reel_id!r}")
    read = _read(reel_id, runs)
    return {
        "reel": reel_id, "why": why, "also": list(also), "views": reel["views"], "format": reel["format"],
        "production": reel["production"], "language": reel["language"], "duration": reel["duration"],
        "transcript": reel["text"], "beats": list(read.get("beats") or []), "structure": read.get("structure") or "",
        "payoff": (read.get("payoff") or {}).get("what") or "", "notable": list(read.get("notable") or []),
        "devices": [f"{d.get('device', '')}: {d.get('what', '')}" for d in read.get("retention_devices") or []],
    }


def run(story: str, cfg: dict, inp: dict, research: dict | None) -> dict:
    cands = candidates(inp["kind"], inp.get("exclude_reels") or ())
    if not cands:
        raise ValueError("the reel study has no reels to model on")
    desc = inp["source"][:3000]
    if inp.get("telling"):
        desc += f"\n\nThe creator's telling: {inp['telling']}"
    if research and research.get("topic"):
        desc += f"\n\nWhat it is about: {research['topic']}"
    variables = {"story": desc, "kind": common.kind_text(inp["kind"]), "audience": common.audience(cfg, inp),
                 "candidates": "\n\n".join(_block(c) for c in cands)}
    model, effort = common.model_for(cfg, "pick")
    ans = common.llm(cfg, story).ask("room_model", variables, schema=SCHEMA, model=model, effort=effort,
                                     max_tokens=2000, validate=_validator({c["id"] for c in cands}), retries=2)
    data = build(ans["reel"], ans["why"], ans["also"])
    common.write(story, "model.json", data)
    return data
