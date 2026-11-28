"""Replay every recorded first storyboard answer through the plan checks, with no model call.

For each `<job>/llm/*s5_plan_script.json` and `*s5_plan_slim.json` (expanded as the planner's code expands it) under
--root whose attempt is 1, the model's answer is checked twice, with the story's config (stories.story_cfg): the old
way (prepare + validate, no repairs) and the new way (repair in code, then validate). It prints how many passed each
way, the problems left by class, which of those a partial retry could ask for (shots named) and which need the whole
plan again, the repairs made by kind, and the follow-up calls each answer gets (a fix round, the opening's retry, or
both in one call once s5_plan.with_opening exists).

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
import copy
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
_ROW = re.compile(r"^(?:L\d+ )?(?:\[[A-Z]+(?: \d+/\d+)?\] )*\[(\d+(?:\.\d+)?)–(\d+(?:\.\d+)?)\] \(")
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
    back = restore(lines, words["words"], float(env["duration"]), (rec.get("system") or "") + (rec.get("prompt") or ""))
    if back is None:
        return out | {"status": "stale (the script changed since)"}
    lines, w2, duration, caps = back
    story = root / re.sub(r"-p\d+.*$", "", jid) / "story.json"
    cfg = dict(base_cfg)
    if story.exists():
        # the story's config as the studio builds it (its kind's rules, length, look, own settings such as an
        # opening rule); a story file this code can't read falls back to its kind's rules
        from reelgen.studio import stories
        raw = json.loads(story.read_text())
        try:
            cfg = stories.story_cfg(cfg, raw)
        except Exception:  # noqa: BLE001
            try:
                cfg = rulebook.for_kind(cfg, stories.reel_kind(raw))
            except Exception:  # noqa: BLE001 - the story's kind only narrows the rules
                pass
    ctx = s5.series_ctx(job, cfg, bible, dict(words, words=w2), dict(env, duration=duration), part, lines)
    if caps:
        ctx["caption_ids"] = {c[0] for c in caps}
        ctx["caption_texts"] = {c[0]: c[3] for c in caps}
    shape = "slim" if "s5_plan_slim" in Path(path).name else "full"
    if shape == "slim":
        s5.slim_ctx(ctx, bible)
        data = s5.expand_slim(s5.assign_ids(copy.deepcopy(data), ctx), ctx)
        schema = []
    else:
        # where the raw answer breaks today's schema (a value; a field missing or unknown is an older schema's shape)
        schema = [(re.sub(r"/\d+", "/*", p), why.split(":")[0])
                  for p, why in s5.schema_problems(data, s5.PLAN_SCHEMA_V2) if why not in ("missing", "not allowed")]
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
    # the follow-up calls this first answer gets if every follow-up fixes what it is asked: a fix round while problems
    # are left after the repairs, and the opening's one retry (rule storyboard.opening-pace) when a picture of the
    # opening stays up too long and the shots behind it can be asked; with_opening sends both in one call
    try:
        oerrs, oshots = s5.opening_probe(data, ctx, shape)
        otargets = s5.opening_targets(oshots, ctx, data) if oerrs else None
    except Exception:  # noqa: BLE001 - an answer the opening probe can't prepare has its problems above
        oerrs, otargets = [], None
    fix, opening = not res["new"]["pass"], bool(oerrs and otargets)
    combined = hasattr(s5, "with_opening")
    calls = (1 if fix or opening else 0) if combined else int(fix) + int(opening)
    kinds = sorted({cls(e) for e in res["new"]["errs"]} | ({"opening pace"} if opening else set()))
    return out | {"status": "ok", "res": res, "schema": schema, "nshots": len(data.get("shots") or []),
                  "text": rec["response_text"], "shape": shape, "calls": calls, "kinds": kinds,
                  "opening": oerrs if opening else []}


# ------------------------------------------------------------------------------------------------ plan numbers
def plan_numbers(shots: list[dict], ctx: dict, planner_shots: list[dict] | None = None) -> dict:
    """Numbers for comparing two plans of one script without watching them (storyboard-speed.md §7): shot count, hard
    cuts per scene, the share of close-ups, camera moves by type, crash zooms, [TURN]/[REVEAL] lines with a big move on
    their subject (as planned: `planner_shots`, prepared without repairs; and in the final plan), characters' jumps at
    scene boundaries that keep the place, the first 20 s's shots that are close or medium."""
    from reelgen import acting as actmod
    scenes: dict = {}
    for i, s in enumerate(shots):
        scenes.setdefault(s.get("scene"), []).append(s)
    cuts = [sum(1 for s in v[1:] if s.get("transition_in") != "continuous") for v in scenes.values()]
    beats = [b for b in ctx.get("beats") or [] if b.get("beat") in ("turn", "reveal")]

    def big_on(sh):
        if not beats:
            return None
        left = actmod.beat_move_problems(sh, ctx.get("lines"), ctx.get("beats"))
        return f"{len(beats) - len(left)}/{len(beats)}"
    jumps = s5.boundary_jumps(shots)
    early = [s for s in shots if float(s["start"]) < 20.0]
    return {"shots": len(shots), "scenes": len(scenes), "cuts_per_scene": round(sum(cuts) / max(1, len(cuts)), 2),
            "close_up_share": round(sum(s.get("framing") == "close_up" for s in shots) / max(1, len(shots)), 2),
            "camera": dict(collections.Counter(s["camera"]["type"] for s in shots).most_common()),
            "crash_zooms": sum(s["camera"]["type"] == "crash_zoom" for s in shots),
            "low_high": sum((s.get("camera_height") or "eye") != "eye" for s in shots),
            "big_move_on_turn_reveal_planned": big_on(planner_shots) if planner_shots is not None else None,
            "big_move_on_turn_reveal_final": big_on(shots),
            "boundaries_same_place": len(jumps), "boundaries_matching": sum(not j["jumps"] for j in jumps),
            "boundary_jumps": [j for j in jumps if j["jumps"]],
            "first20_close_or_medium": f"{sum(s.get('framing') != 'wide' for s in early)}/{len(early)}",
            "longest_shot_s": round(max((float(s["end"]) - float(s["start"]) for s in shots), default=0.0), 2)}


# ------------------------------------------------------------------------------------------------ the slim shape
def slim_size(path: str, root: Path, base_cfg: dict) -> dict:
    """One recorded answer in the slim shape: its size against the recorded text, and whether it plays the same
    (expanded, repaired and checked like the answer itself)."""
    rec = json.loads(Path(path).read_text())
    jid = Path(path).parent.parent.name
    out = {"job": jid, "file": Path(path).name[:3]}
    try:
        data = json.loads(rec["response_text"])
    except (TypeError, ValueError):
        return out | {"status": "unreadable"}
    if not data.get("shots") or "camera_height" not in data["shots"][0]:
        return out | {"status": "older schema"}
    job = RJob(id=jid)
    job.root = root
    try:
        bible, part = job.read_json("bible.json"), job.read_json("part.json")
        lines = s5.series_lines(job)
        words, env = job.read_json("words.json"), job.read_json("envelope.json")
    except Exception as e:  # noqa: BLE001
        return out | {"status": f"skipped ({type(e).__name__})"}
    back = restore(lines, words["words"], float(env["duration"]), rec.get("prompt") or "")
    if back is None:
        return out | {"status": "stale (the script changed since)"}
    lines, w2, duration, caps = back
    ctx = s5.series_ctx(job, base_cfg, bible, dict(words, words=w2), dict(env, duration=duration), part, lines)
    if caps:
        ctx["caption_ids"] = {c[0] for c in caps}
        ctx["caption_texts"] = {c[0]: c[3] for c in caps}
    s5.slim_ctx(ctx, bible)
    slim = s5.to_slim(data, ctx)
    full_txt, slim_txt = rec["response_text"], json.dumps(slim, ensure_ascii=False)
    # the slim answer as the model would write it: no ids (code gives them)
    bare = {"shots": [{k: v for k, v in s.items() if k != "id"} for s in slim["shots"]], "emphasis": slim["emphasis"]}
    res = {}
    for way, d in (("full", data), ("slim", s5.expand_slim(s5.assign_ids(copy.deepcopy(slim), ctx), ctx))):
        try:
            res[way] = ("pass", s5.check_series(copy.deepcopy(d), ctx, warnings=[]))
        except s5.PlanProblems as e:
            res[way] = (f"{len(e.errs)} left", e.shots)
    same = None
    if res["full"][0] == "pass" and res["slim"][0] == "pass":
        a, b = res["full"][1], res["slim"][1]
        key = lambda s: (round(s["start"], 2), s["scene"], s["setting"], s["angle"], s["framing"], s["transition_in"],  # noqa: E731
                         s["camera"]["type"], tuple(c["id"] for c in s["characters"]))
        same = sum(key(x) == key(y) for x, y in zip(a, b)) / max(len(a), len(b))
    return out | {"status": "ok", "shots": len(data["shots"]), "full_chars": len(full_txt),
                  "slim_chars": len(json.dumps(bare, ensure_ascii=False)), "slim_with_ids": len(slim_txt),
                  "full_check": res["full"][0], "slim_check": res["slim"][0], "same_setups": same,
                  "text": full_txt}


def main_slim(root: Path, job_filter: str | None) -> None:
    base = load_config()
    rows, seen = [], set()
    for f in sorted(glob.glob(str(root / "*/llm/*s5_plan_script*.json"))):
        if job_filter and job_filter not in f:
            continue
        r = slim_size(f, root, base)
        if r.get("status") != "ok":
            continue
        if r["text"] in seen:
            continue
        seen.add(r.pop("text"))
        rows.append(r)
    print(f"{'job':34} {'#':3} {'shots':>5} {'full':>7} {'slim':>7} {'ratio':>6}  checks (full / slim)  same set-ups")
    for r in rows:
        same = "" if r["same_setups"] is None else f"{r['same_setups']:.2f}"
        print(f"{r['job'][:34]:34} {r['file']:3} {r['shots']:5} {r['full_chars']:7} {r['slim_chars']:7} "
              f"{r['slim_chars'] / r['full_chars']:6.2f}  {r['full_check']:>8} / {r['slim_check']:<8}  {same}")
    n = sum(r["shots"] for r in rows)
    fc, sc = sum(r["full_chars"] for r in rows), sum(r["slim_chars"] for r in rows)
    print(f"\n{len(rows)} answers, {n} shots: full {fc} chars ({fc / max(1, n):.0f} a shot), slim {sc} "
          f"({sc / max(1, n):.0f} a shot), {sc / max(1, fc):.0%} of today's characters")


# ------------------------------------------------------------------------------------------------ the opening's pace
def _pics(shots: list[dict], secs: float) -> list[float]:
    """Each picture's seconds inside the first `secs` s (s5.pictures)."""
    return [round(min(p["end"], secs) - p["start"], 1) for p in s5.pictures(shots) if p["start"] < secs - 1e-6]


def replay_opening(path: str, root: Path, base_cfg: dict, secs: float, most: float) -> dict:
    """One recorded first answer (full or slim) with an opening rule: the opening's pictures as the plan had them (no
    opening rule), the pictures the check finds too long (what would be asked again, and which shots), and what the
    code's fallback alone makes of them."""
    rec = json.loads(Path(path).read_text())
    jid = Path(path).parent.parent.name
    out = {"job": jid, "file": Path(path).name[:3], "slim": "s5_plan_slim" in Path(path).name}
    job = RJob(id=jid)
    job.root = root
    try:
        data = json.loads(rec["response_text"])
        bible, part = job.read_json("bible.json"), job.read_json("part.json")
        lines = s5.series_lines(job)
        words, env = job.read_json("words.json"), job.read_json("envelope.json")
    except Exception as e:  # noqa: BLE001
        return out | {"status": f"skipped ({type(e).__name__})"}
    back = restore(lines, words["words"], float(env["duration"]), (rec.get("system") or "") + (rec.get("prompt") or ""))
    if back is None:
        return out | {"status": "stale (the script changed since)"}
    lines, w2, duration, caps = back
    cfg = dict(base_cfg)
    story = root / re.sub(r"-p\d+.*$", "", jid) / "story.json"
    if story.exists():
        try:
            from reelgen.studio import stories
            cfg = stories.story_cfg(cfg, json.loads(story.read_text()))
        except Exception:  # noqa: BLE001
            pass
    res = {}
    for way, numbers in (("none", {"opening_seconds": 0}), ("rule", {"opening_seconds": secs,
                                                                       "opening_picture_max": most})):
        c = dict(cfg, **numbers)
        ctx = s5.series_ctx(job, c, bible, dict(words, words=w2), dict(env, duration=duration), part, lines)
        if caps:
            ctx["caption_ids"] = {x[0] for x in caps}
            ctx["caption_texts"] = {x[0]: x[3] for x in caps}
        full = data
        if out["slim"]:
            s5.slim_ctx(ctx, bible)
            full = s5.expand_slim(s5.assign_ids(copy.deepcopy(data), ctx), ctx)
        log: list = []
        try:
            shots, ok = s5.check_series(copy.deepcopy(full), ctx, log=log, warnings=[]), True
        except s5.PlanProblems as e:
            shots, ok = e.shots, False
        res[way] = {"pics": _pics(shots, secs), "pass": ok,
                    "opening_repairs": [x for x in log if x["kind"] == "opening"]}
        if way == "rule":
            errs, probe = s5.opening_probe(full, ctx, "slim" if out["slim"] else "full")
            res[way]["reask"] = errs
            res[way]["targets"] = s5.opening_targets(probe, ctx, full) if errs else []
            res[way]["over_after"] = [p["seconds"] for p in s5.opening_pictures(shots, ctx) if p["over"]]
    return out | {"status": "ok", "res": res, "text": rec["response_text"]}


def main_opening(root: Path, job_filter: str | None, secs: float, most: float) -> None:
    base = load_config()
    rows, seen = [], set()
    for f in sorted(glob.glob(str(root / "*/llm/*s5_plan_s*.json"))):
        if not re.search(r"s5_plan_(script|slim)\.json$", f) or (job_filter and not re.search(job_filter, f)):
            continue
        try:
            rec = json.loads(Path(f).read_text())
        except ValueError:
            continue
        if rec.get("attempt") != 1 or not rec.get("response_text"):
            continue
        r = replay_opening(f, root, base, secs, most)
        if r.get("status") != "ok":
            print(f"{r['job'][:30]:30} {r['file']:3} {r['status']}")
            continue
        if r["text"] in seen:
            continue
        seen.add(r.pop("text"))
        rows.append(r)
    lim = most + s5.OPENING_SLACK
    print(f"opening {secs:g} s, a picture at most {most:g} s (+{s5.OPENING_SLACK:g} s slack)\n")
    n_ask = n_fixed = 0
    for r in rows:
        a, b = r["res"]["none"], r["res"]["rule"]
        n_ask += bool(b["reask"])
        n_fixed += bool(b["reask"]) and not b["over_after"]
        print(f"{r['job'][:30]:30} {r['file']:3} {'slim' if r['slim'] else 'full':4} pictures today: {a['pics']}")
        print(f"{'':39} over {lim:g} s: {sum(p > lim for p in a['pics'])}, longest {max(a['pics'] or [0]):g} s; "
              f"re-ask: {'shots ' + ', '.join(b['targets']) if b['reask'] else 'no'}")
        print(f"{'':39} code fallback alone: {b['pics']}  still over: {b['over_after'] or 'none'}; "
              f"{len(b['opening_repairs'])} repair(s); checks {'pass' if b['pass'] else 'FAIL'} (were "
              f"{'pass' if a['pass'] else 'FAIL'})")
        for x in b["opening_repairs"]:
            print(f"{'':43}- {x['what']}")
    print(f"\n{len(rows)} plans: {n_ask} would be asked again; the code fallback alone clears {n_fixed} of them")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent / "work"))
    ap.add_argument("--job", help="only answer files matching this regular expression (a job id works)")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every problem left and every repair")
    ap.add_argument("--slim", action="store_true", help="measure the recorded answers in the slim shape instead")
    ap.add_argument("--opening", metavar="SECONDS,MAX",
                    help="replay with an opening rule (e.g. 20,3.5): the pictures re-asked and the code's fallback; "
                         "--job is a regular expression here")
    args = ap.parse_args()
    root = Path(args.root)
    s5._measure_heads = lambda *a, **k: {}      # headless Chrome; the bible's stored head boxes do
    if args.slim:
        return main_slim(root, args.job)
    if args.opening:
        secs, most = (float(x) for x in args.opening.split(","))
        return main_opening(root, args.job, secs, most)
    base = load_config()
    rows, seen = [], {}
    for f in sorted(glob.glob(str(root / "*/llm/*s5_plan_s*.json"))):
        if not re.search(r"s5_plan_(script|slim)\.json$", f):
            continue
        try:
            rec = json.loads(Path(f).read_text())
        except ValueError:
            continue
        if rec.get("attempt") != 1 or not rec.get("response_text"):
            continue
        if args.job and not re.search(args.job, f):
            continue
        r = replay(f, root, base)
        if r.get("status") == "ok":
            r["dup"] = seen.setdefault(r.pop("text"), r["job"]) != r["job"]
        rows.append(r)

    print(f"{'job':34} {'#':3} {'rec':4} {'old':>5} {'new':>5}  retry  repairs  calls")
    old_n = new_n = n = 0
    left, rep_kinds, retry_kind = collections.Counter(), collections.Counter(), collections.Counter()
    calls, ask_kinds = collections.Counter(), collections.Counter()
    ends, bad_paths = collections.Counter(), collections.Counter()
    for r in rows:
        if r["status"] != "ok":
            print(f"{r['job'][:34]:34} {r['file']:3} {r['recorded'][:4]:4}  {r['status']}")
            continue
        o, w = r["res"]["old"], r["res"]["new"]
        dup = " (copy)" if r["dup"] else ""
        retry = "-" if w["pass"] else ("whole" if w.get("targets") is None else f"{len(w['targets'])}/{r['nshots']}")
        print(f"{r['job'][:34]:34} {r['file']:3} {r['recorded'][:4]:4} {('pass' if o['pass'] else str(len(o['errs']))):>5} "
              f"{('pass' if w['pass'] else str(len(w['errs']))):>5}  {retry:5}  {len(w['repairs']):7}  {r['calls']}"
              f"{' ' + ', '.join(r['kinds']) if r['kinds'] else ''}{dup}")
        if args.verbose:
            for e in w["errs"] + r["opening"]:
                print("      left:", e[:220])
            for x in w["repairs"]:
                print("      fixed:", x["kind"], x.get("shot") or "", x["what"][:160])
        if r["dup"]:
            continue
        n += 1
        calls[r["calls"]] += 1
        for k in r["kinds"]:
            ask_kinds[k] += 1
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
    print("follow-up calls per first answer (if each follow-up fixes what it asks):",
          {k: calls[k] for k in sorted(calls)}, f"= {sum(k * v for k, v in calls.items())} calls in all;",
          "the opening's retry " + ("shares the fix round's call" if hasattr(s5, "with_opening") else "is a call of its own"))
    print("answers asked again, by kind:", dict(ask_kinds.most_common()) or "none")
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
