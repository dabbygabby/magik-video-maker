"""Task records stay valid JSON when a worker reports progress from several threads at once."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from reelgen.studio import tasks


def test_parallel_step_updates_keep_the_record_valid(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks.subprocess, "Popen", lambda *a, **k: type("P", (), {"pid": 1})())
    t = tasks.create("trace_look", "Tracing", {"look_id": "x"}, lib=tmp_path)
    path = tasks.task_dir(t.id, tmp_path) / "task.json"

    def report(i: int) -> None:
        for k in range(40):
            tasks.update(t.id, tmp_path, step=f"Cutting part {i}-{k} " + "x" * (i * 7))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(report, range(8)))
    raw = json.loads(path.read_text())            # used to fail with "Extra data" after interleaved writes
    assert raw["status"] == "queued" and raw["step"].startswith("Cutting part") and raw["params"] == {"look_id": "x"}
    assert not list(path.parent.glob("*.tmp")), "no temp files left behind"
