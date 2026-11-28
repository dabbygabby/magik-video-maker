"""sync_kit (a part's copy of the story's drawings) and the render path that rebuilds a stale page."""
from __future__ import annotations

import json
import os
import time

import pytest
from test_story_variants import book, env, fakes, make, renders, write  # noqa: F401 - fixtures

from reelgen import job as jobmod
from reelgen.job import Job
from reelgen.stages import s4_bible
from reelgen.studio import stories, story_variants as sv


def kit_bible(ground=1500.0):
    return {"story": {"title": "T"}, "style": {"direction": "x"},
            "characters": [{"id": "ravi", "svg": "characters/ravi.svg", "rig": {"bbox": [1, 2, 3, 4]},
                            "views": {"front": {"svg": "characters/ravi.svg", "viewbox": [600, 900], "ground": [300, 880]}}}],
            "settings": [{"id": "shop", "angles": {"wide": {"svg": "sets/shop_wide.svg", "viewbox": [1296, 2304],
                                                           "ground_y": ground}}}],
            "props": {"cup": {"svg": "props/cup.svg", "viewbox": [10, 10], "ground": [5, 10]}},
            "previews": {"ravi": "characters/preview_ravi.png"}}


@pytest.fixture()
def kit(tmp_path, monkeypatch):
    monkeypatch.setattr(jobmod, "WORK", tmp_path / "work")
    design = tmp_path / "work" / "s-design"
    write(design / "bible.json", kit_bible())
    for rel, text in {"characters/ravi.svg": "<svg>ravi</svg>", "sets/shop_wide.svg": "<svg>wide</svg>",
                      "props/cup.svg": "<svg>cup</svg>", "props/_looked_at": "log", "characters/preview_ravi.png": "png",
                      "characters/poses_ravi.png": "png"}.items():
        (design / rel).parent.mkdir(parents=True, exist_ok=True)
        (design / rel).write_text(text)
    job = Job(id="s-p1", bible=str(design / "bible.json"))
    job.save()
    return design, job


def test_first_sync_copies_drawings_not_previews_or_logs(kit):
    design, job = kit
    res = s4_bible.sync_kit(job)
    assert res["sets"] == ["shop_wide.svg"] and res["props"] == ["cup.svg"] and res["characters"] == ["ravi.svg"]
    assert (job.dir / "sets" / "shop_wide.svg").read_text() == "<svg>wide</svg>"
    assert not (job.dir / "props" / "_looked_at").exists()
    assert not list((job.dir / "characters").glob("*.png"))
    assert res["geometry_changed"] == []        # no earlier bible: nothing staged on anything


def test_unchanged_kit_rewrites_nothing(kit):
    design, job = kit
    s4_bible.sync_kit(job)
    files = [job.dir / "sets/shop_wide.svg", job.dir / "bible.json"]
    for f in files:
        os.utime(f, (1000, 1000))
    res = s4_bible.sync_kit(job)
    assert res == {"sets": [], "props": [], "characters": [], "bible": False, "geometry_changed": []}
    assert all(f.stat().st_mtime == 1000 for f in files)


def test_a_redrawn_set_reaches_the_job_but_part_only_drawings_survive(kit):
    design, job = kit
    s4_bible.sync_kit(job)
    # what the storyboard added for this part alone: a low-camera set, a prop side, and bible fields
    (job.dir / "sets" / "shop_wide_low.svg").write_text("<svg>low</svg>")
    (job.dir / "props" / "cup_side.svg").write_text("<svg>side</svg>")
    b = json.loads((job.dir / "bible.json").read_text())
    b["settings"][0]["angles"]["wide"]["heights"] = {"low": {"svg": "sets/shop_wide_low.svg"}}
    b["props"]["cup"]["views"] = {"side": {"svg": "props/cup_side.svg"}}
    b["reused_from"] = "kept"
    b["previews"] = {"ravi": "characters/mine.png"}
    job.write_json("bible.json", b)
    (design / "sets" / "shop_wide.svg").write_text("<svg>redrawn</svg>")
    res = s4_bible.sync_kit(job)
    assert res["sets"] == ["shop_wide.svg"] and res["geometry_changed"] == []
    assert (job.dir / "sets" / "shop_wide.svg").read_text() == "<svg>redrawn</svg>"
    assert (job.dir / "sets" / "shop_wide_low.svg").read_text() == "<svg>low</svg>"
    assert (job.dir / "props" / "cup_side.svg").read_text() == "<svg>side</svg>"
    out = json.loads((job.dir / "bible.json").read_text())
    assert out["settings"][0]["angles"]["wide"]["heights"]["low"]["svg"] == "sets/shop_wide_low.svg"
    assert out["props"]["cup"]["views"]["side"]["svg"] == "props/cup_side.svg"
    assert out["reused_from"] == "kept" and out["previews"] == {"ravi": "characters/mine.png"}


def test_changed_geometry_is_reported_and_blocks_until_the_plan_is_new(kit):
    design, job = kit
    s4_bible.sync_kit(job)
    job.write_json("plan.json", {"shots": []})
    time.sleep(0.01)
    write(design / "bible.json", kit_bible(ground=1800.0))
    res = s4_bible.sync_kit(job)
    assert res["bible"] and res["geometry_changed"] == ["settings[shop].angles.wide"]
    assert s4_bible.geometry_block(job) == ["settings[shop].angles.wide"]
    time.sleep(0.01)
    job.write_json("plan.json", {"shots": [], "restaged": True})
    assert s4_bible.geometry_block(job) == []


def test_a_changed_picture_with_the_same_geometry_is_safe(kit):
    design, job = kit
    s4_bible.sync_kit(job)
    b = kit_bible()
    b["settings"][0]["angles"]["wide"]["description"] = "new words"
    write(design / "bible.json", b)
    res = s4_bible.sync_kit(job)
    assert res["bible"] and res["geometry_changed"] == []


def test_a_variants_hard_link_is_not_written_through(kit, tmp_path):
    design, main = kit
    s4_bible.sync_kit(main)
    var = Job(id="s-p1-h1", bible=main.bible)
    var.save()
    (var.dir / "sets").mkdir(parents=True)
    os.link(main.dir / "sets/shop_wide.svg", var.dir / "sets/shop_wide.svg")
    (design / "sets" / "shop_wide.svg").write_text("<svg>redrawn</svg>")
    s4_bible.sync_kit(var)
    assert (var.dir / "sets/shop_wide.svg").read_text() == "<svg>redrawn</svg>"
    assert (main.dir / "sets/shop_wide.svg").read_text() == "<svg>wide</svg>"     # the main's file was not touched


# ------------------------------------------------------------------------------------------------- render path


@pytest.fixture()
def paged(book, fakes, renders, monkeypatch, tmp_path):  # noqa: F811
    """The story's main part with a real design folder; the page rebuild is a stub that records its calls."""
    design = tmp_path / "design"
    write(design / "bible.json", {"characters": [], "story": {"title": "T"}, "style": {"direction": "dark_storybook"},
                                  "settings": [{"id": "shop", "angles": {"wide": {"svg": "sets/shop.svg",
                                                                                 "ground_y": 1500.0}}}]})
    (design / "sets").mkdir()
    (design / "sets" / "shop.svg").write_text("<svg>v1</svg>")
    job = Job.load(book.main.name)
    job.bible = str(design / "bible.json")
    job.save()
    s4_bible.sync_kit(job)
    old = time.time() - 100                    # the page and everything it was built from are older than "now"
    for f in book.main.rglob("*"):
        os.utime(f, (old, old))
    rebuilt = []
    monkeypatch.setattr(sv, "_rebuild_page", lambda job, cfg: (rebuilt.append(job.id),
                                                               (job.dir / "composition" / "index.html").write_text("new")))
    return design, rebuilt


def test_nothing_changed_means_no_rebuild(book, paged):
    design, rebuilt = paged
    before = (book.main / "sets" / "shop.svg").stat().st_mtime_ns
    sv.render_video(book.id, 1, None, {}, lambda s: None)
    assert rebuilt == [] and (book.main / "sets" / "shop.svg").stat().st_mtime_ns == before


def test_a_redrawn_set_rebuilds_the_page_before_rendering(book, paged, renders):
    design, rebuilt = paged
    (design / "sets" / "shop.svg").write_text("<svg>v2</svg>")
    sv.render_video(book.id, 1, None, {}, lambda s: None)
    assert (book.main / "sets" / "shop.svg").read_text() == "<svg>v2</svg>"
    assert rebuilt == [book.main.name] and len(renders) == 1
    assert (book.main / "composition" / "index.html").read_text() == "new"


@pytest.mark.parametrize("name", ["audio.wav", "plan.json", "creative_r0.json"])
def test_a_newer_input_rebuilds_the_page(book, paged, name):
    design, rebuilt = paged
    os.utime(book.main / name, None)
    sv.render_video(book.id, 1, None, {}, lambda s: None)
    assert rebuilt == [book.main.name]


def test_changed_geometry_refuses_to_render_a_wrong_page(book, paged, renders):
    design, rebuilt = paged
    b = json.loads((design / "bible.json").read_text())
    b["settings"][0]["angles"]["wide"]["ground_y"] = 1800.0
    write(design / "bible.json", b)
    with pytest.raises(stories.Conflict, match="settings\\[shop\\].angles.wide.*Stage the storyboard again"):
        sv.render_video(book.id, 1, None, {}, lambda s: None)
    assert rebuilt == [] and renders == []
    assert json.loads((book.main / "render.json").read_text())["status"] == "failed"
    with pytest.raises(stories.Conflict):          # the drawings were copied by now, but it is still refused
        sv.render_video(book.id, 1, None, {}, lambda s: None)


def test_fallback_assembles_from_the_newest_creative(book, fakes, monkeypatch):
    from reelgen.stages import s6_compose
    monkeypatch.delattr(s6_compose, "rebuild_page", raising=False)
    job = Job.load(book.main.name)
    sv._rebuild_page(job, {})
    assert fakes.composed[-1][0] == job.id and fakes.composed[-1][2] is None
