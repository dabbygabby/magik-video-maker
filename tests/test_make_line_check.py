"""The make graph's line check (make_nodes.check_lines, docs/kallaway-methods.md phase 3): skipped while its rule is
not in force; a key line whose drawing misses what it names gets its shot redrawn once, then the video is rendered
and checked again; a wrong plan is only reported."""
from pathlib import Path
from types import SimpleNamespace

from reelgen import line_check
from reelgen.studio import make_nodes, story_animation, story_variants


class FakeCtx:
    def __init__(self, tmp: Path):
        self.story_id, self.cfg, self.steps = "s", {"line_check_fix_rounds": 1}, []
        self.dir = tmp / "s-p1"
        self.dir.mkdir()
        (self.dir / "s-p1.mp4").write_bytes(b"x")

    def parts(self):
        return [1]

    def job(self, n):
        return SimpleNamespace(dir=self.dir, id="s-p1")

    def step(self, text):
        self.steps.append(text)


def _row(verdict, fix, key=True, shot="s3", matters="high"):
    return {"text": "uske pair ulte the", "verdict": verdict, "fix": fix, "key": key, "shot": shot, "matters": matters,
            "shows": "a wide of the road", "missing": "the backward feet", "beat": "turn"}


def _patch(monkeypatch, tmp, rows_per_check, rule_on=True):
    calls = {"check": 0, "redo": [], "render": 0}
    monkeypatch.setattr("reelgen.scriptgen.strengths_of",
                        lambda cfg: {"craft.picture-show-the-line": "should"} if rule_on else {})

    def check(job_dir, cfg, video=None, step=print):
        rows = rows_per_check[min(calls["check"], len(rows_per_check) - 1)]
        calls["check"] += 1
        return {"lines": rows, "summary": {}}
    monkeypatch.setattr(line_check, "check", check)
    monkeypatch.setattr(story_animation, "_reanimate_shot",
                        lambda sid, n, shot, cfg, note, step: calls["redo"].append((shot, note)))

    def render_video(sid, n, index, cfg, step):
        calls["render"] += 1
        return tmp / "s-p1" / "s-p1.mp4"
    monkeypatch.setattr(story_variants, "render_video", render_video)
    monkeypatch.setattr(make_nodes, "render_lock", lambda step=None: _Null())
    return calls


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_skipped_without_its_rule(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, [[_row("no", "drawing")]], rule_on=False)
    out = make_nodes.check_lines(FakeCtx(tmp_path))
    assert out["skipped"] and calls["check"] == 0


def test_a_drawing_miss_is_redrawn_once_and_checked_again(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, [[_row("no", "drawing")], [_row("yes", "none", matters="none")]])
    ctx = FakeCtx(tmp_path)
    out = make_nodes.check_lines(ctx)
    assert [s for s, _ in calls["redo"]] == ["s3"] and "backward feet" in calls["redo"][0][1]
    assert calls["render"] == 1 and calls["check"] == 2 and out["warnings"] == []
    assert (ctx.dir / "line_check.json").is_file()


def test_a_plan_miss_is_only_reported(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, [[_row("no", "plan")]])
    out = make_nodes.check_lines(FakeCtx(tmp_path))
    assert calls["redo"] == [] and calls["render"] == 0 and calls["check"] == 1
    assert len(out["warnings"]) == 1 and "backward feet" in out["warnings"][0]


def test_minor_misses_change_nothing(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, [[_row("partly", "drawing", matters="low"), _row("no", "drawing", key=False)]])
    out = make_nodes.check_lines(FakeCtx(tmp_path))
    assert calls["redo"] == [] and out["warnings"] == []
