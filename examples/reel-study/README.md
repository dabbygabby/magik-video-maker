# Reel study (experiment, not part of ReelGen)

Takes one reel apart so it can be studied: its audio, a screenshot of every second, and a transcript with a time on
every word. Nothing here is used by the pipeline or the studio, and the script imports nothing from `reelgen`.

## Use

1. Put the reel in `input/` (`.mp4`, `.mov`, `.m4v`, `.webm` or `.mkv`).
2. Run it from the repo root (it takes the newest file in `input/`, or the path you give it):

```bash
.venv/bin/python examples/reel-study/breakdown.py
```

## What it makes: `out/<reel name>/`

| File | What it is |
|---|---|
| `proof.md` | Start here: the reel's facts, the audio's length and loudness, the waveform, the contact sheet, the checks |
| `audio.wav` | The reel's sound, untouched (48 kHz mono) |
| `waveform.png` | A picture of that sound |
| `frames/frame_000s.jpg` … | One screenshot per second, from 0 s, full size |
| `contact_sheet.jpg` | Every screenshot on one sheet, each stamped with its time |
| `transcript.md` | To read: phrase by phrase, second by second (next to its screenshot), and every word with its time |
| `transcript.srt` | The same phrases as subtitles |
| `transcript.json` | Every word with start and end, for code |
| `transcript_raw.json` | What ElevenLabs Scribe returned (kept so a rerun does not pay for it again) |

Options: `--lang hi` (or `en`; the default detects it), `--no-transcript`, `--force` (transcribe again), `--out DIR`.

The transcript is one ElevenLabs Scribe call per reel (`ELEVENLABS_API_KEY` from the repo's `.env`).
