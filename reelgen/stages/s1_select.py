"""S1 - select the segment: manual (--start) or auto (Claude picks from the transcript)."""
from __future__ import annotations

import re
from pathlib import Path

from reelgen import media
from reelgen.job import Job, StageError, rel
from reelgen.transcript import load_transcript, segments_in_window, sentences

NAME = "select"
OUTPUTS = ["select.json", "transcript.json"]

SNAP_RANGE = 1.2
START_PAD = 0.05   # start this much before the speech resumes
END_PAD = 0.10     # end this much after the speech stops

SCHEMA = {
    "type": "object",
    "properties": {
        "start_sentence": {"type": "integer"},
        "end_sentence": {"type": "integer"},
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["start_sentence", "end_sentence", "title", "hook", "reason"],
    "additionalProperties": False,
}


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _mmss(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def format_sentences(sents: list[dict]) -> str:
    return "\n".join(
        f"#{s['i']} [{_mmss(s['start'])}–{_mmss(s['end'])}] {s['text']}" for s in sents
    )


def make_validator(sents: list[dict], min_dur: float, max_dur: float):
    def validate(d: dict) -> None:
        a, b = d["start_sentence"], d["end_sentence"]
        n = len(sents)
        if not (0 <= a < n and 0 <= b < n):
            raise ValueError(f"sentence numbers must be between #0 and #{n - 1}; use real numbers from the list")
        if b < a:
            raise ValueError(f"end_sentence #{b} comes before start_sentence #{a}; swap or fix them")
        dur = sents[b]["end"] - sents[a]["start"]
        if dur < min_dur:
            raise ValueError(
                f"#{a}–#{b} runs {dur:.1f} s, under the minimum {min_dur:g} s; "
                f"add sentences at the end or start one earlier")
        if dur > max_dur:
            raise ValueError(
                f"#{a}–#{b} runs {dur:.1f} s, over the maximum {max_dur:g} s; "
                f"drop sentences from the end or start one later")
    return validate


# ---- silence snapping ---------------------------------------------------------------

def _nearest(est: float, silences: list[tuple[float, float]], rng: float):
    best, best_d = None, None
    for s, e in silences:
        d = 0.0 if s <= est <= e else min(abs(s - est), abs(e - est))
        if d <= rng and (best_d is None or d < best_d):
            best, best_d = (s, e), d
    return best


def snap_start(est: float, silences, rng: float = SNAP_RANGE) -> tuple[float, dict]:
    """New start = end of the silence nearest the estimate, minus a small pad."""
    sil = _nearest(est, silences, rng)
    if sil is None:
        return est, {"estimate": round(est, 3), "value": round(est, 3), "snapped": False, "silence": None}
    v = max(0.0, sil[1] - START_PAD)
    return v, {"estimate": round(est, 3), "value": round(v, 3), "snapped": True,
               "silence": [round(sil[0], 3), round(sil[1], 3)]}


def snap_end(est: float, silences, rng: float = SNAP_RANGE) -> tuple[float, dict]:
    """New end = start of the silence nearest the estimate, plus a small pad."""
    sil = _nearest(est, silences, rng)
    if sil is None:
        return est, {"estimate": round(est, 3), "value": round(est, 3), "snapped": False, "silence": None}
    v = sil[0] + END_PAD
    return v, {"estimate": round(est, 3), "value": round(v, 3), "snapped": True,
               "silence": [round(sil[0], 3), round(sil[1], 3)]}


def snap_cuts(start: float, end: float, sil_start, sil_end, min_dur: float, max_dur: float):
    """Snap both cut points; fall back to the estimates if the result leaves [min-1, max+1]."""
    s, si = snap_start(start, sil_start)
    e, ei = snap_end(end, sil_end)
    if not (min_dur - 1 <= e - s <= max_dur + 1):
        return start, end, {
            "start": {**si, "value": round(start, 3), "snapped": False},
            "end": {**ei, "value": round(end, 3), "snapped": False},
        }
    return s, e, {"start": si, "end": ei}


_SIL_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SIL_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def parse_silences(stderr: str, offset: float, chunk_end: float) -> list[tuple[float, float]]:
    out, cur = [], None
    for line in stderr.splitlines():
        m = _SIL_START.search(line)
        if m:
            cur = max(0.0, float(m.group(1)))
            continue
        m = _SIL_END.search(line)
        if m and cur is not None:
            out.append((offset + cur, offset + float(m.group(1))))
            cur = None
    if cur is not None:  # silence ran to the end of the chunk
        out.append((offset + cur, chunk_end))
    return out


SILENCE_LEVELS = ("-32dB", "-28dB", "-24dB")  # strict first; narration over a music/ambience bed needs looser


def detect_silences(video: Path, center: float, rng: float = SNAP_RANGE) -> list[tuple[float, float]]:
    """Pauses near `center`, trying progressively looser thresholds until one finds a pause within ±rng.
    (On lucknow-p1 the narration at ~39 s sits on a noise bed: nothing below -32 dB, but clear pauses at -28 dB.)"""
    t0 = max(0.0, center - rng - 0.8)
    length = 2 * rng + 1.6
    found: list[tuple[float, float]] = []
    for level in SILENCE_LEVELS:
        p = media.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{t0:.3f}", "-t", f"{length:.3f}",
                       "-i", str(video), "-vn", "-af", f"silencedetect=noise={level}:d=0.08",
                       "-f", "null", "-"], 120)
        found = parse_silences(p.stderr, t0, t0 + length)
        if any(a <= center + rng and b >= center - rng for a, b in found):
            return found
    return found


# ---- run ------------------------------------------------------------------------------

def select_window(cfg: dict, target: float) -> tuple[float, float]:
    """Allowed clip length for an auto pick: the configured min/max at the default target,
    otherwise +/-10 % of the target (162-198 s for 180)."""
    if abs(target - float(cfg.get("target_duration", 30))) < 1e-9:
        return float(cfg.get("select_min", 26)), float(cfg.get("select_max", 34))
    return float(round(0.9 * target)), float(round(1.1 * target))


def _clean_title(stem: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", stem)).strip()


def _run_auto(job: Job, cfg: dict, segs: list[dict]) -> dict:
    from reelgen.llm import LLM

    target = float(job.duration)
    min_dur, max_dur = select_window(cfg, target)
    long = target > float(cfg.get("target_duration", 30))
    sents = sentences(segs)
    if not sents:
        raise StageError("the transcript has no sentences to choose from")
    vars_ = {
        "title": _clean_title(Path(job.video_path).stem),
        "sentences": format_sentences(sents),
        "min_dur": f"{min_dur:g}",
        "max_dur": f"{max_dur:g}",
        "target": f"{target:g}",
    }
    pick = LLM(cfg, job.llm_dir).ask(
        "s1_select", vars_, schema=SCHEMA, model=cfg["model_default"], effort="medium",
        max_tokens=16000 if long else 8000, validate=make_validator(sents, min_dur, max_dur), retries=2)
    a, b = pick["start_sentence"], pick["end_sentence"]
    est_start, est_end = sents[a]["start"], sents[b]["end"]

    sil_s = detect_silences(job.video_path, est_start)
    sil_e = detect_silences(job.video_path, est_end)
    start, end, snap = snap_cuts(est_start, est_end, sil_s, sil_e, min_dur, max_dur)
    video_dur = media.duration(job.video_path)
    end = min(end, video_dur)

    window = segments_in_window(segs, start, end)
    job.write_json("select.json", {
        "mode": "auto",
        "start": round(start, 3),
        "end": round(end, 3),
        "duration": round(end - start, 3),
        "title": pick["title"],
        "part_label": "PART 1",
        "hook": pick["hook"],
        "reason": pick["reason"],
        "sentences": [a, b],
        "snap": snap,
        "segments": window,
    })
    print(f"auto: #{a}–#{b}, {_mmss(start)}–{_mmss(end)} ({end - start:.1f} s): \"{pick['hook']}\"")
    print(f"  reason: {pick['reason']}")
    return pick


def run(job: Job, cfg: dict) -> None:
    if not job.auto and job.start is None:
        raise StageError("no --start given (pass --start, e.g. --start 00:04:12, or --auto)")

    try:
        segs = load_transcript(job.transcript_path)
    except ValueError as e:
        raise StageError(str(e)) from e
    job.write_json("transcript.json", {"source": rel(job.transcript_path), "segments": segs})

    if job.auto:
        _run_auto(job, cfg, segs)
        return

    video_dur = media.duration(job.video_path)
    if job.start >= video_dur:
        raise StageError(
            f"--start {_fmt(job.start)} is past the end of the video ({_fmt(video_dur)})"
        )
    start = job.start
    end = min(start + job.duration, video_dur)
    if end - start < 5:
        raise StageError(
            f"only {end - start:.1f}s of video left after {_fmt(start)} "
            f"(video is {_fmt(video_dur)} long); need at least 5s"
        )

    window = segments_in_window(segs, start, end)
    hook = window[0]["text"] if window else ""
    stem = Path(job.video_path).stem
    title = stem.replace("-", " ").replace("_", " ").title()
    job.write_json("select.json", {
        "mode": "manual",
        "start": round(start, 3),
        "end": round(end, 3),
        "duration": round(end - start, 3),
        "title": title,
        "part_label": "PART 1",
        "hook": hook,
        "reason": "manual --start",
        "segments": window,
    })
