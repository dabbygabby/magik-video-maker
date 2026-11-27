"""scripts/reel_timing.py on made-up call logs."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

spec = importlib.util.spec_from_file_location("reel_timing", Path(__file__).resolve().parent.parent / "scripts" / "reel_timing.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)

T0 = 1_000_000.0


def write(folder: Path, i: int, name: str, start: float, seconds: float, **extra):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{i:03d}_{name}.json"
    f.write_text(json.dumps(dict(name=name, seconds=seconds, **extra)))
    os.utime(f, (T0 + start + seconds, T0 + start + seconds))


def make(tmp_path):
    p1 = tmp_path / "work/x-p1/llm"
    write(tmp_path / "work/x/room/llm", 1, "room_direct", 0, 100, usage={"output_tokens": 500}, list_cost_usd=0.5)
    # storyboard: two overlapping calls, one failed
    write(p1, 1, "s5_plan_script", 150, 40, error="boom")
    write(p1, 2, "s5_plan_script", 160, 50)
    # animation: burst 1 (two parallel calls), burst 2 much later
    write(p1, 3, "s6_shot", 300, 30)
    write(p1, 4, "s6_shot", 300, 20)
    write(p1, 5, "s6_shot", 500, 10)
    write(tmp_path / "work/x-design/llm", 1, "s4_set_angle", 110, 60)
    write(p1, 6, "mystery", 0, 5)
    (p1 / "bad.json").write_text("[1]")
    return tmp_path


def test_missing_folders_are_fine(tmp_path):
    assert rt.load_calls(tmp_path, "nothing") == []
    rep = rt.build_report([])
    assert rep["calls"] == 0 and "no model-call logs" in rt.render_text("n", rep)


def test_step_wall_and_parallelism(tmp_path):
    rows = {r["label"]: r for r in rt.per_step(rt.load_calls(make(tmp_path), "x"))}
    sb = rows["storyboard"]
    assert sb["wall"] == 60 and sb["peak"] == 2 and sb["calls"] == 2 and sb["call_seconds"] == 90
    assert rows["script"]["wall"] == 100 and rows["script"]["peak"] == 1


def test_bursts_split(tmp_path):
    labels = [r["label"] for r in rt.per_step(rt.load_calls(make(tmp_path), "x"))]
    assert "animation #1" in labels and "animation #2" in labels and "storyboard" in labels


def test_prompt_rows_and_other(tmp_path):
    rep = rt.build_report(rt.load_calls(make(tmp_path), "x"))
    p = {r["name"]: r for r in rep["prompts"]}
    assert p["s5_plan_script"]["failed"] == 1 and p["s5_plan_script"]["slowest"] == 50
    assert p["room_direct"]["out_tokens"] == 500 and p["room_direct"]["cost"] == 0.5
    assert rep["other_names"] == ["mystery"]


def test_idle_gaps():
    def c(step, s, e):
        return dict(step=step, label=step, first_start=s, last_end=e)
    gaps = rt.idle_gaps([c("a", 0, 10), c("b", 5, 20), c("c", 30, 40)])
    assert [(g["before"], g["seconds"]) for g in gaps] == [("c", 10)]


def test_side_by_side():
    rows = [dict(step="script", wall=100, slowest=100), dict(step="cast drawings", wall=50, slowest=20),
            dict(step="storyboard", wall=60, slowest=50), dict(step="animation", wall=40, slowest=30)]
    sb = rt.side_by_side(rows)
    assert sb["wall_total"] == 200 and sb["wall_chain"] == ["script", "storyboard", "animation"]
    assert sb["slowest_total"] == 180
    # two bursts of one step add up
    rows.append(dict(step="animation", wall=10, slowest=5))
    assert rt.side_by_side(rows)["wall_total"] == 210
