"""How a reel's captions and on-screen text look, read from about 8 screenshots spread over the reel.

    python captions.py <reel> [--force]     # writes runs/<reel>/captions.json

One Claude call sees only the screenshots (never stats or the Instagram caption) and fills a fixed form: whether there
are captions, where they sit, how tall, how many words at once, case, highlight, outline, emoji and other text.
Frames come from runs/<reel>/media/small.mp4 when kept, else the breakdown's screenshots, else the kept judge
screenshots; `video=` (the backfill) overrides all three with a fresh download.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import claude_call  # noqa: E402
import deal  # noqa: E402

RUNS = deal.RUNS
VERSION = 1
FRAMES = 8
SEND_WIDTH = 480
CALL = claude_call.ask      # tests replace it: CALL(blocks, schema) -> {"data", "seconds", "model", "cost_usd"}
MODEL = claude_call.MODEL   # the engine's only reading model

BANDS = ["none", "top", "upper", "middle", "lower", "bottom"]
CASES = ["none", "upper", "sentence", "mixed"]
HIGHLIGHTS = ["none", "colour", "box", "bigger", "both"]
OUTLINES = ["none", "stroke", "shadow", "box"]
OTHER = ["none", "some", "lots"]
NUMERIC = ("band_y", "text_height", "words_per_caption")

PROMPT = (
    "You are shown screenshots spread over one short vertical video, in order, with their time in seconds. Describe how "
    "the video's captions (words shown on screen as the speaker talks) and its other on-screen text look. Judge only "
    "what you can see. If there are no captions, say captions \"no\" and use \"none\" or 0 for the rest of the caption "
    "fields. `band` is where the caption block sits (top, upper, middle, lower, bottom); `band_y` is the centre of the "
    "caption block as a share of the frame height (0 = top edge, 1 = bottom edge); `text_height` is the cap height of "
    "the caption letters as a share of the frame height (about 0.02 for small, 0.04 for big); `words_per_caption` is "
    "how many words are typically visible at once; `lines` is 1, 2 or 3 (3 means 3 or more); `case` is upper, "
    "sentence or mixed; `highlight` says how the current or key word stands out (none, colour, box, bigger, both "
    "colour and size) and `highlight_colours` names those colours; `outline` is how the letters are kept readable "
    "(none, stroke, shadow, box); `emoji` says whether emoji appear in captions; `other_text` is how much text beyond "
    "the captions there is (cards, labels, counters, titles: none, some, lots); `notes` is one short line on anything "
    "else about the text style.")


class CaptionsError(Exception):
    pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _s() -> dict:
    return {"type": "string"}


def _n() -> dict:
    return {"type": "number"}


def _enum(vals: list[str]) -> dict:
    return {"type": "string", "enum": list(vals)}


def schema() -> dict:
    props = {"captions": _enum(["yes", "no"]), "band": _enum(BANDS), "band_y": _n(), "text_height": _n(),
             "words_per_caption": _n(), "lines": {"type": "integer", "enum": [1, 2, 3]}, "case": _enum(CASES),
             "highlight": _enum(HIGHLIGHTS), "highlight_colours": {"type": "array", "items": _s()},
             "outline": _enum(OUTLINES), "emoji": _enum(["yes", "no"]), "other_text": _enum(OTHER), "notes": _s()}
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


def problems(data: object) -> list[str]:
    if not isinstance(data, dict):
        return ["the answer is not an object"]
    bad = []
    for k in NUMERIC:
        v = data.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            bad.append(f"{k} must be a number")
        elif k != "words_per_caption" and not 0 <= v <= 1:
            bad.append(f"{k} must be a share between 0 and 1")
        elif k == "words_per_caption" and not 0 <= v <= 30:
            bad.append("words_per_caption must be between 0 and 30")
    return bad


# ------------------------------------------------------------------ choosing frames

def spread(items: list, n: int = FRAMES) -> list:
    """n items spread evenly over a list (all of it when shorter), keeping order."""
    if len(items) <= n:
        return list(items)
    return [items[min(len(items) - 1, int((i + 0.5) * len(items) / n))] for i in range(n)]


def _duration(video: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


def video_frames(video: Path, dest: Path, n: int = FRAMES) -> list[tuple[float, Path]]:
    """n frames at the middles of n equal parts of the video."""
    dur = _duration(video)
    if dur <= 0:
        return []
    out = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        f = dest / f"cap_{i:02d}.jpg"
        p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={SEND_WIDTH}:-2", "-q:v", "4", str(f)], capture_output=True, text=True)
        if p.returncode == 0 and f.exists() and f.stat().st_size > 0:
            out.append((round(t, 1), f))
    return out


def _resize(src: Path, dest: Path) -> Path:
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > SEND_WIDTH:
            im = im.resize((SEND_WIDTH, round(im.height * SEND_WIDTH / im.width)))
        im.save(dest, "JPEG", quality=85)
    return dest


def _time_of(p: Path) -> float:
    import re
    m = re.search(r"(\d+)m(\d+)s", p.name) or re.search(r"_(\d+)s", p.name)
    if not m:
        return 0.0
    return float(int(m.group(1)) * 60 + int(m.group(2))) if m.lastindex == 2 else float(m.group(1))


def pick_frames(reel: str, runs: Path, dest: Path, video: Path | None = None) -> list[tuple[float, Path]]:
    """(seconds, jpg) about FRAMES of them: the given video, else the kept small.mp4, else the breakdown's screenshots,
    else the kept judge screenshots. Empty when nothing is left."""
    run = Path(runs) / reel
    for v in ([Path(video)] if video else []) + [run / "media" / "small.mp4"]:
        if v.is_file():
            got = video_frames(v, dest)
            if got:
                return got
    shots: list[Path] = []
    try:
        folder = Path(json.loads((run / "vault" / "reel.json").read_text(encoding="utf-8")).get("breakdown") or "")
        shots = sorted((folder / "frames").glob("*.jpg"), key=_time_of)
    except (OSError, ValueError):
        pass
    if not shots:
        shots = sorted(run.glob("rounds/round_*/judge/actual_*.jpg"), key=_time_of)
    out = []
    for i, f in enumerate(spread(shots)):
        out.append((_time_of(f), _resize(f, dest / f"cap_{i:02d}.jpg")))
    return out


# ------------------------------------------------------------------ the call

def read(reel: str, runs: Path | None = None, video: Path | None = None, log=print) -> dict:
    """Read the captions of one reel from screenshots, save runs/<reel>/captions.json and return it."""
    runs = Path(runs or RUNS)
    run = runs / reel
    with tempfile.TemporaryDirectory() as tmp:
        frames = pick_frames(reel, runs, Path(tmp), video)
        if not frames:
            raise CaptionsError(f"{reel}: no video or screenshots left to read captions from")
        blocks: list[dict] = [{"type": "text", "text": PROMPT}]
        for t, f in frames:
            blocks += [{"type": "text", "text": f"Screenshot at {t:g} s:"}, {"type": "image", "path": str(f)}]
        extra: list[dict] = []
        for attempt in range(3):
            res = CALL(blocks + extra, schema())
            bad = problems(res["data"])
            if not bad:
                break
            if attempt == 2:
                raise CaptionsError(f"{reel}: the caption form was still wrong: " + "; ".join(bad))
            extra = [{"type": "text", "text": "Your last answer had these problems; fix them:\n"
                      + "\n".join(f"- {p}" for p in bad)}]
    data = dict(res["data"])
    if data.get("captions") == "no":      # nothing to measure: leave the numbers out, they would only dilute medians
        for k in NUMERIC:
            data[k] = None
    out = {"version": VERSION, "made": _now(), "frames": len(frames), "model": res.get("model"),
           "cost_usd": res.get("cost_usd"), **data}
    (run / "captions.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"{reel}: captions read from {len(frames)} frames")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reel")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    f = RUNS / a.reel / "captions.json"
    if f.exists() and not a.force:
        print(f.read_text(encoding="utf-8"))
        return
    print(json.dumps(read(a.reel), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
