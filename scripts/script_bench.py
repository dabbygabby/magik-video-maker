"""Script quality test set (decision 0022, the script pass agreed on 22 Nov 2026).

    .venv/bin/python scripts/script_bench.py [--only reel-037,they-did-it] [--length 60]

The same fixed inputs, written two ways and scored by the same story editor:
- **old**: what the studio did before the pass: the published rulebook with every rule a hard check, 40 s parts,
  no story editor, no outline, the writer at medium effort;
- **new**: the rules draft (must / should / idea strengths), a per-story length (default 60 s), the story editor
  (rewrites from its notes up to `editor_rounds`), an outline first for a brief, the writer at the config's effort.
Inputs: two winning reels from the reel study (their transcript is the source; the original creator's words are
shown next to our scripts), one of the creator's own transcripts, and the creator's test brief.

Writes work/_bench/<run>/report.md (side by side: the original, old, new, the editor's scores and problems) and
the scripts as JSON. Every input costs several Claude calls (Opus); nothing is written into a real story.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples" / "reel-study" / "game"))

from reelgen import retention, rulebook, scriptgen, story_editor, story_length  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.studio import stories, story_outline  # noqa: E402

STUDY = ROOT / "examples" / "reel-study"
INPUTS = [
    {"id": "reel-037", "what": "winning reel: a home tailor (Hindi, animated story)", "study": "reel-037",
     "format": "story", "language": "hindi"},
    {"id": "reel-009", "what": "winning reel: losing users to email verification (English story)", "study": "reel-009",
     "format": "story", "language": "english"},
    {"id": "they-did-it", "what": "your transcript: They Did It", "transcript": "input/They did it.srt",
     "bible": "work/they-did-it-design/bible.json", "format": "story", "language": "hinglish"},
    {"id": "sitting-on-a-desk", "what": "your test brief: Sitting on a desk", "story": "sitting-on-a-desk",
     "format": "story", "language": "hinglish"},
]
BIBLE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["story", "characters"], "properties": {
    "story": {"type": "object", "additionalProperties": False, "required": ["title", "genre", "mood"],
              "properties": {"title": {"type": "string"}, "genre": {"type": "string"}, "mood": {"type": "string"}}},
    "characters": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                              "required": ["id", "name", "role", "look"],
                                              "properties": {k: {"type": "string"} for k in ("id", "name", "role",
                                                                                            "look")}}}}}


def _segments(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"segments": [{"start": 0.0, "duration": 60.0, "text": text}]}, ensure_ascii=False),
                    encoding="utf-8")
    return path


def prepare(inp: dict, folder: Path, cfg: dict) -> dict:
    """The input's source transcript, bible, brief (if any) and, for a winning reel, the original words."""
    out = {"original": None, "brief": None}
    if inp.get("study"):
        import media
        t = media.transcript_of(STUDY / "runs" / inp["study"])
        words = t.get("words") if isinstance(t, dict) else t
        text = " ".join(w.get("w") or w.get("word") or w.get("text", "") for w in words)
        out["original"] = text
        out["source"] = _segments(folder / "source.json", text)
        bible = folder / "bible.json"
        if not bible.exists():
            data = LLM(cfg, folder / "llm").ask("bench_text_bible", {"transcript": text}, schema=BIBLE_SCHEMA,
                                                model=cfg["model_default"], effort="low", max_tokens=3000)
            bible.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        out["bible"] = bible
    elif inp.get("story"):
        raw = stories.load_raw(inp["story"])
        out["brief"] = (raw.get("source") or {}).get("brief") or ""
        out["source"] = _segments(folder / "source.json", out["brief"])
        out["bible"] = stories.abs_path(raw["bible"])
    else:
        out["source"] = ROOT / inp["transcript"]
        out["bible"] = ROOT / inp["bible"]
    return out


def outline(brief: str, bible_path: Path, kind: dict, cfg: dict, folder: Path) -> str:
    """The new way's outline for a brief: Claude's recommended angle (the creator would pick or edit one)."""
    bible = json.loads(Path(bible_path).read_text())
    story = bible.get("story") or {}
    chars = [{"id": c["id"], "name": c["name"], "role": c["role"], "look": (c.get("look") or "")[:160]}
             for c in bible["characters"]]
    sets = [{"id": s.get("id"), "name": s.get("name"), "description": (s.get("description") or "")[:160]}
            for s in bible.get("settings") or []]
    data = LLM(cfg, folder / "llm").ask(
        "studio_story_outline",
        {"brief": brief, "characters": chars, "settings": sets, "genre": story.get("genre", ""),
         "mood": story.get("mood", ""), "kind": f"{kind['format']} ({kind['production']})",
         "language": kind["language"], "length": f"{cfg.get('length_s')} seconds"},
        schema=story_outline.SCHEMA, model=cfg.get("model_script", cfg["model_compose"]),
        effort=cfg.get("outline_effort", "medium"), max_tokens=6000, validate=story_outline._validate, retries=2)
    (folder / "outline.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return story_outline.angle_text(data["angles"][data["recommended"]])


def run_one(inp: dict, root: Path, length: int, old_from: Path | None = None) -> dict:
    folder = root / inp["id"]
    folder.mkdir(parents=True, exist_ok=True)
    base = load_config()
    kind = rulebook.kind_of(inp["format"], "animation", inp["language"])
    src = prepare(inp, folder, base)
    t0 = time.time()

    old_cfg = {**rulebook.for_kind(base, kind), "script_effort": "medium", "story_editor": False}
    kept = json.loads((old_from / inp["id"] / "result.json").read_text()) if old_from else None
    old = kept["old"]["script"] if kept else scriptgen.draft_script(
        src["source"], src["bible"], old_cfg, 1, folder / "llm" / "old", language=inp["language"])

    new_cfg = story_length.scale(rulebook.for_kind(base, kind, rulebook.draft()), length)
    source = src["source"]
    if src["brief"]:
        source = _segments(folder / "outline_source.json", outline(src["brief"], src["bible"], kind, new_cfg, folder))
    ctx = scriptgen.editor_context(source, src["bible"], new_cfg)

    def write(note, prev):
        return scriptgen.draft_script(source, src["bible"], new_cfg, 1, folder / "llm" / "new", note, prev,
                                      inp["language"])
    new = story_editor.write_checked(write, ctx, new_cfg, folder / "llm" / "editor",
                                     rounds=int(new_cfg.get("editor_rounds", 2)))
    old_verdict = kept["old"]["verdict"] if kept else story_editor.review(old, ctx, new_cfg, folder / "llm" / "editor")
    res = {"input": inp, "original": src["original"], "brief": src["brief"],
           "old": {"script": old, "verdict": old_verdict, **measure(old, old_cfg)},
           "new": {"script": new, "verdict": new["editor"]["verdict"], "rounds": new["editor"]["rounds"],
                   "passed": new["editor"]["passed"], **measure(new, new_cfg)},
           "seconds": round(time.time() - t0)}
    (folder / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{inp['id']}: done in {res['seconds']} s", flush=True)
    return res


def measure(script: dict, cfg: dict) -> dict:
    part = script["parts"][0]
    _, dur = retention.estimate_timing(part, cfg)
    return {"words": scriptgen.part_words(part), "seconds_est": round(dur, 1)}


def _lines(script: dict) -> list[str]:
    out = []
    for p in script["parts"]:
        for sc in p["scenes"]:
            for ln in sc["lines"]:
                beat = f"[{ln['beat']}] " if ln.get("beat") else ""
                who = "" if ln["speaker"] == "narrator" else f"**{ln['speaker']}:** "
                out.append(f"- {beat}{who}{ln['hinglish']}")
    return out


SCORES = ("makes_sense", "no_contradictions", "one_arc", "cause_and_effect", "every_line_earns",
          "ending_pays_off_hook", "would_post")


def report(results: list[dict], path: Path) -> None:
    md = ["# Script test set: old way vs new way", "",
          f"Run {path.parent.name}. Old: published rulebook, every rule hard, 40 s, no editor, no outline. New: the "
          "rules draft with strengths, a per-story length, the story editor, an outline first for a brief. The same "
          "story editor scored both (1-5). Your call on each: would you post it?", ""]
    md += ["| Input | Old: score / words / s | New: score / words / s | New passed the editor |", "|---|---|---|---|"]
    for r in results:
        o, n = r["old"], r["new"]
        md.append(f"| {r['input']['id']} | {sum(o['verdict']['scores'].values())}/35 · {o['words']} · "
                  f"{o['seconds_est']} | {sum(n['verdict']['scores'].values())}/35 · {n['words']} · "
                  f"{n['seconds_est']} | {'yes' if n['passed'] else 'no'} ({n['rounds']} writes) |")
    for r in results:
        md += ["", f"## {r['input']['id']}: {r['input']['what']}", ""]
        if r["original"]:
            md += ["**What the original creator said:**", "", "> " + r["original"], ""]
        if r["brief"]:
            md += [f"**Brief:** {r['brief']}", ""]
        md += ["| Score | Old | New |", "|---|---|---|"]
        md += [f"| {s.replace('_', ' ')} | {r['old']['verdict']['scores'][s]} | {r['new']['verdict']['scores'][s]} |"
               for s in SCORES]
        for side in ("old", "new"):
            v = r[side]["verdict"]
            md += ["", f"### {side.capitalize()} ({r[side]['words']} words, about {r[side]['seconds_est']} s)", "",
                   *_lines(r[side]["script"]), "", f"**Editor:** {v.get('summary', '')}", ""]
            md += [f"- {p.get('what', '')} → {p.get('fix', '')}" for p in (v.get("problems") or [])[:6]]
    path.write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--length", type=int, default=60)
    ap.add_argument("--old-from", default="", help="reuse the old-way scripts and scores of an earlier run folder")
    a = ap.parse_args()
    old_from = Path(a.old_from) if a.old_from else None
    chosen = [i for i in INPUTS if not a.only or i["id"] in a.only.split(",")]
    root = ROOT / "work" / "_bench" / datetime.now().strftime("%Y%m%d-%H%M")
    root.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(chosen)) as pool:
        results = list(pool.map(lambda i: run_one(i, root, a.length, old_from), chosen))
    report(results, root / "report.md")
    print("report:", root / "report.md")


if __name__ == "__main__":
    main()
