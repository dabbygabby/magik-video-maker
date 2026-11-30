"""Series mode voice: one TTS take per scene (voice_take: scene) or per line, assembled into audio_voice.wav. Takes
are read by ElevenLabs, or by Chatterbox (local, free) for `chatterbox:<name>` voices (reelgen/chatterbox.py).

See docs/series-mode.md ("Voice"). Network access is isolated in `_tts_request` so tests can stub it; Chatterbox's
worker in `chatterbox.run_worker`.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from reelgen import chatterbox, media
from reelgen.config import load_env
from reelgen.job import Job, StageError
from reelgen.stages.s2_audio import _read_wav, compute_envelope
from reelgen.stages.s3_words import build_sentences

SR = 48000
TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128"

MODEL_DEFAULT = "eleven_v4"
MODEL_WHISPER = "eleven_v4_turbo"
WHISPER_TAG = "[whispers] "

LEAD_IN = 0.3
TAIL = 0.8
_TAIL0 = TAIL     # configure() restarts from this, so one part's card padding never leaks into the next
LINE_GAP = 0.25
SCENE_GAP = 0.6
SUDDEN_EXTRA = 0.35
OUTRO_PAD = 0.2      # silence past the outro card's length (it starts 0.15 s after the last line)


# ---------------------------------------------------------------- lines / models
def flatten_lines(part: dict) -> list[dict]:
    """Every line of the part, scenes in order. `i` is the index inside its scene (what sfx[].line uses)."""
    out = []
    for sc in part.get("scenes", []):
        for i, ln in enumerate(sc.get("lines", [])):
            out.append({
                "scene": sc["id"], "i": i, "speaker": ln.get("speaker", "narrator"),
                "delivery": ln.get("delivery", "") or "",
                "hinglish": ln.get("hinglish", ""), "devanagari": ln.get("devanagari", ""),
                "beat": ln.get("beat", "") or "", "own_voice": ln.get("own_voice"),
                # set by the studio's "redo this scene": a delivery direction (an audio tag) and a take number
                "voice_note": (sc.get("voice_note") or "").strip(), "voice_take": int(sc.get("voice_take") or 0),
            })
    if not out:
        raise StageError("part.json has no lines")
    return out


def is_whisper(delivery: str) -> bool:
    return "whisper" in (delivery or "").lower()


def model_and_text(line: dict, cfg: dict | None = None) -> tuple[str, str]:
    """Whisper lines use the turbo model with a [whispers] tag (plain v4 doesn't whisper)."""
    cfg = cfg or {}
    if is_whisper(line["delivery"]):
        return cfg.get("tts_model_whisper", MODEL_WHISPER), WHISPER_TAG + line["devanagari"]
    return cfg.get("tts_model", MODEL_DEFAULT), line["devanagari"]


def cache_key(voice_id: str, model: str, text: str, prev: str, nxt: str, speed: float = 1.0, take: int = 0) -> str:
    parts = [voice_id, model, text, prev or "", nxt or ""] + ([f"speed={speed:g}"] if speed != 1.0 else []) \
        + ([f"take={take}"] if take else [])
    return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()


def configure(cfg: dict) -> None:
    """Pacing from config: the clone reads ~2.2 words/s at speed 1.0 (Part 1 came out 86 s for a 60 s target)."""
    global LEAD_IN, TAIL, LINE_GAP, SCENE_GAP, SUDDEN_EXTRA
    LEAD_IN = float(cfg.get("voice_lead_in", LEAD_IN))
    TAIL = float(cfg.get("voice_tail", _TAIL0))
    LINE_GAP = float(cfg.get("voice_line_gap", LINE_GAP))
    SCENE_GAP = float(cfg.get("voice_scene_gap", SCENE_GAP))
    SUDDEN_EXTRA = float(cfg.get("voice_sudden_extra", SUDDEN_EXTRA))


_STORED: dict = {}
_STORED_LOCK = threading.Lock()
TTS_PARALLEL = 4      # `tts_max_parallel`: speech requests in flight at once (ElevenLabs limits them per plan)


def stored_settings(voice_id: str) -> dict:
    """The voice's own saved settings (stability, similarity...), so overriding speed doesn't reset the rest."""
    with _STORED_LOCK:       # takes are requested side by side: one settings request per voice
        if voice_id not in _STORED:
            req = urllib.request.Request(f"https://api.elevenlabs.io/v1/voices/{voice_id}/settings",
                                         headers={"xi-api-key": _api_key()})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    _STORED[voice_id] = json.loads(r.read())
            except urllib.error.URLError:
                _STORED[voice_id] = {}
        return dict(_STORED[voice_id])


def parallel_limit(cfg: dict | None) -> int:
    """How many speech requests may be in flight at once (config `tts_max_parallel`, at least 1)."""
    try:
        return max(1, int((cfg or {}).get("tts_max_parallel", TTS_PARALLEL)))
    except (TypeError, ValueError):
        return TTS_PARALLEL


def run_ordered(fn, items: list, workers: int) -> list:
    """`fn(item)` for every item, `workers` at a time, results in the order of `items`. One worker (or one item)
    runs inline, in order. The first error is raised once every started call has ended."""
    if workers <= 1 or len(items) <= 1:
        return [fn(it) for it in items]
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        futures = [pool.submit(fn, it) for it in items]
        return [f.result() for f in futures]


# ---------------------------------------------------------------- timing layout
def gap_before(prev: dict, cur: dict) -> float:
    g = SCENE_GAP if prev["scene"] != cur["scene"] else LINE_GAP
    if "sudden" in (cur.get("delivery") or "").lower():
        g += SUDDEN_EXTRA
    return g


def layout(lines: list[dict], durations: list[float], sr: int = SR) -> tuple[list[float], float]:
    """Start time of every line (snapped to samples) and the total length, from the ACTUAL decoded durations."""
    snap = lambda x: round(x * sr) / sr  # noqa: E731
    starts, t = [], LEAD_IN
    for k, d in enumerate(durations):
        if k:
            t += gap_before(lines[k - 1], lines[k])
        t = snap(t)
        starts.append(t)
        t += d
    return starts, snap(t + TAIL)


# ---------------------------------------------------------------- alignment -> words
def alignment_words(alignment: dict | None) -> list[dict]:
    """Per-character alignment -> whitespace-separated words [{"w","start","end"}] (clip-relative to the line)."""
    if not alignment:
        return []
    chars = alignment.get("characters") or []
    st = alignment.get("character_start_times_seconds") or []
    en = alignment.get("character_end_times_seconds") or []
    words, cur = [], None
    for c, a, b in zip(chars, st, en):
        if c.isspace():
            if cur:
                words.append(cur)
                cur = None
            continue
        if cur is None:
            cur = {"w": c, "start": float(a), "end": float(b)}
        else:
            cur["w"] += c
            cur["end"] = float(b)
    if cur:
        words.append(cur)
    return words


def strip_tags(words: list[dict]) -> list[dict]:
    """Alignment words without bracketed audio tags ("[whispers]", "[quietly, with controlled fear]"): the voice
    doesn't speak them, and leaving them in shifts every line's word count."""
    out, inside = [], False
    for w in words:
        t = w["w"]
        if inside or t.startswith("["):
            inside = not t.endswith("]")
            continue
        out.append(w)
    return out


def _has_alnum(s: str) -> bool:
    return any(ch.isalnum() for ch in s)


def tokens(text: str) -> list[str]:
    """Whitespace tokens; tokens without any letter/digit (a lone dash, ellipsis) are glued to the previous one."""
    out: list[str] = []
    for t in text.split():
        if not _has_alnum(t) and out:
            out[-1] += t
        else:
            out.append(t)
    return out


def merge_punct(words: list[dict]) -> list[dict]:
    out: list[dict] = []
    for w in words:
        if not _has_alnum(w["w"]) and out:
            out[-1]["w"] += w["w"]
            out[-1]["end"] = max(out[-1]["end"], w["end"])
        else:
            out.append(dict(w))
    return out


def map_words(deva: list[dict], roman: str) -> list[dict]:
    """Roman Hinglish words with times. Same word count as the Devanagari alignment -> by index; otherwise
    the Roman words are spread over the line's speech time by character length."""
    rom = tokens(roman)
    if not rom:
        return []
    deva = merge_punct(deva)
    if deva and len(deva) == len(rom):
        return [{"w": r, "start": d["start"], "end": d["end"]} for r, d in zip(rom, deva)]
    if deva:
        t0, t1 = deva[0]["start"], deva[-1]["end"]
    else:
        t0, t1 = 0.0, 0.0
    weights = [sum(ch.isalnum() for ch in r) + 1 for r in rom]
    tot = float(sum(weights))
    out, t = [], t0
    for r, wt in zip(rom, weights):
        e = t + (t1 - t0) * wt / tot
        out.append({"w": r, "start": t, "end": e})
        t = e
    return out


def offset_words(words: list[dict], offset: float, prev_start: float = 0.0, clip_end: float | None = None) -> list[dict]:
    """Shift by the line start; keep starts non-decreasing and every word at least 20 ms long."""
    out, ps = [], prev_start
    for w in words:
        s = max(w["start"] + offset, ps)
        e = max(w["end"] + offset, s + 0.02)
        if clip_end is not None:
            e = min(e, clip_end)
            s = min(s, e)
        out.append({"w": w["w"], "start": round(s, 3), "end": round(e, 3)})
        ps = s
    return out


# ---------------------------------------------------------------- network
def _api_key() -> str:
    load_env()
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise StageError("ELEVENLABS_API_KEY is not set (add it to .env)")
    return key


def _tts_request(voice_id: str, model: str, text: str, prev: str, nxt: str, speed: float = 1.0) -> dict:
    """POST one line to ElevenLabs; returns the JSON ({audio_base64, alignment, ...})."""
    body = {"text": text, "model_id": model}
    if speed != 1.0:
        body["voice_settings"] = {**stored_settings(voice_id), "speed": speed}
    if prev:
        body["previous_text"] = prev
    if nxt:
        body["next_text"] = nxt
    req = urllib.request.Request(
        TTS_URL.format(voice_id=voice_id), data=json.dumps(body).encode(), method="POST",
        headers={"xi-api-key": _api_key(), "Content-Type": "application/json"})
    last: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                last = e
                time.sleep(2 * (attempt + 1))
                continue
            hint = " (check ELEVENLABS_API_KEY)" if e.code in (401, 403) else ""
            raise StageError(f"ElevenLabs TTS failed: HTTP {e.code}{hint}: {detail}") from e
        except urllib.error.URLError as e:
            last = e
            if attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            raise StageError(f"can't reach ElevenLabs: {e.reason}") from e
    raise StageError(f"ElevenLabs TTS failed: {last}")


# ---------------------------------------------------------------- audio helpers
def decode_mp3(path: Path, sr: int = SR, tempo: float = 1.0) -> np.ndarray:
    """Decode to mono float32 at `sr` (exact samples, no resampling drift); `tempo` > 1 speeds the speech up
    without changing its pitch (ffmpeg atempo: eleven_v4 ignores voice_settings.speed)."""
    af = ["-af", f"atempo={tempo:.4f}"] if abs(tempo - 1.0) > 1e-3 else []
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(path), *af, "-f", "s16le",
         "-ac", "1", "-ar", str(sr), "-"], capture_output=True)
    if p.returncode != 0:
        raise StageError(f"ffmpeg could not decode {path.name}: {p.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(p.stdout, dtype="<i2").astype(np.float32) / 32768.0


def write_wav(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def loudnorm_wav(src: Path, dst: Path, total_samples: int, I: float = -16.0, TP: float = -1.5,
                 LRA: float = 11.0, sr: int = SR) -> None:
    """Two-pass (linear) loudnorm so whispers stay quieter than normal lines. Output: mono pcm_s16 at `sr`,
    exactly `total_samples` long."""
    ln = f"loudnorm=I={I}:TP={TP}:LRA={LRA}"
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(src), "-af", ln + ":print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    m = re.findall(r"\{[^{}]*\}", p.stderr or "")
    chain = None
    if p.returncode == 0 and m:
        try:
            d = json.loads(m[-1])
            vals = {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
            if all(np.isfinite(v) for v in vals.values()):
                chain = (f"{ln}:measured_I={vals['input_i']}:measured_TP={vals['input_tp']}:"
                         f"measured_LRA={vals['input_lra']}:measured_thresh={vals['input_thresh']}:"
                         f"offset={vals['target_offset']}:linear=true")
        except (ValueError, KeyError):
            chain = None
    pre = chain + "," if chain else ""
    af = f"{pre}aresample={sr},apad=whole_len={total_samples},atrim=end_sample={total_samples}"
    media.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(src), "-af", af, "-ac", "1", "-ar", str(sr),
               "-c:a", "pcm_s16le", str(dst)], timeout=600)


# ---------------------------------------------------------------- scene takes
def voice_for(line: dict, voices: dict | None, narrator: str) -> str:
    """The voice that reads a line: the speaking character's own voice, else (or when the narrator reads this
    quote, `narrated`) the narrator's."""
    if line.get("narrated"):
        return narrator
    return (voices or {}).get(line.get("speaker")) or narrator


def own_voice_lines(lines: list[dict], voices: dict | None, n: int) -> set[int]:
    """Indices of the lines a character speaks in their own voice. Decided 2026-11-25: the narrator leads and reads
    every quote, and a character's own voice lands only on the punch, at most `n` lines a part: the punchline
    (beat `reveal`) first, then the part's last quotes. A script line's `own_voice` (true / false) decides for
    itself. n < 0: every quote in the speaker's own voice (the old way)."""
    cands = [k for k, ln in enumerate(lines) if (voices or {}).get(ln.get("speaker")) and ln.get("own_voice") is not False]
    if n < 0:
        return set(cands)
    chosen = {k for k in cands if ln_true(lines[k])}
    pool = [k for k in reversed(cands) if k not in chosen]
    pool.sort(key=lambda k: lines[k].get("beat") != "reveal")     # stable: reveal lines first, then latest first
    return chosen | set(pool[:max(0, n - len(chosen))])


def ln_true(line: dict) -> bool:
    return line.get("own_voice") is True


def take_units(lines: list[dict], voices: dict | None = None, narrator: str = "") -> list[list[int]]:
    """Line indices voiced together: every scene in one take (natural storytelling flow: one TTS call keeps the
    intonation running across lines), split where the voice changes (a character with their own voice), and
    scenes with a whispered line voiced line by line."""
    groups: list[list[int]] = []
    for k, ln in enumerate(lines):
        same_voice = not groups or voice_for(lines[groups[-1][-1]], voices, narrator) == voice_for(ln, voices, narrator)
        if groups and lines[groups[-1][0]]["scene"] == ln["scene"] and same_voice:
            groups[-1].append(k)
        else:
            groups.append([k])
    units: list[list[int]] = []
    for g in groups:
        if any(is_whisper(lines[i]["delivery"]) for i in g):
            units += [[i] for i in g]
        else:
            units.append(g)
    return units


def split_take_words(deva_words: list[dict], line_texts: list[str]) -> list[list[dict]]:
    """A take's alignment words split back into its lines by each line's word count (the alignment follows the
    input text exactly; punctuation-only tokens are glued on both sides). Leftovers go to the last line."""
    merged = merge_punct(strip_tags(deva_words))
    out, k = [], 0
    for text in line_texts:
        n = len(tokens(text))
        out.append(merged[k:k + n])
        k += n
    if out and k < len(merged):
        out[-1] = out[-1] + merged[k:]
    return out


def _speak(w: dict, speed: float, tempo: float) -> tuple:
    """One speech file: from its saved copy when the key matches, else asked of ElevenLabs and saved. Returns
    (decoded samples, alignment, was cached). Chatterbox takes were all voiced beforehand by `_prefetch`."""
    if chatterbox.is_voice(w["vid"]):
        meta = chatterbox.cached(w)
        if meta is None:
            raise StageError(f"Chatterbox take {w['mp3'].name} is missing")
        return decode_mp3(w["mp3"], tempo=tempo), meta.get("alignment"), not w.get("fresh")
    mp3, meta = w["mp3"], w["meta"]
    cached = None
    if mp3.exists() and meta.exists():
        try:
            cached = json.loads(meta.read_text())
        except ValueError:
            cached = None
    if cached and cached.get("key") == w["key"]:
        alignment, hit = cached.get("alignment"), True
    else:
        res = _tts_request(w["vid"], w["model"], w["text"], w["prev"], w["next"], speed)
        mp3.write_bytes(base64.b64decode(res["audio_base64"]))
        alignment = res.get("alignment") or res.get("normalized_alignment")
        meta.write_text(json.dumps({"key": w["key"], "voice_id": w["vid"], "model": w["model"], "text": w["text"],
                                    "previous_text": w["prev"], "next_text": w["next"], "alignment": alignment},
                                   ensure_ascii=False))
        hit = False
    return decode_mp3(mp3, tempo=tempo), alignment, hit


def _work_item(vid: str, model: str, text: str, prev: str, nxt: str, speed: float, take: int, stem: Path,
               cfg: dict) -> dict:
    """One take to voice: its text, cache key and files (Chatterbox: reelgen/chatterbox.py)."""
    if chatterbox.is_voice(vid):
        return chatterbox.work_item(vid, text, take, cfg, stem)
    return {"vid": vid, "model": model, "text": text, "prev": prev, "next": nxt,
            "key": cache_key(vid, model, text, prev, nxt, speed, take),
            "mp3": stem.parent / f"{stem.name}.mp3", "meta": stem.parent / f"{stem.name}.json"}


def _prefetch(job: Job, work: list[dict]) -> None:
    """Voice the Chatterbox takes in one worker run (the model loads once) before the takes are assembled."""
    if any(chatterbox.is_voice(w["vid"]) for w in work):
        chatterbox.prefetch(work, log=job.path("voice") / "chatterbox.log")


def _billed(work: list[dict], done: list) -> int:
    """ElevenLabs characters this run paid for (cached and Chatterbox takes are free)."""
    return sum(len(w["text"]) for w, d in zip(work, done) if not d[2] and not chatterbox.is_voice(w["vid"]))


def _synthesize_takes(job: Job, cfg: dict, lines: list[dict], voice_id: str, vdir: Path, speed: float,
                      tempo: float, voices: dict | None = None) -> tuple:
    units = take_units(lines, voices, voice_id)
    texts, plain, models_, vids, takes = [], [], [], [], []
    for u in units:
        head = lines[u[0]]
        if len(u) == 1:
            m, tx = model_and_text(head, cfg)
        else:
            m, tx = cfg.get("tts_model", MODEL_DEFAULT), " ".join(lines[i]["devanagari"].strip() for i in u)
        plain.append(" ".join(lines[i]["devanagari"].strip() for i in u))
        if head["voice_note"] and not is_whisper(head["delivery"]):
            tx = f"[{head['voice_note']}] {tx}"   # the creator's direction, as an Eleven v4 audio tag
        models_.append(m)
        texts.append(tx)
        vids.append(voice_for(head, voices, voice_id))
        takes.append(head["voice_take"])
    work = []
    for k, u in enumerate(units):
        # neighbours as plain text: a direction or new take on one scene doesn't re-voice the scenes around it
        prev = plain[k - 1] if k else ""
        nxt = plain[k + 1] if k + 1 < len(units) else ""
        stem = f"take_{lines[u[0]]['scene']}_{lines[u[0]]['i']}-{lines[u[-1]]['i']}"
        work.append(_work_item(vids[k], models_[k], texts[k], prev, nxt, speed, takes[k], vdir / stem, cfg))
        models_[k] = work[-1]["model"]
    _prefetch(job, work)
    done = run_ordered(lambda w: _speak(w, speed, tempo), work, parallel_limit(cfg))   # one request per take, side by side
    hits = sum(1 for d in done if d[2])
    billed = _billed(work, done)
    samples = [d[0] for d in done]
    aligns = [d[1] for d in done]
    # lay the takes out: a scene gap between scenes, a line gap around a whispered line voiced alone
    heads = [lines[u[0]] for u in units]
    starts, total = layout(heads, [len(s) / SR for s in samples])
    # per-line times and words from each take's alignment
    line_times: list[tuple] = [None] * len(lines)
    words: list[dict] = []
    for u, st, s, al in zip(units, starts, samples, aligns):
        dur = len(s) / SR
        chunks = split_take_words(alignment_words(al), [lines[i]["devanagari"] for i in u])
        if len(u) == 1 and is_whisper(lines[u[0]]["delivery"]):
            chunks = [merge_punct(strip_tags(alignment_words(al)))]
        for j, (i, ch) in enumerate(zip(u, chunks)):
            if ch:
                a, b = ch[0]["start"] / tempo, ch[-1]["end"] / tempo
            else:                                # no alignment: spread the take evenly
                a, b = dur * j / len(u), dur * (j + 1) / len(u)
            if len(u) == 1:
                a, b = 0.0, dur
            line_times[i] = (round(st + a, 3), round(st + min(b, dur), 3))
            mapped = map_words(ch, lines[i]["hinglish"])
            if abs(tempo - 1.0) > 1e-3:
                mapped = [dict(w, start=w["start"] / tempo, end=w["end"] / tempo) for w in mapped]
            words += offset_words(mapped, st, prev_start=words[-1]["start"] if words else 0.0,
                                  clip_end=line_times[i][1])
    return samples, starts, total, line_times, words, hits, billed, set(models_)


# ---------------------------------------------------------------- main entry
def narrator_for(part: dict, cfg: dict) -> str | None:
    """The part's narrator: the one the studio chose (`voice_id`), else config `narrator_voice_by_language` for the
    part's language, else `narrator_voice_id`."""
    by_language = cfg.get("narrator_voice_by_language") or {}
    return part.get("voice_id") or by_language.get(part.get("language") or "hinglish") or cfg.get("narrator_voice_id")


def voices_used(part: dict, cfg: dict) -> list[str]:
    """Every voice id voicing the part could use: its narrator and its characters' own voices."""
    return [v for v in [narrator_for(part, cfg), *(part.get("voices") or {}).values()] if v]


def synthesize_part(job: Job, cfg: dict, part: dict) -> dict:
    global TAIL
    lines = flatten_lines(part)
    voice_id = narrator_for(part, cfg)
    if not voice_id:
        raise StageError("config.yaml has no narrator_voice_id")
    vdir = job.path("voice")
    vdir.mkdir(parents=True, exist_ok=True)
    configure(cfg)
    speed = float(cfg.get("voice_speed", 1.0))
    tempo = float(cfg.get("voice_tempo", 1.0))
    voices = part.get("voices") or {}   # {speaker: voice id}; anyone else is read by the narrator
    own = own_voice_lines(lines, voices, int(cfg.get("character_voice_lines", -1)))
    for k, ln in enumerate(lines):
        if voices.get(ln["speaker"]) and k not in own:
            ln["narrated"] = True
        ln["voice"] = voice_for(ln, voices, voice_id)
    if part.get("template"):            # a template part's ask card needs silence to be read (docs/templates.md)
        SEND_AFTER_MAX_S = 3.5          # 26 Nov 2026: read three times it held a still frame 7 s; Naam Mat Lena ends 1.8 s after its last word
        from reelgen import readtime
        ask = part.get("ask") or {}
        kind = ask.get("kind")
        if kind == "send_text_after":     # read once, the way the winners end: 2-3.5 s, then the reel stops
            once = readtime.read_seconds(str(ask.get("text") or ""), {**(cfg or {}), "card_reads": 1})
            secs = min(SEND_AFTER_MAX_S, max(2.0, once))
        elif kind == "text_vote":
            v = ask.get("vote") or {}
            secs = max(4.0, readtime.read_seconds(" ".join(str(v.get(k) or "") for k in ("question", "yes", "no")), cfg))
        else:
            secs = 0.0
        if secs:
            TAIL = max(TAIL, secs + OUTRO_PAD)
    elif part.get("outro_text"):          # the black "Follow for Part N" card needs silence after the last line
        secs = float(cfg.get("outro_seconds") or 0)
        # long enough to read the card three times while its rule is published (decision 0039)
        from reelgen import readtime, scriptgen
        if scriptgen.rule_on(scriptgen.strengths_of(cfg), "storyboard.card-read-time"):
            secs = max(secs, readtime.read_seconds(part["outro_text"], cfg))
        TAIL = max(TAIL, secs + OUTRO_PAD)
    if cfg.get("voice_take", "line") == "scene":
        samples, starts, total, line_times, words, hits, billed, models = _synthesize_takes(
            job, cfg, lines, voice_id, vdir, speed, tempo, voices)
        return _finish(job, cfg, lines, samples, starts, total, line_times, words, hits, billed, models)

    models: set[str] = set()
    work = []
    for k, ln in enumerate(lines):
        model, text = model_and_text(ln, cfg)
        prev = lines[k - 1]["devanagari"] if k else ""
        nxt = lines[k + 1]["devanagari"] if k + 1 < len(lines) else ""
        vid = voice_for(ln, voices, voice_id)
        work.append(_work_item(vid, model, text, prev, nxt, speed, ln["voice_take"], vdir / f"line_{ln['scene']}_{ln['i']}",
                               cfg))
        models.add(work[-1]["model"])
    _prefetch(job, work)
    done = run_ordered(lambda w: _speak(w, speed, tempo), work, parallel_limit(cfg))
    hits = sum(1 for d in done if d[2])
    billed = _billed(work, done)
    samples_per_line = [d[0] for d in done]
    aligns = [d[1] for d in done]

    durations = [len(s) / SR for s in samples_per_line]
    starts, total = layout(lines, durations)
    line_times, words = [], []
    for ln, st, d, al in zip(lines, starts, durations, aligns):
        end = round(st + d, 3)
        line_times.append((round(st, 3), end))
        mapped = map_words(strip_tags(alignment_words(al)), ln["hinglish"])
        if abs(tempo - 1.0) > 1e-3:                # the TTS timings are for the un-stretched audio
            mapped = [dict(w, start=round(w["start"] / tempo, 3), end=round(w["end"] / tempo, 3)) for w in mapped]
        words += offset_words(mapped, st, prev_start=words[-1]["start"] if words else 0.0, clip_end=end)
    return _finish(job, cfg, lines, samples_per_line, starts, total, line_times, words, hits, billed, models)


def _finish(job: Job, cfg: dict, lines: list[dict], samples: list, starts: list[float], total: float,
            line_times: list[tuple], words: list[dict], hits: int, billed: int, models: set) -> dict:
    """Place the audio pieces, loudness-normalise, write audio_voice.wav, lines.json, words.json, envelope.json."""
    total_n = round(total * SR)
    buf = np.zeros(total_n, dtype=np.float32)
    for st, s in zip(starts, samples):
        a = round(st * SR)
        n = min(len(s), total_n - a)
        buf[a:a + n] = s[:n]

    raw = job.path(".voice_raw.wav")
    write_wav(raw, buf)
    final = job.path("audio_voice.wav")
    try:
        loudnorm_wav(raw, final, total_n)
    finally:
        raw.unlink(missing_ok=True)

    lines_json = [{"scene": ln["scene"], "i": ln["i"], "speaker": ln["speaker"], "delivery": ln["delivery"],
                   "hinglish": ln["hinglish"], "start": a, "end": b,
                   **({"voice": ln["voice"]} if ln.get("voice") else {})} for ln, (a, b) in zip(lines, line_times)]
    job.write_json("lines.json", lines_json)
    engines = ["chatterbox forced alignment" if m == chatterbox.MODEL else "elevenlabs tts alignment" for m in models]
    job.write_json("words.json", {
        "script": "roman", "source": " + ".join(sorted(set(engines))) or "elevenlabs tts alignment",
        "duration": round(total, 3),
        "words": words, "sentences": build_sentences(words)})

    fps = int(cfg.get("fps", 30))
    smp, sr = _read_wav(final)
    values = compute_envelope(smp, sr, fps)
    speech = sum(1 for x in values if x > 0.15) / max(1, len(values))
    job.write_json("envelope.json", {
        "fps": fps, "frames": len(values), "duration": round(len(smp) / sr, 3), "sample_rate": sr,
        "speech_ratio": round(speech, 3), "method": "voice-only (series mode)", "values": values})

    return {"lines": len(lines), "duration": round(total, 3), "models": sorted(models),
            "chars_billed": billed, "cache_hits": hits, "words": len(words)}
