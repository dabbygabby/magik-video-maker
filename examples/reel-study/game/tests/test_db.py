import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
import server  # noqa: E402
import service  # noqa: E402
from ledger import closeness  # noqa: E402

JPG = b"\xff\xd8\xff\xe0fake-jpeg-bytes"


def w(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


def cand(conf, said):
    return {"confidence": conf, "said": said, "job": "hook", "job_note": "n", "shown": "a face",
            "on_screen_text": "TXT", "change": "cut", "ends": True}


def score(j, s, p, t, ends_right=True, note="ok"):
    return {"job": j, "shape": s, "picture": p, "topic": t, "ends_right": ends_right, "note": note}


def entry(eid, born=None, rank="hypothesis", status="active", tally=None, log=None, history=None):
    return {"id": eid, "statement": f"statement {eid}", "applies_to": "all", "rank": rank, "status": status,
            "source": "src", "born_from": born, "added": "2026-11-20", "note": "",
            "tally": tally or {}, "reels": ["reel-001"] if log else [], "win_creators": ["ann"] if log else [],
            "log": log or [], "history": history or []}


def make_round(run: Path, k: int, ab: dict, book_scores, twin_scores, claims_ids):
    d = run / "rounds" / f"round_{k}"
    w(d / "lock.json", {"locked_at": "2026-11-21T07:00:00", "sealed_when_locked": True, "book_sha256": "b" * 64,
                        "twin_sha256": "t" * 64, "book_table": "tables/aaaa", "twin_table": "tables/bbbb"})
    w(d / "ab.json", ab)
    w(d / "guess_book.json", {"candidates": [cand(60, "book one"), cand(40, "book two")], "reasoning": "book why",
                              "rules_used": [{"id": i, "claim": f"claim {i}", "follows": i == "E01"}
                                             for i in claims_ids], "files_opened": []})
    w(d / "guess_twin.json", {"candidates": [cand(70, "twin one"), cand(30, "twin two")], "reasoning": "twin why",
                              "rules_used": [], "files_opened": []})
    letters = {v: k2 for k2, v in ab.items()}  # who -> letter
    v1 = {"actual": {"job": "hook", "summary": f"actual {k}"}, letters["book"]: book_scores,
          letters["twin"]: twin_scores, "both_missed": ["bm"],
          f"only_{letters['book']}_got": ["book got"], f"only_{letters['twin']}_got": ["twin got"]}
    w(d / "judge" / "verdict_1.json", v1)
    w(d / "judge" / "verdict_2.json", {"claims": [
        {"id": "E01", "came_true": "yes", "twin_had_it": False, "why": "w1"},
        {"id": "E02", "inverted": True, "came_true": "no", "twin_had_it": True, "why": "w2"}]})
    (d / "judge" / "seen.md").write_text("# seen\nnotes", encoding="utf-8")
    (d / "judge" / "actual_0m00s.jpg").write_bytes(JPG)
    w(d / "judge" / "audit.json", {"tool_calls": 3, "outside_its_folder": [], "files_read": ["a", "b"]})


BOOK_S = [score(3, 2, 2, 1), score(1, 1, 0, 0, ends_right=False)]
TWIN_S = [score(2, 2, 3, 3), score(0, 0, 1, 1)]


@pytest.fixture()
def world(tmp_path):
    runs = tmp_path / "runs"
    rb = tmp_path / "rulebook.json"
    w(rb, {"version": 3, "updated": "2026-11-21", "entries": [
        entry("E01", rank="rule", tally={"wins": 3, "losses": 1, "shared_misses": 1},
              log=[{"reel": "reel-001", "round": 1, "t": "0:03", "claim": "c", "result": "win", "why": "y"}],
              history=[{"date": "2026-11-21", "reel": "reel-001", "from": "hypothesis", "to": "rule", "why": "up"}]),
        entry("E02", born="reel-001"),
        entry("E10", status="retired"),
    ], "reels": [{"id": "reel-001", "creator": "Ann", "views": 1234, "url": "http://x", "format": "list",
                  "played": "2026-11-21", "rulebook_version": 1, "rounds": 2, "scored_rounds": [0, 1],
                  "book": {"job": 2.0, "shape": 1.5, "picture": 1.0, "topic": 0.5, "total": 5.0, "ends": 0.6},
                  "twin": {"job": 2.0, "shape": 2.0, "picture": 2.5, "topic": 2.5, "total": 9.0, "ends": 1.0},
                  "lead": -4.0, "hook": {"book": 4.0, "twin": 8.0, "lead": -4.0}}]})
    r1 = runs / "reel-001"
    w(r1 / "seal.json", {"sealed": False})
    w(r1 / "vault" / "reel.json", {"id": "reel-001", "source": "v.mp4", "duration": 12.5, "creator": "Ann",
                                   "views": 1234, "url": "http://x", "format": "list", "rulebook_version": 1,
                                   "rounds": [{"round": 1, "predict": 1, "sees": 0, "t0": 3.0, "t1": 6.0},
                                              {"round": 0, "predict": 0, "sees": 0, "t0": 0.0, "t1": 3.0,
                                               "hook": True}]})
    w(r1 / "vault" / "pieces.json", {"pieces": [{"i": 0, "t0": 0, "t1": 3, "said": "said zero"},
                                                {"i": 1, "t0": 3, "t1": 6, "said": "said one"}]})
    make_round(r1, 0, {"A": "book", "B": "twin"}, BOOK_S, TWIN_S, ["E01", "E02"])
    make_round(r1, 1, {"A": "twin", "B": "book"}, BOOK_S, TWIN_S, ["E01", "E02"])
    for name, rnd, who in (("aaaa", 0, "book"), ("bbbb", 0, "twin")):
        w(r1 / "tables" / name / "table.json", {"round": rnd, "guesser": who})
        w(r1 / "tables" / name / "audit.json", {"tool_calls": 1, "outside_its_folder": ["x.txt"] if who == "twin" else [],
                                                "files_read": ["f"]})
    r2 = runs / "reel-002"
    w(r2 / "seal.json", {"sealed": True})
    dbp = tmp_path / "game.db"
    return {"rb": rb, "runs": runs, "db": dbp, "tmp": tmp_path}


def build(world):
    return db.build(world["rb"], world["runs"], world["db"])


def test_build_and_overview(world):
    out = build(world)
    assert out["reels"] == 2 and out["entries"] == 3 and out["built_at"]
    con = db.connect(world["db"])
    ov = db.overview(con)
    assert ov["meta"]["rulebook_version"] == 3
    c = ov["counts"]
    assert (c["active"], c["rule"], c["hypothesis"], c["core_rule"], c["retired"]) == (2, 1, 1, 0, 1)
    assert (c["reels_scored"], c["reels_in_play"]) == (1, 1)
    assert [r["id"] for r in ov["reels"]] == ["reel-002", "reel-001"]
    r2, r1 = ov["reels"]
    assert r2["status"] == "in_play" and r2["source"] is None and r2["lead"] is None and r2["rounds"] is None
    assert r1["status"] == "scored" and r1["creator"] == "Ann" and r1["views"] == 1234
    assert (r1["hook_book"], r1["hook_twin"], r1["hook_lead"]) == (4.0, 8.0, -4.0)
    assert r1["scored_rounds"] == [0, 1] and r1["rounds"] == 2 and r1["duration"] == 12.5
    assert ov["movements"][0]["entry_id"] == "E01" and ov["movements"][0]["statement"] == "statement E01"
    # in-play run: nothing else of it in the database
    assert con.execute("SELECT COUNT(*) FROM rounds WHERE reel='reel-002'").fetchone()[0] == 0
    assert not Path(str(world["db"]) + ".tmp").exists()


def test_reel_detail(world):
    build(world)
    con = db.connect(world["db"])
    d = db.reel(con, "reel-001")
    assert d["layers"]["book"] == {"job": 2.0, "shape": 1.5, "picture": 1.0, "topic": 0.5}
    assert [r["round"] for r in d["rounds"]] == [0, 1]
    hook, r1 = d["rounds"]
    assert hook["is_hook"] and hook["scored"] and hook["notes"] == "# seen\nnotes"
    assert r1["notes"] is None and not r1["is_hook"]
    assert hook["actual_said"] == "said zero" and r1["actual_said"] == "said one"
    assert hook["actual_summary"] == "actual 0" and hook["t0"] == 0.0 and hook["sealed_when_locked"] is True
    exp_book = closeness(BOOK_S, [60, 40])["expected"]["total"]
    exp_twin = closeness(TWIN_S, [70, 30])["expected"]["total"]
    for rd in (hook, r1):  # ab.json is reversed in round 1; the mapping must still give the same numbers
        assert rd["book_expected"] == exp_book and rd["twin_expected"] == exp_twin
        assert rd["lead"] == round(exp_book - exp_twin, 2)
    bc = r1["candidates"]["book"]
    assert [c["said"] for c in bc] == ["book one", "book two"]
    assert bc[0]["total"] == 8 and bc[0]["s_job"] == 3 and bc[0]["ends_right"] is True
    assert bc[1]["ends_right"] is False and bc[0]["ends"] is True
    assert r1["candidates"]["twin"][0]["total"] == 10
    assert hook["book_reasoning"] == "book why" and hook["twin_sha"] == "t" * 64
    claims = {c["entry_id"]: c for c in hook["claims"]}
    assert claims["E02"]["result"] == "not_counted" and claims["E02"]["inverted"] is True
    assert claims["E01"]["result"] == "win" and claims["E01"]["follows"] is True
    assert claims["E01"]["claim"] == "claim E01" and claims["E01"]["twin_had_it"] is False
    assert hook["surprises"] == {"both_missed": ["bm"], "only_book": ["book got"], "only_twin": ["twin got"]}
    assert r1["surprises"]["only_book"] == ["book got"] and r1["surprises"]["only_twin"] == ["twin got"]
    assert hook["shots"] == [{"t": 0, "url": "/shots/reel-001/0/actual_0m00s.jpg"}]
    roles = {a["role"]: a for a in hook["audits"]}
    assert set(roles) == {"judge", "book", "twin"}
    assert roles["judge"]["files_read"] == 2 and roles["twin"]["outside"] == ["x.txt"]
    assert [a["role"] for a in r1["audits"]] == ["judge"]
    ins = db.reel(con, "reel-002")
    assert ins["reel"]["status"] == "in_play" and ins["layers"] is None and ins["rounds"] == []


def test_entries_and_misses(world):
    build(world)
    con = db.connect(world["db"])
    assert [e["id"] for e in db.entries(con)] == ["E01", "E02", "E10"]
    e = db.entry(con, "E01")
    assert e["entry"]["net"] == 2.0 and e["entry"]["win_creators"] == ["ann"] and e["entry"]["reels_count"] == 1
    assert e["log"][0]["result"] == "win" and e["log"][0]["round"] == 1
    assert e["history"] == [{"date": "2026-11-21", "reel": "reel-001", "from_state": "hypothesis",
                             "to_state": "rule", "why": "up"}]
    assert db.entry(con, "E99") is None
    assert db.reel(con, "reel-009") is None


def test_server(world, monkeypatch):
    runs = world["runs"]
    web = world["tmp"] / "index.html"
    web.write_text("<html>hi</html>", encoding="utf-8")
    (runs / "reel-002" / "rounds" / "round_0" / "judge").mkdir(parents=True)
    (runs / "reel-002" / "rounds" / "round_0" / "judge" / "actual_0m00s.jpg").write_bytes(JPG)
    monkeypatch.setattr(service, "RUNS", runs)
    monkeypatch.setattr(service, "DB", world["db"])
    monkeypatch.setattr(server, "WEB", web)
    monkeypatch.setattr(service, "RULEBOOK_PATH", world["rb"])
    srv = server.make_server("127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    def req(method, path):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, r.getheader("Content-Type"), r.getheader("Cache-Control"), body

    try:
        st, ct, cc, body = req("GET", "/api/overview")  # builds game.db on first request
        assert st == 200 and ct.startswith("application/json") and cc == "no-store"
        assert json.loads(body)["counts"]["reels_scored"] == 1
        st, _, _, body = req("GET", "/api/reels/reel-001")
        assert st == 200 and len(json.loads(body)["rounds"]) == 2
        assert req("GET", "/api/reels/reel-009")[0] == 404
        assert req("GET", "/api/entries/E99")[0] == 404
        assert json.loads(req("GET", "/api/entries/E01")[3])["entry"]["id"] == "E01"
        assert len(json.loads(req("GET", "/api/entries")[3])) == 3
        st, ct, cc, body = req("GET", "/shots/reel-001/0/actual_0m00s.jpg")
        assert st == 200 and body == JPG and ct == "image/jpeg" and cc == "max-age=3600"
        assert req("GET", "/shots/reel-002/0/actual_0m00s.jpg")[0] == 404
        assert req("GET", "/shots/reel-001/0/../../vault/reel.json")[0] == 404
        assert req("GET", "/shots/reel-001/0/actual_9m99s.png")[0] == 404
        assert req("GET", "/nope")[0] == 404
        st, ct, _, body = req("GET", "/")
        assert st == 200 and ct == "text/html; charset=utf-8" and body == b"<html>hi</html>"
        st, _, _, body = req("POST", "/api/sync")
        assert st == 200 and json.loads(body)["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)
