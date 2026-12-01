"""Calibrate a judge, fix its bar, score scripts. Model calls go through `Ask`, so every rule here is testable offline."""
from __future__ import annotations

import hashlib
import json
import math
import random
import statistics as st
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.judge import core, store
from reelgen.judge.store import JudgeError

Batch = list[tuple[str, str]]
Ask = Callable[[dict[str, Any], Batch, str, Path], list[dict[str, Any]]]
Step = Callable[[str], None]
WORKERS = 6
STAGES = ("screen", "confirm", "second")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def llm_ask(cfg: dict) -> Ask:
    """The real asker. Only Claude subscription sessions, whoever calls it: the paid API key is never used."""
    from reelgen.llm import LLM

    def ask(spec, batch, model, log):
        llm = LLM(cfg, log)
        if "claude_code" not in llm.backends:
            raise JudgeError("the judge runs on the Claude subscription: put CLAUDE_CODE_OAUTH_TOKEN in .env")
        llm.backends, llm.client = ["claude_code"], None
        return llm.ask("judge_clips", core.variables(spec, batch), schema=core.schema(), model=model, effort="medium",
                       max_tokens=14000, retries=2, validate=lambda d: core.check_answer(d, batch))["clips"]
    return ask


# ---------------------------------------------------------------------------------------------------- calibration

def _batches(jid: str, spec: dict, items: list[dict], model: str, k: int, ask: Ask, path: Path, fp: str, step: Step) -> list[dict]:
    kept = store.read(path) or {}
    saved = kept.get("answers") or [] if kept.get("fingerprint") == fp else []
    have = {(s["round"], s["batch"]) for s in saved}
    todo = [j for j in core.rounds(items, k) if (j[0], j[1]) not in have]
    step(f"{model}: {len(todo)} batches to judge ({len(have)} already there)")

    def one(j):
        rd, b, g = j
        batch = [(f"K{i + 1}", p["text"]) for i, p in enumerate(g)]
        return {"round": rd, "batch": b,
                "clips": ask(spec, batch, model, store.local(jid) / "llm" / f"{path.stem}_{fp}_{model}_{rd}_{b}")}

    failed = None
    with ThreadPoolExecutor(WORKERS) as ex:         # kept as each comes back: a dropped call loses only itself
        for f in as_completed([ex.submit(one, j) for j in todo]):
            try:
                saved = saved + [f.result()]
                store.write(path, {"fingerprint": fp, "answers": saved})
            except Exception as exc:  # noqa: BLE001 - the others are still worth keeping
                failed = failed or exc
    if failed:
        raise failed
    return saved


def _held(items: list[dict]) -> set[str]:
    part = core.split(items)
    return {i for i, x in part.items() if x == "holdout"}


def _tested_before(jid: str, items: list[dict]) -> str | None:
    """Another judge's test already asked about one of these held-back clips (a test that was only started counts):
    asking again with another question or model would be trying until one passes."""
    mine = _held(items)
    for other in store.ids():
        if other == jid:
            continue
        seen = set((store.read(store.shared(other) / "test.json") or {}).get("clips") or [])
        seen |= set((store.read(store.shared(other) / "practice.json") or {}).get("asked") or [])
        if mine & seen:
            return other
    return None


def calibrate(jid: str, ask: Ask, step: Step = print) -> dict[str, Any]:
    """The test, once: both models guess every real clip, whose views we know. A run that died goes on where it stopped;
    a finished test can't be taken again (another number of rounds or another question would be choosing the result)."""
    with store.lock(jid):
        spec, items = store.load(jid), store.items(jid)
        if store.read(store.shared(jid) / "calibration.json") or store.read(store.shared(jid) / "bar.json"):
            raise JudgeError("this judge was already tested; another test needs another judge with other clips")
        if store.ledger(jid) or store.run_files(jid):
            raise JudgeError("scripts were already scored with this judge, so it can't be tested any more")
        other = _tested_before(jid, items)
        if other:
            raise JudgeError(f"these held-back clips were already used to test {other}: build this judge from other clips")
        fp = store.fingerprint(jid)
        rules = {"rounds": spec["rounds"], "trust_auc": spec["trust_auc"], "bar": spec["bar"], "top_views": spec.get("top_views")}
        started = store.read(store.shared(jid) / "test.json")
        if started and (started["fingerprint"] != fp or started["rules"] != rules):
            raise JudgeError("a test of this judge was started with other clips, words, rules or another question: start a new judge")
        if started and not (store.local(jid) / "answers" / "started").is_file():
            raise JudgeError("this judge's test was started somewhere else (or its answers were deleted): finish it there, "
                             "or start a new judge with other clips")
        if not started:              # in git before the first call: a test that is dropped was still a test
            store.write(store.shared(jid) / "test.json", {"at": _now(), "fingerprint": fp, "rules": rules,
                                                          "clips": [p["id"] for p in items]})
            (store.local(jid) / "answers").mkdir(parents=True, exist_ok=True)
            (store.local(jid) / "answers" / "started").write_text(fp, encoding="utf-8")
        out: dict[str, Any] = {"at": _now(), "fingerprint": fp, "rules": rules, "models": {}}
        for model, k in zip((spec["judge"], spec["second"]), spec["rounds"]):
            saved = _batches(jid, spec, items, model, int(k), ask, store.local(jid) / "answers" / f"{model}.json", fp, step)
            rows = core.calibration_rows(items, saved)
            out["models"][model] = {"rounds": int(k), "rows": rows, "report": core.report(items, rows, spec.get("top_views"))}
        store.write(store.shared(jid) / "calibration.json", out)
    return out


def practice(jid: str, ask: Ask, question: str | None = None, what: str | None = None, step: Step = print) -> dict[str, Any]:
    """Try a question before the test, on the practice half only: the held-back clips are never asked about. Every try is
    counted in git (practice.json), because the best of many tries is flattering."""
    with store.lock(jid):
        spec, items = store.load(jid), store.items(jid)
        if store.read(store.shared(jid) / "calibration.json"):
            raise JudgeError("this judge was already tested: practising now could only fit it to its test")
        spec = {**spec, **({"question": question} if question else {}), **({"what": what} if what else {})}
        part = core.split(items)
        half = [p for p in items if part[p["id"]] == "check"]
        path = store.shared(jid) / "practice.json"
        tries = (store.read(path) or {}).get("tries") or []
        asked = {"question": spec.get("question") or core.QUESTION, "what": spec.get("what") or core.WHAT}
        fp = hashlib.sha256(json.dumps([asked, [(p["id"], p["text"]) for p in half]], ensure_ascii=False).encode()).hexdigest()[:16]
        k = next((i for i, t in enumerate(tries) if t["id"] == fp), None)
        if k is None:                                # counted before the first call; the same try goes on, not again
            tries.append({"id": fp, "at": _now(), **asked, "clips": len(half), "auc": None, "range": None})
            k = len(tries) - 1
            store.write(path, {"tries": tries, "asked": [p["id"] for p in half]})
        saved = _batches(jid, spec, half, spec["judge"], 2, ask, store.local(jid) / "practice" / f"{fp}.json", fp, step)
        rows = core.calibration_rows(half, saved)
        tries[k].update(auc=core.label_auc(rows), range=core.auc_range(rows))
        store.write(path, {"tries": tries, "asked": [p["id"] for p in half]})
    return {**tries[k], "tries": len(tries)}


def ask_as(jid: str, question: str | None = None, what: str | None = None) -> None:
    """Change what the judge is asked (after practising, say). Not once its test has started."""
    with store.lock(jid):
        if store.read(store.shared(jid) / "test.json"):
            raise JudgeError("this judge's test has started: another question is another judge")
        store.save({**store.load(jid), **({"question": question} if question else {}), **({"what": what} if what else {})})


def calibration(jid: str) -> dict[str, Any]:
    c = store.read(store.shared(jid) / "calibration.json")
    if not c:
        raise JudgeError(f"judge {jid} was never tested (reelgen judge calibrate {jid})")
    if c["fingerprint"] != store.fingerprint(jid):
        raise JudgeError("the clips, their words, the models or the question changed since the test: this is another judge now")
    return c


# ------------------------------------------------------------------------------------------------------------ bar

def _line(spec: dict, rows: list[dict], which: str) -> float:
    b = spec["bar"]
    hits = [o["hit"] for o in rows if o["label"]]
    if b["rule"] == "fixed":
        return float(b["line"] if which == "judge" else b.get("second_line", b["line"]))
    if b["rule"] == "top_tier":
        top = [o["hit"] for o in rows if o["label"] and o["views"] >= spec["top_views"]]
        if not top:
            raise JudgeError("the top_tier bar needs real clips over top_views")
        return round(max(top), 1)
    return round(core.pct(hits, float(b["q"])), 1)


def lines_for(spec: dict, cal: dict) -> dict[str, float]:
    return {spec["judge"]: _line(spec, cal["models"][spec["judge"]]["rows"], "judge"),
            spec["second"]: _line(spec, cal["models"][spec["second"]]["rows"], "second")}


def make_bar(jid: str) -> dict[str, Any]:
    """Write the bar down before any script is scored. It can't be written again. Each model earns its own vote."""
    with store.lock(jid):
        spec, cal = store.load(jid), calibration(jid)
        if store.read(store.shared(jid) / "bar.json"):
            raise JudgeError("the bar is already fixed and can't move; a new bar needs a new judge")
        if store.run_files(jid) or store.ledger(jid):
            raise JudgeError("scripts were already scored: the bar has to come first")
        spec = {**spec, **{k: cal["rules"][k] for k in ("trust_auc", "bar", "top_views")}}     # as the test was taken
        lines = lines_for(spec, cal)
        vote, why = {}, {}
        for m in lines:
            vote[m], why[m] = core.trust(cal["models"][m]["report"], float(spec["trust_auc"]))
        bar = {"at": _now(), "fingerprint": cal["fingerprint"], "rule": spec["bar"], "trust_auc": spec["trust_auc"], "judge": spec["judge"],
               "second": spec["second"], "lines": lines, "vote": vote, "why_not": why, "passing": {m: {
                   "hits": sum(o["label"] and o["hit"] >= lines[m] for o in cal["models"][m]["rows"]),
                   "flops": sum(not o["label"] and o["hit"] >= lines[m] for o in cal["models"][m]["rows"])} for m in lines}}
        store.write(store.shared(jid) / "bar.json", bar)
    return bar


def bar(jid: str) -> dict[str, Any]:
    b = store.read(store.shared(jid) / "bar.json")
    if not b:
        raise JudgeError(f"judge {jid} has no bar yet (reelgen judge bar {jid})")
    if b["fingerprint"] != store.fingerprint(jid):
        raise JudgeError("the clips, words, models or question changed since the bar was fixed: this is another judge now")
    return b


# -------------------------------------------------------------------------------------------------------- scoring

def _used(jid: str) -> dict[str, dict[str, Any]]:
    """Every run known here or in git, by seed."""
    out = {str(r["seed"]): r for r in ledger_rows(jid)}
    return out


def ledger_rows(jid: str) -> list[dict[str, Any]]:
    rows = {r["run"]: r for r in store.ledger(jid)}
    for p in store.run_files(jid):
        r = store.read(p)
        rows.setdefault(r["run"], _entry(r))
    return list(rows.values())


def _entry(run: dict[str, Any]) -> dict[str, Any]:
    return {"run": run["run"], "stage": run["stage"], "seed": run["seed"], "model": run["model"], "n": run["n"], "at": run["at"],
            "done": bool(run.get("done")), "words": {nm: core.words_hash(t) for nm, t in run["words"].items()},
            "means": {nm: round(st.mean(y["hit"] for y in x), 1) for nm, x in run["answers"].items() if x}}


def new_seed(jid: str) -> int:
    used = set(_used(jid))
    r = random.SystemRandom()
    while str(s := r.randrange(10 ** 8, 10 ** 9)) in used:
        pass
    return s


def sends(x: dict) -> bool:
    return bool(x["send"].strip()) and "nobody" not in x["send"].lower()[:12]


def _language_problem(spec: dict, text: str) -> str | None:
    letters = [c for c in text if c.isalpha()]
    hindi = sum("\u0900" <= c <= "\u097f" for c in letters) / max(1, len(letters))
    if spec["language"] == "english" and hindi > .05:
        return "this judge reads English: it can't judge another language"
    if spec["language"] in ("hindi", "hinglish") and hindi < .5:
        return "this judge's clips are Hindi captions: give it the Devanagari words, as they will be said"
    return None


def add_script(jid: str, name: str, text: str) -> Path:
    """A script's words, one spoken line per line. A scored script keeps its words for good: changed words are a new
    script and need new juries."""
    spec = store.load(jid)
    text = "\n".join(ln.rstrip() for ln in text.strip().splitlines()) + "\n"
    if not core.word_list(text):
        raise JudgeError("the script has no words")
    if len(core.clean(core.as_heard(text, spec["told"]))) >= core.MAX_CHARS:
        raise JudgeError(f"the script is longer than the judge reads ({core.MAX_CHARS} characters): judge one part at a time")
    bad = _language_problem(spec, text)
    if bad:
        raise JudgeError(bad)
    with store.lock(jid):
        p = store.script_path(jid, name)
        _same_as_scored(jid, name, text)
        twin = next((f for f in p.parent.glob("*.txt") if f.stem != name and f.stem.lower() == name.lower()), None) \
            if p.parent.is_dir() else None
        if twin:
            raise JudgeError(f"there is already a script {twin.stem!r}: names differ by more than capitals")
        c = store.control_path(jid, name)
        if c.is_file():                       # an unscored control's corrected words: the copy in git follows
            c.write_text(text, encoding="utf-8")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return p


def _same_as_scored(jid: str, name: str, text: str) -> None:
    h = core.words_hash(text)
    for r in ledger_rows(jid):
        for nm, old in r["words"].items():
            if nm.lower() == name.lower() and old != h:
                raise JudgeError(f"{name} was already scored with other words: give the new words another name")


def set_control(jid: str, name: str, which: str = "control") -> None:
    """The creator's own loved (`control`) or hated (`anti_control`) script, judged in every run. Its words are kept in
    git, so every machine judges the same ones."""
    if which not in ("control", "anti_control"):
        raise JudgeError("a control is control or anti_control")
    p = store.script_path(jid, name)                  # the words as they are now, when they are on this machine
    text = p.read_text(encoding="utf-8") if p.is_file() else script(jid, name)
    _same_as_scored(jid, name, text)
    store.control_path(jid, name).parent.mkdir(parents=True, exist_ok=True)
    store.control_path(jid, name).write_text(text, encoding="utf-8")
    store.save({**store.load(jid), which: name})


def script(jid: str, name: str) -> str:
    for p in (store.control_path(jid, name), store.script_path(jid, name)):
        if p.is_file():
            return p.read_text(encoding="utf-8")
    raise JudgeError(f"there is no script {name!r} for judge {jid}")


def score(jid: str, names: list[str], ask: Ask, stage: str = "screen", seed: int | None = None, n: int | None = None,
          step: Step = print) -> dict[str, Any]:
    """Juries that have never seen these scripts judge each one among nine real clips. The channel's loved and hated
    scripts are judged in the same run, so drift shows. Every run is kept, failures included; words are confirmed once:
    the first confirmation decides."""
    if stage not in STAGES:
        raise JudgeError(f"a stage is one of {', '.join(STAGES)}")
    if not names:
        raise JudgeError("give at least one script")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or seed < 0):
        raise JudgeError("a seed is a whole number")
    with store.lock(jid):
        spec, b, items = store.load(jid), bar(jid), store.items(jid)
        need = int(b["rule"][f"{stage}_n"])
        n = int(n or need)
        if n < 1 or (stage == "confirm" and n < need):
            raise JudgeError(f"a confirmation takes {need} juries")
        if min(sum(p["label"] == 1 for p in items) - core.HITS, sum(p["label"] == 0 for p in items) - core.FLOPS) < 0:
            raise JudgeError(f"a jury needs {core.HITS} hits and {core.FLOPS} flops")
        fixed = {k: spec[k] for k in ("control", "anti_control") if spec.get(k)}
        names = list(dict.fromkeys(list(names) + list(fixed.values())))
        texts = {nm: script(jid, nm) for nm in names}
        seen: dict[str, str] = {}
        for nm, t in texts.items():
            _same_as_scored(jid, nm, t)
            twin = seen.setdefault(core.words_hash(t), nm)
            if twin != nm:
                raise JudgeError(f"{twin} and {nm} are the same words: one script is judged once a run")
        if stage == "confirm":
            before = {h: r["run"] for r in ledger_rows(jid) if r["stage"] == "confirm"
                      for nm, h in r["words"].items() if nm not in fixed.values()}
            for nm, t in texts.items():
                h = core.words_hash(t)
                if nm not in fixed.values() and h in before:
                    raise JudgeError(f"{nm}: these words already had their confirmation ({before[h]}); it decides")
        seed = seed if seed is not None else new_seed(jid)
        if str(seed) in _used(jid):
            raise JudgeError(f"seed {seed} was already used: every run needs fresh juries")
        run = {"run": f"{stage}_{seed}", "stage": stage, "seed": seed, "n": n, "at": _now(), **fixed,
               "model": b["second"] if stage == "second" else b["judge"], "fingerprint": b["fingerprint"], "words": texts,
               "answers": {}, "done": False}
        # claimed before the calls, so two runs never share a seed and a run that died still counts as one
        store.write(store.local(jid) / "runs" / f"{run['run']}.json", run)
        store.record(jid, _entry(run))
    step(f"{run['run']}: {len(names)} scripts, {n} juries each ({len(names) * n} calls)")
    return resume(jid, run["run"], ask)


def resume(jid: str, rid: str, ask: Ask) -> dict[str, Any]:
    """Ask a run's missing juries (all of them the first time). Answers are kept as they come back."""
    path = store.local(jid) / "runs" / f"{store.check_name(rid)}.json"
    if not path.is_file():
        raise JudgeError(f"there is no run {rid!r} on this machine")
    with store.lock(jid, rid, wait=False):           # one process asks a run's juries; a finished run never changes
        return _resume(jid, path, ask)


def _resume(jid: str, path: Path, ask: Ask) -> dict[str, Any]:
    run, rid = store.read(path), path.stem
    if not run:
        raise JudgeError(f"there is no run {rid!r} on this machine")
    spec, b, items = store.load(jid), bar(jid), store.items(jid)
    if run.get("fingerprint") != b["fingerprint"]:
        raise JudgeError(f"{rid} belongs to another judge")
    if run.get("done"):
        return run
    have = {(nm, y["jury"]) for nm, x in run["answers"].items() for y in x}
    todo = [(nm, j) for nm in run["words"] for j in range(run["n"]) if (nm, j) not in have]

    def one(x):
        nm, j = x
        batch, pos = core.jury(items, core.as_heard(run["words"][nm], spec["told"]), run["seed"], nm, j)
        res = ask(spec, batch, run["model"], store.local(jid) / "llm" / f"o_{nm}_{run['seed']}_{j}")
        me = next(y for y in res if y["id"] == f"K{pos + 1}")
        return nm, {**me, "rank": 1 + sum(y["hit"] > me["hit"] for y in res), "jury": j}

    failed = None
    with ThreadPoolExecutor(WORKERS) as ex:
        for f in as_completed([ex.submit(one, x) for x in todo]):
            try:
                nm, y = f.result()
            except Exception as exc:  # noqa: BLE001 - the other juries are still worth keeping
                failed = failed or exc
                continue
            run["answers"].setdefault(nm, []).append(y)
            store.write(path, run)
    if failed:
        raise JudgeError(f"{rid} stopped ({failed}); go on with: reelgen judge resume {jid} {rid}") from failed
    run["answers"] = {nm: sorted(run["answers"][nm], key=lambda y: y["jury"]) for nm in run["words"]}
    run["done"] = True
    with store.lock(jid):
        store.write(path, run)
        store.record(jid, _entry(run))
    return run


def result(jid: str, run: dict[str, Any]) -> dict[str, Any]:
    """What a run says, by the bar as it was fixed and the run as it was made. `verdict`: pass | fail when the model that
    judged may vote, else `advice` (a score that decides nothing)."""
    b = bar(jid)
    if run.get("fingerprint") != b["fingerprint"]:
        raise JudgeError(f"{run['run']} belongs to another judge: its clips, words, models or question were different")
    if not run.get("done"):
        raise JudgeError(f"{run['run']} is not finished (reelgen judge resume {jid} {run['run']})")
    line, rule, votes = b["lines"].get(run["model"]), b["rule"], bool(b["vote"].get(run["model"]))
    ctl, anti = run.get("control"), run.get("anti_control")
    mean = {nm: st.mean(y["hit"] for y in x) for nm, x in run["answers"].items() if x}
    anti_passed = anti in mean and line is not None and mean[anti] >= line
    rows = []
    for nm, x in run["answers"].items():
        if not x:
            continue
        n, m = len(x), mean[nm]
        drops, send = sum(bool(y["drops_at"].strip()) for y in x), sum(sends(y) for y in x)
        kind = "control" if nm == ctl else "anti_control" if nm == anti else "script"
        why = [] if line is not None and m >= line - 1e-9 else ["under the line"]
        if run["stage"] == "confirm":
            if drops > max(1, n // 5):
                why.append("the idea drops")
            if send < .8 * n:
                why.append("nobody sends it")
            if ctl in mean and nm != ctl and mean[ctl] - m > float(rule["control_gap"]):
                why.append("too far under the one you love")
            if anti_passed and kind == "script":
                why.append("the one you hate passed in this run")
        if n < int(rule[f"{run['stage']}_n"]):
            why.append("too few juries")
        rows.append({"name": nm, "kind": kind, "mean": round(m, 1), "hits": [y["hit"] for y in x],
                     "se": round(st.stdev(y["hit"] for y in x) / math.sqrt(n), 1) if n > 1 else None,
                     "ranks": [y["rank"] for y in x], "drops": drops, "send": send, "n": n, "passed": not why, "why": why,
                     "verdict": ("pass" if not why else "fail") if votes else "advice"})
    rows.sort(key=lambda r: -r["mean"])
    notes = []
    if not votes:
        notes.append("advice only: " + "; ".join(b["why_not"].get(run["model"]) or ["this model was never tested"]))
    if anti_passed:
        notes.append(f"the script you hate ({anti}) passed in this run: don't trust its passes")
    if ctl in mean and anti in mean and mean[ctl] <= mean[anti]:
        notes.append("the script you love didn't beat the one you hate in this run")
    for r in rows:
        if run["stage"] == "screen" and r["kind"] == "script" and r["passed"]:
            notes.append(f"{r['name']} still needs {rule['confirm_n']} fresh juries: the best of many first scores is flattering")
    return {"run": run["run"], "stage": run["stage"], "model": run["model"], "line": line, "votes": votes,
            "rows": rows, "notes": notes}


def confirmed(jid: str, text: str) -> str | None:
    """The run in which these exact words passed their one confirmation, by a model that may vote; else None."""
    h, fp = core.words_hash(text), bar(jid)["fingerprint"]
    runs = [store.read(p) for p in store.run_files(jid)]
    mine = [r for r in runs if r["stage"] == "confirm" and r.get("fingerprint") == fp and r.get("done")
            and any(core.words_hash(t) == h for nm, t in r["words"].items() if nm not in (r.get("control"), r.get("anti_control")))]
    if not mine:
        return None
    first = min(mine, key=lambda r: str(r.get("at") or ""))
    ok = {nm for nm, t in first["words"].items() if core.words_hash(t) == h}
    return first["run"] if any(r["name"] in ok and r["verdict"] == "pass" for r in result(jid, first)["rows"]) else None


# ------------------------------------------------------------------------------------------------------- verdicts

def rate(jid: str, name: str, rating: str) -> None:
    """The creator's own verdict on a script's words. It tests the judge; it never trains it."""
    if rating not in store.RATINGS:
        raise JudgeError(f"a verdict is {', '.join(store.RATINGS)}")
    h = core.words_hash(script(jid, name))
    with store.lock(jid):
        p = store.local(jid) / "verdicts.json"
        d = store.read(p) or {}
        d[name] = {"rating": rating, "at": _now(), "words": h}
        store.write(p, d)


def verdicts(jid: str) -> dict[str, Any]:
    """The creator's verdicts next to every score those same words got from the judging model."""
    b = bar(jid)
    got: dict[tuple[str, str], list[float]] = {}
    for p in store.run_files(jid):
        r = store.read(p)
        if r.get("done") and r["model"] == b["judge"] and r.get("fingerprint") == b["fingerprint"]:
            for nm, x in r["answers"].items():
                got.setdefault((nm, core.words_hash(r["words"][nm])), []).extend(y["hit"] for y in x)
    line = b["lines"][b["judge"]]
    rows = [{"name": nm, "rating": v["rating"], "mean": round(st.mean(got[nm, v["words"]]), 1), "juries": len(got[nm, v["words"]])}
            for nm, v in (store.read(store.local(jid) / "verdicts.json") or {}).items() if got.get((nm, v["words"]))]
    rows.sort(key=lambda r: -r["mean"])
    return {"line": line, "rows": rows, **core.verdict_check([(r["rating"], r["mean"]) for r in rows], line)}
