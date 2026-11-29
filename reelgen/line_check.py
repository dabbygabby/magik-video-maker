"""Line check: one still per spoken line of a made reel, and a vision model's verdict on whether the frame shows
what the line says (the person, the thing it names, the place)."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from reelgen.job import StageError
from reelgen.studio.story_animation import video_frames

KEY_BEATS = {"hook", "turn", "rehook", "reveal"}

SCHEMA = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"},
                       "verdict": {"type": "string", "enum": ["yes", "partly", "no"]},
                       "shows": {"type": "string"}, "missing": {"type": "string"},
                       "fix": {"type": "string", "enum": ["plan", "drawing", "none"]},
                       "matters": {"type": "string", "enum": ["high", "low", "none"]}},
        "required": ["n", "verdict", "shows", "missing", "fix", "matters"], "additionalProperties": False}}},
    "required": ["lines"], "additionalProperties": False}


def _read(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def line_times(job_dir: Path) -> list[dict]:
    job_dir = Path(job_dir)
    lines = _read(job_dir / "lines.json")
    plan = _read(job_dir / "plan.json") if (job_dir / "plan.json").is_file() else {}
    beats = {(b.get("scene"), b.get("i")): b.get("beat") or "" for b in plan.get("beats") or []}
    shots = plan.get("shots") or []
    rows = []
    for idx, ln in enumerate(lines):
        start, end = float(ln.get("start", 0)), float(ln.get("end", 0))
        t = round((start + end) / 2, 3)
        shot = None
        for s in shots:
            if float(s["start"]) <= t < float(s["end"]):
                shot = s["id"]
                break
        else:
            if shots:
                shot = shots[-1]["id"]
        beat = beats.get((ln.get("scene"), ln.get("i")), "")
        rows.append({"i": idx, "scene": ln.get("scene"), "line": ln.get("i"), "speaker": ln.get("speaker"),
                     "text": ln.get("hinglish", ""), "start": start, "end": end, "t": t,
                     "beat": beat, "key": beat in KEY_BEATS, "shot": shot})
    return rows


def _llm(cfg: dict, log_dir: Path):
    from reelgen.llm import LLM
    return LLM(cfg, Path(log_dir))


def _list_text(rows: list[dict]) -> str:
    out = []
    for k, r in enumerate(rows, 1):
        beat = f"[{r['beat']}] " if r.get("beat") else ""
        out.append(f'Image {k}: {beat}{str(r.get("speaker") or "").upper()}: "{r["text"]}"')
    return "\n".join(out)


def _validator(k: int):
    def validate(ans) -> None:
        got = [x.get("n") for x in (ans or {}).get("lines") or []]
        if sorted(got) != list(range(1, k + 1)):
            raise ValueError(f"Give exactly one answer per image, n = 1..{k}; got {got}")
    return validate


def hook_card(job_dir: Path) -> str:
    """The on-screen hook card: the plan's `hook` card (s5_plan puts the part's hook_text there), else part.json's."""
    plan = _read(job_dir / "plan.json") if (job_dir / "plan.json").is_file() else {}
    for c in (plan or {}).get("cards") or []:
        if c.get("kind") == "hook" and c.get("text"):
            return str(c["text"])
    pj = job_dir / "part.json"
    return str((_read(pj) or {}).get("hook_text") or "") if pj.is_file() else ""


def check(job_dir: Path, cfg: dict, video: Path | None = None, step=print) -> dict:
    job_dir = Path(job_dir)
    video = Path(video) if video else job_dir / f"{job_dir.name}.mp4"
    if not video.is_file():
        raise StageError(f"no rendered reel to check: {video}")
    if not (job_dir / "lines.json").is_file():
        raise StageError(f"no lines.json in {job_dir}")
    rows = line_times(job_dir)
    if not rows:
        raise StageError(f"lines.json in {job_dir} has no lines")
    hook = hook_card(job_dir)
    step(f"Taking {len(rows)} stills")
    stills = video_frames(video, [r["t"] for r in rows], float(cfg.get("fps", 30)), job_dir / "line_check")
    size = max(1, int(cfg.get("line_check_batch", 8)))
    batches = [list(range(a, min(a + size, len(rows)))) for a in range(0, len(rows), size)]
    llm = _llm(cfg, job_dir / "llm")
    model = cfg.get("line_check_model") or cfg["model_default"]
    effort = cfg.get("line_check_effort", "low")

    def run(b: int) -> list[dict]:
        idx = batches[b]
        part = [rows[i] for i in idx]
        hook_text = (f'The first image also carries the on-screen hook card, which reads: "{hook}". Judge it as part '
                     "of image 1." if b == 0 and hook else "")
        ans = llm.ask("line_check", {"count": str(len(idx)), "lines": _list_text(part), "hook": hook_text},
                      schema=SCHEMA, model=model, effort=effort, max_tokens=4000,
                      images=[Path(stills[i]) for i in idx], validate=_validator(len(idx)), retries=1)
        by_n = {int(x["n"]): x for x in ans["lines"]}
        return [by_n[n] for n in range(1, len(idx) + 1)]

    step(f"Asking about {len(batches)} batch(es)")
    with ThreadPoolExecutor(max_workers=min(4, len(batches))) as ex:
        answers = list(ex.map(run, range(len(batches))))
    out = []
    for b, idx in enumerate(batches):
        for i, a in zip(idx, answers[b]):
            out.append({**rows[i], "verdict": a["verdict"], "shows": a["shows"], "missing": a["missing"],
                        "fix": a["fix"], "matters": a.get("matters", "low" if a["verdict"] != "yes" else "none"),
                        "still": Path(stills[i]).relative_to(job_dir).as_posix()})
    count = lambda v: sum(1 for r in out if r["verdict"] == v)  # noqa: E731
    result = {"made_at": datetime.now().isoformat(timespec="seconds"), "video": video.name, "lines": out,
              "summary": {"yes": count("yes"), "partly": count("partly"), "no": count("no"),
                          "key_no": sum(1 for r in out if r["verdict"] == "no" and r["key"]),
                          "to_fix": len(failing({"lines": out}))}}
    (job_dir / "line_check.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def failing(result: dict, key_only: bool = True) -> list[dict]:
    """The lines worth acting on: the picture is wrong ("no"), or it misses something that matters ("partly" with
    `matters` high), on a key line (hook, turn, rehook, reveal) unless `key_only` is false."""
    return [r for r in result.get("lines") or []
            if (r.get("verdict") == "no" or (r.get("verdict") == "partly" and r.get("matters") == "high"))
            and (r.get("key") or not key_only)]


def notes_by_shot(rows: list[dict]) -> dict[str, str]:
    notes: dict[str, list[str]] = {}
    for r in rows:
        if not r.get("shot"):
            continue
        beat = r.get("beat") or "line"
        notes.setdefault(r["shot"], []).append(
            f'Line "{r.get("text", "")}" ({beat}): the frame shows {r.get("shows", "")}, '
            f'but the line names {r.get("missing", "")}. Show it.')
    return {k: " ".join(v) for k, v in notes.items()}


def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / "line_check.json"
    return _read(p) if p.is_file() else None
