"""The Instagram screen-recording reader (no real LLM: a fake one answers)."""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime

import pytest
from PIL import Image

from reelgen.scoreboard import instagram as ig
from reelgen.scoreboard import store


@pytest.fixture()
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(tmp_path))
    d = tmp_path / "library" / "channels"
    d.mkdir(parents=True)
    (d / "theredriverr.json").write_text(json.dumps(
        {"id": "theredriverr", "name": "The Red Riverr", "accounts": {"instagram": "theredriverr"}}))
    (d / "speakez.json").write_text(json.dumps(
        {"id": "speakez", "name": "SpeakEZ", "accounts": {"instagram": "dabbybuilds"}}))
    return tmp_path


def test_parse_value():
    assert ig.parse_value("views", "1,582") == 1582
    assert ig.parse_value("views", "1.5K") == 1500
    assert ig.parse_value("views", "2M") == 2_000_000
    assert ig.parse_value("avg_watch_time", "21s") == 21.0
    assert ig.parse_value("avg_watch_time", "21 s") == 21.0
    assert ig.parse_value("avg_watch_time", "1m 5s") == 65.0
    assert ig.parse_value("avg_watch_time", "0:21") == 21.0
    assert ig.parse_value("curve_end", "1:03") == 63.0
    assert ig.parse_value("at", "0:05") == 5.0
    assert ig.parse_value("skip_rate", "37.8%") == 37.8
    assert isinstance(ig.parse_value("views", "9"), int)
    assert ig.parse_value("views", "") is None
    assert ig.parse_value("views", "—") is None
    assert ig.parse_value("views", "abc") is None


def test_recorded_at_from_name():
    assert ig.recorded_at_from_name("ScreenRecording_11-26-2026 02-47-54_1.MP4") == datetime(2026, 11, 26, 2, 47, 54)
    assert ig.recorded_at_from_name("ScreenRecording_2026-11-26 at 02.47.54.mp4") == datetime(2026, 11, 26, 2, 47, 54)
    assert ig.recorded_at_from_name("x.mp4", 86400 * 365) == datetime.fromtimestamp(86400 * 365)


def test_distinct_frames(tmp_path):
    cols = [(0, 0, 0), (1, 1, 1), (200, 0, 0), (200, 1, 0), (0, 200, 0)]
    paths = []
    for k, c in enumerate(cols):
        p = tmp_path / f"f{k}.jpg"
        Image.new("RGB", (100, 200), c).save(p)
        paths.append(p)
    assert ig.distinct_frames(paths) == [0, 2, 4]


def R(i, screen="insights", cover=None, **v):
    labels = {k: "lower" for k in v if k.endswith("_rate")}
    return {"i": i, "screen": screen, "tab": "overview", "account": None, "cover": cover, "v": v,
            "labels": labels, "curve": [], "sources": {}, "age": {}, "model": "m"}


def test_segment_two_reels_with_gap_and_revisit():
    rs = [
        R(0, "post", cover="CHALAWA"),
        R(1, views=1582, viewers=1341, curve_end=63.0),
        R(2, shares=2, likes=9),
        R(3, "grid"),
        R(4, "post", cover="KHOONI HAVELI KA RAAZ"),
        R(5, views=900, viewers=800, curve_end=40.0),
        R(6, "grid"),
        R(7, "post", cover="CHALAWA"),
        R(8, views=1582, viewers=1341, curve_end=63.0),
        R(9, views=1532, viewers=1341),   # one misread views value
    ]
    segs = ig.segment(rs)
    assert segs == [[0, 1, 2, 7, 8, 9], [4, 5]]


def test_segment_misread_does_not_split():
    rs = [R(0, views=1582, viewers=1341), R(1, views=1532, viewers=1341), R(2, views=1582, viewers=1341)]
    assert ig.segment(rs) == [[0, 1, 2]]


def test_merge_reel_conflicts_and_mode():
    a = R(0, views=1582, viewers=1341, skip_rate=37.8)
    b = R(1, views=1532, viewers=1341, skip_rate=37.8)
    c = R(2, views=1582, viewers=1341, icon_shares=2)
    a["curve"] = [(5.0, 53.0)]
    c["curve"] = [(5.0, 53.0), (2.0, 72.0)]
    c["cover"] = "CHALAWA"
    reel = ig.merge_reel([a, b, c])
    assert reel["views"] == 1582 and reel["shares"] == 2
    assert reel["curve"] == [[2.0, 72.0], [5.0, 53.0]]
    assert reel["rates"]["skip"] == {"pct": 37.8, "label": "lower"}
    assert reel["cover"] == "CHALAWA"
    assert reel["conflicts"] == [{"field": "views", "values": [[1582, 2], [1532, 1]], "kept": 1582}]


def good_reel():
    return {"viewers": 1341, "views": 1582, "shares": 2, "likes": 9, "length_s": 63.0, "avg_watch_s": 21.0,
            "rates": {"share": {"pct": 0.1}, "like": {"pct": 0.7}, "skip": {"pct": 37.8}},
            "curve": [[2.0, 72.0], [5.0, 53.0]], "sources": {"a": 76.2, "b": 18.2, "c": 3.4, "d": 1.2, "e": 0.7},
            "age": {}, "_icons": {"shares": 2, "likes": 9}}


def test_check_reel_pass_and_fail():
    checks = ig.check_reel(good_reel())
    assert checks and all(c["ok"] for c in checks), checks
    assert any("0.15 %" in c["detail"] and "Instagram says 0.1 %" in c["detail"] for c in checks)
    bad = good_reel()
    bad["rates"]["share"]["pct"] = 0.5
    bad["_icons"]["likes"] = 8
    bad["rates"]["skip"]["pct"] = 10.0
    bad["sources"] = {"a": 50.0, "b": 10.0}
    bad["avg_watch_s"] = 80.0
    bad["views"] = 1000
    failed = {c["what"] for c in ig.check_reel(bad) if not c["ok"]}
    assert {"share rate", "likes count", "skip rate vs watch curve", "sources add up",
            "watch time vs length", "views vs viewers"} <= failed


def _fake_video(path):
    frames = path.parent / "vid"
    frames.mkdir()
    for k, c in enumerate([(10, 10, 10), (220, 30, 30), (30, 220, 30)]):
        Image.new("RGB", (120, 240), c).save(frames / f"f{k}.png")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-framerate", "2", "-i",
                    str(frames / "f%d.png".replace("%d", "%d")), "-start_number", "0", "-pix_fmt", "yuv420p",
                    str(path)], check=True)


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def ask(self, name, variables, **kw):
        self.calls += 1
        nums = [int(x) for x in variables["numbers"].split(",")]
        frames = []
        for pos, i in enumerate(nums):
            vals = [{"field": "views", "value": "1,582", "label": "", "at": ""},
                    {"field": "viewers", "value": "1,341", "label": "", "at": ""},
                    {"field": "shares", "value": "2", "label": "", "at": ""},
                    {"field": "share_rate", "value": "0.1%", "label": "lower", "at": ""},
                    {"field": "curve_end", "value": "1:03", "label": "", "at": ""},
                    {"field": "source:Reels tab", "value": "76.2%", "label": "", "at": ""}]
            frames.append({"i": i, "screen": "post" if pos == 0 else "insights", "tab": "overview",
                           "account": "@TheRedRiverr", "cover_text": "CHALAWA", "values": vals})
        return {"frames": frames}


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_read_recording_end_to_end(root, tmp_path):
    video = tmp_path / "ScreenRecording_11-26-2026 02-47-54_1.MP4"
    _fake_video(video)
    steps = []
    read = ig.read_recording(video, None, {}, step=steps.append, llm=FakeLLM())
    assert read["channel"] == "theredriverr" and read["account"] == "theredriverr"
    assert read["id"] == "2026-11-26_024754" and read["recorded_at"] == "2026-11-26T02:47:54"
    assert len(read["reels"]) == 1
    reel = read["reels"][0]
    assert reel["views"] == 1582 and reel["shares"] == 2 and reel["length_s"] == 63.0
    assert reel["post"] and reel["cover_frame"] == "covers/r1.jpg"
    folder = store.ig_read_dir("theredriverr", read["id"])
    assert (folder / "read.json").exists() and (folder / "covers" / "r1.jpg").exists()
    assert any(folder.joinpath("frames").glob("*.jpg"))
    assert [p["id"] for p in store.posts("theredriverr")] == [reel["post"]]
    assert steps[0] == "Reading frames"
    again = ig.read_recording(video, "theredriverr", {}, step=lambda s: None, llm=FakeLLM())
    assert again["id"] == read["id"]
    assert len(store.ig_reads("theredriverr")) == 1
    assert len(store.posts("theredriverr")) == 1
    with pytest.raises(ValueError, match="not SpeakEZ"):
        ig.read_recording(video, "speakez", {}, step=lambda s: None, llm=FakeLLM())


def test_segment_post_cover_and_insights_thumbnail_are_one_reel():
    """The insights thumbnail shows another frame of the reel than its cover (26 Nov recording): one reel, named by
    the post screen's cover; a blank in the icon row is not a difference."""
    rs = [
        R(0, "post", cover="Usne bas ghar chalne ko bola", icon_likes=9, icon_reposts=1, icon_shares=2),
        R(1, cover="Raghav isliye", icon_likes=9, icon_comments=0, icon_reposts=1, icon_shares=2, icon_saves=2,
          views=1582, viewers=1341),
        R(2, views=1582, viewers=1341, curve_end=63.0),
        R(3, "grid"),
        R(4, "post", cover="Chup baraat, phir bhi nikah", icon_likes=21, icon_comments=0, icon_reposts=0,
          icon_shares=2, icon_saves=8),
        R(5, cover="aur woh galti", icon_likes=21, icon_comments=0, icon_reposts=0, icon_shares=2, icon_saves=8,
          views=1953, viewers=1528),
    ]
    segs = ig.segment(rs)
    assert segs == [[0, 1, 2], [4, 5]]
    assert ig.merge_reel([rs[i] for i in segs[0]])["cover"] == "Usne bas ghar chalne ko bola"


def test_distinct_frames_keeps_a_small_label_change(tmp_path):
    """Scrubbing the retention chart only moves a small label; those frames must be kept."""
    paths = []
    for k, x in enumerate([None, 100, 100, 400]):
        im = Image.new("RGB", (720, 1560), (20, 20, 20))
        if x is not None:
            im.paste((230, 230, 230), (x, 700, x + 60, 740))     # a "53% · 0:05" sized label
        p = tmp_path / f"f{k}.jpg"
        im.save(p)
        paths.append(p)
    assert ig.distinct_frames(paths) == [0, 1, 3]


class NoAccountLLM(FakeLLM):
    def ask(self, name, variables, **kw):
        out = super().ask(name, variables, **kw)
        for f in out["frames"]:
            f["account"] = ""
        return out


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_channel_from_matching_posts_when_no_account_shows(root, tmp_path):
    """A recording that opens straight on Reel insights never shows the username."""
    video = tmp_path / "ScreenRecording_11-25-2026 12-57-54_1.MP4"
    _fake_video(video)
    with pytest.raises(ValueError, match="Couldn't tell"):
        ig.read_recording(video, None, {}, step=lambda s: None, llm=NoAccountLLM())
    store.create_post("theredriverr", {"title": "Chalawa", "instagram": {"covers": ["CHALAWA"]}})
    read = ig.read_recording(video, None, {}, step=lambda s: None, llm=NoAccountLLM())
    assert read["channel"] == "theredriverr" and read["reels"][0]["post"] == "chalawa"
