"""Library reuse for characters and places (reelgen/library_reuse.py): candidates, shortlist, the match call's checks,
apply, reuse never failing, the bible step's hook, the kit plan's `has_angles` and `_copy_library`'s stray files."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import library_reuse as lr
from reelgen.llm import LLM
from reelgen.studio import library, stories, story_design, story_steps

LOOK = "dark_storybook"
CAST_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"/></svg>'
SET_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304"><g id="ground" data-ground-y="1500"/></svg>')
SET_SVG_REV = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 2000"><g id="ground" data-ground-y="1400"/></svg>')


def put_item(lib: Path, kind: str, item_id: str, files: dict[str, str], preview: str, **item) -> Path:
    folder = lib / kind / item_id
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text)
    data = {"kind": kind, "id": item_id, "name": item_id.title(), "look": LOOK,
            "preview": f"/files/library/{kind}/{item_id}/{preview}?v=1", **item}
    (folder / "item.json").write_text(json.dumps(data))
    return folder


def spec(**kw) -> dict:
    return {"id": "x", "name": "Spec Name", "role": "spec role", "age": "62", "look": "bald round head, thick white moustache",
            "outfit": "grey kurta", "accessories": ["round glasses"], "palette": {"skin": "#aaa"},
            "personality": "spec personality", "acting_notes": "spec notes", "gestures": ["spec gesture"],
            "signature": "a huge moustache", "stance": "hip", **kw}


@pytest.fixture()
def lib(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    lib = tmp_path / "library"
    monkeypatch.setattr(library, "LIB", lib)
    monkeypatch.setattr(library, "WORK", tmp_path / "libwork")
    # cast: dadu (front, side, sitting, plus a stray of another character), kid (front only), noir (another look), old (retired)
    d = put_item(lib, "cast", "dadu", {"dadu.svg": CAST_SVG, "dadu_side.svg": CAST_SVG, "dadu_sitting.svg": CAST_SVG,
                                       "other_back.svg": CAST_SVG}, "dadu.svg", summary="old grandfather")
    (d / "spec.json").write_text(json.dumps(spec()))
    k = put_item(lib, "cast", "kid", {"kid.svg": CAST_SVG}, "kid.svg", summary="schoolboy")
    (k / "spec.json").write_text(json.dumps(spec(age="9", look="spiky hair", outfit="school uniform")))
    put_item(lib, "cast", "noir", {"noir.svg": CAST_SVG}, "noir.svg", look="other_look")
    put_item(lib, "cast", "old", {"old.svg": CAST_SVG}, "old.svg", retired=True)
    put_item(lib, "cast", "nodrawing", {}, "missing.svg")
    # sets: kitchen (wide + reverse), shop (wide), another look, retired
    put_item(lib, "sets", "kitchen_night", {"kitchen_night_wide.svg": SET_SVG, "kitchen_night_reverse.svg": SET_SVG_REV},
             "kitchen_night_wide.svg", tags=["wide", "reverse"], origin="olds", summary="a night kitchen",
             facts=[{"label": "Time of day", "value": "midnight"}, {"label": "Lighting", "value": "one bulb"}])
    put_item(lib, "sets", "shop_day", {"shop_day_wide.svg": SET_SVG}, "shop_day_wide.svg", tags=["wide"], summary="a day shop")
    put_item(lib, "sets", "far", {"far_wide.svg": SET_SVG}, "far_wide.svg", tags=["wide"], look="other_look")
    put_item(lib, "sets", "gone", {"gone_wide.svg": SET_SVG}, "gone_wide.svg", tags=["wide"], retired=True)
    # the origin story's bible, with the place's full description and camera
    origin = tmp_path / "libwork" / "olds-design"
    origin.mkdir(parents=True)
    (origin / "bible.json").write_text(json.dumps({"settings": [{"id": "k", "description": "A cramped steel-sink kitchen at midnight",
        "angles": {"wide": {"svg": "sets/kitchen_night_wide.svg", "camera": "front"},
                   "reverse": {"svg": "sets/kitchen_night_reverse.svg", "camera": "reverse"}}}]}))
    return lib


def bible() -> dict:
    return {"characters": [{"id": "dada", "name": "Dada", "role": "grandfather", "age": "70", "look": "bald, white moustache",
                            "outfit": "kurta", "personality": "stern", "acting_notes": "glares", "gestures": ["g"]},
                           {"id": "boy", "name": "Boy", "role": "the grandson", "age": "9", "look": "spiky hair"}],
            "settings": [{"id": "kit", "name": "Kitchen", "description": "a kitchen at midnight, one bulb"},
                         {"id": "temple", "name": "Temple", "description": "a hill temple at dawn"}]}


class FakeLLM:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def ask(self, name, variables, **kw):
        self.calls.append((name, variables, kw))
        kw["validate"](self.answer)
        return self.answer


def row(i, lib_id="", conf=0.9, why="fits"):
    return {"id": i, "library_id": lib_id, "confidence": conf, "why": why}


# ------------------------------------------------------------------------------------------------- candidates


def test_candidates_filter_by_look_retired_and_preview_and_read_spec_and_views(lib):
    cast = {c["id"]: c for c in lr.candidates("cast", LOOK)}
    assert set(cast) == {"dadu", "kid"}                       # not another look, retired, or without a drawing
    d = cast["dadu"]
    assert d["age"] == "62" and d["outfit"] == "grey kurta" and d["signature"] == "a huge moustache"
    assert d["views"] == ["side"] and d["poses"] == ["sitting"]    # the stray other_back.svg is not dadu's back view
    assert cast["kid"]["views"] == [] and cast["kid"]["age"] == "9"
    sets = {c["id"]: c for c in lr.candidates("sets", LOOK)}
    assert set(sets) == {"kitchen_night", "shop_day"}
    k = sets["kitchen_night"]
    assert k["tags"] == ["wide", "reverse"] and k["time of day"] == "midnight" and k["lighting"] == "one bulb"
    assert k["description"].startswith("A cramped steel-sink kitchen")      # from the origin story's bible
    assert "description" not in sets["shop_day"]
    assert lr.candidates("cast", "no-such-look") == []


def test_candidates_text_is_short(lib):
    (lib / "cast" / "kid" / "spec.json").write_text(json.dumps(spec(look="x" * 900)))
    kid = next(c for c in lr.candidates("cast", LOOK) if c["id"] == "kid")
    assert len(kid["look"]) <= lr.SHORT


def test_origin_bible_falls_back_to_the_archive(lib, tmp_path):
    (tmp_path / "libwork" / "olds-design" / "bible.json").rename(tmp_path / "moved.json")
    arch = lib / "archive" / "stories" / "olds-design"
    arch.mkdir(parents=True)
    (arch / "bible.json").write_text((tmp_path / "moved.json").read_text())
    k = next(c for c in lr.candidates("sets", LOOK) if c["id"] == "kitchen_night")
    assert k["description"].startswith("A cramped")


# ------------------------------------------------------------------------------------------------- shortlist


def test_shortlist_ranks_by_overlap_and_caps_at_k():
    cands = [{"id": "a", "name": "tea stall"}, {"id": "b", "name": "old grandfather moustache"},
             {"id": "c", "name": "grandfather"}, {"id": "d", "name": "robot"}]
    got = lr.shortlist("an old grandfather with a moustache", cands, k=2)
    assert [c["id"] for c in got] == ["b", "c"]
    assert [c["id"] for c in lr.shortlist("nothing here zzz", cands, k=10)] == ["a", "b", "c", "d"]   # ties keep order
    assert lr.shortlist("grandfather", [], k=3) == []


# ------------------------------------------------------------------------------------------------- match


def test_match_keeps_confident_matches_only(lib):
    llm = FakeLLM({"characters": [row("dada", "dadu", 0.95), row("boy", "kid", 0.5)],
                   "settings": [row("kit", "kitchen_night", 0.85), row("temple", "")]})
    got = lr.match(bible(), LOOK, {"model_default": "m"}, llm)
    assert [r["id"] for r in got["characters"]] == ["dada"] and [r["id"] for r in got["settings"]] == ["kit"]
    name, variables, kw = llm.calls[0]
    assert name == "library_reuse" and kw["effort"] == "low" and kw["model"] == "m" and kw["retries"] == 2
    assert "dadu" in variables["characters"] and "kitchen_night" in variables["settings"] and variables["look"] == LOOK
    assert lr.match(bible(), LOOK, {"model_default": "m", "library_reuse_min": 0.4}, FakeLLM(llm.answer))["characters"][1]["id"] == "boy"


def test_match_validation(lib):
    asked = {"characters": {"dada": ["dadu", "kid"], "boy": ["dadu", "kid"]}, "settings": {"kit": ["kitchen_night"]}}
    check = lr._validator(asked)
    ok = {"characters": [row("dada", "dadu"), row("boy", "kid")], "settings": [row("kit", "kitchen_night")]}
    check(ok)
    for bad in (
            {**ok, "characters": [row("dada", "dadu"), row("ghost", "kid")]},                  # unknown bible id
            {**ok, "characters": [row("dada", "dadu")]},                                       # boy unanswered
            {**ok, "characters": [row("dada", "dadu"), row("boy", "other")]},                  # not shortlisted
            {**ok, "characters": [row("dada", "dadu"), row("boy", "dadu")]},                   # item used twice
            {**ok, "characters": [row("dada", "dadu", 1.5), row("boy", "kid")]},               # confidence out of range
            {**ok, "settings": [row("kit", "kitchen_night"), row("kit", "")]}):                # answered twice
        with pytest.raises(ValueError):
            check(bad)


def test_match_skips_the_call_when_nothing_is_in_the_library(lib):
    llm = FakeLLM({})
    assert lr.match(bible(), "no-such-look", {"model_default": "m"}, llm) == {"characters": [], "settings": []}
    assert llm.calls == []


# ------------------------------------------------------------------------------------------------- apply


def test_apply_character_keeps_the_story_and_copies_only_looks(lib, tmp_path):
    bp = tmp_path / "design" / "bible.json"
    bp.parent.mkdir()
    bp.write_text(json.dumps(bible()))
    rec = lr.apply("s", bp, {"characters": [row("dada", "dadu")], "settings": []}, lib)
    d = json.loads(bp.read_text())["characters"][0]
    assert (d["id"], d["name"], d["role"], d["age"], d["personality"], d["acting_notes"], d["gestures"]) == (
        "dada", "Dada", "grandfather", "70", "stern", "glares", ["g"])
    assert d["look"] == "bald round head, thick white moustache" and d["outfit"] == "grey kurta"
    assert d["accessories"] == ["round glasses"] and d["signature"] == "a huge moustache" and d["stance"] == "hip"
    assert d["library_id"] == "dadu" and "svg" not in d
    assert json.loads(bp.read_text())["characters"][1].get("library_id") is None
    assert rec["characters"][0]["library_id"] == "dadu" and "at" in rec
    assert json.loads(bp.read_text())["reuse"] == rec


def test_apply_place_copies_angles_and_keeps_the_setting(lib, tmp_path):
    bp = tmp_path / "design" / "bible.json"
    bp.parent.mkdir()
    bp.write_text(json.dumps(bible()))
    rec = lr.apply("s", bp, {"characters": [], "settings": [row("kit", "kitchen_night", why="same kitchen")]}, lib)
    s = json.loads(bp.read_text())["settings"][0]
    assert s["id"] == "kit" and s["name"] == "Kitchen" and s["description"] == "a kitchen at midnight, one bulb"
    assert s["library_id"] == "kitchen_night" and set(s["angles"]) == {"wide", "reverse"}
    wide, rev = s["angles"]["wide"], s["angles"]["reverse"]
    assert wide["svg"] == "sets/kit_wide.svg" and wide["viewbox"] == [1296.0, 2304.0] and wide["ground_y"] == 1500
    assert rev["viewbox"] == [1000.0, 2000.0] and rev["ground_y"] == 1400 and rev["camera"] == "reverse"
    assert wide["description"] == "" and "layers" in wide
    assert (bp.parent / "sets" / "kit_reverse.svg").read_text() == SET_SVG_REV
    assert rec["settings"][0]["why"] == "same kitchen" and rec["settings"][0]["angles"] == ["wide", "reverse"]
    assert json.loads(bp.read_text())["settings"][1].get("library_id") is None


# ------------------------------------------------------------------------------------------------- reuse


def make_story(env, **kw):  # noqa: F811
    s = new_story(**kw)
    bp = stories.abs_path(stories.load_raw(s.id)["bible"])
    bp.parent.mkdir(parents=True, exist_ok=True)
    bp.write_text(json.dumps(bible()))
    return s.id, bp


def test_reuse_applies_and_reports(env, lib, monkeypatch):  # noqa: F811
    sid, bp = make_story(env)
    steps = []
    llm = FakeLLM({"characters": [row("dada", "dadu"), row("boy", "")], "settings": [row("kit", "kitchen_night"), row("temple", "")]})
    rec = lr.reuse(sid, {"model_default": "m"}, steps.append, llm=llm, lib=lib)
    assert [r["library_id"] for r in rec["characters"]] == ["dadu"] and [r["id"] for r in rec["settings"]] == ["kit"]
    assert steps and steps[0].startswith("Reused from the library:") and "Dada" in steps[0] and "Kitchen" in steps[0]
    assert json.loads(bp.read_text())["characters"][0]["library_id"] == "dadu"


def test_reuse_skips(env, lib):  # noqa: F811
    sid, bp = make_story(env)
    llm = FakeLLM({"characters": [row("dada", ""), row("boy", "")], "settings": [row("kit", ""), row("temple", "")]})
    assert lr.reuse(sid, {"library_reuse": False}, print, llm=llm, lib=lib) is None
    assert lr.reuse(sid, {"model_default": "m"}, print, llm=llm, lib=lib) is None      # nothing kept
    assert "reuse" not in json.loads(bp.read_text())

    def cast_from(fresh):
        fresh["cast_from"] = "earlier"
    stories.update_raw(sid, cast_from)
    assert lr.reuse(sid, {"model_default": "m"}, print, llm=FakeLLM({}), lib=lib) is None
    assert llm.calls == [] or all(c[0] == "library_reuse" for c in llm.calls)


def test_reuse_never_raises(env, lib, monkeypatch):  # noqa: F811
    sid, bp = make_story(env)
    steps = []

    def boom(*a, **k):
        raise RuntimeError("model down")
    monkeypatch.setattr(lr, "match", boom)
    assert lr.reuse(sid, {"model_default": "m"}, steps.append, lib=lib) is None
    assert steps and "model down" in steps[0]
    assert lr.reuse("no-such-story", {"model_default": "m"}, steps.append, lib=lib) is None


def test_reuse_with_nothing_in_the_library_makes_no_call(env, tmp_path, monkeypatch):  # noqa: F811
    sid, _ = make_story(env)
    monkeypatch.setattr(lr, "match", lambda *a, **k: pytest.fail("no call expected"))
    assert lr.reuse(sid, {"model_default": "m"}, print, lib=tmp_path / "empty") is None


# ------------------------------------------------------------------------------------------------- the bible step


def test_bible_step_calls_reuse_for_a_new_cast_only(env, monkeypatch):  # noqa: F811
    s = new_story()
    calls = []
    monkeypatch.setattr(story_steps.library_reuse, "reuse", lambda sid, cfg, *a, **k: calls.append(sid))
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    fresh = {"story": {"title": "T"}, "characters": [{"id": "a", "name": "A", "look": "l"}], "settings": []}
    monkeypatch.setattr(LLM, "ask", lambda self, name, variables, **kw: json.loads(json.dumps(fresh)))
    story_steps._run_bible(stories.load_raw(s.id), {"model_compose": "m"}, None)
    assert calls == [s.id]
    # a redo whose characters are already drawn does not ask the library again
    bp = stories.abs_path(stories.load_raw(s.id)["bible"])
    b = json.loads(bp.read_text())
    b["characters"][0]["svg"] = "characters/a.svg"
    bp.write_text(json.dumps(b))
    story_steps._run_bible(stories.load_raw(s.id), {"model_compose": "m"}, "funnier")
    assert calls == [s.id]


# ------------------------------------------------------------------------------------------------- the kit plan


def test_plan_variables_pass_the_drawn_angle_names():
    b = {"style": {"direction": LOOK}, "characters": [],
         "settings": [{"id": "kit", "name": "K", "angles": {"wide": {"svg": "sets/kit_wide.svg", "viewbox": [1, 2]},
                                                              "reverse": {"svg": "x"}}},
                      {"id": "temple", "name": "T"}]}
    v = story_design._plan_variables(b, {"scenes": []})
    sets = json.loads(v["settings"])
    assert sets[0]["has_angles"] == ["wide", "reverse"] and "angles" not in sets[0] and "viewbox" not in v["settings"]
    assert "has_angles" not in sets[1]
    assert "has_angles" in LLM.render_prompt(None, "studio_design_plan", {"style": "", "characters": "", "settings": "",
                                                                            "scenes": ""})


# ------------------------------------------------------------------------------------------------- _copy_library


def test_copy_library_ignores_stray_files(env, monkeypatch):  # noqa: F811
    from test_studio_design import MEAS, SVG, bible as design_bible
    from reelgen import design, poses
    folder = env / "library" / "cast" / "night_caller"
    folder.mkdir(parents=True)
    (folder / "item.json").write_text(json.dumps({"kind": "cast", "id": "night_caller", "name": "N",
                                                  "preview": "/files/library/cast/night_caller/night_caller.svg?v=1"}))
    (folder / "spec.json").write_text("{}")
    for n in ("night_caller", "night_caller_side", "night_caller_sitting", "other_back", "other_sitting"):
        (folder / f"{n}.svg").write_text(SVG)
    bdir = env / "bd"
    bdir.mkdir()
    bp = bdir / "bible.json"
    b = design_bible()
    b["characters"][0]["library_id"] = "night_caller"
    bp.write_text(json.dumps(b))
    monkeypatch.setattr(design, "measure_svgs", lambda cfg, svgs, vbs=None: {k: MEAS for k in svgs})
    monkeypatch.setattr(design, "char_rig", lambda svg, m: {"bbox": m["bbox"]})
    monkeypatch.setattr(poses, "_rig", lambda svg, m: {"bbox": m["bbox"]})
    story_design._copy_library(bp, {}, b["characters"][0])
    ravi = json.loads(bp.read_text())["characters"][0]
    assert "back" not in ravi["views"] and "side" in ravi["views"] and "sitting" in ravi["poses"] and "lying" not in ravi["poses"]
    assert sorted(ravi["library_drawings"]) == ["characters/ravi.svg", "characters/ravi_side.svg", "characters/ravi_sitting.svg"]
    assert not (bdir / "characters" / "ravi_back.svg").exists()
