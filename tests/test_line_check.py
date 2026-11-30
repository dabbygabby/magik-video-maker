import json
from pathlib import Path

import pytest

from reelgen import line_check as lc
from reelgen.job import StageError

LINES = [{"scene": "s1", "i": i, "speaker": "maa", "hinglish": f"line {i}", "start": 2.0 * i, "end": 2.0 * i + 1.0}
         for i in range(4)]
PLAN = {"shots": [{"id": "a", "start": 0, "end": 4}, {"id": "b", "start": 4, "end": 8}],
        "beats": [{"beat": "hook", "scene": "s1", "i": 0}]}


@pytest.fixture
def job(tmp_path, monkeypatch):
    jd = tmp_path / "j1"
    jd.mkdir()
    (jd / "lines.json").write_text(json.dumps(LINES))
    (jd / "plan.json").write_text(json.dumps(PLAN))
    (jd / "part.json").write_text(json.dumps({"hook_text": "HOOK CARD"}))
    (jd / "j1.mp4").write_bytes(b"x")

    def frames(video, times, fps, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        ps = []
        for k, _ in enumerate(times):
            p = out_dir / f"frame-{k:02d}.png"
            p.write_bytes(b"p")
            ps.append(p)
        return ps
    monkeypatch.setattr(lc, "video_frames", frames)
    calls = []

    class FakeLLM:
        def __init__(self, *a, **k): pass

        def ask(self, name, variables, **kw):
            calls.append((variables, kw))
            k = len(kw["images"])
            kw["validate"]({"lines": [{"n": n} for n in range(1, k + 1)]})
            return {"lines": [{"n": n, "verdict": "no" if n == 1 else "yes", "shows": "a room",
                               "missing": "feet" if n == 1 else "", "fix": "plan" if n == 1 else "none",
                               "matters": "high" if n == 1 else "none"}
                              for n in range(1, k + 1)]}
    monkeypatch.setattr("reelgen.llm.LLM", FakeLLM)
    return jd, calls


def test_line_times(job):
    jd, _ = job
    rows = lc.line_times(jd)
    assert rows[0]["t"] == 0.5 and rows[0]["beat"] == "hook" and rows[0]["key"] and rows[0]["shot"] == "a"
    assert rows[1]["key"] is False and rows[2]["shot"] == "b" and rows[3]["shot"] == "b"
    (jd / "plan.json").unlink()
    rows = lc.line_times(jd)
    assert rows[0]["beat"] == "" and rows[0]["key"] is False and rows[0]["shot"] is None


def test_batching_and_result(job):
    jd, calls = job
    res = lc.check(jd, {"model_default": "m", "line_check_batch": 2}, step=lambda m: None)
    assert len(calls) == 2
    hooks = sorted(c[0]["hook"] for c in calls)
    assert sum("HOOK CARD" in h for h in hooks) == 1
    assert next(c for c in calls if "HOOK CARD" in c[0]["hook"])[0]["lines"].startswith("Image 1: [hook]")
    assert res["summary"] == {"yes": 2, "partly": 0, "no": 2, "key_no": 1, "to_fix": 1}
    assert json.loads((jd / "line_check.json").read_text())["video"] == "j1.mp4"
    assert res["lines"][0]["still"] == "line_check/frame-00.png"
    assert lc.load(jd)["summary"]["no"] == 2


def test_failing_and_notes(job):
    jd, _ = job
    res = lc.check(jd, {"model_default": "m", "line_check_batch": 2}, step=lambda m: None)
    assert len(lc.failing(res)) == 1
    assert len(lc.failing(res, key_only=False)) == 2
    notes = lc.notes_by_shot(lc.failing(res, key_only=False))
    assert set(notes) == {"a", "b"}
    assert 'Line "line 0" (hook): the frame shows a room, but the line names feet. Show it.' == notes["a"]
    two = lc.notes_by_shot([{"shot": "x", "text": "t", "beat": "", "shows": "s", "missing": "m"}] * 2)
    assert two["x"].count("Show it.") == 2


def test_validate_rejects_wrong_count():
    v = lc._validator(2)
    v({"lines": [{"n": 1}, {"n": 2}]})
    with pytest.raises(ValueError):
        v({"lines": [{"n": 1}]})


def test_missing_video_raises(job):
    jd, _ = job
    (jd / "j1.mp4").unlink()
    with pytest.raises(StageError):
        lc.check(jd, {"model_default": "m"})


def test_failing_counts_partly_only_when_it_matters():
    rows = [{"verdict": "partly", "matters": "high", "key": True}, {"verdict": "partly", "matters": "low", "key": True},
            {"verdict": "no", "matters": "high", "key": False}, {"verdict": "yes", "matters": "none", "key": True}]
    assert lc.failing({"lines": rows}) == [rows[0]]
    assert lc.failing({"lines": rows}, key_only=False) == [rows[0], rows[2]]
