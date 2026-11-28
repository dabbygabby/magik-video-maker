"""The storyboard off the drawing path: planned on the kit's plan before the drawings exist (provisional), staged
again on the real drawings with no model call (restage), the extras drawn on the side (plan_extras). No model call:
the planner's answer is stubbed (a synthetic one, and the recorded teen-seeti-2 answer when work/ has it)."""
from __future__ import annotations

import copy
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import camera_height as ch
from reelgen import prop_angles as pa

from tests.test_series_plan import actor, good, shot  # noqa: F401
from tests.test_series_plan import job  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parent.parent
NEW_KEYS = {"answer_id", "staged_heights", "provisional", "checks"}   # checks: rule storyboard.plan-check


def answer_is(monkeypatch, data: dict) -> None:
    monkeypatch.setattr(s5, "plan_answer", lambda *a, **k: copy.deepcopy(data))
    monkeypatch.setattr(s5, "LLM", lambda cfg, log_dir: None)


def no_drawing(monkeypatch) -> list:
    """The extras draw nothing (and say what was asked)."""
    calls = []
    monkeypatch.setattr(ch, "draw_sets", lambda job, cfg, shots, say=print: calls.append("sets") or
                        {"drawn": [], "failed": {}, "failed_sets": [], "needed": False, "waiting": []})
    monkeypatch.setattr(ch, "draw_views", lambda job, cfg, shots, skip_sets=(), say=print: calls.append("views") or
                        {"drawn": [], "failed": {}})
    monkeypatch.setattr(pa, "draw", lambda job, cfg, shots, say=print: calls.append("props") or
                        ({"looked_at": [], "drawn": [], "failed": {}}, set(), {}))
    return calls


def old_way(job, cfg: dict, answer: dict) -> dict:
    """The storyboard as run_series made it before the split, when nothing was left to draw (its code, kept here)."""
    inp = s5._inputs(job)
    ctx = s5.series_ctx(job, cfg, inp["bible"], inp["wdata"], inp["envelope"], inp["part"], inp["lines"])
    data = copy.deepcopy(answer)
    repairs, warnings = [], []
    shots = s5.check_series(data, ctx, log=repairs, warnings=warnings)
    data = s5.repair_answer(data, ctx)
    pa.apply(shots, json.loads(pa.kit_bible(job).read_text()).get("props") or {})
    part, lines, duration = inp["part"], inp["lines"], inp["envelope"]["duration"]
    emph = {e["id"]: e["word"] for e in data["emphasis"] if e["word"].strip()}
    captions = [{"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"],
                 "words": [w["w"] for w in g["words"]], "emphasis": emph.get(g["id"])}
                for g in s5.caption_groups(inp["wdata"]["words"], cfg)]
    plan = {"mode": "series", "story": job.extra.get("story"), "part": job.extra.get("part"),
            "scenes": [sc["id"] for sc in ctx["scenes"]], "fps": cfg.get("fps", 30), "duration": duration,
            "part_label": inp["select"].get("part_label", "PART 1"),
            "title": inp["select"].get("title") or inp["bible"]["story"]["title"], "shots": shots, "captions": captions,
            "cards": s5.plan_cards(part, lines, duration, read_cfg=s5.read_cfg(cfg, ctx.get("strengths"))),
            "template": part.get("template"), "beats": s5.beat_times(part, lines),
            "rulebook_version": (cfg.get("rulebook") or {}).get("version") or s5.rulebook.version(),
            "reel_kind": cfg.get("reel_kind")}
    hud = s5.plan_hud(part, lines, plan["cards"], duration)
    if hud:
        plan["hud"] = hud
    if repairs:
        plan["repairs"] = repairs
    if warnings:
        plan["warnings"] = warnings
    return plan


def same_as_old(new: dict, old: dict) -> None:
    assert set(new) - set(old) <= NEW_KEYS
    assert {k: new[k] for k in old} == old


# ------------------------------------------------------------------------------------------------ synthetic
def _front(job, cid="mohit") -> None:
    b = job.read_json("bible.json")
    for c in b["characters"]:
        if c["id"] == cid:
            c["svg"] = f"characters/{cid}.svg"
            c["rig"]["head_bbox"] = [200.0, 100.0, 200.0, 240.0]
            c["rig"]["bbox"] = [150.0, 100.0, 300.0, 780.0]
    (job.dir / "characters").mkdir(exist_ok=True)
    (job.dir / "characters" / f"{cid}.svg").write_text("<svg/>")
    job.write_json("bible.json", b)


def _spec(job) -> None:
    job.write_json(s5.SPEC_FILE, {"angles": {"room": {"wide": {"ground_y": 1600, "camera": "front",
                                                                "description": "the room", "heights": []}}},
                                  "poses": {"mohit": ["kneeling"]}, "props": {}})


def _kneel_in_room() -> dict:
    d = good()
    d["shots"][0]["characters"] = [actor("mohit", pose="kneeling")]
    for s in d["shots"][3:]:
        s["setting"], s["angle"] = "room", "wide"
    return d


def test_planned_with_a_missing_pose_and_set_angle_is_provisional(job, monkeypatch):  # noqa: F811
    _front(job)
    _spec(job)
    answer_is(monkeypatch, _kneel_in_room())
    with pytest.raises(ValueError):                 # without the kit's plan the answer can't be staged
        s5.plan_series(job, {}, provisional=False, say=lambda m: None)
    plan = s5.plan_series(job, {}, provisional=True, say=lambda m: None)
    prov = plan["provisional"]
    assert prov["angles"] == ["room/wide"] and prov["poses"] == ["mohit:kneeling"]
    assert "mohit@side" in prov["views"] and not any(v.startswith("kavita@") for v in prov["views"])   # no front
    s1 = plan["shots"][0]
    assert s1["characters"][0]["pose"] == "kneeling"
    assert {s["setting"] for s in plan["shots"][3:]} == {"room"}
    raw = job.read_json(s5.RAW_FILE)
    assert raw["provisional_on"] and raw["provisional"] == prov and raw["answer"] == _kneel_in_room()
    assert raw["id"] == plan["answer_id"]
    # nothing provisional was written into the part's bible
    b = job.read_json("bible.json")
    assert "kneeling" not in (b["characters"][0].get("poses") or {}) and not b["settings"][1].get("angles")


def test_restage_once_the_drawings_land(job, monkeypatch):  # noqa: F811
    _front(job)
    _spec(job)
    answer_is(monkeypatch, _kneel_in_room())
    before = s5.plan_series(job, {}, provisional=True, say=lambda m: None)
    b = job.read_json("bible.json")
    (job.dir / "sets").mkdir()
    (job.dir / "sets" / "room_wide.svg").write_text("<svg/>")
    (job.dir / "characters" / "mohit_kneeling.svg").write_text("<svg/>")
    (job.dir / "characters" / "mohit_side.svg").write_text("<svg/>")
    b["settings"][1]["angles"] = {"wide": {"svg": "sets/room_wide.svg", "viewbox": [1296, 2304], "ground_y": 1600,
                                           "camera": "front"}}
    m = b["characters"][0]
    m.setdefault("poses", {})["kneeling"] = {"svg": "characters/mohit_kneeling.svg", "viewbox": [600, 900],
                                             "ground": [300, 880],
                                             "rig": {"head_bbox": [120, 330, 200, 240], "bbox": [60, 330, 480, 550]}}
    for v in ("three_quarter", "side", "back"):
        m["views"][v] = {"svg": "characters/mohit_side.svg", "viewbox": [600, 900], "ground": [300, 880],
                         "rig": {"head_bbox": [200, 100, 200, 240], "bbox": [190, 100, 220, 780]}}
    job.write_json("bible.json", b)
    rep = s5.restage(job, {})
    assert rep["provisional"] == {} and rep["problems"] == []
    after = job.read_json("plan.json")
    assert "provisional" not in after
    assert set(rep["changed"]) <= {s["id"] for s in before["shots"]}
    assert set(rep["redo"]) == {sid for sid, c in rep["changed"].items() if c["matters"]}
    # staging again on the same drawings changes nothing
    again = s5.restage(job, {})
    assert again["changed"] == {} and job.read_json("plan.json") == after


def test_restage_on_real_drawings_equals_the_old_way(job, monkeypatch):  # noqa: F811
    answer_is(monkeypatch, good())
    calls = no_drawing(monkeypatch)
    s5.run_series(job, {})
    assert "props" in calls
    plan = job.read_json("plan.json")
    same_as_old(plan, old_way(job, {}, good()))
    rep = s5.restage(job, {})
    assert rep["changed"] == {} and rep["redo"] == []
    assert job.read_json("plan.json") == plan


def _low(d: dict) -> dict:
    d["shots"][0]["camera_height"] = d["shots"][1]["camera_height"] = "low"
    d["shots"][1]["transition_in"] = "cut"
    return d


def test_extras_that_fail_go_back_to_eye_level(job, monkeypatch):  # noqa: F811
    answer_is(monkeypatch, _low(good()))
    calls = no_drawing(monkeypatch)
    monkeypatch.setattr(ch, "draw_sets", lambda job, cfg, shots, say=print: calls.append("sets") or
                        {"drawn": [], "failed": {"forest/wide/low": "no"}, "failed_sets": [("forest", "wide", "low")],
                         "needed": True, "waiting": []})
    first = s5.plan_series(job, {}, say=lambda m: None)
    assert [s["camera_height"] for s in first["shots"][:2]] == ["low", "low"]
    ex = s5.plan_extras(job, {}, say=lambda m: None)
    assert sorted(calls) == ["props", "sets", "views"]          # all three asked, side by side
    assert ex["changed"] and ex["fallback_shots"] == ["s1", "s2"] and ex["for"] == first["answer_id"]
    rep = s5.restage(job, {})
    plan = job.read_json("plan.json")
    assert [s["camera_height"] for s in plan["shots"][:2]] == ["eye", "eye"]
    assert [s.get("camera_height_wanted") for s in plan["shots"][:2]] == ["low", "low"]
    assert plan["camera_heights"]["fallback"] == ["s1", "s2"]
    assert plan["camera_heights"]["failed_sets"] == [["forest", "wide", "low"]]
    assert {"s1", "s2"} <= set(rep["redo"])
    assert "staged_heights" not in plan                     # no shot is low or high any more


def test_extras_of_another_answer_are_ignored(job, monkeypatch):  # noqa: F811
    answer_is(monkeypatch, _low(good()))
    no_drawing(monkeypatch)
    s5.plan_series(job, {}, say=lambda m: None)
    job.write_json(s5.EXTRAS_FILE, {"for": "someone-else", "heights": {"drawn": [], "failed": {"x": "y"},
                                                                      "failed_sets": [["forest", "wide", "low"]]}})
    s5.restage(job, {})
    assert job.read_json("plan.json")["shots"][0]["camera_height"] == "low"


def test_restage_refuses_a_retimed_part(job, monkeypatch):  # noqa: F811
    answer_is(monkeypatch, good())
    s5.plan_series(job, {}, say=lambda m: None)
    lines = job.read_json("lines.json")
    lines[0]["end"] += 0.4
    job.write_json("lines.json", lines)
    with pytest.raises(s5.StageError, match="re-timed"):
        s5.restage(job, {})


def test_what_changed_enough_to_matter():
    a = good()["shots"]
    b = copy.deepcopy(a)
    b[0]["characters"][0]["x"] += 30 / 1080                 # 30 px: below the bar
    b[1]["characters"][0]["y"] += 100 / 1920                # 100 px: redo
    b[2]["characters"][0]["pose"] = "sitting"               # not a position: redo
    b[3]["start"] += 0.01                                   # under a frame: no change
    ch_ = s5.shot_changes(a, b)
    assert set(ch_) == {"s1", "s2", "s3"}
    assert ch_["s1"]["moved_px"] == 30.0 and not ch_["s1"]["matters"]
    assert ch_["s2"]["moved_px"] == 100.0 and ch_["s2"]["matters"]
    assert ch_["s3"]["matters"] and ch_["s3"]["fields"] == ["characters[mohit].pose"]
    assert s5.shot_changes(a, b[:-1])["s5"]["matters"]      # a shot gone


def test_provisional_view_and_pose_match_the_front():
    import types
    j = types.SimpleNamespace(path=lambda rel: types.SimpleNamespace(is_file=lambda: rel == "characters/a.svg"))
    c = {"id": "a", "svg": "characters/a.svg",
         "rig": {"head_bbox": [200.0, 100.0, 200.0, 240.0], "bbox": [150.0, 100.0, 300.0, 780.0]}}
    bible = {"characters": [c], "settings": [{"id": "st"}], "props": {}}
    spec = {"poses": {"a": ["lying", "dancing"]}, "angles": {"st": {"w": {"ground_y": 1500}}, "nope": {"w": {}}},
            "props": {"cup": {"name": "A cup", "viewbox": [100, 80], "anchors": {"grip": "handle"}}}}
    rec = s5.add_provisional(j, bible, spec)
    assert rec == {"angles": ["st/w"], "poses": ["a:lying"], "views": ["a@three_quarter", "a@side", "a@back"],
                   "props": ["cup"]}
    side = c["views"]["side"]
    assert side["ground"] == [300.0, 880.0] and side["rig"]["head_bbox"] == c["rig"]["head_bbox"]
    assert side["rig"]["bbox"][3] == 780.0 and side["rig"]["bbox"][2] == pytest.approx(300 * s5.VIEW_WIDTH["side"])
    lying = c["poses"]["lying"]
    assert lying["ground"] == [450.0, 560.0] and lying["rig"]["head_bbox"][2:] == [240.0, 200.0]
    assert s5.pose_names(c) == ["standing", "lying"] and s5.view_names(c)[1:] == ["three_quarter", "side", "back"]
    assert bible["settings"][0]["angles"]["w"]["provisional"] and bible["props"]["cup"]["grip"]


# ------------------------------------------------------------------------------------------------ teen-seeti-2
def _real_work() -> Path | None:
    for w in (ROOT / "work", ROOT.parents[2] / "work" if len(ROOT.parents) > 2 else None):
        if w and (w / "teen-seeti-2-p1" / "llm" / "004_s5_plan_script.json").is_file():
            return w
    return None


WORK_REAL = _real_work()
real = pytest.mark.skipif(WORK_REAL is None, reason="needs work/teen-seeti-2-p1 (the recorded storyboard answer)")


def _replay():
    spec = importlib.util.spec_from_file_location("replay_plans_for_test", ROOT / "scripts" / "replay_plans.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def teen(tmp_path, monkeypatch):
    """A copy of teen-seeti-2's part (its plan inputs and drawings, no previews), its lines and words put back to the
    times the recorded prompt showed; the recorded first answer, which passed."""
    src = WORK_REAL / "teen-seeti-2-p1"
    d = tmp_path / "teen-seeti-2-p1"
    d.mkdir()
    for f in ("bible.json", "part.json", "select.json", "lines.json", "words.json", "envelope.json"):
        shutil.copyfile(src / f, d / f)
    for sub in ("sets", "props", "characters"):
        for f in (src / sub).rglob("*"):
            if f.is_file() and f.suffix in (".svg", ".json"):
                (d / f.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, d / f.relative_to(src))
    rp = _replay()
    job = rp.RJob(id="teen-seeti-2-p1", extra={"story": "teen-seeti-2", "part": 1, "scenes": None})
    job.root = tmp_path
    rec = json.loads((src / "llm" / "004_s5_plan_script.json").read_text())
    words, env = job.read_json("words.json"), job.read_json("envelope.json")
    lines, w2, dur, _caps = rp.restore(s5.series_lines(job), words["words"], float(env["duration"]), rec["prompt"])
    job.write_json("lines.json", lines)
    job.write_json("words.json", dict(words, words=w2))
    job.write_json("envelope.json", dict(env, duration=dur))
    monkeypatch.setattr(s5, "_measure_heads", lambda *a, **k: {})
    from reelgen import design

    def no_call(*a, **k):
        raise AssertionError("no drawing should be needed")
    for name in ("classify_props", "ensure_prop_views", "ensure_set_heights", "ensure_height_views"):
        monkeypatch.setattr(design, name, no_call)
    from reelgen.config import load_config
    # the recorded answer is a full one: these tests replay the full-answer path whatever the config asks for today
    yield job, json.loads(rec["response_text"]), dict(load_config(), plan_answer="full", plan_split="whole")


@real
def test_old_step_gives_the_same_plan_on_teen_seeti_2(teen, monkeypatch):
    job, answer, cfg = teen
    answer_is(monkeypatch, answer)
    s5.run_series(job, cfg)
    plan = job.read_json("plan.json")
    assert len(plan["shots"]) == 28 and "camera_heights" not in plan and "prop_angles" not in plan
    same_as_old(plan, old_way(job, cfg, answer))
    assert plan["staged_heights"]["sets"]                   # its low and high sets are drawn
    rep = s5.restage(job, cfg, sync=False)
    assert rep["changed"] == {} and rep["extras_left"] == [] and job.read_json("plan.json") == plan


@real
def test_teen_seeti_2_planned_before_its_poses_and_sets_are_drawn(teen, monkeypatch):
    job, answer, cfg = teen
    answer_is(monkeypatch, answer)
    real_bible = job.read_json("bible.json")
    spec = json.loads((WORK_REAL / "teen-seeti-2-design" / "design_spec.json").read_text())
    job.write_json(s5.SPEC_FILE, spec)
    job.bible = "x"                                          # the spec sits beside the part's own bible here
    cut = copy.deepcopy(real_bible)
    for st in cut["settings"]:
        for name in spec["angles"].get(st["id"]) or {}:
            (st.get("angles") or {}).pop(name, None)
    for c in cut["characters"]:
        for p in spec["poses"].get(c["id"]) or []:
            (c.get("poses") or {}).pop(p, None)
    job.write_json("bible.json", cut)
    plan = s5.plan_series(job, cfg, provisional=True, say=lambda m: None)
    assert set(plan["provisional"]["poses"]) == {"sonu:kneeling", "amma:kneeling"}
    assert len(plan["provisional"]["angles"]) == 7 and "views" not in plan["provisional"]
    job.write_json("bible.json", real_bible)                 # the drawings land
    rep = s5.restage(job, cfg, sync=False)
    assert rep["provisional"] == {} and rep["problems"] == []
    assert rep["redo"] and len(rep["redo"]) < len(plan["shots"]) / 2
    # what it ends on is the plan made on the real drawings from the start
    final = job.read_json("plan.json")
    same_as_old({k: v for k, v in final.items() if k != "provisional"}, old_way(job, cfg, answer))
