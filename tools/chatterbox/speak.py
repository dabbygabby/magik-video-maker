"""Chatterbox TTS worker for reelgen. Runs in this folder's own environment (tools/chatterbox/.venv): Chatterbox pins
torch, transformers and numpy versions that clash with reelgen's, so reelgen calls this as a subprocess.

    tools/chatterbox/.venv/bin/python tools/chatterbox/speak.py jobs.json

jobs.json is a list of {"text", "language" ("en", "hi", ...), "out" (wav path), and optionally "reference" (a clean
5-15 s recording of the voice to clone; none = Chatterbox's built-in voice), "exaggeration" (0.25-2, emotion; 0.5
neutral), "cfg_weight" (0-1; lower = slower, more deliberate), "temperature", "seed", "tries" (default 3)}.
The model loads once for the whole batch.

Every take is checked: a forced aligner (torchaudio MMS_FA) times each word of the text in the audio, and the take is
redone with the next seed when its words had to be squeezed (Chatterbox skipped the end) or don't match the audio
(see textprep.judge). The best take is kept, cut 0.3 s after its last word (Chatterbox sometimes babbles on after the
text) and 0.08 s before its first. Long texts are voiced a few sentences at a time and joined with a short pause.

Each finished job prints one JSON line {"out", "seconds", "took", "tries", "seed", "ok", "why",
"words": [{"w", "start", "end", "score"}] (one per whitespace word of the text, seconds in the saved file)};
`ok` false means no try passed the check and the best one was kept anyway. A failed job prints {"out", "error"}
and the batch goes on. Exit code 1 if any job failed.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import torch
import torchaudio

import textprep
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

TRIES = 3
SEED_STEP = 1000      # try k uses seed + k * SEED_STEP
TRIM_AFTER = 0.3      # seconds kept after the last word
TRIM_BEFORE = 0.08    # seconds kept before the first word
CHUNK_GAP = 0.25      # silence between pieces


def pick_device() -> str:
    return "mps" if torch.backends.mps.is_available() else "cpu"


class Aligner:
    """Times the text's words in a take and judges whether the take said them."""

    def __init__(self) -> None:
        bundle = torchaudio.pipelines.MMS_FA
        self.model = bundle.get_model(with_star=True).eval()    # CPU: fast enough, and the aligner needs CPU
        self.tok = bundle.get_tokenizer()
        self.align = bundle.get_aligner()

    def __call__(self, wav: torch.Tensor, sr: int, ws: list[str]) -> dict:
        audio_end = wav.shape[-1] / sr
        aw = [textprep.aligner_word(w) for w in ws]
        idx = [i for i, a in enumerate(aw) if a]
        if not idx:        # nothing speakable as letters: keep the take, spread the words
            return {"ok": True, "why": "", "rank": 0.0, "start": 0.0, "end": audio_end,
                    "times": textprep.word_times(len(ws), {}, audio_end)}
        wav16 = torchaudio.functional.resample(wav.mean(0, keepdim=True), sr, 16000)
        with torch.inference_mode():
            em, _ = self.model(wav16)
        try:
            # a trailing "*" (any sound) soaks up babble after the text, so it doesn't stretch the last words
            spans = self.align(em[0], self.tok([aw[i] for i in idx] + ["*"]))
        except Exception as exc:  # noqa: BLE001 - too little audio for the words: a failed take, not a failed job
            return {"ok": False, "why": f"could not time the words ({exc})", "rank": -9.0, "start": 0.0,
                    "end": audio_end, "times": textprep.word_times(len(ws), {}, audio_end)}
        ratio = wav16.shape[1] / em.shape[1] / 16000
        placed = {}
        for i, sp in zip(idx, spans[:-1]):
            frames = sum(s.end - s.start for s in sp)
            score = sum(s.score * (s.end - s.start) for s in sp) / max(1, frames)
            placed[i] = (sp[0].start * ratio, sp[-1].end * ratio, float(score))
        times = [placed[i] for i in idx]
        scores = [t[2] for t in times]
        tail = sum(scores[-textprep.TAIL_WORDS:]) / min(textprep.TAIL_WORDS, len(scores))
        mean = sum(scores) / len(scores)
        letters = sum(len(aw[i].replace("'", "")) for i in idx)
        ok, why = textprep.judge(letters, times[-1][1] - times[0][0], tail, mean)
        return {"ok": ok, "why": why, "rank": tail + mean, "start": max(0.0, times[0][0] - TRIM_BEFORE),
                "end": min(audio_end, times[-1][1] + TRIM_AFTER),
                "times": textprep.word_times(len(ws), placed, audio_end)}


def best_take(model, aligner: Aligner, ws: list[str], job: dict) -> dict:
    """Generate up to `tries` takes of these words and keep the first that passes the check, else the best one."""
    seed0 = job.get("seed")
    tries = max(1, int(job.get("tries", TRIES)))
    best = None
    for t in range(tries):
        seed = None if seed0 is None else int(seed0) + t * SEED_STEP
        if seed is not None:
            torch.manual_seed(seed)
        wav = model.generate(
            " ".join(ws), language_id=job.get("language", "en"), audio_prompt_path=None,
            exaggeration=float(job.get("exaggeration", 0.5)), cfg_weight=float(job.get("cfg_weight", 0.5)),
            temperature=float(job.get("temperature", 0.8))).cpu()
        res = {**aligner(wav, model.sr, ws), "wav": wav, "seed": seed}
        if best is None or (res["ok"], res["rank"]) > (best["ok"], best["rank"]):
            best = res
        if res["ok"]:
            break
    return {**best, "tries": t + 1}  # type: ignore[dict-item]


def voice_job(model, aligner: Aligner, job: dict) -> dict:
    """Voice one job's text (in pieces when long): the trimmed audio and every word's time in it."""
    sr = model.sr
    pieces, words, t, tries, seeds, fails = [], [], 0.0, 0, [], []
    gap = torch.zeros(1, round(CHUNK_GAP * sr))
    for k, ws in enumerate(textprep.chunks(job["text"])):
        take = best_take(model, aligner, ws, job)
        a, b = round(take["start"] * sr), round(take["end"] * sr)
        if k:
            pieces.append(gap)
            t += CHUNK_GAP
        pieces.append(take["wav"][..., a:b])
        off = t - a / sr
        for w, tm in zip(ws, take["times"]):
            words.append({"w": w, "start": round(max(t, tm["start"] + off), 3),
                          "end": round(min(t + (b - a) / sr, tm["end"] + off), 3), "score": tm["score"]})
        t += (b - a) / sr
        tries += take["tries"]
        seeds.append(take["seed"])
        if not take["ok"]:
            fails.append(take["why"])
    return {"wav": torch.cat(pieces, dim=-1), "words": words, "tries": tries, "seed": seeds[0] if seeds else None,
            "ok": not fails, "why": "; ".join(fails)}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    jobs = json.loads(Path(argv[1]).read_text())
    # results go to the real stdout; anything the libraries print goes to stderr, so stdout stays one JSON per line
    results = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    device = pick_device()
    t0 = time.time()
    model = ChatterboxMultilingualTTS.from_pretrained(device=device)
    aligner = Aligner()
    print(json.dumps({"loaded": device, "took": round(time.time() - t0, 1)}), file=results, flush=True)
    # generate() keeps the last reference's voice in model.conds, so a job without a reference would speak in the
    # previous job's voice: keep the built-in voice and each reference's voice, and set the right one per job.
    voices = {None: model.conds}
    failed = 0
    for job in jobs:
        out = Path(job["out"])
        try:
            ref = job.get("reference") or None
            exaggeration = float(job.get("exaggeration", 0.5))
            if ref and (ref, exaggeration) not in voices:
                model.prepare_conditionals(ref, exaggeration=exaggeration)
                voices[(ref, exaggeration)] = model.conds
            model.conds = voices[(ref, exaggeration)] if ref else voices[None]
            t = time.time()
            res = voice_job(model, aligner, job)
            out.parent.mkdir(parents=True, exist_ok=True)
            torchaudio.save(str(out), res["wav"], model.sr)
            print(json.dumps({"out": str(out), "seconds": round(res["wav"].shape[-1] / model.sr, 2),
                              "took": round(time.time() - t, 1), "tries": res["tries"], "seed": res["seed"],
                              "ok": res["ok"], "why": res["why"], "words": res["words"]}, ensure_ascii=False),
                  file=results, flush=True)
        except Exception as exc:  # noqa: BLE001 - one bad line must not lose the rest of the batch
            failed += 1
            print(json.dumps({"out": str(out), "error": f"{type(exc).__name__}: {exc}"}), file=results, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
