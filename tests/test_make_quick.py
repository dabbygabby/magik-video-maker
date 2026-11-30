"""The quick way to make a reel (a story that starts from a ready world, `quick: true`): its own graph with nothing
drawn after the storyboard, the preparation that approving the script starts, a "Make it" pressed during it that waits
and then keeps what it made, a failed preparation made up by the run, and the nodes' quick paths. On the fake nodes of
test_make_run (they sleep and write marker files) and the recorders of test_make_nodes: no model call."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
from test_make_nodes import CFG, Recorder, ctx  # noqa: F401 - ctx is a fixture
from test_make_run import SLEEP, _raw, fakes  # noqa: F401 - fakes is a fixture

from reelgen import camera_height, scriptgen
from reelgen.studio import make_nodes, make_run, stories, story_storyboard, tasks

PREP = list(make_run.PREP_NODES)
QUICK_ALL = [*PREP, "storyboard", "restage", "shots", "sound_mix", "assemble", "line_check", "render"]
AFTER_PLAN = ("plan_drawings", "prop_sides", "set_heights", "set_heights_late", "heights", "shots_redo")


@pytest.fixture()
def quick(fakes, monkeypatch):  # noqa: F811
    """The fake story `s` made quick: story.json `quick: true`, and the story's config as stories.story_cfg makes it."""
    monkeypatch.setattr(stories, "story_cfg", lambda cfg, raw: stories.quick_settings(dict(cfg), raw))
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    stories.update_raw("s", lambda r: r.update(quick=True))
    return fakes


def _graph(cfg: dict) -> dict:
    return make_run.story_graph(make_nodes.Ctx("s", cfg), stories.load_raw("s"))


# ------------------------------------------------------------------------------------------------ the graph


def test_a_quick_graph_has_no_drawing_after_the_plan(quick):
    graph = _graph({"run_quick": True})
    assert set(graph) == set(QUICK_ALL)
    assert not [n for n in graph if n.split(":")[0] in AFTER_PLAN]
    w = {n: node.waits for n, node in graph.items()}
    assert set(w["storyboard"]) == {"kit_plan", "voices", "cast", "sets", "props"}   # planned on what is drawn
    assert w["restage"] == ["storyboard"] and w["shots"] == ["restage"]
    assert set(w["assemble"]) == {"shots", "restage", "sound_mix", "cast"} and w["line_check"] == ["assemble"] and w["render"] == ["line_check"]
    assert all(graph[n].step == make_run.STEP_OF[n] for n in graph)


def test_a_story_that_is_not_quick_keeps_its_graph(fakes):  # noqa: F811
    ctx_ = make_nodes.Ctx("s", {})
    raw = stories.load_raw("s")
    a, b = make_run.story_graph(ctx_, raw), make_run.build_graph(ctx_, raw)
    assert {n: (g.waits, g.step, g.critical, g.cid) for n, g in a.items()} == \
           {n: (g.waits, g.step, g.critical, g.cid) for n, g in b.items()}
    assert "shots_redo" in a and "plan_drawings:aarav" in a


def test_a_quick_run_makes_the_reel_without_drawing_after_the_plan(quick):
    rec = make_run.run("s", {})
    assert rec["status"] == "done" and set(quick.calls) == set(QUICK_ALL)
    assert rec["kind"] == "make" and rec["quick"] is True
    assert quick.times["storyboard"][0] >= max(quick.times[n][1] for n in ("sets", "props")) - 0.01
    assert quick.times["shots"][0] >= quick.times["restage"][1] - 0.01
    for step in ("storyboard", "animate", "kit"):
        assert _raw()["steps"][step]["status"] == "approved"


def test_a_story_that_is_not_quick_has_no_new_fields_in_its_record(fakes):  # noqa: F811
    rec = make_run.run("s", {}, until="voices")
    assert "kind" not in rec and "quick" not in rec and "prep" not in rec
    assert not (stories.WORK / "s" / make_run.QUEUED_FILE).exists()


# ------------------------------------------------------------------------------------------------ the preparation


def test_the_preparation_makes_only_its_nodes(quick):
    tid = tasks.register("story_prepare", "Getting ready", {"story": "s"}).id
    rec = make_run.run_prep("s", {}, task_id=tid)
    assert rec["status"] == "done" and set(quick.calls) == set(PREP)
    assert rec["kind"] == "prep" and set(rec["nodes"]) == set(PREP)
    assert make_run.read_run("s")["kind"] == "prep"
    raw = _raw()
    assert raw["prep"]["status"] == "done" and raw["prep"]["task_id"] == tid
    for step in ("cast", "voices", "kit"):          # the steps it made settle as in any run
        assert raw["steps"][step]["status"] == "approved"
    for step in ("storyboard", "animate", "sound"):  # sound: its mix is not the preparation's
        assert raw["steps"][step]["status"] == "not_started"
    assert not stories.prep_active("s") and not stories.run_active("s")
    # "Make it" afterwards keeps all of it and makes the rest
    quick.calls.clear()
    rec = make_run.run("s", {})
    assert rec["status"] == "done" and set(quick.calls) == set(QUICK_ALL) - set(PREP)
    assert all(rec["nodes"][n]["status"] == "kept" for n in PREP)
    assert rec["prep"]["status"] == "done" and set(rec["prep"]["nodes"]) == set(PREP)
    assert not any("preparation" in w for w in rec["warnings"])
    model = make_run.as_model(rec)
    assert model.kind == "make" and model.prep.status == "done" and len(model.prep.nodes) == len(PREP)


def test_approving_a_quick_script_starts_the_preparation_and_never_fails(quick, monkeypatch):
    from fastapi.testclient import TestClient
    from reelgen.studio import server
    client = TestClient(server.app)

    def review():
        stories.update_raw("s", lambda r: r["steps"]["script"].update(status="review"))
    review()
    r = client.post("/api/stories/s/steps/script/approve")
    assert r.status_code == 200 and r.json()["quick"] is True and r.json()["prep_status"] == "queued"
    assert [t.action for t in tasks.list_tasks(5)] == ["story_prepare"]
    assert _raw()["prep"]["status"] == "queued"
    assert make_run.prep_pending("s")               # its worker hasn't started: "Make it" would wait for it
    monkeypatch.setattr(tasks, "_alive", lambda pid: False)              # ... and when that worker died, it doesn't
    assert not make_run.prep_pending("s") and stories.get_story("s").prep_status == "failed"

    def broken(*a, **k):
        raise OSError("no worker")
    monkeypatch.setattr(tasks, "create", broken)
    stories.update_raw("s", lambda r: r.pop("prep") and None)
    review()
    r = client.post("/api/stories/s/steps/script/approve")
    assert r.status_code == 200 and _raw()["steps"]["script"]["status"] == "approved"


def test_approving_the_script_of_a_story_that_is_not_quick_starts_nothing(fakes, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient
    from reelgen.studio import server
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    stories.update_raw("s", lambda r: r["steps"]["script"].update(status="review"))
    r = TestClient(server.app).post("/api/stories/s/steps/script/approve")
    assert r.status_code == 200 and r.json()["quick"] is False
    assert tasks.list_tasks(5) == [] and "prep" not in _raw()
    assert make_run.start_prep("s") is None
    stories.update_raw("s", lambda r: r.update(quick=False))       # a story's own `quick: false`
    assert make_run.start_prep("s") is None


def test_a_make_during_the_preparation_waits_then_keeps_what_it_made(quick):
    from fastapi.testclient import TestClient
    from reelgen.studio import server
    quick.sleep = {"sets": SLEEP * 6}
    started = threading.Event()
    quick.during = {"kit_plan": started.set}
    prep = threading.Thread(target=make_run.run_prep, args=("s", {}))
    prep.start()
    assert started.wait(5) and stories.prep_active("s")
    client = TestClient(server.app)
    r = client.post("/api/stories/s/make")              # not refused: queued
    assert r.status_code == 200 and r.json()["action"] == "story_make"
    task_id = r.json()["id"]
    assert tasks.read_raw(task_id)["params"]["queued"] is True
    view = client.get("/api/stories/s/run").json()
    assert view["kind"] == "prep" and view["status"] == "running" and view["queued"]["task_id"] == task_id
    out = make_run.run_task(tasks.read_raw(task_id), {}, lambda text: None)     # what the worker does: waits
    prep.join(10)
    assert out["status"] == "done"
    assert all(quick.calls[n] == 1 for n in PREP)                               # nothing made twice
    assert quick.times["storyboard"][0] >= quick.times["sets"][1] - 0.01
    rec = make_run.read_run("s")
    assert rec["kind"] == "make" and rec["status"] == "done"
    assert all(rec["nodes"][n]["status"] == "kept" for n in PREP)
    view = client.get("/api/stories/s/run").json()
    assert view["kind"] == "make" and view.get("queued") is None and view["prep"]["status"] == "done"
    assert not (stories.WORK / "s" / make_run.QUEUED_FILE).exists()


def test_the_cli_make_it_waits_for_the_preparation_too(quick):
    quick.sleep = {"voices": SLEEP * 5}
    started = threading.Event()
    quick.during = {"voices": started.set}
    prep = threading.Thread(target=make_run.run_prep, args=("s", {}))
    prep.start()
    assert started.wait(5)
    rec = make_run.run("s", {})                          # the run lock is the preparation's: it waits, no Conflict
    prep.join(10)
    assert rec["status"] == "done" and quick.calls["voices"] == 1


def test_a_queued_make_gives_up_only_after_its_limit(quick, monkeypatch):
    assert make_run.PREP_WAIT_MIN >= 15 * 60 and make_run.PREP_WAIT_DEFAULT >= 15 * 60
    monkeypatch.setattr(make_run, "PREP_WAIT_MIN", 0.3)
    monkeypatch.setattr(make_run, "PREP_POLL", 0.05)
    hold, go = threading.Event(), threading.Event()

    def holder():
        with stories.prep_lock("s"):
            hold.set()
            go.wait(5)
    t = threading.Thread(target=holder)
    t.start()
    assert hold.wait(5)
    t0 = time.monotonic()
    with pytest.raises(stories.Conflict, match="still being prepared"):
        make_run.wait_for_prep("s", {make_run.PREP_WAIT: 0.01}, None)      # a shorter config is raised to the minimum
    assert time.monotonic() - t0 >= 0.3
    go.set()
    t.join(5)
    assert not (stories.WORK / "s" / make_run.QUEUED_FILE).exists()


def test_a_failed_preparation_is_made_up_by_the_run(quick):
    quick.fail = {"voices": 2}
    rec = make_run.run_prep("s", {})
    assert rec["status"] == "failed" and _raw()["prep"]["status"] == "failed"
    assert rec["nodes"]["voices"]["status"] == "failed"
    rec = make_run.run("s", {})
    assert rec["status"] == "done" and quick.calls["voices"] == 3
    assert quick.calls["kit_plan"] == 1 and rec["nodes"]["kit_plan"]["status"] == "kept"
    assert any(w.startswith("The preparation did not finish") and "makes what it left" in w for w in rec["warnings"])


def test_the_cli_prepares_and_the_worker_runs_the_preparation(quick):
    from typer.testing import CliRunner
    from reelgen.cli import app
    res = CliRunner().invoke(app, ["prepare", "s"])
    assert res.exit_code == 0, res.output
    assert set(quick.calls) == set(PREP) and "Total:" in res.output
    tid = tasks.register("story_prepare", "Getting ready", {"story": "s"}).id
    out = make_run.run_prep_task({"id": tid, "params": {"story": "s"}}, {}, lambda text: None)
    assert out["status"] == "done" and _raw()["prep"]["task_id"] == tid
    stories.update_raw("s", lambda r: r.update(quick=False))
    res = CliRunner().invoke(app, ["prepare", "s"])
    assert res.exit_code == 0 and "Nothing to prepare" in res.output


# ------------------------------------------------------------------------------------------------ the nodes


QUICK_CFG = {**CFG, "run_quick": True}


def test_a_quick_storyboard_is_planned_on_what_is_drawn(ctx, monkeypatch):  # noqa: F811
    rec = Recorder()
    monkeypatch.setattr(story_storyboard, "plan", rec)
    make_nodes.run("storyboard", make_nodes.Ctx("s", QUICK_CFG, step=ctx.step))
    assert rec.calls[0][1] == {"provisional": False}
    make_nodes.run("storyboard", ctx)
    assert rec.calls[1][1] == {}                                   # not quick: as before


def test_quick_shots_hold_nothing(ctx, monkeypatch):  # noqa: F811
    from reelgen.stages import s4_bible, s6_compose
    stories.write_json(ctx.pdir(1) / "plan_raw.json", {"id": "ans1"})
    stories.write_json(ctx.pdir(1) / "plan.json", {"shots": [{"id": "p1s1", "camera_height": "low"},
                                                             {"id": "p1s2"}]})
    monkeypatch.setattr(s4_bible, "sync_kit", Recorder({}))
    seen = []

    def write(job, cfg, only=None):
        seen.append((only, cfg.get("llm_priority")))
        return {}
    monkeypatch.setattr(s6_compose, "write_shots", write)
    make_nodes.run("shots", make_nodes.Ctx("s", QUICK_CFG))
    assert seen == [(None, "critical")]
    assert "run_held" not in stories.read_json(ctx.pdir(1) / make_nodes.SHOTS_PLAN)


SHOTS = [{"id": "p1s1", "setting": "kothri", "angle": "wide", "camera_height": "low",
          "characters": [{"id": "a", "view": "front"}]},
         {"id": "p1s2", "setting": "rasoi", "angle": "wide", "camera_height": "high",
          "characters": [{"id": "a", "view": "front"}]},
         {"id": "p1s3", "setting": "rasoi", "angle": "wide", "camera_height": "eye", "characters": [{"id": "a"}]}]


def _kit(ctx_):  # noqa: F811
    """a's front is drawn (no drawing from below or above); kothri's wide angle has no low drawing, rasoi's has its
    high one."""
    bdir = ctx_.bible_path().parent
    for rel in ("sets/kothri_wide.svg", "sets/rasoi_wide.svg", "sets/rasoi_wide_high.svg"):
        (bdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (bdir / rel).write_text("<svg/>")
    bible = ctx_.bible()
    bible["characters"][0]["name"] = "Asha"
    bible["settings"] = [
        {"id": "kothri", "name": "the back room", "angles": {"wide": {"svg": "sets/kothri_wide.svg"}}},
        {"id": "rasoi", "name": "the kitchen", "angles": {"wide": {"svg": "sets/rasoi_wide.svg", "heights": {
            "high": {"svg": "sets/rasoi_wide_high.svg"}}}}}]
    stories.write_json(ctx_.bible_path(), bible)


def test_quick_restage_takes_the_failed_drawing_path_and_says_so(ctx, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scriptgen, "strengths_of", lambda cfg: {camera_height.RULE: "must",
                                                                 camera_height.VIEWS_RULE: "must"})
    _kit(ctx)
    stories.write_json(ctx.pdir(1) / "plan_raw.json", {"id": "ans1", "answer": {}})
    stories.write_json(ctx.pdir(1) / "plan.json", {"shots": SHOTS})
    merged = Recorder()
    monkeypatch.setattr(make_nodes, "merge_extras", merged)
    rs = Recorder({1: {}})
    monkeypatch.setattr(story_storyboard, "restage", rs)
    w = make_nodes.run("restage", make_nodes.Ctx("s", QUICK_CFG))["warnings"]
    assert not merged.calls and len(rs.calls) == 1                 # no drawing: the quick report instead
    rep = stories.read_json(ctx.pdir(1) / "plan_extras.json")
    assert rep["for"] == "ans1" and rep["quick"] is True
    assert rep["heights"]["failed_sets"] == [["kothri", "wide", "low"]]
    assert rep["fallback_shots"] == ["p1s1"]
    assert set(rep["heights"]["failed"]) == {"kothri/wide/low", "a/front@high"}   # p1s1 goes to eye: not a/front@low
    assert any("shot p1s1 was planned from below" in x and "the back room" in x and "eye level" in x for x in w)
    assert any("Asha has no drawing from above" in x and "tilted in shot p1s2" in x for x in w)
    # what restaging does with it: the shot whose place has no drawing from below goes back to eye level
    staged = camera_height.normalize([dict(s) for s in SHOTS], True,
                                     {tuple(k) for k in rep["heights"]["failed_sets"]})
    assert [s["camera_height"] for s in staged] == ["eye", "high", "eye"]
    assert staged[0]["camera_height_wanted"] == "low"
    # restaged again (the plan now says eye level, with what was asked): the same report
    stories.write_json(ctx.pdir(1) / "plan.json", {"shots": staged})
    make_nodes.run("restage", make_nodes.Ctx("s", QUICK_CFG))
    assert stories.read_json(ctx.pdir(1) / "plan_extras.json") == rep


def test_restage_of_a_story_that_is_not_quick_merges_the_extras_as_before(ctx, monkeypatch):  # noqa: F811
    stories.write_json(ctx.pdir(1) / "plan_raw.json", {"id": "ans1", "answer": {}})
    stories.write_json(ctx.pdir(1) / "plan.json", {"shots": SHOTS})
    merged = Recorder()
    monkeypatch.setattr(make_nodes, "merge_extras", merged)
    monkeypatch.setattr(story_storyboard, "restage", Recorder({1: {}}))
    make_nodes.run("restage", ctx)
    assert len(merged.calls) == 1 and not (ctx.pdir(1) / "plan_extras.json").exists()
