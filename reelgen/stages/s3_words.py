"""S3: word timestamps via faster-whisper, cleaned up, optionally respelled by Claude."""
from __future__ import annotations

import json
import math
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from rich.console import Console

from reelgen.config import load_env
from reelgen.job import Job, StageError
from reelgen.llm import LLM, LLMError

NAME = "words"
OUTPUTS = ["words.json"]

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LATIN = re.compile(r"[A-Za-z]")
PUNCT_CHARS = set('.,?!।॥…-"\'')
SENT_END = (".", "?", "!", "।", "॥", "…")

TRANSLIT_SCHEMA = {
    "type": "object",
    "properties": {"words": {"type": "array", "items": {
        "type": "object",
        "properties": {"i": {"type": "integer"}, "w": {"type": "string"}},
        "required": ["i", "w"], "additionalProperties": False}}},
    "required": ["words"], "additionalProperties": False,
}


def has_devanagari(s: str) -> bool:
    return bool(DEVANAGARI.search(s))


def has_latin(s: str) -> bool:
    return bool(LATIN.search(s))


def reference_for_window(segments: list[dict], start: float, end: float) -> str:
    return " ".join(s["text"].strip() for s in segments
                    if s["start"] < end and s["end"] > start and s["text"].strip())


def clean_words(raw: list[dict], duration: float, env: list[float], fps: int) -> list[dict]:
    items: list[dict] = []
    for r in raw:
        w = (r.get("w") or "").strip()
        if w and all(c in PUNCT_CHARS for c in w):
            if items:
                items[-1]["w"] += w
            continue
        if not w:
            continue
        items.append({"w": w, "start": float(r["start"]), "end": float(r["end"])})

    out: list[dict] = []
    prev_start = 0.0
    for it in items:
        s = min(max(it["start"], 0.0), duration)
        e = min(max(it["end"], 0.0), duration)
        if s >= duration - 0.02:
            continue
        s = max(s, prev_start)
        e = min(max(e, s + 0.08), duration)
        e = max(e, s)
        if s >= duration - 2.0 and env:
            a = max(0, math.floor(s * fps))
            b = min(len(env), max(a + 1, math.ceil(e * fps)))
            seg = env[a:b]
            if seg and sum(seg) / len(seg) < 0.05:
                continue
        prev_start = s
        out.append({"w": it["w"], "start": round(s, 3), "end": round(e, 3)})
    return out


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def merge_repeats(words: list[dict], max_each: float = 0.25) -> list[dict]:
    """Fold a stutter fragment into the word it starts ("म" + "मेरा" → "मेरा"); whisper emits these
    and the spelling pass can't merge entries. Real repeats ("baar baar") are left alone."""
    out: list[dict] = []
    for w in words:
        prev = out[-1] if out else None
        if prev and _norm(w["w"]):
            a, b = _norm(prev["w"]), _norm(w["w"])
            # "म मेरा": a stutter fragment that starts the next word. Exact repeats are kept on
            # purpose: Hindi doubles words ("baar baar", "jaldi jaldi").
            fragment = a and a != b and b.startswith(a) and prev["end"] - prev["start"] <= 0.15
            if fragment:
                prev["w"] = w["w"]  # keep the full word / the second copy's punctuation
                prev["end"] = w["end"]
                continue
        out.append(dict(w))
    return out


def _onset_after_quiet(env: list[float], i0: int, i1: int, level: float, min_quiet: int) -> int | None:
    """First loud frame after a quiet run (>= min_quiet frames below level) that begins at the word's
    start or within the first half of the word; None if the word starts on voice. The quiet run may
    begin a few frames in, because the previous word's release tail can still be above level at i0."""
    if i0 >= i1:
        return None
    if env[i0] < level:  # starts quiet: the onset is simply the first loud frame
        return next((i for i in range(i0, i1) if env[i] >= level), None)
    half = i0 + max(1, (i1 - i0) // 2)
    i = i0
    while i < half:
        if env[i] < level:
            j = i
            while j < i1 and env[j] < level:
                j += 1
            if j - i >= min_quiet and j < i1:
                return j
            i = j
        i += 1
    return None


def snap_to_voice(words: list[dict], env: list[float], fps: int,
                  level: float = 0.12, min_dur: float = 0.08, min_quiet: int = 4) -> list[dict]:
    """Move a word's start forward to where the voice actually begins. With VAD, whisper starts the
    first word of each phrase at the padded chunk edge, 0.25-0.6 s before the voice (measured on the
    test clip), which would pop captions in early."""
    out = []
    for w in words:
        w = dict(w)
        i0, i1 = math.floor(w["start"] * fps), min(math.ceil(w["end"] * fps), len(env))
        onset = _onset_after_quiet(env, i0, i1, level, min_quiet)
        if onset is not None:
            w["start"] = round(min(onset / fps, w["end"] - min_dur), 3)
        out.append(w)
    return out


def build_sentences(words: list[dict], gap: float = 0.6) -> list[dict]:
    sentences: list[dict] = []
    cur: list[dict] = []

    def flush():
        if cur:
            sentences.append({"text": " ".join(x["w"] for x in cur),
                              "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur.clear()

    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if w["w"].endswith(SENT_END) or (nxt is not None and nxt["start"] - w["end"] >= gap):
            flush()
    flush()
    return sentences


def make_validator(n: int, script: str) -> Callable:
    def validate(data):
        ws = data["words"]
        if len(ws) != n:
            raise ValueError(f"expected {n} entries, got {len(ws)}")
        if [x["i"] for x in ws] != list(range(n)):
            raise ValueError('the "i" values must be 0..n-1 in order')
        for x in ws:
            if not x["w"].strip():
                raise ValueError(f'entry {x["i"]} has empty text')
            if script == "roman" and has_devanagari(x["w"]):
                raise ValueError(f'entry {x["i"]} contains Devanagari but Roman script was requested')
    return validate


def coverage_warnings(words: list[dict], env: list[float], fps: int,
                      speech_level: float = 0.15, max_word: float = 2.5) -> list[str]:
    """Spot whisper dropping speech: a word stretched over a long span, or the last word ending well
    before the voice does. (large-v3 without VAD did both on our test clip.)"""
    out = []
    for w in words:
        if w["end"] - w["start"] > max_word:
            out.append(f"'{w['w']}' spans {w['end'] - w['start']:.1f}s at {w['start']:.1f}s "
                       "(whisper may have skipped speech there)")
    loud = [i for i, v in enumerate(env) if v > speech_level]
    if loud and words:
        speech_end = (loud[-1] + 1) / fps
        if speech_end - words[-1]["end"] > 1.5:
            out.append(f"the voice continues to {speech_end:.1f}s but the last word ends at "
                       f"{words[-1]['end']:.1f}s")
    return out


SCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"


def _multipart(fields: dict[str, str], file_field: str, file_path, mime: str) -> tuple[bytes, str]:
    boundary = f"reelgen-{uuid.uuid4().hex}"
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
                  f'filename="{file_path.name}"\r\nContent-Type: {mime}\r\n\r\n').encode())
    parts.append(file_path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _scribe(job: Job, cfg: dict, audio, console: Console) -> dict:
    """ElevenLabs Scribe speech-to-text with word timestamps. Same output shape as _whisper."""
    load_env()
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise StageError("ELEVENLABS_API_KEY is not set (add it to .env), or set words_engine: whisper")
    settings = {"engine": "elevenlabs", "model": cfg.get("scribe_model", "scribe_v2"),
                "language": cfg.get("whisper_language", "hi")}
    cached = _cached_raw(job, audio, settings)
    if cached:
        console.print("reusing speech-to-text output (words_raw.json)")
        return cached
    console.print(f"transcribing with ElevenLabs {settings['model']}…")
    t0 = time.time()
    body, ctype = _multipart({"model_id": settings["model"], "language_code": settings["language"],
                              "timestamps_granularity": "word", "tag_audio_events": "false",
                              "diarize": "false"}, "file", audio, "audio/wav")
    req = urllib.request.Request(SCRIBE_URL, data=body, method="POST",
                                 headers={"xi-api-key": key, "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        hint = " (check ELEVENLABS_API_KEY)" if e.code in (401, 403) else ""
        raise StageError(f"ElevenLabs speech-to-text failed: HTTP {e.code}{hint}: {detail}") from e
    except urllib.error.URLError as e:
        raise StageError(f"can't reach ElevenLabs: {e.reason}") from e
    raw = [{"w": w["text"].strip(), "start": float(w["start"]), "end": float(w["end"]),
            "p": round(math.exp(w.get("logprob", 0.0)), 3)}
           for w in res.get("words", [])
           if w.get("type") == "word" and w.get("start") is not None and w["text"].strip()]
    doc = {"settings": settings, "model": settings["model"], "language": res.get("language_code"),
           "language_probability": res.get("language_probability"), "duration": res.get("audio_duration_secs"),
           "text": res.get("text"), "seconds": round(time.time() - t0, 1), "words": raw}
    job.write_json("words_raw.json", doc)
    console.print(f"scribe: {len(raw)} words in {doc['seconds']:.0f}s")
    return doc


def _cached_raw(job: Job, audio, settings: dict) -> dict | None:
    raw_path = job.path("words_raw.json")
    if raw_path.exists() and raw_path.stat().st_mtime >= audio.stat().st_mtime:
        cached = json.loads(raw_path.read_text())
        if cached.get("settings") == settings:
            return cached
    return None


def _whisper(job: Job, cfg: dict, audio, reference: str, console: Console) -> dict:
    """Run faster-whisper, or reuse words_raw.json when it was made from this audio.wav with the same
    settings (so a failed spelling pass doesn't cost another ~2 min of transcription)."""
    prompt = reference[:400] if cfg.get("whisper_initial_prompt") and reference else None
    settings = {"model": cfg["whisper_model"], "language": cfg.get("whisper_language", "hi"),
                "vad": bool(cfg.get("whisper_vad", True)), "initial_prompt": prompt}
    raw_path = job.path("words_raw.json")
    if raw_path.exists() and raw_path.stat().st_mtime >= audio.stat().st_mtime:
        cached = json.loads(raw_path.read_text())
        if cached.get("settings") == settings:
            console.print("reusing whisper output (words_raw.json)")
            return cached

    from faster_whisper import WhisperModel  # lazy: heavy import

    console.print(f"transcribing with faster-whisper {settings['model']} on "
                  f"{cfg.get('whisper_device', 'cpu')} (~2–3 min for 30 s with large-v3)…")
    t0 = time.time()
    model = WhisperModel(settings["model"], device=cfg.get("whisper_device", "cpu"),
                         compute_type=cfg.get("whisper_compute_type", "int8"),
                         cpu_threads=os.cpu_count() or 4)
    kw = {"vad_filter": True, "vad_parameters": {"min_silence_duration_ms": 300}} if settings["vad"] \
        else {"vad_filter": False}
    segs, info = model.transcribe(
        str(audio), language=settings["language"], word_timestamps=True, beam_size=5,
        condition_on_previous_text=False, initial_prompt=prompt, **kw)
    raw = [{"w": w.word.strip(), "start": w.start, "end": w.end, "p": round(w.probability, 3)}
           for s in segs for w in (s.words or [])]
    doc = {"settings": settings, "model": settings["model"], "language": info.language,
           "language_probability": info.language_probability, "duration": info.duration,
           "initial_prompt": prompt, "seconds": round(time.time() - t0, 1), "words": raw}
    job.write_json("words_raw.json", doc)
    console.print(f"whisper: {len(raw)} words in {doc['seconds']:.0f}s")
    return doc


def split_batches(words: list[dict], max_words: int) -> list[list[int]]:
    """Consecutive index batches of <= max_words, ending after a sentence-ending word when one
    occurs in the second half of the batch (else a hard split at max_words)."""
    out: list[list[int]] = []
    i, n = 0, len(words)
    while i < n:
        j = min(i + max_words, n)
        if j < n:
            for k in range(j, i + max_words // 2, -1):
                if words[k - 1]["w"].endswith(SENT_END):
                    j = k
                    break
        out.append(list(range(i, j)))
        i = j
    return out


def batch_reference(segments: list[dict], base: float, words: list[dict], idx: list[int],
                    pad: float = 2.0) -> str:
    lo = base + words[idx[0]]["start"] - pad
    hi = base + words[idx[-1]]["end"] + pad
    return reference_for_window(segments, lo, hi)


def _respell(job, cfg, words, segments, base, reference, script, roman, needs, console) -> bool:
    """Respell `words` in place. Returns True if any batch was respelled by Claude."""
    limit = int(cfg.get("translit_batch_words", 120))
    llm = LLM(cfg, job.llm_dir)
    target = "Roman (Hinglish, ASCII letters only)" if roman else "Devanagari"

    def ask(chunk: list[dict], ref: str):
        n = len(chunk)
        return llm.ask(
            "s3_transliterate",
            {"script": target, "reference_text": ref or "(none)",
             "words": [{"i": i, "w": w["w"]} for i, w in enumerate(chunk)], "count": n},
            schema=TRANSLIT_SCHEMA, effort="low",
            validate=make_validator(n, script), retries=1)

    if len(words) <= limit:
        res = ask(words, reference)
        for x in res["words"]:
            words[x["i"]]["w"] = x["w"].strip()
        return True

    batches = split_batches(words, limit)
    console.print(f"spelling pass in {len(batches)} batches of ≤{limit} words")

    def work(idx: list[int]):
        return ask([words[i] for i in idx], batch_reference(segments, base, words, idx))

    ran = False
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(work, idx) for idx in batches]
        results = []
        for f in futs:
            try:
                results.append((f.result(), None))
            except LLMError as e:
                results.append((None, e))
    for b, (idx, (res, err)) in enumerate(zip(batches, results), 1):
        if err is not None:
            if needs:
                raise StageError(f"spelling pass failed for batch {b}/{len(batches)} "
                                 f"(words {idx[0]}–{idx[-1]}): {err}") from err
            console.print(f"[yellow]spelling pass skipped for batch {b}/{len(batches)}: {err}[/yellow]")
            continue
        for x in res["words"]:
            words[idx[x["i"]]]["w"] = x["w"].strip()
        ran = True
    return ran


def run(job: Job, cfg: dict) -> None:
    console = Console()
    select = job.read_json("select.json")
    transcript = job.read_json("transcript.json")
    env = job.read_json("envelope.json")
    audio = job.path("audio.wav")
    if not audio.exists():
        raise StageError("missing audio.wav (run the audio stage first)")
    duration, fps = env["duration"], env["fps"]
    reference = reference_for_window(transcript["segments"], select["start"], select["end"])

    model_name = cfg["whisper_model"]
    engine = cfg.get("words_engine", "elevenlabs")
    raw_doc = _scribe(job, cfg, audio, console) if engine == "elevenlabs" \
        else _whisper(job, cfg, audio, reference, console)
    model_name = raw_doc["model"]
    raw = raw_doc["words"]
    if not raw:
        raise StageError("whisper found no speech in this window")

    words = clean_words(raw, duration, env["values"], fps)
    words = snap_to_voice(merge_repeats(words), env["values"], fps)
    if not words:
        raise StageError("whisper found no speech in this window")
    for msg in coverage_warnings(words, env["values"], fps):
        console.print(f"[yellow]warning: {msg}[/yellow]")

    script = cfg.get("caption_script", "roman")
    roman = script == "roman"
    needs = (roman and any(has_devanagari(w["w"]) for w in words)) or \
            (not roman and any(has_latin(w["w"]) for w in words))
    load_env()
    from reelgen.llm import LLMError, backends
    try:
        key = bool(backends(cfg))
    except LLMError:
        key = False
    do_llm = needs or (cfg.get("words_spellfix", True) and bool(reference) and key)
    if needs and not key:
        other = "Devanagari" if roman else "Roman"
        raise StageError(f"whisper returned {other} script but caption_script is {script}; "
                         "add ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN to .env so S3 can transliterate")
    llm_ran = False
    if do_llm:
        try:
            llm_ran = _respell(job, cfg, words, transcript["segments"], select["start"],
                               reference, script, roman, needs, console)
        except LLMError as e:
            if needs:
                raise
            console.print(f"[yellow]spelling pass skipped: {e}[/yellow]")

    sentences = build_sentences(words)
    job.write_json("words.json", {
        "script": script,
        "source": f"{engine} {model_name}" + (" + claude spelling pass" if llm_ran else ""),
        "duration": duration, "words": words, "sentences": sentences})
    console.print(f"{len(words)} words, {len(sentences)} sentences")
