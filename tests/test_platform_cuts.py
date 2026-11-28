"""Per-platform cuts (follow / reveal / question endings), the story mechanic, and the copy-ready fields (no network:
the question still's HTML snapshot is stubbed with a plain PNG)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import media, platform_cuts as pc
from reelgen.studio import server, stories, story_variants

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
CFG = {"fps": 30}
REAL_POPEN = subprocess.Popen     # the stories fixture fakes Popen for its workers


def _mp4(path: Path, seconds: float, w: int = 180, h: int = 320) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def _stub_shot(page: Path, out: Path, w: int, h: int) -> None:
    assert "Kya woh sach tha?" in page.read_text(encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x222222:s={w}x{h}", "-frames:v", "1",
                    str(out)], check=True)


def test_story_end_is_the_outro_start_else_the_last_caption_plus_a_beat():
    plan = {"duration": 20.0, "captions": [{"end": 8.0}, {"end": 17.4}],
            "cards": [{"kind": "cta", "start": 15.0, "end": 17}, {"kind": "outro", "start": 18.0, "end": 20.0}]}
    assert pc.story_end(plan) == 18.0
    plan["cards"] = [{"kind": "cta", "start": 15.0, "end": 17}]
    assert pc.story_end(plan) == pytest.approx(17.55)
    assert pc.story_end({"duration": 17.5, "captions": [{"end": 17.4}]}) == 17.5      # never past the duration
    assert pc.story_end({"duration": 10.0, "captions": []}, [{"end": 6.0}]) == pytest.approx(6.15)


def test_a_question_ending_without_a_question_is_a_follow_ending():
    ch = {"endings": {"instagram": "question", "youtube": "reveal"}}
    assert pc.ending_for(ch, "instagram", "") == "follow"
    assert pc.ending_for(ch, "instagram", "Kya?") == "question"
    assert pc.ending_for(ch, "youtube", "") == "reveal"


def test_the_question_stays_long_enough_to_read_three_times():
    assert pc.question_seconds("Kya?", 0.2) == 2.0
    assert pc.question_seconds("Kya " * 10, 0.2) == pytest.approx(2.5)    # 10 words read once at 4 words/s
    assert pc.question_seconds("Kya " * 30, 0.2) == pytest.approx(3.5)    # never past 3.5 s (about 2-3 s)
    assert pc.question_seconds("Kya?", 4.5) == 4.5


@needs_ffmpeg
def test_follow_reveal_and_question_cuts(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    base = _mp4(folder / "job.mp4", 10.0)
    plan = {"duration": 10.0, "captions": [{"end": 7.0}], "cards": [{"kind": "outro", "start": 8.0, "end": 10.0}]}
    ch = {"endings": {"instagram": "question", "youtube": "reveal"}}
    cuts, errors = pc.make_cuts(folder, base, plan, None, ch, "Kya woh sach tha?", CFG, shot=_stub_shot)
    assert errors == {} and cuts == {"instagram": "job/job.instagram.mp4", "youtube": "job/job.youtube.mp4"}
    yt = media.duration(folder / "job.youtube.mp4")
    assert yt == pytest.approx(8.3, abs=0.1)                               # T0 (outro start) + 0.3 s
    ig = folder / "job.instagram.mp4"
    assert media.duration(ig) == pytest.approx(10.0, abs=0.1)              # T0 8 s + 2 s (the tail; 4 words read once is 1 s)
    kinds = {s["codec_type"] for s in media.probe(ig)["streams"]}
    assert kinds == {"video", "audio"}

    long_q = "Kya " * 12
    ch = {"endings": {"instagram": "follow", "youtube": "question"}}
    cuts, errors = pc.make_cuts(folder, base, plan, None, ch, long_q, CFG,
                                shot=lambda p, o, w, h: _stub_shot_any(o, w, h))
    assert errors == {}
    assert media.duration(folder / "job.youtube.mp4") == pytest.approx(8.0 + 3.0, abs=0.1)   # 12 words read once at 4 wps (3 s, within 2-3.5)
    assert media.duration(folder / "job.instagram.mp4") == pytest.approx(10.0, abs=0.1)      # follow: the base itself


def _stub_shot_any(out, w, h):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x222222:s={w}x{h}", "-frames:v", "1",
                    str(out)], check=True)


@needs_ffmpeg
def test_a_failing_cut_is_reported_and_the_other_still_made(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    base = _mp4(folder / "job.mp4", 6.0)

    def boom(page, out, w, h):
        raise RuntimeError("no browser")
    ch = {"endings": {"instagram": "question", "youtube": "follow"}}
    cuts, errors = pc.make_cuts(folder, base, {"duration": 6.0, "captions": [{"end": 5.0}]}, None, ch, "Kya?", CFG, shot=boom)
    assert set(cuts) == {"youtube"} and "no browser" in errors["instagram"]
    assert not (folder / "job.instagram.mp4").exists()


@needs_ffmpeg
def test_render_video_makes_cuts_only_with_a_channel(env, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(subprocess, "Popen", REAL_POPEN)
    s = new_story()
    folder = tmp_path / "job"
    folder.mkdir()
    base = _mp4(folder / "job.mp4", 6.0)
    (folder / "plan.json").write_text('{"duration": 6.0, "captions": [{"end": 5.0}]}')
    (folder / "part.json").write_text('{"end_question": "Kya woh sach tha?"}')
    monkeypatch.setattr(pc, "chrome_shot", lambda cfg: _stub_shot)
    assert story_variants._platform_cuts(s.id, 1, folder, base, CFG, lambda m: None) == {}     # no channel: nothing
    raw = stories.load_raw(s.id)
    raw["channel"] = "cuts-test"
    stories.save_raw(raw)
    monkeypatch.setattr(story_variants.channels, "get_channel",
                        lambda cid: {"endings": {"instagram": "question", "youtube": "reveal"}})
    rec = story_variants._platform_cuts(s.id, 1, folder, base, CFG, lambda m: None)
    assert rec["cuts"] == {"instagram": "job/job.instagram.mp4", "youtube": "job/job.youtube.mp4"}, rec
    assert "cut_errors" not in rec


def test_mechanic_on_create_summary_and_set_route(env):  # noqa: F811
    assert new_story().mechanic == "none"
    s = new_story(title="Spotty", mechanic="spot_it")
    assert s.mechanic == "spot_it" and stories.load_raw(s.id)["mechanic"] == "spot_it"
    assert {x.id: x.mechanic for x in stories.list_stories()}[s.id] == "spot_it"
    client = TestClient(server.app)
    assert client.put(f"/api/stories/{s.id}/mechanic", json={"mechanic": "guess"}).json()["mechanic"] == "guess"
    assert client.put(f"/api/stories/{s.id}/mechanic", json={"mechanic": "bogus"}).status_code == 422
    raw = stories.load_raw(s.id)
    raw["steps"]["script"]["status"] = "approved"
    stories.save_raw(raw)
    stories.set_mechanic(s.id, "guess")                          # unchanged: nothing goes stale
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "approved"
    stories.set_mechanic(s.id, "none")
    assert stories.load_raw(s.id)["steps"]["script"]["status"] == "stale"
    assert stories.get_story(s.id).mechanic == "none"


def test_a_new_cut_never_writes_through_an_old_hard_link_into_the_base(tmp_path):
    """A follow cut is a hard link to the base; when the ending later changes (say to reveal), writing the new cut into
    that name must not truncate the base (it did on 26 Nov, on a test copy of Chalawa)."""
    import subprocess
    from reelgen import platform_cuts as pc
    folder = tmp_path / "job-x"
    folder.mkdir()
    base = folder / "job-x.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=108x192:d=2:r=30",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(base)], check=True)
    plan = {"duration": 2.0, "captions": [{"end": 1.0}], "cards": []}
    size = base.stat().st_size
    pc.make_cuts(folder, base, plan, None, {"endings": {"instagram": "follow", "youtube": "follow"}}, "", {})
    cuts, errs = pc.make_cuts(folder, base, plan, None, {"endings": {"instagram": "follow", "youtube": "reveal"}}, "", {})
    assert not errs and base.stat().st_size == size
    assert abs(pc._info(base)[0] - 2.0) < 0.1


@needs_ffmpeg
def test_a_template_part_gets_only_the_base_cut(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    base = _mp4(folder / "job.mp4", 6.0)
    ch = {"endings": {"instagram": "question", "youtube": "reveal"}}
    plan = {"duration": 6.0, "template": "t1", "captions": [{"end": 4.0}], "cards": [{"kind": "send_after", "start": 4.2, "end": 6.0}]}
    cuts, errors = pc.make_cuts(folder, base, plan, None, ch, "Kya?", CFG, shot=lambda *a: 1 / 0)
    assert errors == {} and set(cuts) == {"instagram", "youtube"}
    for p in ("instagram", "youtube"):
        assert media.duration(folder / f"job.{p}.mp4") == pytest.approx(6.0, abs=0.1)
