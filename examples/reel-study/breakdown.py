"""Break one short vertical video into audio, per-second screenshots, a word-timed transcript and a proof file.

Usage:
    python breakdown.py                          # newest video in ./input
    python breakdown.py input/reel.mp4 --lang hi
    python breakdown.py reel.mp4 --no-transcript
    python breakdown.py reel.mp4 --force --out /tmp/study
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
PHRASE_END = (".", "?", "!", "।", "…")


# ---------- helpers ----------

def run(cmd: list[str]) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"{cmd[0]} failed: {p.stderr[-600:]}")
    return p


def slugify(stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:60].strip("-")
    return s or "reel"


def mmss(t: float) -> str:
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def mmss_cc(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 6000}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def mb(n: int) -> str:
    return f"{n / 1_000_000:.1f}"


def esc(s: str) -> str:
    return s.replace("|", "\\|")


def find_video(arg: str | None) -> Path:
    if arg:
        p = Path(arg).expanduser()
        if not p.is_file():
            raise SystemExit(f"Video not found: {p}")
        return p.resolve()
    inp = HERE / "input"
    files = [f for f in inp.iterdir() if f.suffix.lower() in VIDEO_EXTS] if inp.is_dir() else []
    if not files:
        raise SystemExit(f"Put a reel in {inp} first.")
    return max(files, key=lambda f: f.stat().st_mtime)


# ---------- step 1: probe ----------

def parse_fps(s: str) -> float:
    try:
        a, _, b = s.partition("/")
        return float(a) / float(b) if b else float(a)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    return {
        "duration": float(fmt.get("duration") or v.get("duration") or 0),
        "size": int(fmt.get("size") or path.stat().st_size),
        "width": v.get("width"), "height": v.get("height"),
        "fps": parse_fps(v.get("avg_frame_rate", "0/1")),
        "audio": None if a is None else {
            "codec": a.get("codec_name"), "sample_rate": a.get("sample_rate"), "channels": a.get("channels"),
        },
    }


# ---------- step 2: audio ----------

def extract_audio(video: Path, run_dir: Path) -> dict:
    wav = run_dir / "audio.wav"
    run(["ffmpeg", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(wav)])
    info = probe(wav)
    vol = run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"]).stderr
    m_mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", vol)
    m_max = re.search(r"max_volume:\s*(-?[\d.]+) dB", vol)
    run(["ffmpeg", "-y", "-i", str(wav), "-filter_complex", "showwavespic=s=1600x300:colors=#f5a623",
         "-frames:v", "1", str(run_dir / "waveform.png")])
    return {
        "duration": info["duration"], "size": wav.stat().st_size if wav.exists() else 0,
        "mean": float(m_mean.group(1)) if m_mean else None,
        "max": float(m_max.group(1)) if m_max else None,
    }


# ---------- step 3: frames ----------

def grab_frame(video: Path, run_dir: Path, t: int) -> str | None:
    rel = f"frames/frame_{t:03d}s.jpg"
    p = subprocess.run(["ffmpeg", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-q:v", "2",
                        str(run_dir / rel)], capture_output=True, text=True)
    f = run_dir / rel
    if p.returncode != 0 or not f.exists() or f.stat().st_size == 0:
        return f"{rel}: {p.stderr[-200:].strip()}"
    return None


def contact_sheet(run_dir: Path, seconds: list[int]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=22)
    thumbs = []
    for t in seconds:
        f = run_dir / f"frames/frame_{t:03d}s.jpg"
        try:
            im = Image.open(f).convert("RGB")
        except Exception:
            im = Image.new("RGB", (216, 384), "#000000")
        w = 216
        im = im.resize((w, max(1, round(im.height * w / im.width))))
        d = ImageDraw.Draw(im)
        label = mmss(t)
        l, tp, r, b = d.textbbox((0, 0), label, font=font)
        d.rectangle((0, 0, r - l + 12, b - tp + 10), fill="#000000")
        d.text((6, 4 - tp), label, fill="#ffffff", font=font)
        thumbs.append(im)
    if not thumbs:
        return
    cols, gap = 8, 8
    rows = (len(thumbs) + cols - 1) // cols
    row_h = [max(im.height for im in thumbs[r * cols:(r + 1) * cols]) for r in range(rows)]
    sheet = Image.new("RGB", (cols * 216 + (cols + 1) * gap, sum(row_h) + (rows + 1) * gap), "#111111")
    y = gap
    for r in range(rows):
        for c, im in enumerate(thumbs[r * cols:(r + 1) * cols]):
            sheet.paste(im, (gap + c * (216 + gap), y))
        y += row_h[r] + gap
    sheet.save(run_dir / "contact_sheet.jpg", quality=85)


def make_frames(video: Path, run_dir: Path, duration: float) -> tuple[list[int], list[str]]:
    fdir = run_dir / "frames"
    fdir.mkdir(exist_ok=True)
    for old in fdir.glob("frame_*.jpg"):
        old.unlink()
    seconds = [t for t in range(0, int(duration) + 2) if t < duration - 0.05]
    with ThreadPoolExecutor(max_workers=4) as ex:
        errors = [e for e in ex.map(lambda t: grab_frame(video, run_dir, t), seconds) if e]
    (fdir / "index.json").write_text(
        json.dumps([{"t": t, "file": f"frames/frame_{t:03d}s.jpg"} for t in seconds], indent=2), encoding="utf-8")
    contact_sheet(run_dir, seconds)
    return seconds, errors


# ---------- step 4: transcript ----------

def find_api_key() -> str | None:
    key = os.environ.get("ELEVENLABS_API_KEY")
    if key:
        return key
    for d in [HERE, *HERE.parents]:
        env = d / ".env"
        if env.is_file():
            for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, sep, v = line.partition("=")
                if sep and k.strip() == "ELEVENLABS_API_KEY":
                    return v.strip().strip("'\"") or None
            return None
    return None


def call_scribe(wav: Path, key: str, lang: str) -> dict:
    boundary = "reelstudy-" + uuid.uuid4().hex
    fields = {"model_id": "scribe_v2", "timestamps_granularity": "word",
              "tag_audio_events": "true", "diarize": "true"}
    if lang != "auto":
        fields["language_code"] = lang
    body = b""
    for k, v in fields.items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode()
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
             f'Content-Type: audio/wav\r\n\r\n').encode() + wav.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request("https://api.elevenlabs.io/v1/speech-to-text", data=body, method="POST",
                                 headers={"xi-api-key": key,
                                          "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def get_raw_transcript(run_dir: Path, lang: str, force: bool) -> tuple[dict | None, str | None]:
    raw_path = run_dir / "transcript_raw.json"
    if raw_path.exists() and not force:
        print("reusing transcript_raw.json")
        return json.loads(raw_path.read_text(encoding="utf-8")), None
    key = find_api_key()
    if not key:
        return None, "no ELEVENLABS_API_KEY found"
    try:
        raw = call_scribe(run_dir / "audio.wav", key, lang)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        hint = " (check ELEVENLABS_API_KEY)" if e.code in (401, 403) else ""
        return None, f"HTTP {e.code}: {body}{hint}"
    except urllib.error.URLError as e:
        return None, f"can't reach ElevenLabs: {e.reason}"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return raw, None


def build_words(raw: dict) -> tuple[list[dict], list[dict]]:
    words, events = [], []
    for it in raw.get("words", []):
        typ = it.get("type")
        if typ == "word" and (it.get("text") or "").strip() and it.get("start") is not None:
            w = {"w": it["text"].strip(), "start": round(it["start"], 3), "end": round(it.get("end") or it["start"], 3)}
            if it.get("speaker_id") is not None:
                w["speaker"] = it["speaker_id"]
            words.append(w)
        elif typ == "audio_event":
            events.append({"text": it.get("text", ""), "start": it.get("start"), "end": it.get("end")})
    return words, events


def build_phrases(words: list[dict]) -> list[dict]:
    groups: list[list[dict]] = []
    for w in words:
        if groups:
            cur = groups[-1]
            prev = cur[-1]
            if not (w["start"] - prev["end"] >= 0.35 or prev["w"].endswith(PHRASE_END)
                    or len(cur) >= 12 or w.get("speaker") != prev.get("speaker")):
                cur.append(w)
                continue
        groups.append([w])
    out = []
    for g in groups:
        p = {"start": g[0]["start"], "end": g[-1]["end"], "text": " ".join(x["w"] for x in g)}
        if "speaker" in g[0]:
            p["speaker"] = g[0]["speaker"]
        out.append(p)
    return out


def write_transcript(run_dir: Path, video: Path, duration: float, raw: dict, seconds: list[int]) -> dict:
    words, events = build_words(raw)
    phrases = build_phrases(words)
    secs = [{"t": t, "frame": f"frames/frame_{t:03d}s.jpg",
             "text": " ".join(w["w"] for w in words if t <= w["start"] < t + 1)} for t in seconds]
    lang, prob = raw.get("language_code"), raw.get("language_probability")
    data = {"source": video.name, "duration": duration, "language": lang, "language_probability": prob,
            "text": raw.get("text", ""), "words": words, "events": events, "phrases": phrases, "seconds": secs}
    (run_dir / "transcript.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    srt = "\n".join(f"{i}\n{srt_time(p['start'])} --> {srt_time(p['end'])}\n{p['text']}\n"
                    for i, p in enumerate(phrases, 1))
    (run_dir / "transcript.srt").write_text(srt, encoding="utf-8")

    multi = len({p.get("speaker") for p in phrases}) > 1
    pct = f"{prob * 100:.0f}%" if isinstance(prob, (int, float)) else "n/a"
    md = [f"# Transcript: {video.name}", "",
          f"{duration:.2f} s, language {lang} ({pct}), {len(words)} words", "", "## Phrase by phrase", ""]
    md += ["| Start | End | Speaker | Said |", "|---|---|---|---|"] if multi else ["| Start | End | Said |", "|---|---|---|"]
    for p in phrases:
        row = [mmss_cc(p["start"]), mmss_cc(p["end"])] + ([str(p.get("speaker", ""))] if multi else []) + [esc(p["text"])]
        md.append("| " + " | ".join(row) + " |")
    md += ["", "## Second by second", "", "| Second | Screenshot | Said during this second |", "|---|---|---|"]
    for s in secs:
        name = Path(s["frame"]).name
        md.append(f"| {mmss(s['t'])} | [{name}]({s['frame']}) | {esc(s['text'])} |")
    if events:
        md += ["", "## Sounds", ""]
        md += [f"- {mmss_cc(e['start'] or 0)}–{mmss_cc(e['end'] or 0)} ({e['text'].strip('() ')})" for e in events]
    md += ["", "## Every word", ""]
    md += [f"{mmss_cc(w['start'])} – {mmss_cc(w['end'])}  {w['w']}" for w in words]
    (run_dir / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return data


# ---------- step 5: proof ----------

def write_proof(run_dir: Path, video: Path, meta: dict, aud: dict | None, seconds: list[int],
                frame_errors: list[str], tr: dict | None, tr_reason: str | None, skipped: bool) -> bool:
    checks: list[tuple[bool, str]] = []
    dur = meta["duration"]
    if aud:
        wav = run_dir / "audio.wav"
        checks.append((wav.exists() and wav.stat().st_size > 0, "audio.wav exists and is not empty"))
        diff = abs(aud["duration"] - dur)
        checks.append((diff <= 0.5, f"audio length within 0.5 s of the video's length (difference {diff:.2f} s)"))
        peak = aud["max"]
        checks.append((peak is not None and peak > -60, f"audio is not silent (peak {peak} dB)"))
    else:
        checks.append((False, "video has no audio stream"))
    good = len(seconds) - len(frame_errors)
    checks.append((good == len(seconds) and bool(seconds), f"every expected screenshot exists and is not empty ({good} of {len(seconds)})"))
    checks.append((seconds == list(range(len(seconds))), "screenshots start at 0 s and are 1 s apart"))
    if skipped:
        checks.append((True, "transcript not requested"))
    else:
        words = tr["words"] if tr else []
        checks.append((bool(words), "transcript has words" + ("" if words else f" ({tr_reason})")))
        # a very short word can come back with start == end (Scribe did this for "the" in one reel): that is fine
        ok_order = all(w["start"] <= w["end"] for w in words) and all(
            a["start"] <= b["start"] for a, b in zip(words, words[1:]))
        checks.append((ok_order, "every word ends no earlier than it starts, and starts are in non-decreasing order"))
        checks.append((bool(words) and words[-1]["end"] < dur + 0.5, "the last word ends before the video's end + 0.5 s"))

    a = meta["audio"]
    L = [f"# Proof: {video.name}", "",
         f"Made {datetime.now():%Y-%m-%d %H:%M} by breakdown.py. Folder: {run_dir}", "", "## The reel",
         f"- File: {video.name} ({mb(meta['size'])} MB)",
         f"- Length: {dur:.2f} s, {meta['width']}×{meta['height']}, {meta['fps']:.2f} fps",
         "- Sound in the file: " + (f"{a['codec']}, {a['sample_rate']} Hz, {a['channels']} channel(s)" if a else "none"), ""]
    if aud:
        L += ["## Audio", f"- audio.wav: {aud['duration']:.2f} s, 48000 Hz, mono, {mb(aud['size'])} MB",
              f"- Difference from the video's length: {abs(aud['duration'] - dur):.2f} s",
              f"- Loudness: average {aud['mean']} dB, peak {aud['max']} dB", "", "![waveform](waveform.png)", ""]
    if seconds:
        last = seconds[-1]
        L += ["## Screenshots",
              f"- {len(seconds)} screenshots, one per second, from 0:00 to {mmss(last)}, in frames/",
              f"- First: frames/frame_000s.jpg, last: frames/frame_{last:03d}s.jpg", "",
              "![contact sheet](contact_sheet.jpg)", ""]
    if frame_errors:
        L += ["Screenshot errors:"] + [f"- {e}" for e in frame_errors] + [""]
    L += ["## Transcript"]
    if tr and tr["words"]:
        w = tr["words"]
        pr = tr["language_probability"]
        pct = f"{pr * 100:.0f}%" if isinstance(pr, (int, float)) else "n/a"
        opening = " / ".join(p["text"] for p in tr["phrases"][:3])
        L += [f"- {len(w)} words, first word at {mmss_cc(w[0]['start'])}, last word ends at {mmss_cc(w[-1]['end'])}",
              f"- Language: {tr['language']} ({pct})", f"- Opening words: \"{opening}\"",
              "- Files: transcript.md (to read), transcript.srt, transcript.json (every word with start and end)"]
    else:
        L += [f"- Not made: {'not requested' if skipped else (tr_reason or 'no words found')}"]
    L += ["", "## Checks"] + [f"- {'✅' if ok else '❌'} {t}" for ok, t in checks]
    (run_dir / "proof.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(f"{'✅' if ok else '❌'} {t}" for ok, t in checks))
    print(f"Run folder: {run_dir}")
    return all(ok for ok, _ in checks)


def main() -> None:
    ap = argparse.ArgumentParser(description="Break a reel into audio, screenshots, transcript and proof.")
    ap.add_argument("video", nargs="?", help="video file (default: newest in ./input)")
    ap.add_argument("--lang", default="auto", help="auto, hi, en, ...")
    ap.add_argument("--no-transcript", action="store_true", help="skip the transcription step")
    ap.add_argument("--force", action="store_true", help="call the transcription API even if cached")
    ap.add_argument("--out", default=str(HERE / "out"), help="output folder")
    args = ap.parse_args()

    video = find_video(args.video)
    run_dir = Path(args.out).expanduser().resolve() / slugify(video.stem)
    (run_dir / "frames").mkdir(parents=True, exist_ok=True)
    print(f"Video: {video}")
    meta = probe(video)

    aud = extract_audio(video, run_dir) if meta["audio"] else None
    seconds, frame_errors = make_frames(video, run_dir, meta["duration"])

    tr: dict | None = None
    reason: str | None = None
    skipped = args.no_transcript or aud is None
    if aud is None:
        reason = "the video has no audio"
    elif not args.no_transcript:
        raw, reason = get_raw_transcript(run_dir, args.lang, args.force)
        if raw:
            tr = write_transcript(run_dir, video, meta["duration"], raw, seconds)
    ok = write_proof(run_dir, video, meta, aud, seconds, frame_errors, tr, reason,
                     args.no_transcript)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
