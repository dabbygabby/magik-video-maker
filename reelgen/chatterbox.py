"""Chatterbox voices: free, local text-to-speech for series-mode voice, next to ElevenLabs (decision 0055).

A voice id `chatterbox:<name>` (in config.yaml's narrator_voice_by_language / narrator_voice_id, or a library voice's
"Chatterbox voice" fact) is read by Chatterbox (Resemble AI, MIT) cloning the reference recording
assets/voices/chatterbox/<name>.flac listed in voices.json; `chatterbox:builtin` is Chatterbox's own voice.

Chatterbox pins torch / transformers / numpy versions that clash with reelgen's, so it runs in its own environment
(tools/chatterbox/.venv, made with `uv sync` there) as a subprocess: tools/chatterbox/speak.py voices a batch of takes,
checks each one with a forced aligner (redoing it with the next seed when it skipped or garbled words), trims it, and
returns every word's time. Those times are turned into the same per-character alignment ElevenLabs returns, so the
rest of reelgen/voice.py (splitting takes into lines, word timings, captions) works unchanged.

Differences from ElevenLabs: no previous/next text (a take sounds the same whatever its neighbours), no audio tags
(`[whispers]` and the studio's scene directions are dropped; Chatterbox can't whisper), and a redo of a scene ("take
2") is a new seed. Takes are wavs beside the ElevenLabs mp3s in work/<job>/voice/, with the same .json meta.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from reelgen.config import ROOT
from reelgen.job import StageError

PREFIX = "chatterbox:"
BUILTIN = "builtin"
MODEL = "chatterbox"
TOOL = ROOT / "tools" / "chatterbox"
PYTHON = TOOL / ".venv" / "bin" / "python"
WORKER = TOOL / "speak.py"
VOICES = ROOT / "assets" / "voices" / "chatterbox"
LOCK = ROOT / "work" / ".chatterbox.lock"
TIMEOUT_S = 3 * 3600          # a whole part on Apple Silicon: ~5x slower than real time, plus retries
TAKE_SEED_STEP = 10_000       # take k of a scene uses seed + k * this (the worker's retries step by 1000)

DEFAULTS = {"exaggeration": 0.5, "cfg_weight": 0.3, "temperature": 0.8, "seed": 11, "tries": 3}


def is_voice(voice_id: object) -> bool:
    return isinstance(voice_id, str) and voice_id.startswith(PREFIX)


def name_of(voice_id: str) -> str:
    return voice_id[len(PREFIX):].strip()


def catalog() -> dict[str, dict]:
    """assets/voices/chatterbox/voices.json: {name: {"label", "summary", "reference", "sample", ...}}."""
    try:
        data = json.loads((VOICES / "voices.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def reference_path(voice_id: str) -> Path | None:
    """The recording Chatterbox clones for this voice; None for its built-in voice."""
    name = name_of(voice_id)
    if name == BUILTIN:
        return None
    entry = catalog().get(name)
    path = VOICES / (entry.get("reference") or f"{name}.flac") if entry else VOICES / f"{name}.flac"
    if not path.is_file():
        known = ", ".join(PREFIX + n for n in sorted(catalog())) or "none"
        raise StageError(f"no Chatterbox voice {voice_id!r} (no {path.relative_to(ROOT)}); known: {known}")
    return path


def clean_text(text: str) -> str:
    """The words Chatterbox should say: audio tags ("[whispers]", a scene's "[slower, tense]") removed."""
    return " ".join(re.sub(r"\[[^\]]*\]", " ", text or "").split())


def language_of(text: str) -> str:
    """Chatterbox's language id: Devanagari script reads as Hindi, anything else as English."""
    return "hi" if re.search(r"[ऀ-ॿ]", text or "") else "en"


def settings(cfg: dict | None) -> dict:
    """Generation settings from config (chatterbox_exaggeration, chatterbox_cfg_weight, chatterbox_temperature,
    chatterbox_seed, chatterbox_tries)."""
    cfg = cfg or {}
    out = {}
    for k, v in DEFAULTS.items():
        raw = cfg.get(f"chatterbox_{k}", v)
        try:
            out[k] = type(v)(raw)
        except (TypeError, ValueError):
            out[k] = v
    return out


def _file_sha(path: Path | None) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12] if path else ""


def work_item(voice_id: str, text: str, take: int, cfg: dict | None, stem: Path) -> dict:
    """voice.py's work entry for one Chatterbox take: the text it will say, its cache key and file paths. The key
    covers the voice's recording, so replacing it re-voices the stories that use it."""
    s = settings(cfg)
    ref = reference_path(voice_id)
    said = clean_text(text)
    lang = language_of(said)
    seed = s["seed"] + int(take or 0) * TAKE_SEED_STEP
    parts = [voice_id, MODEL, said, lang, _file_sha(ref), json.dumps({**s, "seed": seed}, sort_keys=True)]
    key = hashlib.sha1("\x1f".join(parts).encode()).hexdigest()
    return {"vid": voice_id, "model": MODEL, "text": said, "prev": "", "next": "", "key": key,
            "mp3": stem.parent / f"{stem.name}.wav", "meta": stem.parent / f"{stem.name}.json",
            "chatterbox": {"text": said, "language": lang, "reference": str(ref) if ref else None,
                           "exaggeration": s["exaggeration"], "cfg_weight": s["cfg_weight"],
                           "temperature": s["temperature"], "seed": seed, "tries": s["tries"]}}


def cached(w: dict) -> dict | None:
    """The take's saved meta when its audio is there and was made for this key."""
    if not (w["mp3"].is_file() and w["meta"].is_file()):
        return None
    try:
        meta = json.loads(w["meta"].read_text())
    except ValueError:
        return None
    return meta if isinstance(meta, dict) and meta.get("key") == w["key"] else None


def alignment_from_words(words: list[dict]) -> dict:
    """ElevenLabs-style per-character alignment from word times: each word's characters share its time, one space
    between words spans the gap."""
    chars, starts, ends = [], [], []
    for k, w in enumerate(words):
        text, s, e = str(w["w"]), float(w["start"]), float(w["end"])
        if k:
            prev_end = ends[-1]
            chars.append(" ")
            starts.append(prev_end)
            ends.append(max(prev_end, s))
        step = (e - s) / max(1, len(text))
        for j, ch in enumerate(text):
            chars.append(ch)
            starts.append(round(s + j * step, 3))
            ends.append(round(s + (j + 1) * step, 3))
    return {"characters": chars, "character_start_times_seconds": starts, "character_end_times_seconds": ends}


def available() -> tuple[bool, str]:
    if not WORKER.is_file():
        return False, f"{WORKER.relative_to(ROOT)} is missing"
    if not PYTHON.is_file():
        return False, "its environment isn't set up; run: cd tools/chatterbox && uv sync --python 3.12"
    return True, ""


def run_worker(jobs: list[dict], log: Path | None = None, on_done=None) -> dict[str, dict]:
    """Run speak.py on `jobs` (one model load for all) and return {out path: result line}. `on_done(result)` is
    called as each take finishes, so a crash part way keeps the finished ones. One worker runs at a time on this
    machine (each holds the model, ~3 GB)."""
    ok, why = available()
    if not ok:
        raise StageError(f"Chatterbox can't run: {why}")
    results: dict[str, dict] = {}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(jobs, f, ensure_ascii=False)
        jobs_file = Path(f.name)
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    err = open(log, "a") if log else subprocess.DEVNULL   # noqa: SIM115 - closed below
    try:
        with open(LOCK, "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proc = subprocess.Popen([str(PYTHON), str(WORKER), str(jobs_file)], stdout=subprocess.PIPE,
                                    stderr=err, text=True, cwd=str(TOOL))
            try:
                for line in proc.stdout:  # type: ignore[union-attr]
                    try:
                        res = json.loads(line)
                    except ValueError:
                        continue
                    if "out" in res:
                        results[res["out"]] = res
                        if on_done and "error" not in res:
                            on_done(res)
                proc.wait(timeout=TIMEOUT_S)
            finally:
                if proc.poll() is None:
                    proc.kill()
                fcntl.flock(lock, fcntl.LOCK_UN)
    finally:
        jobs_file.unlink(missing_ok=True)
        if log:
            err.close()  # type: ignore[union-attr]
    errors = [f"{Path(r['out']).name}: {r['error']}" for r in results.values() if "error" in r]
    missing = [j["out"] for j in jobs if j["out"] not in results]
    if errors or missing:
        where = f" (log: {log.relative_to(ROOT) if log and log.is_relative_to(ROOT) else log})" if log else ""
        detail = "; ".join(errors) or f"stopped before {len(missing)} of {len(jobs)} takes"
        raise StageError(f"Chatterbox failed: {detail}{where}")
    return results


def speak_file(voice_id: str, text: str, out: Path, cfg: dict | None = None) -> dict:
    """Voice one text into `out` (a wav) outside a job, e.g. a library voice's sample line. Returns the result."""
    w = work_item(voice_id, text, 0, cfg, out.with_suffix(""))
    out.parent.mkdir(parents=True, exist_ok=True)
    return run_worker([{**w["chatterbox"], "out": str(out)}])[str(out)]


def prefetch(work: list[dict], log: Path | None = None) -> int:
    """Voice every Chatterbox take in `work` that has no saved copy for its key, in one worker run, saving each
    take's wav and meta (with its alignment). Marks those entries `fresh`. Returns how many were voiced."""
    todo = [w for w in work if is_voice(w["vid"]) and cached(w) is None]
    if not todo:
        return 0
    by_out = {str(w["mp3"]): w for w in todo}

    def save(res: dict) -> None:
        w = by_out[res["out"]]
        w["fresh"] = True
        w["meta"].write_text(json.dumps({
            "key": w["key"], "voice_id": w["vid"], "model": MODEL, "text": w["text"],
            "language": w["chatterbox"]["language"], "seed": res.get("seed"), "tries": res.get("tries"),
            "checked": res.get("ok"), "check_note": res.get("why") or "", "words": res.get("words") or [],
            "alignment": alignment_from_words(res.get("words") or [])}, ensure_ascii=False))

    jobs = [{**w["chatterbox"], "out": str(w["mp3"])} for w in todo]
    run_worker(jobs, log=log, on_done=save)
    return len(todo)
