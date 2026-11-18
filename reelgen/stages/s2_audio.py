"""S2 — cut the voiceover from the video, normalise it, and compute the mouth envelope."""
from __future__ import annotations

import math
import os
import wave

import numpy as np

from reelgen import media
from reelgen.job import Job, StageError

NAME = "audio"
OUTPUTS = ["audio.wav", "envelope.json"]

METHOD = "rms(2x hop, centred) → p10–p95 → attack 0.7 / release 0.35"


def raw_rms(samples: np.ndarray, sr: int, fps: int) -> np.ndarray:
    """RMS per video frame, window = 2x hop centred on the frame."""
    x = np.asarray(samples, dtype=np.float64)
    hop = sr / fps
    n = math.ceil(len(x) / hop)
    if n == 0:
        return np.zeros(0)
    cs = np.concatenate([[0.0], np.cumsum(x * x)])
    idx = np.arange(n)
    c = (idx + 0.5) * hop
    a = np.clip(np.floor(c - hop).astype(np.int64), 0, len(x))
    b = np.clip(np.floor(c + hop).astype(np.int64), 0, len(x))
    cnt = b - a
    sums = cs[b] - cs[a]
    out = np.zeros(n)
    ok = cnt > 0
    out[ok] = np.sqrt(np.maximum(sums[ok], 0) / cnt[ok])
    return out


def compute_envelope(samples: np.ndarray, sr: int, fps: int) -> list[float]:
    rms = raw_rms(samples, sr, fps)
    if len(rms) == 0:
        return []
    lo, hi = np.percentile(rms, 10), np.percentile(rms, 95)
    if hi - lo < 1e-9:
        return [0.0] * len(rms)
    v = np.clip((rms - lo) / (hi - lo), 0, 1)
    y = np.empty_like(v)
    y[0] = v[0]
    for i in range(1, len(v)):
        a = 0.7 if v[i] > y[i - 1] else 0.35
        y[i] = y[i - 1] + a * (v[i] - y[i - 1])
    return [round(float(t), 3) for t in y]


def _read_wav(path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise StageError(f"unexpected WAV sample width {sw * 8} bit (expected 16)")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def run(job: Job, cfg: dict) -> None:
    sel = job.read_json("select.json")
    start, end = float(sel["start"]), float(sel["end"])
    dur = end - start
    if dur <= 0.3:
        raise StageError(f"selected segment is too short ({dur:.2f}s)")
    fps = int(cfg.get("fps", 30))

    video = job.video_path
    if not video.exists():
        raise StageError(f"video not found: {video}")
    if not media.has_stream(video, "audio"):
        raise StageError("the video has no audio track")

    job.dir.mkdir(parents=True, exist_ok=True)
    tmp = job.path(".audio.tmp.wav")
    final = job.path("audio.wav")
    af = (
        "loudnorm=I=-16:TP=-1.5:LRA=11,"
        "afade=t=in:st=0:d=0.15,"
        f"afade=t=out:st={dur - 0.15:.3f}:d=0.15"
    )
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-y",
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
        "-vn", "-ac", "1", "-af", af, "-ar", "48000", "-c:a", "pcm_s16le", str(tmp),
    ]
    try:
        media.run(cmd, timeout=600)
        actual = media.duration(tmp)
        if abs(actual - dur) > 0.05:
            raise StageError(
                f"audio is {actual:.3f}s but the segment is {dur:.3f}s "
                "(does --start/--duration run past the end of the video?)"
            )
        os.replace(tmp, final)
    finally:
        if tmp.exists():
            tmp.unlink()

    samples, sr = _read_wav(final)
    rms = raw_rms(samples, sr, fps)
    if len(rms) == 0 or np.percentile(rms, 95) < 1e-4:
        raise StageError("the audio in this window is silent — check --start")
    values = compute_envelope(samples, sr, fps)
    speech = sum(1 for x in values if x > 0.15) / len(values)
    job.write_json("envelope.json", {
        "fps": fps,
        "frames": len(values),
        "duration": round(len(samples) / sr, 3),
        "sample_rate": sr,
        "speech_ratio": round(speech, 3),
        "method": METHOD,
        "values": values,
    })
