import shutil
import subprocess

import numpy as np
import pytest

from reelgen import media
from reelgen.job import WORK, Job, StageError
from reelgen.stages import s2_audio
from reelgen.stages.s2_audio import compute_envelope

SR, FPS = 48000, 30


def test_envelope_shape():
    rng = np.random.default_rng(0)
    t = np.arange(SR) / SR
    sine = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    x = np.concatenate([np.zeros(SR), sine, np.zeros(SR)]).astype(np.float32)
    x = x + (rng.standard_normal(len(x)) * 1e-4).astype(np.float32)
    v = compute_envelope(x, SR, FPS)
    assert len(v) == 90
    assert all(0 <= a <= 1 for a in v)
    assert np.mean(v[38:56]) > 0.8
    assert max(v[0:26]) < 0.1
    assert v[62] < v[59]
    assert max(v[75:90]) < 0.15


def test_envelope_zeros():
    v = compute_envelope(np.zeros(SR * 2, dtype=np.float32), SR, FPS)
    assert len(v) == 60 and all(a == 0 for a in v)


@pytest.fixture
def job_dir():
    d = WORK / "pytest-s2"
    shutil.rmtree(d, ignore_errors=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _make_video(path, audio=True):
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-f", "lavfi", "-i",
           "color=c=black:s=320x240:r=30:d=6"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=300:duration=6", "-shortest",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    else:
        cmd += ["-an", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    subprocess.run(cmd + [str(path)], check=True, capture_output=True)


def test_run_integration(tmp_path, job_dir):
    v = tmp_path / "v.mp4"
    _make_video(v)
    job = Job(id="pytest-s2", video=str(v), start=1.0, duration=3.0)
    job.write_json("select.json", {"start": 1.0, "end": 4.0})
    s2_audio.run(job, {"fps": 30})
    info = media.probe(job.path("audio.wav"))
    st = [s for s in info["streams"] if s["codec_type"] == "audio"][0]
    assert st["channels"] == 1 and int(st["sample_rate"]) == 48000
    assert abs(float(info["format"]["duration"]) - 3.0) <= 0.05
    env = job.read_json("envelope.json")
    assert abs(env["frames"] - 90) <= 1 and env["fps"] == 30
    assert not job.path(".audio.tmp.wav").exists()


def test_no_audio(tmp_path, job_dir):
    v = tmp_path / "silent.mp4"
    _make_video(v, audio=False)
    job = Job(id="pytest-s2", video=str(v), start=1.0, duration=3.0)
    job.write_json("select.json", {"start": 1.0, "end": 4.0})
    with pytest.raises(StageError, match="no audio"):
        s2_audio.run(job, {"fps": 30})
