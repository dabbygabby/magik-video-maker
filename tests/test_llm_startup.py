"""Session start-up and the prompt cache (27 Nov): watchers poll instead of FSEvents, each session gets its own
config folder from a pool, and a CacheGate lets one call of a fan-out write the shared prefix before the rest."""
from __future__ import annotations

import fcntl
import sys
import textwrap
import threading
import time
from types import SimpleNamespace

import pytest

from reelgen import llm as llm_mod
from reelgen.llm import LLM, LLMError

OK = {"text": "{}", "served_by": "fake", "stop_reason": "end_turn", "usage": {}, "request_id": None}


@pytest.fixture()
def cc(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "backends", lambda cfg: ["claude_code"])
    monkeypatch.setattr(llm_mod, "LIMITER", llm_mod._Limiter())
    monkeypatch.setattr(llm_mod, "CC_CONFIG_POOL", tmp_path / "ccfg")
    monkeypatch.setattr(llm_mod, "CONFIG_POOL", llm_mod._ConfigPool())
    return tmp_path


def test_watchers_poll():
    assert llm_mod.cc_env({})["CHOKIDAR_USEPOLLING"] == "1"


# ------------------------------------------------------------------------------------------- config folders


def test_config_pool_gives_each_session_its_own_folder_and_reuses_them(tmp_path):
    pool = llm_mod._ConfigPool()
    a, b = pool.take(tmp_path), pool.take(tmp_path)
    assert a != b and a.is_dir() and b.is_dir()
    pool.give(a)
    assert pool.take(tmp_path) == a                          # reused, so the pool stays small


def test_config_pool_skips_a_slot_another_process_holds(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    with open(tmp_path / "slot-0.lock", "a") as other:      # what another worker process holds
        fcntl.flock(other, fcntl.LOCK_EX)
        assert llm_mod._ConfigPool().take(tmp_path).name == "slot-1"


def _seen_env(cc, monkeypatch, cfg, token):
    seen = {}

    def fake_run(args, stdin, cwd, env, **kw):
        seen["env"] = env
        return [{"type": "result", "subtype": "success", "result": "hi"}], "", 0, None
    monkeypatch.setattr(llm_mod, "_run_cli", fake_run)
    monkeypatch.setattr(llm_mod.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: token)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    LLM({"model_default": "m", **cfg}, cc)._call_cc("m", None, None, 100, None, [{"type": "text", "text": "x"}])
    return seen["env"]


def test_a_token_session_runs_in_a_pool_folder(cc, monkeypatch):
    env = _seen_env(cc, monkeypatch, {}, "tok")
    assert env["CLAUDE_CONFIG_DIR"].startswith(str(cc / "ccfg")) and env["CLAUDE_CODE_OAUTH_TOKEN"] == "tok"
    assert llm_mod.CONFIG_POOL._held == {}                   # given back after the call


def test_the_cli_login_and_inherit_keep_the_users_config(cc, monkeypatch):
    assert "CLAUDE_CONFIG_DIR" not in _seen_env(cc, monkeypatch, {}, None)          # the login lives in ~/.claude
    assert "CLAUDE_CONFIG_DIR" not in _seen_env(cc, monkeypatch, {"claude_config_dir": "inherit"}, "tok")


# ---------------------------------------------------------------------------------------------- cache gate


def test_followers_wait_until_the_leader_starts_answering(cc, monkeypatch):
    llm = LLM({"model_default": "m"}, cc)
    gate = llm_mod.CacheGate(timeout=10)
    order: list[str] = []
    lock = threading.Lock()

    def fake(self, *a, on_start=None, **k):
        if on_start:                                         # the leader: answers slowly, starts after 0.2 s
            time.sleep(0.2)
            with lock:
                order.append("lead started")
            on_start()
            time.sleep(0.2)
        else:
            with lock:
                order.append("follower")
        return OK
    monkeypatch.setattr(LLM, "_call_cc", fake)
    recs = [{} for _ in range(4)]
    lead = threading.Thread(target=llm._call, args=("m", None, None, 100, "", [], recs[0], gate))
    lead.start()
    time.sleep(0.05)
    rest = [threading.Thread(target=llm._call, args=("m", None, None, 100, "", [], r, gate)) for r in recs[1:]]
    for t in rest:
        t.start()
    for t in [lead, *rest]:
        t.join()
    assert order[0] == "lead started" and order.count("follower") == 3
    assert recs[0]["cache_lead"] and all(r["cache_wait_s"] > 0.1 for r in recs[1:])


def test_a_failed_leader_releases_the_others(cc, monkeypatch):
    llm = LLM({"model_default": "m"}, cc)
    gate = llm_mod.CacheGate(timeout=30)

    def boom(self, *a, **k):
        raise LLMError("the Claude Code session returned an error: invalid schema")
    monkeypatch.setattr(LLM, "_call_cc", boom)
    with pytest.raises(LLMError):
        llm._call("m", None, None, 100, "", [], {}, gate)
    monkeypatch.setattr(LLM, "_call_cc", lambda self, *a, **k: OK)
    t0 = time.monotonic()
    assert llm._call("m", None, None, 100, "", [], {}, gate) == OK and time.monotonic() - t0 < 1


def test_run_cli_reports_when_the_model_starts(tmp_path):
    script = tmp_path / "fake_cli.py"
    script.write_text("import json, sys, time\nsys.stdin.read()\n" + textwrap.dedent("""
        time.sleep(0.3)
        print(json.dumps({"type": "stream_event", "event": {"type": "message_start"}}), flush=True)
        print(json.dumps({"type": "stream_event", "event": {"type": "message_start"}}), flush=True)
        print(json.dumps({"type": "result", "subtype": "success", "result": "hi"}), flush=True)
    """))
    calls = []
    llm_mod._run_cli([sys.executable, str(script)], "x\n", str(tmp_path), {}, idle=20, ceiling=60,
                     on_start=lambda: calls.append(time.monotonic()))
    assert len(calls) == 1                                   # once, on the first request


def test_api_marks_a_long_system_prompt_for_the_cache(cc):
    seen = {}

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="hi")], stop_reason="end_turn",
                                   usage=None, model="m")

    def stream(**kw):
        seen.update(kw)
        return Stream()
    llm = object.__new__(LLM)
    llm.cfg = {}
    llm.client = SimpleNamespace(messages=SimpleNamespace(stream=stream))
    started = []
    llm._call_api_raw("m", None, None, 100, "s" * 5000, [{"type": "text", "text": "x"}], on_start=lambda: started.append(1))
    assert seen["system"][0]["cache_control"] == {"type": "ephemeral"} and started == [1]
    llm._call_api_raw("m", None, None, 100, "short", [{"type": "text", "text": "x"}])
    assert seen["system"] == "short"
