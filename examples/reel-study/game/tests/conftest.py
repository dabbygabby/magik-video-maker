"""Safety net for every test: no real Claude call, and nothing touches the real playbook, research folder or runs."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import anatomy  # noqa: E402
import playbook  # noqa: E402
import research  # noqa: E402
import runner  # noqa: E402


def _no_real_call(*a, **k):
    raise RuntimeError("a test tried to make a real Claude call")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(anatomy, "CALL", _no_real_call)
    monkeypatch.setattr(research, "CALL", _no_real_call)
    monkeypatch.setattr(anatomy, "TASKS", tmp_path / "_tasks")
    monkeypatch.setattr(anatomy, "RUNS", tmp_path / "_runs")
    monkeypatch.setattr(research, "FOLDER", tmp_path / "_tasks")
    monkeypatch.setattr(playbook, "PLAYBOOK", tmp_path / "_playbook.json")
    monkeypatch.setattr(runner, "MEDIA", lambda reel, runs, log=print: {})
    monkeypatch.setattr(runner, "CAPTIONS", lambda reel, runs, log=print: {})
    import captions
    monkeypatch.setattr(captions, "CALL", _no_real_call)
    monkeypatch.setattr(runner, "RESEARCH", lambda log, runs, rulebook: None)
    monkeypatch.setattr(runner, "ADVICE", lambda reel, runs, rulebook, log: {"teaches": False, "items": []})
    import advice
    monkeypatch.setattr(advice, "CALL", _no_real_call)
    monkeypatch.setattr(advice, "JEV", _no_real_call)
