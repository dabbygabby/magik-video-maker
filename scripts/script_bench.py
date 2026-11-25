"""Script quality test set (decision 0022's script pass, then decision 0023 on 22 Nov 2026).

    .venv/bin/python scripts/script_bench.py [--only reel-037,they-did-it] [--tries 2] [--length 60] [--no-hooks]

The same fixed inputs, written two ways and scored by the same (current) story editor:
- **before**: the scripts the published rules wrote in the newest earlier run that has the input (its `new` side),
  read again by today's editor so both sides are judged alike;
- **now**: the rules draft (decision 0023: the writer reads winning reels of the same kind, whole sentences, no
  invented numbers, Claude chooses each part's length unless --length is given, a retention plan, re-hooks), the
  story editor, an outline first for a brief; `--tries` independent tries, the first one also through the hooks step
  (five hooks and the mid-part send line) so the report shows the reel as it would be voiced.
Inputs: two winning reels from the reel study (their transcript is the source; the original creator's words are
shown next to our scripts, and that reel is never one of the writer's examples), one of the creator's own
transcripts, and the creator's test brief.

Writes work/_bench/<run>/report.md and each input's result.json. Every input costs several Claude calls (Opus);
nothing is written into a real story.
"""
from __future__ import annotations

import argparse
import re
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples" / "reel-study" / "game"))

from reelgen import retention, rulebook, scriptgen, story_editor, story_length, voice_examples  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import WORK  # noqa: E402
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
         "language": kind["language"], "length": story_outline._length(cfg)},
        schema=story_outline.SCHEMA, model=cfg.get("model_script", cfg["model_compose"]),
        effort=cfg.get("outline_effort", "medium"), max_tokens=6000, validate=story_outline._validate, retries=2)
    (folder / "outline.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return story_outline.angle_text(data["angles"][data["recommended"]])


def baseline(inp_id: str, root: Path) -> dict | None:
    """The newest earlier run's result for this input (its `new` side was written by the published rules)."""
    for run in sorted((root.parent).iterdir(), reverse=True):
        f = run / inp_id / "result.json"
        if run != root and f.is_file():
            data = json.loads(f.read_text())
            side = data.get("new") or data.get("now", [{}])[0]
            if side.get("script"):
                return {"run": run.name, "script": side["script"]}
    return None


def run_one(inp: dict, root: Path, length: int | None, tries: int, hooks: bool) -> dict:
    folder = root / inp["id"]
    folder.mkdir(parents=True, exist_ok=True)
    base = load_config()
    kind = rulebook.kind_of(inp["format"], "animation", inp["language"])
    src = prepare(inp, folder, base)
    t0 = time.time()
    cfg = rulebook.for_kind(base, kind, rulebook.draft())
    cfg = story_length.scale(cfg, length) if length else dict(cfg, length_auto=True)
    if inp.get("study"):
        cfg["examples_exclude"] = [inp["study"]]       # the source reel is never one of its own examples
    source = src["source"]
    if src["brief"]:
        source = _segments(folder / "outline_source.json", outline(src["brief"], src["bible"], kind, cfg, folder))
    ctx = scriptgen.editor_context(source, src["bible"], cfg)
    source_text = " ".join(s["text"] for s in scriptgen.load_transcript(source))

    def one_try(n: int) -> dict:
        def write(note, prev):
            return scriptgen.draft_script(source, src["bible"], cfg, 1, folder / "llm" / f"now{n}", note, prev,
                                          inp["language"])
        script = story_editor.write_checked(write, ctx, cfg, folder / "llm" / f"editor{n}",
                                            rounds=int(cfg.get("editor_rounds", 2)))
        out = {"try": n, "script": script, "verdict": script["editor"]["verdict"], "rounds": script["editor"]["rounds"],
               "passed": script["editor"]["passed"], **measure(script, cfg, source_text)}
        if hooks and n == 1:
            story = f"_bench/{root.name}/{inp['id']}/hooked"
            (WORK / story).mkdir(parents=True, exist_ok=True)
            (WORK / story / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
            scriptgen.punch_up(story, src["bible"], cfg, language=inp["language"])
            hooked = json.loads((WORK / story / "script.json").read_text())
            out["hooked"] = {"script": hooked, **measure(hooked, cfg, source_text)}
        print(f"{inp['id']}: try {n} done", flush=True)
        return out
    with ThreadPoolExecutor(tries) as pool:
        now = list(pool.map(one_try, range(1, tries + 1)))
    before = baseline(inp["id"], root)
    if before:
        before["verdict"] = story_editor.review(before["script"], ctx, cfg, folder / "llm" / "editor_before")
        before.update(measure(before["script"], cfg, source_text))
    res = {"input": inp, "original": src["original"], "brief": src["brief"], "before": before, "now": now,
           "seconds": round(time.time() - t0)}
    (folder / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{inp['id']}: done in {res['seconds']} s", flush=True)
    return res


def measure(script: dict, cfg: dict, source_text: str = "") -> dict:
    """Words, the chosen and the estimated length, how it speaks, and where the send line sits."""
    part = script["parts"][0]
    lines, dur = retention.estimate_timing(part, cfg)
    spoken = [ln["hinglish"] for sc in part["scenes"] for ln in sc["lines"] if ln.get("beat") not in ("hook", "cta")]
    sp = voice_examples.speech(spoken)
    known = set(scriptgen.digit_groups(source_text))
    invented = [tok for x in spoken for tok in x.split() if re.search(r"\d", tok)
                and not set(scriptgen.digit_groups(tok)) <= known]
    flat = [ln for sc in part["scenes"] for ln in sc["lines"]]
    cta = next((i for i, ln in enumerate(flat) if ln.get("beat") == "cta"), None)
    send = None
    if cta is not None:
        words_before = sum(len(scriptgen.line_tokens(ln["hinglish"])) for ln in flat[:cta])
        send = round(100 * words_before / max(1, sum(len(scriptgen.line_tokens(ln["hinglish"])) for ln in flat)))
    return {"words": scriptgen.part_words(part), "seconds_est": round(dur, 1), "seconds_chosen": part.get("seconds"),
            "fragment_share": sp["fragment_share"], "words_per_sentence": sp["words_per_sentence"],
            "invented_numbers": invented, "send_at_pct": send}


def _lines(script: dict) -> list[str]:
    out = []
    for p in script["parts"]:
        for sc in p["scenes"]:
            for ln in sc["lines"]:
                beat = f"[{ln['beat']}] " if ln.get("beat") else ""
                who = "" if ln["speaker"] == "narrator" else f"**{ln['speaker']}:** "
                out.append(f"- {beat}{who}{ln['hinglish']}")
    return out


SCORES = story_editor.SCORES


def _total(v: dict) -> str:
    return f"{sum(v['scores'].values())}/{5 * len(SCORES)}"


def _facts(m: dict) -> str:
    chosen = f", written for {m['seconds_chosen']} s" if m.get("seconds_chosen") else ""
    send = f" · send line {m['send_at_pct']}% in" if m.get("send_at_pct") is not None else ""
    inv = ", ".join(m["invented_numbers"][:6]) or "none"
    return (f"{m['words']} words, about {m['seconds_est']} s{chosen} · fragments {m['fragment_share']:.0%} · "
            f"{m['words_per_sentence']} words a sentence · numbers not in the source: {inv}{send}")


def _plan(script: dict) -> list[str]:
    p = script["parts"][0]
    out = []
    if p.get("seconds_why"):
        out.append(f"**Why {p.get('seconds')} s:** {p['seconds_why']}")
    pl = p.get("plan") or {}
    if pl:
        out.append(f"**Plan:** promise: {pl.get('promise', '')} · value: {pl.get('value', '')} · pull: "
                   f"{pl.get('pull', '')} · re-hooks: {'; '.join(pl.get('rehooks') or []) or 'none'}")
    if p.get("hook_text"):
        out.append(f"**Hook card:** {p['hook_text']} · **end card:** {p.get('cta_text', '')}")
    return out


def _side(title: str, m: dict, script: dict, verdict: dict | None) -> list[str]:
    md = ["", f"### {title}", "", _facts(m), "", *_plan(script), "", *_lines(script), ""]
    if verdict:
        md += [f"**Editor ({_total(verdict)}):** {verdict.get('summary', '')}", ""]
        md += [f"- {p.get('what', '')} → {p.get('fix', '')}" for p in (verdict.get("problems") or [])[:6]]
    return md


def report(results: list[dict], path: Path) -> None:
    md = ["# Script test set: before vs now (decision 0023)", "",
          f"Run {path.parent.name}. **Before:** what the published rules wrote (the newest earlier run). **Now:** the "
          "rules draft: the writer reads winning reels of the same kind, whole spoken sentences, no invented numbers, "
          "Claude picks the length, a plan for what keeps viewers watching, re-hooks, and (try 1) the hooks step with "
          "the send line mid-part. Today's story editor scored both sides (1-5 each).", ""]
    md += ["| Input | Before | " + " | ".join(f"Now, try {n['try']}" for n in results[0]["now"]) + " |",
           "|---|---|" + "---|" * len(results[0]["now"])]
    for r in results:
        b = r["before"]
        cells = [f"{_total(b['verdict'])} · {b['fragment_share']:.0%} fragments · {b['seconds_est']} s" if b else "-"]
        cells += [f"{_total(n['verdict'])} · {n['fragment_share']:.0%} fragments · {n['seconds_chosen']} s"
                  f"{' · passed' if n['passed'] else ''}" for n in r["now"]]
        md.append(f"| {r['input']['id']} | " + " | ".join(cells) + " |")
    for r in results:
        md += ["", f"## {r['input']['id']}: {r['input']['what']}", ""]
        if r["original"]:
            md += ["**What the original creator said:**", "", "> " + r["original"], ""]
        if r["brief"]:
            md += [f"**Brief:** {r['brief']}", ""]
        sides = ([("Before", r["before"]["verdict"])] if r["before"] else []) + \
                [(f"Now {n['try']}", n["verdict"]) for n in r["now"]]
        md += ["| Score | " + " | ".join(s for s, _ in sides) + " |", "|---|" + "---|" * len(sides)]
        md += [f"| {s.replace('_', ' ')} | " + " | ".join(str(v["scores"].get(s, "-")) for _, v in sides) + " |"
               for s in SCORES]
        if r["before"]:
            md += _side(f"Before (run {r['before']['run']})", r["before"], r["before"]["script"], r["before"]["verdict"])
        for n in r["now"]:
            if n.get("hooked"):
                md += _side(f"Now, try {n['try']}, with its hook and send line", n["hooked"], n["hooked"]["script"],
                            n["verdict"])
            else:
                md += _side(f"Now, try {n['try']}", n, n["script"], n["verdict"])
    path.write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--tries", type=int, default=2)
    ap.add_argument("--length", type=int, default=0, help="a fixed length in seconds (default: Claude decides)")
    ap.add_argument("--no-hooks", action="store_true", help="skip the hooks step on try 1")
    a = ap.parse_args()
    chosen = [i for i in INPUTS if not a.only or i["id"] in a.only.split(",")]
    root = ROOT / "work" / "_bench" / datetime.now().strftime("%Y%m%d-%H%M")
    root.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(chosen)) as pool:
        results = list(pool.map(lambda i: run_one(i, root, a.length or None, a.tries, not a.no_hooks), chosen))
    report(results, root / "report.md")
    print("report:", root / "report.md")


if __name__ == "__main__":
    main()
