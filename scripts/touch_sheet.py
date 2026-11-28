"""A sheet of stills so a person can judge the touches (reelgen/touches.py): every kind of touch alone on one medium
shot and one close-up of a real job's plan, each shot's own animation replaced by the touch, a still at the touch's best
moment, one labelled PNG grid. Also a comparison picture (our touch next to the same moment as the model wrote it, taken
from a video of the job made with model-written shots) and one short MP4 of a single shot carrying four touches at once.

    python scripts/touch_sheet.py <job folder> <output folder> [--story-json <story.json>] [--model-video <mp4>]
        [--medium <shot id>] [--close <shot id>] [--video-shot <shot id>] [--only sheet|compare|video] [--workers N]

The job folder is only read: it is copied into <output folder>/jobcopy and every page, still and video is built there.
No model is called."""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import reelgen.job as jobmod  # noqa: E402
from reelgen import composer, plan_check, render, touches  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.stages import s5_plan, s6_compose  # noqa: E402

SKIP = ("llm", "*.mp4", "iterations", "compose_parts", "composition")


# ------------------------------------------------------------------------------------------------ the job
class Env:
    """A copy of the job, its plan, bible, config and the on-screen boxes of every shot."""

    def __init__(self, job_dir: Path, out: Path, story_json: Path | None, work: Path | None = None):
        job_dir = Path(job_dir)
        self.out = Path(out)
        work = Path(work) if work else self.out / "jobcopy"
        dst = work / job_dir.name
        if not dst.exists():
            shutil.copytree(job_dir, dst, ignore=shutil.ignore_patterns(*SKIP))
        jobmod.WORK = work
        self.job = jobmod.Job.load(job_dir.name)
        assert str(self.job.dir).startswith(str(work)), self.job.dir        # never the original
        self.plan = self.job.read_json("plan.json")
        self.bible = self.job.read_json("bible.json")
        raw = {}
        if story_json is None:
            story = (self.job.read_json("job.json").get("extra") or {}).get("story")
            cand = job_dir.parent / str(story) / "story.json"
            story_json = cand if story and cand.is_file() else None
        if story_json:
            raw = json.loads(Path(story_json).read_text())
        from reelgen.studio import stories
        self.cfg = stories.story_cfg(load_config(), raw) if raw else load_config()
        ctx = s5_plan.series_ctx(self.job, self.cfg, self.bible, self.job.read_json("words.json"),
                                 self.job.read_json("envelope.json"), self.job.read_json("part.json"),
                                 s5_plan.series_lines(self.job))
        self.frames = {f["shot"]["id"]: f for f in plan_check.frames(self.plan["shots"], s5_plan.staging_geo(ctx), ctx)}
        self.style = self.bible.get("style") or {}
        self.creative = self.job.read_json("creative_r0.json")
        self.shots = {s["id"]: s for s in self.plan["shots"]}

    def page(self, sid: str, spec: list[dict], proj: Path) -> dict:
        """Assemble a page in which every shot is plain but `sid`, which plays `spec` as touches. Returns the part."""
        shot = copy.deepcopy(self.shots[sid])
        shot["touches"] = copy.deepcopy(spec)
        part = touches.render(shot, self.frames.get(sid), self.style, int(self.cfg.get("fps", 30)))
        problems = composer.part_problems("shot", sid, part)
        assert not problems, problems
        shots = [dict(s6_compose.plain_part("shot"), id=s["id"]) for s in self.plan["shots"]]
        for s in shots:
            if s["id"] == sid:
                s.update({k: part[k] for k in ("props", "fg", "fx", "js")})
        creative = {"settings": self.creative["settings"], "css": part["css"], "notes": "", "shots": shots}
        composer.assemble(self.job, self.cfg, self.plan, self.bible, creative, proj)
        return part

    def still(self, sid: str, spec: list[dict], at: float, tag: str) -> Path:
        proj = self.out / "pages" / tag
        self.page(sid, spec, proj)
        t = round(self.shots[sid]["start"] + at, 3)
        (p,) = render.snapshot(self.cfg, proj, [t], self.out / "frames" / tag)
        shutil.rmtree(proj, ignore_errors=True)               # the page is big (audio); the still is what we keep
        return p


# ------------------------------------------------------------------------------------------------ what goes on the sheet
def kinds_for(subject: str, other: str, prop: str) -> list[tuple[dict, float]]:
    """(touch as a person would write it, the shot-relative time of its best moment) for every kind but shake."""
    return [
        ({"kind": "glow", "on": subject, "color": "warm", "size": "normal", "mode": "flicker", "t": 0.1}, 1.2),
        ({"kind": "glow", "on": other, "color": "danger", "size": "normal", "mode": "flare", "t": 1.2}, 1.25),
        ({"kind": "fog", "where": "low", "color": "cold", "amount": "normal"}, 1.8),
        ({"kind": "steam", "on": prop, "t": 0.1}, 1.6),
        ({"kind": "dust", "what": "dust", "color": "ink"}, 1.5),
        ({"kind": "dust", "what": "sparks", "on": subject, "color": "accent", "t": 0.2}, 1.3),
        ({"kind": "flash", "color": "warm", "strength": "strong", "t": 1.0}, 1.07),
        ({"kind": "rings", "on": subject, "color": "accent", "count": 3, "t": 0.4}, 1.0),
        ({"kind": "rings", "on": [0.5, 0.5], "color": "accent", "count": 3, "t": 0.4, "style": "rings"}, 1.0),
        ({"kind": "glow", "on": other, "color": "cold", "size": "big", "mode": "pulse", "t": 0.3}, 0.85),
        ({"kind": "dust", "what": "glints", "on": other, "color": "accent", "t": 0.1}, 1.3),
        ({"kind": "card", "text": "₹50", "sub": "BALANCE", "tone": "bad", "near": subject, "t": 0.3}, 1.6),
        ({"kind": "label", "text": "LAKSHMI", "on": other, "t": 0.3}, 1.0),
        ({"kind": "note", "text": "wahi jhaadu", "to": prop, "t": 0.3}, 1.7),
        ({"kind": "word", "text": "छन", "on": subject, "style": "sound", "t": 0.3}, 0.8),
        ({"kind": "word", "text": "NAKLI", "on": [0.5, 0.55], "style": "stamp", "t": 0.3}, 0.7),
    ]


def label_of(spec: dict) -> str:
    """The touch as written: 'glow on dadi warm flicker', 'card near papa BALANCE "₹50" bad'."""
    s = [spec["kind"]]
    for key, word in (("on", "on"), ("near", "near"), ("to", "to")):
        if spec.get(key) is not None:
            v = spec[key]
            s.append(f"{word} {v if isinstance(v, str) else 'point'}")
    for key in ("where", "what", "sub", "text", "style", "size", "mode", "tone", "amount", "strength", "count", "color"):
        if spec.get(key) is not None:
            s.append(f'"{spec[key]}"' if key == "text" else str(spec[key]))
    return " ".join(s)


def pick_shots(env: Env, medium: str | None, close: str | None) -> tuple[dict, dict]:
    sh = env.plan["shots"]
    med = env.shots[medium] if medium else next(s for s in sh if s.get("framing") == "medium" and len(s["characters"]) >= 2
                                                and any(p.get("id") for p in s.get("props") or []) and s["end"] - s["start"] > 4)
    cl = env.shots[close] if close else next(s for s in sh if s.get("framing") == "close_up" and s.get("props")
                                              and s["end"] - s["start"] > 2.2)
    return med, cl


def roles(shot: dict) -> tuple[str, str, str]:
    chars = [c["id"] for c in shot["characters"]]
    subject = shot.get("subject") if shot.get("subject") in chars else chars[0]
    other = next((c for c in chars if c != subject), subject)
    prop = next((p.get("inst") or p["id"] for p in shot.get("props") or []), None)
    return subject, other, prop


# ------------------------------------------------------------------------------------------------ pictures
def _font(size: int):
    from PIL import ImageFont
    for p in (ROOT / "assets/fonts/Poppins-ExtraBold.ttf", Path("/System/Library/Fonts/Helvetica.ttc")):
        try:
            return ImageFont.truetype(str(p), size)
        except OSError:
            continue
    return ImageFont.load_default()


def grid(cells: list[tuple[Path, str]], out: Path, cols: int, scale: float, header: str = "") -> None:
    from PIL import Image, ImageDraw
    cw, ch, lab = int(1080 * scale), int(1920 * scale), 72
    rows = -(-len(cells) // cols)
    top = 60 if header else 0
    img = Image.new("RGB", (cols * (cw + 10) + 10, top + rows * (ch + lab + 10) + 10), (24, 24, 28))
    d = ImageDraw.Draw(img)
    if header:
        d.text((14, 14), header, fill=(235, 235, 235), font=_font(30))
    f = _font(22)
    for i, (path, text) in enumerate(cells):
        x, y = 10 + (i % cols) * (cw + 10), top + 10 + (i // cols) * (ch + lab + 10)
        img.paste(Image.open(path).convert("RGB").resize((cw, ch)), (x, y + lab))
        words, lines, cur = text.split(), [], ""
        for w in words:
            if len(cur + " " + w) * 13 > cw and cur:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        for j, line in enumerate(lines[:3]):
            d.text((x + 4, y + 4 + j * 22), line, fill=(255, 220, 120), font=f)
    img.save(out)


def sheet(env: Env, medium: str | None, close: str | None, workers: int) -> Path:
    med, cl = pick_shots(env, medium, close)
    jobs = []
    for shot, name in ((med, "medium"), (cl, "close-up")):
        subj, other, prop = roles(shot)
        for n, (spec, at) in enumerate(kinds_for(subj, other, prop)):
            jobs.append((shot["id"], name, spec, min(at, shot["end"] - shot["start"] - 0.1), f"{name}_{n:02d}"))
    t0 = time.time()

    def go(j):
        sid, name, spec, at, tag = j
        try:
            return env.still(sid, [spec], at, tag), f"{name} {sid}: {label_of(spec)}"
        except Exception as e:      # one bad cell must not lose the sheet
            print("FAILED", tag, e, flush=True)
            return None

    with ThreadPoolExecutor(workers) as ex:
        res = [r for r in ex.map(go, jobs) if r]
    print(f"{len(res)} stills in {time.time() - t0:.0f} s", flush=True)
    path = env.out / "touch_sheet.png"
    grid(res, path, cols=7, scale=0.3, header=f"touches: medium {med['id']} and close-up {cl['id']} of {env.job.id}")
    return path


# the pairs: (the model's shot, our touches on it, the moment, a title)
PAIRS = [
    ("p1s2_b", [{"kind": "glow", "on": "papa", "color": "warm", "mode": "flicker", "size": "normal", "t": 0.0}], 8.9, "glow"),
    ("p1s3_a", [{"kind": "fog", "where": "low", "color": "cold", "amount": "normal"}], 12.0, "fog"),
    ("p1s4_b", [{"kind": "glow", "on": "papa", "color": "cold", "mode": "pulse", "size": "normal", "t": 0.0},
                {"kind": "card", "text": "₹0", "sub": "BALANCE", "tone": "bad", "near": "papa", "t": 1.2}], 29.1, "card"),
    ("p1s7_a", [{"kind": "note", "text": "wahi jhaadu", "to": "jhaadu", "t": 2.0}], 54.6, "note"),
    ("p1s6_b", [{"kind": "glow", "on": "dadi", "color": "warm", "mode": "steady", "t": 0.0},
                {"kind": "steam", "on": "steel_cup", "t": 0.2}], 47.2, "steam"),
    ("p1s3_a2", [{"kind": "rings", "on": "sonu", "color": "accent", "count": 3, "t": 0.2}], 14.0, "rings"),
]


SOUND_PAIR = ("p1s3_a", [{"kind": "word", "text": "\u091b\u0928", "on": "sonu", "style": "sound", "t": 2.5}], 13.85, "sound word")


def compare(env: Env, model_video: Path, workers: int, env2: Env | None = None, model_video2: Path | None = None) -> Path:
    frames_dir = env.out / "compare"
    frames_dir.mkdir(parents=True, exist_ok=True)

    def go(item):
        e, mv, (sid, spec, abs_t, title) = item
        at = abs_t - e.shots[sid]["start"]
        ours = e.still(sid, spec, at, f"cmp_{title.replace(' ', '_')}")
        theirs = frames_dir / f"model_{title.replace(' ', '_')}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{abs_t:.3f}", "-i", str(mv), "-frames:v", "1",
                        str(theirs)], check=True)
        return title, sid, spec, ours, theirs

    items = [(env, model_video, p) for p in PAIRS]
    if env2 is not None and model_video2 is not None:
        items.append((env2, model_video2, SOUND_PAIR))
    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(go, items))
    cells = []
    for title, sid, spec, ours, theirs in rows:
        cells.append((ours, f"SET  {sid}: " + " + ".join(label_of(s) for s in spec)))
        cells.append((theirs, f"MODEL  {sid}: {title}"))
    path = env.out / "touch_compare.png"
    grid(cells, path, cols=4, scale=0.3, header="set (code-made touches) next to model (written by the model), same shot and moment")
    return path


def video(env: Env, sid: str, seconds: float = 12.0, name: str = "touch_shot", spec: list[dict] | None = None) -> Path:
    shot = env.shots[sid]
    subj, other, prop = roles(shot)
    spec = spec or [{"kind": "glow", "on": subj, "color": "warm", "mode": "flicker", "size": "normal", "t": 0.0},
            {"kind": "fog", "where": "low", "color": "cold", "amount": "normal", "t": 0.0},
            {"kind": "card", "text": "₹50", "sub": "BALANCE", "tone": "bad", "near": other, "t": 0.8},
            {"kind": "note", "text": "wahi jhaadu", "to": prop, "t": 2.2}]
    proj = env.out / "pages" / name
    part = env.page(sid, spec, proj)
    (env.out / f"{name}_part.json").write_text(json.dumps(part, ensure_ascii=False, indent=1))
    full = env.out / f"{name}_full.mp4"
    render.render(env.cfg, proj, full)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(full)],
                               capture_output=True, text=True, check=True).stdout.strip())
    mid = (shot["start"] + shot["end"]) / 2
    a = max(0.0, min(mid - seconds / 2, dur - seconds))
    path = env.out / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-i", str(full), "-t", f"{min(seconds, dur):.3f}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    shutil.rmtree(proj, ignore_errors=True)
    full.unlink(missing_ok=True)
    return path


def shake_video(env: Env, sid: str) -> Path:
    """A short MP4 of a shot with three jolts (a still can't show a shake), with a card so the frame's edge is visible."""
    spec = [{"kind": "shake", "strength": "soft", "t": 1.0}, {"kind": "shake", "strength": "normal", "t": 2.6},
            {"kind": "shake", "strength": "strong", "t": 4.2},
            {"kind": "card", "text": "\u20b950", "sub": "BALANCE", "tone": "bad", "near": roles(env.shots[sid])[0], "t": 0.4}]
    return video(env, sid, 8.0, "touch_shake", spec)


def mp4_frames(mp4: Path, out: Path, n: int = 6) -> Path:
    """n frames evenly across an MP4, as one labelled strip PNG (for looking at motion)."""
    from PIL import Image
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                               capture_output=True, text=True, check=True).stdout.strip())
    cells = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        f = out.parent / f"{mp4.stem}_f{i}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(f)], check=True)
        cells.append((f, f"{mp4.stem} t={t:.1f}s"))
    grid(cells, out, cols=n, scale=0.25)
    for f, _ in cells:
        f.unlink(missing_ok=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("job_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--story-json")
    ap.add_argument("--model-video", help="a video of the same job made with model-written shots (default: <job>/proof-extras.mp4)")
    ap.add_argument("--medium")
    ap.add_argument("--close")
    ap.add_argument("--video-shot", default="p1s7_a")
    ap.add_argument("--only", choices=("sheet", "compare", "video", "shake"))
    ap.add_argument("--sound-job", help="a second job folder whose shot has a sound word to compare (its own .mp4)")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    env = Env(Path(a.job_dir), out, Path(a.story_json) if a.story_json else None)
    mv = Path(a.model_video) if a.model_video else Path(a.job_dir) / "proof-extras.mp4"
    if a.only in (None, "sheet"):
        print(sheet(env, a.medium, a.close, a.workers))
    if a.only in (None, "compare") and mv.is_file():
        env2 = mv2 = None
        if a.sound_job:
            sj = Path(a.sound_job)
            env2 = Env(sj, out / "second", None, work=out / "jobcopy")
            mv2 = sj / f"{sj.name}.mp4"
        print(compare(env, mv, a.workers, env2, mv2))
    if a.only in (None, "video"):
        v = video(env, a.video_shot)
        print(v, mp4_frames(v, out / "touch_shot_frames.png"))
    if a.only in (None, "shake"):
        v = shake_video(env, a.video_shot)
        print(v, mp4_frames(v, out / "touch_shake_frames.png"))


if __name__ == "__main__":
    main()
