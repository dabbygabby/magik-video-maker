"""Build a synthetic Hindi test video + Hinglish .srt for pipeline testing.

Uses macOS `say -v Lekha` (Hindi voice) for the narration, one line at a time, so the .srt timings are
exact. The picture is a flat colour (the pipeline never uses it).

    .venv/bin/python scripts/make_test_clip.py        # → input/test_saat_dibbe.mp4 + .srt
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "input"
NAME = "test_saat_dibbe"
GAP = 0.45   # silence between lines
LEAD = 1.0   # silence at the start

# (Devanagari spoken by TTS, Hinglish as the creator would write it in the transcript)
LINES = [
    ("उस रात घर में बिजली चली गई थी।", "Us raat ghar mein bijli chali gayi thi."),
    ("दादी ने लालटेन जलाई और बोली, बेटा, अलमारी से वो पुराना संदूक निकालो।",
     "Dadi ne lalten jalayi aur boli, beta, almari se woh purana sandook nikaalo."),
    ("संदूक खोला तो अंदर सात डिब्बे थे।", "Sandook khola toh andar saat dibbe the."),
    ("हर डिब्बे पर एक नाम लिखा था।", "Har dibbe par ek naam likha tha."),
    ("पापा ने पहला डिब्बा उठाया और हँस दिए।", "Papa ne pehla dibba uthaya aur hans diye."),
    ("बोले, माँ, ये तो मेरा है!", "Bole, maa, yeh toh mera hai!"),
    ("दादी मुस्कुराई। खोल के देखो, लेकिन बाकी छह को हाथ मत लगाना।",
     "Dadi muskurayi. Khol ke dekho, lekin baaki chhe ko haath mat lagana."),
    ("पापा ने डिब्बा खोला, और उनका चेहरा एकदम सफ़ेद पड़ गया।",
     "Papa ne dibba khola, aur unka chehra ekdum safed pad gaya."),
    ("अंदर एक चिट्ठी थी, जो उन्होंने तीस साल पहले लिखी थी।",
     "Andar ek chitthi thi, jo unhone tees saal pehle likhi thi."),
    ("और उस चिट्ठी पर मेरी माँ का नाम था।", "Aur us chitthi par meri maa ka naam tha."),
]


def sh(*cmd: str) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def dur(p: Path) -> float:
    return float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)))


def ts(t: float) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts, srt, t = [], [], LEAD
        silence = tmp / "gap.wav"
        sh("ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono", "-t", str(GAP), str(silence))
        lead = tmp / "lead.wav"
        sh("ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono", "-t", str(LEAD), str(lead))
        parts.append(lead)
        for i, (hi, roman) in enumerate(LINES, 1):
            aiff = tmp / f"l{i}.aiff"
            wav = tmp / f"l{i}.wav"
            sh("say", "-v", "Lekha", "-r", "165", "-o", str(aiff), hi)
            sh("ffmpeg", "-y", "-i", str(aiff), "-ar", "48000", "-ac", "1", str(wav))
            d = dur(wav)
            srt.append(f"{i}\n{ts(t)} --> {ts(t + d)}\n{roman}\n")
            parts += [wav, silence]
            t += d + GAP
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        voice = tmp / "voice.wav"
        sh("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(voice))
        total = dur(voice)
        mp4 = OUT / f"{NAME}.mp4"
        sh("ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x2a1d14:s=1280x720:r=30:d={total:.3f}",
           "-i", str(voice), "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-b:a", "160k", str(mp4))
        (OUT / f"{NAME}.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"wrote {mp4.relative_to(ROOT)} ({total:.1f}s) and input/{NAME}.srt ({len(LINES)} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
