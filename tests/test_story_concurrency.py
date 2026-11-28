"""story.json under many writers at once: threads and separate processes updating one story lose nothing and never
leave broken JSON (change A1 of the 27 Nov step-runner plan)."""
from __future__ import annotations

import json
import multiprocessing as mp
import threading
from pathlib import Path

import pytest

from reelgen.studio import stories, tasks

STEPS = ["bible", "outline", "script", "hooks", "retention", "cast", "kit", "storyboard", "voices", "sound", "animate"]


def _story(work: Path, story_id: str = "s") -> None:
    steps = {n: {"status": "not_started", "task_id": None, "error": None, "note": None, "updated_at": None,
                 "approved_at": None} for n in stories.STEPS}
    stories.write_json(work / story_id / "story.json", {"id": story_id, "title": "T", "steps": steps})


@pytest.fixture()
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    w = tmp_path / "work"
    w.mkdir()
    monkeypatch.setattr(stories, "WORK", w)
    _story(w)
    return w


def test_threads_updating_different_steps_lose_nothing(work):
    def worker(step: str) -> None:
        for i in range(25):
            stories.set_step("s", step, "review", note=f"{step}-{i}")
            stories.update_raw("s", lambda r: r.setdefault("counter", {}).__setitem__(
                step, r.get("counter", {}).get(step, 0) + 1))
    threads = [threading.Thread(target=worker, args=(s,)) for s in STEPS]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    raw = json.loads((work / "s" / "story.json").read_text())
    assert all(raw["steps"][s]["status"] == "review" and raw["steps"][s]["note"] == f"{s}-24" for s in STEPS)
    assert raw["counter"] == {s: 25 for s in STEPS}
    assert not list((work / "s").glob("*.tmp"))


def _proc_worker(work: str, step: str, n: int) -> None:
    stories.WORK = Path(work)
    for _ in range(n):
        stories.update_raw("s", lambda r: r.setdefault("counter", {}).__setitem__(
            step, r.get("counter", {}).get(step, 0) + 1))
        stories.load_raw("s")                     # readers alongside: never see half a file


def test_processes_updating_one_story_lose_nothing(work):
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=_proc_worker, args=(str(work), s, 30)) for s in STEPS[:6]]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    assert all(p.exitcode == 0 for p in procs)
    raw = json.loads((work / "s" / "story.json").read_text())
    assert raw["counter"] == {s: 30 for s in STEPS[:6]}


def test_update_raw_nests_and_a_failed_update_writes_nothing(work):
    before = (work / "s" / "story.json").read_text()

    def bad(raw):
        stories.set_step("s", "bible", "review")    # nested in the same thread: no deadlock
        raw["title"] = "changed"
        raise ValueError("no")
    with pytest.raises(ValueError):
        stories.update_raw("s", bad)
    after = json.loads((work / "s" / "story.json").read_text())
    assert after["title"] == "T" and after["steps"]["bible"]["status"] == "review"
    assert stories.update_raw("s", lambda r: False)["title"] == "T"
    assert json.loads(before)["steps"]["bible"]["status"] == "not_started"


def test_unknown_story_is_a_key_error_and_makes_no_folder(work):
    with pytest.raises(KeyError):
        stories.update_raw("nope", lambda r: None)
    assert not (work / "nope").exists()


def test_two_quick_runs_start_the_step_once(work, monkeypatch):
    """run_step checks and marks under one lock, so two requests at once can't both start it."""
    stories.set_step("s", "bible", "approved")
    raw = stories.load_raw("s")
    raw["origin"] = "studio"
    stories.save_raw(raw)
    started: list[str] = []
    gate = threading.Barrier(4)

    def fake_create(action, label, params, lib=None):
        started.append(action)
        return tasks.Task(id=f"t{len(started)}", action=action, label=label, status="queued", step="", created_at="x")
    monkeypatch.setattr(stories.tasks, "create", fake_create)
    monkeypatch.setattr(stories, "_reconcile", lambda raw: False)
    out: list[object] = []

    def go():
        gate.wait()
        try:
            out.append(stories.run_step("s", "outline"))
        except stories.Conflict as e:
            out.append(e)
    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(started) == 1 and sum(isinstance(o, stories.Conflict) for o in out) == 3
    assert stories.load_raw("s")["steps"]["outline"]["task_id"] == "t1"
