"""How assets/voices/chatterbox/*.flac were made: ~15 s storytelling clips in Kokoro's American male voices
(Kokoro 0.9.4, Apache-2.0), which Chatterbox then clones. Synthetic on purpose: no real person's voice is cloned.

Kokoro isn't in either environment; to remake the clips (made 30 Nov 2026):

    uv venv /tmp/kokoro-env --python 3.12 && uv pip install --python /tmp/kokoro-env kokoro==0.9.4 soundfile
    /tmp/kokoro-env/bin/python tools/chatterbox/make_reference_kokoro.py <out dir>
    for v in echo puck michael; do
      ffmpeg -i <out dir>/kokoro-am_$v.wav -ac 1 -ar 24000 -c:a flac assets/voices/chatterbox/$v.flac; done

espeak (Kokoro's fallback for out-of-dictionary words) exits the process on macOS because its wheel looks for data
at its build machine's path, so the fallback is switched off: the passage uses only common words.
"""
import sys
from pathlib import Path

import misaki.espeak


class _NoFallback:
    def __init__(self, *a, **k):
        raise RuntimeError("espeak fallback disabled")


misaki.espeak.EspeakFallback = _NoFallback

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from kokoro import KPipeline  # noqa: E402

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TEXT = ("Some stories begin with a knock at the door. This one began with silence. "
        "The kind of silence that settles over a small town at midnight, when every porch light is off, "
        "and the only sound is the wind, moving through the old pines, like it's looking for something it lost.")
VOICES = ["am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx", "am_puck"]

pipe = KPipeline(lang_code="a")
for v in VOICES:
    chunks = [a for _, _, a in pipe(TEXT, voice=v, speed=0.92)]
    audio = np.concatenate([np.asarray(c) for c in chunks])
    sf.write(OUT / f"kokoro-{v}.wav", audio, 24000)
    print(v, f"{len(audio) / 24000:.1f}s", flush=True)
