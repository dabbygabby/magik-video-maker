"""Before and after of staging (decision 0039) on a real story's plan: thirds, looking room, depth scale, the close-up
aim, the held beat before the cut, plus the plan's competing actions and the cards' read time.

    python scripts/staging_demo.py --job <copy-of-a-part> [--out out/staging-demo] [--frames 6] [--build-only]
                                   [--book draft|published]

Point it at a COPY of a part's job folder under work/ (it writes only into --out, but keep the creator's stories out
of it). No LLM calls: the plan's own shots are staged twice, the way staging worked before decision 0039 ("before")
and with the new rules on ("after"); both are assembled like a reel (composer.assemble, the part's own creative layer)
and HyperFrames snapshots the shots that changed, one composition at a time. Writes before/after plans, a report
(report.json) and side-by-side frames (compare_<shot>.jpg).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import acting, composer, orbit, readtime, render, rulebook, scriptgen, staging  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import Job  # noqa: E402
from reelgen.stages import s5_plan  # noqa: E402
from reelgen.stages.s7_qa import latest_creative  # noqa: E402


def busy() -> bool:
    """Another render or snapshot is running (this laptop renders one at a time)."""
    ps = subprocess.run(["pgrep", "-fl", "hyperframes|chrome-headless"], capture_output=True, text=True).stdout
    return any(ln.strip() for ln in ps.splitlines() if "pgrep" not in ln)


def wait_free(say=print) -> None:
    while busy():
        say("  another render is running; waiting 20 s")
        time.sleep(20)


def head_x(geo, c: dict) -> float:
    g = geo(c["id"], c.get("pose") or "standing", c.get("view") or "front")
    st = {"x": c["x"], "y": c["y"], "scale": c["scale"], "facing": c.get("facing")}
    h = staging.frame_box(g["head"], g["ground"], st)
    return (h[0] + h[2]) / 2


def on_screen_x(shot: dict, x: float) -> float:
    """Where a frame x shows at the shot's closest camera end (close-ups and mediums zoom about their focus)."""
    a, b = staging.cam_states(shot.get("camera"))
    s, ox, _, tx, _ = max((a, b), key=lambda c: c[0])
    return ox + (x - ox) * s + tx


def changes(before: list[dict], after: list[dict], geo) -> list[dict]:
    out = []
    for b, a in zip(before, after):
        row = {"shot": a["id"], "framing": a.get("framing"), "subject": a.get("subject"), "moves": []}
        for cb, ca in zip(b.get("characters") or [], a.get("characters") or []):
            hb, ha = on_screen_x(b, head_x(geo, cb)), on_screen_x(a, head_x(geo, ca))
            if abs(hb - ha) > 8 or abs(cb["scale"] - ca["scale"]) > 0.005:
                row["moves"].append({"id": ca["id"], "face_x": [round(hb), round(ha)],
                                     "scale": [cb["scale"], ca["scale"]], "y": [cb["y"], ca["y"]]})
        holds = [m for c in a.get("characters") or [] for m in c.get("acting") or [] if m.get("do") == "hold"]
        holds_b = [m for c in b.get("characters") or [] for m in c.get("acting") or [] if m.get("do") == "hold"]
        if len(holds) > len(holds_b):
            row["hold_added"] = True
        if row["moves"] or row.get("hold_added"):
            out.append(row)
    return out


def snap(job: Job, cfg: dict, plan: dict, bible: dict, creative: dict, project: Path, times: list[float],
         out: Path) -> list[Path]:
    composer.assemble(job, cfg, plan, bible, creative, project)
    wait_free()
    return render.snapshot(cfg, project, times, out, timeout=600)


def side_by_side(a: Path, b: Path, label: str, out: Path) -> None:
    from PIL import Image, ImageDraw
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    w, h = ia.size
    k = 540 / w
    ia, ib = ia.resize((540, int(h * k))), ib.resize((540, int(h * k)))
    pad = 64
    canvas = Image.new("RGB", (540 * 2 + 12, ia.size[1] + pad), (18, 18, 18))
    canvas.paste(ia, (0, pad))
    canvas.paste(ib, (552, pad))
    d = ImageDraw.Draw(canvas)
    d.text((10, 8), f"BEFORE  {label}", fill=(235, 235, 235))
    d.text((562, 8), "AFTER (decision 0039)", fill=(255, 196, 64))
    for x0 in (0, 552):                                  # the thirds, for the eye
        for f in (1 / 3, 2 / 3):
            d.line([(x0 + 540 * f, pad), (x0 + 540 * f, canvas.size[1])], fill=(255, 196, 64), width=1)
    canvas.save(out, quality=88)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--job", required=True)
    ap.add_argument("--out", default="out/staging-demo")
    ap.add_argument("--frames", type=int, default=6)
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--book", choices=("draft", "published"), default="published")
    args = ap.parse_args()

    job = Job.load(args.job)
    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    lines = s5_plan.series_lines(job)
    part = job.read_json("part.json")
    words = job.read_json("words.json")
    envelope = job.read_json("envelope.json")
    book = rulebook.draft() if args.book == "draft" else rulebook.current()
    kind = plan.get("reel_kind") or rulebook.kind_of(None, None, None)
    cfg = rulebook.for_kind(load_config(), kind, book=book)
    ctx = s5_plan.series_ctx(job, cfg, bible, words, envelope, part, lines)
    geo = s5_plan.staging_geo(ctx)
    shots = plan["shots"]

    before = orbit.prune(staging.stage(shots, geo), ctx.get("views_of") or {})
    after = orbit.prune(staging.stage(shots, geo, **s5_plan.staging_args(ctx)), ctx.get("views_of") or {})
    if scriptgen.rule_on(ctx["strengths"], "storyboard.hold-before-cut"):
        after = acting.add_cut_holds(after, lines, ctx.get("staging_cfg"))
    cards_after = s5_plan.plan_cards(part, lines, float(plan["duration"]), read_cfg=s5_plan.read_cfg(cfg, ctx["strengths"]))
    out = ROOT / args.out / args.job
    out.mkdir(parents=True, exist_ok=True)
    p_before = dict(plan, shots=before)
    p_after = dict(plan, shots=after, cards=cards_after)
    (out / "plan_before.json").write_text(json.dumps(p_before, indent=1, ensure_ascii=False))
    (out / "plan_after.json").write_text(json.dumps(p_after, indent=1, ensure_ascii=False))

    diff = changes(before, after, geo)
    comp = acting.competing_actions(after, ctx.get("staging_cfg"))
    report = {
        "job": args.job, "rulebook": book.get("version"), "shots": len(after),
        "subjects": {s["id"]: s.get("subject") for s in after},
        "changed_shots": diff,
        "competing_actions": {"count": len(comp), "pairs": comp},
        "competing_actions_before_staging_change": len(acting.competing_actions(before, ctx.get("staging_cfg"))),
        "hold_problems": acting.hold_problems(after, lines, ctx.get("staging_cfg")),
        "reaction_shots": [after[i]["id"] for i, _ in acting.reaction_shots(after, lines, ctx.get("staging_cfg"))],
        "cards_before": readtime.card_problems(plan.get("cards"), plan.get("hud"), cfg),
        "cards_after": readtime.card_problems(cards_after, plan.get("hud"), cfg),
        "staging_problems_after": [p for g in staging.groups_of(after) for p in staging.problems(g, geo)],
    }
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"{args.job}: {len(diff)} of {len(after)} shots changed; competing actions {len(comp)}; "
          f"hold problems {len(report['hold_problems'])}; reaction shots {len(report['reaction_shots'])}")
    for r in diff:
        print("  ", r["shot"], r["framing"], "subject", r["subject"], r["moves"], "hold" if r.get("hold_added") else "")
    if args.build_only or not diff:
        return

    # the changed shots with the biggest moves first, a moment after the shot starts (clear of the transition in)
    pick = sorted(diff, key=lambda r: -max([abs(m["face_x"][1] - m["face_x"][0]) + 400 * abs(m["scale"][1] - m["scale"][0])
                                            for m in r["moves"]] or [0]))[:args.frames]
    by_id = {s["id"]: s for s in after}
    times = sorted({round(min(by_id[r["shot"]]["start"] + 0.6, (by_id[r["shot"]]["start"] + by_id[r["shot"]]["end"]) / 2), 3)
                    for r in pick})
    _, creative = latest_creative(job)
    fb = snap(job, cfg, p_before, bible, creative, out / "comp_before", times, out / "before")
    fa = snap(job, cfg, p_after, bible, creative, out / "comp_after", times, out / "after")
    at = {round(t, 3): r for t in times for r in pick
          if abs(t - round(min(by_id[r["shot"]]["start"] + 0.6, (by_id[r["shot"]]["start"] + by_id[r["shot"]]["end"]) / 2), 3)) < 1e-6}
    for t, a, b in zip(times, sorted(fb), sorted(fa)):
        r = at.get(round(t, 3))
        name = r["shot"] if r else f"t{t:g}"
        side_by_side(a, b, f"{name} t={t:g}s subject={r and r['subject']}", out / f"compare_{name}.jpg")
    print("frames:", out)


if __name__ == "__main__":
    main()
