"""Blind old-vs-new test of the picture rules on real, already-made stories.

    .venv/bin/python scripts/picture_bench.py [--only do-maa,mindblowing] [--workers 3] [--dry-run]

Each story is copied twice (work/pb-<story>-<abcd>): both copies keep the same script, cast, drawings, voices and
sound, and only the storyboard onwards is made again (what `reelgen make-it` does for a story whose earlier steps are
approved). One copy uses the published rulebook, the other the rules draft (story settings `rules_draft: true`). The
folder names never say which is which; the key is in work/_picture_bench/<run>/key.json. Afterwards every rendered
copy gets the line check (one still per spoken line) so both arms are measured the same way, and
work/_picture_bench/<run>/compare.md (copied to reports/compare-picture.md) shows the two videos per story in random
A/B order with a contact sheet of line stills, the line texts and the line check's summary, ending in a picks table.

Cost: about one make from the storyboard on per copy, 6 copies (3 stories x 2), plus a line check each. Paid model
calls and renders: run it deliberately. It never touches the original stories: it only reads work/<story>*, and every
write goes into the new work/pb-* folders and work/_picture_bench/. --dry-run makes the copies and resets them,
prints what it would run, and deletes the copies again.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import string
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WORK = ROOT / "work"
STORIES = ["do-maa", "9-baje-ka-live-1", "mindblowing"]
SKIP_DIRS = {"composition", "iterations", "qa", "line_check", "llm", "compose_parts"}
BEFORE_STORYBOARD = ("hooks", "cast", "kit", "voices", "sound")
P1_DELETE = ["plan.json", "plan_raw.json", "plan_extras.json", "run_shots_plan.json", "compose.json",
             "compose_shots.json", "render.json", "picture.json", "line_check.json", "mix_plan.json", "sound.json"]


def _ignore(_dir, names):
    return [n for n in names if n.endswith(".mp4") or n in SKIP_DIRS or n.endswith(".lock")]


def new_id(story: str, taken: set[str]) -> str:
    while True:
        nid = f"pb-{story}-" + "".join(random.choices(string.ascii_lowercase, k=4))
        if nid not in taken and not (WORK / nid).exists():
            taken.add(nid)
            return nid


def copy_story(story: str, nid: str, arm: str) -> list[Path]:
    """Copy work/<story>, -design and -p1 to the new id and reset the copy from the storyboard on."""
    made: list[Path] = []
    pairs = [(story, nid), (f"{story}-design", f"{nid}-design"), (f"{story}-p1", f"{nid}-p1")]
    for src, dst in pairs:
        if (WORK / src).is_dir():
            shutil.copytree(WORK / src, WORK / dst, ignore=_ignore)
            made.append(WORK / dst)
    for folder in made:
        for f in folder.glob("*.json"):
            text = f.read_text(encoding="utf-8")
            new = (text.replace(f"work/{story}-design", f"work/{nid}-design")
                   .replace(f"{story}-design/", f"{nid}-design/")
                   .replace(f"{story}-p1", f"{nid}-p1"))
            if new != text:
                f.write_text(new, encoding="utf-8")
    sj = WORK / nid / "story.json"
    d = json.loads(sj.read_text(encoding="utf-8"))
    d["id"] = nid
    d["title"] = f"{d.get('title') or story} · picture test"
    d.setdefault("settings", {})
    d["settings"] = {**(d["settings"] or {}), "rules_draft": arm == "on"}
    d["origin"] = "picture_bench"
    steps = d.get("steps") or {}
    for name in BEFORE_STORYBOARD:
        st = steps.get(name)
        if isinstance(st, dict) and st.get("status") == "approved" and st.get("approved_by") == "run":
            st["approved_by"] = "picture_bench"
    for name in ("storyboard", "animate", "render"):
        steps.pop(name, None)
    d["steps"] = steps
    sj.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    for f in [WORK / nid / "run.json", *(WORK / nid).glob("run_*.json")]:
        f.unlink(missing_ok=True)
    for name in P1_DELETE + [p.name for p in (WORK / f"{nid}-p1").glob("creative_*.json")]:
        (WORK / f"{nid}-p1" / name).unlink(missing_ok=True)
    return made


def make_copy(nid: str, log: Path) -> str | None:
    """Make the copy like `reelgen make-it`; returns an error text or None."""
    from reelgen.config import load_config, load_env
    from reelgen.studio import make_run
    load_env()
    make_run.HARVEST = False      # test copies never go into the library's 'used in' records
    t0 = time.monotonic()
    with log.open("a", encoding="utf-8") as fh:
        def show(event, name, rec):
            fh.write(make_run.event_line(event, name, rec, time.monotonic() - t0) + "\n")
            fh.flush()
        try:
            rec = make_run.run(nid, load_config(), on_event=show)
            fh.write(make_run.timeline(rec) + "\n")
            return None if rec.get("status") == "done" else str(rec.get("error") or rec.get("status"))
        except BaseException as exc:  # noqa: BLE001 - one copy failing must not stop the others
            fh.write(traceback.format_exc())
            return f"{type(exc).__name__}: {exc}"


def measure(nid: str) -> dict | None:
    from reelgen import line_check
    from reelgen.config import load_config, load_env
    from reelgen.studio import stories
    load_env()
    job = WORK / f"{nid}-p1"
    video = job / f"{nid}-p1.mp4"
    if not video.is_file():
        return None
    if not (job / "line_check.json").is_file():
        cfg = stories.story_cfg(load_config(), stories.load_raw(nid))
        line_check.check(job, cfg, video=video, step=lambda *_: None)
    return json.loads((job / "line_check.json").read_text(encoding="utf-8"))


def contact_sheet(nid: str, out: Path) -> bool:
    stills = sorted((WORK / f"{nid}-p1" / "line_check").glob("frame-*.png"))
    if not stills:
        return False
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-i",
           str(WORK / f"{nid}-p1" / "line_check" / "frame-%02d.png"),
           "-vf", "scale=270:-1,drawtext=text='%{n}':x=6:y=6:fontsize=28:fontcolor=white:box=1:boxcolor=black@0.6,"
                  "tile=4x" + str((len(stills) + 3) // 4), "-frames:v", "1", str(out)]
    # frame-00 is the first still; start_number 0 so tiles are numbered 0.. in line order
    cmd[cmd.index("-i"):cmd.index("-i")] = ["-start_number", "0"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:  # drawtext can be missing: fall back to a plain sheet
        cmd2 = [c for c in cmd]
        cmd2[cmd2.index("-vf") + 1] = f"scale=270:-1,tile=4x{(len(stills) + 3) // 4}"
        r = subprocess.run(cmd2, capture_output=True, text=True)
    return r.returncode == 0 and out.is_file()


def lines_of(nid: str) -> list[str]:
    p = WORK / f"{nid}-p1" / "lines.json"
    try:
        return [str(r.get("hinglish") or "") for r in json.loads(p.read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        return []


def report(run_dir: Path, key: dict, summaries: dict, errors: dict) -> Path:
    md = ["# Picture test: which one is better?", "",
          "Each story is shown twice, as A and B, in random order. Watch both videos, look at the line stills "
          "(tile numbers start at 1 and follow the lines listed under each), then fill in the picks table.", ""]
    for story, arms in key.items():
        md += [f"## {story}", ""]
        for label in ("A", "B"):
            nid = arms[label]
            md += [f"### {story} · {label}", "", f"- video: `work/{nid}-p1/{nid}-p1.mp4`"]
            if errors.get(nid):
                md.append(f"- make failed: {errors[nid]}")
            sheet = run_dir / f"{story}_{label}.jpg"
            if sheet.is_file():
                md.append(f"- line stills: `{sheet.relative_to(ROOT)}`")
            s = (summaries.get(nid) or {}).get("summary")
            if s:
                md.append(f"- line check: {s['yes']} yes, {s['partly']} partly, {s['no']} no "
                          f"({s['key_no']} key lines missing, {s['to_fix']} to fix)")
            md += ["", "Lines:"] + [f"{i}. {t}" for i, t in enumerate(lines_of(nid), 1)] + [""]
    md += ["## Picks", "", "| Story | Better (A / B / tie) | Why |", "|---|---|---|"]
    md += [f"| {story} |  |  |" for story in key]
    path = run_dir / "compare.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    (ROOT / "reports").mkdir(exist_ok=True)
    shutil.copyfile(path, ROOT / "reports" / "compare-picture.md")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="comma-separated story ids (default: all)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true",
                    help="copy and reset one story, print what would run, then delete the copies")
    a = ap.parse_args()
    stories = [s for s in STORIES if not a.only or s in {x.strip() for x in a.only.split(",")}]
    if a.dry_run:
        stories = stories[:1]
    stories = [s for s in stories if (WORK / s / "story.json").is_file()]
    if not stories:
        print("no stories to test")
        return 1
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = WORK / "_picture_bench" / run_id
    taken: set[str] = set()
    key: dict[str, dict] = {}
    todo: list[tuple[str, str]] = []
    created: list[Path] = []
    for story in stories:
        arms = ["off", "on"]
        random.Random(f"{run_id}-{story}").shuffle(arms)
        key[story] = {"arms": {}}
        for label, arm in zip("AB", arms):
            nid = new_id(story, taken)
            created += copy_story(story, nid, arm)
            key[story][label] = nid
            key[story]["arms"][label] = arm
            todo.append((story, nid))
            print(f"copied {story} -> {nid} ({'rules draft' if arm == 'on' else 'published rules'})")
    if a.dry_run:
        for _story, nid in todo:
            d = json.loads((WORK / nid / "story.json").read_text(encoding="utf-8"))
            print(f"would run: make_run.run({nid!r}) (like `reelgen make-it {nid}`), settings={d.get('settings')}, "
                  f"steps={sorted(d['steps'])}, log {run_dir.relative_to(ROOT)}/{nid}.log")
            print(f"would then: line_check.check(work/{nid}-p1) and a contact sheet")
        for folder in created:
            shutil.rmtree(folder, ignore_errors=True)
        print("dry run: copies deleted")
        return 0
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    errors: dict[str, str] = {}

    def one(item):
        nid = item[1]
        err = make_copy(nid, run_dir / f"{nid}.log")
        if err:
            errors[nid] = err
            print(f"{nid}: failed: {err}")
        else:
            print(f"{nid}: made")
        try:
            return nid, measure(nid)
        except BaseException as exc:  # noqa: BLE001
            errors.setdefault(nid, f"line check failed: {exc}")
            return nid, None

    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        results = dict(ex.map(one, todo))
    for story, arms in key.items():
        for label in "AB":
            contact_sheet(arms[label], run_dir / f"{story}_{label}.jpg")
    key_out = {s: {**arms, "line_check": {l: (results.get(arms[l]) or {}).get("summary") for l in "AB"}}
               for s, arms in key.items()}
    (run_dir / "key.json").write_text(json.dumps({**key_out, "errors": errors}, indent=2), encoding="utf-8")
    path = report(run_dir, {s: {l: arms[l] for l in "AB"} for s, arms in key.items()}, results, errors)
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
