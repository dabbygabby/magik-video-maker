"""A dropped connection or a busy server is waited out and retried on the same backend; a real error fails at once
(26 Nov: three drawings of one Sets and props run died together on "Connection dropped (ECONNRESET)")."""
from __future__ import annotations

import pytest

from reelgen import llm as llm_mod
from reelgen.llm import LLM, LLMError

DROPPED = "the Claude Code session returned an error: API Error: Connection dropped (ECONNRESET). A VPN, firewall..."
OK = {"text": "{}", "served_by": "fake", "stop_reason": "end_turn", "usage": {}, "request_id": None}


@pytest.fixture()
def cc(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "backends", lambda cfg: ["claude_code"])
    slept: list[float] = []
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: slept.append(s))
    llm = LLM({"model_default": "m"}, tmp_path)
    return llm, slept


def _script(monkeypatch, outcomes):
    """_call_cc raises or returns each outcome in turn."""
    calls = {"n": 0}

    def fake(self, *a, **k):
        o = outcomes[calls["n"]]
        calls["n"] += 1
        if isinstance(o, Exception):
            raise o
        return o
    monkeypatch.setattr(LLM, "_call_cc", fake)
    return calls


def test_a_dropped_connection_is_retried_until_it_works(cc, monkeypatch):
    llm, slept = cc
    calls = _script(monkeypatch, [LLMError(DROPPED), LLMError(DROPPED), OK])
    rec: dict = {}
    assert llm._call("m", None, None, 100, "", [], rec) == OK
    assert calls["n"] == 3 and slept == [10, 30] and rec["net_retries"] == 2 and rec["backend"] == "claude_code"


def test_it_gives_up_after_the_last_wait(cc, monkeypatch):
    llm, slept = cc
    _script(monkeypatch, [LLMError(DROPPED)] * 4)
    with pytest.raises(LLMError, match="ECONNRESET"):
        llm._call("m", None, None, 100, "", [], {})
    assert slept == [10, 30, 60]


def test_a_real_error_fails_at_once(cc, monkeypatch):
    llm, slept = cc
    calls = _script(monkeypatch, [LLMError("the Claude Code session returned an error: invalid schema"), OK])
    with pytest.raises(LLMError, match="invalid schema"):
        llm._call("m", None, None, 100, "", [], {})
    assert calls["n"] == 1 and slept == []


@pytest.mark.parametrize("msg, yes", [
    (DROPPED, True), ("Overloaded", True), ("HTTP 529 overloaded_error", True), ("502 Bad Gateway", True),
    ("socket hang up", True), ("the Claude Code session timed out", False), ("invalid_request_error: bad key", False),
    ("model output failed validation", False),
])
def test_which_errors_count_as_passing_trouble(msg, yes):
    assert llm_mod.transient(msg) is yes
