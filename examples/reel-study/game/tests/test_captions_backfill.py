"""Captions read from screenshots (game/captions.py), the backfill of old reels (game/backfill.py) and the media and
caption numbers in the playbook. Claude, yt-dlp and the audio measures are faked; the tiny videos are real (ffmpeg)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import anatomy  # noqa: E402
import backfill as B  # noqa: E402
import captions as C  # noqa: E402
import fetch as F  # noqa: E402
import ledger  # noqa: E402
import media  # noqa: E402
import playbook  # noqa: E402
import research  # noqa: E402

GOOD = {"captions": "yes", "band": "lower", "band_y": 0.62, "text_height": 0.035, "words_per_caption": 3,
        "lines": 2, "case": "upper", "highlight": "colour", "highlight_colours": ["yellow"], "outline": "stroke",
        "emoji": "no", "other_text": "some", "notes": "bold white words, the current one yellow"}


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    f = tmp_path_factory.mktemp("clip") / "clip.mp4"
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=4:size=180x320:rate=12",
                        "-f", "lavfi", "-i", "sine=frequency=200:duration=4", "-shortest", "-pix_fmt", "yuv420p", str(f)],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return f


class FakeCall:
    def __init__(self, data=None, answers=None):
        self.answers = list(answers or [data or GOOD])
        self.calls = []

    def __call__(self, blocks, schema, **kw):
        self.calls.append((blocks, schema))
        d = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {"data": d, "seconds": 1.0, "model": "fake", "cost_usd": 0.01}


def make_reel(runs: Path, reel: str, tmp_path: Path, with_anatomy=True):
    bd = tmp_path / "out" / reel
    bd.mkdir(parents=True, exist_ok=True)
    (bd / "transcript.json").write_text(json.dumps({"duration": 4.0, "language": "eng", "phrases": [], "events": [],
                                                    "words": [{"w": "hello", "start": 0.2, "end": 0.6, "speaker": "s0"}]}))
    run = runs / reel
    (run / "vault").mkdir(parents=True, exist_ok=True)
    (run / "vault" / "reel.json").write_text(json.dumps({"id": reel, "breakdown": str(bd)}))
    if with_anatomy:
        (run / "anatomy.json").write_text(json.dumps({"reel": reel, "read": {"format": "list"}, "measured": {}}))
    return run


# ------------------------------------------------------------------ captions.read

def test_schema_has_every_field():
    s = C.schema()
    assert set(s["properties"]) == {"captions", "band", "band_y", "text_height", "words_per_caption", "lines", "case",
                                    "highlight", "highlight_colours", "outline", "emoji", "other_text", "notes"}
    assert set(s["required"]) == set(s["properties"]) and s["additionalProperties"] is False
    assert s["properties"]["band"]["enum"] == ["none", "top", "upper", "middle", "lower", "bottom"]


def test_read_from_the_kept_small_video(tmp_path, monkeypatch, clip):
    runs = tmp_path / "runs"
    run = make_reel(runs, "reel-001", tmp_path)
    (run / "media").mkdir()
    shutil.copyfile(clip, run / "media" / "small.mp4")
    fake = FakeCall()
    monkeypatch.setattr(C, "CALL", fake)
    out = C.read("reel-001", runs, log=lambda *_: None)
    blocks, schema = fake.calls[0]
    assert len(fake.calls) == 1 and schema == C.schema()
    images = [b for b in blocks if b["type"] == "image"]
    assert len(images) == C.FRAMES == 8
    assert all(Path(b["path"]).suffix == ".jpg" for b in images)
    texts = " ".join(b["text"] for b in blocks if b["type"] == "text")
    assert "Screenshot at 0.2 s" in texts and "views" not in texts.lower()
    saved = json.loads((run / "captions.json").read_text())
    assert saved == out and saved["band"] == "lower" and saved["band_y"] == 0.62 and saved["frames"] == 8


def test_frames_fall_back_to_breakdown_then_judge_shots(tmp_path, monkeypatch):
    from PIL import Image
    runs = tmp_path / "runs"
    run = make_reel(runs, "reel-002", tmp_path)
    bd = tmp_path / "out" / "reel-002"
    (bd / "frames").mkdir()
    for t in range(20):
        Image.new("RGB", (600, 1000), (t * 10, 0, 0)).save(bd / "frames" / f"frame_{t:03d}s.jpg")
    fake = FakeCall()
    monkeypatch.setattr(C, "CALL", fake)
    C.read("reel-002", runs, log=lambda *_: None)
    imgs = [b for b in fake.calls[0][0] if b["type"] == "image"]
    assert len(imgs) == 8
    shutil.rmtree(bd / "frames")
    j = run / "rounds" / "round_0" / "judge"
    j.mkdir(parents=True)
    for t in range(5):
        Image.new("RGB", (100, 180), (0, t * 20, 0)).save(j / f"actual_0m{t:02d}s.jpg")
    fake2 = FakeCall()
    monkeypatch.setattr(C, "CALL", fake2)
    C.read("reel-002", runs, log=lambda *_: None)
    assert len([b for b in fake2.calls[0][0] if b["type"] == "image"]) == 5     # fewer than 8 left: all of them


def test_no_captions_leaves_numbers_out_and_bad_answers_are_retried(tmp_path, monkeypatch, clip):
    runs = tmp_path / "runs"
    make_reel(runs, "reel-003", tmp_path)
    no = {**GOOD, "captions": "no", "band": "none", "band_y": 0, "text_height": 0, "words_per_caption": 0}
    fake = FakeCall(answers=[{**GOOD, "band_y": 7}, no])
    monkeypatch.setattr(C, "CALL", fake)
    out = C.read("reel-003", runs, video=clip, log=lambda *_: None)
    assert len(fake.calls) == 2                       # the first answer (band_y 7) was sent back
    assert "band_y must be a share" in " ".join(b["text"] for b in fake.calls[1][0] if b["type"] == "text")
    assert out["captions"] == "no" and out["band_y"] is None and out["words_per_caption"] is None
    monkeypatch.setattr(C, "CALL", FakeCall(data={**GOOD, "band_y": 7}))
    with pytest.raises(C.CaptionsError, match="still wrong"):
        C.read("reel-003", runs, video=clip, log=lambda *_: None)


def test_nothing_to_read_from(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    make_reel(runs, "reel-004", tmp_path)
    monkeypatch.setattr(C, "CALL", FakeCall())
    with pytest.raises(C.CaptionsError, match="no video or screenshots"):
        C.read("reel-004", runs, log=lambda *_: None)


def test_runner_captions_failure_is_not_fatal(tmp_path, monkeypatch):
    import runner
    seen = []

    class J:
        def log(self, t):
            seen.append(t)
    monkeypatch.setattr(runner, "MEDIA", lambda reel, runs, log=print: {})
    monkeypatch.setattr(runner, "CAPTIONS", lambda reel, runs, log=print: (_ for _ in ()).throw(RuntimeError("boom")))
    runner._stage_media(J(), tmp_path, "reel-009")
    assert seen[0].startswith("Media measured") and "captions skipped: RuntimeError: boom" in seen[1]
    monkeypatch.setattr(runner, "CAPTIONS", lambda reel, runs, log=print: {})
    seen.clear()
    runner._stage_media(J(), tmp_path, "reel-009")
    assert seen[1] == "Captions read from screenshots"


# ------------------------------------------------------------------ backfill

URL = "https://www.instagram.com/reel/{}/"


def write_job(jobs: Path, n: int, reel: str, url: str | None, kind="link", status="done", meta_url=None):
    d = jobs / f"job-{n:03d}"
    d.mkdir(parents=True)
    data = {"id": d.name, "status": status, "reel": reel, "meta": {"url": meta_url or url or ""},
            "source": {"kind": kind, "url": url, "shortcode": "x"} if kind == "link" else None}
    (d / "job.json").write_text(json.dumps(data))


@pytest.fixture
def world(tmp_path, monkeypatch, clip):
    jobs, runs = tmp_path / "jobs", tmp_path / "runs"
    make_reel(runs, "reel-010", tmp_path)                                # link, to do
    make_reel(runs, "reel-011", tmp_path)                                # link, download fails
    make_reel(runs, "reel-012", tmp_path)                                # already has media.json
    (runs / "reel-012" / "media.json").write_text("{}")
    make_reel(runs, "reel-013", tmp_path)                                # uploaded, but its details name the link
    make_reel(runs, "reel-014", tmp_path)                                # YouTube: not an Instagram link
    make_reel(runs, "reel-015", tmp_path)                                # link, to do (after the failure)
    write_job(jobs, 1, "reel-010", URL.format("AAA"))
    write_job(jobs, 2, "reel-011", URL.format("BAD"))
    write_job(jobs, 3, "reel-012", URL.format("OLD"))
    write_job(jobs, 4, "reel-013", None, kind="upload", meta_url="https://www.instagram.com/reels/UPL/")
    write_job(jobs, 5, "reel-014", None, kind="upload", meta_url="https://www.youtube.com/shorts/zzz")
    write_job(jobs, 6, "reel-015", URL.format("CCC"))
    write_job(jobs, 7, "reel-016", URL.format("DDD"), status="failed")      # not done: never touched
    downloads = []

    def fake_ytdlp(args, timeout=300, cwd=None):
        if "BAD" in args[-1]:
            return subprocess.CompletedProcess(args, 1, "", "ERROR: login required")
        out = Path(args[args.index("-o") + 1].replace("%(ext)s", "mp4"))
        shutil.copyfile(clip, out)
        downloads.append(out)
        return subprocess.CompletedProcess(args, 0, json.dumps({"channel": "x", "duration": 4}), "")
    measured = []

    def fake_measure(audio, video, tr, an=None):
        measured.append((Path(audio), Path(video), tr, an))
        assert Path(audio).stat().st_size > 1000 and Path(video).exists()
        return {"sound": {"music_share": 0.5}, "voice": {"pitch_range_st": 6}, "movement": {"cuts_per_10s": 2}}
    monkeypatch.setattr(F, "run_ytdlp", fake_ytdlp)
    monkeypatch.setattr(media, "measure", fake_measure)
    monkeypatch.setattr(C, "CALL", FakeCall())
    slept = []
    monkeypatch.setattr(B, "SLEEP", slept.append)
    return {"jobs": jobs, "runs": runs, "downloads": downloads, "measured": measured, "slept": slept}


def test_backfill_one_reel_end_to_end(world, tmp_path):
    lines = []
    res = B.backfill(world["jobs"], world["runs"], reels=["reel-010"], log=lines.append)
    run = world["runs"] / "reel-010"
    assert res["done"] == ["reel-010"] and res["failed"] == {}
    media_json = json.loads((run / "media.json").read_text())
    assert media_json["version"] == media.VERSION and media_json["sound"] == {"music_share": 0.5} and media_json["made"]
    assert json.loads((run / "captions.json").read_text())["band"] == "lower"
    assert (run / "media" / "audio.wav").stat().st_size > 1000 and (run / "media" / "small.mp4").stat().st_size > 0
    audio, video, tr, an = world["measured"][0]
    assert tr["words"][0]["w"] == "hello" and an["reel"] == "reel-010"          # the kept transcript and the anatomy
    assert len(world["downloads"]) == 1 and not world["downloads"][0].exists()   # the download is deleted
    assert not audio.exists() and "reel-010: done" in lines


def test_backfill_whole_run_skips_done_and_one_failure_does_not_stop_it(world):
    lines = []
    res = B.backfill(world["jobs"], world["runs"], log=lines.append)
    assert res["done"] == ["reel-010", "reel-013", "reel-015"]
    assert list(res["failed"]) == ["reel-011"] and "login" in res["failed"]["reel-011"]
    assert dict(res["skipped"]) == {"reel-012": "already has media.json", "reel-014": "not from an Instagram link"}
    assert any(x.startswith("reel-011: failed") for x in lines)
    assert not (world["runs"] / "reel-011" / "media.json").exists()
    assert (world["runs"] / "reel-012" / "media.json").read_text() == "{}"       # untouched
    assert len(world["downloads"]) == 3 and not any(d.exists() for d in world["downloads"])
    assert len(world["slept"]) == 3                                              # between the 4 downloads, not after
    again = B.backfill(world["jobs"], world["runs"], log=lambda *_: None)        # resumable: only the failed one is left
    assert again["todo"] == ["reel-011"] and len(world["downloads"]) == 3


def test_backfill_limit_and_dry_run(world):
    lines = []
    res = B.backfill(world["jobs"], world["runs"], dry_run=True, log=lines.append)
    assert res["todo"] == ["reel-010", "reel-011", "reel-013", "reel-015"] and not world["downloads"]
    assert "reel-010: would download https://www.instagram.com/reel/AAA/" in " ".join(lines)
    assert not (world["runs"] / "reel-010" / "media.json").exists()
    res = B.backfill(world["jobs"], world["runs"], limit=1, log=lambda *_: None)
    assert res["done"] == ["reel-010"] and len(world["downloads"]) == 1


def test_backfill_captions_failure_keeps_the_media(world, monkeypatch):
    monkeypatch.setattr(C, "CALL", lambda blocks, schema, **kw: (_ for _ in ()).throw(RuntimeError("no claude")))
    lines = []
    res = B.backfill(world["jobs"], world["runs"], reels=["reel-010"], log=lines.append)
    assert res["done"] == ["reel-010"] and (world["runs"] / "reel-010" / "media.json").exists()
    assert not (world["runs"] / "reel-010" / "captions.json").exists()
    assert any("captions failed: RuntimeError: no claude" in x for x in lines)


# ------------------------------------------------------------------ numbers

def an_with(reel, media_=None, captions_=None):
    a = {"reel": reel, "format": "list", "read": {"format": "list"}, "measured": {}, "derived": {}}
    if media_:
        a["media"] = media_
    if captions_:
        a["captions"] = captions_
    return a


FULL_MEDIA = {"sound": {"music_share": 0.5, "music_under_voice": 0.4, "music_level_db": -8.0, "sfx_per_10s": 3.0,
                        "hit_on_turn_share": 0.5},
              "voice": {"pitch_range_st": 7.0, "loudness_range_db": 9.0, "emphasis_per_10s": 2.0,
                        "pause_before_payoff_s": 0.8},
              "movement": {"cuts_per_10s": 4.0, "zooms_per_10s": 1.0, "pans_per_10s": 0.5, "camera_move_share": 0.3}}


def test_load_all_attaches_media_and_captions_without_touching_the_anatomy(tmp_path):
    runs = tmp_path / "runs"
    for reel, with_extra in (("reel-001", True), ("reel-002", False)):
        run = runs / reel
        run.mkdir(parents=True)
        (run / "anatomy.json").write_text(json.dumps(an_with(reel)))
        if with_extra:
            (run / "media.json").write_text(json.dumps(FULL_MEDIA))
            (run / "captions.json").write_text(json.dumps(GOOD))
    got = anatomy.load_all(runs)
    assert got["reel-001"]["media"] == FULL_MEDIA and got["reel-001"]["captions"]["band"] == "lower"
    assert "media" not in got["reel-002"] and "captions" not in got["reel-002"]
    assert "media" not in json.loads((runs / "reel-001" / "anatomy.json").read_text())


def test_numbers_and_export_carry_the_new_rows_and_skip_missing_ones():
    ids = [n[0] for n in playbook.NUMBERS]
    assert ids == [f"N{i:02d}" for i in range(1, 31) if i not in (18, 19)]   # effects stay out until reliable
    paths = {n[0]: n[1] for n in playbook.NUMBERS}
    assert paths["N15"] == ("media", "sound", "music_share") and paths["N20"] == ("media", "voice", "pitch_range_st")
    assert paths["N29"] == ("captions", "band_y") and len(playbook.NUMBERS) == 28
    ans = {f"reel-{i:03d}": an_with(f"reel-{i:03d}", {**FULL_MEDIA, "sound": {**FULL_MEDIA["sound"], "music_share": i / 10}},
                                    GOOD) for i in range(1, 5)}
    ans["reel-005"] = an_with("reel-005")                                              # no media, no captions
    ans["reel-006"] = an_with("reel-006", {"sound": {"music_level_db": None}}, {**GOOD, "captions": "no", "band_y": None,
                                                                              "words_per_caption": None})
    rows = {r["id"]: r for r in playbook.numbers(ans)["rows"]}
    assert rows["N15"]["n"] == 4 and rows["N15"]["median"] == 0.25 and rows["N15"]["unit"] == "%"
    assert rows["N17"]["n"] == 4 and rows["N17"]["median"] == -8.0 and rows["N17"]["unit"] == "dB"
    assert rows["N20"]["unit"] == "st" and rows["N28"]["n"] == 4 and rows["N29"]["median"] == 0.62
    assert rows["N01"]["n"] == 0
    assert playbook.show_value(-8.0, "dB") == "-8 dB" and playbook.show_value(0.62, "%") == "62%"
    assert playbook.numbers(ans, "list")["rows"][14]["n"] == 4
    exp = playbook.export({"entries": [], "version": 1}, {"patterns": []}, ans)
    by_id = {i["id"]: i for i in exp["items"] if i["kind"] == "number"}
    assert by_id["N15"]["all"]["median"] == 0.25 and by_id["N29"]["unit"] == "%"
    assert "N01" not in by_id and by_id["N17"]["target"].startswith("middle half")
    bare = playbook.export({"entries": [], "version": 1}, {"patterns": []}, {"reel-001": an_with("reel-001")})
    assert not [i for i in bare["items"] if i["kind"] == "number" and int(i["id"][1:]) >= 15]


def test_research_sends_media_and_captions_lines():
    a = an_with("reel-001", {**FULL_MEDIA, "sound": {**FULL_MEDIA["sound"], "music_labels": ["Pop music"],
                                                     "sfx_labels": {"Whoosh": 3}}}, GOOD)
    text = research.media_md(a)
    assert "Measured sound: music 50%" in text and "Pop music" in text and "Whoosh 3" in text
    assert "pitch range 7 st" in text and "Captions (read from screenshots): lower" in text and "yellow" in text
    assert research.media_md(an_with("reel-002")) == ""
    assert research.media_md(an_with("reel-003", None, {**GOOD, "captions": "no"})).startswith("\n- Captions")
    keys = [k for k, _ in research.ASPECTS]
    assert {"sound", "visuals", "on_screen_text", "language"} <= set(keys)
    assert "camera movement" in dict(research.ASPECTS)["visuals"] and "captions" in dict(research.ASPECTS)["on_screen_text"]
