"""A short demo of a look drawn as a rich illustration (decision 0055), made through the normal pipeline.

    python scripts/look_demo.py draw  [--dir work/ink-horror-demo-design] [--look ink_horror] [--view]
    python scripts/look_demo.py clip  --bible <design>/bible.json --hero hukma --ghost chudail --setting kuldhara_lanes
                                      --out out/look-demo/ink_horror.mp4

`draw` writes a small design bible in the look (Hukma, a chudail and one Kuldhara lane: the 12 Dec probe's subjects)
and draws the two fronts and the lane's wide angle side by side with the pipeline's own drawing steps
(story_design._draw_character, design.ensure_set_angles; `--view` also draws Hukma's three-quarter angle), timing each.
`clip` builds a 12 s clip like a reel (staged like a storyboard, composer.assemble, HyperFrames): the hero in the lane
under a slow push, a glance, a blink, a drawn-arm gesture and a spoken line, his close-up, then the ghost's close-up.
Run it on another bible (a flat look's) with the same cast roles to compare render times on the same plan.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import camera_angles, composer, design, look_drawing, render, staging, styles  # noqa: E402
from reelgen.character_demo import envelope  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.job import Job  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.stages import s5_plan  # noqa: E402
from reelgen.voice import SR, write_wav  # noqa: E402

FPS = 30
FLOOR = round((1500 - 192) / 1920, 3)    # the set's ground line (viewBox y 1500) as a share of the frame

HUKMA = {
    "id": "hukma", "name": "Hukma", "gender": "male", "age": "about 45",
    "role": "a Rajasthani camel-cart driver who walks into the abandoned village of Kuldhara at 2 am looking for water",
    "look": "Thin and wiry, real adult proportions (the head about 1/7 of his height). A long, weathered dark-brown "
            "face: high cheekbones, deep lines across the forehead and round the eyes, a sharp nose, grey-flecked "
            "stubble and a thick black moustache curled at the ends. Deep-set dark eyes under heavy lids; thick "
            "eyebrows that pull up and together when he is afraid.",
    "outfit": "A faded red-and-orange striped safa (turban) with a loose tail, a worn off-white kurta and dhoti with "
              "real cloth folds, a brown woollen shawl over his left shoulder, scuffed leather jootis.",
    "accessories": ["a brass lantern hanging low from his right hand (drawn inside #arm-r), its warm light on his face "
                    "and kurta from below", "a thin silver kada on his right wrist"],
    "palette": {"skin": "#8a5a3a", "hair": "#1b1512", "outfit": "#d8cdb8", "outfit_accent": "#b8432c",
                "detail": "#5a3b22"},
    "personality": "Practical and stubborn, more thirsty than afraid until he sees her.",
    "acting_notes": "Moves carefully and heavily; when afraid he freezes and only his eyes move first, then his head.",
    "scale": 1.0,
}
CHUDAIL = {
    "id": "chudail", "name": "Chudail", "gender": "female", "age": "looks about 25, long dead",
    "role": "the ghost bride of the lane, waiting in a doorway",
    "look": "A tall, too-thin woman with real proportions but a neck a little too long. Ashen grey-blue skin, sunken "
            "cheeks, dark hollows round pale clouded eyes with no pupils, cracked lips in a faint wrong smile, a dull "
            "red bindi smeared down her forehead. Wet black hair hangs over half her face and past her waist. Long "
            "bony fingers with dark nails. Bare feet turned backwards at the ankles (the sign of a chudail).",
    "outfit": "A torn, dirty maroon wedding saree with a tarnished gold border, its pallu over her head; old glass "
              "bangles on both wrists.",
    "accessories": ["torn pallu over the head", "glass bangles", "smeared red bindi"],
    "palette": {"skin": "#8d98a3", "hair": "#0e0f12", "outfit": "#5e1a22", "outfit_accent": "#a8893a",
                "detail": "#2a2f36"},
    "personality": "Silent and patient; she never hurries.",
    "acting_notes": "Barely moves: slow head tilts, a slow lean forward, a slow reach. Genuinely frightening face.",
    "scale": 1.0,
}
LANE = {
    "id": "kuldhara_lanes", "name": "Kuldhara lane at night",
    "description": "A narrow lane of the abandoned sandstone village of Kuldhara near Jaisalmer: roofless sandstone "
                   "houses with carved jharokhas, a heavy wooden door with iron studs, a brass lantern on an iron hook, "
                   "a charpai leaning on a wall, clay pots, sand underfoot, a khejri tree and a small temple shikhara "
                   "at the far end.",
    "time_of_day": "night, about 2 am",
    "lighting": "A full moon low in the upper left: cold blue-grey light, the left houses in shadow and the right walls "
                "moonlit; one brass lantern on the right wall throws a warm orange pool on the wall and the sand.",
    "palette": ["#0f1420", "#26324a", "#5d6b86", "#a9b6c9", "#c9a36a", "#e8a24a"],
    "background": ["dark blue night sky with a low full moon and thin cloud", "the temple shikhara and a khejri tree"],
    "midground": ["sandstone houses on both sides with jharokhas and doors", "the lantern on the right wall"],
    "foreground": ["a broken wall edge on the left", "a clay pot and dry grass on the right"],
}
LANE_ANGLE = {"wide": {"ground_y": 1500, "camera": "front",
                       "brief": "looking straight down the lane from its middle: the houses on both sides run back to "
                                "the temple at the far end, fog lies low at the far end, the sand of the lane is the "
                                "ground the characters stand on, the lantern's warm pool on the right wall"}}


def _say(msg: str) -> None:
    print(msg, flush=True)


# ------------------------------------------------------------------------------------------------ draw
def write_bible(bdir: Path, look: str) -> Path:
    style = json.loads((styles.LIB_LOOKS / look / "style.json").read_text(encoding="utf-8"))
    bible = {"story": {"title": "Kuldhara ki gali", "genre": "Rajasthani folk horror",
                       "logline": "At 2 am a camel-cart driver walks into Kuldhara for water, and a bride waits in a "
                                  "doorway.",
                       "mood": style.get("mood") or "eerie"},
             "style": {**style["style"], "direction": look},
             "characters": [dict(HUKMA), dict(CHUDAIL)], "settings": [dict(LANE)], "props": {}}
    bdir.mkdir(parents=True, exist_ok=True)
    bp = bdir / "bible.json"
    bp.write_text(json.dumps(bible, ensure_ascii=False, indent=1), encoding="utf-8")
    return bp


def draw(bdir: Path, look: str, view: bool) -> dict:
    from reelgen.studio import story_design
    bp = write_bible(bdir, look)
    cfg = look_drawing.apply(load_config(), look)
    llm = LLM(cfg, bdir / "llm")
    times: dict[str, float] = {}
    errors: dict[str, str] = {}

    def timed(name, fn):
        t0 = time.time()
        try:
            fn()
        except Exception as e:   # noqa: BLE001 - report every drawing, keep the others going
            errors[name] = str(e)[:400]
        times[name] = round(time.time() - t0, 1)
        _say(f"{name}: {times[name]} s" + (f"  FAILED {errors[name]}" if name in errors else ""))

    bible = json.loads(bp.read_text(encoding="utf-8"))
    jobs = [(f"front {c['id']}", lambda c=c: story_design._draw_character(bp, cfg, llm, bible, c, None))
            for c in bible["characters"]]
    jobs.append(("set kuldhara_lanes/wide", lambda: design.ensure_set_angles(bp, cfg, LANE["id"], LANE_ANGLE)))
    threads = [threading.Thread(target=timed, args=j) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if view and "front hukma" not in errors:
        timed("view hukma/three_quarter", lambda: design.ensure_views(bp, cfg, ["hukma"], views=("three_quarter",)))
    out = {"look": look, "seconds": times, "errors": errors, "kb": _sizes(bdir)}
    (bdir / "draw_times.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def _sizes(bdir: Path) -> dict[str, float]:
    return {str(p.relative_to(bdir)): round(p.stat().st_size / 1024, 1)
            for p in sorted([*bdir.glob("characters/*.svg"), *bdir.glob("sets/*.svg")])}


# ------------------------------------------------------------------------------------------------ clip
def ch(cid: str, x: float, acting=(), speaking=(), scale: float = 1.0) -> dict:
    return {"id": cid, "pose": "standing", "view": "front", "x": x, "y": FLOOR, "scale": scale, "facing": "right",
            "heading": "camera", "actions": [], "speaking": [{"start": a, "end": b} for a, b in speaking],
            "acting": [{"t": t, "do": do, "dur": d, "speed": sp, "size": "normal"} for t, do, d, sp in acting]}


def shot(sid: str, a: float, b: float, setting: str, chars: list[dict], cam: dict, framing: str) -> dict:
    camera = {"type": "push_in", "from": 1.0, "to": 1.06, "focus_x": 0.5, "focus_y": 0.5, "shake": 0.0, **cam}
    return {"id": sid, "start": a, "end": b, "scene": "d", "angle": "wide", "setting": setting, "framing": framing,
            "transition_in": "cut", "camera": camera, "characters": chars, "props": [], "fx": [],
            "transition_out": "cut", "beat": "", "subject": chars[0]["id"]}


def clip_plan(hero: str, ghost: str, setting: str, bible: dict, measured: tuple[dict, dict, dict] = ({}, {}, {}),
              cfg: dict | None = None) -> tuple[dict, list[tuple[float, float]]]:
    """The clip's plan, staged like a storyboard; `measured` = the drawings' (heads, faces, parts) boxes, which the
    close-ups are framed on (s5_plan._measure_heads)."""
    talk = [(2.7, 4.3)]
    shots = [
        shot("d1", 0.0, 4.6, setting, [ch(hero, 0.5, [(0.7, "look_left", 0.6, "slow"), (1.8, "arm_raise_r", 0.8, "slow")],
                                         talk)], {"from": 1.0, "to": 1.08}, "wide"),
        shot("d2", 4.6, 8.0, setting, [ch(hero, 0.5, [(0.3, "brows_raise", 0.6, "normal"),
                                                      (0.3, "eyes_wide", 0.6, "normal"), (1.6, "lean_back", 0.8, "slow")])],
             {"from": 1.0, "to": 1.05}, "close_up"),
        shot("d3", 8.0, 12.0, setting, [ch(ghost, 0.5, [(1.0, "head_tilt_left", 1.2, "slow"),
                                                       (2.4, "lean_in", 1.0, "slow")])],
             {"from": 1.0, "to": 1.1}, "close_up"),
    ]
    for s in shots:   # the acting times above are within the shot; the plan's are absolute
        for c in s["characters"]:
            for m in c["acting"]:
                m["t"] = round(s["start"] + m["t"], 3)
    dur = shots[-1]["end"]
    views_of = {c["id"]: s5_plan.view_names(c) for c in bible["characters"]}
    ctx = {"line_starts": [s["start"] for s in shots], "duration": dur, "shot_min": 0.5, "face_horizon": 0.0,
           "characters": {c["id"]: c for c in bible["characters"]}, "heads": measured[0], "faces": measured[1],
           "parts": measured[2], "staging_opts": staging.options(cfg, framing=True),
           "cameras": camera_angles.angle_lines(bible["settings"]), "views_of": views_of, "orbit_deg": 30.0}
    staged = s5_plan.prepare_series_shots(shots, ctx)
    lines = [(0.2, 2.6, "Raat ke do baje, Kuldhara ki gali"), (2.7, 4.5, "Koi hai? Paani milega?"),
             (4.6, 7.9, "Jawab mein sirf sannata tha"), (8.0, 11.8, "Aur darwaze par woh khadi thi")]
    caps = [{"id": f"cap-{i}", "text": t, "start": a, "end": b, "words": t.split(), "emphasis": None}
            for i, (a, b, t) in enumerate(lines)]
    plan = {"mode": "series", "story": "look-demo", "part": 1, "fps": FPS, "duration": dur, "part_label": "",
            "title": "Look demo", "scenes": ["d"], "shots": staged, "captions": caps, "cards": [], "beats": []}
    return plan, talk


def busy() -> bool:
    ps = subprocess.run(["ps", "aux"], capture_output=True, text=True).stdout.lower()
    return any("hyperframes" in ln and "render" in ln and "grep" not in ln for ln in ps.splitlines())


def clip(bible_path: Path, hero: str, ghost: str, setting: str, out: Path, build_only: bool = False) -> dict:
    bdir = bible_path.parent
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    keep = {hero, ghost}
    bible = {**bible, "characters": [c for c in bible["characters"] if c["id"] in keep],
             "settings": [s for s in bible["settings"] if s["id"] == setting]}
    cfg = look_drawing.apply_bible(load_config(), bible)
    job = Job(id=f"look-demo-{out.stem}")
    shutil.rmtree(job.dir, ignore_errors=True)
    job.dir.mkdir(parents=True)
    for sub in ("characters", "props", "sets"):
        if (bdir / sub).is_dir():
            (job.dir / sub).symlink_to((bdir / sub).resolve(), target_is_directory=True)
    faces, parts = {}, {}
    heads = s5_plan._measure_heads(job, cfg, bible, faces, parts)
    plan, talk = clip_plan(hero, ghost, setting, bible, (heads, faces, parts), cfg)
    job.write_json("bible.json", bible)
    job.write_json("plan.json", plan)
    job.write_json("envelope.json", envelope(plan["duration"], talk))
    write_wav(job.path("audio.wav"), np.zeros(int(round(plan["duration"] * SR)), dtype=np.float32))
    creative = {"settings": [{"id": setting, "css": "", "html": ""}],
                "shots": [{"id": s["id"], "props": "", "fg": "", "fx": "", "js": ""} for s in plan["shots"]],
                "css": "", "notes": ""}
    t0 = time.time()
    project = composer.assemble(job, cfg, plan, bible, creative, job.path("composition"))
    built = round(time.time() - t0, 1)
    _say(f"built {project} in {built} s")
    res = {"bible": str(bible_path), "duration": plan["duration"], "build_s": built}
    if build_only:
        return res
    while busy():
        _say("another render is running; waiting")
        time.sleep(15)
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    render.render(cfg, project, out, timeout=render.scaled_timeout(900, plan["duration"], 10))
    res["render_s"] = round(time.time() - t0, 1)
    res["render_s_per_reel_s"] = round(res["render_s"] / plan["duration"], 2)
    res["out"] = str(out)
    _say(json.dumps(res))
    out.with_suffix(".json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--dir", type=Path, default=ROOT / "work" / "ink-horror-demo-design")
    d.add_argument("--look", default="ink_horror")
    d.add_argument("--view", action="store_true", help="also draw the hero's three-quarter angle")
    c = sub.add_parser("clip")
    c.add_argument("--bible", type=Path, required=True)
    c.add_argument("--hero", default="hukma")
    c.add_argument("--ghost", default="chudail")
    c.add_argument("--setting", default="kuldhara_lanes")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--build-only", action="store_true")
    a = ap.parse_args()
    if a.cmd == "draw":
        print(json.dumps(draw(a.dir.resolve(), a.look, a.view), indent=1))
    else:
        clip(a.bible.resolve(), a.hero, a.ghost, a.setting, a.out.resolve(), a.build_only)


if __name__ == "__main__":
    main()
