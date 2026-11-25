import json
import subprocess

import pytest

import comments as C
import fetch as F

URL = "https://www.youtube.com/shorts/oY_DNaHKZgo"
RAW = {"id": "oY_DNaHKZgo", "title": "Bhoot", "view_count": 900, "comment_count": 5, "comments": [
    {"id": "a", "text": " first ", "like_count": 5, "parent": "root", "author": "Bob", "is_pinned": True},
    {"id": "b", "text": "reply", "like_count": 99, "parent": "a"},
    {"id": "c", "text": "top", "like_count": 50, "parent": "root", "author_is_uploader": True},
    {"id": "d", "text": "nolikes"}]}


def fake_run(payload=RAW, code=0, err=""):
    def run(args, timeout=300, cwd=None):
        run.args = args
        return subprocess.CompletedProcess([], code, json.dumps(payload), err)
    return run


def test_fetch_mapping(monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", fake_run())
    got, info = C.fetch(URL, n=2)
    assert [c["id"] for c in got] == ["c", "a"] and got[0]["by_creator"] and got[1]["pinned"]
    assert got[1]["text"] == "first" and all("author" not in c for c in got)
    assert info == {"title": "Bhoot", "views": 900, "url": URL, "comment_count": 5}
    all_ = C.fetch(URL)[0]
    assert [c["id"] for c in all_] == ["c", "a", "d"] and all_[2]["likes"] is None


def test_fetch_error(monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", fake_run(code=1, err="Sign in to confirm you are not a bot"))
    with pytest.raises(F.FetchError, match="not a bot"):
        C.fetch(URL)


def cs(n):
    return [{"id": f"id{i}", "text": f"t{i}", "likes": 10 - i, "pinned": False, "by_creator": False} for i in range(n)]


def test_sort_missing_and_out_of_range():
    seen = []

    def call(blocks, schema, model=None):
        seen.append((blocks, model))
        return {"data": {"comments": [{"i": 1, "why": "praise"}, {"i": 9, "why": "part_2"}, {"i": 2, "why": "bogus"}],
                         "summary": " Because. ", "asks": ["a"] * 7}, "model": "m", "cost_usd": 0.5}
    r = C.sort(cs(3), "T", call=call)
    assert r["why"] == {"id0": "praise", "id1": "other", "id2": "other"} and r["summary"] == "Because."
    assert len(r["asks"]) == 5 and seen[0][1] == C.MODEL and "[1] (10) t0" in seen[0][0][0]["text"]


def test_sort_no_comments_no_call():
    def boom(*a, **k):
        raise AssertionError("called")
    r = C.sort([], call=boom)
    assert r["summary"] == "No comments were read." and r["asks"] == [] and r["why"] == {}


def test_build():
    got = cs(4)
    d = C.build({"platform": "youtube"}, got, {"why": {"id0": "praise", "id1": "praise", "id2": "part_2"}, "summary": "s",
                                               "asks": ["x"]}, "now")
    assert d["count"] == 4 and d["why_counts"]["praise"] == 2 and d["why_counts"]["other"] == 1
    assert d["why_share"]["praise"] == 0.5 and set(d["why_share"]) == set(C.WHY)
    assert d["top"]["praise"] == ["id0", "id1"] and d["top"]["own_story"] == []
    assert d["comments"][3]["why"] == "other"


def patch_all(monkeypatch):
    monkeypatch.setattr(F, "run_ytdlp", fake_run())
    monkeypatch.setattr(C, "CALL", lambda blocks, schema, model=None: {
        "data": {"comments": [{"i": 1, "why": "praise"}], "summary": "s", "asks": []}, "model": "m", "cost_usd": 0.1})


def test_make_and_skip(tmp_path, monkeypatch):
    patch_all(monkeypatch)
    dest = tmp_path / "x" / "c.json"
    d = C.make(URL, dest)
    assert json.loads(dest.read_text())["count"] == 3 and d["why_counts"]["praise"] == 1
    monkeypatch.setattr(F, "run_ytdlp", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched again")))
    assert C.make(URL, dest)["count"] == 3


def test_for_reel_prefetched(tmp_path, monkeypatch):
    pre = tmp_path / "pre.json"
    pre.write_text(json.dumps({"count": 7}))
    monkeypatch.setattr(F, "run_ytdlp", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    dest = tmp_path / "runs" / "c.json"
    assert C.for_reel(URL, dest, prefetched=str(pre))["count"] == 7 and dest.is_file()


def test_cli_status(tmp_path, monkeypatch):
    out = tmp_path / "c.json"
    monkeypatch.setattr(F, "run_ytdlp", fake_run(code=1, err="Video unavailable"))
    assert C.main(["fetch", URL, "--out", str(out)]) == 1
    st = json.loads((tmp_path / "c.json.status.json").read_text())
    assert st["state"] == "failed" and "removed" in st["error"]
    patch_all(monkeypatch)
    assert C.main(["fetch", URL, "--out", str(out), "--force"]) == 0
    assert not (tmp_path / "c.json.status.json").exists() and out.is_file()
