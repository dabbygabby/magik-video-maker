"""Studio design steps: cast drawings, the kit plan, single redraws and the design view (no Claude, no Chrome)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_studio_stories import env, fake_script, new_story  # noqa: F401 - env is a fixture

from reelgen import design, poses
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.studio import library, stories, story_design

REAL_CAST_VIEWS = story_design._cast_views     # tests that draw the other angles put it back

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"/></svg>'
MEAS = {"bbox": [0, 0, 1, 1], "parts": {"head": [0, 0, 1, 1]}}
LONG = "x" * 450


def bible() -> dict:
    return {"story": {"mood": "warm"}, "style": {"direction": "dark_storybook"},
            "characters": [{"id": "ravi", "name": "Ravi", "role": "shopkeeper", "palette": {"skin": "#aaa"}},
                           {"id": "mina", "name": "Mina", "role": "wife", "palette": {"skin": "#bbb"}}],
            "settings": [{"id": "shop", "name": "Shop", "description": "small"},
                         {"id": "home", "name": "Home", "description": "flat"}]}


def plan(**kw) -> dict:
    p = {"angles": [{"setting": "shop", "name": "wide", "description": "d", "brief": LONG, "ground_y": 1300},
                    {"setting": "home", "name": "room", "description": "d", "brief": LONG, "ground_y": 1300}],
         "props": [{"id": "coin", "name": "Coin", "brief": "y" * 130, "width": 100, "height": 100, "grip": "the edge"}],
         "poses": [{"character": "ravi", "pose": "sitting", "brief": "on a stool"}],
         "views": ["ravi"]}
    p.update(kw)
    return p


@pytest.fixture()
def story(env, monkeypatch):  # noqa: F811
    s = new_story()
    bdir = env / "work" / f"{s.id}-design"
    bdir.mkdir(parents=True)
    (bdir / "bible.json").write_text(json.dumps(bible()))
    (env / "work" / s.id / "script.json").parent.mkdir(exist_ok=True)
    (env / "work" / s.id / "script.json").write_text(json.dumps(fake_script()))
    raw = stories.load_raw(s.id)
    raw["bible"] = stories.rel_path(bdir / "bible.json")
    stories.save_raw(raw)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(design, "measure_svgs", lambda cfg, svgs, vbs=None: {k: MEAS for k in svgs})
    monkeypatch.setattr(design, "char_rig", lambda svg, m: {"bbox": m["bbox"]})
    monkeypatch.setattr(poses, "_rig", lambda svg, m: {"bbox": m["bbox"]})
    # the Cast step's other angles (decision 0030) are tested on their own; elsewhere the step draws fronts only
    monkeypatch.setattr(story_design, "_cast_views", lambda *a, **k: None)
    return SimpleNamespace(id=s.id, bdir=bdir, bp=bdir / "bible.json")


def load(s) -> dict:
    return json.loads(s.bp.read_text())


def draw_fake(monkeypatch, calls: list, fail: set | None = None):
    def fake(llm, cfg, name, variables, check):
        c = variables["character"]
        calls.append(c)
        if c["id"] in (fail or set()):
            raise StageError("it would not draw")
        return SVG, 1, MEAS, "notes"

    monkeypatch.setattr(design, "_draw", fake)


def cast(s, note=None, item=None):
    story_design.run_cast(stories.load_raw(s.id), {"model_compose": "m"}, note, item, lambda t: None)


def test_cast_draws_missing_only_and_item_redraw_clears_extras(story, monkeypatch):
    calls: list = []
    draw_fake(monkeypatch, calls)
    monkeypatch.setattr(story_design, "_cast_views", REAL_CAST_VIEWS)
    cast(story)
    fronts = [c for c in calls if "rig_requirements" in c]     # the other angles (decision 0030) are drawn after
    assert {c["id"] for c in fronts} == {"ravi", "mina"} and len(calls) == 2 + 2 * 3
    b = load(story)
    ravi = b["characters"][0]
    assert ravi["svg"] == "characters/ravi.svg" and (story.bdir / "characters/ravi.svg").is_file()
    assert ravi["poses"]["standing"]["svg"] == "characters/ravi.svg" and ravi["views"]["front"]
    assert "change_request" not in fronts[0]
    assert set(ravi["views"]) == {"front", "three_quarter", "side", "back"}
    calls.clear()
    cast(story)  # everything drawn: nothing to do
    assert calls == []
    ravi["views"]["three_quarter"] = {"svg": "x"}
    ravi["poses"]["sitting"] = {"svg": "y"}
    ravi["library_id"], ravi["library_drawings"] = "lib", ["characters/ravi.svg"]
    story.bp.write_text(json.dumps(b))
    cast(story, "older", {"kind": "character", "id": "ravi"})
    assert {c["id"] for c in calls} == {"ravi"} and calls[0]["change_request"] == "older"
    assert len(calls) == 1 + 3       # a new front: its three other angles are drawn again from it
    ravi = load(story)["characters"][0]
    assert "library_id" not in ravi and "library_drawings" not in ravi
    assert ravi["views"]["three_quarter"]["svg"] == "characters/ravi_three_quarter.svg"
    assert list(ravi["poses"]) == ["standing"]
    with pytest.raises(ValueError):
        cast(story, None, {"kind": "prop", "id": "coin"})
    with pytest.raises(KeyError):
        cast(story, None, {"kind": "character", "id": "nobody"})


def test_cast_failure_names_character_and_keeps_others(story, monkeypatch):
    draw_fake(monkeypatch, [], fail={"mina"})
    with pytest.raises(StageError, match="Mina: it would not draw"):
        cast(story)
    chars = {c["id"]: c for c in load(story)["characters"]}
    assert chars["ravi"]["svg"] == "characters/ravi.svg" and "svg" not in chars["mina"]


def test_cast_copies_library_character(story, env, monkeypatch):
    folder = env / "library" / "cast" / "lib-ravi"
    folder.mkdir(parents=True)
    (folder / "item.json").write_text(json.dumps({
        "kind": "cast", "id": "lib-ravi", "name": "Library Ravi", "preview": "/files/library/cast/lib-ravi/lib-ravi.svg?v=1"}))
    (folder / "spec.json").write_text(json.dumps({"design_notes": "from lib"}))
    for n in ("lib-ravi", "lib-ravi_sitting", "lib-ravi_three_quarter", "x_back"):   # x_back is a stray
        (folder / f"{n}.svg").write_text(SVG)
    b = load(story)
    b["characters"][0]["library_id"] = "lib-ravi"
    story.bp.write_text(json.dumps(b))
    calls: list = []
    draw_fake(monkeypatch, calls)
    cast(story)
    assert [c["id"] for c in calls] == ["mina"]
    ravi = load(story)["characters"][0]
    assert ravi["poses"]["sitting"]["svg"] == "characters/ravi_sitting.svg"
    assert ravi["views"]["three_quarter"]["svg"] == "characters/ravi_three_quarter.svg"
    assert set(ravi["library_drawings"]) == {"characters/ravi.svg", "characters/ravi_sitting.svg",
                                             "characters/ravi_three_quarter.svg"}
    assert ravi["design_notes"] == "from lib" and (story.bdir / "characters/ravi_sitting.svg").is_file()
    d = story_design.design_view(story.id)
    r = d.characters[0]
    assert r.front.from_library and [e.label for e in r.extras] == ["Three-quarter", "Sitting"]
    assert all(e.from_library for e in r.extras) and not d.characters[1].front.from_library


class Kit:
    """Fake plan and fake drawing functions that record their arguments and write the bible like the real ones."""

    def __init__(self, story, monkeypatch, plan_data):
        self.s, self.plan, self.calls = story, plan_data, {}
        self.asked: list = []
        self.fail: dict = {}
        monkeypatch.setattr(LLM, "ask", self.ask)
        monkeypatch.setattr(design, "ensure_views", lambda bp, cfg, characters=None, force=False, notes=None,
                            views=("three_quarter",): self.rec("views", characters=characters, notes=notes, views=views))
        monkeypatch.setattr(design, "ensure_props", lambda bp, cfg, props=None, force=False: self.rec("props", props=props))
        monkeypatch.setattr(design, "ensure_set_angles", lambda bp, cfg, sid, angles=None, force=False:
                            self.rec(f"angles:{sid}", angles=angles))
        monkeypatch.setattr(design, "ensure_pose_drawings", lambda bp, cfg, cid, briefs, force=False:
                            self.pose(cid, tuple(briefs), briefs))

    def ask(self, name, variables, **kw):
        assert name == "studio_design_plan"
        self.asked.append((variables, kw))
        kw["validate"](self.plan)
        return self.plan

    def rec(self, key, **kw):
        self.calls[key] = kw

        def fn(b):
            for pid in kw.get("props") or {}:
                b.setdefault("props", {})[pid] = {"svg": f"props/{pid}.svg"}
                self.write(f"props/{pid}.svg")
            for cid in kw.get("characters") or []:
                next(c for c in b["characters"] if c["id"] == cid).setdefault("views", {})["three_quarter"] = {
                    "svg": f"characters/{cid}_three_quarter.svg"}
                self.write(f"characters/{cid}_three_quarter.svg")
            for name in kw.get("angles") or []:
                sid = key.split(":")[1]
                next(s for s in b["settings"] if s["id"] == sid).setdefault("angles", {})[name] = {"svg": f"sets/{sid}_{name}.svg"}
                self.write(f"sets/{sid}_{name}.svg")

        design._update(self.s.bp, fn)
        return {"done": {}, "failed": self.fail.get(key, {}), "skipped": []}

    def pose(self, cid, names, briefs):
        self.calls[f"pose:{cid}"] = {"poses": names, "briefs": briefs}

        def fn(b):
            c = next(c for c in b["characters"] if c["id"] == cid)
            for n in names:
                c.setdefault("poses", {})[n] = {"svg": f"characters/{cid}_{n}.svg"}
                self.write(f"characters/{cid}_{n}.svg")

        design._update(self.s.bp, fn)
        return {"done": {}, "failed": {f"{c} {p}": e for c, p, e in self.fail.get(f"pose:{cid}", [])}, "skipped": []}

    def write(self, rel):
        (self.s.bdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.s.bdir / rel).write_text(SVG)


def kit(s, note=None, item=None):
    story_design.run_kit(stories.load_raw(s.id), {"model_compose": "m"}, note, item, lambda t: None)


def drawn_cast(story, monkeypatch):
    draw_fake(monkeypatch, [])
    cast(story)


def test_kit_plans_draws_and_redraws_only_changes(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    k = Kit(story, monkeypatch, plan())
    kit(story)
    spec = json.loads((story.bdir / "design_spec.json").read_text())
    assert (story.bdir / "design_plan.json").is_file() and spec["bible"].endswith("bible.json") and spec["rig"] == []
    assert spec["props"]["coin"] == {"name": "Coin", "brief": "y" * 130, "viewbox": [100, 100], "ground": [50, 100],
                                     "groups": {}, "anchors": {"grip": "the edge"}, "min_fill": 0.75}
    assert spec["poses"] == {"ravi": ["sitting"]} and spec["pose_briefs_by_char"] == {"ravi": {"sitting": "on a stool"}}
    assert spec["views"] == ["ravi"] and spec["angles"]["shop"]["wide"]["ground_y"] == 1300
    assert set(k.calls) == {"views", "props", "angles:shop", "angles:home", "pose:ravi"}
    assert k.calls["props"]["props"]["coin"]["viewbox"] == (100, 100)
    assert k.calls["pose:ravi"] == {"poses": ("sitting",), "briefs": {"sitting": "on a stool"}}
    assert "Part 1 · p1s1 · shop" in k.asked[0][0]["scenes"]
    # second run: one angle brief changed -> only that angle is redrawn
    k.calls.clear()
    k.plan = plan(angles=[{**plan()["angles"][0], "brief": LONG + "more"}, plan()["angles"][1]])
    kit(story, "darker")
    assert set(k.calls) == {"angles:shop"} and k.asked[-1][1]["note"] == "darker"
    assert k.asked[-1][1]["previous"]["props"][0]["id"] == "coin"
    # third run: the home room and the prop leave the plan
    k.calls.clear()
    k.plan = plan(angles=[plan()["angles"][0], {**plan()["angles"][1], "setting": "home", "name": "other"}], props=[])
    kit(story)
    b = load(story)
    assert "coin" not in b["props"] and "room" not in b["settings"][1]["angles"] and "other" in k.calls["angles:home"]["angles"]
    assert (story.bdir / "props/coin.svg").is_file()
    # a failed pose names the picture
    k.plan = plan(poses=[{"character": "mina", "pose": "lying", "brief": "b"}])
    k.fail["pose:mina"] = [("mina", "lying", "bad\nlegs")]
    with pytest.raises(StageError, match="mina lying: bad legs"):
        kit(story)


def test_kit_needs_cast_and_redraws_one_item(story, monkeypatch):
    k = Kit(story, monkeypatch, plan())
    with pytest.raises(ValueError, match="Draw the cast first"):
        kit(story)
    drawn_cast(story, monkeypatch)
    with pytest.raises(ValueError, match="Run Sets and props first"):
        kit(story, None, {"kind": "prop", "id": "coin"})
    kit(story)
    k.calls.clear()
    kit(story, "bigger", {"kind": "prop", "id": "coin"})
    assert k.calls["props"]["props"]["coin"]["brief"].endswith("keep everything else): bigger")
    kit(story, "wider", {"kind": "angle", "setting": "shop", "id": "wide"})
    assert k.calls["angles:shop"]["angles"]["wide"]["brief"].endswith(": wider")
    kit(story, "n", {"kind": "view", "id": "ravi"})
    assert k.calls["views"]["notes"] == {"ravi": "n"}
    kit(story, "n", {"kind": "pose", "id": "ravi", "pose": "sitting"})
    assert k.calls["pose:ravi"]["briefs"]["sitting"].startswith("on a stool")
    with pytest.raises(ValueError, match="Cast drawings"):
        kit(story, None, {"kind": "character", "id": "ravi"})
    k.fail["props"] = {"coin": "no good"}
    with pytest.raises(StageError, match="coin: no good"):
        kit(story, None, {"kind": "prop", "id": "coin"})


def test_plan_validator_rejects_bad_plans():
    check = story_design.plan_validator(bible())
    check(plan(angles=[plan()["angles"][0], plan()["angles"][1]]))
    cases = [
        (plan(angles=[plan()["angles"][0]]), "setting home has no angle"),
        (plan(angles=[{**plan()["angles"][0], "ground_y": 900}, plan()["angles"][1]]), "ground_y 900"),
        (plan(props=[{**plan()["props"][0], "id": f"p{i}"} for i in range(5)]), "at most 4"),
        (plan(poses=[{"character": "ghost", "pose": "lying", "brief": "b"}]), "ghost"),
        (plan(angles=[{**plan()["angles"][0], "brief": "short"}, plan()["angles"][1]]), "at least 400"),
        (plan(views=["a", "b", "c", "d"]), "at most 3"),
    ]
    for bad, msg in cases:
        with pytest.raises(ValueError, match=msg):
            check(bad)


def test_design_view_planned_and_drawn(story, monkeypatch):
    drawn_cast(story, monkeypatch)
    d = story_design.design_view(story.id)
    assert not d.planned and d.characters[0].front.src and "?v=" in d.characters[0].front.src
    k = Kit(story, monkeypatch, plan())
    k.rec = lambda key, **kw: {"done": {}, "failed": {}, "skipped": []}  # plan saved, nothing drawn
    monkeypatch.setattr(design, "ensure_pose_drawings", lambda *a, **kw: {"done": {}, "failed": {}, "skipped": []})
    kit(story)
    d = story_design.design_view(story.id)
    assert d.planned
    angle = d.sets[0].angles[0]
    assert angle.ref.kind == "angle" and angle.src is None and angle.brief == LONG and angle.label == "Wide"
    assert d.props[0].src is None and d.props[0].label == "Coin"
    assert [e.label for e in d.characters[0].extras] == ["Three-quarter", "Sitting"]
    assert all(e.src is None for e in d.characters[0].extras)
    Kit(story, monkeypatch, plan()).write("sets/shop_wide.svg")
    b = load(story)
    b["settings"][0]["angles"] = {"wide": {"svg": "sets/shop_wide.svg"}}
    story.bp.write_text(json.dumps(b))
    assert "?v=" in story_design.design_view(story.id).sets[0].angles[0].src


def test_run_step_item_rules(story):
    with pytest.raises(ValueError):
        stories.run_step(story.id, "script", None, {"kind": "character", "id": "ravi"})
    with pytest.raises(stories.Conflict):
        stories.run_step(story.id, "cast", None, {"kind": "character", "id": "ravi"})


def test_cast_copies_a_library_characters_rig_and_a_redraw_drops_it(story, env, monkeypatch):
    import shutil
    from pathlib import Path
    folder = env / "library" / "cast" / "lib-ravi"
    folder.mkdir(parents=True)
    (folder / "item.json").write_text(json.dumps({
        "kind": "cast", "id": "lib-ravi", "name": "Library Ravi", "preview": "/files/library/cast/lib-ravi/lib-ravi.svg?v=1"}))
    (folder / "spec.json").write_text("{}")
    (folder / "lib-ravi.svg").write_text(SVG)
    shutil.copyfile(Path(__file__).parent / "fixtures/rig/arjun_rig.json", folder / "hose.json")
    b = load(story)
    b["characters"][0]["library_id"] = "lib-ravi"
    story.bp.write_text(json.dumps(b))
    calls: list = []
    draw_fake(monkeypatch, calls)
    cast(story)
    ravi = load(story)["characters"][0]
    assert ravi["hose"] == {"file": "characters/ravi_hose.json", "stances": ["sitting"]}
    assert (story.bdir / "characters/ravi_hose.json").is_file()
    sitting = ravi["poses"]["sitting"]                       # a stance only the rig plays: no drawing of its own
    # the fixture's fake measurement has only a body box: it moves down by the stance's body offset (78)
    assert sitting["hose"] is True and "svg" not in sitting and sitting["rig"]["bbox"][1] == MEAS["bbox"][1] + 78
    assert "hose" not in load(story)["characters"][1]
    # the same character without a rig in the library loses the old one
    (folder / "hose.json").unlink()
    story_design._copy_hose(story.bp, "ravi", folder / "hose.json", SVG)
    ravi = load(story)["characters"][0]
    assert "hose" not in ravi and "sitting" not in ravi["poses"]
    # a redraw gives a new drawing, so a rig made from the old one goes
    b = load(story)
    b["characters"][0]["hose"] = {"file": "characters/ravi_hose.json", "stances": []}
    story.bp.write_text(json.dumps(b))
    cast(story, "older", {"kind": "character", "id": "ravi"})
    assert "hose" not in load(story)["characters"][0]


def test_cast_rigs_a_new_drawing_when_it_converts_and_says_why_when_not(story, monkeypatch):
    from pathlib import Path
    from reelgen import rig_convert
    rig = json.loads((Path(__file__).parent / "fixtures/rig/arjun_rig.json").read_text())
    answers = {"ravi": {"ok": True, "rig": rig, "problems": [], "notes": ["one hand keeps its drawn shape"]},
               "mina": {"ok": False, "rig": None, "problems": ["the right hand holds a stick drawn inside the arm"], "notes": []}}
    monkeypatch.setattr(rig_convert, "convert", lambda svg, cfg, cid=None: answers[cid])
    draw_fake(monkeypatch, [])
    cast(story)
    ravi, mina = load(story)["characters"][:2]
    assert ravi["hose"]["file"] == "characters/ravi_hose.json" and ravi["hose_report"]["ok"] is True
    saved = json.loads((story.bdir / "characters/ravi_hose.json").read_text())
    assert saved["drawing_sha1"]                                  # tied to the drawing it was made from
    assert "hose" not in mina and mina["hose_report"] == {"ok": False, "notes": [], "problems": [
        "the right hand holds a stick drawn inside the arm"]}
    assert not (story.bdir / "characters/mina_hose.json").exists()
    # a converter that blows up never fails the drawing
    def boom(svg, cfg, cid=None):
        raise RuntimeError("no browser")
    monkeypatch.setattr(rig_convert, "convert", boom)
    cast(story, "older", {"kind": "character", "id": "ravi"})
    ravi = load(story)["characters"][0]
    assert "hose" not in ravi and "no browser" in ravi["hose_report"]["problems"][0]
    assert not (story.bdir / "characters/ravi_hose.json").exists()


# ------------------------------------------------------------------------- characters built from a look's drawings


class Body:
    """Fakes reelgen.looktrace.body: records the briefs and answers with scripted candidates per character."""

    def __init__(self, monkeypatch, tmp_path, cands=None):
        from reelgen.looktrace import body, kit
        self.rig = json.loads((__import__("pathlib").Path(__file__).parent / "fixtures/rig/arjun_rig.json").read_text())
        self.look = tmp_path / "somelook"
        self.look.mkdir(exist_ok=True)
        self.briefs: list = []
        self.spec_calls = 0
        self.kit_calls = 0
        self.cands = cands if cands is not None else {}
        self.lineup_png = True
        monkeypatch.setattr(kit, "make_character", self.make_character)
        monkeypatch.setattr(kit, "build_kit", self.build_kit)
        monkeypatch.setattr(body, "body_spec", self.body_spec)
        monkeypatch.setattr(story_design, "_traced_look", lambda raw: self.look)

    def cand(self, key, rig=True, svg=True, problems=(), idea=None):
        return {"id": key, "svg": SVG if svg else None, "rig": self.rig if rig else None, "problems": list(problems),
                "notes": [], "recipe": {"id": key, "idea": idea or f"idea {key}"}}

    def build_kit(self, look, **kw):
        self.kit_calls += 1

    def body_spec(self, look, **kw):
        self.spec_calls += 1

    def make_character(self, brief, look, *, llm, model, cfg, n, dest):
        self.briefs.append(brief)
        if self.lineup_png:
            dest.write_bytes(b"png")
        return {"candidates": self.cands.get(brief["id"]) or self.cands.get("*") or []}


def three(b: Body, **kw):
    return [b.cand(k, **kw) for k in "abc"]


def test_cast_traced_builds_each_character_from_the_best_candidate(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["*"] = three(b)
    calls: list = []
    draw_fake(monkeypatch, calls)
    cast(story)
    assert calls == [] and b.spec_calls == 1 and b.kit_calls == 1 and len(b.briefs) == 2
    for c in load(story)["characters"]:
        assert c["svg"] == f"characters/{c['id']}.svg" and c["lineup"] == {"picked": "a"}
        assert c["design_notes"] == "idea a"
        assert c["hose"]["file"] == f"characters/{c['id']}_hose.json" and c["hose_report"]["ok"] is True
        folder = story.bdir / "characters" / f"{c['id']}_lineup"
        for n in ("a.svg", "b.svg", "c.svg", "a_hose.json", "b_hose.json", "c_hose.json", "lineup.json"):
            assert (folder / n).is_file(), n
        assert json.loads((story.bdir / c["hose"]["file"]).read_text())["drawing_sha1"]
        assert len(json.loads((folder / "lineup.json").read_text())["candidates"]) == 3


def test_cast_traced_prefers_fit_then_drawn_then_fails(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["ravi"] = [b.cand("a", problems=["hand is cut off"]), b.cand("b"), b.cand("c", rig=False)]
    b.cands["mina"] = [b.cand("a", rig=False, problems=["no joints"]), b.cand("b", rig=False, problems=["bad legs"]),
                       b.cand("c", svg=False, problems=["did not draw"])]
    cast(story)
    ravi, mina = load(story)["characters"]
    assert ravi["lineup"]["picked"] == "b" and ravi["hose_report"]["ok"] is True
    assert mina["lineup"]["picked"] == "a" and "hose" not in mina and mina["hose_report"]["ok"] is False
    assert not (story.bdir / "characters/mina_hose.json").exists()
    # none drawn: fails, quoting the first problem and naming the character; the other is saved
    b2 = Body(monkeypatch, tmp_path)
    b2.cands["ravi"] = three(b2)
    b2.cands["mina"] = [b2.cand(k, svg=False, rig=False, problems=[f"p{k}"]) for k in "abc"]
    raw_b = load(story)
    for c in raw_b["characters"]:
        for k in ("svg", "lineup", "hose", "hose_report"):
            c.pop(k, None)
    story.bp.write_text(json.dumps(raw_b))
    with pytest.raises(StageError, match=r"Mina: none of the candidates could be drawn: pa"):
        cast(story)
    chars = {c["id"]: c for c in load(story)["characters"]}
    assert chars["ravi"]["svg"] == "characters/ravi.svg" and "svg" not in chars["mina"]


def test_cast_traced_brief_carries_note_and_drops_carried_keys(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["*"] = three(b)
    bb = load(story)
    bb["characters"][0].update({"svg": "x.svg", "rig": {}, "poses": {}, "views": {}, "design_notes": "n", "lineup": {"picked": "a"},
                                "library_id": "l", "hose": {}, "hose_report": {}})
    story.bp.write_text(json.dumps(bb))
    cast(story, "make him older", {"kind": "character", "id": "ravi"})
    brief = b.briefs[0]
    assert brief["change_request"] == "make him older" and brief["id"] == "ravi" and brief["name"] == "Ravi"
    assert not set(story_design.CARRIED) & set(brief)
    b.briefs.clear()
    cast(story, None, {"kind": "character", "id": "ravi"})
    assert "change_request" not in b.briefs[0]


def test_cast_traced_still_copies_library_characters(story, env, tmp_path, monkeypatch):
    folder = env / "library" / "cast" / "lib-ravi"
    folder.mkdir(parents=True)
    (folder / "item.json").write_text(json.dumps({"kind": "cast", "id": "lib-ravi", "name": "Library Ravi",
                                                  "preview": "/files/library/cast/lib-ravi/lib-ravi.svg?v=1"}))
    (folder / "spec.json").write_text(json.dumps({"design_notes": "from lib"}))
    (folder / "lib-ravi.svg").write_text(SVG)
    bb = load(story)
    bb["characters"][0]["library_id"] = "lib-ravi"
    story.bp.write_text(json.dumps(bb))
    b = Body(monkeypatch, tmp_path)
    b.cands["*"] = three(b)
    cast(story)
    assert [x["id"] for x in b.briefs] == ["mina"]
    ravi, mina = load(story)["characters"]
    assert ravi["library_id"] == "lib-ravi" and ravi["design_notes"] == "from lib" and "lineup" not in ravi
    assert mina["lineup"]["picked"] == "a"


def test_pick_switches_the_drawing_without_drawing(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["*"] = [b.cand("a"), b.cand("b"), b.cand("c", rig=False, idea="the c one", problems=["no joints"])]
    calls: list = []
    draw_fake(monkeypatch, calls)
    cast(story)
    n = len(b.briefs)
    cast(story, None, {"kind": "character", "id": "ravi", "pick": "a"})
    ravi = load(story)["characters"][0]
    assert ravi["lineup"] == {"picked": "a"} and ravi["design_notes"] == "idea a" and ravi["hose"]["file"] == "characters/ravi_hose.json"
    assert (story.bdir / "characters/ravi_hose.json").is_file()
    cast(story, None, {"kind": "character", "id": "ravi", "pick": "c"})
    ravi = load(story)["characters"][0]
    assert ravi["lineup"] == {"picked": "c"} and ravi["design_notes"] == "the c one"
    assert "hose" not in ravi and not (story.bdir / "characters/ravi_hose.json").exists()
    assert len(b.briefs) == n and calls == []
    with pytest.raises(ValueError, match="no candidate"):
        cast(story, None, {"kind": "character", "id": "ravi", "pick": "z"})


def test_design_view_lineup(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["ravi"] = [b.cand("a", idea="girl's head, red shirt"), b.cand("b"),
                       b.cand("c", rig=False, problems=["no joints", "other"])]
    b.cands["mina"] = three(b)
    draw_fake(monkeypatch, [])
    cast(story)
    d = story_design.design_view(story.id)
    lu = d.characters[0].lineup
    assert lu.picked == "a" and "lineup.png" in lu.picture and "?v=" in lu.picture
    assert [c.id for c in lu.candidates] == ["a", "b", "c"]
    assert [c.fit for c in lu.candidates] == [True, True, False]
    assert all(c.built_from == "" for c in lu.candidates)
    assert lu.candidates[0].note == "girl's head, red shirt" and lu.candidates[2].note == "no joints"
    assert all(c.score is None for c in lu.candidates) and lu.candidates[0].src.startswith("/files/work/")
    (story.bdir / "characters/ravi_lineup/lineup.png").unlink()
    assert story_design.design_view(story.id).characters[0].lineup.picture is None
    # a character drawn by the model has no line-up
    bb = load(story)
    bb["characters"][1].pop("lineup")
    story.bp.write_text(json.dumps(bb))
    assert story_design.design_view(story.id).characters[1].lineup is None


def test_model_redraw_drops_the_lineup(story, tmp_path, monkeypatch):
    b = Body(monkeypatch, tmp_path)
    b.cands["*"] = three(b)
    cast(story)
    assert load(story)["characters"][0]["lineup"]
    monkeypatch.setattr(story_design, "_traced_look", lambda raw: None)
    calls: list = []
    draw_fake(monkeypatch, calls)
    cast(story, "again", {"kind": "character", "id": "ravi"})
    assert [c["id"] for c in calls] == ["ravi"]
    ravi, mina = load(story)["characters"]
    assert "lineup" not in ravi and mina["lineup"]["picked"] == "a"
    assert story_design.design_view(story.id).characters[0].lineup is None


def test_item_label_for_a_pick():
    assert stories.item_label({"kind": "character", "id": "ravi", "pick": "b"}, "cast") == "Switch ravi's drawing"
    assert stories.item_label({"kind": "character", "id": "ravi"}, "cast") == "Redraw ravi"


def test_kit_keeps_set_angles_and_props_that_came_drawn(story, monkeypatch):
    """A story that starts from an earlier cast (decision 0025) brings set angles and props drawn already: with no
    brief of its own yet the kit keeps them, draws only what's new, and redraws one once its own brief changes."""
    drawn_cast(story, monkeypatch)
    b = load(story)
    b["settings"][0]["angles"] = {"wide": {"svg": "sets/shop_wide.svg", "description": "old"}}
    b["props"] = {"coin": {"svg": "props/coin.svg"}}
    story.bp.write_text(json.dumps(b))
    for rel in ("sets/shop_wide.svg", "props/coin.svg"):
        (story.bdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (story.bdir / rel).write_text(SVG)
    k = Kit(story, monkeypatch, plan(poses=[], views=[]))
    kit(story)
    assert set(k.calls) == {"angles:home"}
    k.calls.clear()
    k.plan = plan(poses=[], views=[], angles=[{**plan()["angles"][0], "brief": LONG + "night"}, plan()["angles"][1]])
    kit(story, "at night")
    assert set(k.calls) == {"angles:shop"}


def test_a_replanned_kit_keeps_the_characters_poses_and_views(tmp_path):
    """A kit plan that no longer lists a pose or view must not delete the character's drawing of it (a pose drawn by
    hand after an earlier plan had listed the same name vanished mid-make, 29 Nov)."""
    import json as _json
    from reelgen.studio import story_design
    bp = tmp_path / "bible.json"
    bp.write_text(_json.dumps({
        "characters": [{"id": "bed_maa", "svg": "characters/bed_maa.svg",
                        "poses": {"standing": {"svg": "characters/bed_maa.svg"}, "lying": {"svg": "characters/bed_maa_lying.svg"}},
                        "views": {"front": {}, "three_quarter": {"svg": "characters/bed_maa_three_quarter.svg"}}}],
        "settings": [{"id": "room", "angles": {"wide": {}, "door": {}}}], "props": {"diya": {}, "rope": {}}}))
    old = {"poses": {"bed_maa": ["lying"]}, "views": ["bed_maa"], "angles": {"room": {"wide": {}, "door": {}}},
           "props": {"diya": {}, "rope": {}}}
    new = {"poses": {}, "views": [], "angles": {"room": {"wide": {}}}, "props": {"diya": {}}}
    story_design._remove_dropped(bp, old, new)
    b = _json.loads(bp.read_text())
    c = b["characters"][0]
    assert set(c["poses"]) == {"standing", "lying"} and "three_quarter" in c["views"]
    assert set(b["settings"][0]["angles"]) == {"wide"} and set(b["props"]) == {"diya"}
