import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import db  # noqa: E402
import fetch as F  # noqa: E402
import ledger  # noqa: E402
import runner as R  # noqa: E402
from test_runner import Fake, env, play, run  # noqa: E402,F401

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "media_info.dump"
CODE = "DdyqycEINNe"
URL = f"https://www.instagram.com/reel/{CODE}/"


def media():
    t = FIXTURE.read_text()
    return json.loads(t[t.index("{"):])["items"][0]


def fake_ytdlp(seen=None, download=True):
    def fake(args, timeout=300, cwd=None):
        if seen is not None:
            seen.append(list(args))
        if "-o" in args:
            Path(args[args.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"video")
        (Path(cwd) / "x_media_info.dump").write_text(FIXTURE.read_text())
        return subprocess.CompletedProcess(args, 0, json.dumps({"channel": "other", "upload_date": "20200101"}), "")
    return fake


def test_stats_from_media():
    s = F.stats_from_media(media())
    assert (s["views"], s["likes"], s["comments"], s["shares"], s["reposts"]) == (1652790, 37212, 7096, 32963, 1207)
    assert s["creator"] == "adilet.fndr" and s["creator_id"] == "26455618998" and s["account_type"] == "creator"
    assert s["language"] == "en" and s["posted"] == "2026-10-18" and s["posted_at"].startswith("2026-10-18T")
    assert s["audio"]["kind"] == "original" and s["audio"]["artist"] == "adilet.fndr"
    assert s["ai_label"] is None and s["remixed"] is False and s["from_template"] is False and s["collab_with"] == []
    bare = F.stats_from_media({"play_count": 5})
    assert bare["views"] == 5 and bare["likes"] is None and bare["creator"] is None and bare["posted"] is None
    assert bare["audio"]["kind"] is None and bare["account_type"] is None and bare["remixed"] is None
    assert F._count("1.2K") == 1200 and F._count("3M") == 3000000 and F._count(None) is None


def test_fetch_reel_media(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(F, "run_ytdlp", fake_ytdlp(seen))
    r = F.fetch_reel(URL, CODE, tmp_path)
    assert r["meta"]["creator"] == "adilet.fndr" and r["meta"]["shares"] == 32963 and r["raw"]["code"] == CODE
    assert r["file"].exists() and "--no-simulate" in seen[0] and "-f" in seen[0]
    r = F.fetch_reel(URL, CODE, tmp_path / "none", download=False)
    assert r["file"] is None and "--skip-download" in seen[1]
    assert not {"-f", "--no-simulate", "--merge-output-format", "-o"} & set(seen[1])
    assert r["meta"]["views"] == 1652790


def test_fetch_job_keeps_stats(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "_probe_duration", lambda p: 12.5)
    monkeypatch.setattr(F, "run_ytdlp", fake_ytdlp())
    jobs = tmp_path / "jobs"
    R.set_creator_followers("adilet.fndr", 210000, jobs)
    job = R.new_link_job(URL, CODE, jobs)
    out = R.fetch_job(job["id"], jobs, tmp_path / "input")
    m = out["meta"]
    assert m["share_rate"] == round(32963 / 1652790 * 1000, 1) and m["followers"] == 210000
    assert m["views_per_follower"] == round(1652790 / 210000, 2) and m["format"] == "auto" and m["url"] == URL
    assert len(out["stats_history"]) == 1 and out["stats_history"][0]["shares"] == 32963
    assert len(list((jobs / job["id"] / "instagram").glob("media-*.json"))) == 1
    assert "32,963 shares" in out["log"][-1]["text"]


def test_followers_apply(tmp_path):
    jobs = tmp_path / "jobs"
    ids = []
    for who in ("adilet.fndr", "adilet.fndr", "someone"):
        j = R.new_link_job(URL, "c", jobs)
        R._write_job(jobs, {**j, "meta": {**j["meta"], "creator": who, "views": 1000}})
        ids.append(j["id"])
    assert R.creator_followers("adilet.fndr", jobs) is None
    R.set_creator_followers("adilet.fndr", 500, jobs)
    assert R.creator_followers("adilet.fndr", jobs) == 500
    assert R.apply_followers("adilet.fndr", jobs) == 2
    metas = [json.loads((jobs / i / "job.json").read_text())["meta"] for i in ids]
    assert [(m.get("followers"), m.get("views_per_follower")) for m in metas] == [(500, 2.0), (500, 2.0), (None, None)]


def test_refresh_job(tmp_path, monkeypatch):
    jobs = tmp_path / "jobs"
    j = R.new_link_job(URL, CODE, jobs)
    old = {**j, "source": {"kind": "upload"}, "status": "done", "reel": "reel-x", "stats_history": [{"views": 1}],
           "meta": {"creator": "", "views": None, "format": "list", "url": URL + "?igsh=1"}}
    R._write_job(jobs, old)
    monkeypatch.setattr(F, "run_ytdlp", fake_ytdlp())
    calls = []
    monkeypatch.setattr(ledger, "load_rulebook", lambda *a, **k: {"reels": [{"id": "reel-x"}]})
    monkeypatch.setattr(ledger, "update_reel_info", lambda reel, **kw: calls.append((reel, kw)) or [])
    monkeypatch.setattr(db, "sync", lambda *a, **k: calls.append("sync"))
    out = R.refresh_job(j["id"], jobs)
    assert out["refreshing"] is False and not out.get("refresh_error")
    assert len(out["stats_history"]) == 2 and out["meta"]["creator"] == "adilet.fndr" and out["meta"]["format"] == "list"
    assert out["source"] == {"kind": "upload"}
    assert calls == [("reel-x", {"creator": "adilet.fndr", "views": 1652790}), "sync"]
    assert len(list((jobs / j["id"] / "instagram").glob("media-*.json"))) == 1
