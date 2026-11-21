"""How a reel sounds, how it is voiced and how its picture moves, measured locally (no paid AI).

    python media.py reel-004            # measure one reel from its kept media (runs/<reel>/media/) or its breakdown
    python media.py all [--force]       # every reel whose audio and video are available and has no media.json

Saved as runs/<reel>/media.json: {"version", "made", "sound", "voice", "movement"}. Sound is measured with Google's
YAMNet classifier (game/models/yamnet.tflite; without the model, sound NAMES are null but every timing and loudness
measure still runs). Voice is per-word loudness and pitch (YIN, in numpy). Movement is camera motion (cut, zoom, pan,
still) found by phase correlation between frames six times a second. Nothing here imports ReelGen.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import deal  # noqa: E402

RUNS = deal.RUNS
VERSION = 1
MODEL = HERE / "models" / "yamnet.tflite"
CLASS_MAP = HERE / "models" / "yamnet_class_map.csv"
SR = 16000                 # analysis sample rate (YAMNet's)
WINDOW = 15600             # YAMNet input: 0.975 s
HOP = 7680                 # 0.48 s
SILENCE_DB = -45.0
MUSIC_HOP_SCORE = 0.2      # a hop counts as music at this score
MUSIC_UNDER_VOICE_SCORE = 0.15
MUSIC_FIRST, MUSIC_LAST = 132, 276   # YAMNet's music block: "Music", genres, instruments, music moods
NOT_EFFECT_NAMES = range(0, 6)       # speech classes
NOT_EFFECT_FROM = 494                # "Silence" and the room/recording classes after it
FPS = 6                    # movement is measured at this many frames a second
FRAME_W = 180
CUT_DIFF = 40.0
STILL_DIFF = 2.0
ZOOM_STEP = 0.006
PAN_STEP = 0.015


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _round(x, n=2):
    return None if x is None else round(float(x), n)


def _db(x: float) -> float:
    return 20.0 * np.log10(max(float(x), 1e-9))


def _rms(y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y)))) if len(y) else 0.0


# ------------------------------------------------------------------ loading

def load_audio(path: Path, sr: int = SR) -> np.ndarray:
    """Mono float32 samples (-1..1) at sr Hz, decoded and resampled by ffmpeg."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"cannot read audio {path}: {p.stderr.decode(errors='replace')[-200:]}")
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def load_frames(path: Path, fps: int = FPS, width: int = FRAME_W) -> list[np.ndarray]:
    """Grey frames (float32, ~width px wide), one every 1/fps second."""
    import av
    frames: list[np.ndarray] = []
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        h = max(8, int(round(stream.codec_context.height * width / stream.codec_context.width / 2)) * 2)
        nxt = 0.0
        for fr in c.decode(stream):
            t = float(fr.pts * stream.time_base) if fr.pts is not None else nxt
            if t + 1e-6 < nxt:
                continue
            g = fr.reformat(width=width, height=h, format="gray").to_ndarray()
            frames.append(g.astype(np.float32))
            nxt += 1.0 / fps
            while nxt <= t:     # a gap in the video: do not fall behind
                nxt += 1.0 / fps
    return frames


# ------------------------------------------------------------------ YAMNet

class Yamnet:
    """Thin wrapper: scores(window of 15600 samples at 16 kHz) -> 521 scores."""

    def __init__(self, model: Path = MODEL, class_map: Path = CLASS_MAP):
        from ai_edge_litert.interpreter import Interpreter
        self.it = Interpreter(model_path=str(model))
        self.it.allocate_tensors()
        self.inp = self.it.get_input_details()[0]["index"]
        self.out = self.it.get_output_details()[0]["index"]
        with open(class_map, newline="", encoding="utf-8") as f:
            self.names = [r["display_name"] for r in csv.DictReader(f)]

    def scores(self, window: np.ndarray) -> np.ndarray:
        w = np.zeros(WINDOW, dtype=np.float32)
        w[:min(WINDOW, len(window))] = window[:WINDOW]
        self.it.set_tensor(self.inp, w)
        self.it.invoke()
        return np.array(self.it.get_tensor(self.out)[0], dtype=np.float32)


def load_yamnet() -> Yamnet | None:
    if not MODEL.exists() or not CLASS_MAP.exists():
        return None
    try:
        return Yamnet()
    except Exception:  # noqa: BLE001  (no tflite runtime, a broken model: names are skipped)
        return None


# ------------------------------------------------------------------ words

def _words(tr: dict) -> list[dict]:
    out = []
    for w in (tr or {}).get("words") or []:
        if not str(w.get("w", "")).strip():
            continue
        try:
            out.append({"w": str(w["w"]), "start": float(w["start"]), "end": float(w["end"])})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda w: w["start"])


def speech_intervals(words: list[dict]) -> list[tuple[float, float]]:
    """The union of the words' intervals."""
    merged: list[list[float]] = []
    for w in sorted(words, key=lambda w: w["start"]):
        if merged and w["start"] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], w["end"])
        else:
            merged.append([w["start"], w["end"]])
    return [(a, b) for a, b in merged]


def _overlap(intervals: list[tuple[float, float]], a: float, b: float) -> float:
    return sum(max(0.0, min(b, e) - max(a, s)) for s, e in intervals)


# ------------------------------------------------------------------ sound

ONSET_K = 3.0              # spectral-flux threshold: median + K * MAD of the whole clip
ONSET_RISE_DB = 6.0        # the sound must also get this much louder than the background just before it
ONSET_RISE_IN_SPEECH_DB = 14.0   # inside a word the bar is higher: syllables are not effects
WORD_START_GUARD = 0.2     # an onset this close to a word start is the word (speech-to-text times are not exact)
ONSET_LOUD_DB = 15.0       # and the hit must come within this many dB of the clip's loud level (breaths are not effects)


def onsets(y: np.ndarray, sr: int = SR, min_gap: float = 0.25,
           speech: list[tuple[float, float]] | None = None) -> list[float]:
    """Times of sudden sounds: spectral-flux peaks above an adaptive threshold (median + K*MAD of the clip's own flux)
    that are also clearly louder than the local background (median level of the half second before; at least
    ONSET_RISE_DB, ONSET_RISE_IN_SPEECH_DB inside a spoken word). At least min_gap apart (the stronger one is kept)."""
    n, hop = 512, 160
    if len(y) < n + hop:
        return []
    win = np.hanning(n).astype(np.float32)
    idx = np.arange(0, len(y) - n, hop)
    frames = np.stack([y[i:i + n] * win for i in idx])
    mag = np.log1p(30.0 * np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(mag[1:] - mag[:-1], 0).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    med = float(np.median(flux))
    mad = float(np.median(np.abs(flux - med))) * 1.4826
    thr = max(med + ONSET_K * mad, 0.15 * float(flux.max()), 1e-6)
    level = 20 * np.log10(np.maximum(np.sqrt(np.mean(np.square(frames), axis=1)), 1e-6))   # dB per frame
    loud = float(np.percentile(level, 90)) - ONSET_LOUD_DB
    per_s = sr / hop
    pre_n, post_n, gap_n = int(0.5 * per_s), max(1, int(0.1 * per_s)), int(0.03 * per_s)
    side = max(1, int(0.05 * sr / hop))
    peaks = []
    for i in range(len(flux)):
        lo, hi = max(0, i - side), min(len(flux), i + side + 1)
        if flux[i] < thr or flux[i] < flux[lo:hi].max():
            continue
        before = level[max(0, i - gap_n - pre_n):max(1, i - gap_n)]
        rise = float(level[i:i + post_n + 1].max() - np.median(before))
        t = i * hop / sr
        need = ONSET_RISE_IN_SPEECH_DB if speech and _overlap(speech, t - 0.1, t + 0.15) > 0.0 else ONSET_RISE_DB
        if rise >= need and level[i:i + post_n + 1].max() >= loud:
            peaks.append(i)
    peaks.sort(key=lambda i: -flux[i])
    kept: list[int] = []
    for i in peaks:
        if all(abs(i - j) * hop / sr >= min_gap for j in kept):
            kept.append(i)
    return sorted(round(float(i * hop / sr), 3) for i in kept)


def yamnet_hops(y: np.ndarray, yam: Yamnet) -> tuple[list[float], np.ndarray]:
    """Start times and the (hops, 521) scores of YAMNet on 0.48 s hops."""
    starts = list(range(0, max(1, len(y) - WINDOW + HOP), HOP))
    rows = [yam.scores(y[s:s + WINDOW]) for s in starts]
    return [s / SR for s in starts], np.array(rows)


EFFECT_CLASS_NAMES = (
    "Whoosh, swoosh, swish", "Thump, thud", "Thunk", "Bang", "Slap, smack", "Whack, thwack", "Smash, crash", "Whip",
    "Beep, bleep", "Ping", "Ding", "Clang", "Clicking", "Explosion", "Burst, pop", "Boom", "Crack", "Slam",
    "Effects unit", "Sound effect", "Zing", "Boing", "Squeal", "Breaking", "Rumble", "Gunshot, gunfire",
    "Chink, clink", "Doorbell", "Ding-dong", "Bell", "Chime")
YAMNET_EFFECT_SCORE = 0.02     # YAMNet scores are tiny under speech (speech takes the probability): voice alone stays < 0.02
YAMNET_EFFECT_SHIFT = 0.3      # a hit is placed this long before the middle of the 0.975 s window that heard it
EFFECT_DEDUPE = 0.3            # a YAMNet hit this close to an onset hit is the same effect


def yamnet_effects(y: np.ndarray, yam: Yamnet, sr: int = SR) -> list[dict]:
    """Effects heard under speech by YAMNet's effect-like classes (whoosh, thump, bang, ding, click ...): 0.24 s hops,
    a hop scoring >= YAMNET_EFFECT_SCORE on any of them is a hit; hits within half a second are one (the strongest)."""
    idx = [i for i, n in enumerate(yam.names) if n in EFFECT_CLASS_NAMES]
    if not idx or len(y) < WINDOW:
        return []
    step = HOP // 2
    starts = list(range(0, len(y) - WINDOW + 1, step))
    best = []
    for st in starts:
        sc = yam.scores(y[st:st + WINDOW])[idx]
        best.append((float(sc.max()), st / sr + WINDOW / sr / 2 - YAMNET_EFFECT_SHIFT, yam.names[idx[int(np.argmax(sc))]]))
    hits: list[tuple[float, float, str]] = []
    for sc, t, nm in best:
        if sc < YAMNET_EFFECT_SCORE:
            continue
        if hits and t - hits[-1][1] <= 0.5:
            if sc > hits[-1][0]:
                hits[-1] = (sc, t, nm)
        else:
            hits.append((sc, t, nm))
    return [{"t": round(max(0.0, t), 3), "label": nm, "score": _round(sc, 3)} for sc, t, nm in hits]


def _music_mask(names: list[str]) -> np.ndarray:
    m = np.zeros(len(names), dtype=bool)
    m[MUSIC_FIRST:MUSIC_LAST + 1] = True
    return m


def _effect_mask(names: list[str]) -> np.ndarray:
    m = np.ones(len(names), dtype=bool)
    m[MUSIC_FIRST:MUSIC_LAST + 1] = False
    m[list(NOT_EFFECT_NAMES)] = False
    m[NOT_EFFECT_FROM:] = False
    return m


def sound(y: np.ndarray, words: list[dict], anatomy: dict | None = None, yam: Yamnet | None = None,
          sr: int = SR) -> dict:
    duration = len(y) / sr
    speech = speech_intervals(words)
    speech_share = sum(b - a for a, b in speech) / duration if duration else 0.0
    # silence: share of 50 ms frames below -45 dBFS
    fr = int(0.05 * sr)
    levels = [_db(_rms(y[i:i + fr])) for i in range(0, max(0, len(y) - fr + 1), fr)]
    silence_share = sum(1 for v in levels if v < SILENCE_DB) / len(levels) if levels else 0.0

    # sound effects: onsets that are not a word starting
    starts = [w["start"] for w in words]
    effects = [{"t": t, "label": None, "score": None} for t in onsets(y, sr, speech=speech)
               if not any(abs(t - s) <= WORD_START_GUARD for s in starts)]

    out = {"duration_s": _round(duration), "speech_share": _round(speech_share, 3),
           "silence_share": _round(silence_share, 3), "music_share": None, "music_under_voice": None,
           "music_level_db": None, "music_labels": None, "top_classes": None,
           "sfx": effects, "sfx_per_10s": _round(10 * len(effects) / duration) if duration else 0.0,
           "sfx_labels": None, "hit_on_turn_share": None, "hit_on_beat_share": None, "yamnet": yam is not None}

    if yam is not None and len(y):
        names = yam.names
        times, sc = yamnet_hops(y, yam)
        music = _music_mask(names)
        music_score = sc[:, music].max(axis=1)
        in_speech = np.array([_overlap(speech, t, t + WINDOW / sr) >= 0.5 * WINDOW / sr for t in times])
        hop_db = np.array([_db(_rms(y[int(t * sr):int(t * sr) + WINDOW])) for t in times])
        is_music = music_score >= MUSIC_HOP_SCORE
        out["music_share"] = _round(is_music.mean(), 3)
        if in_speech.any():
            out["music_under_voice"] = _round((music_score[in_speech] >= MUSIC_UNDER_VOICE_SCORE).mean(), 3)
        quiet_music = is_music & ~in_speech
        if quiet_music.any() and in_speech.any():
            out["music_level_db"] = _round(np.median(hop_db[quiet_music]) - np.median(hop_db[in_speech]), 1)
        totals = sc[:, music].sum(axis=0)
        mnames = [n for n, m in zip(names, music) if m]
        order = np.argsort(-totals)
        out["music_labels"] = [mnames[i] for i in order if mnames[i] != "Music" and totals[i] > 0][:5]
        out["top_classes"] = [names[i] for i in np.argsort(-sc.sum(axis=0))[:8]]
        for h in yamnet_effects(y, yam, sr):          # effects under speech, which the onset detector cannot see
            if not any(abs(h["t"] - e["t"]) <= EFFECT_DEDUPE for e in effects):
                effects.append(h)
        effects.sort(key=lambda e: e["t"])
        out["sfx"] = effects
        out["sfx_per_10s"] = _round(10 * len(effects) / duration) if duration else 0.0
        eff = _effect_mask(names)
        for e in effects:
            if e["label"]:
                continue
            s = max(0, int((e["t"] - 0.2) * sr))
            seg = yam.scores(y[s:s + WINDOW]) * eff
            i = int(np.argmax(seg))
            if seg[i] > 0.01:       # nothing but speech, music or room sound in the window: no name
                e["label"], e["score"] = names[i], _round(seg[i], 3)
        out["sfx_labels"] = dict(Counter(e["label"] for e in effects if e["label"]).most_common())

    read = (anatomy or {}).get("read") or {}
    et = [e["t"] for e in effects]
    turns = [float(t["t"]) for t in read.get("turns") or [] if "t" in t]
    if anatomy is not None and turns:
        out["hit_on_turn_share"] = _round(sum(1 for t in turns if any(abs(t - x) <= 0.5 for x in et)) / len(turns), 3)
    beats = [float(b["t0"]) for b in read.get("beats") or [] if "t0" in b]
    if anatomy is not None and beats:
        out["hit_on_beat_share"] = _round(sum(1 for t in beats if any(abs(t - x) <= 0.5 for x in et)) / len(beats), 3)
    return out


# ------------------------------------------------------------------ voice

def yin_pitch(seg: np.ndarray, sr: int = SR, fmin: float = 70.0, fmax: float = 400.0,
              threshold: float = 0.15) -> float | None:
    """Pitch of one frame in Hz by the YIN difference function, None when unvoiced."""
    tmin, tmax = int(sr / fmax), int(sr / fmin)
    n = len(seg)
    if n < tmax * 2 or _db(_rms(seg)) < -55:
        return None
    x = seg.astype(np.float64)
    size = 1 << (2 * n - 1).bit_length()
    f = np.fft.rfft(x, size)
    acf = np.fft.irfft(f * np.conj(f), size)[:n]
    cum = np.concatenate([[0.0], np.cumsum(x * x)])
    taus = np.arange(1, tmax + 2)
    # d(tau) = sum_{j<n-tau} (x_j - x_{j+tau})^2
    d = np.array([(cum[n - t] - cum[0]) + (cum[n] - cum[t]) - 2 * acf[t] for t in taus])
    dn = d * taus / np.maximum(np.cumsum(d), 1e-12)
    tau = None
    for t in range(tmin, tmax + 1):
        if dn[t - 1] < threshold:
            while t < tmax and dn[t] < dn[t - 1]:
                t += 1
            tau = t
            break
    if tau is None:
        return None
    a, b, c = dn[tau - 2], dn[tau - 1], dn[tau]      # parabolic refinement around the dip
    den = a - 2 * b + c
    shift = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
    return float(sr / (tau + max(-1.0, min(1.0, shift))))


def word_pitch(y: np.ndarray, w: dict, sr: int = SR) -> float | None:
    """Median pitch over the frames inside a word (None if fewer than 30% are voiced)."""
    frame, hop = 1024, 256
    a, b = int(w["start"] * sr), int(w["end"] * sr)
    pitches, total = [], 0
    for c in range(a, max(a + 1, b - hop // 2), hop):
        s = c - frame // 2
        seg = np.zeros(frame, dtype=np.float32)
        lo, hi = max(0, s), min(len(y), s + frame)
        if hi > lo:
            seg[lo - s:hi - s] = y[lo:hi]
        total += 1
        p = yin_pitch(seg, sr)
        if p is not None:
            pitches.append(p)
    if total == 0 or len(pitches) < max(1, 0.3 * total):
        return None
    return float(np.median(pitches))


def _pct(vals, q):
    return float(np.percentile(vals, q)) if len(vals) else None


def voice(y: np.ndarray, words: list[dict], anatomy: dict | None = None, sr: int = SR) -> dict:
    duration = len(y) / sr if len(y) else 0.0
    per = []
    for w in words:
        seg = y[int(w["start"] * sr):int(w["end"] * sr)]
        per.append({"w": w["w"], "t": w["start"], "db": _db(_rms(seg)), "hz": word_pitch(y, w, sr)})
    dbs = [p["db"] for p in per]
    hzs = [p["hz"] for p in per if p["hz"]]
    emph = []
    for i, p in enumerate(per):
        near = [per[j] for j in range(max(0, i - 3), min(len(per), i + 4)) if j != i]
        if not near:
            continue
        louder = p["db"] - float(np.median([q["db"] for q in near])) >= 4.0
        nh = [q["hz"] for q in near if q["hz"]]
        higher = bool(p["hz"] and nh and 12 * np.log2(p["hz"] / float(np.median(nh))) >= 3.0)
        if louder or higher:
            emph.append({"t": _round(p["t"]), "word": p["w"]})
    span = (words[-1]["end"] - words[0]["start"]) if words else 0.0
    speed = []
    if words and span > 0:
        third = span / 3
        for k in range(3):
            lo = words[0]["start"] + k * third
            n = sum(1 for w in words if lo <= w["start"] < lo + third + (1e-9 if k == 2 else 0))
            speed.append(_round(n / third, 2))
    gaps = [(b["start"] - a["end"]) for a, b in zip(words, words[1:])]
    out = {"words": len(words),
           "loudness_range_db": _round(_pct(dbs, 90) - _pct(dbs, 10), 1) if dbs else None,
           "loudness_median_db": _round(float(np.median(dbs)), 1) if dbs else None,
           "pitch_median_hz": _round(float(np.median(hzs)), 1) if hzs else None,
           "pitch_range_st": _round(12 * np.log2(_pct(hzs, 90) / _pct(hzs, 10)), 1) if len(hzs) >= 2 else None,
           "voiced_words": len(hzs),
           "emphasis_per_10s": _round(10 * len(emph) / duration) if duration else 0.0,
           "emphasised": emph[:20],
           "speed_by_third": speed or None,
           "pauses": sum(1 for g in gaps if g > 0.4),
           "pause_before_payoff_s": None,
           "per_word": [{"t": _round(p["t"]), "w": p["w"], "db": _round(p["db"], 1), "hz": _round(p["hz"], 1)}
                        for p in per]}
    pt = (((anatomy or {}).get("read") or {}).get("payoff") or {}).get("t")
    if pt is not None and words:
        pt = float(pt)
        j = next((i for i, w in enumerate(words) if w["start"] >= pt - 0.25), None)
        if j is not None and j > 0:
            out["pause_before_payoff_s"] = _round(max(0.0, words[j]["start"] - words[j - 1]["end"]))
    return out


# ------------------------------------------------------------------ movement

def _window(h: int, w: int) -> np.ndarray:
    return np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)


def phase_shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    """(dx, dy, peak) such that b's content sits dx, dy pixels right/down of a's, by phase correlation with a
    parabolic sub-pixel peak. peak (0-1) says how sure it is."""
    win = _window(*a.shape)
    wa, wb = (a - a.mean()) * win, (b - b.mean()) * win
    fa = np.fft.rfft2(wa - wa.mean())      # the window leaves a flat part behind that would vote for "no motion"
    fb = np.fft.rfft2(wb - wb.mean())
    cross = fb * np.conj(fa)
    cross /= np.maximum(np.abs(cross), 1e-9)
    r = np.fft.irfft2(cross, s=a.shape)
    h, w = r.shape
    iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)

    def sub(m1, c, p1):
        den = m1 - 2 * c + p1
        return 0.5 * (m1 - p1) / den if abs(den) > 1e-9 else 0.0
    dx = ix + sub(r[iy, (ix - 1) % w], r[iy, ix], r[iy, (ix + 1) % w])
    dy = iy + sub(r[(iy - 1) % h, ix], r[iy, ix], r[(iy + 1) % h, ix])
    if dx > w / 2:
        dx -= w
    if dy > h / 2:
        dy -= h
    return float(dx), float(dy), float(r[iy, ix])


def global_motion(a: np.ndarray, b: np.ndarray, grid: int = 3) -> dict:
    """Scale change (fraction) and translation (fraction of width) between two grey frames: a 3x3 grid of blocks,
    one phase correlation each, then a least-squares fit of d = scale * (block centre - image centre) + translation."""
    h, w = a.shape
    bh, bw = h // grid, w // grid
    rows, dxs, dys, wts = [], [], [], []
    for gy in range(grid):
        for gx in range(grid):
            y0, x0 = gy * bh, gx * bw
            dx, dy, peak = phase_shift(a[y0:y0 + bh, x0:x0 + bw], b[y0:y0 + bh, x0:x0 + bw])
            cx = x0 + bw / 2 - w / 2
            cy = y0 + bh / 2 - h / 2
            rows.append((cx, cy))
            dxs.append(dx)
            dys.append(dy)
            wts.append(max(peak, 1e-3) ** 2)
    # unknowns: s, tx, ty. x equations: dx = s*cx + tx ; y equations: dy = s*cy + ty
    A, rhs, wt = [], [], []
    for (cx, cy), dx, dy, wi in zip(rows, dxs, dys, wts):
        A.append([cx, 1.0, 0.0])
        rhs.append(dx)
        wt.append(wi)
        A.append([cy, 0.0, 1.0])
        rhs.append(dy)
        wt.append(wi)
    A, rhs, wt = np.array(A), np.array(rhs), np.sqrt(np.array(wt))
    keep = np.ones(len(rhs), dtype=bool)
    for _ in range(3):      # fit, drop the blocks that disagree (a flat block votes for "no motion"), fit again
        sol, *_ = np.linalg.lstsq(A[keep] * wt[keep, None], rhs[keep] * wt[keep], rcond=None)
        res = np.abs(A @ sol - rhs)
        new = res <= max(0.5, 2.0 * float(np.median(res[keep])))
        if new.sum() < 6 or (new == keep).all():
            break
        keep = new
    s, tx, ty = (float(v) for v in sol)
    return {"scale": s, "tx": tx / w, "ty": ty / w}


CUT_MIN_DIFF = 10.0        # a cut is a spike in frame difference: at least this much ...
CUT_SPIKE = 6.0            # ... and this many times the usual difference around it (fast animation is not a cut)
MIN_RUN = 2                # a zoom or pan must last this many steps (a third of a second) ...
MIN_ZOOM_TOTAL = 0.015     # ... and zoom by at least this much overall
MIN_PAN_TOTAL = 0.03       # ... and pan by at least this much of the width overall


def label_step(a: np.ndarray, b: np.ndarray) -> dict:
    """One step between two frames: a raw label from the motion alone (cuts are decided later, across steps)."""
    diff = float(np.abs(a - b).mean())
    m = global_motion(a, b)
    if diff >= CUT_DIFF:
        label = "cut"
    elif diff < STILL_DIFF:
        label = "still"
    elif m["scale"] >= ZOOM_STEP:
        label = "zoom_in"
    elif m["scale"] <= -ZOOM_STEP:
        label = "zoom_out"
    elif float(np.hypot(m["tx"], m["ty"])) >= PAN_STEP:
        label = "pan"
    else:
        label = "moving"
    return {"label": label, "diff": diff, **m}


PRIORITY = ["cut", "zoom_in", "zoom_out", "pan", "moving", "still"]
CAMERA = ("zoom_in", "zoom_out", "pan")


def find_cuts(diffs: list[float]) -> list[int]:
    """Step numbers where the picture jumps: a spike in frame difference (>= CUT_MIN_DIFF and CUT_SPIKE times the
    median difference of the 12 steps around it, or the absolute CUT_DIFF) that is the largest of its neighbours.
    A cut that spreads over two or three steps is one cut."""
    d = np.array(diffs, dtype=float)
    cuts = []
    for i in range(len(d)):
        near = np.concatenate([d[max(0, i - 6):i], d[i + 1:i + 7]])
        base = float(np.median(near)) if len(near) else 0.0
        if d[i] >= CUT_DIFF or (d[i] >= CUT_MIN_DIFF and d[i] >= CUT_SPIKE * max(base, 0.5)):
            if d[i] >= d[max(0, i - 2):i + 3].max():
                cuts.append(i)
    cuts = [i for i in cuts if i < len(d) - 2 or len(d) < 8]      # the last steps are the video fading out
    merged: list[int] = []
    for i in cuts:
        if merged and i - merged[-1] <= 2:
            if d[i] > d[merged[-1]]:
                merged[-1] = i
        else:
            merged.append(i)
    return merged


def _smooth(cats: list[str]) -> list[str]:
    """Majority of three: a single step that disagrees with both neighbours takes their label, so a zoom that
    flickers to 'moving' for one step is still one zoom. (Cut steps are never changed.)"""
    out = list(cats)
    for i in range(1, len(cats) - 1):
        if cats[i] == "cut":
            continue
        a, b, c = cats[i - 1], cats[i], cats[i + 1]
        if a == c and a != b and a != "cut":
            out[i] = a
    return out


def _camera_runs(cats: list[str], steps: list[dict]) -> list[tuple[str, int, int]]:
    """(kind, first step, last step) of every real camera move: a run of the same label, at least MIN_RUN steps,
    with enough total movement. A step that flickers to a neighbouring state does not split a run."""
    runs, i = [], 0
    while i < len(cats):
        k = cats[i]
        if k not in CAMERA:
            i += 1
            continue
        j = i
        while j + 1 < len(cats) and cats[j + 1] == k:
            j += 1
        if j - i + 1 >= MIN_RUN:
            if k == "pan":
                total = float(np.hypot(sum(steps[x]["tx"] for x in range(i, j + 1)),
                                       sum(steps[x]["ty"] for x in range(i, j + 1))))
                ok = total >= MIN_PAN_TOTAL
            else:
                ok = abs(sum(steps[x]["scale"] for x in range(i, j + 1))) >= MIN_ZOOM_TOTAL
            if ok:
                runs.append((k, i, j))
        i = j + 1
    return runs


def movement(frames: list[np.ndarray], fps: int = FPS) -> dict:
    steps = [label_step(a, b) for a, b in zip(frames, frames[1:])]
    cuts = find_cuts([s["diff"] for s in steps])
    cut_zone = {x for c in cuts for x in (c - 1, c, c + 1)}      # the steps around a cut say nothing about the camera
    cats = []
    for i, s in enumerate(steps):
        if i in cuts:
            cats.append("cut")
        elif i in cut_zone:
            cats.append("moving")
        else:
            cats.append("moving" if s["label"] == "cut" else s["label"])
    cats = _smooth(_smooth(cats))
    runs = _camera_runs(cats, steps)
    in_run = np.zeros(len(cats), dtype=bool)
    for _, i, j in runs:
        in_run[i:j + 1] = True
    labels = [("cut" if c == "cut" else c if (c not in CAMERA or in_run[i]) else "moving") for i, c in enumerate(cats)]
    seconds = []
    for k in range(0, len(labels), fps):
        chunk = labels[k:k + fps]
        if "cut" in chunk:
            seconds.append("cut")
            continue
        c = Counter(chunk)
        seconds.append(max(c, key=lambda l: (c[l], -PRIORITY.index(l))))
    dur = len(steps) / fps if steps else 0.0
    n_sec = len(seconds)
    zooms = sum(1 for r in runs if r[0] != "pan")
    pans = sum(1 for r in runs if r[0] == "pan")
    return {"fps": fps, "seconds": n_sec, "labels": seconds,
            "cuts_per_10s": _round(10 * len(cuts) / dur) if dur else 0.0,
            "zooms_per_10s": _round(10 * zooms / dur) if dur else 0.0,
            "pans_per_10s": _round(10 * pans / dur) if dur else 0.0,
            "camera_move_share": _round(sum(1 for l in seconds if l in CAMERA) / n_sec, 3) if n_sec else 0.0,
            "still_share": _round(sum(1 for l in seconds if l == "still") / n_sec, 3) if n_sec else 0.0,
            "mean_motion": _round(float(np.mean([s["diff"] for s in steps])), 2) if steps else 0.0}


# ------------------------------------------------------------------ the whole reel

def measure(audio_wav: Path, video_file: Path, transcript: dict, anatomy: dict | None = None) -> dict:
    """Sound, voice and movement of one reel. Writes nothing. Sound names need models/yamnet.tflite."""
    y = load_audio(Path(audio_wav))
    words = _words(transcript)
    return {"sound": sound(y, words, anatomy, load_yamnet()),
            "voice": voice(y, words, anatomy),
            "movement": movement(load_frames(Path(video_file)))}


def sources(reel: str, runs: Path | None = None) -> tuple[Path, Path] | None:
    """(audio, video): the kept media first, else the breakdown's audio and the downloaded video, else None."""
    run = Path(runs or RUNS) / reel
    a, v = run / "media" / "audio.wav", run / "media" / "small.mp4"
    if a.exists() and v.exists():
        return a, v
    try:
        info = _load(run / "vault" / "reel.json")
    except (OSError, ValueError):
        return None
    a = Path(info.get("breakdown") or "") / "audio.wav"
    v = Path(info.get("video") or "")
    return (a, v) if a.is_file() and v.is_file() else None


def transcript_of(run: Path) -> dict:
    """The reel's words: the breakdown's transcript.json, else (the breakdown folder is gone) the words kept in
    vault/pieces.json."""
    try:
        import anatomy as anat
        return anat.transcript(run)
    except Exception:  # noqa: BLE001  (no breakdown any more: use the pieces the game kept)
        try:
            pieces = _load(Path(run) / "vault" / "pieces.json").get("pieces") or []
        except (OSError, ValueError):
            pieces = []
        words = [w for pc in pieces for w in pc.get("words") or []]
        if not words:
            raise RuntimeError(f"{Path(run).name}: no transcript (neither the breakdown's nor vault/pieces.json)")
        return {"words": words}


def write(reel: str, runs: Path | None = None, log=print) -> dict:
    runs = Path(runs or RUNS)
    run = runs / reel
    src = sources(reel, runs)
    if not src:
        raise RuntimeError(f"{reel}: no audio and video to measure (neither runs/{reel}/media/ nor the breakdown)")
    tr = transcript_of(run)
    an = _load(run / "anatomy.json") if (run / "anatomy.json").exists() else None
    res = {"version": VERSION, "made": _now(), **measure(src[0], src[1], tr, an)}
    (run / "media.json").write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"{reel}: media measured")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="a reel id (reel-004) or 'all'")
    ap.add_argument("--force", action="store_true", help="with 'all': measure again reels that have a media.json")
    a = ap.parse_args()
    if a.what == "all":
        reels = [p.name for p in sorted(RUNS.glob("*")) if p.is_dir() and sources(p.name) and
                 (a.force or not (p / "media.json").exists())]   # only reels whose audio and video are still there
        for r in reels:
            try:
                write(r)
            except Exception as exc:  # noqa: BLE001
                print(f"{r}: skipped ({type(exc).__name__}: {str(exc)[:200]})")
        print(f"{len(reels)} reel(s) measured")
    else:
        res = write(a.what)
        brief = {k: {kk: vv for kk, vv in v.items() if kk not in ("per_word", "sfx", "labels")}
                 for k, v in res.items() if isinstance(v, dict)}
        print(json.dumps(brief, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
