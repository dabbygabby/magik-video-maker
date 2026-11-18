import io
import json
import os
import shutil
import time
import types

import pytest
from rich.console import Console
from typer.testing import CliRunner

from reelgen import cli
from reelgen.cli import app, preflight, _summary_panel
from reelgen.costs import run_cost
from reelgen.job import WORK, Job, StageError
from reelgen.pipeline import StageFailure, plan_run, run_pipeline

NAMES = ["select", "audio", "words", "bible", "plan", "compose", "qa", "render"]


@pytest.fixture
def job():
    d = WORK / "pytest-cli"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    yield Job(id="pytest-cli")
    shutil.rmtree(d, ignore_errors=True)


def mods(raise_in=None):
    out = {}
    for n in NAMES:
        def run(job, cfg, n=n):
            if n == raise_in:
                raise ValueError("boom")
            job.path(f"{n}.json").write_text("{}")
        out[n] = types.SimpleNamespace(NAME=n, OUTPUTS=[f"{n}.json"], run=run)
    return out


def touch(job, *names):
    for n in names:
        job.path(f"{n}.json").write_text("{}")


def test_plan_run_fresh_and_from_stage(job):
    m = mods()
    assert plan_run(job, None, m) == NAMES
    touch(job, *NAMES)
    assert plan_run(job, None, m) == []
    assert plan_run(job, "plan", m) == ["plan", "compose", "qa", "render"]


def test_plan_run_missing_middle_output(job):
    m = mods()
    touch(job, *NAMES)
    job.path("bible.json").unlink()
    assert plan_run(job, None, m) == ["bible", "plan", "compose", "qa", "render"]


@pytest.fixture
def env(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    tr = tmp_path / "t.srt"
    video.write_text("x")
    tr.write_text("x")
    launcher = tmp_path / "launcher.mjs"
    launcher.write_text("x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(cli.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(cli.render_mod, "LAUNCHER", launcher)
    return Job(id="x", video=str(video), transcript=str(tr), start=0.0)


CFG = {"words_engine": "elevenlabs"}


def test_preflight_all_present(env):
    assert preflight(env, CFG, NAMES) == []


def test_preflight_reports_each_with_fix(env, monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(cli.shutil, "which", lambda t: None)
    monkeypatch.setattr(cli.render_mod, "LAUNCHER", tmp_path / "missing.mjs")
    env.video = str(tmp_path / "nope.mp4")
    env.transcript = str(tmp_path / "nope.srt")
    p = "\n".join(preflight(env, CFG, NAMES))
    for needle in ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "ffmpeg not found", "ffprobe not found",
                   "video not found", "transcript not found", "launcher missing", "brew install", "npx skills add"):
        assert needle in p


def test_preflight_bible_checks(env, tmp_path):
    env.bible = str(tmp_path / "nobible.json")
    assert any("--bible file not found" in x for x in preflight(env, CFG, ["bible"]))
    b = tmp_path / "bible.json"
    b.write_text(json.dumps({"characters": [{"id": "ravi"}]}))
    env.bible = str(b)
    assert any("ravi" in x for x in preflight(env, CFG, ["bible"]))
    (tmp_path / "characters").mkdir()
    (tmp_path / "characters" / "ravi.svg").write_text("<svg/>")
    assert preflight(env, CFG, ["bible"]) == []


def test_preflight_cached_needs_nothing(env, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(cli.shutil, "which", lambda t: None)
    assert preflight(env, CFG, []) == []
    # audio-only needs ffmpeg but no keys
    assert [x for x in preflight(env, CFG, ["audio"]) if "KEY" in x] == []


def test_stage_error_wrapping(job):
    with pytest.raises(StageFailure) as ei:
        run_pipeline(job, {}, modules=mods(raise_in="bible"))
    msg = str(ei.value)
    assert "stage bible failed: ValueError: boom" in msg
    assert f"reelgen make --job {job.id} --from-stage bible" in msg
    log = job.path("error.log").read_text()
    assert "stage bible" in log and "Traceback" in log and "boom" in log


def test_stage_error_keeps_message(job):
    m = mods()
    def run(job, cfg):
        raise StageError("my own message")
    m["select"].run = run
    with pytest.raises(StageFailure, match="stage select failed: my own message"):
        run_pipeline(job, {}, modules=m)


def test_interrupt(job):
    from reelgen.pipeline import StageInterrupted
    m = mods()
    def run(job, cfg):
        raise KeyboardInterrupt
    m["audio"].run = run
    with pytest.raises(StageInterrupted) as ei:
        run_pipeline(job, {}, modules=m)
    assert ei.value.stage == "audio"


def write_log(job, n, model, served, i, o, c=0, mtime=None):
    job.llm_dir.mkdir(parents=True, exist_ok=True)
    p = job.llm_dir / f"{n:03d}_x.json"
    p.write_text(json.dumps({"model": model, "served_by": served,
                             "usage": {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": c}}))
    if mtime:
        os.utime(p, (mtime, mtime))


def test_run_cost(job):
    now = time.time()
    write_log(job, 1, "claude-opus-5-5", "claude-opus-5-5", 1_000_000, 100_000, 500_000)
    write_log(job, 2, "claude-opus-5-5", None, 1_000_000, 0)
    write_log(job, 3, "claude-sonnet-5-5", "claude-sonnet-5-5", 1_000_000, 1_000_000)
    write_log(job, 4, "claude-sonnet-5-5", "mystery-model", 10, 10)
    write_log(job, 5, "claude-sonnet-5-5", "claude-sonnet-5-5", 9_999_999, 0, mtime=now - 10_000)  # old
    job.path("words_raw.json").write_text(json.dumps({"settings": {"engine": "elevenlabs"}, "duration": 30.0}))
    c = run_cost(job, now - 100)
    opus = c["models"]["claude-opus-5-5"]
    assert opus["calls"] == 2 and opus["input"] == 2_000_000
    assert opus["cost"] == pytest.approx(4 * 2 + 20 * 0.1 + 0.2 * 0.5)
    assert c["models"]["claude-sonnet-5-5"]["cost"] == pytest.approx(12.0)
    assert c["models"]["claude-sonnet-5-5"]["calls"] == 1
    assert c["models"]["mystery-model"]["cost"] is None and c["unknown"]
    assert c["total"] == pytest.approx(opus["cost"] + 12.0)
    assert c["elevenlabs"] == {"calls": 1, "seconds": 30.0}
    assert run_cost(job, time.time() + 100)["models"] == {}


def render_panel(panel):
    buf = io.StringIO()
    Console(file=buf, width=100, force_terminal=False).print(panel)
    return buf.getvalue()


def test_summary(job):
    job.write_json("select.json", {"mode": "auto", "start": 252.3, "end": 282.1, "hook": "Papa hans diye"})
    job.write_json("bible.json", {"characters": [{"id": "papa", "name": "Papa"}, {"id": "m", "name": "Maa"}]})
    job.write_json("plan.json", {"shots": [{"framing": "wide"}, {"framing": "close_up"}]})
    results = [("select", "skipped", 0.0), ("plan", "ran", 12.3)]
    out = render_panel(_summary_panel(job, results, 20.0, time.time() - 5))
    for n in ("Summary", "04:12–04:42", "auto", "Papa hans diye", "Papa, Maa", "2 (close_up, wide)",
              "plan 12s", "select cached", "wall time", "API cost"):
        assert n in out
    assert "QA" not in out
    job.write_json("qa/qa.json", {"pass": False, "rounds": [{}, {}], "remaining": [{"shot": "s1"}]})
    out = render_panel(_summary_panel(job, results, 20.0, time.time() - 5))
    assert "2 round(s), not clean, 1 major(s) remaining" in out


def test_make_help():
    r = CliRunner().invoke(app, ["make", "--help"])
    assert r.exit_code == 0
    assert "--verbose" in r.output and "--show-words" in r.output


def _auto_job(tmp_path, stem, duration):
    v, t = tmp_path / f"{stem}.mp4", tmp_path / f"{stem}.srt"
    v.write_bytes(b"x")
    t.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    j, _ = cli._prepare_job(v, t, None, duration, True, None, None, None, Console(file=io.StringIO()))
    return j


def test_auto_duration_sets_job_and_id(tmp_path):
    j = _auto_job(tmp_path, "pyt-longvid", 180.0)
    assert j.duration == 180.0 and j.auto and j.id == "pyt-longvid-auto180s"


def test_auto_default_unchanged(tmp_path):
    j = _auto_job(tmp_path, "pyt-longvid", None)
    assert j.duration == 30.0 and j.id == "pyt-longvid-auto"


# ---- --model override (orchestrator) ------------------------------------------------------------
def test_model_override_sets_every_model_key():
    from reelgen.cli import apply_model_override, resolve_model, MODEL_KEYS
    assert resolve_model("haiku") == "claude-haiku-5-5" and resolve_model("Opus") == "claude-opus-5-5"
    assert resolve_model("claude-sonnet-5-5") == "claude-sonnet-5-5"
    cfg = {"model_default": "a", "model_compose": "b", "fps": 30}
    out = apply_model_override(cfg, "claude-haiku-5-5")
    assert all(out[k] == "claude-haiku-5-5" for k in MODEL_KEYS) and out["fps"] == 30
    assert cfg["model_compose"] == "b"  # input not mutated
