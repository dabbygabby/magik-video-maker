"""service.py's finder section: channel views, the shortlist, run, approve, reject and comments, against a fake finder
(no network, no processes)."""
from __future__ import annotations

import json
import os
import re
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import service  # noqa: E402

DEAD = 999999


def _cand(cid, platform="youtube", status="new", **kw):
    return {"id": cid, "platform": platform, "url": f"https://x/{cid}", "title": cid, "status": status,
            "thumbnail": f"https://img/{cid}.jpg", **kw}


@pytest.fixture
def env(monkeypatch, tmp_path):
    state = {"updated_at": "2026-11-26T10:00:00",
             "last_run": {"found": 3},
             "candidates": [_cand("yt-aaaaaaaaaaa"), _cand("ig-bbbbbbbbbbb", "instagram"),
                            _cand("yt-ccccccccccc", status="approved"), _cand("yt-ddddddddddd", status="rejected")],
             "screened_out": {f"yt-s{i:010d}": {"why": ["long"], "title": f"t{i}", "url": "u",
                                                "at": f"2026-11-{(i % 28) + 1:02d}T00:00:00"} for i in range(320)}}
    frames = set()
    calls = types.SimpleNamespace(spawned=[], comments=[], worker=0, approve=None, reject=None, run_status=None)

    def comments_path(cid, cand, finder_dir=None):
        return tmp_path / cid / "comments" / f"{cand}.json"

    fake = types.SimpleNamespace(
        FINDER=tmp_path,
        CHANNEL_RE=re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$"), CAND_RE=re.compile(r"^(yt|ig)-[A-Za-z0-9_-]{5,40}$"),
        load_channels=lambda: [{"id": "red", "name": "Red", "language": "hinglish", "genre": "horror",
                                "defaults": {"production": "animation"}}, {"id": "plain"}],
        channel=lambda cid: {"id": cid, "name": "Red"} if cid in ("red", "plain") else None,
        settings_of=lambda ch: {"search_words": ["a"], "seed_instagram": [], "seed_youtube": [], "weekly_cap": 10,
                                "extra": 1},
        research_profile=lambda: {"ready": False, "folder": None, "name": None, "why": "no"},
        load_state=lambda cid, finder_dir=None: state,
        week=lambda st, s: {"start": "2026-11-23", "used": 1, "cap": 10, "left": 9},
        run_status=lambda cid, finder_dir=None: calls.run_status,
        approve=lambda cid, ids, jobs=None, finder_dir=None: calls.approve,
        reject=lambda cid, ids, undo=False, finder_dir=None: {"changed": ids if not undo else []},
        frame_path=lambda cid, cand, n, finder_dir=None: tmp_path / "f.jpg" if (cand, n) in frames else None,
        comments_path=comments_path)
    monkeypatch.setattr(service, "_finder", lambda: fake)
    monkeypatch.setattr(service, "FINDER_DIR", tmp_path)
    monkeypatch.setattr(service, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(service, "spawn_finder", lambda cid: calls.spawned.append(cid) or 4242)
    monkeypatch.setattr(service, "spawn_comments", lambda cid, c, url: calls.comments.append((c, url)) or 1)
    monkeypatch.setattr(service, "ensure_worker", lambda: setattr(calls, "worker", calls.worker + 1))
    return types.SimpleNamespace(state=state, frames=frames, calls=calls, tmp=tmp_path, comments_path=comments_path)


def test_channel_view_shape(env):
    out = service.finder_channels()
    red, plain = out
    assert red["id"] == "red" and red["name"] == "Red" and red["production"] == "animation"
    assert set(red["settings"]) == {"search_words", "seed_instagram", "seed_youtube", "weekly_cap"}
    assert red["counts"] == {"new": 2, "approved": 1, "rejected": 1, "screened_out": 320}
    assert red["week"]["left"] == 9 and red["last_run"] == {"found": 3} and red["run"] is None
    assert red["research"]["ready"] is False and red["updated_at"] == "2026-11-26T10:00:00"
    assert plain["name"] == "plain" and plain["production"] is None


def test_candidates_comment_states_and_thumbs(env):
    cp = env.comments_path
    # yt-a: fetching (alive pid); yt-c: failed (dead pid); yt-d: done
    pa, pc, pd = (cp("red", c) for c in ("yt-aaaaaaaaaaa", "yt-ccccccccccc", "yt-ddddddddddd"))
    for p in (pa, pc, pd):
        p.parent.mkdir(parents=True, exist_ok=True)
    pa.with_name(pa.name + ".status.json").write_text(json.dumps({"state": "fetching", "pid": os.getpid()}))
    pc.with_name(pc.name + ".status.json").write_text(json.dumps({"state": "fetching", "pid": DEAD}))
    pd.write_text(json.dumps({"count": 5, "why_counts": {"praise": 5}, "summary": "s"}))
    env.frames.add(("yt-aaaaaaaaaaa", 2))
    out = service.finder_candidates("red")
    by = {c["id"]: c for c in out["candidates"]}
    assert by["yt-aaaaaaaaaaa"]["comments_state"] == "fetching"
    assert by["yt-ccccccccccc"]["comments_state"] == "failed"
    assert by["ig-bbbbbbbbbbb"]["comments_state"] == "none" and by["ig-bbbbbbbbbbb"]["comments_summary"] is None
    assert by["yt-ddddddddddd"]["comments_state"] == "done"
    assert by["yt-ddddddddddd"]["comments_summary"] == {"count": 5, "why_counts": {"praise": 5}, "summary": "s"}
    assert by["yt-aaaaaaaaaaa"]["thumb_url"] == "/api/reel-study/finder/red/frames/yt-aaaaaaaaaaa/2"
    assert by["ig-bbbbbbbbbbb"]["thumb_url"] == "https://img/ig-bbbbbbbbbbb.jpg"
    assert out["channel"]["id"] == "red"


def test_screened_out_newest_first_and_capped(env):
    so = service.finder_candidates("red")["screened_out"]
    assert len(so) == 300
    ats = [x["at"] for x in so]
    assert ats == sorted(ats, reverse=True)
    assert set(so[0]) == {"id", "title", "url", "why", "at"}


def test_unknown_channel_is_404(env):
    for fn in (service.finder_candidates, service.finder_run):
        with pytest.raises(service.ApiError) as e:
            fn("nope")
        assert e.value.status == 404
    with pytest.raises(service.ApiError):
        service.finder_candidates("../etc")


def test_run_409_when_running_else_spawns(env):
    env.calls.run_status = {"state": "running", "pid": 1}
    with pytest.raises(service.ApiError) as e:
        service.finder_run("red")
    assert e.value.status == 409 and env.calls.spawned == []
    env.calls.run_status = None
    service.finder_run("red")
    assert env.calls.spawned == ["red"]
    run = json.loads((env.tmp / "red" / "run.json").read_text())
    assert run["state"] == "running" and run["pid"] == 4242


def test_approve_validates_and_spawns_comments_only_where_needed(env):
    for bad in ([], "x", [1], ["a"] * 51):
        with pytest.raises(service.ApiError) as e:
            service.finder_approve("red", bad)
        assert e.value.status == 400
    env.calls.approve = {"approved": [{"id": "yt-aaaaaaaaaaa", "job_id": "j1"}, {"id": "ig-bbbbbbbbbbb", "job_id": "j2"},
                                      {"id": "yt-ddddddddddd", "job_id": "j3"}], "skipped": [], "week": {}}
    done = env.comments_path("red", "yt-ddddddddddd")
    done.parent.mkdir(parents=True)
    done.write_text("{}")
    out = service.finder_approve("red", ["yt-aaaaaaaaaaa", "ig-bbbbbbbbbbb", "yt-ddddddddddd"])
    assert out is env.calls.approve
    assert env.calls.comments == [("yt-aaaaaaaaaaa", "https://x/yt-aaaaaaaaaaa")]
    assert env.calls.worker == 1


def test_approve_nothing_does_not_wake_the_worker(env):
    env.calls.approve = {"approved": [], "skipped": [{"id": "yt-aaaaaaaaaaa", "why": "cap"}], "week": {}}
    service.finder_approve("red", ["yt-aaaaaaaaaaa"])
    assert env.calls.worker == 0 and env.calls.comments == []


def test_reject_and_undo(env):
    assert service.finder_reject("red", ["yt-aaaaaaaaaaa"]) == {"changed": ["yt-aaaaaaaaaaa"]}
    assert service.finder_reject("red", ["yt-aaaaaaaaaaa"], undo=True) == {"changed": []}


def test_fetch_comments_rules(env):
    with pytest.raises(service.ApiError) as e:
        service.finder_fetch_comments("red", "ig-bbbbbbbbbbb")
    assert e.value.status == 400
    with pytest.raises(service.ApiError) as e:
        service.finder_fetch_comments("red", "yt-zzzzzzzzzzz")
    assert e.value.status == 404
    p = env.comments_path("red", "yt-aaaaaaaaaaa")
    p.parent.mkdir(parents=True)
    p.with_name(p.name + ".status.json").write_text(json.dumps({"state": "fetching", "pid": os.getpid()}))
    with pytest.raises(service.ApiError) as e:
        service.finder_fetch_comments("red", "yt-aaaaaaaaaaa")
    assert e.value.status == 409
    p.with_name(p.name + ".status.json").unlink()
    assert service.finder_fetch_comments("red", "yt-aaaaaaaaaaa") == {"state": "fetching"}
    assert env.calls.comments == [("yt-aaaaaaaaaaa", "https://x/yt-aaaaaaaaaaa")]


def test_comments_and_frames(env):
    with pytest.raises(service.ApiError) as e:
        service.finder_comments("red", "yt-aaaaaaaaaaa")
    assert e.value.status == 404
    p = env.comments_path("red", "yt-aaaaaaaaaaa")
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"count": 2}))
    assert service.finder_comments("red", "yt-aaaaaaaaaaa") == {"count": 2}
    env.frames.add(("yt-aaaaaaaaaaa", 1))
    assert service.finder_frame("red", "yt-aaaaaaaaaaa", 1) == env.tmp / "f.jpg"
    assert service.finder_frame("red", "yt-aaaaaaaaaaa", 2) is None
    assert service.finder_frame("red", "yt-aaaaaaaaaaa", 9) is None


def test_connect_rebuilds_when_genre_column_missing(monkeypatch, tmp_path):
    dbf = tmp_path / "game.db"
    dbf.write_text("x")
    synced = []
    fake = types.SimpleNamespace(has_column=lambda p, t, c: False, connect=lambda p: "con")
    monkeypatch.setattr(service, "db", fake)
    monkeypatch.setattr(service, "DB", dbf)
    monkeypatch.setattr(service, "sync", lambda: synced.append(1))
    assert service.connect() == "con" and synced == [1]
    fake.has_column = lambda p, t, c: True
    assert service.connect() == "con" and synced == [1]
