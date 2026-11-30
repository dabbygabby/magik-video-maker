"""The reel finder: no network, no Claude, no real Edge profile in any test."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import fetch
import finder

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
UC = "UC" + "a" * 22


def lockup(vid, text):
    return {"shortsLockupViewModel": {"accessibilityText": text,
                                      "onTap": {"innertubeCommand": {"reelWatchEndpoint": {"videoId": vid}}}}}


def dump_text(items):
    return "HTTP/1.1 200 OK\nheader: x\n\n" + json.dumps({"contents": [{"x": items}]})


def info(vid, views=50000, dur=40, posted="20260601", creator="chan", cid=UC, **kw):
    d = {"id": vid, "title": f"title {vid}", "view_count": views, "like_count": 500, "duration": dur,
         "upload_date": posted, "uploader_id": "@" + creator, "channel_id": cid, "channel": creator.title(),
         "language": "hi", "automatic_captions": {"hi-orig": []}, "description": "a ghost story", "tags": ["ghost"],
         "channel_follower_count": 1000}
    d.update(kw)
    return d


def done(args, out):
    return subprocess.CompletedProcess(args, 0, stdout=json.dumps(out), stderr="")


@pytest.fixture
def env(tmp_path, monkeypatch):
    ch_dir, fin, jobs = tmp_path / "channels", tmp_path / "finder", tmp_path / "jobs"
    for d in (ch_dir, fin, jobs):
        d.mkdir()
    (ch_dir / "red.json").write_text(json.dumps({
        "id": "red", "name": "Red", "language": "hinglish", "genre": "horror", "topics": ["ghosts"],
        "defaults": {"production": "animation"},
        "finder": {"search_words": ["bhoot", "chudail"], "seed_youtube": ["@seedy"], "min_views": 10000}}))
    monkeypatch.setattr(finder, "SLEEP", lambda s: None)
    monkeypatch.setattr(finder, "NOW", lambda: NOW)
    monkeypatch.setattr(finder, "JOBS_DIR", jobs)
    monkeypatch.setattr(finder, "EDGE_DIR", tmp_path / "noedge")
    monkeypatch.setattr(finder, "HTTP_GET", lambda url: b"\xff\xd8\xff\xd9")
    return {"channels": ch_dir, "finder": fin, "jobs": jobs, "tmp": tmp_path}


# ---------------------------------------------------------------- parsing

@pytest.mark.parametrize("text,views", [
    ("T #x, 81 million views - play Short", 81_000_000), ("T, 1.2K views - play Short", 1200),
    ("T, 5,123 views - play Short", 5123), ("T, 1 view - play Short", 1), ("T, 3 thousand views", 3000)])
def test_view_text(text, views):
    title, v = finder.parse_lockup_text(text)
    assert v == views and title == "T #x" if "#x" in text else title == "T"


def test_view_text_title_with_commas_and_no_views():
    assert finder.parse_lockup_text("Hi, 10 views, 4.5K views - play Short") == ("Hi, 10 views", 4500)
    assert finder.parse_lockup_text("no count here") == ("no count here", None)


def test_lockups_from_dump():
    got = finder.lockups_from_dump(dump_text([lockup("aaaaaaaaaaa", "Bhoot, 2.5K views - play Short"),
                                              lockup("bbbbbbbbbbb", "Other")]))
    assert got[0] == {"video_id": "aaaaaaaaaaa", "title": "Bhoot", "views_hint": 2500}
    assert got[1]["views_hint"] is None and finder.lockups_from_dump("no json") == []


def search_run(pages, entries=()):
    def fake(args, timeout=300, cwd=None):
        assert "--write-pages" in args and "&sp=EgIQCQ%253D%253D" in args[-1]
        for i, items in enumerate(pages):
            (Path(cwd) / f"page{i}.dump").write_text(dump_text(items))
        return done(args, {"entries": list(entries)})
    return fake


def test_youtube_search_dedupes_and_limits(monkeypatch):
    items = [lockup("aaaaaaaaaaa", "A, 1K views"), lockup("bbbbbbbbbbb", "B, 9K views"), lockup("ccccccccccc", "C, 5K views")]
    monkeypatch.setattr(finder, "RUN", search_run([items, items[:1]], [{"id": "bbbbbbbbbbb", "title": "B", "view_count": 9000},
                                                                    {"id": "ddddddddddd", "title": "D", "view_count": 20000}]))
    got = finder.youtube_search("bhoot ki kahani", 3)
    assert [c["video_id"] for c in got] == ["ddddddddddd", "bbbbbbbbbbb", "ccccccccccc"]
    assert got[0]["found_by"] == ["search: bhoot ki kahani"] and got[0]["platform"] == "youtube"


def test_youtube_seed_and_usual(monkeypatch):
    ents = [{"id": f"v{i:010d}", "title": f"t{i}", "view_count": v} for i, v in enumerate([100000, 50000, 20000, 10000, None])]
    seen = []

    def fake(args, timeout=300, cwd=None):
        seen.append(args)
        return done(args, {"entries": ents})
    monkeypatch.setattr(finder, "RUN", fake)
    cands, usual = finder.youtube_seed("@seedy", 5, 30)
    assert usual == {"median": 35000, "n": 4}
    assert [c["video_id"] for c in cands] == ["v0000000000", "v0000000001"]
    assert cands[0]["found_by"] == ["seed: @seedy"] and seen[0][-1] == "https://www.youtube.com/@seedy/shorts"
    creators = {}
    assert finder.creator_usual(UC, 30, creators, NOW)["median"] == 35000
    assert seen[-1][-1] == f"https://www.youtube.com/channel/{UC}/shorts" and f"yt:{UC}" in creators
    n = len(seen)
    finder.creator_usual(UC, 30, creators, NOW + timedelta(days=3))
    assert len(seen) == n
    finder.creator_usual(UC, 30, creators, NOW + timedelta(days=8))
    assert len(seen) == n + 1


# ---------------------------------------------------------------- settings, channels, profile

def test_settings_merge_and_channels(env):
    s = finder.settings_of({"finder": {"search_words": ["a", "", 3], "weekly_cap": 4, "min_s": 15, "max_s": "x"}})
    assert s["search_words"] == ["a"] and s["weekly_cap"] == 4 and s["min_s"] == 15 and s["max_s"] == 120
    assert finder.settings_of({})["weekly_cap"] == 10 and finder.settings_of({})["min_vs_usual"] == 0.7
    (env["channels"] / "bad.json").write_text("{nope")
    (env["channels"] / "noid.json").write_text("{}")
    assert [c["id"] for c in finder.load_channels(env["channels"])] == ["red"]
    assert finder.channel("red", env["channels"])["name"] == "Red" and finder.channel("x", env["channels"]) is None


def make_edge(base, profiles):
    base.mkdir(exist_ok=True)
    for folder, name in profiles.items():
        (base / folder).mkdir()
        (base / folder / "Preferences").write_text(json.dumps({"profile": {"name": name}}))
    (base / "Local State").write_text(json.dumps({"profile": {"info_cache": {f: {"name": n} for f, n in profiles.items()}}}))


def test_research_profile(tmp_path):
    base = tmp_path / "edge"
    make_edge(base, {"Default": "Person", "Profile 1": "Me", "Profile 3": " Research "})
    r = finder.research_profile(base)
    assert r["ready"] and r["folder"] == "Profile 3" and "Research" in r["why"]


def test_research_profile_refuses_own_login(tmp_path, monkeypatch):
    base = tmp_path / "edge"
    make_edge(base, {"Default": "x", "Profile 1": "Research"})
    r = finder.research_profile(base)
    assert not r["ready"] and r["folder"] is None and "Profile 1" in r["why"]
    base2 = tmp_path / "edge2"
    make_edge(base2, {"Profile 7": "research"})
    monkeypatch.setattr(fetch, "COOKIES", "edge:Profile 7")
    assert not finder.research_profile(base2)["ready"]
    assert finder.research_profile(tmp_path / "missing")["why"].startswith('No Edge profile named "Research"')


# ---------------------------------------------------------------- screening

def cand(**kw):
    c = {"id": "yt-aaaaaaaaaaa", "platform": "youtube", "video_id": "aaaaaaaaaaa", "title": "t", "caption": "",
         "views": 50000, "duration": 40, "posted": "2026-06-01"}
    c.update(kw)
    return c


S = finder.settings_of({})


@pytest.mark.parametrize("kw,reason", [
    ({"duration": 12}, "too short (12 s)"), ({"duration": 220}, "too long (3:40)"),
    ({"posted": "2025-01-01"}, "older than 12 months (posted 2025-01-01)"), ({"views": None}, "views unknown"),
    ({"views": 5000}, "fewer than 10K views"), ({"usual_views": 125000}, "below the creator's usual views (0.4×)"),
    ({"title": "Best of horror"}, "a compilation"), ({"caption": "Credits: someone"}, "a repost")])
def test_screen_reasons(kw, reason):
    assert reason in finder.screen(cand(**kw), S, NOW, set())


def test_a_reel_others_remixed_is_not_screened_out():
    assert finder.screen(cand(remixed=True), S, NOW, set()) == []


def test_screen_passes_and_known():
    assert finder.screen(cand(usual_views=40000), S, NOW, set()) == []
    assert finder.screen(cand(), S, NOW, {"yt-aaaaaaaaaaa"}) == ["already in the study"]


def test_flat_screen():
    c = cand(id="yt-aaaaaaaaaaa", views_hint=900)
    assert finder.flat_screen(c, S, set()) == ["fewer than 10K views"]
    assert finder.flat_screen(cand(views_hint=None), S, {"yt-aaaaaaaaaaa"}) == ["already in the study"]


def test_known_codes(env):
    for name, src, meta in (("job-1", {"shortcode": "ABC"}, {}), ("job-2", {}, {"url": "https://www.instagram.com/reel/XYZ/"}),
                            ("job-3", {"url": "https://www.youtube.com/shorts/aaaaaaaaaaa"}, {})):
        (env["jobs"] / name).mkdir()
        (env["jobs"] / name / "job.json").write_text(json.dumps({"source": src, "meta": meta}))
    assert finder.known_codes(env["jobs"]) == {"ABC", "XYZ", "yt-aaaaaaaaaaa"}


# ---------------------------------------------------------------- quick check

CH = {"id": "red", "name": "Red", "genre": "horror", "language": "hinglish", "defaults": {"production": "animation"}}


def good(**kw):
    d = {"look": "animated", "narrated": "yes", "spoken_language": "hinglish", "genre": "horror", "fits_channel": "yes", "why": "ok"}
    d.update(kw)
    return d


def test_quick_check_blocks(monkeypatch, tmp_path):
    frames = []
    for i in (1, 2, 3):
        p = tmp_path / f"{i}.jpg"
        p.write_bytes(b"x")
        frames.append(p)
    seen = {}

    def fake(blocks, schema, model=None):
        seen.update(blocks=blocks, schema=schema, model=model)
        return {"data": good()}
    monkeypatch.setattr(finder, "CALL", fake)
    c = cand(caption="d" * 400, tags=[f"t{i}" for i in range(20)], captions_orig=["hi"], language_code="hi")
    assert finder.quick_check(c, frames, CH)["look"] == "animated"
    assert [b["type"] for b in seen["blocks"]].count("image") == 3 and seen["model"] == "claude-sonnet-5-5"
    text = " ".join(b.get("text", "") for b in seen["blocks"])
    assert "t14" in text and "t15" not in text and "d" * 300 in text and "d" * 301 not in text and "horror" in text
    sc = seen["schema"]
    assert sc["additionalProperties"] is False and sorted(sc["required"]) == sorted(sc["properties"])
    assert "other" in sc["properties"]["genre"]["enum"]
    finder.quick_check(c, [], CH)


def test_language_and_teaches():
    c = cand(language_code="hi")
    assert finder.derive_language(c, good(spoken_language="hindi")) == ("hindi", "hi", "metadata")
    assert finder.derive_language(c, good())[0] == "hinglish"
    assert finder.derive_language(cand(language_code="en-US"), good())[0] == "english"
    assert finder.derive_language(cand(captions_orig=["hi"]), good(spoken_language="unclear")) == ("hindi", "hi", "captions")
    assert finder.derive_language(cand(), good(spoken_language="english")) == ("english", "en", "frames and title")
    assert finder.derive_language(cand(), good(spoken_language="unclear"))[0] is None
    assert finder.teaches_of(True, "animated") == ["words", "story", "sharing", "picture", "motion"]
    assert finder.teaches_of(False, "filmed") == []


def test_apply_check():
    c = cand(captions_orig=["hi"])
    assert finder.apply_check(c, good(narrated="unclear"), CH) == [] and c["narrated"] is True
    c = cand()
    assert finder.apply_check(c, good(genre="finance", fits_channel="no"), CH) == ["finance, not horror"]
    c = cand()
    assert "not narrated and not animated: nothing to learn here" in finder.apply_check(c, good(narrated="no", look="filmed"), CH)
    c = cand()
    assert finder.apply_check(c, None, CH) == [] and c["look"] == "unclear" and c["narrated"] is None


# ---------------------------------------------------------------- score

def test_score_directions_and_whys():
    base = dict(good(), id="yt-bbbbbbbbbbb", platform="youtube", views=100000, usual_views=25000, usual_n=30,
                like_rate=40.0, fits_channel="yes", genre="horror", look="animated", language="hindi", narrated=True,
                age_days=12, check_why="x")
    pool = [dict(base, id=f"yt-p{i:010d}", like_rate=float(i)) for i in range(10)]
    sc, why = finder.score(base, pool, CH)
    assert sc > 8 and "4.0× the creator's usual views (median of 30 Shorts: 25K)" in why
    assert any("40.0 likes per 1,000 views (top 20% here)" == w for w in why)
    assert "horror: fits the channel" in why and "Hindi, like the channel" in why
    assert "animated: teaches picture and motion too" in why and "posted 12 days ago" in why
    lo = dict(base, views=10000, like_rate=0.0, fits_channel="partly", language="english", narrated=False, look="filmed", age_days=300)
    sc2, why2 = finder.score(lo, pool, CH)
    assert sc2 < sc and "English: the channel is in Hinglish" in why2 and "no narration" in why2
    assert any(w.startswith("partly fits") for w in why2) and sc2 == round(sc2, 1)


def test_news_reels_rank_by_being_first():
    """Phase 5 (being first): on a news channel a new reel whose item no rival covered first ranks above an old one
    that three rivals covered before it."""
    news = dict(CH, genre="news", language="english")
    item = "Nvidia chip export ban Senate vote"
    first = dict(good(), id="yt-new00000001", title=f"{item} explained", creator="us_first", posted="2026-11-29",
                 age_days=1, genre="news", language="english")
    late = dict(first, id="yt-late0000001", creator="late", posted="2026-11-20", age_days=10)
    rivals = [dict(first, id=f"yt-rival000{i:03d}", creator=f"rival{i}", posted=f"2026-11-1{i}", age_days=15)
              for i in range(3)]
    other = dict(first, id="yt-other000001", title="Apple glasses launch date leaked", creator="x", posted="2026-11-01")
    pool = [first, late, *rivals, other]
    assert finder.same_item(first, late) and not finder.same_item(first, other)
    sc_first, why_first = finder.score(first, pool, news)
    sc_late, why_late = finder.score(late, pool, news)
    assert sc_first > sc_late + 6
    assert why_first[-1] == "posted 1 day ago: still new; 4 rivals covered it first (late, rival0, rival1)"
    assert why_late[-1] == "posted 10 days ago; 3 rivals covered it first (rival0, rival1, rival2)"
    assert not any(w == "posted 1 days ago" for w in why_first)
    assert late["first"]["covered_by"] == ["rival0", "rival1", "rival2"] and late["first"]["fresh"] is False
    st = finder.settings_of(news)
    assert (st["news_fresh_days"], st["news_covered_max"]) == (3, 3)
    # the rivals posted before `first` too: it is new, but not first
    assert first["first"]["covered_by"] == ["late", "rival0", "rival1", "rival2"] and first["first"]["fresh"] is True
    # a reel posted before every rival is first
    alone = dict(first, id="yt-alone000001", creator="early", posted="2026-11-05", age_days=2)
    finder.score(alone, [alone, *rivals], news)
    assert alone["first"]["first"] is True and alone["first"]["text"].endswith("no rival covered it first")
    # other genres are unchanged
    horror = {k: v for k, v in first.items() if k != "first"}
    finder.score(horror, pool, CH)
    assert "first" not in horror


# ---------------------------------------------------------------- run

def fake_world(monkeypatch, infos, search_ids, seed=None, fail_details=()):
    calls = []
    seed = seed or []

    def fake(args, timeout=300, cwd=None):
        calls.append(args)
        url = args[-1]
        if "results?search_query" in url:
            ids = search_ids[0] if "bhoot" in url else search_ids[1]
            (Path(cwd) / "p.dump").write_text(dump_text([lockup(i, f"S {i}, {50 + n}K views") for n, i in enumerate(ids)]))
            return done(args, {"entries": []})
        if url.endswith("/shorts"):
            return done(args, {"entries": [{"id": i, "title": "s", "view_count": v} for i, v in seed]})
        vid = url.rsplit("/", 1)[-1]
        if vid in fail_details:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="boom")
        return done(args, infos[vid])
    monkeypatch.setattr(finder, "RUN", fake)
    return calls


def test_run_end_to_end(env, monkeypatch):
    ids = ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd", "eeeeeeeeeee", "fffffffffff"]
    infos = {"aaaaaaaaaaa": info("aaaaaaaaaaa", 90000), "bbbbbbbbbbb": info("bbbbbbbbbbb", 60000, dur=200),
             "ccccccccccc": info("ccccccccccc", 80000, posted="20260620"), "ddddddddddd": info("ddddddddddd", 70000),
             "eeeeeeeeeee": info("eeeeeeeeeee", 55000), "fffffffffff": info("fffffffffff", 99999)}
    (env["jobs"] / "job-1").mkdir()
    (env["jobs"] / "job-1" / "job.json").write_text(json.dumps({"source": {"shortcode": "yt-eeeeeeeeeee"}}))
    # the creator's other Shorts: usual views 40K
    calls = fake_world(monkeypatch, infos, (ids[:3], ids[2:5]), seed=[("zzzzzzzzzzz", 40000), (ids[5], 80000)],
                       fail_details=("ddddddddddd",))
    answers = {"aaaaaaaaaaa": good(), "ccccccccccc": good(genre="finance", fits_channel="no"),
               "fffffffffff": good(look="filmed", narrated="no")}

    def fake_call(blocks, schema, model=None):
        title = next(b["text"] for b in blocks if "## The video" in b["text"]).split("\n")[1]
        vid = title.split()[-1]
        if vid not in answers:
            raise RuntimeError("down")
        return {"data": answers[vid]}
    monkeypatch.setattr(finder, "CALL", fake_call)
    out = []
    summary = finder.run("red", channels_dir=env["channels"], finder_dir=env["finder"], log=out.append)
    state = json.loads((env["finder"] / "red" / "candidates.json").read_text())
    new = [c for c in state["candidates"] if c["status"] == "new"]
    assert {c["video_id"] for c in new} == {"aaaaaaaaaaa"} and new[0]["found_by"]
    a = next(c for c in new if c["video_id"] == "aaaaaaaaaaa")
    assert a["look"] == "animated" and a["language"] == "hinglish" and a["frames"] == ["1.jpg", "2.jpg", "3.jpg"]
    assert a["usual_views"] == 60000 and a["views_vs_usual"] == 1.5
    assert (env["finder"] / "red" / "frames" / "yt-aaaaaaaaaaa" / "2.jpg").is_file()
    so = state["screened_out"]
    assert so["yt-bbbbbbbbbbb"]["why"] == ["too long (3:20)"]
    assert so["yt-ccccccccccc"]["why"] == ["finance, not horror"]
    assert "yt-eeeeeeeeeee" in so and "yt-ddddddddddd" not in so
    assert so["yt-fffffffffff"]["why"] == ["not narrated and not animated: nothing to learn here"]
    assert summary == state["last_run"] and summary["new"] == 1 and summary["instagram"].startswith("skipped: No Edge profile")
    assert state["instagram"]["ran"] is False
    rj = json.loads((env["finder"] / "red" / "run.json").read_text())
    assert rj["state"] == "done" and rj["summary"]["new"] == 1 and rj["log"]
    # a second run adds nothing: everything is already known to the state
    again = finder.run("red", channels_dir=env["channels"], finder_dir=env["finder"], log=out.append)
    assert again["new"] == 0
    assert any("--write-pages" in c for c in calls)


def test_run_failure_and_status(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("kaput")
    monkeypatch.setattr(finder, "known_codes", boom)
    fake_world(monkeypatch, {}, ([], []))
    with pytest.raises(RuntimeError):
        finder.run("red", channels_dir=env["channels"], finder_dir=env["finder"], log=lambda s: None)
    rj = json.loads((env["finder"] / "red" / "run.json").read_text())
    assert rj["state"] == "failed" and "kaput" in rj["error"]
    with pytest.raises(ValueError):
        finder.run("nope", channels_dir=env["channels"], finder_dir=env["finder"])


def test_run_status_dead_pid(env):
    d = env["finder"] / "red"
    d.mkdir()
    assert finder.run_status("red", env["finder"]) is None
    (d / "run.json").write_text(json.dumps({"state": "running", "pid": 2 ** 22 + 12345, "log": []}))
    st = finder.run_status("red", env["finder"])
    assert st["state"] == "failed" and st["error"] == "the finder stopped unexpectedly"
    import os
    (d / "run.json").write_text(json.dumps({"state": "running", "pid": os.getpid()}))
    assert finder.run_status("red", env["finder"])["state"] == "running"


# ---------------------------------------------------------------- week, approve, reject

def test_week_boundaries():
    local = timezone(timedelta(hours=5, minutes=30))
    sun = datetime(2026, 11, 29, 23, 59, tzinfo=local)
    mon = datetime(2026, 11, 30, 0, 1, tzinfo=local)
    old = {"candidates": [{"approved_at": "2026-11-22T20:00:00+05:30"}, {"approved_at": "2026-11-24T09:00:00+05:30"},
                           {"approved_at": None}]}
    assert finder.week(old, {"weekly_cap": 2}, sun) == {"start": "2026-11-23", "used": 1, "cap": 2, "left": 1}
    w = finder.week(old, {"weekly_cap": 2}, mon)
    assert w == {"start": "2026-11-30", "used": 0, "cap": 2, "left": 2}
    assert finder.week({"candidates": [{"approved_at": "2026-11-30T00:00:30+05:30"}]}, {"weekly_cap": 1}, mon)["left"] == 0


def seeded(env, n=4, cap=2):
    (env["channels"] / "red.json").write_text(json.dumps({"id": "red", "name": "Red", "finder": {"weekly_cap": cap}}))
    cands = [{"id": f"yt-v{i:010d}", "platform": "youtube", "video_id": f"v{i:010d}", "status": "new",
              "url": f"https://www.youtube.com/shorts/v{i:010d}", "score": 1.0, "approved_at": None} for i in range(n)]
    cands.append({"id": "ig-SHORTCODE1", "platform": "instagram", "video_id": "SHORTCODE1", "status": "new",
                  "url": "https://www.instagram.com/reel/SHORTCODE1/", "approved_at": None})
    state = finder.load_state("red", env["finder"])
    state["candidates"] = cands
    finder.save_state("red", state, env["finder"])


def test_approve(env):
    seeded(env)
    (env["jobs"] / "job-1").mkdir()
    (env["jobs"] / "job-1" / "job.json").write_text(json.dumps({"source": {"shortcode": "yt-v0000000001"}}))
    made = []

    def mk(url, code, extra):
        made.append((url, code, extra))
        return {"id": f"job-{len(made) + 10}"}
    r = finder.approve("red", ["yt-v0000000000", "yt-v0000000001", "yt-nothere00001", "yt-v0000000002", "yt-v0000000003"],
                       jobs=env["jobs"], finder_dir=env["finder"], channels_dir=env["channels"], now=NOW, make_job=mk)
    assert [a["id"] for a in r["approved"]] == ["yt-v0000000000", "yt-v0000000002"]
    assert {s["id"]: s["why"] for s in r["skipped"]} == {
        "yt-v0000000001": "already in the study", "yt-nothere00001": "not in this channel's shortlist",
        "yt-v0000000003": "over this week's cap of 2"}
    assert r["week"]["used"] == 2 and r["week"]["left"] == 0
    assert made[0][1] == "yt-v0000000000" and made[0][2]["channel"] == "red" and made[0][2]["platform"] == "youtube"
    assert made[0][2]["finder_id"] == "yt-v0000000000" and made[0][2]["comments_file"].endswith("comments/yt-v0000000000.json")
    st = finder.load_state("red", env["finder"])
    assert next(c for c in st["candidates"] if c["id"] == "yt-v0000000000")["status"] == "approved"
    again = finder.approve("red", ["yt-v0000000000"], jobs=env["jobs"], finder_dir=env["finder"],
                           channels_dir=env["channels"], now=NOW, make_job=mk)
    assert again["skipped"] == [{"id": "yt-v0000000000", "why": "already approved"}]


def test_approve_instagram_and_real_job(env):
    seeded(env, cap=5)
    r = finder.approve("red", ["ig-SHORTCODE1"], jobs=env["jobs"], finder_dir=env["finder"], channels_dir=env["channels"], now=NOW)
    jid = r["approved"][0]["job_id"]
    job = json.loads((env["jobs"] / jid / "job.json").read_text())
    assert job["source"]["shortcode"] == "SHORTCODE1" and job["source"]["comments_file"] is None
    assert job["source"]["finder_id"] == "ig-SHORTCODE1"


def test_reject_and_undo(env):
    seeded(env)
    assert finder.reject("red", ["yt-v0000000000", "yt-zzzzzzzzzzz"], finder_dir=env["finder"]) == {"changed": ["yt-v0000000000"]}
    assert finder.reject("red", ["yt-v0000000000"], finder_dir=env["finder"])["changed"] == []
    assert finder.reject("red", ["yt-v0000000000"], undo=True, finder_dir=env["finder"])["changed"] == ["yt-v0000000000"]
    assert finder.load_state("red", env["finder"])["candidates"][0]["status"] == "new"


def test_paths(env):
    f = env["finder"] / "red" / "frames" / "yt-aaaaaaaaaaa"
    f.mkdir(parents=True)
    (f / "2.jpg").write_bytes(b"x")
    assert finder.frame_path("red", "yt-aaaaaaaaaaa", 2, env["finder"]) == f / "2.jpg"
    assert finder.frame_path("red", "yt-aaaaaaaaaaa", 1, env["finder"]) is None
    assert finder.frame_path("red", "yt-aaaaaaaaaaa", 4, env["finder"]) is None
    assert finder.frame_path("../x", "yt-aaaaaaaaaaa", 2, env["finder"]) is None
    assert finder.comments_path("red", "yt-aaaaaaaaaaa", env["finder"]).name == "yt-aaaaaaaaaaa.json"
    with pytest.raises(ValueError):
        finder.comments_path("red", "../../x", env["finder"])


# ---------------------------------------------------------------- Instagram

def ig_media(code, plays, user="spooky"):
    return {"media": {"code": code, "play_count": plays, "like_count": 10, "comment_count": 1, "video_duration": 40,
                      "taken_at": 1780000000, "user": {"username": user, "pk": 5},
                      "caption": {"text": f"line one {code}\nmore"},
                      "image_versions2": {"candidates": [{"url": "https://x/y.jpg"}]}}}


PAGE = [{"code": "AAA111", "views": "100K", "likes": "9,000", "comments": "300"},
        {"code": "BBB222", "views": "20K", "likes": "200", "comments": "4"},
        {"code": "CCC333", "views": "40,000", "likes": None, "comments": None},
        {"code": "DDD444", "views": "1.2M", "likes": "50K", "comments": "1,000"}]


def fake_reel_reads(monkeypatch, ran):
    def fake_fetch_reel(url, code, input_dir, download=True, cookies=None):
        ran.append((url, code, download, cookies))
        m = ig_media(code, {"AAA111": 100000, "DDD444": 1200000}.get(code, 30000))["media"]
        meta = fetch.stats_from_media(m)
        meta["caption"] = m["caption"]["text"]
        return {"file": None, "meta": meta, "raw": m}
    monkeypatch.setattr(fetch, "fetch_reel", fake_fetch_reel)


def test_record_instagram_page_parses_the_grid_counts(env):
    rec = finder.record_instagram_page("red", "@Spooky/", PAGE + [{"code": ""}, "junk"], env["finder"])
    assert [r["views"] for r in rec["reels"]] == [100000, 20000, 40000, 1200000]
    assert rec["reels"][0]["likes"] == 9000 and rec["reels"][2]["likes"] is None and rec["via"] == "Research browser"
    assert finder.instagram_pages("red", env["finder"])["spooky"]["read_at"] == NOW.isoformat(timespec="seconds")


def test_instagram_seed_picks_above_median_and_reads_each_through_the_research_profile(env, monkeypatch):
    ran = []
    fake_reel_reads(monkeypatch, ran)
    page = finder.record_instagram_page("red", "spooky", PAGE, env["finder"])
    cands, usual = finder.instagram_seed("@spooky", "Profile 3", 12, page, known={"DDD444"}, now=NOW)
    assert usual == {"median": 70000, "n": 4}
    assert [c["video_id"] for c in cands] == ["AAA111"]               # DDD444 is already known; the rest are below
    assert ran == [("https://www.instagram.com/reel/AAA111/", "AAA111", False, "edge:Profile 3")]
    c = cands[0]
    assert c["platform"] == "instagram" and c["usual_views"] == 70000 and c["detailed"] is True
    assert c["_stats"]["views"] == 100000 and c["title"] == "line one AAA111" and c["thumbnail"] == "https://x/y.jpg"


def test_instagram_seed_needs_a_recent_page_read_and_never_the_own_login(env, monkeypatch):
    monkeypatch.setattr(fetch, "fetch_reel", lambda *a, **k: pytest.fail("must not read"))
    with pytest.raises(LookupError, match="not been read"):
        finder.instagram_seed("x", "Profile 3", 5, None, now=NOW)
    old = {"read_at": (NOW - finder.timedelta(days=20)).isoformat(), "reels": [{"code": "A", "views": 1}]}
    with pytest.raises(LookupError, match="read it again"):
        finder.instagram_seed("x", "Profile 3", 5, old, now=NOW)
    for folder in ("Profile 1", "profile 1"):
        with pytest.raises(ValueError):
            finder.instagram_seed("x", folder, 5, old, now=NOW)
    monkeypatch.setattr(fetch, "COOKIES", "edge:Profile 9")
    with pytest.raises(ValueError):
        finder.instagram_seed("x", "Profile 9", 5, old, now=NOW)


def test_run_reads_instagram_seeds_and_names_the_unread_ones(env, monkeypatch):
    base = env["tmp"] / "edge"
    make_edge(base, {"Profile 3": "Research"})
    monkeypatch.setattr(finder, "EDGE_DIR", base)
    (env["channels"] / "red.json").write_text(json.dumps({
        "id": "red", "name": "Red", "genre": "horror", "language": "hinglish",
        "finder": {"seed_instagram": ["spooky", "@unread"]}}))
    finder.record_instagram_page("red", "spooky", PAGE, env["finder"])
    ran = []
    fake_reel_reads(monkeypatch, ran)
    monkeypatch.setattr(finder, "CALL", lambda blocks, schema, model=None: {"data": good()})
    s = finder.run("red", channels_dir=env["channels"], finder_dir=env["finder"], log=lambda s: None)
    assert s["instagram"] == "read 1 seed creators; reels page not read yet in the Research browser: @unread"
    state = finder.load_state("red", env["finder"])
    assert {c["id"] for c in state["candidates"]} == {"ig-AAA111", "ig-DDD444"}
    c = next(c for c in state["candidates"] if c["id"] == "ig-DDD444")
    assert c["platform"] == "instagram" and c["views"] == 1200000 and c["usual_views"] == 70000
    assert all(r[3] == "edge:Profile 3" for r in ran)
    assert finder.frame_path("red", "ig-AAA111", 2, env["finder"]) is not None      # the cover is the thumbnail


def test_ig_page_cli_records_a_read(env, monkeypatch, tmp_path):
    monkeypatch.setattr(finder, "FINDER", env["finder"])
    f = tmp_path / "page.json"
    f.write_text(json.dumps({"reels": PAGE}))
    finder.main(["ig-page", "red", "@spooky", str(f)])
    assert len(finder.instagram_pages("red", env["finder"])["spooky"]["reels"]) == 4




def test_the_same_title_on_three_channels_reads_as_reuploads():
    cands = [{"id": f"yt-{i}", "creator": who, "title": title} for i, (who, title) in enumerate([
        ("a", "Horror Stories In Hindi | Khooni Monday Horror Story #shorts"),
        ("b", "Horror Stories in Hindi - Khooni Monday horror story 😱"),
        ("b", "HORROR STORIES IN HINDI | KHOONI MONDAY HORROR STORY"),
        ("c", "Horror Stories In Hindi | Khooni Monday Horror Story #scary"),
        ("d", "Horror Stories In Hindi | a different story"),
        ("e", "Night bus"), ("f", "Night bus"), ("g", "Night bus")])]
    assert finder.reuploads(cands) == {"yt-0": 3, "yt-1": 3, "yt-2": 3, "yt-3": 3}   # short titles never count
    assert finder.reuploads(cands[:3]) == {}
