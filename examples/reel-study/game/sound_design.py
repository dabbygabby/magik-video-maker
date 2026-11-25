"""How a reel's sound is DESIGNED: the bed under the voice, the hits, the risers and drops, and how it ends. Local, no paid AI.

    python sound_design.py reel-018             # measure one reel from its kept media (runs/<reel>/media/) or its breakdown
    python sound_design.py all [--force]        # every reel whose audio and video are available and has no sound_design.json

Saved as runs/<reel>/sound_design.json. media.py already says WHAT is in the sound (music or not, effect names, hits per
10 s); this module says how it is MIXED and WHERE it lands, so a new reel can be built the same way:

* loudness in LU (ITU-R BS.1770 K-weighting, done in numpy on 20 ms frames), the voice's level, the bed's level in the
  pauses and under the voice, and how far the bed ducks (read from 40-110 Hz, where a voice has almost no energy);
* the bed's kind (music / ambience / none), tempo, mood and genre (YAMNet, when its model is there), brightness, how its
  loudness moves across the reel (arc);
* every hit: its kind, how loud and how much it stands out, how long it rings, and what it lands on (a cut, a line start,
  a pause, a turn, the payoff ...); risers (a rising whoosh into a moment), dropouts (the bed going away before a hit),
  silences;
* the ending: a sting, a cut to silence, a fade, a music tail or the voice running to the end.

Without YAMNet every name and mood is null; all timing and loudness still measure. Speech comes from the words, else from
voice activity detection (faster-whisper's Silero VAD), else there is none. Nothing here imports ReelGen.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import media  # noqa: E402

VERSION = 1
SR = media.SR
FRAME = 320                # 20 ms analysis frames at 16 kHz
HOP_F = 160                # 10 ms steps
STEP_S = HOP_F / SR        # seconds per frame step
FLOOR_DB = -120.0          # digital silence reads this (power floor 1e-12)
BAND_FLOOR_DB = -90.0      # a band's dB never reads lower than this (silence next to sound must not be a huge jump)
LUFS_OFFSET = -0.691       # BS.1770 constant: a full-scale 1 kHz sine reads about -3 LUFS; only differences matter
SILENT_LUFS = -60.0        # a pause quieter than this is digital silence, not a bed
BED_MIN_LU = -45.0         # a bed more than this far under the voice is not there
AUDIBLE_LUFS = -50.0       # the clip is "audible" while its 100 ms level is above this
PHRASE_GAP = 0.35          # a gap this long between two words starts a new line
PAUSE_MIN = 0.30           # a pause is a gap between speech at least this long
PAUSE_TRIM_AFTER = 0.08    # ... trimmed this much after the voice ends (breath, reverb)
PAUSE_TRIM_BEFORE = 0.05   # ... and this much before the next word
LONG_PAUSE = 0.4           # duck_confidence counts pauses this long
SUB_BAND = (40.0, 110.0)   # a voice has almost nothing here: the bed's weight and its ducking show here
SUB_PRESENT_DB = -60.0     # sub-band power (dB, full scale = 0) that counts as real bass whatever the quiet frames are
HIGH_BAND = (4000.0, 8000.0)
VOICE_BAND = (300.0, 3000.0)
CONTOUR_PERCENTILE = 25   # the bed's level in a tenth: this percentile of its frames (dropouts and silences left out)
EVENT_AUDIBLE_LU = -40.0   # a hit whose peak is this far under the voice is not audible
RISER_LEAD = 0.4           # a riser must end this close to a hit, a cut or a line start
RISER_OUT_SPEECH = 0.5     # and at least this much of it must be outside speech
ONSET_DEADBAND_DB = 1.5    # a step up smaller than this is a steady tone wobbling, not an onset
BEAT_MIN = 3.35            # peakiness of the tempo's autocorrelation peak: music reels read 3.45-6.9, music-free 2.2-3.2
TEMPO_CENTRE = 110.0       # log-normal prior for the tempo (sigma one octave)
TEMPO_MIN_S = 4.0
MUSIC_PAUSE_SHARE = 0.3    # music in this share of the pause (or voiced) hops: the bed is music
MOODS = ("Happy music", "Sad music", "Tender music", "Exciting music", "Angry music", "Scary music")
GENRE_SKIP = ("Music", "Musical instrument", "Background music") + MOODS
WHOOSH = {"Whoosh, swoosh, swish", "Whip", "Zing"}
IMPACT = {"Thump, thud", "Thunk", "Bang", "Slap, smack", "Whack, thwack", "Smash, crash", "Explosion", "Boom", "Crack",
          "Slam", "Breaking", "Gunshot, gunfire", "Rumble"}
POP = {"Burst, pop", "Boing", "Clicking", "Squeal"}
DING = {"Beep, bleep", "Ping", "Ding", "Clang", "Chink, clink", "Doorbell", "Ding-dong", "Bell", "Chime"}
GLITCH = {"Effects unit", "Static", "White noise", "Noise"}
CUT_NEAR = 0.25            # a hit this close to a picture cut lands on it
RISER_MIN, RISER_MAX = 0.6, 4.0
RISER_SLOPE = 4.0          # dB per second
RISER_RISE = 6.0           # total dB
RISER_R2 = 0.7
RISER_VOICE_R = 0.6        # a band that follows the voice band is the voice
RISER_STEP_SHARE = 0.7     # a rise whose biggest 0.3 s jump is more than this share of the whole is a step, not a riser
DROPOUT_DB = 15.0
DROPOUT_MIN = 0.2
SILENCE_DBFS = -45.0
SILENCE_MIN = 0.3
STING_OUT_DB = 6.0
HARD_CUT_DB = 20.0
FADE_SLOPE = -6.0
FADE_DROP = 10.0
FADE_MIN = 1.0
MUSIC_TAIL_S = 1.0
MUSIC_TAIL_LU = 25.0
BEAT_TAGS = ("hook", "turn", "payoff", "cta")


def _round(x, n=2):
    return media._round(x, n)


# ------------------------------------------------------------------ loudness

SHELF_B = (1.53512485958697, -2.69169618940638, 1.19839281085285)    # BS.1770 K-weighting stage 1 (48 kHz)
SHELF_A = (1.0, -1.69065929318241, 0.73248077421585)
HP_B = (1.0, -2.0, 1.0)                                                # stage 2: the "RLB" high pass
HP_A = (1.0, -1.99004745483398, 0.99007225036621)


def frames_power(y: np.ndarray, sr: int = SR, frame: int = FRAME, hop: int = HOP_F) -> np.ndarray:
    """(frames, bins) power per rFFT bin of Hann-windowed frames (20 ms frames, 10 ms steps). The power is normalised so
    the bins of a frame sum to its mean square. Frame k covers samples [k*hop, k*hop+frame)."""
    y = np.asarray(y, dtype=np.float64)
    if len(y) < frame:
        y = np.pad(y, (0, frame - len(y)))
    n = (len(y) - frame) // hop + 1
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    win = np.hanning(frame)
    spec = np.fft.rfft(y[idx] * win, axis=1)
    p = (spec.real ** 2 + spec.imag ** 2) / (frame * float(np.sum(win ** 2)))
    p[:, 1:-1] *= 2.0
    return p


def _bin_freqs(frame: int = FRAME, sr: int = SR) -> np.ndarray:
    return np.fft.rfftfreq(frame, 1.0 / sr)


def k_weights(freqs: np.ndarray) -> np.ndarray:
    """|H|^2 of the two K-weighting biquads at each frequency (they are specified at 48 kHz; the frequency response is
    evaluated at the real frequency of each bin)."""
    zi = np.exp(-1j * 2 * np.pi * np.asarray(freqs, dtype=np.float64) / 48000.0)

    def h(b, a):
        return (b[0] + b[1] * zi + b[2] * zi ** 2) / (a[0] + a[1] * zi + a[2] * zi ** 2)

    return np.abs(h(SHELF_B, SHELF_A) * h(HP_B, HP_A)) ** 2


def _lufs(power: float) -> float:
    return LUFS_OFFSET + 10.0 * np.log10(max(float(power), 1e-12))


def _kdb(kpow: np.ndarray) -> np.ndarray:
    return LUFS_OFFSET + 10.0 * np.log10(np.maximum(kpow, 1e-12))


def band_db(spec: np.ndarray, lo: float, hi: float, sr: int = SR, frame: int = FRAME) -> np.ndarray:
    """Per-frame dB of the power between lo and hi Hz."""
    f = _bin_freqs(frame, sr)
    m = (f >= lo) & (f <= hi)
    return 10.0 * np.log10(np.maximum(spec[:, m].sum(axis=1), 1e-12))


def _frame_times(n: int) -> np.ndarray:
    """Time of the middle of each frame."""
    return (np.arange(n) * HOP_F + FRAME / 2) / SR


def _in(intervals, t: np.ndarray) -> np.ndarray:
    m = np.zeros(len(t), dtype=bool)
    for a, b in intervals:
        m |= (t >= a) & (t < b)
    return m


def loudness(y: np.ndarray, sr: int = SR, spans: list[tuple[float, float]] | None = None) -> float | None:
    """K-weighted loudness (LUFS-like) of a signal, or of the frames whose middle is inside spans (None: no frames)."""
    p = frames_power(y, sr)
    kp = (p * k_weights(_bin_freqs(FRAME, sr))[None, :]).sum(axis=1)
    if spans is not None:
        kp = kp[_in(spans, _frame_times(len(kp)))]
    return _lufs(kp.mean()) if len(kp) else None


def _trail_mean(x: np.ndarray, n: int) -> np.ndarray:
    """Mean of x[k:k+n] for each k (the end repeats its last value). Same length as x."""
    x = np.asarray(x, dtype=np.float64)
    if n <= 1 or len(x) == 0:
        return x.copy()
    xp = np.concatenate([x, np.full(n - 1, x[-1])])
    cs = np.concatenate([[0.0], np.cumsum(xp)])
    return (cs[n:] - cs[:-n]) / n


def _centred_mean(x: np.ndarray, n: int) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if n <= 1 or len(x) == 0:
        return x.copy()
    xp = np.pad(x, (n // 2, n - 1 - n // 2), mode="edge")
    cs = np.concatenate([[0.0], np.cumsum(xp)])
    return (cs[n:] - cs[:-n]) / n


def _ix(t: float, n: int) -> int:
    return int(min(max(round(t / STEP_S), 0), n - 1))


def _med(vals):
    vals = [v for v in vals if v is not None]
    return float(np.median(vals)) if vals else None


# ------------------------------------------------------------------ speech

def speech_from_vad(y: np.ndarray, sr: int = SR) -> list[tuple[float, float]] | None:
    """Speech intervals found by faster-whisper's Silero VAD (>= 0.2 s of speech, gaps >= 0.25 s kept apart); None when
    faster-whisper is not there or the VAD fails."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        opts = VadOptions(min_speech_duration_ms=200, min_silence_duration_ms=250, speech_pad_ms=30)
        chunks = get_speech_timestamps(np.asarray(y, dtype=np.float32), opts, sampling_rate=sr)
        return [(c["start"] / sr, c["end"] / sr) for c in chunks]
    except Exception:  # noqa: BLE001  (no faster-whisper, no model: the caller goes without speech)
        return None


def union_intervals(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted((float(a), float(b)) for a, b in spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def phrases_of(words: list[dict] | None, speech: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Lines: words grouped where the gap to the next word is under PHRASE_GAP; without words each speech interval."""
    if not words:
        return [(float(a), float(b)) for a, b in speech]
    ws = sorted(words, key=lambda w: w["start"])
    out = [[ws[0]["start"], ws[0]["end"]]]
    for w in ws[1:]:
        if w["start"] - out[-1][1] >= PHRASE_GAP:
            out.append([w["start"], w["end"]])
        else:
            out[-1][1] = max(out[-1][1], w["end"])
    return [(float(a), float(b)) for a, b in out]


def pause_spans(speech: list[tuple[float, float]], duration: float) -> tuple[list[tuple[float, float]], int]:
    """(pause spans, how many inner pauses are at least LONG_PAUSE). Inner gaps between speech of at least PAUSE_MIN,
    trimmed; with none, the stretch before the first speech and after the last; with no speech at all the whole clip."""
    if not speech:
        return [(0.0, duration)], 0
    inner, long_n = [], 0
    for (_, e1), (s2, _) in zip(speech, speech[1:]):
        if s2 - e1 >= PAUSE_MIN:
            a, b = e1 + PAUSE_TRIM_AFTER, s2 - PAUSE_TRIM_BEFORE
            if b > a:
                inner.append((a, b))
            if s2 - e1 >= LONG_PAUSE:
                long_n += 1
    if inner:
        return inner, long_n
    edges = []
    if speech[0][0] - PAUSE_TRIM_BEFORE > 0.1:
        edges.append((0.0, speech[0][0] - PAUSE_TRIM_BEFORE))
    if duration - (speech[-1][1] + PAUSE_TRIM_AFTER) > 0.1:
        edges.append((speech[-1][1] + PAUSE_TRIM_AFTER, duration))
    return edges, 0


# ------------------------------------------------------------------ tempo

def tempo(y: np.ndarray, sr: int = SR, speech: list[tuple[float, float]] | None = None) -> tuple[float | None, float, bool]:
    """(bpm, beat_confidence, steady). An onset curve from the sub band (40-110 Hz, where kicks live and a voice does
    not): 40 ms frames smoothed another 40 ms, rising steps over 1.5 dB only, z-scored. Autocorrelation for 60-180 BPM,
    the tempo picked with a prior around 110. The confidence is PEAKINESS: the autocorrelation at the tempo's lag over
    the median of the autocorrelation across all 60-180 BPM lags, in units of that spread (MAD): a clear pulse stands
    far above the other lags, wandering noise does not. Calibrated on 5 music and 7 music-free narrated reels
    (BEAT_MIN sits between the groups). The whole clip is used: leaving out the voiced frames made music-free reels
    with hum look more beat-like, not less (so `speech` is not used)."""
    if len(y) / sr < TEMPO_MIN_S:
        return None, 0.0, False
    spec = frames_power(y, sr, frame=2 * FRAME)
    f = _bin_freqs(2 * FRAME, sr)
    m = (f >= SUB_BAND[0]) & (f <= SUB_BAND[1])
    db = np.maximum(10.0 * np.log10(np.maximum(_trail_mean(spec[:, m].sum(axis=1), 4), 1e-12)), BAND_FLOOR_DB)
    d = np.maximum(db[1:] - db[:-1] - ONSET_DEADBAND_DB, 0.0)
    e = (d - d.mean()) / max(float(d.std()), 0.25)
    e = e - e.mean()
    size = 1 << (2 * len(e) - 1).bit_length()
    fe = np.fft.rfft(e, size)
    ac = np.fft.irfft(fe * np.conj(fe), size)[:len(e)]
    if ac[0] <= 1e-9:
        return None, 0.0, False
    ac = ac / ac[0]
    per_min = 60.0 / STEP_S
    lo_lag, hi_lag = int(np.ceil(per_min / 180.0)), min(int(per_min / 60.0), len(ac) - 2)
    if hi_lag <= lo_lag:
        return None, 0.0, False
    lags = np.arange(lo_lag, hi_lag + 1)
    seg = ac[lags]
    bpm = per_min / lags
    k = int(np.argmax(seg * np.exp(-0.5 * np.log2(bpm / TEMPO_CENTRE) ** 2)))
    lag = float(lags[k])
    if 0 < k < len(lags) - 1:        # parabola through the neighbours
        a, b, c = ac[lags[k] - 1], ac[lags[k]], ac[lags[k] + 1]
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            lag += max(-1.0, min(1.0, 0.5 * (a - c) / den))
    med = float(np.median(seg))
    mad = max(float(np.median(np.abs(seg - med))) * 1.4826, 1e-9)
    conf = max(0.0, float(seg[k] - med) / mad)
    return round(per_min / lag, 1), round(conf, 2), conf >= BEAT_MIN


# ------------------------------------------------------------------ arc

def _mean(vals):
    v = [x for x in vals if x is not None]
    return float(np.mean(v)) if v else None


def arc_of(series: list[float | None]) -> str | None:
    """builds / falls / peaks_mid / dips_mid / flat from ten tenths (None where silent)."""
    first, mid, last = _mean(series[0:3]), _mean(series[3:7]), _mean(series[7:10])
    if first is None or last is None:
        return None
    if last - first >= 2:
        return "builds"
    if last - first <= -2:
        return "falls"
    if mid is not None and mid - max(first, last) >= 2:
        return "peaks_mid"
    if mid is not None and min(first, last) - mid >= 2:
        return "dips_mid"
    return "flat"


# ------------------------------------------------------------------ risers, dropouts, silences

def _risers_in(band: np.ndarray, voice: np.ndarray, speech: list[tuple[float, float]]) -> list[dict]:
    """Rises in one band's dB curve (250 ms smoothed, looked at every 50 ms), each ending at a local peak."""
    step = 5
    s = _centred_mean(np.maximum(band, BAND_FLOOR_DB), 25)[::step]
    v = _centred_mean(np.maximum(voice, BAND_FLOOR_DB), 25)[::step]
    dt = step * STEP_S
    n = len(s)
    nmin, nmax = int(round(RISER_MIN / dt)), int(round(RISER_MAX / dt))
    jump = int(round(0.3 / dt))
    out = []
    for e in range(nmin, n):
        if s[e] < s[max(0, e - 6):min(n, e + 7)].max() - 1e-9 or s[e] <= s[e - 1]:
            continue
        best = None
        for length in range(nmin, min(nmax, e) + 1):
            b = e - length
            seg = s[b:e + 1]
            x = np.arange(len(seg)) * dt
            slope, icpt = np.polyfit(x, seg, 1)
            ss_tot = float(((seg - seg.mean()) ** 2).sum())
            r2 = 1.0 - float(((seg - (slope * x + icpt)) ** 2).sum()) / ss_tot if ss_tot > 1e-9 else 0.0
            rise = float(slope * x[-1])
            if slope < RISER_SLOPE or rise < RISER_RISE or r2 < RISER_R2:
                continue
            total = float(seg[-1] - seg[0])
            biggest = float((seg[jump:] - seg[:-jump]).max()) if len(seg) > jump else total
            if total <= 0 or biggest > RISER_STEP_SHARE * total:
                continue
            t0, t1 = b * dt + 0.01, e * dt + 0.01
            if _span_share(speech, t0, t1) >= 0.3:      # the voice rises and falls too: skip a band that follows it
                vv = v[b:e + 1]
                if seg.std() > 1e-9 and vv.std() > 1e-9 and float(np.corrcoef(seg, vv)[0, 1]) > RISER_VOICE_R:
                    continue
            if best is None or rise > best["rise_db"]:
                best = {"t0": t0, "t1": t1, "rise_db": rise}
        if best:
            out.append(best)
    return out


def _span_share(intervals, a: float, b: float) -> float:
    return media._overlap(intervals, a, b) / (b - a) if b > a else 0.0


def merge_risers(spans: list[dict]) -> list[dict]:
    """Overlapping spans are one riser: the larger rise is kept."""
    out: list[dict] = []
    for s in sorted(spans, key=lambda s: s["t0"]):
        if out and s["t0"] < out[-1]["t1"]:
            if s["rise_db"] > out[-1]["rise_db"]:
                out[-1] = s
        else:
            out.append(s)
    return out


def find_dropouts(level: np.ndarray, duration: float, free: np.ndarray, ref: float | None) -> list[dict]:
    """The bed dropping out: voice-free spans >= DROPOUT_MIN s where the 100 ms level is DROPOUT_DB under ref, the
    median level of the reel's voice-free pause frames (the bed's own level). `free` is True for frames that lie in
    a pause; a window counts only when all of it is voice-free. No ref (no bed) means no dropouts."""
    if ref is None or ref < SILENT_LUFS:
        return []
    n = len(level)
    ok = (_trail_mean(free.astype(float), 10) > 0.999) & (level <= ref - DROPOUT_DB)
    out, i = [], 0
    while i < n:
        if ok[i]:
            j = i
            while j + 1 < n and ok[j + 1]:
                j += 1
            t0, t1 = i * STEP_S, min(duration, j * STEP_S + 0.1)
            if t1 - t0 >= DROPOUT_MIN and t0 >= 1.0 and t1 <= duration - 0.3:
                out.append({"t0": t0, "t1": t1, "depth_db": ref - float(level[i:j + 1].min())})
            i = j + 1
        else:
            i += 1
    return out


def find_silences(y: np.ndarray, sr: int = SR) -> list[dict]:
    """Spans >= SILENCE_MIN s where 50 ms RMS is under -45 dBFS."""
    fr = int(0.05 * sr)
    n = len(y) // fr
    if n == 0:
        return []
    rms = np.sqrt(np.mean(np.square(y[:n * fr].reshape(n, fr).astype(np.float64)), axis=1))
    quiet = 20.0 * np.log10(np.maximum(rms, 1e-9)) < SILENCE_DBFS
    out, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j + 1 < n and quiet[j + 1]:
                j += 1
            if (j - i + 1) * 0.05 >= SILENCE_MIN - 1e-9:
                out.append({"t0": _round(i * 0.05), "t1": _round((j + 1) * 0.05)})
            i = j + 1
        else:
            i += 1
    return out


def kind_of(label: str | None) -> str:
    if label in WHOOSH:
        return "whoosh"
    if label in IMPACT:
        return "impact"
    if label in POP:
        return "pop"
    if label in DING:
        return "ding"
    if label in GLITCH:
        return "glitch"
    return "other"


# ------------------------------------------------------------------ the measure

def measure(y: np.ndarray, sr: int = SR, words: list[dict] | None = None, anatomy: dict | None = None,
            cuts: list[float] | None = None, yam=None, speech: list[tuple[float, float]] | None = None) -> dict:
    y = np.nan_to_num(np.asarray(y, dtype=np.float32))
    duration = len(y) / sr
    # ---- speech and lines
    if speech is not None:
        source = "given"
        speech = [(float(a), float(b)) for a, b in speech]
    elif words:
        source, speech = "words", media.speech_intervals(words)
        vad = speech_from_vad(y, sr) if len(y) else None
        if vad:                         # word times end early and miss words: a pause is a gap in both
            speech = union_intervals(speech + vad)
    else:
        v = speech_from_vad(y, sr) if len(y) else None
        source, speech = ("vad", v) if v else ("none", [])
    phrases = phrases_of(words, speech)
    read = (anatomy or {}).get("read") or {}
    hook = read.get("hook")
    turns = [float(t["t"]) for t in read.get("turns") or [] if "t" in t]
    payoff = (read.get("payoff") or {}).get("t")
    beats = [(float(b["t0"]), b.get("role")) for b in read.get("beats") or [] if "t0" in b]

    # ---- loudness per frame
    spec = frames_power(y, sr)
    nfr = len(spec)
    kw = k_weights(_bin_freqs(FRAME, sr))
    kpow = (spec * kw[None, :]).sum(axis=1)
    kdb = _kdb(kpow)
    tc = _frame_times(nfr)
    sp_mask = _in(speech, tc)
    lev100 = _kdb(_trail_mean(kpow, 10))
    lev50 = _kdb(_trail_mean(kpow, 5))
    sub_db = band_db(spec, *SUB_BAND, sr=sr)

    voice_lufs = None
    if sp_mask.any():
        d = kdb[sp_mask]
        keep = d >= np.percentile(d, 95) - 30.0
        voice_lufs = _lufs(kpow[sp_mask][keep].mean())

    pauses, long_n = pause_spans(speech, duration)
    pz_mask = _in(pauses, tc)
    pz_base = pz_mask.copy()
    bed_ref = float(np.median(lev100[pz_base])) if pz_base.sum() >= 3 else None
    drop_raw = find_dropouts(lev100, duration, pz_base, bed_ref)
    silences = find_silences(y, sr)
    # ---- events and what they land on
    ws = words or [{"w": "_", "start": a, "end": b} for a, b in speech]
    raw_events = media.sound(y, ws, anatomy, yam, sr)["sfx"]
    cut_list = [float(c) for c in cuts] if cuts is not None else []

    def tags(t: float) -> list[str]:
        tg = set()
        if any(abs(c - t) <= CUT_NEAR for c in cut_list):
            tg.add("cut")
        if any(t - 0.3 <= a <= t + 0.2 for a, _ in phrases):
            tg.add("line_start")
        if any(t - 0.3 <= b <= t + 0.3 for _, b in phrases):
            tg.add("line_end")
        if not any(a <= t < b for a, b in speech):
            tg.add("pause")
        if t < 1.0:
            tg.add("start")
        if t >= duration - 2.0:
            tg.add("end")
        if any(abs(x - t) <= 0.6 for x in turns):
            tg.add("turn")
        if payoff is not None and abs(float(payoff) - t) <= 0.6:
            tg.add("payoff")
        for t0, role in beats:
            if role and t - 0.6 <= t0 <= t + 0.3:
                tg.add(str(role))
        if hook and t < 3.0:
            tg.add("hook")
        return sorted(tg)

    events = []
    for e in raw_events:
        t = float(e["t"])
        i0, i1 = _ix(t - 0.3, nfr), _ix(t + 0.5, nfr)        # YAMNet times a hit only roughly
        peak = float(lev100[i0:i1 + 1].max())
        if voice_lufs is not None and peak - voice_lufs < EVENT_AUDIBLE_LU:
            continue
        before = lev100[_ix(t - 0.6, nfr):_ix(t - 0.1, nfr) + 1] if t - 0.1 > 0 else []
        stands = peak - float(np.median(before)) if len(before) else None
        ring_peak_i = i0 + int(np.argmax(lev50[i0:i1 + 1]))
        ring_peak = float(lev50[ring_peak_i])
        dur = min(3.0, duration - t)
        after = np.where(lev50[ring_peak_i:] <= ring_peak - 12.0)[0]
        if len(after):
            dur = min(3.0, max(0.0, (ring_peak_i + int(after[0])) * STEP_S - t))
        events.append({"t": _round(t, 3), "kind": kind_of(e.get("label")), "label": e.get("label"), "score": e.get("score"),
                       "level_lu": _round(peak - voice_lufs, 1) if voice_lufs is not None else None,
                       "stands_out_db": _round(stands, 1), "dur_s": _round(dur), "on": tags(t)})

    risers = []
    if nfr > 100:
        voice_env = band_db(spec, *VOICE_BAND, sr=sr)
        spans = _risers_in(band_db(spec, *HIGH_BAND, sr=sr), voice_env, speech) + \
            _risers_in(sub_db, voice_env, speech)
        for s in merge_risers(spans):
            into = set(tags(s["t1"]))
            if any(abs(e["t"] - s["t1"]) <= RISER_LEAD for e in events):
                into.add("hit")
            leads = "hit" in into or any(abs(c - s["t1"]) <= RISER_LEAD for c in cut_list) or \
                any(-0.1 <= a - s["t1"] <= RISER_LEAD for a, _ in phrases)
            if not leads or _span_share(speech, s["t0"], s["t1"]) > 1.0 - RISER_OUT_SPEECH:
                continue          # a speech onset or a music swell that leads into nothing
            if any(abs(a - s["t1"]) <= RISER_LEAD for a, _ in phrases):
                into.add("line_start")
            risers.append({"t0": _round(s["t0"]), "t1": _round(s["t1"]), "rise_db": _round(s["rise_db"], 1),
                           "into": sorted(into)})
    dropouts = []
    for d in drop_raw:
        before_tags = set(tags(d["t1"]))
        if any(d["t1"] - 0.15 <= e["t"] <= d["t1"] + 0.5 for e in events):
            before_tags.add("hit")
        dropouts.append({"t0": _round(d["t0"]), "t1": _round(d["t1"]), "depth_db": _round(d["depth_db"], 1),
                         "before": sorted(before_tags)})
    silence_share = sum(s["t1"] - s["t0"] for s in silences) / duration if duration else 0.0

    # ---- pauses and the bed
    # a hit, a riser or a dropout in a pause is not the bed: leave those frames out of every bed reading
    marks = [(e["t"] - 0.05, e["t"] + max(e["dur_s"] or 0.3, 0.3)) for e in events] + \
        [(r["t0"], r["t1"]) for r in risers] + [(d["t0"], d["t1"]) for d in dropouts]
    clean = pz_mask & ~_in(marks, tc)
    if clean.sum() >= 3:
        pz_mask = clean
    pause_abs = None
    if pz_mask.sum() >= 3:
        pl = _lufs(kpow[pz_mask].mean())
        pause_abs = pl if pl >= SILENT_LUFS else None
    in_pauses = None
    if pause_abs is not None and voice_lufs is not None:
        in_pauses = pause_abs - voice_lufs
    bed_present = pause_abs is not None and (in_pauses is None or in_pauses >= BED_MIN_LU)
    if not bed_present:
        in_pauses = None

    duck_db = conf = None
    if bed_present and in_pauses is not None and sp_mask.any():
        raw = float(np.median(sub_db[pz_mask]) - np.median(sub_db[sp_mask]))
        pz_sub = float(np.median(sub_db[pz_mask]))
        # real bass in the pauses: well above the clip's quietest frames, or plainly present in absolute terms (a bed that
        # runs all the way through never has quiet frames to compare with)
        loud_enough = pz_sub >= float(np.percentile(sub_db, 5)) + 12.0 or pz_sub >= SUB_PRESENT_DB
        conf = "high" if long_n >= 3 and loud_enough else "low"
        if raw < 0:
            duck_db, conf = 0.0, "low"
        else:
            duck_db = round(raw, 1)
    under_voice = None
    if in_pauses is not None:
        under_voice = in_pauses - (duck_db or 0.0) if duck_db is not None else in_pauses
    floor_under = (float(np.percentile(kdb[sp_mask], 10)) - voice_lufs) if voice_lufs is not None else None

    # ---- YAMNet: music share, mood, genre
    music_share = music_in_pauses = music_under_voice = None
    moods: list[dict] = []
    genres: list[str] = []
    if yam is not None and len(y):
        times, sc = media.yamnet_hops(y, yam)
        names = yam.names
        mscore = sc[:, media.MUSIC_FIRST:media.MUSIC_LAST + 1].max(axis=1)
        half = 0.5 * media.WINDOW / sr
        spk = np.array([media._overlap(speech, t, t + media.WINDOW / sr) >= half for t in times])
        pzh = np.array([media._overlap(pauses, t, t + media.WINDOW / sr) >= half for t in times]) if bed_present \
            else np.zeros(len(times), dtype=bool)
        music_share = float((mscore >= media.MUSIC_HOP_SCORE).mean())
        if spk.any():
            music_under_voice = float((mscore[spk] >= media.MUSIC_UNDER_VOICE_SCORE).mean())
        if pzh.any():
            music_in_pauses = float((mscore[pzh] >= media.MUSIC_HOP_SCORE).mean())
        music_hops = mscore >= media.MUSIC_UNDER_VOICE_SCORE
        use = music_hops & pzh
        if use.sum() < 3:
            use = music_hops
        if use.any():
            idx = [names.index(m) for m in MOODS if m in names]
            if idx:
                mean = sc[use][:, idx].mean(axis=0)
                tot = float(mean.sum())
                order = np.argsort(-mean)[:3]
                moods = [{"label": names[idx[i]], "share": _round(mean[i] / tot, 3)} for i in order] if tot > 0 else []
            block = [i for i in range(media.MUSIC_FIRST, min(media.MUSIC_LAST + 1, len(names)))
                     if names[i] not in GENRE_SKIP]
            totals = sc[use][:, block].sum(axis=0)
            genres = [names[block[i]] for i in np.argsort(-totals)[:3] if totals[i] > 0]

    # ---- tempo, brightness, contour, arc
    bpm, beat_conf, steady = tempo(y, sr, speech)
    if not bed_present:
        bed_kind = "none"
    elif yam is not None:
        bed_kind = "music" if (music_in_pauses or 0) >= MUSIC_PAUSE_SHARE or (music_under_voice or 0) >= MUSIC_PAUSE_SHARE \
            else "ambience"
    else:
        bed_kind = "music" if steady else "ambience"
    brightness = None
    if bed_present:
        mp = spec[pz_mask].mean(axis=0)
        if mp.sum() > 0:
            brightness = float((_bin_freqs(FRAME, sr) * mp).sum() / mp.sum())
    gone = _in([(d["t0"], d["t1"]) for d in drop_raw] + [(s["t0"], s["t1"]) for s in silences], tc)
    edges = np.linspace(0, nfr, 11).astype(int)
    p15, energy = [], []
    whole = _lufs(kpow.mean())
    for a, b in zip(edges[:-1], edges[1:]):
        seg = kdb[a:b]
        lu = _lufs(kpow[a:b].mean()) if b > a else FLOOR_DB
        live = seg[~gone[a:b]]        # a dropout or silence is the bed going away, not the bed's level
        silent = (not len(live)) or bool((live < SILENT_LUFS).all())
        p15.append(None if silent else float(np.percentile(live, CONTOUR_PERCENTILE)))
        energy.append(None if lu < SILENT_LUFS else lu - whole)
    med = _med(p15)
    contour = [None if v is None else v - med for v in p15] if bed_present and med is not None else [None] * 10
    arc = arc_of(contour) if any(v is not None for v in contour) else arc_of(energy)

    # ---- the hits summary
    n_ev = len(events)

    def share(pred):
        return _round(sum(1 for e in events if pred(e)) / n_ev, 3) if n_ev else None

    kinds: dict[str, float] = {}
    total = n_ev + len(risers)
    if total:
        for e in events:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        if risers:
            kinds["riser"] = len(risers)
        kinds = {k: _round(v / total, 3) for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])}
    times_ev = [e["t"] for e in events]
    hits = {"per_10s": _round(10 * n_ev / duration) if duration else 0.0, "kinds": kinds,
            "level_lu": _round(_med([e["level_lu"] for e in events]), 1),
            "stands_out_db": _round(_med([e["stands_out_db"] for e in events]), 1),
            "on_cut_share": share(lambda e: "cut" in e["on"]) if cuts is not None else None,
            "on_line_share": share(lambda e: "line_start" in e["on"]),
            "on_beat_share": share(lambda e: any(b in e["on"] for b in BEAT_TAGS)) if anatomy is not None else None,
            "in_pause_share": share(lambda e: "pause" in e["on"]),
            "start_hit": any(t < 0.8 for t in times_ev),
            "riser_per_10s": _round(10 * len(risers) / duration) if duration else 0.0,
            "riser_into_beat_share": _round(sum(1 for r in risers if {"turn", "payoff", "hit", "cut"} & set(r["into"]))
                                            / len(risers), 3) if risers else None,
            "dropout_before_hit_share": _round(sum(1 for d in dropouts if "hit" in d["before"]) / len(dropouts), 3)
            if dropouts else None,
            "dropout_s": _round(_med([d["t1"] - d["t0"] for d in dropouts])),
            "gap_s": _round(_med([b - a for a, b in zip(times_ev, times_ev[1:])])) if n_ev >= 2 else None}

    # ---- the ending
    voice_end = speech[-1][1] if speech else None
    tail_s = duration - voice_end if voice_end is not None else None
    audible = np.where(lev100 > AUDIBLE_LUFS)[0]
    last_audible = min(duration, float(audible[-1]) * STEP_S + 0.1) if len(audible) else 0.0
    silent_tail = max(0.0, duration - last_audible)
    sting_t = None
    for e in events:
        if e["t"] >= (voice_end or 0.0) - 0.3 and e["t"] >= duration - 3.0 and (e["stands_out_db"] or -99) >= STING_OUT_DB:
            sting_t = e["t"]
    hard_cut = False
    if last_audible > 0.15 and silent_tail >= 0.2:
        drop = float(lev50[_ix(last_audible - 0.15, nfr)] - lev50[_ix(last_audible, nfr)])
        hard_cut = drop >= HARD_CUT_DB
    fade_s = None
    f0 = max(voice_end or 0.0, last_audible - 6.0)
    if last_audible - f0 >= FADE_MIN:
        i0, i1 = _ix(f0, nfr), _ix(last_audible, nfr)
        x = np.arange(i1 - i0 + 1) * STEP_S
        if len(x) > 2:
            slope = float(np.polyfit(x, lev100[i0:i1 + 1], 1)[0])
            if slope <= FADE_SLOPE and -slope * x[-1] >= FADE_DROP:
                fade_s = last_audible - f0
    tail_loud = None
    if voice_end is not None:
        tm = tc >= voice_end + 0.1
        tail_loud = _lufs(kpow[tm].mean()) if tm.any() else None
    if sting_t is not None:
        end_kind = "sting"
    elif hard_cut:
        end_kind = "cut_to_silence"
    elif fade_s is not None:
        end_kind = "fade_out"
    elif (tail_s or 0.0) >= MUSIC_TAIL_S and tail_loud is not None and voice_lufs is not None \
            and tail_loud >= voice_lufs - MUSIC_TAIL_LU:
        end_kind = "music_tail"
    else:
        end_kind = "voice_to_end"
    ending = {"kind": end_kind, "voice_end_s": _round(voice_end), "tail_s": _round(tail_s),
              "silent_tail_s": _round(silent_tail), "sting_t": sting_t, "fade_s": _round(fade_s),
              "hard_cut": bool(hard_cut)}

    bed = {"kind": bed_kind, "in_pauses_lu": _round(in_pauses, 1), "under_voice_lu": _round(under_voice, 1),
           "duck_db": duck_db, "duck_confidence": conf, "floor_under_voice_lu": _round(floor_under, 1),
           "music_share": _round(music_share, 3), "music_in_pauses": _round(music_in_pauses, 3),
           "music_under_voice": _round(music_under_voice, 3), "tempo_bpm": bpm, "beat_confidence": beat_conf,
           "steady_beat": bool(steady), "moods": moods, "genres": genres, "brightness_hz": _round(brightness, 0),
           "contour_db": [_round(v, 1) for v in contour], "energy_db": [_round(v, 1) for v in energy], "arc": arc}
    return {"version": VERSION, "duration_s": _round(duration), "speech_source": source,
            "speech_share": _round(sum(b - a for a, b in speech) / duration, 3) if duration else 0.0,
            "phrases": len(phrases), "voice_lufs": _round(voice_lufs, 1), "yamnet": yam is not None, "bed": bed,
            "events": events, "risers": risers, "dropouts": dropouts, "silences": silences,
            "silence_share": _round(silence_share, 3), "hits": hits, "ending": ending,
            "cuts": [_round(c, 3) for c in cuts] if cuts is not None else None}


# ------------------------------------------------------------------ files and the study

def measure_file(audio: Path, words: list[dict] | None = None, anatomy: dict | None = None,
                 cuts: list[float] | None = None, use_yamnet: bool = True) -> dict:
    """Load a .wav or .mp4 and measure it. Speech: the words, else voice activity detection."""
    y = media.load_audio(Path(audio))
    return measure(y, SR, words=words, anatomy=anatomy, cuts=cuts, yam=media.load_yamnet() if use_yamnet else None)


def video_cuts(video: Path) -> list[float]:
    """Picture cuts in seconds, found like the reel study's movement measure."""
    frames = media.load_frames(Path(video))
    steps = [media.label_step(a, b) for a, b in zip(frames, frames[1:])]
    return [round((i + 1) / media.FPS, 3) for i in media.find_cuts([s["diff"] for s in steps])]


def measure_reel(reel: str, runs: Path | None = None, log=print) -> dict:
    runs = Path(runs or media.RUNS)
    run = runs / reel
    src = media.sources(reel, runs)
    if not src:
        raise RuntimeError(f"{reel}: no audio and video to measure (neither runs/{reel}/media/ nor the breakdown)")
    words = media._words(media.transcript_of(run))
    an = media._load(run / "anatomy.json") if (run / "anatomy.json").exists() else None
    res = {"version": VERSION, "made": media._now(),
           **measure_file(src[0], words=words, anatomy=an, cuts=video_cuts(src[1]))}
    (run / "sound_design.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"{reel}: sound design measured")
    return res


def _brief(res: dict) -> str:
    b, h, e = res["bed"], res["hits"], res["ending"]
    return (f"bed {b['kind']} (pauses {b['in_pauses_lu']} LU, duck {b['duck_db']} dB, {b['tempo_bpm']} bpm, arc {b['arc']}), "
            f"{h['per_10s']} hits/10s, {len(res['risers'])} risers, {len(res['dropouts'])} dropouts, ends {e['kind']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="a reel id (reel-018) or 'all'")
    ap.add_argument("--force", action="store_true", help="with 'all': measure again reels that have a sound_design.json")
    a = ap.parse_args()
    if a.what == "all":
        reels = [p.name for p in sorted(media.RUNS.glob("*")) if p.is_dir() and media.sources(p.name) and
                 (a.force or not (p / "sound_design.json").exists())]
        for r in reels:
            try:
                print(f"{r}: {_brief(measure_reel(r))}")
            except Exception as exc:  # noqa: BLE001
                print(f"{r}: skipped ({type(exc).__name__}: {str(exc)[:200]})")
        print(f"{len(reels)} reel(s) measured")
    else:
        print(_brief(measure_reel(a.what)))


if __name__ == "__main__":
    main()
