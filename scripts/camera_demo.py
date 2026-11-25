"""Labelled demo clips of the camera moves of decision 0035 (crash zoom, whip pan, handheld shake, orbit), on a real
story's sets and characters.

    python scripts/camera_demo.py --bible work/<copy>-design/bible.json --out out/camera-demo [--only orbit] [--build-only]

Point it at a COPY of a story's design bible (it never writes to the bible, but keep the user's stories out of it).
Each clip is planned the way a storyboard is (s5_plan.prepare_series_shots: camera angles, orbits, staging, which aims a
crash zoom at the faces), assembled like a reel (composer.assemble) and rendered by HyperFrames, one clip at a time,
with the move's name as the caption. The story here is Ammi Ki Awaaz's (dark_storybook): Inaya and Ammi in Ammi's
bedroom, the corridor and Inaya's room; change SET_* and the cast below for another story.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import camera_angles, composer, render  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import Job  # noqa: E402
from reelgen.stages import s5_plan  # noqa: E402
from reelgen.voice import SR, write_wav  # noqa: E402

FPS = 30
LABELS = {"caption_band_y": 1400, "caption_width": 900, "caption_font_size": 54}
BEDROOM, CORRIDOR, ROOM = "ammi_bedroom", "dark_hallway_kitchen", "inaya_room"
FLOOR = round((1500 - 192) / 1920, 3)          # the sets' ground line (viewBox y 1500) as a share of the frame


def ch(cid: str, x: float, scale: float, heading: str = "camera", y: float = FLOOR) -> dict:
    return {"id": cid, "pose": "standing", "view": "front", "x": x, "y": y, "scale": scale, "facing": "right",
            "heading": heading, "acting": [], "actions": [], "speaking": []}


def shot(sid: str, a: float, b: float, setting: str, chars: list[dict], cam: dict, framing: str = "medium",
         tin: str = "cut", angle: str = "wide") -> dict:
    camera = {"type": "drift", "from": 1.0, "to": 1.04, "focus_x": 0.5, "focus_y": 0.5, "shake": 0.0, **cam}
    return {"id": sid, "start": a, "end": b, "scene": "d", "angle": angle, "setting": setting, "framing": framing,
            "transition_in": tin, "camera": camera, "characters": chars, "props": [], "fx": [],
            "transition_out": "cut", "beat": ""}


def clips(orbit_angle: str | None) -> dict[str, tuple[list[dict], list[tuple[float, float, str]]]]:
    """{name: (shots, [(start, end, label)])}."""
    # a continuous shot keeps every actor of its group on stage; the characters it lists are the ones the camera
    # frames (staging aims close-ups and mediums at them), as in a real storyboard
    two = lambda: [ch("ammi", 0.34, 0.9, "camera_right"), ch("inaya", 0.68, 0.7, "camera")]  # noqa: E731
    out = {
        "crash_zoom": ([
            shot("c1", 0.0, 1.8, BEDROOM, two(), {"type": "push_in", "from": 1.0, "to": 1.06}, "medium"),
            shot("c2", 1.8, 4.4, BEDROOM, [ch("inaya", 0.68, 0.7, "camera")],
                 {"type": "crash_zoom", "from": 1.0, "to": 1.6}, "close_up", "continuous"),
        ], [(0.0, 1.75, "Before: a slow push"), (1.8, 4.3, "Crash zoom: a punch-in on her face")]),
        "whip_pan": ([
            shot("w1", 0.0, 1.7, BEDROOM, [ch("ammi", 0.22, 0.9), ch("inaya", 0.8, 0.7)],
                 {"type": "drift", "from": 1.3, "to": 1.32, "focus_x": 0.2, "focus_y": 0.42}, "wide"),
            shot("w2", 1.7, 3.4, BEDROOM, [ch("inaya", 0.8, 0.7)],
                 {"type": "whip_pan", "from": 1.3, "to": 1.32, "focus_x": 0.8, "focus_y": 0.45}, "close_up",
                 "continuous"),
            shot("w3", 3.4, 5.4, ROOM, [ch("inaya", 0.5, 0.7)], {"type": "push_in", "from": 1.0, "to": 1.08},
                 "medium", "whip_pan"),
        ], [(0.0, 1.65, "Ammi"), (1.7, 3.35, "Whip pan to the next face (same room)"),
            (3.4, 5.3, "Whip pan between two places")]),
        "handheld": ([
            shot("h1", 0.0, 2.4, CORRIDOR, [ch("inaya", 0.5, 0.7)], {"type": "drift", "shake": 0.3}, "medium"),
            shot("h2", 2.4, 4.8, CORRIDOR, [ch("inaya", 0.5, 0.7)],
                 {"type": "push_in", "from": 1.0, "to": 1.12, "shake": 0.9}, "medium", "continuous"),
        ], [(0.0, 2.35, "Handheld, light (shake 0.3)"), (2.4, 4.7, "Handheld, strong (shake 0.9): a scare")]),
        "orbit": ([
            shot("o1", 0.0, 1.2, BEDROOM, two(), {"type": "drift", "from": 1.12, "to": 1.14}, "wide"),
            shot("o2", 1.2, 5.0, BEDROOM, two(), {"type": "orbit_right", "from": 1.14, "to": 1.18}, "wide",
                 "continuous"),
            shot("o3", 5.0, 8.4, CORRIDOR, [ch("inaya", 0.5, 0.7)], {"type": "orbit_left", "from": 1.14, "to": 1.2},
                 "medium", "cut"),
        ], [(0.0, 1.15, "Before"),
            (1.2, 4.9, "Orbit right, 45°: to the room's other drawing" if orbit_angle else "Orbit right"),
            (5.0, 8.3, "Orbit left, 30°: parallax only")]),
    }
    return out


def plan_for(name: str, shots: list[dict], labels, bible: dict) -> dict:
    """Stage the shots the way a storyboard is staged."""
    dur = shots[-1]["end"]
    views_of = {c["id"]: s5_plan.view_names(c) for c in bible["characters"]}
    ctx = {"line_starts": [s["start"] for s in shots], "duration": dur, "shot_min": 0.5, "face_horizon": 0.0,
           "characters": {c["id"]: c for c in bible["characters"]}, "heads": {},
           "cameras": camera_angles.angle_lines(bible["settings"]), "views_of": views_of, "orbit_deg": 30.0}
    staged = s5_plan.prepare_series_shots(shots, ctx)
    caps = [{"id": f"cap-{i}", "text": t, "start": a, "end": b, "words": t.split(), "emphasis": None}
            for i, (a, b, t) in enumerate(labels)]
    return {"mode": "series", "story": "camera-demo", "part": 1, "fps": FPS, "duration": dur, "part_label": "",
            "title": f"Camera: {name}", "scenes": ["d"], "shots": staged, "captions": caps, "cards": [], "beats": []}


def busy() -> bool:
    """Another HyperFrames render running (this laptop renders one at a time)."""
    ps = subprocess.run(["ps", "aux"], capture_output=True, text=True).stdout.lower()
    return any("hyperframes" in ln and "render" in ln and "grep" not in ln for ln in ps.splitlines())


def make(bible_path: Path, name: str, out_dir: Path, cfg: dict, build_only: bool = False) -> Path | None:
    bdir = bible_path.parent
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    rooms = {s["id"]: s for s in bible["settings"]}
    orbit_angle = next((n for n, a in (rooms[BEDROOM].get("angles") or {}).items()
                        if camera_angles.camera_of(n, a) == "three_quarter"), None)
    shots, labels = clips(orbit_angle)[name]
    plan = plan_for(name, shots, labels, bible)
    job = Job(id=f"camdemo-clip-{name}")
    shutil.rmtree(job.dir, ignore_errors=True)
    job.dir.mkdir(parents=True)
    for sub in ("characters", "props", "sets"):
        if (bdir / sub).is_dir():
            (job.dir / sub).symlink_to((bdir / sub).resolve(), target_is_directory=True)
    job.write_json("bible.json", bible)
    job.write_json("plan.json", plan)
    n = int(np.ceil(plan["duration"] * FPS))
    job.write_json("envelope.json", {"fps": FPS, "frames": n, "duration": plan["duration"], "sample_rate": SR,
                                     "speech_ratio": 0.0, "method": "silent (camera demo)", "values": [0.0] * n})
    write_wav(job.path("audio.wav"), np.zeros(int(round(plan["duration"] * SR)), dtype=np.float32))
    creative = {"settings": [{"id": s, "css": "", "html": ""} for s in rooms],
                "shots": [{"id": s["id"], "props": "", "fg": "", "fx": "", "js": ""} for s in plan["shots"]],
                "css": "", "notes": ""}
    project = composer.assemble(job, {**cfg, **LABELS}, plan, bible, creative, job.path("composition"))
    print(f"{name}: built {project}")
    if build_only:
        return None
    while busy():
        print("another render is running; waiting")
        time.sleep(15)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}.mp4"
    t0 = time.time()
    render.render(cfg, project, out, timeout=render.scaled_timeout(900, plan["duration"], 10))
    print(f"{name}: rendered {out} in {time.time() - t0:.0f} s")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bible", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "camera-demo")
    ap.add_argument("--only", choices=["crash_zoom", "whip_pan", "handheld", "orbit"])
    ap.add_argument("--build-only", action="store_true", help="assemble the compositions, don't render")
    a = ap.parse_args()
    cfg = load_config()
    for name in ([a.only] if a.only else ["crash_zoom", "whip_pan", "handheld", "orbit"]):
        make(a.bible.resolve(), name, a.out, cfg, a.build_only)


if __name__ == "__main__":
    main()
