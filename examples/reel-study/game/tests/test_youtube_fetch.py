import json
import subprocess
from pathlib import Path

import pytest

import fetch as F
import runner as R

VID = "oY_DNaHKZgo"
SHORT = f"https://www.youtube.com/shorts/{VID}"
IG = "https://www.instagram.com/reel/AbC_123/"
INFO = {"id": VID, "title": "Bhoot", "description": "a story", "upload_date": "20260615", "timestamp": 1781500000,
        "uploader_id": "@divyanjali", "channel": "Divy", "channel_id": "UC1", "channel_follower_count": 5740000,
        "view_count": 56254, "like_count": 599, "comment_count": 40, "duration": 59, "language": "hi",
        "automatic_captions": {"hi-orig": [], "en": []}, "tags": ["a", 3]}


def done(out="", err="", code=0):
    return subprocess.CompletedProcess([], code, out, err)


def test_find_links_shapes_and_order():
    text = (f"a {IG} b https://m.youtube.com/watch?feature=share&v={VID}&t=3 c https://youtu.be/{VID}?si=x "
            f"d {SHORT} e https://www.youtube.com/shorts/aaaaaaaaaaa f {IG}")
    assert F.find_links(text) == [(IG, "AbC_123"), (SHORT, f"yt-{VID}"), (F.youtube_url("aaaaaaaaaaa"), "yt-aaaaaaaaaaa")]
    assert F.platform(SHORT) == "youtube" and F.platform(IG) == "instagram" and F.platform("https://x.com") is None
    assert F.youtube_id(f"https://youtu.be/{VID}") == VID and F.youtube_id(IG) is None


def test_stats_from_youtube():
    m = F.stats_from_youtube(INFO)
    assert m["creator"] == "divyanjali" and m["views"] == 56254 and m["posted"] == "2026-06-15"
    assert m["url"] == SHORT and m["subscribers"] == 5740000 and m["captions_orig"] == ["hi"] and m["tags"] == ["a"]
    assert m["shares"] is None and F.stats_from_youtube({})["views"] is None


def fake_ok(calls):
    def run(args, timeout=300, cwd=None):
        calls.append(args)
        if "-o" in args:
            tpl = args[args.index("-o") + 1]
            Path(tpl.replace("%(ext)s", "mp4")).write_bytes(b"x")
        return done(json.dumps(INFO))
    return run


def test_fetch_youtube_download_and_skip(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(F, "run_ytdlp", fake_ok(calls))
    res = F.fetch_reel(SHORT, f"yt-{VID}", tmp_path)
    assert res["file"] == tmp_path / f"yt-{VID}.mp4" and res["raw"] is None
    assert res["meta"]["caption"] == "a story" and res["meta"]["url"] == SHORT and res["meta"]["creator"] == "divyanjali"
    assert "--no-simulate" in calls[0] and "--cookies-from-browser" not in calls[0]
    res = F.fetch_reel(SHORT, f"yt-{VID}", tmp_path / "none", download=False)
    assert res["file"] is None and "--skip-download" in calls[1]


@pytest.mark.parametrize("err,word", [("Sign in to confirm you're not a bot", "not a bot"),
                                      ("n challenge solving failed", "update it"),
                                      ("Video unavailable", "private or was removed"),
                                      ("weird", "weird")])
def test_fetch_youtube_errors(tmp_path, monkeypatch, err, word):
    monkeypatch.setattr(F, "run_ytdlp", lambda *a, **k: done(err=err, code=1))
    with pytest.raises(F.FetchError, match=word):
        F.fetch_youtube(SHORT, "yt-x", tmp_path)


def test_fetch_youtube_missing_file_and_bad_json(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", lambda *a, **k: done(json.dumps(INFO)))
    with pytest.raises(F.FetchError, match="missing"):
        F.fetch_youtube(SHORT, "yt-x", tmp_path)
    monkeypatch.setattr(F, "run_ytdlp", lambda *a, **k: done("nope"))
    with pytest.raises(F.FetchError, match="readable"):
        F.fetch_youtube(SHORT, "yt-x", tmp_path, download=False)


def test_fetch_reel_dispatch(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(F, "fetch_youtube", lambda *a, **k: seen.append(a) or {"file": None})
    assert F.fetch_reel(SHORT, "yt-1", tmp_path) == {"file": None} and seen


def test_new_link_job_extra(tmp_path):
    j = R.new_link_job(SHORT, f"yt-{VID}", tmp_path, extra={"platform": "youtube", "channel": "c"})
    assert j["source"] == {"kind": "link", "url": SHORT, "shortcode": f"yt-{VID}", "platform": "youtube", "channel": "c"}
    assert "platform" not in R.new_link_job(IG, "AbC_123", tmp_path)["source"]


def test_refresh_job_youtube(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", fake_ok([]))
    j = R.new_link_job(SHORT, f"yt-{VID}", tmp_path)
    out = R.refresh_job(j["id"], tmp_path)
    assert not out.get("refresh_error") and out["meta"]["views"] == 56254 and out["meta"]["url"] == SHORT


def test_attach_comments(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(R, "COMMENTS", lambda url, dest, prefetched=None, log=print: calls.append((url, dest, prefetched)))
    runs = tmp_path / "runs"
    yt = R.Job(tmp_path, R.new_link_job(SHORT, f"yt-{VID}", tmp_path, extra={"comments_file": "/x.json"})["id"])
    R._attach_comments(yt, runs, "reel-001")
    assert calls == [(SHORT, runs / "reel-001" / "comments.json", "/x.json")]
    (runs / "reel-002").mkdir(parents=True)
    (runs / "reel-002" / "comments.json").write_text("{}")
    R._attach_comments(yt, runs, "reel-002")
    ig = R.Job(tmp_path, R.new_link_job(IG, "AbC_123", tmp_path)["id"])
    R._attach_comments(ig, runs, "reel-003")
    assert len(calls) == 1


def test_attach_comments_failure_is_logged(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no network")
    monkeypatch.setattr(R, "COMMENTS", boom)
    job = R.Job(tmp_path, R.new_link_job(SHORT, f"yt-{VID}", tmp_path)["id"])
    R._attach_comments(job, tmp_path / "runs", "reel-001")
    assert "Comments not read: no network" in job.data["log"][-1]["text"]
