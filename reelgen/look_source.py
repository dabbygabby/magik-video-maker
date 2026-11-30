"""Learn a look from Instagram reels (decision 0029): download them, pick the frames the look is written and traced
from, and measure how the picture moves. All local: the download and the movement measure are the reel study's
(`examples/reel-study/game/fetch.py` and `media.py`, yt-dlp with the creator's browser login).

Files in the look's folder (`library/looks/<id>/`):
- `source/ig-<code>.mp4`: the downloaded reels (kept, so a redo never downloads again);
- `source/frames/<code>_<ms>.jpg` + `source/frames.json`: candidate frames (270 px wide) and which are picked;
- `refs/frame_<code>_<ms>.jpg`: the picked frames at full size, the look's references next to any screenshots;
- `motion.json`: the measured movement, per reel and pooled (`look_motion.py` turns it into reel settings);
- `camera.json`: what the camera does shot by shot, per reel and pooled (the reel study's `camera.py`; decision 0035:
  `camera_playbook.py` turns it into the kit's move sizes and the storyboard planner's camera playbook).
"""
from __future__ import annotations

import importlib
import json
import subprocess
import sys
from functools import cache
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from reelgen.config import ROOT

GAME = ROOT / "examples" / "reel-study" / "game"
MAX_LINKS = 3
PICK = 6                    # frames the look is written and traced from
MAX_PICK = 8
CANDIDATES_PER_REEL = 18
EVERY = 3                   # a candidate every 3rd measured frame (media.FPS = 6: twice a second)
EDGE_SKIP = (0.4, 0.8)      # seconds skipped at the start and the end (a black first frame, an end card)
CUT_GUARD = 0.34            # no candidate this close to a cut (half-blended frames)
DARK, BRIGHT = 14.0, 242.0  # a frame this dark or this washed out teaches nothing
BLUR_PCT = 30               # the blurriest 30% of a reel's frames are not candidates
THUMB = (24, 42)            # (w, h) of the colour thumbnails frames are compared on
CAND_W = 270                # candidate image width
MOTION_KEYS = ("cuts_per_10s", "zooms_per_10s", "pans_per_10s", "camera_move_share", "still_share", "mean_motion")

Step = Callable[[str], None]


@cache
def _game(name: str):
    """A reel-study module (fetch, media). Its folder goes at the end of the path, so it never shadows anything."""
    if str(GAME) not in sys.path:
        sys.path.append(str(GAME))
    return importlib.import_module(name)


def parse_links(links: list[str]) -> list[tuple[str, str]]:
    """[(canonical url, shortcode)] of the Instagram reel and YouTube Short links; ValueError for anything else or
    too many."""
    out: list[tuple[str, str]] = []
    for raw in links:
        raw = (raw or "").strip()
        if not raw:
            continue
        found = _game("fetch").find_links(raw)
        if not found:
            raise ValueError(f"Not an Instagram reel or YouTube Short link: {raw[:80]}")
        if found[0][1] not in {c for _, c in out}:
            out.append(found[0])
    if len(out) > MAX_LINKS:
        raise ValueError(f"Use at most {MAX_LINKS} reel links")
    return out


# ------------------------------------------------------------------------------------------------ download


def video_name(code: str) -> str:
    """The file the reel study's fetcher saves a link as: `yt-<id>.mp4` for a YouTube Short, `ig-<code>.mp4` else."""
    return f"{code}.mp4" if code.startswith("yt-") else f"ig-{code}.mp4"


def fetch(links: list[dict], src: Path, step: Step = lambda s: None) -> list[dict]:
    """Download each link into `src` (kept from an earlier run when the file is there). Returns the links with
    `status` (fetched | failed), `error`, `file` (relative to the look folder) and the reel's creator and length."""
    f = _game("fetch")
    out = []
    for i, ln in enumerate(links, 1):
        file = src / video_name(ln["code"])
        row = {**ln, "status": "fetched", "error": None, "file": f"source/{file.name}", "audio": ln.get("audio")}
        if not file.is_file():
            step(f"Downloading reel {i} of {len(links)}")
            try:
                meta = f.fetch_reel(ln["url"], ln["code"], src)["meta"]
                row.update(creator=meta.get("creator") or "", duration=meta.get("duration"), audio=meta.get("audio"))
            except f.FetchError as exc:
                row.update(status="failed", error=str(exc)[:300], file=None)
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------ measure


def measure(video: Path) -> tuple[list[np.ndarray], dict, list[float]]:
    """(grey frames at media.FPS, the movement summary, cut times in seconds) of one reel."""
    media = _game("media")
    frames = media.load_frames(video)
    steps = [media.label_step(a, b) for a, b in zip(frames, frames[1:])]
    cuts = media.find_cuts([s["diff"] for s in steps])
    mv = media.movement(frames)
    motion = {k: mv[k] for k in MOTION_KEYS if k in mv}
    motion["seconds"] = round(len(frames) / media.FPS, 2)
    return frames, motion, [(c + 1) / media.FPS for c in cuts]


def pooled(per_reel: dict[str, dict]) -> dict | None:
    """The reels' movement as one, each weighted by its length, plus the average shot length."""
    rows = [m for m in per_reel.values() if m.get("seconds")]
    if not rows:
        return None
    total = sum(m["seconds"] for m in rows)
    out: dict[str, Any] = {k: round(sum(m.get(k, 0.0) * m["seconds"] for m in rows) / total, 3) for k in MOTION_KEYS}
    out.update(reels=len(rows), seconds=round(total, 1))
    out["avg_shot_s"] = round(10.0 / out["cuts_per_10s"], 2) if out["cuts_per_10s"] > 0 else round(total / len(rows), 2)
    return out


# ------------------------------------------------------------------------------------------------ frames


def _sharpness(g: np.ndarray) -> float:
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(lap.var())


def candidate_times(frames: list[np.ndarray], cuts: list[float], fps: int) -> list[tuple[float, float]]:
    """[(t, sharpness)] of the frames worth learning from: away from the ends and the cuts, not too dark or bright,
    and not among the blurriest of the reel."""
    dur = len(frames) / fps
    rows = []
    for i in range(0, len(frames), EVERY):
        t = i / fps
        if t < EDGE_SKIP[0] or t > dur - EDGE_SKIP[1] or any(abs(t - c) < CUT_GUARD for c in cuts):
            continue
        g = frames[i]
        if not DARK < float(g.mean()) < BRIGHT:
            continue
        rows.append((round(t, 3), _sharpness(g)))
    if len(rows) > 3:
        floor = float(np.percentile([s for _, s in rows], BLUR_PCT))
        rows = [r for r in rows if r[1] >= floor]
    return rows


def _thumb(img: Image.Image) -> np.ndarray:
    """A small colour thumbnail as a vector: colour and brightness count (a look's scenes differ by hue)."""
    return np.asarray(img.convert("RGB").resize(THUMB, Image.BILINEAR), dtype=np.float32).ravel() / 255.0


def farthest(vecs: list[np.ndarray], n: int, first: int = 0, chosen: list[np.ndarray] | None = None) -> list[int]:
    """Greedy farthest-point picks: indices of `n` vectors, each as far as possible from those already chosen."""
    picked: list[int] = []
    base = list(chosen or [])
    if not base and vecs:
        picked.append(first)
        base.append(vecs[first])
    while len(picked) < min(n, len(vecs)):
        best, best_d = None, -1.0
        for i, v in enumerate(vecs):
            if i in picked:
                continue
            d = min(float(np.linalg.norm(v - b)) for b in base)
            if d > best_d:
                best, best_d = i, d
        picked.append(best)
        base.append(vecs[best])
    return picked


def grab(video: Path, t: float, dest: Path, width: int | None = None) -> Path:
    """One frame of `video` at `t` seconds as a JPEG (scaled to `width` when given)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    vf = ["-vf", f"scale={width}:-2"] if width else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", *vf,
                    "-q:v", "2", str(dest)], check=True, timeout=60)
    return dest


def candidates(video: Path, code: str, frames: list[np.ndarray], cuts: list[float], fps: int,
               look_dir: Path) -> list[dict]:
    """The reel's candidate frames: the distinct ones among the usable times, saved small for the look page."""
    times = candidate_times(frames, cuts, fps)
    if not times:
        return []
    grey = []
    for t, _ in times:
        g = frames[min(len(frames) - 1, int(round(t * fps)))]
        img = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8))
        grey.append(np.asarray(img.resize(THUMB, Image.BILINEAR), dtype=np.float32).ravel() / 255.0)
    sharpest = max(range(len(times)), key=lambda i: times[i][1])
    keep = sorted(farthest(grey, CANDIDATES_PER_REEL, first=sharpest), key=lambda i: times[i][0])
    out = []
    for i in keep:
        t = times[i][0]
        rel = f"source/frames/{code}_{int(round(t * 1000)):06d}.jpg"
        grab(video, t, look_dir / rel, CAND_W)
        out.append({"file": rel, "reel": code, "t": t, "sharp": round(times[i][1], 2), "picked": False})
    return out


def pick(cands: list[dict], look_dir: Path, n: int = PICK) -> list[str]:
    """`n` frames, taking turns between the reels, each as different as possible from those already picked."""
    if not cands:
        return []
    vecs = {c["file"]: _thumb(Image.open(look_dir / c["file"])) for c in cands}
    reels = list(dict.fromkeys(c["reel"] for c in cands))
    left = {r: [c for c in cands if c["reel"] == r] for r in reels}
    picked: list[str] = []
    k = 0
    while len(picked) < min(n, len(cands)):
        r = reels[k % len(reels)]
        k += 1
        pool = [c for c in left[r] if c["file"] not in picked]
        if not pool:
            if all(not [c for c in left[x] if c["file"] not in picked] for x in reels):
                break
            continue
        chosen = [vecs[f] for f in picked]
        first = max(range(len(pool)), key=lambda i: pool[i]["sharp"]) if not chosen else 0
        j = farthest([vecs[c["file"]] for c in pool], 1, first=first, chosen=chosen)[0]
        picked.append(pool[j]["file"])
    return picked


def full_ref(look_dir: Path, cand: dict, videos: dict[str, Path]) -> str:
    """The picked frame at full size in refs/; returns its path relative to the look folder."""
    rel = f"refs/frame_{Path(cand['file']).stem}.jpg"
    if not (look_dir / rel).is_file():
        grab(videos[cand["reel"]], cand["t"], look_dir / rel)
    return rel


# ------------------------------------------------------------------------------------------------ the whole thing


def _videos(look_dir: Path, links: list[dict]) -> dict[str, Path]:
    return {ln["code"]: look_dir / ln["file"] for ln in links if ln.get("status") == "fetched" and ln.get("file")}


def build(look_dir: Path, links: list[dict], step: Step = lambda s: None) -> dict:
    """Download, measure and pick. Writes source/frames.json and motion.json; returns
    {"links": [...with status], "frames": [picked full-size refs], "motion": pooled or None}."""
    look_dir = Path(look_dir)
    src = look_dir / "source"
    src.mkdir(parents=True, exist_ok=True)
    rows = fetch(links, src, step)
    videos = _videos(look_dir, rows)
    if not videos:
        errs = "; ".join(f"{r['code']}: {r['error']}" for r in rows if r.get("error"))
        raise ValueError(f"None of the reels could be downloaded ({errs})")
    fps = _game("media").FPS
    per_reel, cands = {}, []
    for i, (code, video) in enumerate(videos.items(), 1):
        step(f"Measuring reel {i} of {len(videos)}")
        frames, motion, cuts = measure(video)
        per_reel[code] = motion
        cands += candidates(video, code, frames, cuts, fps, look_dir)
    for i, (code, video) in enumerate(videos.items(), 1):
        step(f"Measuring the camera in reel {i} of {len(videos)}")
        measure_camera_reel(look_dir, code, video)
    write_camera(look_dir)
    picked = pick(cands, look_dir)
    for c in cands:
        c["picked"] = c["file"] in picked
    (src / "frames.json").write_text(json.dumps(cands, indent=1), encoding="utf-8")
    motion = pooled(per_reel)
    (look_dir / "motion.json").write_text(json.dumps({"reels": per_reel, "pooled": motion}, indent=1),
                                          encoding="utf-8")
    by_file = {c["file"]: c for c in cands}
    refs = [full_ref(look_dir, by_file[f], videos) for f in picked]
    return {"links": rows, "frames": refs, "motion": motion}


# ------------------------------------------------------------------------------------------------ the camera (0035)


def measure_camera_reel(look_dir: Path, code: str, video: Path) -> dict | None:
    """The camera of one reference reel (shots, moves, the sound hits they land on), kept in source/camera_<code>.json
    so a redo never measures again. None when the video can't be read (the look is made without it)."""
    keep = Path(look_dir) / "source" / f"camera_{code}.json"
    try:
        return json.loads(keep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        res = _game("camera").measure_video(Path(video))
    except Exception:  # noqa: BLE001 - a reel the camera measure can't read never fails the look
        return None
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def write_camera(look_dir: Path) -> dict | None:
    """camera.json: every measured reel's camera and the pooled playbook (None when no reel is measured)."""
    from reelgen import camera_playbook
    look_dir = Path(look_dir)
    per = {}
    for f in sorted((look_dir / "source").glob("camera_*.json")):
        try:
            per[f.stem[len("camera_"):]] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    pooled = camera_playbook.pool(list(per.values()))
    if pooled is None:
        return None
    (look_dir / "camera.json").write_text(json.dumps({"reels": {k: v.get("summary") for k, v in per.items()},
                                                      "pooled": pooled}, indent=1), encoding="utf-8")
    return pooled


def measure_camera(look_dir: Path, step: Step = lambda s: None) -> dict | None:
    """Measure the camera of a look's downloaded reels (source/ig-*.mp4; for looks learnt before decision 0035) and
    write camera.json. Returns the pooled playbook, or None for a look without reels."""
    look_dir = Path(look_dir)
    videos = sorted((look_dir / "source").glob("ig-*.mp4"))
    for i, v in enumerate(videos, 1):
        step(f"Measuring the camera in reel {i} of {len(videos)}")
        measure_camera_reel(look_dir, v.stem[3:], v)
    return write_camera(look_dir) if videos else None


def read_candidates(look_dir: Path) -> list[dict]:
    try:
        data = json.loads((Path(look_dir) / "source" / "frames.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def read_motion(look_dir: Path) -> dict | None:
    try:
        data = json.loads((Path(look_dir) / "motion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("pooled") if isinstance(data, dict) else None


def set_picked(look_dir: Path, links: list[dict], files: list[str]) -> list[str]:
    """Pick these candidate frames instead: frames.json is updated and their full-size refs made. Returns the refs."""
    look_dir = Path(look_dir)
    cands = read_candidates(look_dir)
    by_file = {c["file"]: c for c in cands}
    unknown = [f for f in files if f not in by_file]
    if unknown:
        raise ValueError(f"Unknown frames: {', '.join(unknown[:3])}")
    if not 1 <= len(set(files)) <= MAX_PICK:
        raise ValueError(f"Pick 1-{MAX_PICK} frames")
    files = list(dict.fromkeys(files))
    for c in cands:
        c["picked"] = c["file"] in files
    (look_dir / "source" / "frames.json").write_text(json.dumps(cands, indent=1), encoding="utf-8")
    videos = _videos(look_dir, links)
    return [full_ref(look_dir, by_file[f], videos) for f in files]
