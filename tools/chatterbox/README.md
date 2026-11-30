# Chatterbox worker

Local, free text-to-speech for reelgen's `chatterbox:<name>` voices (decision 0055,
`docs/decisions/0055-*.md`). reelgen (`reelgen/chatterbox.py`) runs `speak.py` here as a subprocess.

## Why its own environment

Chatterbox (`chatterbox-tts` 0.1.7, Resemble AI, MIT) pins torch 2.6, transformers and numpy<2, which clash with
reelgen's. So it lives in `tools/chatterbox/.venv`:

```
cd tools/chatterbox && uv sync --python 3.12
```

The first take downloads the multilingual model from Hugging Face (about 3 GB) and the forced aligner, torchaudio's
MMS_FA (about 1.2 GB, in `~/.cache/torch/hub`). `reelgen doctor` shows whether the environment is ready.

## Files

- `speak.py`: the worker. `speak.py jobs.json` voices a batch (the model loads once), checks every take with the
  forced aligner, redoes failed takes with the next seed, trims them and prints one JSON line per take with every
  word's time. Its docstring is the contract.
- `textprep.py`: the text helpers and the take check (`judge`), with no torch import so reelgen's tests run them.
- `make_reference_kokoro.py`: how the voices' recordings in `assets/voices/chatterbox/` were made.

## The voices

`assets/voices/chatterbox/voices.json` lists them: `echo` (the English default), `puck`, `michael`. Each is a ~15 s
recording Chatterbox clones, plus a sample the library plays. To add one, put a clean 10-15 s recording (one speaker,
no music) at `assets/voices/chatterbox/<name>.flac`, add it to `voices.json`, and use `chatterbox:<name>`. Only
clone voices you have the right to use.

Chatterbox's output carries Resemble AI's inaudible Perth watermark.

## Speed

On an M1 Pro (Apple GPU, MPS) a take takes about 5-10 times its length, more when it is redone. One worker runs at a
time (`work/.chatterbox.lock`).
