"""Scoreboard numbers (board.py) and the one-off import of existing reads (backfill.py)."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

import pytest

from reelgen.scoreboard import backfill, board as sb, store

CID = "chan-a"


@pytest.fixture()
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(tmp_path))
    ch = tmp_path / "library" / "channels"
    ch.mkdir(parents=True)
    (ch / f"{CID}.json").write_text(json.dumps({"id": CID, "name": "Chan A", "genre": "horror"}))
    return tmp_path


def _story(root: Path, sid: str, **fields) -> None:
    d = root / "work" / sid
    d.mkdir(parents=True)
    (d / "story.json").write_text(json.dumps({"title": sid.title(), "channel": CID, **fields}))


def _ig(read_at: str, reels: list[dict]) -> None:
    rid = store.new_read_id(datetime.fromisoformat(read_at), set())
    store.save_ig_read(CID, {"id": rid, "channel": CID, "via": "backfill", "source": {"name": rid},
                             "recorded_at": read_at, "read_at": read_at, "reels": reels})


def _reel(post: str, viewers: int, shares: int, **kw) -> dict:
    return {"key": "r1", "post": post, "views": viewers + 100, "viewers": viewers, "shares": shares, "comments": 0,
            "saves": 0, "reposts": 0, "follows": 0, **kw}


# ------------------------------------------------------------------------------------------------------ the maths


def test_per_1k_and_lower_bound():
    assert sb.per_1k(2, 1341) == 1.49
    assert sb.per_1k(None, 10) is None and sb.per_1k(3, 0) is None
    assert sb.lower_per_1k(0, 1000) == 0.0
    assert sb.lower_per_1k(None, 1000) is None
    assert sb.lower_per_1k(6, 2140) == pytest.approx(1.47, abs=0.02)
    assert 0 <= sb.lower_per_1k(2, 1341) < sb.per_1k(2, 1341)


def test_verdict_states():
    assert sb.verdict(5, 2000, 1.0, None, "sends")["state"] == "no_bar"
    few = sb.verdict(5, 320, 1.0, 3.0, "sends")
    assert few["state"] == "few" and "320 viewers" in few["text"]
    assert sb.verdict(20, 2000, 1.0, 3.0, "sends")["state"] == "beats"        # 10 per 1k, bound well above base
    assert sb.verdict(7, 2000, 3.4, 3.0, "sends")["state"] == "maybe"         # 3.5 per 1k but bound below base
    assert sb.verdict(4, 2000, 1.0, 3.0, "sends")["state"] == "better"        # 2.0
    assert sb.verdict(1, 2000, 1.0, 3.0, "sends")["state"] == "no"            # 0.5
    t = sb.verdict(6, 2140, 1.3, 3.9, "sends")["text"]
    assert "6 sends from 2,140 viewers: 2.8 per 1,000" in t and "The bar is 3.9" in t and "it was 1.3" in t


# ------------------------------------------------------------------------------------------------------- the board


def _setup_board(root: Path) -> None:
    _story(root, "spot", format="story", mechanic="spot_it")
    store.save_settings(CID, {"test": {"started": "2026-11-26"}})
    for pid, title, at in (("b1", "Before one", "2026-11-20T10:00:00"), ("b2", "Before two", "2026-11-21T10:00:00"),
                           ("t1", "Test one", "2026-11-27T10:00:00"), ("t2", "Test two", "2026-11-28T10:00:00"),
                           ("t3", "Test three", None)):
        post = {"id": pid, "title": title, "posted_at": at}
        if pid == "t2":
            post["story"] = "spot"
        if pid == "t1":
            post["format"] = "list"
        store.create_post(CID, post)
    store.update_post(CID, "t1", {"youtube": {"id": "AAAAAAAAAAA"}})
    _ig("2026-11-29T08:00:00", [
        _reel("b1", 1000, 1, curve=[[0, 100], [50, 30], [60, 20]], length_s=60, avg_watch_s=15,
              rates={"skip": {"pct": 30.0, "label": "lower"}}),
        _reel("b2", 2000, 2),
        _reel("t1", 2000, 40, length_s=50, curve=[[0, 100], [39, 40], [45, 33], [50, 30]], avg_watch_s=25,
              rates={"skip": {"pct": 20.0, "label": "lower"}}, comments=3),
        _reel("t2", 300, 2),
        {**_reel(None, 500, 9), "key": "r5"},
    ])


def test_board_rows_targets_and_posts(root):
    _setup_board(root)
    # older read of t1 must not win over the newer one
    _ig("2026-11-28T08:00:00", [_reel("t1", 800, 1)])
    b = sb.board(CID)

    assert b["channel"]["name"] == "Chan A" and b["channel"]["genre"] == "horror"
    assert b["channel"]["posts"] == 5 and b["channel"]["last_ig_read"] == "2026-11-29T08:00:00"
    base = b["bar"]["live_baseline"]
    assert base["reels"] == 2 and base["viewers"] == 3000 and base["counts"]["sends"] == 3
    assert base["per_1k"]["sends"] == 1.0 and set(base["posts"]) == {"b1", "b2"}
    assert b["bar"]["baseline"] is None
    assert b["bar"]["targets"]["sends"] == 3.0
    assert b["bar"]["targets"]["comments"] == 1.0                    # floor: the baseline comment rate is 0

    ids = [p["id"] for p in b["posts"]]
    assert ids == ["t2", "t1", "b2", "b1", "t3"]                     # newest first, undated last
    t1 = next(p for p in b["posts"] if p["id"] == "t1")
    assert t1["ig"]["viewers"] == 2000 and t1["ig"]["read_id"] == "2026-11-29_080000"
    assert [h["viewers"] for h in t1["ig_history"]] == [800, 2000]   # oldest first
    assert t1["ig"]["per_1k"]["sends"] == 20.0
    assert t1["ig"]["end_pct"] == 31.5 and t1["ig"]["end_t"] == 47.5   # at 95 % of the length
    assert t1["ig"]["watched_pct"] == 50.0 and t1["ig"]["skip_pct"] == 20.0
    assert t1["format_from"] == "post" and t1["group"] == "list"
    t2 = next(p for p in b["posts"] if p["id"] == "t2")
    assert (t2["format_from"], t2["mechanic"], t2["group"], t2["group_label"]) == ("story", "spot_it", "spot_it", "Spot it")
    t3 = next(p for p in b["posts"] if p["id"] == "t3")
    assert (t3["format_from"], t3["format"], t3["ig"]) == ("default", "story", None)
    assert next(p for p in b["posts"] if p["id"] == "b1")["before_test"] is True

    rows = b["formats"]
    assert [r["key"] for r in rows] == ["before", "list", "spot_it", "story"]
    assert rows[0]["label"] == "Before the test" and rows[0]["verdicts"]["sends"]["state"] == "baseline"
    assert rows[1]["verdicts"]["sends"]["state"] == "beats" and rows[1]["verdicts"]["comments"]["state"] == "beats"
    assert rows[2]["verdicts"]["sends"]["state"] == "few"            # 300 viewers
    assert rows[3]["reels"] == 1 and rows[3]["viewers"] == 0 and rows[3]["per_1k"]["sends"] is None
    assert b["reads"]["instagram"][0]["unlinked"] == 1 and len(b["reads"]["instagram"]) == 2
    assert [s["id"] for s in b["stories"]] == ["spot"]


def test_end_pct_needs_a_late_point(root):
    store.create_post(CID, {"id": "p", "title": "P"})
    _ig("2026-11-29T08:00:00", [_reel("p", 1000, 1, length_s=60, curve=[[0, 100], [30, 40]])])
    assert sb.board(CID)["posts"][0]["ig"]["end_pct"] is None


def test_youtube_numbers_and_end_pct(root):
    store.create_post(CID, {"id": "p", "title": "P", "youtube": {"id": "AAAAAAAAAAA"}})
    mk = lambda rid, at, views: store.save_yt_read(CID, {   # noqa: E731
        "id": rid, "channel": CID, "read_at": at, "via": "backfill",
        "videos": [{"id": "AAAAAAAAAAA", "title": "x", "published_at": "2026-11-18T10:00:00", "views": views,
                    "shares": 3, "likes": 10, "stayed_pct": 50.0, "curve": list(range(100))}]})
    mk("2026-11-27_100000", "2026-11-27T10:00:00", 500)
    mk("2026-11-28_100000", "2026-11-28T10:00:00", 1000)
    b = sb.board(CID)
    p = b["posts"][0]
    assert p["yt"]["views"] == 1000 and p["yt"]["end_pct"] == 95 and p["yt"]["per_1k"]["shares"] == 3.0
    assert [h["views"] for h in p["yt_history"]] == [500, 1000]
    assert p["posted_at"] == "2026-11-18T10:00:00"                   # from YouTube when nothing else is known
    assert b["youtube_videos"][0]["post"] == "p"


def test_set_bar_freezes_baseline(root):
    _setup_board(root)
    b = sb.set_bar(CID)
    frozen = b["bar"]["baseline"]
    assert frozen["per_1k"]["sends"] == 1.0 and b["bar"]["set_at"]
    assert store.settings(CID)["test"]["started"] == "2026-11-26"
    # a later read of a before-test post changes the live baseline but not the frozen one
    _ig("2026-12-01T08:00:00", [_reel("b1", 1000, 30)])
    b2 = sb.board(CID)
    assert b2["bar"]["baseline"] == frozen
    assert b2["bar"]["live_baseline"]["per_1k"]["sends"] > 1.0
    assert b2["bar"]["targets"]["sends"] == 3.0


def test_set_bar_with_cutoff_and_without_numbers(root):
    store.create_post(CID, {"id": "p", "title": "P", "posted_at": "2026-11-20T10:00:00"})
    with pytest.raises(ValueError, match="no Instagram numbers"):
        sb.set_bar(CID)
    _ig("2026-11-29T08:00:00", [_reel("p", 1000, 2)])
    b = sb.set_bar(CID, "2026-11-25")
    assert b["settings"]["test"]["started"] == "2026-11-25" and b["bar"]["baseline"]["reels"] == 1
    with pytest.raises(ValueError):
        sb.set_bar(CID, "2026-11-19")                                # the post is after the cut-off: no baseline


def test_no_test_started_everything_is_baseline(root):
    store.create_post(CID, {"id": "p", "title": "P"})
    _ig("2026-11-29T08:00:00", [_reel("p", 1000, 2)])
    b = sb.board(CID)
    assert b["posts"][0]["before_test"] is True and [r["key"] for r in b["formats"]] == ["before"]


# ----------------------------------------------------------------------------------------------------- backfill


def _w(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))


def _synthetic(root: Path) -> None:
    perf = root / "performance"
    trr = perf / "theredriverr"
    pts = [[0.0, 100.0], [1.0, 80.0], [2.0, 70.0]]
    _w(trr / "2026-11-25" / "instagram.json", {"_about": "a", "videos": [
        {"key": "jungle-p1", "length_s": 65.5, "card": "(none: 'x')", "views": 177, "viewers": 148, "avg_s": 11,
         "follows": 0, "skip": 45.0, "skip_vs": "", "share_rate": 0.7, "likes": 6, "comments": 0, "reposts": 4,
         "shares": 1, "saves": 6, "profile_visits": None, "sources": {"reels": 60.1}, "followers_pct": 6.4,
         "ages": {"13-17": 19.9}, "points": pts},
        {"key": "nainital-p2", "length_s": 77.4, "card": "AUR KOI GUEST NAHI THA", "views": 900, "viewers": 800,
         "avg_s": 20, "skip": 31.0, "skip_vs": "lower (partly hidden)", "shares": 3, "points": pts}]})
    _w(trr / "2026-11-25" / "youtube.json", {"_about": "y", "videos": [
        {"key": "jungle-p1", "id": "5Dl3xhXnfpQ", "title": "t", "published": "2026-11-18 20:26", "length_s": 65.5,
         "views": 876, "engaged_views": 414, "likes": 13, "comments": 2, "subs": 0, "shares": 0, "vtr": 51.17,
         "avg_view_s": 25.0, "avg_pct": 37.9, "curve": [1.0] * 100, "rel": [0.0] * 100},
        {"key": "nainital-p2", "id": "OxNE-QFVUVk", "title": "t2", "published": "2026-11-19 20:04", "length_s": 77.4,
         "views": 1098, "vtr": 56.0}]})
    ch = {"key": "chalawa-ig", "length_s": 63.87, "points": pts, "views": 628, "viewers": 238, "skip": 16.1,
          "skip_vs": "Lower (better)", "avg_view_s": 17, "shares": 0, "saves": 2, "tooltips": {"3": 66},
          "_read": "r1"}
    _w(trr / "2026-11-25-chalawa" / "instagram.json", {"videos": [ch]})
    _w(trr / "2026-11-25-chalawa" / "read2" / "instagram.json",
       {"videos": [{**ch, "key": "chalawa-ig-1323", "views": 1355, "viewers": 942, "points": None,
                    "tooltips": {"3": 63}}]})
    _w(trr / "2026-11-25-chalawa" / "youtube.json", {"id": "UV3GGk9agb4", "title": "Chalawa", "length_s": 63.87,
                                                      "published": "2026-11-25 11:30", "_about": "c", "reads": [
        {"at": "2026-11-25 12:58", "views": 747, "vtr": 50.1, "avg_view_s": 35, "likes": 6, "subs": 1},
        {"at": "2026-11-25 13:13", "views": 834, "vtr": 51.1, "avg_view_s": 35, "likes": 7, "subs": 1}]})
    _w(trr / "2026-11-26" / "read.json", {"_about": "r", "instagram": {
        "chalawa": {"cover": "Usne bas ghar chalne ko bola", "length_s": 63, "views": 1582, "viewers": 1341,
                    "avg_watch_s": 21, "follows": 1, "profile_visits": 15, "likes": 9, "comments": 0, "reposts": 1,
                    "shares": 2, "saves": 2, "skip_rate": 37.8, "skip_vs_typical": "lower", "share_rate": 0.1,
                    "like_rate": 0.7, "curve": {"2": 72}, "sources": {"reels_tab": 76.2}, "followers_share": 3.3,
                    "age": {"13-17": 20.3}},
        "jinn_ka_nikah": {"cover": "Chup baraat, phir bhi nikah", "length_s": 69, "views": 1953, "viewers": 1528,
                          "shares": 2, "skip_rate": 32.9, "like_rate": 1.4, "like_vs_typical": "higher",
                          "curve": {"3": 71}}},
        "youtube_shorts": {"chalawa": {"id": "UV3GGk9agb4", "views": 2099, "likes": 17, "shares": 0, "comments": 0,
                                       "stayed_to_watch": 57.3, "avg_view_s": 37, "avg_pct": 59.2, "subs": 3},
                           "earlier_six_lifetime_to_24_nov": {"shares": 0}}})
    cols = ["platform", "series", "part", "job", "link", "posted", "length_s", "views", "viewers_or_engaged",
            "avg_watch_s", "avg_watch_pct", "stayed_to_watch_pct", "likes", "comments", "shares", "saves",
            "follows_or_subs", "hook_card"]
    rows = [["instagram", "They Did It", "1", "they-did-it-p1", "instagram.com/dabbybuilds/reel/Df4lSJgBunR",
             "2026-11-18 18:44", "59.8", "1357", "1177", "21", "35", "", "21", "0", "10", "10", "4", "CHAI"],
            ["youtube", "They Did It", "1", "they-did-it-p1", "youtube.com/shorts/3-CyaZDmTY0", "2026-11-18 21:17",
             "60", "305", "100", "25", "42", "32.0", "2", "0", "", "", "1", ""],
            ["youtube", "Build It Bin It", "1-3", "agents-p1..3", "", "uploaded (Private)", "", "0", "", "", "", "",
             "", "", "", "", "", ""]]
    with open(perf / "speakez-2026-11-19.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        w.writerows(rows)
    with open(perf / "speakez-2026-11-19-1652.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["platform", "series", "part", "job", "posted", "length_s", "views", "reach", "avg_watch_s",
                    "likes", "comments", "shares", "saves", "follows_or_subs"])
        w.writerow(["instagram", "They Did It", "3 (re-hook)", "they-did-it-p3-rehook", "2026-11-19 15:38", "64.6",
                    "409", "234", "9", "7", "0", "1", "4", "0"])
    _w(perf / "curves" / "2026-11-20" / "stated.json", {"_note": "n", "they-did-it-p1": {
        "views": 1360, "viewers": 1180, "avg_watch_s": 21, "follows": 4, "likes": 21, "comments": 0, "reposts": 1,
        "shares": 10, "saves": 10, "rates": {"skip": [27.5, None], "share": [0.9, "Lower"]}},
        "ramp-p1": {"views": 5, "viewers": 5, "rates": {}}})
    _w(perf / "curves" / "2026-11-20" / "reels.json", {"they-did-it-p1": {"duration_s": 59.85}})


def _snapshot(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): p.read_text() for p in sorted((root / "performance").rglob("*"))
            if p.is_file() and p.name.endswith(".json") and not p.name.startswith(".")}


def test_backfill_creates_and_is_idempotent(root):
    _synthetic(root)
    out = backfill.backfill(step=lambda s: None)
    assert out["theredriverr"] == {"posts_created": 8, "ig_reads": 4, "yt_reads": 4}
    assert out["speakez"]["posts_created"] == 2 and out["speakez"]["ig_reads"] == 3 and out["speakez"]["yt_reads"] == 1

    assert store.settings("theredriverr")["youtube"] == {"channel_id": "UC2eaWt5dueorwIt001gFTfQ", "browser": "chrome"}
    assert store.settings("speakez")["youtube"]["browser"] == "edge"
    posts = {p["id"]: p for p in store.posts("theredriverr")}
    assert posts["jungle-ki-awaaz-1"]["posted_at"] == "2026-11-18T20:26:00"
    assert posts["jungle-ki-awaaz-1"]["instagram"]["covers"] == []
    assert posts["nainital-horror-2"]["instagram"]["covers"] == ["AUR KOI GUEST NAHI THA"]
    assert posts["chalawa"]["posted_at"] == "2026-11-25T11:30:00" and posts["chalawa"]["story"] == "chalawa"
    assert posts["jinn-ka-nikah"]["instagram"]["covers"] == ["Chup baraat, phir bhi nikah"]
    sp = {p["id"]: p for p in store.posts("speakez")}
    assert sp["they-did-it-p1"]["youtube"]["id"] == "3-CyaZDmTY0"
    assert sp["they-did-it-p1"]["instagram"]["url"] == "https://www.instagram.com/reel/Df4lSJgBunR/"
    assert sp["they-did-it-p3-rehook"]["title"] == "They Did It 3 (re-hook)"

    reads = {r["id"]: r for r in store.ig_reads("theredriverr")}
    assert set(reads) == {"2026-11-25_062844", "2026-11-25_125754", "2026-11-25_132310", "2026-11-26_024754"}
    first = reads["2026-11-25_062844"]
    r1, r2 = first["reels"]
    assert (r1["post"], r2["post"]) == ("jungle-ki-awaaz-1", "nainital-horror-2")
    assert r1["avg_watch_s"] == 11 and r1["rates"]["skip"] == {"pct": 45.0, "label": None}
    assert r2["rates"]["skip"]["label"] == "lower" and r1["sources"] == {"reels_tab": 60.1}
    assert r1["curve"] == [[0.0, 100.0], [1.0, 80.0], [2.0, 70.0]] and first["via"] == "backfill"
    assert reads["2026-11-25_132310"]["reels"][0]["curve"] == [[3.0, 63.0]]      # no points: the tooltips
    last = reads["2026-11-26_024754"]["reels"]
    assert last[0]["curve"] == [[2.0, 72.0]] and last[0]["followers_pct"] == 3.3
    assert last[1]["rates"]["like"]["label"] == "higher" and last[1]["post"] == "jinn-ka-nikah"
    assert len(store.yt_reads("theredriverr")) == 4

    sreads = store.ig_reads("speakez")
    assert [r["id"] for r in sreads] == ["2026-11-19_120000", "2026-11-19_165200", "2026-11-20_041700"]
    assert sreads[1]["reels"][0]["viewers"] == 234                                  # reach
    assert sreads[2]["reels"][0]["rates"]["share"] == {"pct": 0.9, "label": "lower"}
    assert [len(r["reels"]) for r in sreads] == [1, 1, 1]                           # ramp-p1 is not a post

    before = _snapshot(root)
    again = backfill.backfill(step=lambda s: None)
    assert all(v == 0 for c in again.values() for v in c.values())
    assert _snapshot(root) == before

    b = sb.board("theredriverr")
    assert b["posts"][0]["id"] == "jinn-ka-nikah" and b["formats"][0]["key"] == "before"


def test_a_post_shows_its_storys_mechanic_caption_and_pinned_comment(tmp_path, monkeypatch):
    """Main writes `mechanic` into story.json (only when it isn't none) and the room writes each part's caption and
    pinned comment into script.json; the board shows them for the posted reel."""
    import json

    from reelgen.scoreboard import board, store
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(tmp_path))
    (tmp_path / "library" / "channels").mkdir(parents=True)
    (tmp_path / "library" / "channels" / "theredriverr.json").write_text(json.dumps({"id": "theredriverr", "name": "RR"}))
    d = tmp_path / "work" / "kuan"
    d.mkdir(parents=True)
    (d / "story.json").write_text(json.dumps({"title": "Kuan", "channel": "theredriverr", "mechanic": "spot_it"}))
    (d / "script.json").write_text(json.dumps({"parts": [{"part": 1, "caption": "Tumne dekha?",
                                                           "pinned_comment": "Kitne second pe dikha?"}]}))
    store.create_post("theredriverr", {"title": "Kuan", "story": "kuan"})
    p = board.board("theredriverr")["posts"][0]
    assert (p["format"], p["mechanic"], p["format_from"], p["group"]) == ("story", "spot_it", "story", "spot_it")
    assert p["caption"] == "Tumne dekha?" and p["pinned_comment"] == "Kitne second pe dikha?"


def test_youtube_publish_time_dates_a_post_over_a_recording_time():
    """A post dated by an Instagram recording (made after posting) takes YouTube's publish time instead."""
    from reelgen.scoreboard import board
    assert board._local_iso("2026-11-25T13:51:27.000Z").startswith("2026-11-25T")
    assert board._local_iso(None) is None
