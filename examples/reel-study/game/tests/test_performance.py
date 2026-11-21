import http.client
import json
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
import server  # noqa: E402
import service  # noqa: E402


def make_db(path: Path, rates: list, log: list, entries=("E01", "E02", "E03")) -> Path:
    con = sqlite3.connect(path)
    con.executescript(db.SCHEMA)
    for e in entries:
        con.execute("INSERT INTO entries(id, statement, rank, status) VALUES (?,?,?,?)", (e, f"belief {e}", "rule", "active"))
    for i, rate in enumerate(rates, 1):
        con.execute("INSERT INTO reels(id, creator, status, share_rate, views_per_day, lead) VALUES (?,?,?,?,?,?)",
                    (f"reel-{i:03d}", f"c{i}", "scored", rate, rate * 10, 1.0))
    for eid, reel, result in log:
        con.execute("INSERT INTO entry_log(entry_id, reel, round, result) VALUES (?,?,1,?)", (eid, reel, result))
    con.commit()
    con.close()
    return path


def six_reel_log():
    log = []
    for i in range(1, 7):
        r = f"reel-{i:03d}"
        high = i >= 4
        for _ in range(3):
            log.append(("E01", r, "win" if high else "loss"))
            log.append(("E02", r, "win"))
        log.append(("E01", r, "cannot_tell"))
        log.append(("E01", r, "not_counted"))
    log.append(("E03", "reel-006", "win"))
    return log


def test_split_and_verdicts(tmp_path):
    p = make_db(tmp_path / "g.db", [5, 10, 15, 20, 25, 30], six_reel_log())
    out = db.performance(db.connect(p), "share_rate")
    assert out["enough_reels"] and out["median"] == 17.5 and out["reels_scored"] == 6
    assert {r["id"]: r["side"] for r in out["reels"]}["reel-006"] == "better"
    by = {b["id"]: b for b in out["beliefs"]}
    e1 = by["E01"]
    assert e1["better"] == {"held": 9, "scored": 9, "reels": 3, "held_rate": 1.0}
    assert e1["worse"]["held_rate"] == 0.0 and e1["difference"] == 1.0 and e1["verdict"] == "goes with doing well"
    assert by["E02"]["difference"] == 0.0 and by["E02"]["verdict"] == "no difference"
    assert by["E03"]["verdict"] == "not enough data" and by["E03"]["worse"]["held_rate"] is None
    assert [b["id"] for b in out["beliefs"]] == ["E01", "E02", "E03"]
    assert out["lead_by_side"] == {"better": 1.0, "worse": 1.0}


def test_too_few_reels(tmp_path):
    p = make_db(tmp_path / "g.db", [5, 10, 15], six_reel_log())
    out = db.performance(db.connect(p))
    assert out["enough_reels"] is False and out["beliefs"] == [] and out["reels_with_metric"] == 3


def test_odd_count_leaves_middle_out(tmp_path):
    p = make_db(tmp_path / "g.db", [5, 10, 15, 20, 25], [])
    out = db.performance(db.connect(p))
    sides = {r["id"]: r["side"] for r in out["reels"]}
    assert "reel-003" not in sides and len(sides) == 4
    assert sides["reel-002"] == "worse" and sides["reel-004"] == "better"


def test_server_route(tmp_path, monkeypatch):
    p = make_db(tmp_path / "g.db", [5, 10, 15, 20, 25, 30], six_reel_log())
    monkeypatch.setattr(service, "DB", p)
    srv = server.make_server("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", path)
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        return r.status, body
    try:
        st, out = get("/api/performance?metric=views_per_day")
        assert st == 200 and out["metric"] == "views_per_day" and out["enough_reels"]
        assert get("/api/performance")[1]["metric"] == "share_rate"
        assert get("/api/performance?metric=bogus")[0] == 400
    finally:
        srv.shutdown()
        srv.server_close()
