"""Replay every recorded first storyboard answer through the plan checks, with no model call.

For each `<job>/llm/*s5_plan_script*.json` under --root whose attempt is 1, the model's answer is checked twice:
the old way (prepare + validate, no repairs) and the new way (repair in code, then validate). It prints how many
passed each way, the problems left by class, which of those a partial retry could ask for (shots named) and which
need the whole plan again, and the repairs made by kind.

The job's files have moved on since the answer was written (the voice re-times every line), so the line, word and
caption times are put back to the ones the prompt showed: line times are read from the prompt's scene list, word
times follow them piecewise, caption groups are read from the prompt. A job whose script no longer matches the
prompt (other lines) is listed as stale and left out. Nothing is written.

    .venv/bin/python scripts/replay_plans.py --root /path/to/work [--job teen-seeti] [-v]
"""
from __future__ import annotations

import argparse
import bisect
import collections
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen import rulebook  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import Job  # noqa: E402
from reelgen.stages import s5_plan as s5  # noqa: E402

CLASSES = [
    ("transition inside scene", r"inside scene .* transition_in must be"),
    ("first shot of scene: transition", r"first shot of scene .* transition_in"),
    ("first shot of scene: start", r"first shot of scene .* must start"),
    ("more than 2 cuts in a scene", r"hard cuts inside the scene"),
    ("continuous keeps cast/angle/setting", r"continuous shot keeps"),
    ("emphasis", r"^emphasis"),
    ("staging could not fit", r"staging could not fit|overlap at t="),
    ("unknown scene", r"unknown scene"),
    ("unknown setting/angle", r"unknown setting|unknown angle|no drawn set angles"),
    ("missing view", r"has no '.*' view"),
    ("missing pose", r"has no '.*' pose"),
    ("robot alone in the first 20 s", r"alone in the first"),
    ("scale out of range", r"scale=.* must be between"),
    ("camera zoom out of range", r"camera\.(from|to|focus)"),
    ("time outside the shot", r"is outside the shot|outside this act|lasts until"),
    ("shot too short/long", r"lasts .* after snapping"),
    ("start not on a line", r"not on a line boundary"),
    ("speaking not on own line", r"speaking .* not on a line spoken|covers no spoken"),
    ("turn/reveal without a big move", r"has no big move"),
    ("hold before cut", r"without a held beat|before the cut, so the reaction"),
    ("one focus", r"take the focus at the same"),
    ("face cover", r"covers the face"),
    ("unplayable gesture", r"can't do '|only a `jointed`"),
    ("prop", r"prop "),
    ("too many characters", r"characters; use at most"),
    ("scene coverage/order", r"no shot covers|script order|comes back"),
    ("reach", r"reach"),
    ("other", r"."),
]


def cls(line: str) -> str:
    return next(n for n, p in CLASSES if re.search(p, line))


class RJob(Job):
    root: Path = Path(".")

    @property
    def dir(self) -> Path:
        return self.root / self.id


# ------------------------------------------------------------------------------------------------ the prompt's times
_ROW = re.compile(r"^(?:\[[A-Z]+(?: \d+/\d+)?\] )*\[(\d+(?:\.\d+)?)–(\d+(?:\.\d+)?)\] \(")
_CAP = re.compile(r"^(cap-\d+) \[(\d+(?:\.\d+)?)–(\d+(?:\.\d+)?)\] (.*)$")


def prompt_times(prompt: str) -> tuple[dict, list]:
    """({scene: [(start, end), ...]} in order, [(cap id, start, end, text)]) as the prompt showed them."""
    scenes: dict = {}
    cur = None
    a = prompt.find("## This part, scene by scene")
    b = prompt.find("Caption groups", a)
    for ln in prompt[a:b].splitlines():
        m = re.match(r"^### Scene (\S+)", ln)
        if m:
            cur = scenes.setdefault(m.group(1), [])
            continue
        m = _ROW.match(ln)
        if m and cur is not None:
            cur.append((float(m.group(1)), float(m.group(2))))
    caps = []
    for ln in prompt[b:].splitlines()[1:]:
        m = _CAP.match(ln)
        if not m:
            if caps:
                break
            continue
        caps.append((m.group(1), float(m.group(2)), float(m.group(3)), m.group(4)))
    return scenes, caps


def restore(lines: list[dict], words: list[dict], duration: float, prompt: str):
    """Lines, words, duration and caption groups as they were when the prompt was written; None when stale."""
    scenes, caps = prompt_times(prompt)
    by_scene: dict = {}
    for ln in lines:
        by_scene.setdefault(ln["scene"], []).append(ln)
    if set(by_scene) != set(scenes):
        return None
    old = []
    for sc, lns in by_scene.items():
        lns = sorted(lns, key=lambda x: float(x["start"]))
        if len(lns) != len(scenes[sc]):
            return None
        for ln, (a, b) in zip(lns, scenes[sc]):
            old.append(dict(ln, start=a, end=b, _new=(float(ln["start"]), float(ln["end"]))))
    anchors = sorted({(n, o) for ln in old for n, o in ((ln["_new"][0], ln["start"]), (ln["_new"][1], ln["end"]))})
    xs, ys = [p[0] for p in anchors], [p[1] for p in anchors]

    def remap(t: float) -> float:
        i = bisect.bisect_left(xs, t)
        if i <= 0:
            return round(t + ys[0] - xs[0], 3)
        if i >= len(xs):
            return round(t + ys[-1] - xs[-1], 3)
        x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
        return round(y0 + (t - x0) * (y1 - y0) / (x1 - x0), 3) if x1 > x0 else round(y0, 3)

    for ln in old:
        ln.pop("_new")
    w2 = [dict(w, start=remap(float(w["start"])), end=remap(float(w["end"]))) for w in words]
    return old, w2, remap(duration), caps


# ------------------------------------------------------------------------------------------------ one answer
def replay(path: str, root: Path, base_cfg: dict) -> dict:
    rec = json.loads(Path(path).read_text())
    jid = Path(path).parent.parent.name
    out = {"job": jid, "file": Path(path).name[:3], "recorded": "fail" if rec.get("error") else "pass"}
    job = RJob(id=jid)
    job.root = root
    try:
        data = json.loads(rec["response_text"])
        bible, part = job.read_json("bible.json"), job.read_json("part.json")
        lines = s5.series_lines(job)
        words, env = job.read_json("words.json"), job.read_json("envelope.json")
    except Exception as e:  # noqa: BLE001 - a job without its files is reported, not replayed
        return out | {"status": f"skipped ({type(e).__name__})"}
    back = restore(lines, words["words"], float(env["duration"]), rec.get("prompt") or "")
    if back is None:
        return out | {"status": "stale (the script changed since)"}
    lines, w2, duration, caps = back
    story = root / re.sub(r"-p\d+.*$", "", jid) / "story.json"
    cfg = dict(base_cfg)
    if story.exists():
        try:
            from reelgen.studio import stories
            cfg = rulebook.for_kind(cfg, stories.reel_kind(json.loads(story.read_text())))
        except Exception:  # noqa: BLE001 - the story's kind only narrows the rules
            pass
    ctx = s5.series_ctx(job, cfg, bible, dict(words, words=w2), dict(env, duration=duration), part, lines)
    if caps:
        ctx["caption_ids"] = {c[0] for c in caps}
        ctx["caption_texts"] = {c[0]: c[3] for c in caps}
    # where the raw answer breaks today's schema (a value; a field missing or unknown is an older schema's shape)
    schema = [(re.sub(r"/\d+", "/*", p), why.split(":")[0]) for p, why in s5.schema_problems(data, s5.PLAN_SCHEMA_V2)
              if why not in ("missing", "not allowed")]
    res = {}
    for way in ("old", "new"):
        log: list = []
        try:
            s5.check_series(data, ctx, repair=(way == "new"), log=log)
            res[way] = {"pass": True, "errs": [], "repairs": log}
        except s5.PlanProblems as e:
            res[way] = {"pass": False, "errs": e.errs, "repairs": log,
                        "style_only": all(s5.style_rule(x) for x in e.errs),
                        "targets": s5.fix_targets(e.errs, s5.repair_answer(data, ctx) if way == "new" else data,
                                                  e.shots)}
    return out | {"status": "ok", "res": res, "schema": schema, "nshots": len(data.get("shots") or []), "text": rec["response_text"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent / "work"))
    ap.add_argument("--job", help="only jobs whose id contains this")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every problem left and every repair")
    args = ap.parse_args()
    root = Path(args.root)
    s5._measure_heads = lambda job, cfg, bible: {}      # headless Chrome; the bible's stored head boxes do
    base = load_config()
    rows, seen = [], {}
    for f in sorted(glob.glob(str(root / "*/llm/*s5_plan_script*.json"))):
        try:
            rec = json.loads(Path(f).read_text())
        except ValueError:
            continue
        if rec.get("attempt") != 1 or not rec.get("response_text"):
            continue
        if args.job and args.job not in f:
            continue
        r = replay(f, root, base)
        if r.get("status") == "ok":
            r["dup"] = seen.setdefault(r.pop("text"), r["job"]) != r["job"]
        rows.append(r)

    print(f"{'job':34} {'#':3} {'rec':4} {'old':>5} {'new':>5}  retry  repairs")
    old_n = new_n = n = 0
    left, rep_kinds, retry_kind = collections.Counter(), collections.Counter(), collections.Counter()
    ends, bad_paths = collections.Counter(), collections.Counter()
    for r in rows:
        if r["status"] != "ok":
            print(f"{r['job'][:34]:34} {r['file']:3} {r['recorded'][:4]:4}  {r['status']}")
            continue
        o, w = r["res"]["old"], r["res"]["new"]
        dup = " (copy)" if r["dup"] else ""
        retry = "-" if w["pass"] else ("whole" if w.get("targets") is None else f"{len(w['targets'])}/{r['nshots']}")
        print(f"{r['job'][:34]:34} {r['file']:3} {r['recorded'][:4]:4} {('pass' if o['pass'] else str(len(o['errs']))):>5} "
              f"{('pass' if w['pass'] else str(len(w['errs']))):>5}  {retry:5}  {len(w['repairs'])}{dup}")
        if args.verbose:
            for e in w["errs"]:
                print("      left:", e[:220])
            for x in w["repairs"]:
                print("      fixed:", x["kind"], x.get("shot") or "", x["what"][:160])
        if r["dup"]:
            continue
        n += 1
        old_n += o["pass"]
        new_n += w["pass"]
        if not w["pass"]:
            retry_kind["shots only" if w.get("targets") else "whole plan"] += 1
        # how the step ends if the retries fix nothing: style problems are kept as warnings, the rest fail it
        ends["passes" if w["pass"] else "accepted with warnings" if w["style_only"] else "fails"] += 1
        for k in r["schema"]:
            bad_paths[k] += 1
        for e in w["errs"]:
            left[cls(e)] += 1
        for x in w["repairs"]:
            rep_kinds[x["kind"]] += 1
    print(f"\nfirst answers replayed (copies left out): {n}")
    print(f"passing the checks: old path {old_n} of {n}, repair-then-validate {new_n} of {n}")
    print("retries still needed:", dict(retry_kind) or "none")
    print("if no retry fixed anything, the step:", dict(ends))
    print("\nvalues the schema refuses in the recorded answers, by path:", dict(bad_paths) or "none")
    empty = s5.empty_value_problems()
    print(f"empty values the prompt names that the schema refuses: {len(empty)}",
          "".join(f"\n  {f} = {v!r}: {why}" for f, v, why in empty))
    print("\nproblems left (new path), by class:")
    for k, v in left.most_common():
        print(f"  {v:4}  {k}")
    print("\nrepairs made, by kind:")
    for k, v in rep_kinds.most_common():
        print(f"  {v:4}  {k}")


if __name__ == "__main__":
    main()
