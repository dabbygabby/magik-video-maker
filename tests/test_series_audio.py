import base64
import json
import shutil
import subprocess

from reelgen import sound, voice
from reelgen.job import Job
from reelgen.stages import series_audio


def test_run_with_stubbed_network(monkeypatch, tmp_path):
    monkeypatch.setattr("reelgen.sound.judge", lambda cfg, job, needs: {n["key"]: (n["cands"][0] if n["cands"] else None) for n in needs})
    mp3 = tmp_path / "t.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=1.0", str(mp3)], check=True)
    mp3b = tmp_path / "s.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=3:c=pink", str(mp3b)], check=True)
    b64 = base64.b64encode(mp3.read_bytes()).decode()

    def tts(vid, model, text, prev, nxt, speed=1.0):
        chars = list(text)
        return {"audio_base64": b64, "alignment": {"characters": chars,
                "character_start_times_seconds": [i * 0.05 for i in range(len(chars))],
                "character_end_times_seconds": [(i + 1) * 0.05 for i in range(len(chars))]}}
    monkeypatch.setattr(voice, "_tts_request", tts)
    mk = lambda i, d: {"id": i, "name": f"night forest twig snap {i}", "username": "u", "license": "Attribution", "duration": d,  # noqa: E731
                       "previews": {"preview-hq-mp3": "x"}, "avg_rating": 3, "num_downloads": 10}
    monkeypatch.setattr(sound, "_search", lambda q, f, page_size=15: [mk(len(q), 30.0 if "forest" in q else 2.0)])
    monkeypatch.setattr(sound, "_download", lambda url, dest: shutil.copy(mp3b, dest))

    job = Job(id="pytest-series-audio")
    shutil.rmtree(job.dir, ignore_errors=True)
    job.dir.mkdir(parents=True)
    try:
        job.write_json("part.json", {"story": "s", "part": 1, "scenes": [
            {"id": "x1", "ambience": "night forest", "sfx": [{"line": 1, "sound": "twig snap"}], "lines": [
                {"speaker": "narrator", "hinglish": "Ek do", "devanagari": "एक दो", "delivery": "low"},
                {"speaker": "narrator", "hinglish": "Teen", "devanagari": "तीन", "delivery": "sudden"}]}]})
        series_audio.run(job, {"narrator_voice_id": "V", "fps": 30})
        for f in series_audio.OUTPUTS:
            assert (job.dir / f).exists(), f
        assert "u" in (job.dir / "credits.txt").read_text()
        from reelgen import media
        assert abs(media.duration(job.dir / "audio.wav") - media.duration(job.dir / "audio_voice.wav")) < 0.001
        assert len(json.loads((job.dir / "sound.json").read_text())) == 2
    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
