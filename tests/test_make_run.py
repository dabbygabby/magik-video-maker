"""The unattended run (make_run) on fake nodes that sleep and write marker files: the order follows the graph and
independent nodes overlap, failures are retried and then reported while the rest finishes, a second run resumes, a
changed input re-runs what depends on it, the studio's steps follow, and the run lock keeps the manual path out."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from reelgen.studio import library, make_nodes, make_run, stories, tasks

SLEEP = 0.15
CHARS = ["aarav", "meera"]


class Fakes:
    """Fake node functions: each sleeps, records when it ran, and writes its marker file."""

    def __init__(self, root: Path):
        self.root = root
        self.calls: dict[str, int] = {}
        self.times: dict[str, tuple[float, float]] = {}
        self.priority: dict[str, str] = {}
        self.fail: dict[str, int] = {}          # node -> how many more times it fails
        self.warn: dict[str, list[str]] = {}
        self.during: dict[str, object] = {}     # node -> callable run while it runs
        self.sleep: dict[str, float] = {}
        self.stable: set[str] = set()
        self.lock = threading.Lock()

    def marker(self, name: str) -> Path:
        return self.root / "markers" / f"{name.replace(':', '_')}.txt"

    def content(self, name: str) -> str:
        # a node made again makes something new, unless it is told to make the same thing (`stable`)
        return name if name in self.stable else f"{name} {self.calls[name]}"

    def node(self, base: str):
        def fn(ctx: make_nodes.Ctx):
            name = f"{base}:{ctx.cid}" if ctx.cid else base
            t0 = time.monotonic()
            with self.lock:
                self.calls[name] = self.calls.get(name, 0) + 1
                self.priority[name] = ctx.cfg.get("llm_priority")
            if name in self.during:
                self.during[name]()
            time.sleep(self.sleep.get(name, SLEEP))
            with self.lock:
                if self.fail.get(name, 0) > 0:
                    self.fail[name] -= 1
                    raise RuntimeError(f"{name} broke")
            self.marker(name).parent.mkdir(parents=True, exist_ok=True)
            self.marker(name).write_text(self.content(name))
            with self.lock:
                self.times[name] = (t0, time.monotonic())
            return {"warnings": self.warn.get(name, [])}
        return fn

    def outputs(self, base: str):
        def fn(ctx: make_nodes.Ctx):
            return [self.marker(f"{base}:{ctx.cid}" if ctx.cid else base)]
        return fn


def _story(work: Path, root: Path, script: str = "approved") -> None:
    steps = {n: {"status": "not_started", "task_id": None, "error": None, "note": None, "updated_at": None,
                 "approved_at": None} for n in stories.STEPS}
    for n in ("source", "bible", "outline", "retention"):
        steps[n]["status"] = "approved"
    steps["script"]["status"] = script
    design = work / "s-design"
    stories.write_json(design / "bible.json", {"story": {"title": "T"}, "characters": [{"id": c, "name": c} for c in CHARS]})
    stories.write_json(work / "s" / "script.json", {"parts": [{"part": 1, "scenes": []}]})
    stories.write_json(work / "s" / "hooks.json", {"parts": []})
    (work / "s" / "voices.json").write_text('{"narrator": "one"}')
    stories.write_json(work / "s" / "story.json", {
        "id": "s", "title": "T", "look": "dark_storybook", "parts": 1, "writer": "room", "origin": "studio",
        "bible": str(design / "bible.json"), "source": {"kind": "brief", "transcript": None, "brief": "x"},
        "created_at": "x", "updated_at": "x", "steps": steps})


@pytest.fixture()
def fakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fakes:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(stories, "WORK", work)
    monkeypatch.setattr(library, "LIB", tmp_path / "library")
    monkeypatch.setattr(stories, "story_cfg", lambda cfg, raw: dict(cfg))
    monkeypatch.setattr(make_run, "HARVEST", False)
    f = Fakes(tmp_path)
    monkeypatch.setattr(make_nodes, "RUN", {b: f.node(b) for b in make_nodes.RUN})
    monkeypatch.setattr(make_nodes, "OUTPUTS", {b: f.outputs(b) for b in make_nodes.OUTPUTS})
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: False)
    _story(work, tmp_path)
    return f


def _run(**kw) -> dict:
    return make_run.run("s", {"x": 1}, **kw)


def _raw() -> dict:
    return json.loads((stories.WORK / "s" / "story.json").read_text())


PER_CHAR = [f"{b}:{c}" for b in ("plan_drawings", "heights") for c in CHARS]
EXTRAS = ["prop_sides", "set_heights", "set_heights_late", *PER_CHAR]
ALL = ["cast", "hooks", "voices", "kit_plan", "sets", "props", "sound_prep", "storyboard", *EXTRAS,
       "restage", "shots", "shots_redo", "sound_mix", "assemble", "line_check", "render"]


def test_order_follows_the_graph_and_independent_nodes_overlap(fakes):
    fakes.sleep = {"sets": SLEEP * 4}     # a slow set angle
    rec = _run()
    assert rec["status"] == "done"
    assert set(fakes.calls) == set(ALL) and all(v == 1 for v in fakes.calls.values())
    graph = make_run.build_graph(make_nodes.Ctx("s", {}), stories.load_raw("s"))
    for name, node in graph.items():
        for dep in node.waits:
            assert fakes.times[name][0] >= fakes.times[dep][1] - 0.01, (name, dep)
    # what waits only for the script starts together
    starts = [fakes.times[n][0] for n in ("cast", "hooks", "voices", "kit_plan", "sound_prep")]
    assert max(starts) - min(starts) < SLEEP / 2
    # the plan and the shots don't wait for the sets: the shots are written while the sets still land
    e0, e1 = fakes.times["sets"]
    assert fakes.times["storyboard"][0] < e1
    s0, s1 = fakes.times["shots"]
    assert s0 < e1 and e0 < s1
    # what the plan uses is drawn after it, beside the shot calls; restaging waits for every drawing
    assert fakes.times["plan_drawings:aarav"][0] >= fakes.times["storyboard"][1] - 0.01
    assert fakes.times["plan_drawings:aarav"][0] < s1
    assert fakes.times["restage"][0] >= max(fakes.times[n][1] for n in ("sets", "props", *EXTRAS)) - 0.01
    assert rec["nodes"]["render"]["status"] == "done"
    assert rec["chain"][-1] == "render" and rec["chain"][0] in ("cast", "hooks", "voices", "kit_plan")
    assert json.loads((stories.WORK / "s" / "run.json").read_text())["status"] == "done"


def test_the_extras_wait_only_for_what_they_are_drawn_from(fakes):
    # aarav's turned views are slow; the sets are slower still
    fakes.sleep = {"plan_drawings:aarav": SLEEP * 4, "sets": SLEEP * 6}
    rec = _run()
    assert rec["status"] == "done"
    t = fakes.times
    sb_end = t["storyboard"][1]
    # a prop's sides need only the props, meera from below only meera's views: both go beside aarav's views
    assert t["prop_sides"][0] < t["plan_drawings:aarav"][1] and t["prop_sides"][0] >= sb_end - 0.01
    assert t["heights:meera"][0] < t["plan_drawings:aarav"][1]
    # aarav from below waits for aarav's views, the sets from below for the set angles
    assert t["heights:aarav"][0] >= t["plan_drawings:aarav"][1] - 0.01
    # an old place from below starts with the plan, beside the slow set angles; only a new place's waits for them
    assert sb_end - 0.01 <= t["set_heights"][0] < t["sets"][1]
    assert t["set_heights_late"][0] >= max(t["sets"][1], t["set_heights"][1]) - 0.01
    assert t["restage"][0] >= max(t[n][1] for n in EXTRAS) - 0.01
    assert "Drawn from low and high · aarav" in {r["label"] for r in rec["nodes"].values()}


def test_only_a_base_name_means_every_character(fakes):
    rec = _run(only=["plan_drawings"])
    assert rec["status"] == "failed"         # their storyboard was never made in this run
    assert {n for n, r in rec["nodes"].items() if r["runs"]} == {"plan_drawings:aarav", "plan_drawings:meera"}


def test_critical_nodes_get_the_critical_priority(fakes):
    _run()
    assert fakes.priority["storyboard"] == "critical" and fakes.priority["shots"] == "critical"
    assert fakes.priority["plan_drawings:aarav"] == "critical" and fakes.priority["heights:meera"] == "critical"
    assert fakes.priority["cast"] == "critical"
    assert fakes.priority["sets"] == "background" and fakes.priority["sound_mix"] == "background"


def test_steps_are_approved_by_the_run(fakes):
    _run()
    raw = _raw()
    for step in ("cast", "hooks", "kit", "storyboard", "voices", "sound", "animate"):
        st = raw["steps"][step]
        assert st["status"] == "approved" and st["approved_by"] == "run", step
        assert st["note"].startswith("Made by the run") and "before_run" not in st
    assert raw["steps"]["script"]["status"] == "approved" and raw["steps"]["script"].get("approved_by") is None
    view = stories.get_story("s")
    assert next(s for s in view.steps if s.name == "kit").approved_by == "run"


def test_a_failing_node_is_retried_then_reported_while_the_rest_finishes(fakes):
    fakes.fail = {"sets": 5, "voices": 1}
    rec = _run()
    assert rec["status"] == "failed" and rec["failed"] == ["sets"]
    assert "Set angles failed" in rec["error"] and "sets broke" in rec["error"]
    n = rec["nodes"]
    assert fakes.calls["sets"] == 2 and n["sets"]["attempts"] == 2
    assert n["voices"]["status"] == "done" and n["voices"]["attempts"] == 2
    assert any("tried again" in w for w in n["voices"]["warnings"])
    for name in ("set_heights_late", "restage", "shots_redo", "assemble", "render"):
        assert n[name]["status"] == "blocked" and name not in fakes.calls
    for name in ("voices", "storyboard", "shots", "sound_mix", "plan_drawings:aarav", "props", "prop_sides",
                 "set_heights", "heights:meera"):     # only a new place from low and high waits for the set angles
        assert n[name]["status"] == "done"
    raw = _raw()
    assert raw["steps"]["kit"]["status"] == "failed" and "Set angles" in raw["steps"]["kit"]["error"]
    assert raw["steps"]["voices"]["status"] == "approved"
    assert raw["steps"]["animate"]["status"] == "not_started"
    assert raw["steps"]["storyboard"]["status"] == "not_started"   # its restaging waits for the sets


def test_a_second_run_resumes_where_the_first_stopped(fakes):
    fakes.fail = {"sets": 5}
    _run()
    first = dict(fakes.calls)
    fakes.fail = {}
    rec = _run()
    assert rec["status"] == "done"
    ran_again = {n for n in fakes.calls if fakes.calls[n] > first.get(n, 0)}
    assert ran_again == {"sets", "set_heights_late", "restage", "shots_redo", "assemble", "line_check", "render"}
    assert rec["nodes"]["voices"]["status"] == "kept" and rec["nodes"]["voices"]["reason"].startswith("Unchanged")
    assert _raw()["steps"]["kit"]["status"] == "approved"
    # a third run has nothing to do
    second = dict(fakes.calls)
    rec = _run()
    assert rec["status"] == "done" and all(r["status"] == "kept" for r in rec["nodes"].values())
    assert fakes.calls == second


def test_a_changed_input_reruns_what_depends_on_it(fakes):
    _run()
    first = dict(fakes.calls)
    (stories.WORK / "s" / "voices.json").write_text('{"narrator": "two"}')   # another narrator
    rec = _run()
    ran_again = {n for n in fakes.calls if fakes.calls[n] > first[n]}
    assert ran_again == {"voices", "storyboard", *EXTRAS, "restage", "shots",
                         "shots_redo", "sound_mix", "assemble", "line_check", "render"}
    assert rec["nodes"]["kit_plan"]["status"] == "kept" and rec["nodes"]["cast"]["status"] == "kept"


def test_a_node_made_again_with_the_same_result_keeps_what_follows(fakes):
    fakes.stable = {"voices"}
    _run()
    first = dict(fakes.calls)
    (stories.WORK / "s" / "voices.json").write_text('{"narrator": "two"}')
    rec = _run()
    assert {n for n in fakes.calls if fakes.calls[n] > first[n]} == {"voices"}
    assert rec["nodes"]["storyboard"]["status"] == "kept"


def test_a_deleted_output_is_made_again(fakes):
    _run()
    first = dict(fakes.calls)
    fakes.marker("sets").unlink()
    _run()
    assert fakes.calls["sets"] == first["sets"] + 1
    assert fakes.calls["kit_plan"] == first["kit_plan"]


def test_from_scratch_makes_everything_again(fakes):
    _run()
    _run(from_scratch=True)
    assert all(c == 2 for c in fakes.calls.values())


def test_warnings_never_fail_the_run(fakes):
    fakes.warn = {"storyboard": ["shot p1s3 is long"], "shots": ["shot p1s4 fell back to a plain shot"]}
    rec = _run()
    assert rec["status"] == "done"
    assert "Storyboard plan: shot p1s3 is long" in rec["warnings"]
    assert rec["nodes"]["shots"]["warnings"] == ["shot p1s4 fell back to a plain shot"]


def test_run_step_refuses_during_the_run_and_the_lock_goes_after(fakes):
    seen: dict[str, object] = {}

    def try_step():
        seen["active"] = stories.run_active("s")
        try:
            stories.run_step("s", "bible")
        except stories.Conflict as exc:
            seen["refused"] = str(exc)
        try:
            make_run.run("s", {})
        except stories.Conflict as exc:
            seen["second"] = str(exc)
    fakes.during = {"kit_plan": try_step}
    _run()
    assert seen["active"] is True and seen["refused"] == stories.RUN_BUSY
    assert "already making" in seen["second"]
    assert stories.run_active("s") is False


class Boom(BaseException):
    pass


def test_the_lock_and_steps_are_released_when_the_run_crashes(fakes):
    def boom():
        raise Boom("power cut")
    fakes.during = {"storyboard": boom}
    with pytest.raises(Boom):
        _run()
    assert stories.run_active("s") is False
    raw = _raw()
    assert not [n for n, st in raw["steps"].items() if st["status"] == "running"]
    assert raw["steps"]["storyboard"]["status"] == "failed"
    assert raw["steps"]["voices"]["status"] == "approved"
    rec = make_run.read_run("s")
    assert rec["status"] == "failed" and "power cut" in rec["error"]


def _die_in_a_node(work: str, lib: str, root: str) -> None:
    stories.WORK, library.LIB = Path(work), Path(lib)
    stories.story_cfg = lambda cfg, raw: dict(cfg)
    make_run.HARVEST = False
    f = Fakes(Path(root))
    make_nodes.RUN = {b: f.node(b) for b in make_nodes.RUN}
    make_nodes.OUTPUTS = {b: f.outputs(b) for b in make_nodes.OUTPUTS}
    make_nodes.cast_drawn = lambda ctx: False
    f.during = {"storyboard": lambda: os._exit(3)}
    task = tasks.register("story_make", "Make it", {"story": "s"})
    make_run.run("s", {}, task_id=task.id)


def test_a_killed_run_process_frees_the_story(fakes, tmp_path):
    proc = mp.get_context("spawn").Process(target=_die_in_a_node,
                                            args=(str(stories.WORK), str(library.LIB), str(tmp_path)))
    proc.start()
    proc.join(60)
    assert proc.exitcode == 3
    assert stories.run_active("s") is False
    raw = stories.load_raw("s")        # the dead task's steps are reconciled to failed
    assert not [n for n, st in raw["steps"].items() if st["status"] == "running"]
    assert raw["steps"]["storyboard"]["status"] == "failed"
    assert raw["steps"]["voices"]["status"] == "approved"
    rec = _run()                       # and the next run picks up there
    assert rec["status"] == "done" and rec["nodes"]["voices"]["status"] == "kept"


def test_the_cast_alone_runs_before_the_script(fakes):
    stories.update_raw("s", lambda r: r["steps"]["script"].update(status="review"))
    with pytest.raises(stories.Conflict, match="Approve the Script"):
        _run()
    assert not [st for st in _raw()["steps"].values() if st["status"] == "running"]
    rec = _run(only=["cast"])
    assert rec["status"] == "done" and set(fakes.calls) == {"cast"}
    assert _raw()["steps"]["cast"]["status"] == "approved"
    assert _raw()["steps"]["kit"]["status"] == "not_started"


def test_until_stops_after_a_node(fakes):
    rec = _run(until="storyboard")
    assert rec["status"] == "done"
    assert set(fakes.calls) == {"cast", "voices", "kit_plan", "storyboard"}   # a room story's script holds its hooks
    raw = _raw()
    assert raw["steps"]["storyboard"]["status"] == "not_started"   # restaging is part of it and wasn't run
    assert raw["steps"]["voices"]["status"] == "approved"


def test_a_drawn_cast_is_not_drawn_again(fakes, monkeypatch):
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: True)
    rec = _run()
    assert "cast" not in fakes.calls and rec["nodes"]["cast"]["status"] == "kept"
    assert rec["nodes"]["cast"]["reason"] == "The cast is drawn"


def test_a_step_approved_by_hand_is_taken_over(fakes):
    for n in ("voices",):
        fakes.marker(n).parent.mkdir(parents=True, exist_ok=True)
        fakes.marker(n).write_text("made by hand")
    stories.update_raw("s", lambda r: r["steps"]["voices"].update(status="approved", note="mine"))
    rec = _run()
    assert "voices" not in fakes.calls and rec["nodes"]["voices"]["status"] == "kept"
    assert _raw()["steps"]["voices"]["note"] == "mine"


def test_timeline_shows_the_chain_and_total(fakes):
    lines: list[str] = []
    rec = _run(on_event=lambda e, n, r: lines.append(make_run.event_line(e, n, r, 1.0)))
    text = make_run.timeline(rec)
    assert "Chain that set the total:" in text and "Render" in text and "Total:" in text
    assert any("start  Storyboard plan" in ln for ln in lines) and any("done" in ln for ln in lines)
    model = make_run.as_model(rec)
    assert model.status == "done" and len(model.nodes) == len(ALL)


def test_the_api_starts_the_run_in_a_worker_and_shows_its_record(fakes, monkeypatch):
    from fastapi.testclient import TestClient
    from reelgen.studio import server
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    client = TestClient(server.app)
    assert client.get("/api/stories/s/run").status_code == 404
    r = client.post("/api/stories/s/make", json={"until": "voices"})
    assert r.status_code == 200 and r.json()["action"] == "story_make"
    task_id = r.json()["id"]
    raw = _raw()
    assert raw["steps"]["voices"]["status"] == "running" and raw["steps"]["voices"]["task_id"] == task_id
    assert client.post("/api/stories/s/make").status_code == 409            # one run at a time
    assert client.post("/api/stories/s/steps/voices/run").status_code == 409
    out = make_run.run_task(tasks.read_raw(task_id), {}, lambda text: None)   # what the worker does
    assert out == {"kind": "make", "id": "s", "status": "done", "failed": []}
    r = client.get("/api/stories/s/run")
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert {n["name"] for n in r.json()["nodes"]} == {"voices"}
    assert _raw()["steps"]["voices"]["status"] == "approved"


def test_the_cli_prints_a_line_per_node_and_the_timeline(fakes):
    from typer.testing import CliRunner
    from reelgen.cli import app
    res = CliRunner().invoke(app, ["make-it", "s", "--until", "storyboard"])
    assert res.exit_code == 0, res.output
    assert "start  Storyboard plan" in res.output and "done  Storyboard plan" in res.output
    assert "Chain that set the total:" in res.output and "Total:" in res.output
    task = tasks.list_tasks(5)[0]
    assert task.action == "story_make" and task.status == "done"


# ---- the cast drawn in the background once the bible is approved


def test_the_cast_is_drawn_early_without_marking_a_step(fakes, monkeypatch):
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    stories.update_raw("s", lambda r: r["steps"]["script"].update(status="not_started"))
    seen: dict[str, object] = {}

    def meanwhile():
        seen["cast_busy"] = stories.cast_active("s") and not stories.run_active("s")
        for step in ("cast", "bible"):
            with pytest.raises(stories.Conflict, match="in the background"):
                stories.run_step("s", step)
        seen["script"] = stories.run_step("s", "script").action      # the creator goes on writing
        seen["steps"] = {n: st["status"] for n, st in stories.load_raw("s")["steps"].items()}
    fakes.during = {"cast": meanwhile}
    rec = make_run.run_cast_early("s", {"x": 1}, task_id="t1")
    assert rec["status"] == "done" and fakes.calls == {"cast": 1}
    assert fakes.priority["cast"] == "background"
    assert seen["cast_busy"] is True and seen["script"] == "story_script"
    assert seen["steps"]["cast"] == "not_started"
    raw = _raw()
    assert raw["steps"]["cast"]["status"] == "not_started" and raw["cast_early"]["status"] == "done"
    assert (stories.WORK / "s" / make_run.CAST_FILE).is_file() and not (stories.WORK / "s" / "run.json").exists()
    assert stories.cast_active("s") is False


def test_a_run_started_while_the_cast_is_drawn_waits_for_it(fakes, monkeypatch):
    drawn, started = threading.Event(), threading.Event()
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: drawn.is_set())
    fakes.sleep = {"cast": SLEEP * 4}
    fakes.during = {"cast": started.set}
    base = make_nodes.RUN["cast"]

    def cast(ctx):
        out = base(ctx)
        drawn.set()
        return out
    monkeypatch.setitem(make_nodes.RUN, "cast", cast)
    early = threading.Thread(target=make_run.run_cast_early, args=("s", {}))
    early.start()
    assert started.wait(5)
    rec = _run()
    early.join(10)
    assert rec["status"] == "done"
    assert fakes.calls["cast"] == 1                         # drawn once, by the early draw
    assert rec["nodes"]["cast"]["status"] == "done"
    # what waits for the cast waited for the early draw; the rest did not
    assert fakes.times["storyboard"][0] >= fakes.times["cast"][1] - 0.01
    assert fakes.times["kit_plan"][0] < fakes.times["cast"][1]
    assert _raw()["steps"]["cast"]["status"] == "approved"


def test_a_failed_early_draw_is_made_by_the_run(fakes):
    fakes.fail = {"cast": 2}
    rec = make_run.run_cast_early("s", {})
    assert rec["status"] == "failed" and _raw()["cast_early"]["status"] == "failed"
    assert _raw()["steps"]["cast"]["status"] == "not_started"
    rec = _run()
    assert rec["status"] == "done" and fakes.calls["cast"] == 3


def test_approving_the_bible_starts_the_early_draw_and_it_can_be_switched_off(fakes, monkeypatch):
    from fastapi.testclient import TestClient
    from reelgen.studio import server
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(tasks, "_alive", lambda pid: True)
    client = TestClient(server.app)

    def review():
        stories.update_raw("s", lambda r: r["steps"]["bible"].update(status="review"))
    review()
    assert client.post("/api/stories/s/steps/bible/approve").status_code == 200
    assert [t.action for t in tasks.list_tasks(5)] == ["story_cast_early"]
    assert make_run.start_cast_early("s", {make_run.CAST_EARLY: False}) is None
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: True)
    assert make_run.start_cast_early("s", {}) is None           # nothing to draw
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: False)

    def broken(*a, **k):
        raise OSError("no worker")
    monkeypatch.setattr(tasks, "create", broken)
    review()
    r = client.post("/api/stories/s/steps/bible/approve")        # never fails the approval
    assert r.status_code == 200 and _raw()["steps"]["bible"]["status"] == "approved"


def test_the_cli_draws_the_cast_early(fakes, monkeypatch):
    from typer.testing import CliRunner
    from reelgen.cli import app
    res = CliRunner().invoke(app, ["cast-early", "s"])
    assert res.exit_code == 0, res.output
    assert fakes.calls == {"cast": 1} and "Cast fronts" in res.output
    monkeypatch.setattr(make_nodes, "cast_drawn", lambda ctx: True)
    res = CliRunner().invoke(app, ["cast-early", "s"])
    assert res.exit_code == 0 and "Nothing to draw: the cast is drawn" in res.output


def test_the_worker_runs_the_early_draw(fakes):
    out = make_run.run_cast_task({"id": "t9", "params": {"story": "s"}}, {}, lambda text: None)
    assert out == {"kind": "make", "id": "s", "status": "done", "failed": []} and fakes.calls == {"cast": 1}
    assert _raw()["cast_early"]["task_id"] == "t9"


def test_a_storyboard_approved_by_hand_survives_new_drawings(fakes):
    """New drawings (the kit plan, the cast) only need a restage; a storyboard the creator approved stays theirs while
    the voices are unchanged (Do Maa, 29 Nov: the run re-planned it and lost the creator's staging)."""
    for n in ("voices", "storyboard"):
        fakes.marker(n).parent.mkdir(parents=True, exist_ok=True)
        fakes.marker(n).write_text("made by hand")

    def approve(r):
        for n in ("voices", "storyboard"):
            r["steps"][n].update(status="approved", approved_at="2099-01-01T00:00:00")
    stories.update_raw("s", approve)
    rec = _run()
    assert "kit_plan" in fakes.calls and rec["nodes"]["kit_plan"]["status"] != "kept"     # the drawings changed
    assert "storyboard" not in fakes.calls and rec["nodes"]["storyboard"]["status"] == "kept"


def test_a_step_redone_by_hand_keeps_its_approval_through_start(fakes, monkeypatch):
    """Do Maa, 29 Nov: the creator re-planned the storyboard (its task finished), approved it, pressed Make it. start()
    kept the redo's finished task on the step it marked running, so the next load reconciled it back to review before
    the run's task was linked; the run saw it unapproved and planned it again."""
    for n in ("voices", "storyboard"):
        fakes.marker(n).parent.mkdir(parents=True, exist_ok=True)
        fakes.marker(n).write_text("made by hand")
    stories.update_raw("s", lambda r: r["steps"]["voices"].update(status="approved", approved_at="2099-01-01T00:00:00"))
    stories.update_raw("s", lambda r: r["steps"]["storyboard"].update(
        status="approved", approved_at="2099-01-01T00:00:00", task_id="old-redo"))
    real_get = tasks.get
    monkeypatch.setattr(tasks, "get", lambda tid: SimpleNamespace(status="done", error=None) if tid == "old-redo"
                        else real_get(tid))
    _, _cfg, graph, selected = make_run._plan("s", {"x": 1}, None, None)
    make_run.prepare("s", selected, graph)                      # what start() does, before the task exists
    st = stories.load_raw("s")["steps"]["storyboard"]           # any load in between reconciles
    assert st["status"] == "running" and st["task_id"] is None and st["before_run"]["status"] == "approved"
    make_run.link_task("s", "run-1")
    assert stories.load_raw("s")["steps"]["storyboard"]["task_id"] == "run-1"
