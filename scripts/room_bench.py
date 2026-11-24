"""The writers' room on a varied test set (decision 0024): different kinds of reel, languages and sources, so nothing
is tuned to one brief.

    .venv/bin/python scripts/room_bench.py [--only sitting-on-a-desk,upi-explainer]

Each input runs the whole room with the rules draft: research (web), the model reel, three takes (the recommended one
is written, as if the creator picked it), words, punch-up, judges and rewrites, direction. Writes
work/_room_bench/<run>/report.md (copied to reports/room-test.md) for the creator to rate keep / meh / bad. Every input
costs about 15-25 Claude calls; nothing is written into a real story.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelgen import rulebook, voice_examples  # noqa: E402
from reelgen.config import load_config, load_env  # noqa: E402
from reelgen.room import common, run  # noqa: E402
from reelgen.transcript import load_transcript  # noqa: E402

INPUTS = [
    {"id": "sitting-on-a-desk", "what": "your test brief (comedy, Hinglish)", "format": "story", "language": "hinglish",
     "brief": "It is a story about a guy who loves to code using claude and smoking up along side"},
    {"id": "upi-explainer", "what": "a new explainer brief (Hinglish)", "format": "explainer", "language": "hinglish",
     "brief": "Why a UPI payment sometimes fails at the shop even though the money is cut from your account, and what "
              "actually happens to that money"},
    {"id": "exam-tools-list", "what": "a new list brief (Hinglish)", "format": "list", "language": "hinglish",
     "brief": "Three free AI tools an engineering student should use the week before exams"},
    {"id": "they-did-it", "what": "your transcript: They Did It (Hinglish)", "format": "story", "language": "hinglish",
     "transcript": "input/They did it.srt"},
    {"id": "reel-037", "what": "a winning reel's own story, retold (Hindi)", "format": "story", "language": "hindi",
     "study": "reel-037"},
    {"id": "reel-009", "what": "a winning reel's own story, retold (English)", "format": "story", "language": "english",
     "study": "reel-009"},
]


def source_of(inp: dict) -> tuple[str, str, list[str]]:
    if inp.get("brief"):
        return inp["brief"], "brief", []
    if inp.get("transcript"):
        return " ".join(s["text"] for s in load_transcript(ROOT / inp["transcript"])), "transcript", []
    reel = next(r for r in voice_examples.load_reels() if r["id"] == inp["study"])
    return reel["text"], "transcript", [inp["study"]]      # a study reel is never its own model


def run_one(inp: dict, root: Path) -> dict:
    story = f"_room_bench/{root.name}/{inp['id']}"
    kind = rulebook.kind_of(inp["format"], "animation", inp["language"])
    cfg = rulebook.for_kind(load_config(), kind, rulebook.draft())
    source, source_kind, exclude = source_of(inp)
    rinp = run.room_input(story, source, source_kind, kind, exclude_reels=exclude)
    t0 = time.time()
    log = []

    def step(m: str) -> None:
        log.append(f"{time.time() - t0:5.0f}s {m}")
        print(f"{inp['id']}: {m}", flush=True)
    try:
        plan = run.plan_story(story, cfg, rinp, step)
        out = run.write_script(story, cfg, rinp, None, step)
        res = {"input": inp, "ok": True, "plan": plan, "words": out["words"], "summary": out["summary"],
               "judged": [common.read(story, f"judged_r{r['round']}.json") for r in out["summary"]["rounds"]]}
    except Exception as e:  # noqa: BLE001 - one input failing must not lose the others
        res = {"input": inp, "ok": False, "error": f"{type(e).__name__}: {e}"}
        step(f"FAILED: {res['error'][:300]}")
    res.update(seconds=round(time.time() - t0), log=log)
    (root / f"{inp['id']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def _lines(words: dict) -> list[str]:
    names = common.speaker_names(words)
    return [f"{n}. **{names.get(ln['speaker'], ln['speaker'])}:** {ln['text']}" + (f" _({ln['beat']})_" if ln['beat'] else "")
            for n, ln in enumerate(words["lines"], 1)]


def report(results: list[dict], path: Path) -> None:
    md = ["# The writers' room on a varied test set", "",
          f"Run {path.parent.name}, with the rules draft. For each input: what the research found, the winning reel it "
          "was modelled on, the three takes (the recommended one was written), the final words, and what the judges "
          "said. **Please rate each script keep / meh / bad**, with a word on why.", "",
          "| Input | Model reel | Rounds (viewer mean, next to the winner) | Kept | Time |", "|---|---|---|---|---|"]
    for r in results:
        if not r["ok"]:
            md.append(f"| {r['input']['id']} | failed: {r['error'][:80]} | | | {r['seconds']} s |")
            continue
        rounds = ", ".join(f"{x['mean']}{' (swipe)' if x['swiped'] else ''} / {x['hold_up']}" for x in r["summary"]["rounds"])
        md.append(f"| {r['input']['id']} | {r['plan']['model']['reel']} | {rounds} | round {r['summary']['best']} | "
                  f"{r['seconds']} s |")
    for r in results:
        inp = r["input"]
        md += ["", "---", "", f"## {inp['id']}: {inp['what']}", ""]
        if inp.get("brief"):
            md += [f"**Brief:** {inp['brief']}", ""]
        if not r["ok"]:
            md += [f"**Failed:** {r['error']}", ""]
            continue
        p = r["plan"]
        md += ["**Research (a few of the facts it found):**", ""]
        md += [f"- {f['fact']} ([source]({f['source']}))" for f in (p["research"].get("facts") or [])[:5]]
        md += ["", f"**Modelled on:** {p['model']['reel']} ({p['model'].get('format')}, {p['model'].get('language')}, "
               f"{int(p['model'].get('views') or 0):,} views): {p['model'].get('why', '')}", "", "**The three takes:**", ""]
        for n, t in enumerate(p["takes"]["takes"]):
            mark = " **(recommended, written)**" if n == p["takes"]["recommended"] else ""
            md += [f"{n + 1}. **{t['title']}**{mark}: {t['story']}", ""]
        w = r["words"]
        md += [f"### The script: {w['title']} (about {w['seconds']} s)", "", *_lines(w), "",
               "**Other openings:** " + " / ".join(f"{o['angle']}: \"{o['line']}\" [{o['card']}]" for o in w["openings"][1:]),
               "", f"**End card:** {w['end_card']}", ""]
        best = r["judged"][r["summary"]["best"]]
        for k, v in enumerate(best["viewer"], 1):
            sw = f"swiped at line {v['swiped_at']}" if v.get("swiped_at") else "watched to the end"
            md.append(f"- Viewer {k}: **{v['score']}/10**, {sw}; remembers \"{v.get('remember', '')}\"; would send to "
                      f"{v['send'].get('to', '') if v['send'].get('yes') else 'nobody'}; biggest fix: {v.get('biggest_fix', '')}")
        wv = best["winner"]
        md += [f"- Next to the winner: **{wv['hold_up']}**. {wv.get('verdict', '')}", ""]
    path.write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    load_env()
    chosen = [i for i in INPUTS if not a.only or i["id"] in a.only.split(",")]
    root = ROOT / "work" / "_room_bench" / datetime.now().strftime("%Y%m%d-%H%M")
    root.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(chosen)) as pool:
        results = list(pool.map(lambda i: run_one(i, root), chosen))
    report(results, root / "report.md")
    if not a.only:
        shutil.copy(root / "report.md", ROOT / "reports" / "room-test.md")
    print("report:", root / "report.md")


if __name__ == "__main__":
    main()
