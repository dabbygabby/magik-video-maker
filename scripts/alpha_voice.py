#!/usr/bin/env python3
"""Voice an Alpha Physics marker reel: work/<name>/script.json -> audio.wav, lines.json, words.json (marker-kit format).

    .venv/bin/python scripts/alpha_voice.py work/<name>

Each speaker reads in their own voice (script.json "voices", defaulting to the cast's voices below), one ElevenLabs
call per run of same-speaker lines in a scene (reelgen.voice.synthesize_part). Line ids are <scene>_<i>_<beat>.
See docs/alpha-reels.md.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen.config import load_config  # noqa: E402
from reelgen.job import WORK, Job  # noqa: E402
from reelgen.voice import synthesize_part  # noqa: E402

# Chosen by the creator on 3 Dec 2026 (ElevenLabs Voice Library): Didi = Ritika, Bittu = Bholu.
CAST = {"didi": "NOeurFwpnwS9ra477pv6", "bittu": "5krdMTA5HonvWAlY2vSx"}


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    folder = Path(argv[0]).resolve()
    if folder.parent != WORK.resolve():
        print(f"the reel folder must be inside {WORK}")
        return 2
    script = json.loads((folder / "script.json").read_text())
    voices = {**CAST, **{k: v for k, v in (script.get("voices") or {}).items() if v}}
    part = dict(script["parts"][0])
    part["voices"] = voices
    part["voice_id"] = voices["didi"]
    for sc in part["scenes"]:
        for ln in sc["lines"]:
            if not ln.get("devanagari"):
                raise SystemExit(f"line without devanagari: {ln.get('hinglish')}")
    cfg = load_config()
    cfg["character_voice_lines"] = -1            # every line in its speaker's own voice (no narrator)
    job = Job(id=folder.name)
    v = synthesize_part(job, cfg, part)

    lines = json.loads((folder / "lines.json").read_text())
    words = json.loads((folder / "words.json").read_text())["words"]
    beats = {(sc["id"], i): (ln.get("beat") or "line") for sc in part["scenes"] for i, ln in enumerate(sc["lines"])}
    out_lines = []
    for ln in lines:
        lid = f"{ln['scene']}_{ln['i']}_{beats[(ln['scene'], ln['i'])]}"
        out_lines.append({"id": lid, "speaker": ln["speaker"], "text": ln["hinglish"], "start": ln["start"], "end": ln["end"]})
    out_words = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        best = min(out_lines, key=lambda L: 0 if L["start"] <= mid <= L["end"] else min(abs(mid - L["start"]), abs(mid - L["end"])))
        out_words.append({"w": w["w"], "start": w["start"], "end": w["end"], "line": best["id"]})
    (folder / "lines.json").write_text(json.dumps({"lines": out_lines, "duration": v["duration"]}, ensure_ascii=False, indent=1))
    (folder / "words.json").write_text(json.dumps({"words": out_words}, ensure_ascii=False, indent=1))
    shutil.copyfile(folder / "audio_voice.wav", folder / "audio.wav")
    with open(folder / "voice.log", "w") as f:
        for L in out_lines:
            f.write(f"{L['id']:<16}{L['start']:6.2f}-{L['end']:6.2f}  {L['speaker']:<6} {L['text']}\n")
        f.write(f"total {v['duration']:.2f} s, {v['chars_billed']} chars billed\n")
    print((folder / "voice.log").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
