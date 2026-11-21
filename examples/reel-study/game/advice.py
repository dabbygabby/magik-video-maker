"""Creator advice: reels that teach content creation, what they teach, and how it sits with what we already know.

    python advice.py make reel-012 [--force]
    python advice.py all [--force]          # every played reel with an anatomy and no advice file yet
    python advice.py show reel-012

Runs after a reel's anatomy (never while its run is sealed, so no guesser can see a reel's own advice):
1. Jev decides whether the reel teaches making content (one yes/no judgment on its transcript, on-screen text and
   topic). Most reels do not; they stop here.
2. Opus writes down each piece of advice in general words (briefs/advisor.md): its aspect, the platform it is for,
   whether it can be seen inside a reel, and whether the reel follows it itself.
3. Jev compares each piece of in-reel advice with every pattern and belief we have: agrees, contradicts or unrelated.
Advice that backs a pattern or belief is shown with it ("creators say so too"). New or clashing in-reel advice is a
lead for the next research pass, which checks it against what the winning reels really do (research.py); only then
can it become a pattern or a hypothesis for the game. Off-screen advice (posting times, hashtags) is kept on a shelf
to read; nothing uses it. Saved as runs/<reel>/advice.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import claude_call  # noqa: E402
import deal  # noqa: E402
import jev_judge  # noqa: E402
import ledger  # noqa: E402
import playbook  # noqa: E402

RUNS = anatomy.RUNS
BRIEF = HERE / "briefs" / "advisor.md"
CALL = claude_call.ask       # tests replace it: CALL(blocks, schema) -> {"data", "seconds", "model", "cost_usd"}
JEV = jev_judge._ask         # tests replace it: JEV(state, questions, assets) -> {"answers", "usage"}
TEACHES = 0.5                # Jev's yes-probability above which a reel counts as teaching content creation
MATCH = 0.6                  # Jev's probability above which advice agrees with / contradicts a belief (tested on
                             # known pairs, 21 Nov 2026: with the strict wording below 0.6 keeps true matches and drops
                             # "merely compatible" ones)
MAX_ITEMS = 10
MAX_ATTEMPTS = 3
ASPECTS = ["hook", "promise_proof", "structure", "pacing", "turns", "visuals", "on_screen_text", "sound",
           "ending_ask", "emotion", "language", "off_screen"]
PLATFORMS = ["short_video", "any_social", "text_post", "other"]


class AdviceError(Exception):
    pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _dump(path: Path, data) -> None:
    tmp = Path(path).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _text(s: str) -> dict:
    return {"type": "text", "text": s}


def _screen_text(an: dict) -> str:
    seen, out = set(), []
    for f in (an.get("read") or {}).get("frames") or []:
        t = str(f.get("text") or "").strip()
        if t and t not in seen:
            seen.add(t)
            out.append(f"{f.get('t')} s: {t}")
    return "\n".join(out)


# ------------------------------------------------------------------ 1. does it teach content creation?

TEACHES_Q = {"teaches": {
    "type": "noul",
    "instructions": ("Does this short video teach or give advice about making content for social media or short "
                     "videos: hooks, scripts, editing, captions, retention, posting, growing an audience, or what "
                     "platforms reward or punish? Judge from `transcript`, `on_screen_text` and `topic`."),
    "criteria": {"true": "Yes: some of what it says or shows is advice a creator could apply to their own content.",
                 "false": ("No: it teaches another subject (a tool, a business, a skill, a story) or only uses good "
                           "technique without talking about it.")}}}


def detect(an: dict, tr: dict) -> tuple[float, int]:
    state = {"topic": (an.get("read") or {}).get("topic", ""), "format": an.get("format"),
             "transcript": str(tr.get("text") or " ".join(str(w.get("w", "")) for w in tr.get("words") or []))[:60000],
             "on_screen_text": _screen_text(an)[:20000]}
    resp = JEV(state, TEACHES_Q, {})
    return float(resp["answers"]["teaches"].get("noul", 0.0)), int((resp.get("usage") or {}).get("input_tokens", 0))


# ------------------------------------------------------------------ 2. what does it teach?

def _s() -> dict:
    return {"type": "string"}


def _e(values: list[str]) -> dict:
    return {"type": "string", "enum": values}


def schema() -> dict:
    item = {"type": "object", "additionalProperties": False,
            "properties": {"advice": _s(), "quote": _s(), "t": {"type": "number"}, "aspect": _e(ASPECTS),
                           "platform": _e(PLATFORMS), "visible": _e(["in_reel", "off_screen"]),
                           "followed_here": _e(["yes", "no", "not_applicable"]), "followed_why": _s()}}
    item["required"] = list(item["properties"])
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "maxItems": MAX_ITEMS, "items": item}}}


def problems(data: object, words: list[str], creators: set[str]) -> list[str]:
    import runner  # quote and creator checks shared with the hypothesis writer
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return ["the answer must be an object with an `items` list"]
    out = []
    if len(data["items"]) > MAX_ITEMS:
        out.append(f"at most {MAX_ITEMS} items")
    for i, it in enumerate(data["items"], 1):
        adv = str(it.get("advice") or "").strip()
        if not adv:
            out.append(f"item {i}: `advice` is empty")
            continue
        runs = runner.quoted_runs(adv, words)
        if runs:
            out.append(f"item {i}: `advice` quotes the reel ('{runs[0]}'); say it in general words and put the "
                       "reel's words in `quote`")
        low = adv.lower()
        named = [c for c in creators if c in low]
        if named:
            out.append(f"item {i}: `advice` names a creator ({named[0]}); state it for any creator")
        if it.get("aspect") == "off_screen" and it.get("visible") == "in_reel":
            out.append(f"item {i}: an off_screen aspect cannot be visible in_reel")
    return out


def extract(reel: str, an: dict, tr: dict, creators: set[str]) -> tuple[list[dict], dict]:
    import runner
    lines = [f"- {float(p['start']):.1f}-{float(p['end']):.1f}: {p['text']}" for p in tr.get("phrases") or []]
    blocks = [_text(BRIEF.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()),
              _text("## Transcript (seconds: words)\n" + ("\n".join(lines) or str(tr.get("text") or ""))),
              _text("## Text on screen (second: text)\n" + (_screen_text(an) or "(none)")),
              _text("## The reel's anatomy\n" + anatomy.summary_md(an))]
    words = runner._words_of(" ".join(w.get("w", "") for w in tr.get("words") or []))
    extra: list[dict] = []
    attempts, seconds, cost = 0, 0.0, 0.0
    while True:
        attempts += 1
        res = CALL(blocks + extra, schema())
        seconds += float(res.get("seconds") or 0.0)
        cost += float(res.get("cost_usd") or 0.0)
        bad = problems(res["data"], words, creators)
        if not bad or attempts >= MAX_ATTEMPTS:
            break
        extra = [_text("Your last answer had these problems; fix them:\n" + "\n".join(f"- {p}" for p in bad))]
    items = [it for it in (res["data"] or {}).get("items") or [] if str(it.get("advice") or "").strip()]
    if bad:   # still wrong after the last try: keep only the items that are fine on their own
        keep = []
        for it in items:
            if not problems({"items": [it]}, words, creators):
                keep.append(it)
        items = keep
    return items, {"model": res.get("model"), "seconds": round(seconds, 1), "cost_usd": round(cost, 4),
                   "attempts": attempts, "left_out": bad, "prompt_text": "\n\n".join(b["text"] for b in blocks)}


# ------------------------------------------------------------------ 3. how does it sit with what we know?

def beliefs(book: dict, pb: dict) -> list[dict]:
    """Everything advice is compared with: the playbook's patterns, proven and confirmed beliefs, and the hypotheses
    being tested (techniques are left out: they are one reel's moves, not claims)."""
    out = [{"id": p["id"], "text": p["statement"]} for p in playbook.active_patterns(pb)]
    seen = set()
    for e in playbook.proven(book) + playbook.confirmed(book) + playbook.testing(book):
        if e["id"] not in seen:
            seen.add(e["id"])
            out.append({"id": e["id"], "text": e["statement"]})
    return out


def match_questions(ids: list[str]) -> dict:
    """One question per belief, each naming its belief by id (`beliefs.P05`): in one numbered list of 45 beliefs Jev
    mixed up the positions."""
    return {f"q_{bid}": {
        "type": "choice",
        "instructions": (f"Compare the creator's advice in `advice` with the belief `beliefs.{bid}`, both about how "
                         "short videos are made. Decide whether they speak about the same specific thing (the same "
                         "part of the video and the same choice) and, if so, whether they point the same way."),
        "criteria": {"agrees": ("Same specific thing, same direction: following the advice is doing what the belief "
                                "says, or the belief is a concrete case of it."),
                     "contradicts": "Same specific thing, opposite direction: following the advice breaks the belief.",
                     "unrelated": ("Different things (for example the opening words versus what is on screen, or the "
                                   "structure versus the pacing), merely compatible good practice, or advice for another "
                                   "medium (a text post) that says nothing about the video.")}}
        for bid in ids}


def match(items: list[dict], bl: list[dict]) -> int:
    """Fill each in-reel item's `agrees`, `contradicts`, `match_p` and `status`; returns Jev input tokens used."""
    tokens = 0
    ids = [b["id"] for b in bl]
    for it in items:
        it["agrees"], it["contradicts"], it["match_p"] = [], [], {}
        if it.get("visible") != "in_reel" or it.get("aspect") == "off_screen":
            it["status"] = "off_screen"
            continue
        if bl:
            state = {"advice": it["advice"], "beliefs": {b["id"]: b["text"] for b in bl}}
            resp = JEV(state, match_questions(ids), {})
            tokens += int((resp.get("usage") or {}).get("input_tokens", 0))
            for bid in ids:
                p = (resp["answers"].get(f"q_{bid}") or {}).get("probabilities") or {}
                pa, pc = float(p.get("agrees", 0.0)), float(p.get("contradicts", 0.0))
                if max(pa, pc) >= 0.3:
                    it["match_p"][bid] = {"agrees": round(pa, 2), "contradicts": round(pc, 2)}
                if pa >= MATCH:
                    it["agrees"].append(bid)
                if pc >= MATCH:
                    it["contradicts"].append(bid)
        it["status"] = "clashes" if it["contradicts"] else "backs" if it["agrees"] else "new"
    return tokens


def rematch(runs: Path = RUNS, rulebook: Path = ledger.RULEBOOK, pb_path: Path | None = None, log=print) -> int:
    """Compare every saved piece of advice again with today's patterns and beliefs (they change with every pass)."""
    book = ledger.load_rulebook(rulebook)
    bl = beliefs(book, playbook.load(pb_path or playbook.PLAYBOOK))
    n = 0
    for reel, rec in load_all(runs).items():
        if not rec.get("items"):
            continue
        rec["jev_tokens"] = int(rec.get("jev_tokens") or 0) + match(rec["items"], bl)
        rec["matched"] = _now()
        _dump(Path(runs) / reel / "advice.json", rec)
        n += 1
    log(f"Creator advice compared again with {len(bl)} patterns and beliefs ({n} reels)")
    return n


# ------------------------------------------------------------------ one reel

def make(reel: str, runs: Path = RUNS, rulebook: Path = ledger.RULEBOOK, pb_path: Path | None = None,
         force: bool = False, log=print) -> dict:
    run = Path(runs) / reel
    out_path = run / "advice.json"
    if out_path.exists() and not force:
        return _load(out_path)
    if deal._is_sealed(run):
        raise AdviceError(f"{reel} is still being played")
    if not (run / "anatomy.json").exists():
        raise AdviceError(f"{reel} has no anatomy yet")
    an = _load(run / "anatomy.json")
    tr = anatomy.transcript(run)
    p, tokens = detect(an, tr)
    rec = {"reel": reel, "made": _now(), "teaches_p": round(p, 3), "teaches": p >= TEACHES, "items": [],
           "jev_tokens": tokens, "extract": None}
    if rec["teaches"]:
        book = ledger.load_rulebook(rulebook)
        creators = {str(x.get("creator") or "").strip().lower().lstrip("@") for x in book.get("reels") or []}
        items, meta = extract(reel, an, tr, {c for c in creators if len(c) > 2})
        for i, it in enumerate(items, 1):
            it["id"] = f"{reel}#{i}"
        rec["jev_tokens"] += match(items, beliefs(book, playbook.load(pb_path or playbook.PLAYBOOK)))
        rec["items"] = items
        _dump(run / "advice_call.json", {**meta, "answer": items})
        rec["extract"] = {k: v for k, v in meta.items() if k != "prompt_text"}
    _dump(out_path, rec)
    counts = {s: sum(1 for x in rec["items"] if x["status"] == s) for s in ("backs", "clashes", "new", "off_screen")}
    log(f"{reel}: teaches content creation {round(100 * p)}%"
        + (f"; {len(rec['items'])} pieces of advice: {counts['backs']} back what we have, {counts['clashes']} clash, "
           f"{counts['new']} new, {counts['off_screen']} off-screen" if rec["teaches"] else ""))
    return rec


def load_all(runs: Path = RUNS) -> dict[str, dict]:
    out = {}
    for p in sorted(Path(runs).glob("reel-*/advice.json")):
        if deal._is_sealed(p.parent):
            continue
        try:
            out[p.parent.name] = _load(p)
        except (OSError, ValueError):
            continue
    return out


def leads(all_advice: dict, verdicts: dict) -> list[dict]:
    """In-reel advice that is new or clashes and has no research verdict yet."""
    return [{**it, "reel": r} for r, rec in sorted(all_advice.items()) for it in rec.get("items") or []
            if it.get("status") in ("new", "clashes") and it["id"] not in verdicts]


def make_all(runs: Path = RUNS, force: bool = False, log=print) -> dict:
    done, failed = [], {}
    for p in sorted(Path(runs).glob("reel-*/anatomy.json")):
        reel = p.parent.name
        if (p.parent / "advice.json").exists() and not force:
            continue
        try:
            make(reel, runs, force=force, log=log)
            done.append(reel)
        except Exception as exc:  # noqa: BLE001
            failed[reel] = f"{type(exc).__name__}: {exc}"
            log(f"{reel}: advice failed: {failed[reel]}")
    return {"made": done, "failed": failed}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("make", "show"):
        s = sub.add_parser(name)
        s.add_argument("reel")
        if name == "make":
            s.add_argument("--force", action="store_true")
    al = sub.add_parser("all")
    al.add_argument("--force", action="store_true")
    sub.add_parser("rematch")
    a = ap.parse_args()
    if a.cmd == "make":
        make(a.reel, force=a.force)
    elif a.cmd == "rematch":
        rematch()
    elif a.cmd == "all":
        with anatomy.task_lock("advice"):
            print(json.dumps(make_all(force=a.force), indent=2))
    else:
        print(json.dumps(_load(RUNS / a.reel / "advice.json"), indent=2, ensure_ascii=False))
    if a.cmd in ("make", "all", "rematch"):
        try:
            import db
            db.sync()
        except Exception as exc:  # noqa: BLE001
            print(f"(game.db not updated: {exc})")


if __name__ == "__main__":
    main()
