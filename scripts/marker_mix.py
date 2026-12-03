"""Sound for a marker reel: cues.json -> mix.wav (voice + sound effects on their words + a music bed ducked under the voice).

    tools/earshot-venv/bin/python scripts/marker_mix.py work/<name>

cues.json: {"bed": "bed.wav", "bed_gain": -21, "sfx_dir": "sfx" (optional, relative to the reel folder),
            "cues": [{"sound": "pop.wav", "t": 1.2, "gain": -8},
                     {"sound": "whoosh_soft.wav", "line": "<line id>", "word": "<word start>", "nth": 0, "dt": -0.3, "gain": -12},
                     {"sound": "page_turn.wav", "line": "<line id>", "dt": -0.1, "gain": -10, "dur": 0.6}]}
A cue with "line" and no "word" sits at the line's start. Then `python3 scripts/marker_reel.py final work/<name>`.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

HERE = Path(sys.argv[1]).resolve()
CUES = json.loads((HERE / "cues.json").read_text())
SFX = (HERE / CUES.get("sfx_dir", "sfx")).resolve()

voice, SR = sf.read(HERE / "audio.wav", always_2d=True)
voice = voice.mean(axis=1)
N = len(voice)
WORDS = json.loads((HERE / "words.json").read_text())["words"]
LINES = {ln["id"]: ln for ln in json.loads((HERE / "lines.json").read_text())["lines"]}


def db(g: float) -> float:
    return 10 ** (g / 20)


def load(name: str) -> np.ndarray:
    x, sr = sf.read(SFX / name, always_2d=True)
    x = x.mean(axis=1)
    return soxr.resample(x, sr, SR) if sr != SR else x


def when(c: dict) -> float:
    if "t" in c:
        return float(c["t"])
    line = c["line"]
    if line not in LINES:
        raise SystemExit(f"cue names an unknown line: {line}")
    if "word" not in c:
        return LINES[line]["start"] + float(c.get("dt", 0))
    w = c["word"].lower()
    hits = [x for x in WORDS if x["line"] == line and x["w"].strip(".,?!:").lower().startswith(w)]
    if len(hits) <= c.get("nth", 0):
        raise SystemExit(f"no word '{c['word']}' in {line}")
    return hits[c.get("nth", 0)]["start"] + float(c.get("dt", 0))


mix = np.zeros(N + SR)
for c in CUES["cues"]:
    x = load(c["sound"])
    if c.get("dur"):
        x = x[: int(float(c["dur"]) * SR)].copy()
    f = min(int(0.08 * SR), len(x) // 2)
    if f > 0:
        x[-f:] *= np.linspace(1, 0, f)
    i = max(0, int(when(c) * SR))
    j = min(len(mix), i + len(x))
    mix[i:j] += x[: j - i] * db(float(c.get("gain", -12)))

out = np.pad(voice, (0, len(mix) - N)) + mix
if CUES.get("bed"):
    bed = load(CUES["bed"])
    reps = int(np.ceil(len(mix) / len(bed)))
    bed = np.tile(bed, reps)[: len(mix)]
    env = np.convolve(np.abs(np.pad(voice, (0, len(mix) - N))), np.ones(int(0.25 * SR)) / int(0.25 * SR), mode="same")
    duck = np.where(env > 0.02 * env.max(), db(-6), 1.0)
    duck = np.convolve(duck, np.ones(int(0.15 * SR)) / int(0.15 * SR), mode="same")
    fade = np.ones(len(mix))
    tail = int(1.2 * SR)
    fade[N - tail:N] = np.linspace(1, 0, tail)
    fade[N:] = 0
    out = out + bed * duck * fade * db(float(CUES.get("bed_gain", -21)))
out = out[:N]
peak = np.abs(out).max()
if peak > 0.98:
    out *= 0.98 / peak
sf.write(HERE / "mix.wav", out, SR)
print(f"mix.wav: {N / SR:.2f} s, {len(CUES['cues'])} cues, peak {20 * np.log10(np.abs(out).max()):.1f} dBFS")
