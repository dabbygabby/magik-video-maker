"""Waves step 2: the wave note for the writers, the story driver and the stories it creates (all stubbed)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_studio_stories import env  # noqa: F401 - fixture

from reelgen import channels, templates, waves
from reelgen.room import common
from reelgen.studio import library, stories, story_room, tasks

WAVE = {"opening": "dialogue", "opening_line": "Bhaiya, ye kya hai?", "role": "a night-shift guard"}


# ------------------------------------------------------------------------------------------------- wave_text

def test_wave_text_empty_without_wave():
    assert common.wave_text({}, True) == ""
    assert common.wave_text({"wave": None}, False) == ""


def test_wave_text_dialogue_vs_narration_and_role():
    d = common.wave_text({"wave": WAVE}, True)
    assert "all three takes open on a line of dialogue spoken inside the scene" in d
    assert "Bhaiya, ye kya hai?" in d and "a night-shift guard" in d and d.endswith("\n")
    n = common.wave_text({"wave": {**WAVE, "opening": "narration", "role": ""}}, False)
    assert "opens on the narrator" in n and "all three takes" not in n and "`openings[0]`" in n
    assert "role" not in n.lower()


# ---------------------------------------------------------------------------------------------------- advance

class Api:
    def __init__(self, steps):
        self.steps, self.calls, self.fail = steps, [], None

    def load_raw(self, sid):
        return {"steps": {k: {"status": v[0], "error": v[1] if len(v) > 1 else None} for k, v in self.steps.items()}}

    def _rec(self, name, *a):
        self.calls.append((name, *a))
        if self.fail == name:
            raise RuntimeError("busy")

    def run_step(self, sid, step): self._rec("run", step)
    def approve_step(self, sid, step): self._rec("approve", step)
    def choose_recommended(self, sid): self._rec("choose")
    def start_cast_early(self, sid, cfg): self._rec("cast")


def angle():
    return {"n": 1, "story_id": "s", "status": "created"}


def test_advance_happy_path():
    s = {"outline": ("not_started",), "bible": ("not_started",), "script": ("not_started",)}
    api, a = Api(s), angle()
    waves.advance(a, {}, api)
    assert api.calls == [("run", "outline")] and a["status"] == "story"
    s["outline"] = ("running",)
    waves.advance(a, {}, api)
    assert len(api.calls) == 1
    s["outline"] = ("review",)
    waves.advance(a, {}, api)
    assert api.calls[1:] == [("choose",), ("approve", "outline"), ("run", "bible")]
    assert a["status"] == "bible" and "story_done" in a["times"]
    s["outline"], s["bible"] = ("approved",), ("review",)
    waves.advance(a, {}, api)
    assert api.calls[4:] == [("approve", "bible"), ("cast",), ("run", "script")]
    assert a["status"] == "script" and "bible_done" in a["times"]
    s["bible"], s["script"] = ("approved",), ("review",)
    waves.advance(a, {}, api)
    assert a["status"] == "script_ready" and "script_done" in a["times"]
    n = len(api.calls)
    waves.advance(a, {}, api)
    assert len(api.calls) == n


def test_advance_retries_once_then_fails():
    api, a = Api({"outline": ("failed", "boom"), "bible": ("not_started",), "script": ("not_started",)}), angle()
    waves.advance(a, {}, api)
    assert api.calls == [("run", "outline")] and a["retries"] == {"outline": 1}
    waves.advance(a, {}, api)
    assert len(api.calls) == 1 and a["status"] == "failed" and a["error"] == "boom"


def test_advance_run_step_exception_is_recorded_and_not_counted():
    api, a = Api({"outline": ("approved",), "bible": ("approved",), "script": ("not_started",)}), angle()
    api.fail = "run"
    waves.advance(a, {}, api)
    assert "busy" in a["last_error"] and not a.get("retries") and a["status"] == "created"
    api.fail = None
    waves.advance(a, {}, api)
    assert api.calls[-1] == ("run", "script")


# -------------------------------------------------------------------------------------------------- run_drive

def drive_wave(env, monkeypatch, n=2):
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    wave = {"id": "w1", "channel": "red", "topic": "T", "status": "writing",
            "angles": [{"n": i, "title": f"a{i}", "story_id": f"s{i}", "status": "created"} for i in range(1, n + 1)]}
    waves.save(wave)
    return wave


def test_run_drive_stops_when_all_ready(env, monkeypatch):
    drive_wave(env, monkeypatch)
    rounds = []

    def adv(a, cfg, api=None):
        a["status"] = "script_ready" if len(rounds) >= 1 else "story"

    monkeypatch.setattr(waves, "advance", adv)
    monkeypatch.setattr(waves, "_sleep", lambda s: rounds.append(s))
    msgs = []
    res = waves.run_drive({"params": {"wave": "w1"}}, {}, msgs.append)
    w = waves.load("w1")
    assert w["status"] == "scripts_ready" and w["finished_at"] and res["ready"] == 2
    assert msgs[0] == "0 of 2 scripts ready" and msgs[-1] == "2 of 2 scripts ready"


def test_run_drive_gives_up_after_limit(env, monkeypatch):
    drive_wave(env, monkeypatch)
    clock = iter([0, 1, DRIVE := waves.DRIVE_LIMIT + 5, DRIVE + 6, DRIVE + 7])
    monkeypatch.setattr(waves.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(waves, "advance", lambda a, cfg, api=None: a.update(status="script_ready") if a["n"] == 1 else None)
    monkeypatch.setattr(waves, "_sleep", lambda s: None)
    waves.run_drive({"params": {"wave": "w1"}}, {}, lambda m: None)
    w = waves.load("w1")
    assert w["status"] == "scripts_ready"
    assert [a["status"] for a in w["angles"]] == ["script_ready", "failed"]
    assert w["angles"][1]["error"] == "took too long"


# ------------------------------------------------------------------------------------------------------- start

@pytest.fixture()
def wch(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels, "DIR", env / "library" / "channels")
    monkeypatch.setattr(waves, "WAVES", env / "library" / "waves")
    (env / "library" / "channels").mkdir(parents=True)
    c = channels.validate({"id": "red", "name": "Red", "genre": "horror", "language": "hinglish",
                           "audience": "Young Indians", "defaults": {"look": "dark_storybook"}}, "red")
    (env / "library" / "channels" / "red.json").write_text(json.dumps(c))
    return c


def planned(n=5):
    return {"id": "w1", "channel": "red", "topic": "Night guards", "status": "angles",
            "angles": [{"n": i, "kind": "new", "title": f"Title {i}", "premise": f"Premise {i}", "template": f"t{i}",
                        "opening": "dialogue" if i % 2 else "narration", "opening_line": f"Line {i}",
                        "role": "a guard" if i == 1 else "", "brief": " ".join(["word"] * 120), "status": "planned",
                        "story_id": None} for i in range(1, n + 1)]}


def test_start_creates_stories_once(wch, monkeypatch):
    waves.save(planned())
    reqs, raws, made = [], {}, []
    monkeypatch.setattr(stories, "create_story", lambda r: reqs.append(r) or SimpleNamespace(id=f"st{len(reqs)}"))
    monkeypatch.setattr(stories, "update_raw",
                        lambda sid, fn: (lambda raw: (fn(raw), raws.__setitem__(sid, raw)))({}))
    monkeypatch.setattr(tasks, "create", lambda action, label, params: made.append((action, label, params))
                        or SimpleNamespace(id="task1"))
    t = waves.start("w1")
    assert t.id == "task1" and len(reqs) == 5 and made == [("wave_drive", "Wave · Night guards", {"wave": "w1"})]
    r = reqs[1]
    assert r.from_templates is True and r.template == "t2" and r.parts == 1 and r.telling == "Premise 2"
    assert r.writer == "room" and r.channel == "red" and r.mechanic == "none" and r.format == "story"
    assert "Night guards" in r.source.brief and r.look == "dark_storybook"
    assert raws["st1"]["wave"] == {"id": "w1", "n": 1, "opening": "dialogue", "opening_line": "Line 1", "role": "a guard"}
    w = waves.load("w1")
    assert w["status"] == "writing" and w["drive_task"] == "task1" and w["started_at"]
    assert [a["story_id"] for a in w["angles"]] == [f"st{i}" for i in range(1, 6)]
    assert all(a["status"] == "created" and "created" in a["times"] for a in w["angles"])
    waves.start("w1")
    assert len(reqs) == 5 and len(made) == 2


def test_start_needs_angles_and_a_look(wch):
    waves.save({**planned(), "angles": []})
    with pytest.raises(ValueError):
        waves.start("w1")


# ------------------------------------------------------------------------------------- audience and harvest

def test_channel_audience(wch):
    assert story_room._channel_audience({"channel": "red"}) == "Young Indians"
    assert story_room._channel_audience({}) is None
    assert story_room._channel_audience({"channel": "nope"}) is None


def test_harvest_takes_a_lock(tmp_path):
    work, out, lib = tmp_path / "w", tmp_path / "o", tmp_path / "l"
    work.mkdir()
    out.mkdir()
    library.harvest(work, out, lib)
    assert (lib / ".harvest.lock").exists()


def test_wave_drive_is_a_known_task_action():
    """The studio lists tasks through the Task schema: an unknown action would fail validation there."""
    from reelgen.studio.schemas import Task
    Task(id="t", action="wave_drive", label="Wave · x", status="running", step="", created_at="2026-11-28T00:00:00")


def test_a_wave_story_drops_the_templates_vote():
    """Wave reels stand alone: a vote that decides the next part becomes no ask; other asks and other stories stay."""
    from reelgen.room.writer import effective_ask, wave_template
    vote = {"id": "t", "ask": {"kind": "spoken_vote"}}
    assert effective_ask(wave_template(vote, {"wave": {"n": 1}})) == "none"
    assert effective_ask(wave_template({"id": "t", "ask": {"kind": "text_vote"}}, {"wave": {"n": 1}})) == "none"
    assert effective_ask(wave_template(vote, {"wave": None})) == "spoken_vote"
    assert effective_ask(wave_template({"id": "t", "ask": {"kind": "send_text_after"}}, {"wave": {"n": 1}})) == "send_text_after"


@pytest.mark.parametrize("status", ["approved", "rejected", "making", "made", "make_failed"])
def test_the_driver_leaves_a_decided_script_alone(status):
    """Approving one script while others are still being written must not be undone by the driver."""
    calls = []
    api = SimpleNamespace(load_raw=lambda sid: calls.append("load") or {"steps": {}},
                          run_step=lambda *a: calls.append("run"), approve_step=lambda *a: calls.append("approve"),
                          choose_recommended=lambda *a: None, start_cast_early=lambda *a: None)
    angle = {"n": 1, "story_id": "s", "status": status}
    waves.advance(angle, {}, api)
    assert angle["status"] == status and calls == []


def test_the_drive_ends_when_the_rest_are_ready_and_never_fails_a_decided_script(tmp_path, monkeypatch):
    monkeypatch.setattr(waves, "WAVES", tmp_path)
    wave = {"id": "w", "angles": [{"n": 1, "story_id": "a", "status": "approved"},
                                  {"n": 2, "story_id": "b", "status": "script"}]}
    waves.save(wave)
    monkeypatch.setattr(waves, "advance", lambda a, cfg: a.update(status="script_ready") if a["n"] == 2 else None)
    out = waves.run_drive({"params": {"wave": "w"}}, {}, lambda m: None)
    w = waves.load("w")
    assert out["ready"] == 2 and w["status"] == "scripts_ready" and w["angles"][0]["status"] == "approved"


def test_wave_lock_is_reentrant_and_excludes_other_threads(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(waves, "WAVES", tmp_path)
    order = []
    with waves.wave_lock("w"):
        with waves.wave_lock("w"):            # re-entrant: no deadlock in one thread
            order.append("inner")
        t = threading.Thread(target=lambda: (waves.wave_lock("w").__enter__(), order.append("other")))
        t.start()
        t.join(0.3)
        assert t.is_alive() and order == ["inner"]   # the other thread waits for the lock
    t.join(2)
    assert order == ["inner", "other"]
