"""Looks learnt from Instagram reels (decision 0029): links, frame picking, measured motion (look_source.py), what the
motion sets in reels made in the look (look_motion.py), and the studio flow (create, make, swap frames, source view)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reelgen import look_motion, look_source, styles
from reelgen.studio import looks, stories, tasks
from reelgen.studio.schemas import NewLookRequest

from test_studio_looks import ANSWER, fakes, task_for  # noqa: F401  (fixture)
from test_studio_stories import env  # noqa: F401  (fixture)

REEL_A = "https://www.instagram.com/reel/AAA111/"
REEL_B = "https://www.instagram.com/p/BBB222/?igsh=x"
MOTION = {"cuts_per_10s": 4.0, "zooms_per_10s": 1.0, "pans_per_10s": 0.5, "camera_move_share": 0.5,
          "still_share": 0.2, "mean_motion": 20.0, "seconds": 30.0}


# ------------------------------------------------------------------------------------------------ links


def test_links_are_instagram_reels_deduped_and_at_most_three():
    assert look_source.parse_links([REEL_A, " ", REEL_A, REEL_B]) == [
        ("https://www.instagram.com/reel/AAA111/", "AAA111"), ("https://www.instagram.com/reel/BBB222/", "BBB222")]
    with pytest.raises(ValueError, match="Not an Instagram reel"):
        look_source.parse_links(["https://youtube.com/shorts/xyz"])
    with pytest.raises(ValueError, match="at most 3"):
        look_source.parse_links([f"https://www.instagram.com/reel/C{i}/" for i in range(4)])


# ------------------------------------------------------------------------------------------------ motion


def test_pooled_motion_weights_by_length_and_gives_the_average_shot():
    p = look_source.pooled({"a": {**MOTION, "seconds": 30.0}, "b": {**MOTION, "cuts_per_10s": 1.0, "seconds": 10.0}})
    assert p["reels"] == 2 and p["seconds"] == 40.0
    assert p["cuts_per_10s"] == pytest.approx(3.25) and p["avg_shot_s"] == pytest.approx(10 / 3.25, abs=0.01)
    assert look_source.pooled({}) is None


def test_motion_sets_shot_lengths_and_camera_from_calm_to_busy():
    calm = look_motion.numbers({"avg_shot_s": 5.0, "camera_move_share": 0.0})
    busy = look_motion.numbers({"avg_shot_s": 1.5, "camera_move_share": 1.0})
    assert calm["series_shot_min"] == 3.0 and calm["series_shot_max"] == 8.5 and calm["shot_min"] == 3.0
    assert busy["series_shot_min"] == 0.9 and busy["series_shot_max"] == 2.55
    assert calm["motion_push_amount"] < 0.08 < busy["motion_push_amount"]
    assert calm["motion_drift_x"] < 14 < busy["motion_drift_x"]
    mid = look_motion.numbers({"avg_shot_s": 3.0, "camera_move_share": 0.35})
    assert mid["motion_push_amount"] == pytest.approx(0.08, abs=0.005)       # today's defaults sit about here
    wild = look_motion.numbers({"avg_shot_s": 40.0, "camera_move_share": 3.0})
    assert wild["series_shot_max"] <= look_motion.SHOT_MAX_TOP and wild["motion_push_amount"] == 0.16


def test_apply_uses_the_looks_motion_json_and_leaves_other_looks_alone(env):  # noqa: F811
    d = styles.LIB_LOOKS / "reely"
    d.mkdir(parents=True)
    (d / "motion.json").write_text(json.dumps({"pooled": {**MOTION, "avg_shot_s": 2.5, "reels": 1}}))
    cfg = look_motion.apply({"shot_min": 1.2}, "reely")
    assert cfg["look_motion"] == "reely" and cfg["series_shot_min"] == 1.5 and cfg["shot_min"] == 1.5
    assert look_motion.apply(cfg, "reely") is cfg                       # applied once
    # a look without reels keeps its pace; only its cartoony dial applies (decision 0037: the built-in storybook look
    # is grounded)
    assert look_motion.apply({"shot_min": 1.2}, "dark_storybook") == {"shot_min": 1.2, "motion_cartoon": 0.25}
    assert look_motion.apply({"shot_min": 1.2}, None) == {"shot_min": 1.2}
    assert [a["label"] for a in look_motion.describe(look_motion.measured("reely"))] == ["Shots", "Camera", "Still shots"]
    text = look_motion.prompt_text(look_motion.measured("reely"))
    assert "2.5 s" in text and "4 cuts per 10 s" in text and look_motion.prompt_text(None) == ""


def test_a_story_in_a_reel_look_gets_its_motion(env, monkeypatch):  # noqa: F811
    d = styles.LIB_LOOKS / "reely"
    d.mkdir(parents=True)
    (d / "motion.json").write_text(json.dumps({"pooled": {**MOTION, "avg_shot_s": 2.5, "reels": 1}}))
    cfg = stories.story_cfg({"part_seconds": 40}, {"look": "reely", "language": "hinglish"})
    assert cfg["look_motion"] == "reely" and cfg["series_shot_max"] == 4.25
    assert "look_motion" not in stories.story_cfg({"part_seconds": 40}, {"look": "dark_storybook"})


# ------------------------------------------------------------------------------------------------ frames


def _grey(v: float, noise: float = 30.0, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.clip(v + rng.normal(0, noise, (64, 36)), 0, 255).astype(np.float32)


def test_candidate_times_skip_the_ends_cuts_dark_and_blurry_frames():
    fps = 6
    frames = [_grey(120, seed=i) for i in range(60)]          # 10 s
    frames[30] = np.full((64, 36), 5.0, dtype=np.float32)     # black at 5.0 s
    frames[36] = np.full((64, 36), 120.0, dtype=np.float32)   # flat (blurry) at 6.0 s
    times = [t for t, _ in look_source.candidate_times(frames, [3.0], fps)]
    assert times and min(times) >= look_source.EDGE_SKIP[0] and max(times) <= 10 - look_source.EDGE_SKIP[1]
    assert all(abs(t - 3.0) >= look_source.CUT_GUARD for t in times)
    assert 5.0 not in times and 6.0 not in times


def test_farthest_points_spread_out():
    vecs = [np.array([0.0]), np.array([0.1]), np.array([10.0]), np.array([5.0])]
    assert look_source.farthest(vecs, 3) == [0, 2, 3]


def _cand(d: Path, reel: str, i: int, colour) -> dict:
    rel = f"source/frames/{reel}_{i:06d}.jpg"
    (d / rel).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (27, 48), colour).save(d / rel)
    return {"file": rel, "reel": reel, "t": float(i), "sharp": float(i), "picked": False}


def test_pick_takes_turns_between_reels_and_skips_near_duplicates(tmp_path):
    cands = [_cand(tmp_path, "a", 1, (200, 10, 10)), _cand(tmp_path, "a", 2, (198, 12, 10)),
             _cand(tmp_path, "a", 3, (10, 10, 200)), _cand(tmp_path, "a", 4, (10, 200, 10)),
             _cand(tmp_path, "b", 1, (230, 220, 20))]
    picked = look_source.pick(cands, tmp_path, n=4)
    f = "source/frames/{}.jpg".format
    assert picked[0] == f("a_000004") and picked[1] == f("b_000001")      # the sharpest first, then the other reel
    assert f("a_000003") in picked and (f("a_000001") in picked) != (f("a_000002") in picked)


# ------------------------------------------------------------------------------------------------ the studio flow


@pytest.fixture()
def reels(env, monkeypatch):  # noqa: F811
    """Fake downloads and measurements: each link 'downloads' a file; measure gives fixed motion; frames are drawn."""
    calls = {"fetched": []}

    def fake_fetch(links, src, step=lambda s: None):
        out = []
        for ln in links:
            (src / f"ig-{ln['code']}.mp4").write_bytes(b"mp4")
            calls["fetched"].append(ln["code"])
            out.append({**ln, "status": "fetched", "error": None, "file": f"source/ig-{ln['code']}.mp4"})
        return out

    def fake_measure(video):
        return [], dict(MOTION), []

    def fake_candidates(video, code, frames, cuts, fps, look_dir):
        return [_cand(look_dir, code, i, (25 * i, 255 - 25 * i, (60 * i) % 255)) for i in range(1, 10)]

    def fake_grab(video, t, dest, width=None):
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (54, 96), (90, 90, 90)).save(dest)
        return dest

    monkeypatch.setattr(look_source, "fetch", fake_fetch)
    monkeypatch.setattr(look_source, "measure", fake_measure)
    monkeypatch.setattr(look_source, "candidates", fake_candidates)
    monkeypatch.setattr(look_source, "grab", fake_grab)
    return calls


def _req(**kw) -> NewLookRequest:
    return NewLookRequest(**{"name": "Reel Look", "description": "Learn this look from the reels.", **kw})


def test_create_keeps_the_links_and_rejects_others(env):  # noqa: F811
    t = looks.create_look(_req(links=[REEL_A]))
    meta = json.loads((styles.LIB_LOOKS / task_for(t)["params"]["look_id"] / "look.json").read_text())
    assert meta["links"] == [{"url": REEL_A, "code": "AAA111", "status": "pending"}] and meta["uploads"] == []
    assert t.action == "make_look" and task_for(t)["params"]["then_trace"] is True
    with pytest.raises(ValueError, match="Not an Instagram reel"):
        looks.create_look(_req(links=["https://example.com/v"]))


def test_make_look_fetches_picks_frames_and_tells_the_writer_the_motion(env, fakes, reels):  # noqa: F811
    t = looks.create_look(_req(links=[REEL_A, REEL_B]))
    lid = task_for(t)["params"]["look_id"]
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    d = styles.LIB_LOOKS / lid
    meta = json.loads((d / "look.json").read_text())
    assert reels["fetched"] == ["AAA111", "BBB222"]
    assert len(meta["frames"]) == look_source.PICK and meta["refs"] == meta["frames"]
    assert all((d / r).is_file() for r in meta["refs"])
    assert {ln["status"] for ln in meta["links"]} == {"fetched"}
    variables = next(v for n, v, _ in fakes["asks"] if n == "studio_look")
    assert "cuts per 10 s" in variables["motion"]
    assert lid in styles.names() and look_motion.measured(lid)["reels"] == 2
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)     # a redo never downloads again
    assert reels["fetched"] == ["AAA111", "BBB222"]


def test_source_view_and_swapping_frames(env, fakes, reels):  # noqa: F811
    t = looks.create_look(_req(links=[REEL_A]))
    lid = task_for(t)["params"]["look_id"]
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    view = looks.source_view(lid)
    assert [ln.status for ln in view.links] == ["fetched"] and len(view.frames) == 9 and view.can_swap
    assert view.motion.avg_shot_s == 2.5 and [a.label for a in view.applied] == ["Shots", "Camera", "Still shots", "Characters"]
    unpicked = [f.file for f in view.frames if not f.picked]
    swap = looks.set_frames(lid, unpicked)
    assert swap.action == "make_look" and "new frames" in swap.label
    assert task_for(swap)["params"]["fresh_trace"] is True
    meta = json.loads((styles.LIB_LOOKS / lid / "look.json").read_text())
    assert meta["refs"] == [f"refs/frame_{Path(f).stem}.jpg" for f in unpicked]
    assert {f.file for f in looks.source_view(lid).frames if f.picked} == set(unpicked)
    with pytest.raises(ValueError, match="Unknown frames"):
        looks.set_frames(lid, ["source/frames/nope.jpg"])
    looks.approve_look(lid)
    assert not looks.source_view(lid).can_swap
    with pytest.raises(ValueError):
        looks.set_frames(lid, unpicked)


def test_a_look_without_reels_shows_no_source(env, fakes):  # noqa: F811
    t = looks.create_look(_req())
    lid = task_for(t)["params"]["look_id"]
    looks.make_look(task_for(t), {"model_default": "m"}, lambda s: None)
    view = looks.source_view(lid)
    assert not view.links and not view.frames and view.motion is None and not view.can_swap
    assert next(v for n, v, _ in fakes["asks"] if n == "studio_look")["motion"] == ""
    with pytest.raises(ValueError, match="not made from reels"):
        looks.set_frames(lid, ["x"])


def test_a_youtube_short_is_looked_for_under_the_name_the_fetcher_saves(tmp_path):
    """A YouTube Short is saved as yt-<id>.mp4 (an Instagram reel as ig-<code>.mp4): fetch finds it there and doesn't
    download it again (it once looked for ig-yt-<id>.mp4 and the look failed while measuring)."""
    assert look_source.video_name("yt-3MqYE2UuN24") == "yt-3MqYE2UuN24.mp4"
    assert look_source.video_name("DAbc123") == "ig-DAbc123.mp4"
    (tmp_path / "yt-3MqYE2UuN24.mp4").write_bytes(b"x")
    rows = look_source.fetch([{"url": "https://www.youtube.com/shorts/3MqYE2UuN24", "code": "yt-3MqYE2UuN24"}], tmp_path)
    assert rows[0]["status"] == "fetched" and rows[0]["file"] == "source/yt-3MqYE2UuN24.mp4"
