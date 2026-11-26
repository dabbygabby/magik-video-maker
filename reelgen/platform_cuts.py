"""Per-platform cuts of a rendered reel (docs/channels-and-sharing.md, "Writers' room and measuring").

A channel says how each platform's cut ends (`endings: {instagram, youtube}`, each question | follow | reveal):
- follow: today's video, ending on the black "Follow for Part N" card;
- reveal: the video ends just after the last line (T0 + `REVEAL_TAIL_S`), no outro;
- question: the story's last picture (the last frame before T0 that isn't black, `held_frame_time`) holds under a dark
  scrim with the story's open question in big text in the upper middle (clear of the caption band), for about 2-3 s
  (`question_seconds`). Without a question it falls back to follow.
T0 is where the story ends: the outro card's start, else the last caption's end plus `AFTER_CAPTION_S`.
`make_cuts` never raises for one bad cut: it returns the cuts that worked and a `{platform: message}` of those that failed.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from reelgen import media, readtime
from reelgen.job import StageError

PLATFORMS = ("instagram", "youtube")
AFTER_CAPTION_S = 0.15
REVEAL_TAIL_S = 0.3
QUESTION_MIN_S = 2.0
QUESTION_MAX_S = 3.5
LOOK_BACK_S = 3.0          # how far before T0 to look for a held frame that isn't black
MIN_FRAME_LUMA = 0.06      # a frame darker than this (mean, 0-1) counts as black ...
MAX_FRAME_LUMA = 0.6       # ... one brighter than this as a white flash ...
MIN_FRAME_EDGES = 0.045    # ... and one with fewer edges than this (mean edge strength, 0-1) as empty: a flash or a fade
                           # mixing into it. Measured on Chalawa's jump-scare end: black 0.003, the flash 0.026 / 0.03,
                           # the drawn picture 0.05-0.06.
FADE_S = 0.25
SCRIM = 0.55
TOL_S = 0.1


def story_end(plan: dict[str, Any], lines: list[dict[str, Any]] | None = None) -> float:
    """T0: the outro card's start if the plan has one, else the last caption's end + 0.15 s (the last spoken line's
    end when there are no captions), never past the plan's duration."""
    dur = float(plan.get("duration") or 0)
    for c in plan.get("cards") or []:
        if c.get("kind") == "outro" and c.get("start") is not None:
            return round(float(c["start"]), 3)
    ends = [float(c["end"]) for c in plan.get("captions") or [] if c.get("end") is not None]
    if not ends:
        ends = [float(ln["end"]) for ln in lines or [] if ln.get("end") is not None]
    t0 = (max(ends) + AFTER_CAPTION_S) if ends else dur
    return round(min(t0, dur) if dur else t0, 3)


def ending_for(channel: dict[str, Any], platform: str, end_question: str) -> str:
    """The ending a platform gets; a question ending without a question is a follow ending."""
    e = (channel.get("endings") or {}).get(platform) or "follow"
    return "follow" if e == "question" and not (end_question or "").strip() else e


def question_seconds(question: str, tail_left: float, cfg: dict | None = None) -> float:
    """How long the question stays up: about 2-3 s, as the creator asked (one reading at the card reading rate,
    between `QUESTION_MIN_S` and `QUESTION_MAX_S`), and never less than the base video's remaining tail. A frozen
    frame held for the card rule's three readings ran 8 s on an 11-word question: too long a still at the end."""
    once = readtime.words(question) / max(0.1, float((cfg or {}).get("card_read_wps", readtime.DEFAULTS["card_read_wps"])))
    return round(max(float(tail_left), min(QUESTION_MAX_S, max(QUESTION_MIN_S, once))), 3)


def held_frame_time(base: Path, t0: float, fps: float, look_back: float = LOOK_BACK_S) -> float:
    """When to take the held frame: the last frame before T0 that shows a picture (not black, not a flat white flash
    or fade). A story that ends on a flash and black (a jump scare) would otherwise hold black or white; stepping back
    up to `look_back` s finds its last real picture (the creature's face, say). Falls back to the frame before T0."""
    from PIL import Image, ImageFilter, ImageStat
    step = 0.1
    with tempfile.TemporaryDirectory() as tmp:
        t = max(0.0, t0 - 1 / fps)
        stop = max(0.0, t0 - look_back)
        while t >= stop:
            png = Path(tmp) / f"f{int(t * 1000)}.png"
            _ffmpeg(["-ss", f"{t:.3f}", "-i", str(base), "-frames:v", "1", "-vf", "scale=108:-1", str(png)])
            if png.is_file():
                im = Image.open(png).convert("L")
                lum = ImageStat.Stat(im).mean[0] / 255.0
                edges = ImageStat.Stat(im.filter(ImageFilter.FIND_EDGES)).mean[0] / 255.0
                if MIN_FRAME_LUMA <= lum <= MAX_FRAME_LUMA and edges >= MIN_FRAME_EDGES:
                    return round(t, 3)
            t -= step
    return round(max(0.0, t0 - 1 / fps), 3)


def _ffmpeg(args: list[str], timeout: float = 600) -> None:
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", *args], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise StageError("ffmpeg failed: " + " ".join((p.stderr or "").split())[-400:])


def verify_cut(path: Path, expected: float) -> dict[str, Any]:
    """Video and audio streams present and the duration within 0.1 s of what was asked for."""
    info = media.probe(Path(path))
    kinds = {s.get("codec_type") for s in info.get("streams", [])}
    dur = float(info.get("format", {}).get("duration") or 0)
    fails = []
    if "video" not in kinds:
        fails.append("no video stream")
    if "audio" not in kinds:
        fails.append("no audio stream")
    if abs(dur - expected) > TOL_S:
        fails.append(f"duration is {dur:.2f}s, expected {expected:.2f}s (±{TOL_S}s)")
    if fails:
        raise StageError(f"cut failed verification ({path.name}): " + "; ".join(fails))
    return {"duration": dur, "expected_duration": expected}


def _encode_args(fps: float) -> list[str]:
    return ["-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-r", f"{fps:g}", "-c:a", "aac",
            "-movflags", "+faststart"]


def _info(base: Path) -> tuple[float, int, int, float]:
    info = media.probe(base)
    v = next(s for s in info["streams"] if s.get("codec_type") == "video")
    num, _, den = (v.get("r_frame_rate") or "30/1").partition("/")
    fps = float(num) / float(den or 1)
    return float(info["format"]["duration"]), int(v["width"]), int(v["height"]), fps or 30.0


def follow_cut(base: Path, out: Path) -> Path:
    out.unlink(missing_ok=True)
    try:
        out.hardlink_to(base)
    except OSError:
        shutil.copyfile(base, out)
    return out


def reveal_cut(base: Path, out: Path, t0: float) -> tuple[Path, float]:
    dur, _w, _h, fps = _info(base)
    end = round(min(t0 + REVEAL_TAIL_S, dur), 3)
    _ffmpeg(["-i", str(base), "-t", f"{end}", *_encode_args(fps), str(out)])
    return out, end


def frame_html(frame: Path, question: str, fonts_css: str, width: int, height: int) -> str:
    """The question over the last frame: a dark scrim and big white text in the reel's caption font."""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{fonts_css}
html,body {{ margin:0; width:{width}px; height:{height}px; overflow:hidden; background:#000; }}
#bg {{ position:absolute; inset:0; width:{width}px; height:{height}px; }}
#scrim {{ position:absolute; inset:0; background:rgba(0,0,0,{SCRIM}); }}
#q {{ position:absolute; left:90px; width:900px; top:{round(height * 0.14)}px; height:{round(height * 0.34)}px;
      display:flex; align-items:center; justify-content:center; text-align:center; color:#fff; font-family:"ReelCaption","ReelDeva",sans-serif;
      font-weight:800; font-size:92px; line-height:1.12; text-wrap:balance; text-shadow:0 6px 24px rgba(0,0,0,.6); }}
</style></head><body><img id="bg" src="{frame.name}"><div id="scrim"></div><div id="q">{html.escape(question)}</div></body></html>"""


def _fonts_css(folder: Path) -> str:
    """The composition's own @font-face rules for the caption fonts, pointed at its assets folder."""
    index = folder / "composition" / "index.html"
    if not index.is_file():
        return ""
    text = index.read_text(encoding="utf-8", errors="ignore")
    rules = [m.group(0) for m in re.finditer(r'@font-face\s*\{[^}]*?font-family:\s*"Reel(?:Caption|Deva)"[^}]*\}', text)]
    return "\n".join(r.replace('url("assets/', 'url("composition/assets/') for r in rules)


def chrome_shot(cfg: dict) -> Callable[[Path, Path, int, int], None]:
    """The default page-to-PNG function: HyperFrames' Chrome, headless, one screenshot."""
    def shot(page: Path, out: Path, width: int, height: int) -> None:
        from reelgen import render
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([render.browser_path(cfg), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--allow-file-access-from-files", "--force-device-scale-factor=1",
                            f"--window-size={width},{height}", f"--user-data-dir={tmp}/profile",
                            "--virtual-time-budget=5000", f"--screenshot={out.resolve()}", page.resolve().as_uri()],
                           check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not out.is_file():
            raise StageError("the browser wrote no screenshot of the question")
    return shot


def question_cut(base: Path, out: Path, folder: Path, t0: float, question: str, cfg: dict,
                 shot: Callable[[Path, Path, int, int], None]) -> tuple[Path, float]:
    """The base video up to T0, then its last frame darkened with the question over it."""
    dur, w, h, fps = _info(base)
    t0 = min(t0, dur)
    hold = question_seconds(question, dur - t0, cfg)
    total = round(t0 + hold, 3)
    work = folder / "cuts"
    work.mkdir(exist_ok=True)
    frame = work / "last_frame.png"
    _ffmpeg(["-ss", f"{held_frame_time(base, t0, fps):.3f}", "-i", str(base), "-frames:v", "1", str(frame)])
    page = work / "question.html"
    page.write_text(frame_html(frame, question, _fonts_css(folder).replace('url("composition/', 'url("../composition/'),
                               w, h), encoding="utf-8")
    still = work / "question.png"
    shot(page, still, w, h)
    fade = min(FADE_S, max(0.05, t0))
    graph = (f"[0:v]trim=end={t0},setpts=PTS-STARTPTS,fps={fps:g},format=yuv420p[a];"
             f"[1:v]scale={w}:{h},fps={fps:g},format=yuv420p,setpts=PTS-STARTPTS[b];"
             f"[a][b]xfade=transition=fade:duration={fade}:offset={max(0.0, t0 - fade):.3f}[v];"
             f"[0:a]atrim=end={total},asetpts=PTS-STARTPTS,apad=whole_dur={total}[aud]")
    _ffmpeg(["-i", str(base), "-loop", "1", "-framerate", f"{fps:g}", "-t", f"{hold + fade}", "-i", str(still),
             "-filter_complex", graph, "-map", "[v]", "-map", "[aud]", "-t", f"{total}", *_encode_args(fps), str(out)])
    return out, total


def make_cuts(folder: Path, base: Path, plan: dict[str, Any], lines: list[dict[str, Any]] | None,
              channel: dict[str, Any], end_question: str, cfg: dict,
              shot: Callable[[Path, Path, int, int], None] | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Both platforms' cuts next to the base video: ({platform: "<job>/<file>"}, {platform: error})."""
    t0 = story_end(plan, lines)
    cuts: dict[str, str] = {}
    errors: dict[str, str] = {}
    template = bool(plan.get("template")) or any(c.get("kind") in ("send_after", "vote") for c in plan.get("cards") or [])
    for platform in PLATFORMS:
        out = folder / f"{folder.name}.{platform}.mp4"
        try:
            # a follow cut is a hard link to the base: writing a new cut into that same name would truncate the base
            # itself, so the old cut is always removed first
            out.unlink(missing_ok=True)
            ending = ending_for(channel, platform, end_question)
            if template:        # a template part carries its own ask on screen: the base cut only (docs/templates.md)
                ending = "follow"
            if ending == "reveal":
                _, expected = reveal_cut(base, out, t0)
            elif ending == "question":
                _, expected = question_cut(base, out, folder, t0, end_question.strip(), cfg, shot or chrome_shot(cfg))
            else:
                follow_cut(base, out)
                expected = _info(base)[0]
            verify_cut(out, expected)
            cuts[platform] = f"{folder.name}/{out.name}"
        except Exception as exc:  # noqa: BLE001 - one bad cut never fails the render
            out.unlink(missing_ok=True)
            errors[platform] = " ".join(str(exc).split())[:400]
    return cuts, errors
