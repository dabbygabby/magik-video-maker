"""Studio retention check: deterministic rules, the Claude merge, applying fixes, skip and the route (no network)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_studio_stories import env, new_story  # noqa: F401 - env is a fixture

from reelgen import job as jobmod, retention
from reelgen.llm import LLM
from reelgen.studio import server, stories, story_audio, story_retention as sr, story_views

CFG = {"model_default": "m"}


# ------------------------------------------------------------------------------------------------ story


def script():
    sc = {"id": "p1s1", "lines": [
        {"speaker": "narrator", "hinglish": "hook", "devanagari": "हुक", "beat": "hook"},
        {"speaker": "narrator", "hinglish": "proof line", "devanagari": "प्रूफ", "beat": "proof"},
        {"speaker": "narrator", "hinglish": "lekin ab", "devanagari": "लेकिन", "beat": "turn"},
        {"speaker": "narrator", "hinglish": "reveal", "devanagari": "रिवील", "beat": "reveal"},
        {"speaker": "narrator", "hinglish": "bhejo", "devanagari": "भेजो", "beat": "cta"}]}
    return {"title": "T", "parts": [{"part": 1, "title": "One", "hook": "h", "scenes": [sc]}]}


@pytest.fixture()
def story(env, monkeypatch):  # noqa: F811
    work = env / "work"
    monkeypatch.setattr(jobmod, "WORK", work)
    s = new_story()
    (work / s.id).mkdir(exist_ok=True)
    (work / s.id / "script.json").write_text(json.dumps(script()))
    return SimpleNamespace(id=s.id, work=work)


def label(**kw):
    p = {"part": 1, "proof_label": "answers", "hook_kind": "felt_loss", "tool_line": "", "fixes": []}
    p.update(kw)
    return {"parts": [p]}


def fake_ask(monkeypatch, data, seen=None):
    def ask(self, name, variables, **kw):
        if seen is not None:
            seen.append((name, variables, kw))
        kw["validate"](data)
        return data
    monkeypatch.setattr(LLM, "ask", ask)


def run(story, item=None, steps=None):
    story_audio_calls = steps if steps is not None else []
    sr.run_retention(stories.load_raw(story.id), CFG, None, item, story_audio_calls.append)
    return sr.retention_view(story.id)


def test_requires_script(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(jobmod, "WORK", env / "work")
    s = new_story()
    with pytest.raises(ValueError, match="Write the script first"):
        run(SimpleNamespace(id=s.id))


def test_check_merges_labels_and_fixes(story, monkeypatch):
    seen = []
    fake_ask(monkeypatch, label(proof_label="restates_hook", hook_kind="vague", tool_line="p1:p1s1:1", fixes=[
        {"key": "p1:p1s1:1", "check": "R4", "hinglish": "naya proof", "devanagari": "नया", "why": "w"},
        {"key": "p1:p1s1:3", "check": "R3", "hinglish": "reveal", "devanagari": "रिवील", "why": "same"}]), seen)
    steps = []
    v = run(story, steps=steps)
    assert steps == ["Checking the script"] and seen[0][0] == "studio_retention"
    assert seen[0][1]["parts"].startswith("Part 1 · ≈") and "estimated" in seen[0][1]["timing_note"]
    assert "p1:p1s1:1 · proof · narrator · " in seen[0][1]["parts"] and seen[0][1]["version"] == str(retention.load_rules()["version"])
    assert v.checked and v.checked_at and v.estimated and v.rules_version == retention.load_rules()["version"]
    p = v.parts[0]
    assert [c.id for c in p.checks if not c.id.startswith("study-")] == [f"R{i}" for i in range(1, 12)]   # + the reel study's checks
    st = {c.id: c.status for c in p.checks}
    assert st["R2"] == "warn" and st["R4"] == "warn" and st["R5"] == "fail" and st["R7"] in ("warn", "pass")
    assert [(f.id, f.part, f.scene, f.line, f.before) for f in p.fixes] == [("p1-1", 1, "p1s1", 1, "proof line")]
    assert (story.work / story.id / "retention.json").is_file()


def test_validator_rejects_unknown_key(story, monkeypatch):
    fake_ask(monkeypatch, label(fixes=[{"key": "p1:zz:9", "check": "R1", "hinglish": "x", "devanagari": "x",
                                        "why": "w"}]))
    with pytest.raises(ValueError, match="unknown line key"):
        run(story)


def test_apply_fixes_edits_and_rechecks_without_revoicing(story, monkeypatch):
    fake_ask(monkeypatch, label(fixes=[
        {"key": "p1:p1s1:1", "check": "R2", "hinglish": "naya", "devanagari": "नया", "why": "w"},
        {"key": "p1:p1s1:2", "check": "R4", "hinglish": "lekin naya", "devanagari": "लेकिन", "why": "w"}]))
    run(story)
    edits, voiced = [], []
    monkeypatch.setattr(story_views, "edit_line", lambda sid, e: edits.append((sid, e)))
    monkeypatch.setattr(story_audio, "run_voices", lambda *a: voiced.append(a))
    monkeypatch.setattr(story_views, "edit_line", lambda sid, e: edits.append((sid, e)))
    steps = []
    run(story, {"kind": "fixes", "ids": ["p1-1", "p1-2"]}, steps)
    assert [(e.part, e.scene, e.line, e.hinglish) for _, e in edits] == [(1, "p1s1", 1, "naya"), (1, "p1s1", 2, "lekin naya")]
    assert voiced == []
    assert steps == ["Applying 2 fixes", "Checking the script"]


def test_fixes_errors(story, monkeypatch):
    with pytest.raises(ValueError, match="Run the retention check first"):
        run(story, {"kind": "fixes", "ids": ["p1-1"]})
    fake_ask(monkeypatch, label())
    run(story)
    with pytest.raises(KeyError):
        run(story, {"kind": "fixes", "ids": ["p9-9"]})


def test_view_unchecked_shows_current_rules(story, tmp_path, monkeypatch):
    v = sr.retention_view(story.id)
    rules = retention.load_rules()
    assert not v.checked and v.estimated and v.rules_version == rules["version"] and v.rules_source == rules["source"]
    assert [(p.part, p.title, p.checks) for p in v.parts] == [(1, "One", [])] and v.parts[0].duration > 0
    data = retention.load_rules()   # the rulebook's retention rules, as a fresh dict
    data["version"] = 99
    tmp = tmp_path / "r.json"
    tmp.write_text(json.dumps(data))
    monkeypatch.setattr(retention, "RULES_PATH", tmp)
    monkeypatch.setattr(retention, "load_rules", lambda path=None, kind=None, _f=retention.load_rules: _f(tmp))
    assert sr.retention_view(story.id).rules_version == 99


def test_threshold_edit_applies_without_restart(story, tmp_path, monkeypatch):
    fake_ask(monkeypatch, label())
    data = retention.load_rules()   # the rulebook's retention rules, as a fresh dict
    next(r for r in data["rules"] if r["id"] == "R6")["params"].update(min_s=0, max_s=1000)
    tmp = tmp_path / "r.json"
    tmp.write_text(json.dumps(data))
    orig = retention.load_rules
    monkeypatch.setattr(retention, "load_rules", lambda path=None, kind=None: orig(tmp))
    v = run(story)
    assert {c.id: c.status for c in v.parts[0].checks}["R6"] == "pass"
    assert json.loads((story.work / story.id / "retention.json").read_text())["rules_version"] == data["version"]


def test_skip_only_retention_and_needs_hooks(story):
    with pytest.raises(ValueError):
        stories.skip_step(story.id, "kit")
    with pytest.raises(stories.Conflict):
        stories.skip_step(story.id, "retention")
    stories.set_step(story.id, "hooks", "approved")
    s = stories.skip_step(story.id, "retention")
    assert stories.load_raw(story.id)["steps"]["retention"]["status"] == "approved"
    assert s.id == story.id


def test_route(story, monkeypatch):
    client = TestClient(server.app)
    r = client.get(f"/api/stories/{story.id}/retention")
    assert r.status_code == 200 and r.json()["checked"] is False
    fake_ask(monkeypatch, label())
    run(story)
    assert client.get(f"/api/stories/{story.id}/retention").json()["checked"] is True



def test_running_the_check_leaves_later_steps_alone(story, monkeypatch):
    """A check only reads; applying fixes edits the script, so only that marks the storyboard, Voices and Sound out
    of date (the drawings don't depend on the wording)."""
    monkeypatch.setattr(stories.tasks, "create", lambda *a, **k: stories.tasks.Task(
        id="t1", action="story_retention", label="x", status="queued", step="", created_at="now"))
    stories.set_step(story.id, "hooks", "approved")
    for name in ("cast", "kit", "storyboard"):
        stories.set_step(story.id, name, "approved")
    stories.set_step(story.id, "voices", "review")
    stories.set_step(story.id, "sound", "review")
    stories.run_step(story.id, "retention")
    raw = stories.load_raw(story.id)
    assert raw["steps"]["voices"]["status"] == "review" and raw["steps"]["sound"]["status"] == "review"
    stories.set_step(story.id, "retention", "review")
    stories.run_step(story.id, "retention", None, {"kind": "fixes", "ids": ["p1-1"]})
    raw = stories.load_raw(story.id)
    assert raw["steps"]["voices"]["status"] == "stale" and raw["steps"]["sound"]["status"] == "stale"
    assert raw["steps"]["storyboard"]["status"] == "stale"
    assert raw["steps"]["cast"]["status"] == raw["steps"]["kit"]["status"] == "approved"


def test_redoing_the_storyboard_leaves_the_voices_approved(story, monkeypatch):
    """The voices are read from the script's words and the storyboard is planned on their timing: a new storyboard
    never changes them. The sound mix follows the cuts and the animation the shots, so those go stale (Do Maa, 29 Nov:
    every shot redo asked for the voices again)."""
    monkeypatch.setattr(stories.tasks, "create", lambda *a, **k: stories.tasks.Task(
        id="t2", action="story_storyboard", label="x", status="queued", step="", created_at="now"))
    for name in ("hooks", "retention", "cast", "kit", "storyboard", "voices", "sound", "animate"):
        stories.set_step(story.id, name, "approved")
    stories.run_step(story.id, "storyboard", "frame both cots", {"kind": "part", "part": 1})
    raw = stories.load_raw(story.id)
    assert raw["steps"]["voices"]["status"] == "approved"
    assert raw["steps"]["sound"]["status"] == "stale" and raw["steps"]["animate"]["status"] == "stale"
