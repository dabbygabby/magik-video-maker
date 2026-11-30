"""The writers' room on a varied test set (decision 0024): different kinds of reel, languages and sources, so nothing
is tuned to one brief.

    .venv/bin/python scripts/room_bench.py [--only sitting-on-a-desk,upi-explainer]

Each input runs the whole room with the rules draft: research (web), the model reel, three takes (the recommended one
is written, as if the creator picked it), words, punch-up, judges and rewrites, direction. Writes
work/_room_bench/<run>/report.md (copied to reports/room-test.md) for the creator to rate keep / meh / bad. Every input
costs about 15-25 Claude calls; nothing is written into a real story.

    .venv/bin/python scripts/room_bench.py --compare craft_on [--only horror-template]
    .venv/bin/python scripts/room_bench.py --compare rulebook     # the published rules vs the draft (one new phase)

Blind old-vs-new compare: for each of COMPARE_INPUTS it plans and casts once, then writes the script twice with the
same plan, take and cast, the config switch off and on. The two scripts are labelled A and B at random
(work/_room_bench/<run>/compare.md); the key is in key.json. Costs about twice a normal input.
"""
from __future__ import annotations

import argparse
import json
import random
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

COMPARE_INPUTS = [
    {"id": "horror-template", "what": "a new horror brief, written on TheRedRiverr's four analysed templates (Hinglish)",
     "format": "story", "language": "hinglish", "genre": "horror", "channel": "theredriverr",
     "templates": ["yt-LxwOdHFgzks", "yt-V07en4diWog", "yt-l5H4EPcPVdQ", "yt-ubuSQhgGz-E"],
     "brief": "A night-shift ward boy at a small-town government hospital notices that the old man in bed 7 is "
              "discharged every morning, and every night he is back in the same bed, in the same clothes, asking for "
              "the same glass of water."},
    {"id": "speakez-ai", "what": "a SpeakEZ tech brief, no template (English)", "format": "explainer",
     "language": "english", "genre": "tech", "channel": "speakez",
     "brief": "Why an AI chatbot sounds completely sure of itself even when it is making the answer up, and the one "
              "habit that catches it."},
    {"id": "papa-good-morning", "what": "a new Hinglish story brief, no template (comedy)", "format": "story",
     "language": "hinglish",
     "brief": "Ek middle-class papa har subah family WhatsApp group pe 'Good morning' wali phool ki photo bhejte hain; "
              "ek din galti se woh photo, ek bhavuk voice note ke saath, office ke naye boss ko chali jaati hai."},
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


def _arm_text(out: dict | None) -> list[str]:
    """One arm's script in the blind layout (same for A and B)."""
    if not out or "words" not in out:
        return ["_(this arm failed; see key.json)_", ""]
    w = out["words"]
    md = [*_lines(w), ""]
    ops = w.get("openings") or []
    md += ["**Openings:**", ""]
    md += [f"- {o.get('angle', '')}: \"{o.get('line', '')}\" [{o.get('card', '')}]" for o in ops] or ["- (none)"]
    md += ["", f"**Hook card used:** {(ops[0].get('card') if ops else None) or '(none)'}", ""]
    script = out.get("script") or {}
    part = (script.get("parts") or [{}])[0]
    for label, key in (("Send line", "send_line"), ("Vote", "vote"), ("Caption", "caption")):
        val = w.get(key) or part.get(key)
        if val:
            md.append(f"**{label}:** {val}")
    try:
        first = part["scenes"][0]["lines"][:2]
    except (KeyError, IndexError, TypeError):
        first = []
    md += ["", "**First two lines, picture notes:**", ""]
    md += [f"- \"{ln.get('hinglish', '')}\": {ln.get('picture', '')}" for ln in first] or ["- (not directed)"]
    return md + [""]


def run_compare_one(inp: dict, root: Path, switch: str) -> dict:
    """`switch` "rulebook": the newest published rulebook ("off") against the rules draft ("on"), so one new phase is
    tested on top of what is already published; any other switch: the draft with that switch off and on."""
    base = f"_room_bench/{root.name}/{inp['id']}"
    kind = rulebook.kind_of(inp["format"], "animation", inp["language"], inp.get("genre"),
                            writer="template" if inp.get("templates") else "room")
    by_book = switch == "rulebook"
    cfg = rulebook.for_kind(load_config(), kind, rulebook.draft())
    if not by_book:
        cfg = {**cfg, switch: True}
    published = rulebook.for_kind(load_config(), kind, rulebook.current()) if by_book else None
    try:
        source, source_kind, exclude = source_of(inp)
    except Exception as e:  # noqa: BLE001 - a missing source must not lose the other inputs
        return {"input": inp, "ok": False, "arms": {}, "error": f"{type(e).__name__}: {e}"}
    audience = None
    if inp.get("channel"):
        ch = ROOT / "library" / "channels" / f"{inp['channel']}.json"
        if ch.is_file():
            audience = json.loads(ch.read_text(encoding="utf-8")).get("audience")
    plan_id = f"{base}/plan"
    rinp = run.room_input(plan_id, source, source_kind, kind, audience=audience, exclude_reels=exclude,
                          channel=inp.get("channel"), templates=inp.get("templates") or ())
    t0 = time.time()

    def step(m: str) -> None:
        print(f"{inp['id']}: {m} ({time.time() - t0:.0f}s)", flush=True)
    res: dict = {"input": inp, "ok": False, "arms": {}}
    try:
        plan = run.plan_story(plan_id, cfg, rinp, step)
        take = common.chosen_take(plan["takes"])
        bible = run.cast(plan_id, cfg, rinp, take)
        res.update(ok=True, take=take)
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
        step(f"FAILED: {res['error'][:300]}")
        return res
    src = common.room_dir(plan_id)
    for arm, on in (("off", False), ("on", True)):
        arm_id = f"{base}/{arm}"
        try:
            dst = common.room_dir(arm_id)
            for name in ("input.json", "research.json", "model.json", "takes.json"):
                if (src / name).is_file():
                    shutil.copy(src / name, dst / name)
            data = common.read(arm_id, "input.json") or {}
            data["story"] = arm_id
            common.write(arm_id, "input.json", data)
            arm_cfg = (cfg if on else published) if by_book else {**cfg, switch: on}
            # comparing rulebooks, each arm names its own cast (the cast step has rules too); else one shared cast
            arm_bible = run.cast(arm_id, arm_cfg, {**rinp, "story": arm_id}, take) if by_book else bible
            out = run.write_script(arm_id, arm_cfg, {**rinp, "story": arm_id}, arm_bible,
                                   lambda m, a=arm: step(f"[{a}] {m}"))
            res["arms"][arm] = {"ok": True, "out": out}
        except Exception as e:  # noqa: BLE001 - one arm failing must not lose the rest
            res["arms"][arm] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            step(f"{arm} FAILED: {res['arms'][arm]['error'][:300]}")
    return res


def compare_report(results: list[dict], root: Path, switch: str) -> tuple[str, dict]:
    md = ["# Blind compare: two scripts per input", "",
          f"Compared switch `{switch}`. For each input pick A or B without looking at key.json.", ""]
    key: dict = {}
    for r in results:
        inp = r["input"]
        md += ["---", "", f"## {inp['id']}: {inp['what']}", "",
               f"**Brief:** {inp['brief']}" if inp.get("brief") else "**Source:** transcript", ""]
        if not r["ok"]:
            md += [f"**Failed in planning:** {r['error']}", ""]
            continue
        take = r["take"]
        md += [f"**Chosen take:** {take.get('title', '')}: {take.get('story', '')}", ""]
        order = ["off", "on"]
        random.Random(f"{root.name}-{inp['id']}").shuffle(order)
        labels = dict(zip("AB", order))
        key[inp["id"]] = {"labels": labels, "scores": {}}
        for label, arm in labels.items():
            a = r["arms"].get(arm, {"ok": False})
            out = a.get("out") if a.get("ok") else None
            md += [f"### Script {label}", "", *_arm_text(out)]
            (root / f"{inp['id']}_{label}.json").write_text(
                json.dumps(a, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            if out:
                key[inp["id"]]["scores"][label] = {"rounds": out["summary"]["rounds"],
                                                   "room": (out.get("script") or {}).get("room", {})}
    md += ["---", "", "## Your picks", "", "| Input | A or B | Why |", "|---|---|---|"]
    md += [f"| {r['input']['id']} | | |" for r in results]
    return "\n".join(md) + "\n", key


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--compare", default="", help="a config switch (e.g. craft_on) to compare off vs on, blind; "
                    "'rulebook' compares the newest published rulebook (off) with the rules draft (on)")
    a = ap.parse_args()
    load_env()
    if a.compare:
        from reelgen.studio.stories import COMPARE_SWITCHES
        if a.compare not in COMPARE_SWITCHES + ("rulebook",):
            sys.exit(f"--compare must be one of {', '.join(COMPARE_SWITCHES)} or rulebook")
        chosen = [i for i in COMPARE_INPUTS if not a.only or i["id"] in a.only.split(",")]
        if not chosen:
            sys.exit("no compare input matches --only")
        root = ROOT / "work" / "_room_bench" / datetime.now().strftime("%Y%m%d-%H%M")
        root.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(len(chosen)) as pool:
            results = list(pool.map(lambda i: run_compare_one(i, root, a.compare), chosen))
        text, key = compare_report(results, root, a.compare)
        (root / "compare.md").write_text(text, encoding="utf-8")
        (root / "key.json").write_text(json.dumps({"switch": a.compare, **key}, ensure_ascii=False, indent=1,
                                                  default=str), encoding="utf-8")
        if not a.only:
            shutil.copy(root / "compare.md", ROOT / "reports" / f"compare-{a.compare}.md")
        print("compare:", root / "compare.md")
        return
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
