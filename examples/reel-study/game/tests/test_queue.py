import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch as F  # noqa: E402
import ledger  # noqa: E402
import queue_worker as Q  # noqa: E402
import runner as R  # noqa: E402
from test_ledger import make_run, mkbook  # noqa: E402
from test_runner import Fake, env, play, run  # noqa: E402,F401

URL = "https://www.instagram.com/reel/AbC_123/"
INFO = {"channel": "maker.one", "uploader": "Maker One", "like_count": 100, "comment_count": 5,
        "upload_date": "20261018", "description": "secret caption", "duration": 12.5}


def good_ytdlp(info=None, page=None):
    def fake(args, timeout=300, cwd=None):
        out = Path(args[args.index("-o") + 1].replace("%(ext)s", "mp4"))
        out.write_bytes(b"video")
        if page and cwd:   # --write-pages saves Instagram's own media details in the working folder
            (Path(cwd) / "AbC_123_media_info.dump").write_text(page)
        return subprocess.CompletedProcess(args, 0, json.dumps(info or INFO), "")
    return fake


def bad_ytdlp(stderr):
    return lambda args, timeout=300, cwd=None: subprocess.CompletedProcess(args, 1, "", stderr)


def test_find_links():
    got = F.find_links("a https://www.instagram.com/reel/AAA111/?igsh=x b https://www.instagram.com/reels/BBB222 "
                       "c https://instagram.com/p/CCC333/ d https://www.instagram.com/reel/AAA111/ "
                       "e https://youtube.com/watch?v=zzz f junk")
    assert got == [(f"https://www.instagram.com/reel/{c}/", c) for c in ("AAA111", "BBB222", "CCC333")]


def test_fetch_reel(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", good_ytdlp())
    r = F.fetch_reel(URL, "AbC_123", tmp_path)
    assert r["file"] == tmp_path / "ig-AbC_123.mp4" and r["file"].exists()
    assert r["meta"] == {"creator": "maker.one", "creator_name": "Maker One", "views": None, "likes": 100,
                         "comments": 5, "shares": None, "posted": "2026-10-18", "caption": "secret caption",
                         "url": URL, "duration": 12.5}
    monkeypatch.setattr(F, "run_ytdlp", good_ytdlp(page='{"items": [{"play_count": 1652776, "ig_play_count": '
                                                        '1652776, "reshare_count": 32963, "like_count": 100}]}'))
    r = F.fetch_reel(URL, "AbC_123", tmp_path)
    assert r["meta"]["views"] == 1652776 and r["meta"]["shares"] == 32963
    monkeypatch.setattr(F, "run_ytdlp", bad_ytdlp("ERROR: login required to view this"))
    with pytest.raises(F.FetchError, match="log in to Instagram in Edge"):
        F.fetch_reel(URL, "x", tmp_path)
    monkeypatch.setattr(F, "run_ytdlp", bad_ytdlp("ERROR: No video formats found!"))
    with pytest.raises(F.FetchError, match="photo post"):
        F.fetch_reel(URL, "x", tmp_path)


def test_fetch_job(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "_probe_duration", lambda p: 12.5)
    monkeypatch.setattr(F, "run_ytdlp", good_ytdlp())
    jobs = tmp_path / "jobs"
    job = R.new_link_job(URL, "AbC_123", jobs)
    assert job["status"] == "queued" and job["video"] is None and job["source"]["kind"] == "link"
    assert job["stages"][0]["key"] == "fetch" and job["stages"][0]["status"] == "pending"
    out = R.fetch_job(job["id"], jobs, tmp_path / "input")
    assert out["status"] == "waiting" and out["video"]["file"] == "input/ig-AbC_123.mp4"
    assert out["estimate"]["rounds"] > 0 and out["stages"][0]["status"] == "done"
    assert out["meta"]["caption"] == "secret caption" and out["meta"]["format"] == "auto"
    assert out["meta"]["creator"] == "maker.one" and out["meta"]["views"] is None
    assert "Downloaded: @maker.one, 100 likes, 5 comments, 0:12" in out["log"][-1]["text"]
    monkeypatch.setattr(F, "run_ytdlp", bad_ytdlp("ERROR: this is private"))
    bad = R.new_link_job(URL, "Zzz", jobs)
    out = R.fetch_job(bad["id"], jobs, tmp_path / "input")
    assert out["status"] == "failed" and "log in to Instagram" in out["error"]
    assert json.loads((jobs / bad["id"] / "job.json").read_text())["status"] == "failed"


def test_auto_format_and_caption_stays_out(env, monkeypatch):
    class Briefer(Fake):
        def __call__(self, blocks, schema):
            res = super().__call__(blocks, schema)
            if "subject" in schema["properties"]:
                res["data"]["format"] = "talking-head numbered list"
            return res
    fake = Briefer()
    job = R.new_link_job(URL, "AbC_123", env["jobs"])
    jid = job["id"]
    monkeypatch.setattr(R, "_probe_duration", lambda p: 5.2)
    monkeypatch.setattr(F, "run_ytdlp", lambda args, timeout=300, cwd=None: (
        env["video"].replace(env["root"] / "input" / "ig-AbC_123.mp4"),
        subprocess.CompletedProcess(args, 0, json.dumps(INFO), ""))[1])
    play(env, monkeypatch, fake, job_id=jid)
    done = run(env, jid)
    assert done["status"] == "done" and done["meta"]["format"] == "list"
    assert any("Format: list (the note-taker called it: talking-head numbered list;" in e["text"]
               for e in done["log"])
    book = json.loads(env["rulebook"].read_text())
    assert book["reels"][-1]["format"] == "list"
    assert fake.calls and not any("secret caption" in t for _, t in fake.calls)


def test_queue_tick(tmp_path, monkeypatch):
    jobs = tmp_path / "jobs"
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(Q, "_fetching", {})
    monkeypatch.setattr(Q, "_playing", {})
    monkeypatch.setattr(Q, "JOBS", jobs)
    ids = []
    for code in "abc":
        ids.append(R.new_link_job(f"https://www.instagram.com/reel/{code}/", code, jobs)["id"])
        (jobs / ids[-1] / "job.json").write_text(json.dumps(
            {**json.loads((jobs / ids[-1] / "job.json").read_text()), "created": f"2026-11-21T09:00:0{len(ids)}"}))
    # ids[0] and ids[1] become waiting, ids[2] stays queued
    for i in ids[:2]:
        d = json.loads((jobs / i / "job.json").read_text())
        d["status"] = "waiting"
        (jobs / i / "job.json").write_text(json.dumps(d))
    # one more queued job and one more waiting one: two queued + (waiting x2)
    extra = R.new_link_job("https://www.instagram.com/reel/d/", "d", jobs)["id"]
    fetched, spawned = [], []

    class Proc:
        alive = True

        def poll(self):
            return None if self.alive else 0
    procs = []

    def fake_spawn(job_id, jobs=jobs):
        spawned.append(job_id)
        procs.append(Proc())
        return procs[-1]
    monkeypatch.setattr(Q, "spawn_runner", fake_spawn)
    monkeypatch.setattr(Q, "fetch_one", lambda job_id, jobs=jobs: fetched.append(job_id))
    did = Q.tick(jobs, tmp_path / "runs")
    for t in list(Q._fetching.values()):
        t.join()
    assert sorted(did["fetch"]) == sorted([ids[2], extra]) and sorted(fetched) == sorted([ids[2], extra])
    assert did["play"] == ids[0] and spawned == [ids[0]]
    # the first is still playing: nothing new is spawned
    did = Q.tick(jobs, tmp_path / "runs")
    assert did["play"] is None and spawned == [ids[0]]
    # it ends: the next oldest waiting job plays
    d = json.loads((jobs / ids[0] / "job.json").read_text())
    d["status"] = "done"
    (jobs / ids[0] / "job.json").write_text(json.dumps(d))
    procs[0].alive = False
    did = Q.tick(jobs, tmp_path / "runs")
    assert did["play"] == ids[1] and spawned == [ids[0], ids[1]]
    assert Q.worker_running(jobs) is None


def test_update_reel_info(tmp_path):
    run_dir = make_run(tmp_path)
    rb, _ = mkbook(tmp_path, [{"id": "E01", "statement": "one"}, {"id": "E02", "statement": "two"}], version=1)
    ledger.score_reel(run_dir, rb, fmt="list", today="2026-11-21")
    b = ledger.load_rulebook(rb)
    b["entries"][0]["win_creators"] = ["amy"]
    ledger.save_rulebook(b, rb)
    warn = ledger.update_reel_info("reel-001", creator="Maker One", views=777, url="u2", rulebook_path=rb,
                                   runs=tmp_path / "runs")
    assert isinstance(warn, list)
    b = ledger.load_rulebook(rb)
    assert b["entries"][0]["win_creators"] == ["maker one"]
    assert b["reels"][0]["creator"] == "Maker One" and b["reels"][0]["views"] == 777
    vault = json.loads((run_dir / "vault" / "reel.json").read_text())
    assert vault["creator"] == "Maker One" and vault["views"] == 777 and vault["url"] == "u2"
    assert "Creator: Maker One. Views: 777. " in (run_dir / "report.md").read_text()
    with pytest.raises(SystemExit):
        ledger.update_reel_info("reel-009", creator="x", rulebook_path=rb, runs=tmp_path / "runs")
