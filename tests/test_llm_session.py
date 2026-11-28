"""Session calls (claude -p): the process-wide limit on calls in flight, the stall watchdog, the child's command line
and environment, and what the call log records about the session's turns (27 Nov speed work)."""
from __future__ import annotations

import sys
import textwrap
import threading
import time

import pytest

from reelgen import llm as llm_mod
from reelgen.llm import LLM, LLMError, Stalled

OK = {"text": "{}", "served_by": "fake", "stop_reason": "end_turn", "usage": {}, "request_id": None}


@pytest.fixture()
def cc(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "backends", lambda cfg: ["claude_code"])
    monkeypatch.setattr(llm_mod, "LIMITER", llm_mod._Limiter())
    monkeypatch.setattr(llm_mod, "CC_CONFIG_POOL", tmp_path / "ccfg")
    monkeypatch.setattr(llm_mod, "CONFIG_POOL", llm_mod._ConfigPool())
    return tmp_path


# ---------------------------------------------------------------------------------------------- the limiter


def test_no_more_calls_in_flight_than_the_limit(cc, monkeypatch):
    llm = LLM({"model_default": "m", "llm_max_concurrent": 3}, cc)
    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    def fake(self, *a, **k):
        with lock:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return OK
    monkeypatch.setattr(LLM, "_call_cc", fake)
    recs = [{} for _ in range(12)]
    threads = [threading.Thread(target=llm._call, args=("m", None, None, 100, "", [], r)) for r in recs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["peak"] == 3
    assert all(r["backend"] == "claude_code" and r["priority"] == "background" for r in recs)
    assert max(r["queue_s"] for r in recs) > 0.05          # the waiting is logged per call


def test_critical_calls_take_a_free_slot_first():
    lim = llm_mod._Limiter()
    lim.acquire(1, "background")                             # the only slot is busy
    order: list[str] = []

    def go(name, prio):
        lim.acquire(1, prio)
        order.append(name)
        time.sleep(0.01)
        lim.release()
    bg = threading.Thread(target=go, args=("bg", "background"))
    bg.start()
    time.sleep(0.05)                                         # the background call has been waiting longer
    crit = threading.Thread(target=go, args=("crit", "critical"))
    crit.start()
    time.sleep(0.05)
    lim.release()
    bg.join()
    crit.join()
    assert order == ["crit", "bg"]


def test_zero_means_no_limit_and_the_priority_comes_from_ask_or_config(cc, monkeypatch):
    llm = LLM({"model_default": "m", "llm_max_concurrent": 0, "llm_priority": "critical"}, cc)
    monkeypatch.setattr(LLM, "_call_cc", lambda self, *a, **k: OK)
    rec: dict = {}
    llm._call("m", None, None, 100, "", [], rec)
    assert rec["priority"] == "critical"
    with pytest.raises(LLMError, match="unknown call priority"):
        llm._call("m", None, None, 100, "", [], {"priority": "urgent"})


def test_a_slot_is_given_back_when_a_call_fails(cc, monkeypatch):
    llm = LLM({"model_default": "m", "llm_max_concurrent": 1}, cc)

    def boom(self, *a, **k):
        raise LLMError("the Claude Code session returned an error: invalid schema")
    monkeypatch.setattr(LLM, "_call_cc", boom)
    for _ in range(3):                                       # would hang on the second call if the slot leaked
        with pytest.raises(LLMError):
            llm._call("m", None, None, 100, "", [], {})
    assert llm_mod.LIMITER.active == 0


# ------------------------------------------------------------------------------------- stalls and the watchdog


def test_a_stalled_call_is_retried_once(cc, monkeypatch):
    llm = LLM({"model_default": "m"}, cc)
    outcomes = [Stalled("stalled (no output for 300 s)"), OK]

    def fake(self, *a, **k):
        o = outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o
    monkeypatch.setattr(LLM, "_call_cc", fake)
    rec: dict = {}
    assert llm._call("m", None, None, 100, "", [], rec) == OK
    assert rec["stall_retries"] == 1


def test_a_second_stall_fails(cc, monkeypatch):
    llm = LLM({"model_default": "m"}, cc)
    calls = {"n": 0}

    def fake(self, *a, **k):
        calls["n"] += 1
        raise Stalled("stalled (no output for 300 s)")
    monkeypatch.setattr(LLM, "_call_cc", fake)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    with pytest.raises(Stalled):
        llm._call("m", None, None, 100, "", [], {})
    assert calls["n"] == 2


def _fake_cli(tmp_path, body: str) -> list[str]:
    script = tmp_path / "fake_cli.py"
    script.write_text("import json, sys, time\nsys.stdin.read()\n" + textwrap.dedent(body))
    return [sys.executable, str(script)]


def test_watchdog_kills_a_silent_session(tmp_path):
    args = _fake_cli(tmp_path, """
        print(json.dumps({"type": "system", "subtype": "init"}), flush=True)
        time.sleep(30)
    """)
    t0 = time.monotonic()
    events, _, _, killed = llm_mod._run_cli(args, "x\n", str(tmp_path), {}, idle=1.5, ceiling=60)
    assert killed and "no output" in killed and time.monotonic() - t0 < 10
    assert events == [{"type": "system", "subtype": "init"}]


def test_retry_notices_are_not_progress(tmp_path):
    args = _fake_cli(tmp_path, """
        for _ in range(30):
            print(json.dumps({"type": "system", "subtype": "api_retry"}), flush=True)
            time.sleep(0.3)
    """)
    _, _, _, killed = llm_mod._run_cli(args, "x\n", str(tmp_path), {}, idle=1.5, ceiling=60)
    assert killed and "no output" in killed


def test_ceiling_stops_a_session_that_keeps_talking(tmp_path):
    args = _fake_cli(tmp_path, """
        for _ in range(200):
            print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta"}}), flush=True)
            time.sleep(0.05)
    """)
    _, _, _, killed = llm_mod._run_cli(args, "x\n", str(tmp_path), {}, idle=5, ceiling=1.5)
    assert killed and "still running" in killed


def test_the_session_is_ended_once_its_answer_is_in(tmp_path):
    args = _fake_cli(tmp_path, """
        print(json.dumps({"type": "stream_event", "event": {"type": "message_start"}}), flush=True)
        print(json.dumps({"type": "stream_event", "event": {"type": "message_delta", "usage": {"output_tokens": 7}}}),
              flush=True)
        print(json.dumps({"type": "result", "subtype": "success", "result": "hi"}), flush=True)
        time.sleep(30)                       # the real CLI spends 1-2 s shutting down here
    """)
    t0 = time.monotonic()
    events, _, _, killed = llm_mod._run_cli(args, "x\n", str(tmp_path), {}, idle=20, ceiling=60)
    assert killed is None and time.monotonic() - t0 < 5
    assert [e["type"] for e in events] == ["_turn_start", "_turn_end", "result"]


def test_ceiling_scales_with_max_tokens_and_web_calls_get_the_overall_timeout():
    cfg = {"claude_cli_timeout": 1800, "llm_ceiling_base": 180, "llm_ceiling_rate": 40, "llm_idle_timeout": 300}
    assert llm_mod.cc_limits(cfg, 16000, False) == (300, 580)
    assert llm_mod.cc_limits(cfg, 64000, False) == (300, 1780)
    assert llm_mod.cc_limits(cfg, 200000, False) == (300, 1800)
    assert llm_mod.cc_limits(cfg, 8000, True) == (300, 1800)


# ---------------------------------------------------------------------------------- command line and environment


def test_the_child_never_carries_an_api_key_and_skips_the_title_call():
    env = llm_mod.cc_env({"ANTHROPIC_API_KEY": "k", "ANTHROPIC_BASE_URL": "u", "PATH": "/bin", "HOME": "/h"})
    assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_BASE_URL" not in env
    assert env["CLAUDE_CODE_DISABLE_TERMINAL_TITLE"] == "1" and env["PATH"] == "/bin"


def test_command_line():
    args = llm_mod.cc_args("/bin/claude", "m", "high", {"type": "object"}, None, False)
    assert "--strict-mcp-config" in args and "--include-partial-messages" in args and "--bare" not in args
    assert args[args.index("--effort") + 1] == "high" and "--json-schema" in args
    sysprompt = args[args.index("--system-prompt") + 1]
    assert sysprompt.startswith(llm_mod.CC_SYSTEM) and llm_mod.CC_SCHEMA_NOTE in sysprompt
    plain = llm_mod.cc_args("/bin/claude", "m", None, None, "Own system.", False)
    assert plain[plain.index("--system-prompt") + 1] == "Own system." and "--json-schema" not in plain


# ------------------------------------------------------------------------------------------------- the log


def _double_answer_events() -> list[dict]:
    """What the CLI printed (27 Nov) when the first StructuredOutput failed its schema check: three requests."""
    turn = lambda n: [{"type": "_turn_start"}, {"type": "_turn_end", "usage": {"output_tokens": n}}]   # noqa: E731
    return [
        {"type": "system", "subtype": "init"}, *turn(89)[:1],
        {"type": "assistant", "message": {"id": "a", "content": [{"type": "tool_use", "name": "StructuredOutput"}]}},
        turn(89)[1],
        {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content":
                                                  "Output does not match required schema: /emphasis/0/id: must be string"}]}},
        *turn(180)[:1],
        {"type": "assistant", "message": {"id": "b", "content": [{"type": "thinking"}, {"type": "text", "text": "ok"}]}},
        turn(180)[1], *turn(314)[:1],
        {"type": "assistant", "message": {"id": "c", "content": [{"type": "tool_use", "name": "StructuredOutput"}]}},
        turn(314)[1],
        {"type": "result", "subtype": "success", "num_turns": 4, "duration_ms": 8083, "duration_api_ms": 7150,
         "modelUsage": {"claude-haiku-5-5": {"outputTokens": 9}, "claude-sonnet-5-5": {"outputTokens": 583}}},
    ]


def test_the_log_shows_a_second_answer():
    st = llm_mod.cc_stats(_double_answer_events(), "claude-sonnet-5-5")
    assert st["requests"] == 3 and st["request_out_tokens"] == [89, 180, 314] and st["num_turns"] == 4
    assert st["tool_errors"] == ["Output does not match required schema: /emphasis/0/id: must be string"]
    assert [t["blocks"] for t in st["turns"]] == [["tool_use:StructuredOutput"], ["thinking", "text:2"],
                                                  ["tool_use:StructuredOutput"]]
    assert st["served_by"] == "claude-sonnet-5-5"           # not the first key of modelUsage (a side call)


def test_ask_logs_the_session_stats(cc, monkeypatch):
    import json
    llm = LLM({"model_default": "m"}, cc)
    events = _double_answer_events()
    events[-1].update(structured_output={"a": 1}, is_error=False)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: "tok")
    monkeypatch.setattr(llm_mod, "_run_cli", lambda *a, **k: (events, "", 0, None))
    monkeypatch.setattr(llm_mod, "ROOT", cc)
    (cc / "prompts").mkdir()
    (cc / "prompts" / "t.md").write_text("hello")
    assert llm.ask("t", {}, schema={"type": "object"}, priority="critical") == {"a": 1}
    log = json.loads(next(cc.glob("*_t.json")).read_text())
    assert log["cc"]["requests"] == 3 and log["cc"]["tool_errors"] and log["priority"] == "critical"
    assert "queue_s" in log and log["served_by"] == "claude-sonnet-5-5"
