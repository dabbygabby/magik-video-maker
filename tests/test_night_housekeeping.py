import json
import subprocess
from datetime import datetime
from pathlib import Path

from reelgen.night import housekeeping as hk

CID = "chan"
NOW = datetime(2026, 12, 13, 12, 0, 0)


def wj(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def mk(p: Path, n=10):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * n)


def setup(tmp_path, stories, date="2026-12-10", fin="2026-12-10T03:00:00", extra=None):
    deliver = tmp_path / "desk"
    wj(tmp_path / "library/night" / CID / "settings.json",
       {"channel": CID, "deliver_dir": str(deliver)})
    wj(tmp_path / "library/night" / CID / date / "night.json",
       {"channel": CID, "date": date, "finished_at": fin, "stories": stories, **(extra or {})})
    return deliver


def work(tmp_path, sid):
    w = tmp_path / "work" / f"{sid}-p1"
    mk(w / f"{sid}-p1.mp4")
    mk(w / f"{sid}-p1.instagram.mp4", 100)
    mk(w / "line_check/a.png", 5)
    mk(w / "night_frames/a.png", 5)
    mk(w / "qa/a.png", 5)
    mk(w / "composition/renders/r.mp4", 7)
    mk(w / "plan.json")
    mk(w / "voice/v.wav")
    mk(w / "composition/index.html")
    return w


def test_cleanup(tmp_path):
    w = work(tmp_path, "a")
    w2 = work(tmp_path, "b")
    w3 = work(tmp_path, "c")
    setup(tmp_path, [
        {"sid": "a", "status": "delivered", "finished_at": "2026-12-10T03:00:00"},
        {"sid": "b", "status": "running", "finished_at": "2026-12-10T03:00:00"},
        {"sid": "c", "status": "delivered", "finished_at": "2026-12-13T10:00:00"},
    ])
    dry = hk.cleanup(CID, tmp_path, NOW, dry=True)
    assert [s["sid"] for s in dry["stories"]] == ["a"]
    assert (w / "qa").exists()
    nj = tmp_path / "library/night" / CID / "2026-12-10/night.json"
    assert "cleaned_at" not in nj.read_text()
    res = hk.cleanup(CID, tmp_path, NOW)
    assert res["freed_bytes"] == 100 + 5 * 3 + 7
    assert not (w / "qa").exists() and not (w / "line_check").exists()
    assert not (w / "night_frames").exists() and not (w / "composition/renders").exists()
    assert not (w / "a-p1.instagram.mp4").exists()
    for keep in ["a-p1.mp4", "plan.json", "voice/v.wav", "composition/index.html"]:
        assert (w / keep).exists()
    assert (w2 / "qa").exists() and (w3 / "qa").exists()
    data = json.loads(nj.read_text())
    assert data["stories"][0]["cleaned_at"] and "cleaned_at" not in data["stories"][2]
    assert hk.cleanup(CID, tmp_path, NOW)["stories"] == []


def test_trash(tmp_path):
    stories = [
        {"sid": "a", "status": "delivered", "files": []},
        {"sid": "b", "status": "delivered", "files": []},
    ]
    deliver = setup(tmp_path, stories, date="2026-12-01")
    outside = tmp_path / "elsewhere/b.mp4"
    mk(outside)
    fa = deliver / "x/a.mp4"
    fb = deliver / "b.mp4"
    mk(fa)
    mk(fb)
    mk(deliver / "b.txt")
    nj = tmp_path / "library/night" / CID / "2026-12-01/night.json"
    d = json.loads(nj.read_text())
    d["stories"][0]["files"] = [str(fa)]
    d["stories"][1]["files"] = [str(fb), str(outside), str(deliver / "b.txt")]
    nj.write_text(json.dumps(d))
    wj(tmp_path / "library/night" / CID / "picks.json",
       {"nights": {"2026-12-01": {"picked": "b"}}})
    trash = tmp_path / "trash"
    mk(trash / "a.mp4")
    res = hk.trash_old_desktop(CID, tmp_path, NOW, trash_dir=trash)
    assert res["moved"] == [str(fa)] and not res["skipped"]
    assert (trash / "a (2).mp4").exists() and not fa.exists()
    assert fb.exists() and outside.exists()
    # now unpicked b: outside is skipped
    wj(tmp_path / "library/night" / CID / "picks.json", {"nights": {}})
    res = hk.trash_old_desktop(CID, tmp_path, NOW, trash_dir=trash)
    assert res["moved"] == [str(fb)] and res["skipped"] == [str(outside)]
    assert outside.exists() and (trash / "b.mp4").exists() and (deliver / "b.txt").exists()
    assert json.loads(nj.read_text())["stories"][1]["trashed"] == [str(fb)]


def test_trash_recent_untouched(tmp_path):
    deliver = setup(tmp_path, [{"sid": "a", "status": "delivered", "files": []}], date="2026-12-10")
    f = deliver / "a.mp4"
    mk(f)
    nj = tmp_path / "library/night" / CID / "2026-12-10/night.json"
    d = json.loads(nj.read_text())
    d["stories"][0]["files"] = [str(f)]
    nj.write_text(json.dumps(d))
    assert hk.trash_old_desktop(CID, tmp_path, NOW, trash_dir=tmp_path / "t")["moved"] == []
    assert f.exists()


def test_title_match():
    assert hk.posted_title_match("Barahvaan Haath!", "barahvaan haath") == 1.0
    assert hk.posted_title_match("abc", "xyz") == 0.0
    assert hk.posted_title_match("", "xyz") == 0.0
    assert hk.posted_title_match("बारहवां हाथ", "बारहवां हाथ") == 1.0


def stories2():
    return [
        {"sid": "a", "title": "Barahvaan Haath", "status": "delivered", "rank": 1, "score": 8,
         "verdicts": {"r1": "pass", "r2": "fail"}, "flags": ["loud"]},
        {"sid": "b", "title": "Kuldhara Ka Raaz", "status": "delivered", "rank": 2, "score": 7,
         "verdicts": {"r1": "fail", "r2": "fail"}},
        {"sid": "c", "title": "Gone", "status": "dropped", "why": "too long"},
    ]


def test_picks_posts(tmp_path):
    setup(tmp_path, stories2())
    wj(tmp_path / "performance" / CID / "posts.json",
       {"version": 1, "posts": [{"id": "1", "story": "b", "posted_at": "2026-12-11"}]})
    p = hk.read_picks(CID, tmp_path, NOW, youtube=[])
    e = p["nights"]["2026-12-10"]
    assert e["picked"] == "b" and e["how"] == "posts"
    assert e["judge_first"] == "a" and e["agree"] is False and e["candidates"] == ["a", "b"]
    assert (tmp_path / "library/night" / CID / "picks.json").exists()


def test_picks_youtube(tmp_path):
    setup(tmp_path, stories2())
    p = hk.read_picks(CID, tmp_path, NOW, youtube=[{"id": "z", "title": "Barahvaan Haath"}])
    e = p["nights"]["2026-12-10"]
    assert e["picked"] == "a" and e["how"] == "youtube" and e["agree"] is True


def test_picks_none(tmp_path):
    setup(tmp_path, stories2())
    e = hk.read_picks(CID, tmp_path, NOW, youtube=[])["nights"]["2026-12-10"]
    assert e["picked"] is None and e["agree"] is None


def test_youtube_titles(tmp_path):
    wj(tmp_path / "library/channels" / f"{CID}.json", {"accounts": {"youtube": "theredriverr"}})
    seen = {}

    def runner(cmd, **kw):
        seen["cmd"] = cmd
        out = json.dumps({"entries": [{"id": "abc", "title": "T1"}, {"id": "d"}]})
        return subprocess.CompletedProcess(cmd, 0, out, "")

    assert hk.youtube_titles(CID, tmp_path, runner=runner) == [
        {"id": "abc", "title": "T1"}, {"id": "d", "title": ""}]
    assert seen["cmd"][-1] == "https://www.youtube.com/@theredriverr/shorts"

    def boom(cmd, **kw):
        raise FileNotFoundError()

    assert hk.youtube_titles(CID, tmp_path, runner=boom) == []


def test_report(tmp_path):
    setup(tmp_path, stories2())
    txt = hk.report(CID, tmp_path, NOW)
    assert "Barahvaan Haath" in txt and "Kuldhara Ka Raaz" in txt
    assert "not posted yet" in txt and "too long" in txt and "loud" in txt
    wj(tmp_path / "library/night" / CID / "picks.json",
       {"nights": {"2026-12-10": {"picked": "a", "agree": True}}})
    txt = hk.report(CID, tmp_path, NOW)
    assert "[agree]" in txt and "r1: picked passed/other failed 1x" in txt
