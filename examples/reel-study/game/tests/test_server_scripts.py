import http.client
import json
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
import service  # noqa: E402

GOOD_ID = "script-20261121-101500"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    (tmp_path / "scripts").mkdir()
    for k, v in (("ROOT", tmp_path), ("SCRIPTS", tmp_path / "scripts")):
        monkeypatch.setattr(service, k, v)
    calls = {"new_script": [], "new_version": [], "spawn": [], "load": []}
    state = {"fail": None}

    def load_script(sid, scripts):
        calls["load"].append(sid)
        if sid != GOOD_ID:
            raise FileNotFoundError(sid)
        return {"request": {"id": sid}, "versions": [{"version": 1, "status": "writing"}]}

    def new_script(fields, scripts):
        calls["new_script"].append((fields, Path(scripts)))
        if state["fail"] == "value":
            raise ValueError("write at least 20 characters")
        return {"id": GOOD_ID, "version": 1}

    def new_version(sid, changes, scripts):
        calls["new_version"].append((sid, changes))
        if state["fail"] == "busy":
            raise RuntimeError("a version is still writing")
        return {"id": sid, "version": 2}

    fake = types.ModuleType("scriptwriter")
    fake.new_script = new_script
    fake.new_version = new_version
    fake.load_script = load_script
    fake.list_scripts = lambda scripts: [{"id": GOOD_ID, "versions": 1}]
    monkeypatch.setitem(sys.modules, "scriptwriter", fake)
    monkeypatch.setattr(service, "spawn_writer", lambda sid, n: calls["spawn"].append((sid, n)) or 4242)
    srv = server.make_server("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def jreq(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        c.request(method, path, body=data, headers={"Content-Type": "application/json"})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw) if raw else None

    yield {"calls": calls, "state": state, "jreq": jreq, "root": tmp_path}
    srv.shutdown()
    srv.server_close()


def test_new_script(world):
    body = {"material": "x" * 30, "language": "hinglish", "seconds": 40}
    st, out = world["jreq"]("POST", "/api/scripts", body)
    assert st == 200 and out["request"]["id"] == GOOD_ID
    assert world["calls"]["new_script"][0][0] == body
    assert world["calls"]["new_script"][0][1] == world["root"] / "scripts"
    assert world["calls"]["spawn"] == [(GOOD_ID, 1)]


def test_new_script_bad_input(world):
    world["state"]["fail"] = "value"
    st, out = world["jreq"]("POST", "/api/scripts", {"material": "short"})
    assert st == 400 and out["error"] == "write at least 20 characters"
    assert world["calls"]["spawn"] == []


def test_new_script_body_too_big(world):
    st, out = world["jreq"]("POST", "/api/scripts", {"material": "x" * (200 * 1024 + 10)})
    assert st == 400 and "error" in out
    assert world["calls"]["new_script"] == []


def test_new_version(world):
    st, out = world["jreq"]("POST", f"/api/scripts/{GOOD_ID}/versions", {"seconds": 30})
    assert st == 200 and out["request"]["id"] == GOOD_ID
    assert world["calls"]["new_version"] == [(GOOD_ID, {"seconds": 30})]
    assert world["calls"]["spawn"] == [(GOOD_ID, 2)]


def test_new_version_without_body_and_busy(world):
    st, _ = world["jreq"]("POST", f"/api/scripts/{GOOD_ID}/versions")
    assert st == 200 and world["calls"]["new_version"] == [(GOOD_ID, None)]
    world["state"]["fail"] = "busy"
    st, out = world["jreq"]("POST", f"/api/scripts/{GOOD_ID}/versions", {})
    assert st == 409 and out["error"] == "a version is still writing"
    assert world["calls"]["spawn"] == [(GOOD_ID, 2)]


def test_get_scripts(world):
    st, out = world["jreq"]("GET", "/api/scripts")
    assert st == 200 and out[0]["id"] == GOOD_ID
    st, out = world["jreq"]("GET", f"/api/scripts/{GOOD_ID}")
    assert st == 200 and out["versions"][0]["version"] == 1


def test_unknown_and_malformed_ids(world):
    st, out = world["jreq"]("GET", "/api/scripts/script-20200101-000000")
    assert st == 404 and out == {"error": "no such script"}
    st, out = world["jreq"]("GET", "/api/scripts/..%2Fetc")
    assert st == 404
    st, _ = world["jreq"]("GET", "/api/scripts/nope")
    assert st == 404
    st, _ = world["jreq"]("POST", "/api/scripts/nope/versions", {})
    assert st == 404
