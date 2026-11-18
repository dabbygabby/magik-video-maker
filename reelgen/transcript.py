"""Transcript loading: .srt, .vtt, .json (list / dict / YouTube json3) -> segments."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(\d+):(\d+(?:[.,]\d+)?)\s*$")
_TAG_RE = re.compile(r"<[^>]*>|\{\\[^}]*\}")
_ARROW_RE = re.compile(
    r"^\s*(\d+(?::\d+)*[.,]?\d*)\s*-->\s*(\d+(?::\d+)*[.,]?\d*)"
)


def parse_time(s) -> float:
    if isinstance(s, bool):
        raise ValueError(f"bad time {s!r}")
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s).strip()
    try:
        return float(t)
    except ValueError:
        pass
    m = re.match(r"^(\d+):(\d+)(?::(\d+))?(?:[.,](\d+))?$", t)
    if not m:
        raise ValueError(
            f"can't parse time {s!r} (use seconds like 252.3, or MM:SS / HH:MM:SS[.mmm])"
        )
    a, b, c, frac = m.groups()
    if c is None:
        h, mi, sec = 0, int(a), int(b)
    else:
        h, mi, sec = int(a), int(b), int(c)
    val = h * 3600 + mi * 60 + sec
    if frac:
        val += float("0." + frac)
    return float(val)


def _clean(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _finish(segs: list[dict]) -> list[dict]:
    out = [s for s in segs if s["text"]]
    out.sort(key=lambda s: (s["start"], s["end"]))
    return out


def _split_blocks(raw: str) -> list[list[str]]:
    raw = raw.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    blocks, cur = [], []
    for line in raw.split("\n"):
        if line.strip() == "":
            if cur:
                blocks.append(cur)
                cur = []
        else:
            cur.append(line)
    if cur:
        blocks.append(cur)
    return blocks


def _find_time_line(lines: list[str]) -> int | None:
    for i, ln in enumerate(lines):
        if "-->" in ln and _ARROW_RE.match(ln):
            return i
    return None


def _parse_cue_time(s: str) -> float:
    s = s.strip().replace(",", ".")
    return parse_time(s)


def _parse_srt(raw: str) -> list[dict]:
    segs = []
    for block in _split_blocks(raw):
        i = _find_time_line(block)
        if i is None:
            continue
        m = _ARROW_RE.match(block[i])
        start, end = _parse_cue_time(m.group(1)), _parse_cue_time(m.group(2))
        text = _clean(" ".join(block[i + 1:]))
        segs.append({"start": start, "end": end, "text": text})
    return _finish(segs)


def _parse_vtt(raw: str) -> list[dict]:
    segs = []
    prev_last = None
    for block in _split_blocks(raw):
        first = block[0].strip()
        if first.startswith("WEBVTT") or re.match(r"^(NOTE|STYLE|REGION)\b", first):
            continue
        i = _find_time_line(block)
        if i is None:
            continue
        m = _ARROW_RE.match(block[i])
        start, end = _parse_cue_time(m.group(1)), _parse_cue_time(m.group(2))
        lines = [_clean(ln) for ln in block[i + 1:]]
        lines = [ln for ln in lines if ln]
        last_before = prev_last
        if lines:
            prev_last = lines[-1]
        if lines and last_before is not None and lines[0] == last_before:
            lines = lines[1:]
        if not lines:
            continue
        segs.append({"start": start, "end": end, "text": " ".join(lines)})
    return _finish(segs)


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_json(raw: str) -> list[dict]:
    data = json.loads(raw.lstrip("﻿"))
    segs = []
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        for ev in data["events"]:
            if not isinstance(ev, dict) or not ev.get("segs"):
                continue
            start = (_num(ev.get("tStartMs")) or 0.0) / 1000
            dur = (_num(ev.get("dDurationMs")) or 0.0) / 1000
            text = _clean("".join(s.get("utf8", "") for s in ev["segs"]))
            segs.append({"start": start, "end": start + dur, "text": text})
        return _finish(segs)
    if isinstance(data, dict):
        items = data.get("segments", data.get("transcript"))
        if not isinstance(items, list):
            raise ValueError("json transcript: expected a list, or a dict with 'segments'/'transcript'/'events'")
    elif isinstance(data, list):
        items = data
    else:
        raise ValueError("json transcript: unrecognised structure")
    for it in items:
        if not isinstance(it, dict):
            continue
        start = _num(it.get("start"))
        if start is None:
            start = _num(it.get("offset"))
        if start is None:
            continue
        end = _num(it.get("end"))
        if end is None:
            d = _num(it.get("duration"))
            if d is None:
                d = _num(it.get("dur"))
            end = start + (d or 0.0)
        segs.append({"start": start, "end": end, "text": _clean(str(it.get("text", "")))})
    return _finish(segs)


def load_transcript(path: Path) -> list[dict]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".srt", ".vtt", ".json"):
        raise ValueError(f"unsupported transcript format: {path.suffix} (use .srt, .vtt or .json)")
    raw = path.read_text(encoding="utf-8-sig")
    if suffix == ".srt":
        segs = _parse_srt(raw)
    elif suffix == ".vtt":
        segs = _parse_vtt(raw)
    else:
        try:
            segs = _parse_json(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid JSON in {path.name}: {e}") from e
    if not segs:
        raise ValueError(f"no captions found in {path.name}")
    return segs


def segments_in_window(segs: list[dict], start: float, end: float) -> list[dict]:
    return [s for s in segs if s["end"] > start and s["start"] < end]


_SENT_END = "।॥?!."
_CLOSERS = "\"'”’)]"


def sentences(segments: list[dict]) -> list[dict]:
    """Re-split caption cues into sentences with interpolated times.

    Characters get a time by linear interpolation inside their cue (cue end clamped to the
    next cue's start, since YouTube cues overlap). Splits after । ॥ ? ! . (not inside numbers)
    and around [sound tags], which become their own sentences."""
    chars: list[str] = []
    t0: list[float] = []
    t1: list[float] = []
    for k, seg in enumerate(segments):
        text = seg["text"]
        if not text:
            continue
        end = seg["end"]
        if k + 1 < len(segments):
            end = min(end, segments[k + 1]["start"])
        end = max(end, seg["start"])
        n = len(text)
        if chars:
            chars.append(" ")
            t0.append(seg["start"])
            t1.append(seg["start"])
        for i, ch in enumerate(text):
            chars.append(ch)
            t0.append(seg["start"] + (i / n) * (end - seg["start"]))
            t1.append(seg["start"] + ((i + 1) / n) * (end - seg["start"]))

    spans: list[tuple[int, int]] = []  # [a, b) char ranges
    a = 0
    i = 0
    L = len(chars)
    while i < L:
        ch = chars[i]
        if ch == "[":
            j = i + 1
            while j < L and chars[j] != "]":
                j += 1
            if j < L:
                if i > a:
                    spans.append((a, i))
                spans.append((i, j + 1))
                a = i = j + 1
                continue
        if ch in _SENT_END:
            if ch == "." and 0 < i < L - 1 and chars[i - 1].isdigit() and chars[i + 1].isdigit():
                i += 1
                continue
            j = i + 1
            while j < L and (chars[j] in _SENT_END or chars[j] in _CLOSERS):
                j += 1
            spans.append((a, j))
            a = i = j
            continue
        i += 1
    if a < L:
        spans.append((a, L))

    out: list[dict] = []
    for a, b in spans:
        while a < b and chars[a].isspace():
            a += 1
        while b > a and chars[b - 1].isspace():
            b -= 1
        text = re.sub(r"\s+", " ", "".join(chars[a:b])).strip()
        if not text:
            continue
        out.append({"i": len(out), "start": t0[a], "end": t1[b - 1], "text": text})
    return out
