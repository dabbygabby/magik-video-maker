"""Series mode audio stage: voice (ElevenLabs) + sound (Freesound) + mix -> audio.wav and friends."""
from __future__ import annotations

from rich.console import Console

from reelgen.job import Job, StageError
from reelgen.sound import fetch_sounds, mix
from reelgen.voice import synthesize_part

NAME = "audio"
OUTPUTS = ["audio.wav", "envelope.json", "words.json", "lines.json", "sound.json"]


def run(job: Job, cfg: dict) -> None:
    console = Console()
    part = job.read_json("part.json")
    if not part.get("scenes"):
        raise StageError("part.json has no scenes")
    v = synthesize_part(job, cfg, part)
    console.print(f"voice: {v['lines']} lines, {v['duration']:.1f}s, models {', '.join(v['models'])}, "
                  f"{v['chars_billed']} chars billed, {v['cache_hits']} cache hits")
    lines = job.read_json("lines.json")
    sounds = fetch_sounds(job, cfg, part, lines)
    misses = job.read_json("sound_misses.json")
    console.print(f"sound: {len(sounds)} sounds ({sum(s['role'] == 'ambience' for s in sounds)} ambience, "
                  f"{sum(s['role'] == 'sfx' for s in sounds)} sfx)" + (f", {len(misses)} not found" if misses else ""))
    out = mix(job, cfg, part, lines, sounds)
    console.print(f"mix: {out.relative_to(job.dir.parent.parent)}")
