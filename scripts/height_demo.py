"""Demo of decision 0041: camera height (eye / low / high shots; sets and characters drawn from there; a tilt default)
and walks into the distance, on a real part's cast and sets.

    python scripts/height_demo.py --job work/<copy-of-a-part> [--shot <id>] [--out out/height-demo]
                                  [--book draft|published] [--no-draw] [--build-only]

Point it at a COPY of a part's job folder under work/. Three 2.6 s shots of the same staging at eye level, low and high,
then a walk away up the ground and back, are staged like a storyboard (s5_plan.prepare_series_shots), then (unless
--no-draw) camera_height.ensure draws the sets and characters from those heights with real Claude calls into the
story's kit. The clip is assembled like a reel (composer.assemble) twice: with the drawings, and with the rule
cast.height-views removed ("tilt only"). Renders and frames: out/height-demo/height_demo.mp4, compare_heights.jpg,
compare_walk.jpg, report.json.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import camera_angles, camera_height, composer, render, rulebook, staging  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import Job  # noqa: E402
from reelgen.stages import s5_plan  # noqa: E402
from reelgen.voice import SR, write_wav  # noqa: E402

FPS = 30
D = 2.6
WALK = 4.6
LABELS = {"caption_band_y": 1400, "caption_width": 900, "caption_font_size": 54}
CAPTIONS = ["Eye level", "Low angle: seen from below", "High angle: seen from above",
            "Walk into the distance and back"]


def busy() -> bool:
    """Another render or snapshot is running (this laptop renders one at a time)."""
    ps = subprocess.run(["pgrep", "-fl", "hyperframes|chrome-headless"], capture_output=True, text=True).stdout
    return any(ln.strip() for ln in ps.splitlines() if "pgrep" not in ln)


def wait_free(say=print) -> None:
    while busy():
        say("  another render is running; waiting 20 s")
        time.sleep(20)


def pick_shot(plan: dict, wanted: str | None) -> dict:
    shots = plan["shots"]
    if wanted:
        return next(s for s in shots if s["id"] == wanted)
    for s in shots:
        cs = s.get("characters") or []
        if s.get("framing") == "medium" and 1 <= len(cs) <= 2 and all((c.get("pose") or "standing") == "standing" for c in cs):
            return s
    raise SystemExit("no medium shot with 1-2 standing characters; pass --shot")


def make_shots(src: dict) -> list[dict]:
    camera = {"type": "drift", "from": 1.0, "to": 1.04, "focus_x": 0.5, "focus_y": 0.5, "shake": 0.0}
    out = []
    for i, h in enumerate(camera_height.HEIGHTS):
        chars = [{"id": c["id"], "pose": c.get("pose") or "standing", "view": c.get("view") or "front",
                  "heading": c.get("heading"), "facing": c.get("facing"), "x": c["x"], "y": c["y"],
                  "scale": c["scale"], "acting": [], "actions": [], "speaking": []} for c in src["characters"]]
        held = {c["id"] for c in chars}
        props = [copy.deepcopy(p) for p in src.get("props") or [] if p.get("held_by") in held]
        out.append({"id": f"h_{h}", "start": round(i * D, 3), "end": round((i + 1) * D, 3), "scene": "d",
                    "angle": src.get("angle"), "setting": src["setting"], "framing": "medium",
                    "transition_in": "cut", "camera": dict(camera), "camera_height": h, "characters": chars,
                    "props": props, "fx": [], "transition_out": "cut", "beat": ""})
    return out


def walk_shot(src: dict, angle_entry: dict, start: float) -> dict:
    ground = (s5_plan.angle_ground(angle_entry) if angle_entry else None) or 0.68
    c0 = src["characters"][0]

    def act(t, dur, x, y):
        return {"kind": "walk_to", "t": round(t, 3), "dur": dur, "x": x, "y": round(y, 3), "view": None,
                "facing": None, "heading": None, "pose": None, "hand": None, "to": None, "speed": None,
                "mood": None}
    char = {"id": c0["id"], "pose": "standing", "view": "front", "x": 0.5, "y": ground, "scale": 1.0,
            "facing": c0.get("facing"), "heading": "camera", "acting": [], "speaking": [],
            "actions": [act(start + 0.4, 1.8, 0.62, ground - 0.12), act(start + 2.6, 1.6, 0.42, ground + 0.03)]}
    return {"id": "h_walk", "start": round(start, 3), "end": round(start + WALK, 3), "scene": "d",
            "angle": src.get("angle"), "setting": src["setting"], "framing": "wide", "transition_in": "cut",
            "camera": {"type": "drift", "from": 1.0, "to": 1.03, "focus_x": 0.5, "focus_y": 0.5, "shake": 0.0},
            "camera_height": "eye", "characters": [char], "props": [], "fx": [], "transition_out": "cut", "beat": ""}


def build_ctx(bible: dict, shots: list[dict], cfg: dict) -> dict:
    dur = shots[-1]["end"]
    return {"line_starts": [s["start"] for s in shots], "duration": dur, "shot_min": 0.5, "face_horizon": 0.0,
            "characters": {c["id"]: c for c in bible["characters"]}, "heads": {},
            "cameras": camera_angles.angle_lines(bible["settings"]),
            "views_of": {c["id"]: s5_plan.view_names(c) for c in bible["characters"]}, "orbit_deg": 30.0,
            "height_on": True, "height_views_on": True,
            "depth": {**s5_plan.depth_map(bible["settings"]), **camera_height.depth_lines(bible["settings"], cfg)},
            "height_numbers": camera_height.numbers(cfg),
            "staging_opts": staging.options(cfg, compose=True, depth=True, height=True, walk_depth=True)}


def make_plan(staged: list[dict]) -> dict:
    dur = staged[-1]["end"]
    labels = [(s["start"], s["end"] - 0.05, t) for s, t in zip(staged, CAPTIONS)]
    caps = [{"id": f"cap-{i}", "text": t, "start": a, "end": b, "words": t.split(), "emphasis": None}
            for i, (a, b, t) in enumerate(labels)]
    return {"mode": "series", "story": "height-demo", "part": 1, "fps": FPS, "duration": dur, "part_label": "",
            "title": "Camera height", "scenes": ["d"], "shots": staged, "captions": caps, "cards": [], "beats": []}


def build(name: str, pdir: Path, cfg: dict, plan: dict, bible: dict) -> tuple[Path, float]:
    job = Job(id=name)
    shutil.rmtree(job.dir, ignore_errors=True)
    job.dir.mkdir(parents=True)
    for sub in ("characters", "props", "sets"):
        if (pdir / sub).is_dir():
            (job.dir / sub).symlink_to((pdir / sub).resolve(), target_is_directory=True)
    job.write_json("bible.json", bible)
    job.write_json("plan.json", plan)
    n = int(np.ceil(plan["duration"] * FPS))
    job.write_json("envelope.json", {"fps": FPS, "frames": n, "duration": plan["duration"], "sample_rate": SR,
                                     "speech_ratio": 0.0, "method": "silent (height demo)", "values": [0.0] * n})
    write_wav(job.path("audio.wav"), np.zeros(int(round(plan["duration"] * SR)), dtype=np.float32))
    creative = {"settings": [{"id": s["id"], "css": "", "html": ""} for s in bible["settings"]],
                "shots": [{"id": s["id"], "props": "", "fg": "", "fx": "", "js": ""} for s in plan["shots"]],
                "css": "", "notes": ""}
    project = composer.assemble(job, {**cfg, **LABELS}, plan, bible, creative, job.path("composition"))
    print(f"{name}: built {project}")
    return project, plan["duration"]


def mid(s: dict) -> float:
    return round((s["start"] + s["end"]) / 2, 3)


def snap1(cfg: dict, project: Path, t: float, out: Path) -> Path:
    wait_free()
    return render.snapshot(cfg, project, [t], out, timeout=600)[0]


def strip(items: list[tuple[Path, str]], out: Path) -> None:
    from PIL import Image, ImageDraw
    ims = []
    for p, lab in items:
        im = Image.open(p).convert("RGB")
        ims.append((im.resize((540, int(im.size[1] * 540 / im.size[0]))), lab))
    pad = 40
    canvas = Image.new("RGB", (552 * len(ims) - 12, ims[0][0].size[1] + pad), (18, 18, 18))
    d = ImageDraw.Draw(canvas)
    for i, (im, lab) in enumerate(ims):
        canvas.paste(im, (552 * i, pad))
        d.text((552 * i + 10, 12), lab, fill=(255, 196, 64))
    canvas.save(out, quality=88)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--job", required=True)
    ap.add_argument("--shot")
    ap.add_argument("--out", default="out/height-demo")
    ap.add_argument("--book", choices=("draft", "published"), default="draft")
    ap.add_argument("--no-draw", action="store_true")
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args()

    job = Job.load(Path(a.job).name)
    pdir = job.dir
    plan0 = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    book = rulebook.draft() if a.book == "draft" else rulebook.current()
    cfg = rulebook.for_kind(load_config(), plan0.get("reel_kind") or rulebook.kind_of(None, None, None), book=book)

    src = pick_shot(plan0, a.shot)
    rooms = {s["id"]: s for s in bible["settings"]}
    angle_entry = (rooms.get(src["setting"], {}).get("angles") or {}).get(src.get("angle")) or {}
    raw = make_shots(src)
    raw.append(walk_shot(src, angle_entry, 3 * D))
    ctx = build_ctx(bible, raw, cfg)
    staged = s5_plan.prepare_series_shots(copy.deepcopy(raw), ctx)

    rep = None
    if not a.no_draw:
        rep = camera_height.ensure(job, cfg, staged, views_on=True, say=print)
        bible = job.read_json("bible.json")
        ctx["characters"] = {c["id"]: c for c in bible["characters"]}
        ctx["depth"].update(camera_height.depth_lines(bible["settings"], cfg))
        ctx["height_fallback"] = {tuple(k) for k in rep["failed_sets"]}
        staged = s5_plan.prepare_series_shots(copy.deepcopy(raw), ctx)

    plan = make_plan(staged)
    book_tilt = copy.deepcopy(book)
    _strip_rule(book_tilt, camera_height.VIEWS_RULE)
    cfg_tilt = {**cfg, "rulebook": book_tilt}
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    main_proj, dur = build("height-demo-clip", pdir, cfg, plan, bible)
    tilt_proj, _ = build("height-demo-clip-tilt", pdir, cfg_tilt, plan, bible)

    files = {}
    report = {"shot_used": src["id"], "ensure": rep, "files": files, "shots": []}
    for s in staged:
        report["shots"].append({"id": s["id"], "camera_height": s.get("camera_height"),
                                "characters": [{"id": c["id"], "x": c.get("x"), "y": c.get("y"), "scale": c.get("scale")}
                                               for c in s["characters"]],
                                "walk_depth_scales": [ac.get("depth_scale") for c in s["characters"]
                                                      for ac in c.get("actions") or [] if ac.get("kind") == "walk_to"]})
    files["plan"] = str(out / "plan.json")
    (out / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"shot {src['id']}; report {out / 'report.json'}")
    if a.build_only:
        return

    wait_free()
    mp4 = out / "height_demo.mp4"
    t0 = time.time()
    render.render(cfg, main_proj, mp4, timeout=render.scaled_timeout(900, dur, 10))
    print(f"rendered {mp4} in {time.time() - t0:.0f} s")
    files["video"] = str(mp4)
    by = {s["id"]: s for s in staged}
    fr = out / "frames"
    eye, low, high, walk = by["h_eye"], by["h_low"], by["h_high"], by["h_walk"]
    f_eye = snap1(cfg, main_proj, mid(eye), fr / "eye")
    f_low = snap1(cfg, main_proj, mid(low), fr / "low")
    f_high = snap1(cfg, main_proj, mid(high), fr / "high")
    w = [snap1(cfg, main_proj, walk["start"] + dt, fr / f"walk{i}") for i, dt in enumerate((0.3, 2.3, 4.3))]
    t_low = snap1(cfg, tilt_proj, mid(low), fr / "tilt_low")
    t_high = snap1(cfg, tilt_proj, mid(high), fr / "tilt_high")
    strip([(f_eye, "eye level"), (t_low, "low: tilt only"), (f_low, "low: drawn from below"),
           (t_high, "high: tilt only"), (f_high, "high: drawn from above")], out / "compare_heights.jpg")
    strip(list(zip(w, ("start", "far (shrunk)", "back (grown)"))), out / "compare_walk.jpg")
    files["compare_heights"] = str(out / "compare_heights.jpg")
    files["compare_walk"] = str(out / "compare_walk.jpg")
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print("frames:", out)


def _strip_rule(book: dict, rule_id: str) -> None:
    """Remove a rule from a rulebook (wherever the book keeps its rules) so it counts as not published."""
    def walk(o):
        if isinstance(o, dict):
            for k in [k for k, v in o.items() if k == rule_id]:
                del o[k]
            for k, v in list(o.items()):
                if isinstance(v, list):
                    o[k] = [x for x in v if not (isinstance(x, dict) and x.get("id") == rule_id)]
                walk(o[k])
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(book)


if __name__ == "__main__":
    main()
