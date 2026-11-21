import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ledger  # noqa: E402


def mkbook(tmp_path, entries, **extra):
    p = tmp_path / "rulebook.json"
    book = {"entries": entries, "updated": "2026-11-01"}
    book.update(extra)
    p.write_text(json.dumps(book))
    return p, ledger.load_rulebook(p)


def reel(i, creator="amy"):
    return {"id": f"reel-{i:03d}", "creator": creator}


def res(eid, came_true="yes", twin=False, rnd=1):
    return {"round": rnd, "t0": 9.0, "id": eid, "claim": "c", "came_true": came_true,
            "twin_had_it": twin, "why": "w"}


def test_load_defaults(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"entries": [{"id": "E01", "statement": "x"}]}))
    b = ledger.load_rulebook(p)
    e = b["entries"][0]
    assert e["rank"] == "hypothesis" and e["status"] == "active" and e["applies_to"] == "all"
    assert e["tally"] == {"wins": 0, "obvious": 0, "losses": 0, "shared_misses": 0, "cannot_tell": 0}
    assert b["thresholds"]["promote_rule"]["wins"] == 3 and b["version"] == 1 and b["reels"] == []
    assert e["log"] == [] and e["history"] == [] and e["born_from"] is None


def test_claim_result_and_net():
    assert ledger.claim_result("cannot_tell", True) == "cannot_tell"
    assert ledger.claim_result("yes", True) == "obvious"
    assert ledger.claim_result("yes", False) == "win"
    assert ledger.claim_result("no", True) == "shared_miss"
    assert ledger.claim_result("no", False) == "loss"
    assert ledger.net({"wins": 4, "losses": 1, "shared_misses": 2}) == 3   # shared misses count for neither side


def test_entry_view_turns_an_opposite_claim_round():
    assert ledger.entry_view("yes", True) == ("yes", True)
    assert ledger.entry_view("cannot_tell", True, inverted=True) == ("cannot_tell", True)
    # "the tool is named before its result" came true and the other guesser expected that too: the entry lost
    assert ledger.claim_result(*ledger.entry_view("yes", True, inverted=True)) == "loss"
    # the opposite claim was false, so the entry held, and the other guesser had expected it to be broken: a win
    assert ledger.claim_result(*ledger.entry_view("no", True, inverted=True)) == "win"
    assert ledger.claim_result(*ledger.entry_view("yes", False, inverted=True)) == "shared_miss"
    assert ledger.claim_result(*ledger.entry_view("no", False, inverted=True)) == "obvious"


def test_closeness():
    s = [{"job": 2, "shape": 3, "picture": 1, "topic": 0, "ends_right": True},
         {"job": 0, "shape": 1, "picture": 1, "topic": 1, "ends_right": False}]
    c = ledger.closeness(s, [70, 30])
    assert c["expected"] == {"job": 1.4, "shape": 2.4, "picture": 1.0, "topic": 0.3,
                             "total": 5.1, "ends": 0.7}
    assert c["top"] == {"job": 2, "shape": 3, "picture": 1, "topic": 0, "total": 6, "ends": 1.0}
    assert c["best_total"] == 6


def test_promotion_needs_two_creators(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "x"}])
    for i in (1, 2, 3):
        mv = ledger.apply_reel(b, reel(i, "Amy"), [res("E01")], "2026-11-02")
    e = b["entries"][0]
    assert e["rank"] == "hypothesis" and mv == [] and e["tally"]["wins"] == 3
    mv = ledger.apply_reel(b, reel(4, "Bob"), [res("E01")], "2026-11-03")
    assert e["rank"] == "rule" and len(mv) == 1 and mv[0]["from"] == "hypothesis" and mv[0]["to"] == "rule"
    assert e["history"][-1]["to"] == "rule" and "4 wins against 0 losses on 2 creators" in e["history"][-1]["why"]


def test_demotion_retire_and_one_move(tmp_path):
    log = [{"reel": "x", "round": 1, "t": "0:00", "claim": "", "result": "loss", "why": ""}] * 6
    _, b = mkbook(tmp_path, [
        {"id": "E01", "statement": "r", "rank": "rule", "tally": {"losses": 6}, "log": log},
        {"id": "E02", "statement": "h", "tally": {"losses": 2}, "log": [{**log[0], "reel": "x"}, {**log[0], "reel": "y"}]},
        {"id": "E03", "statement": "r2", "rank": "rule", "tally": {"losses": 6, "obvious": 5}, "log": log}])
    mv = ledger.apply_reel(b, reel(1), [res("E01", "no"), res("E02", "no"), res("E03", "no")], "2026-11-02")
    e1, e2, e3 = b["entries"]
    assert e1["rank"] == "hypothesis" and e1["status"] == "active"
    assert e2["status"] == "retired"
    assert e3["rank"] == "hypothesis" and e3["status"] == "active"  # demoted only, not also common_sense
    assert len(mv) == 3 and len(e1["history"]) == 1 and len(e3["history"]) == 1


def test_common_sense(tmp_path):
    old = [{"reel": "x", "round": 1, "t": "0:00", "claim": "", "result": "obvious", "why": ""}] * 4
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "a", "tally": {"obvious": 4}, "log": old},
                             {"id": "E02", "statement": "b", "tally": {"obvious": 4, "wins": 1}, "log": old}])
    ledger.apply_reel(b, reel(1), [res("E01", "yes", True), res("E02", "yes", True)], "2026-11-02")
    assert b["entries"][0]["status"] == "common_sense"
    assert b["entries"][1]["status"] == "active"


def test_one_reel_alone_never_retires_or_shelves(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "loses 4 times in one reel"},
                             {"id": "E02", "statement": "obvious 6 times in one reel"}])
    one = [res("E01", "no", False, rnd=k) for k in range(1, 5)] + [res("E02", "yes", True, rnd=k) for k in range(1, 7)]
    mv = ledger.apply_reel(b, reel(1), one, "2026-11-02")
    e1, e2 = b["entries"]
    assert mv == [] and e1["status"] == "active" and e2["status"] == "active"
    assert e1["tally"]["losses"] == 4 and e2["tally"]["obvious"] == 6
    mv = ledger.apply_reel(b, reel(2), [res("E01", "no"), res("E02", "yes", True)], "2026-11-03")
    assert e1["status"] == "active" and e2["status"] == "common_sense" and len(mv) == 1   # net -5, two reels: not yet
    mv = ledger.apply_reel(b, reel(3), [res("E01", "no")], "2026-11-04")
    assert e1["status"] == "retired" and "plainly wrong" in e1["history"][-1]["why"]      # net -6, no reel won


def test_cap_and_bench(tmp_path):
    ents = [{"id": f"E0{i}", "statement": str(i), "tally": {"wins": i}} for i in range(1, 6)]
    _, b = mkbook(tmp_path, ents, thresholds={"cap_active": 3})
    mv = ledger.apply_reel(b, reel(1), [], "2026-11-02")
    st = {e["id"]: e["status"] for e in b["entries"]}
    assert st == {"E01": "bench", "E02": "bench", "E03": "active", "E04": "active", "E05": "active"}
    assert len(mv) == 2
    b["entries"][0]["note"] = "waiting for more reels"
    b["entries"][3]["status"] = "retired"  # frees one slot
    ledger.apply_reel(b, reel(2), [], "2026-11-03")
    st = {e["id"]: e["status"] for e in b["entries"]}
    assert st["E01"] == "bench" and st["E02"] == "active"


def test_add_entry_ids(tmp_path):
    _, b = mkbook(tmp_path, [{"id": f"E0{i}", "statement": "x"} for i in range(1, 10)])
    assert ledger.add_entry(b, "new", today="2026-11-02")["id"] == "E10"
    _, b = mkbook(tmp_path, [{"id": "E23", "statement": "x"}])
    e = ledger.add_entry(b, "new", today="2026-11-02")
    assert e["id"] == "E24" and e["rank"] == "hypothesis" and e["added"] == "2026-11-02"


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def cand(conf):
    return {"confidence": conf, "said": "s", "job": "j", "job_note": "", "shown": "sh",
            "on_screen_text": "t", "change": "", "ends": False}


def sc(j, s, p, t, e):
    return {"job": j, "shape": s, "picture": p, "topic": t, "ends_right": e, "note": "n"}


def make_run(tmp_path):
    run = tmp_path / "runs" / "reel-001"
    _w(run / "vault" / "reel.json", {"id": "reel-001", "creator": "Amy", "views": 12345, "url": "u",
        "duration": 20, "rulebook_version": 1,
        "rounds": [{"round": 1, "predict": 1, "sees": [0], "t0": 3.0, "t1": 6.0},
                   {"round": 2, "predict": 2, "sees": [0, 1], "t0": 6.0, "t1": 9.0}]})
    _w(run / "vault" / "pieces.json", {"pieces": [{"i": i, "t0": 3.0 * i, "t1": 3.0 * i + 3, "said": f"p{i}"}
                                                  for i in range(3)]})
    for k, ab in ((1, {"A": "book", "B": "twin"}), (2, {"A": "twin", "B": "book"})):
        d = run / "rounds" / f"round_{k}"
        _w(d / "lock.json", {"locked_at": "t", "sealed_when_locked": True,
                             "book_sha256": "a" * 64, "twin_sha256": "b" * 64})
        _w(d / "ab.json", ab)
    d1, d2 = run / "rounds" / "round_1", run / "rounds" / "round_2"
    rules = lambda ids: [{"id": i, "claim": f"claim {i}", "follows": True} for i in ids]
    _w(d1 / "guess_book.json", {"candidates": [cand(70), cand(30)], "reasoning": "", "files_opened": [],
                                "rules_used": rules(["E01", "E02"])})
    _w(d1 / "guess_twin.json", {"candidates": [cand(60), cand(40)], "reasoning": "", "files_opened": ["a.md"],
                                "rules_used": []})
    _w(d1 / "judge" / "verdict_1.json", {"actual": {"job": "x", "summary": "sum1"},
        "A": [sc(2, 3, 1, 0, True), sc(0, 1, 1, 1, False)],
        "B": [sc(1, 1, 1, 1, False), sc(3, 3, 3, 3, True)],
        "both_missed": ["bm"], "only_A_got": ["a-only"], "only_B_got": ["b-only"]})
    _w(d1 / "judge" / "verdict_2.json", {"claims": [
        {"id": "E01", "came_true": "yes", "twin_had_it": False, "why": "y"},
        {"id": "E02", "came_true": "no", "twin_had_it": True, "why": "n"}]})
    _w(d2 / "guess_book.json", {"candidates": [cand(100)], "reasoning": "", "files_opened": [],
                                "rules_used": rules(["E01"])})
    _w(d2 / "guess_twin.json", {"candidates": [cand(100)], "reasoning": "", "files_opened": [], "rules_used": []})
    _w(d2 / "judge" / "verdict_1.json", {"actual": {"job": "x", "summary": "sum2"},
        "A": [sc(1, 1, 1, 1, False)], "B": [sc(3, 2, 1, 0, True)],
        "both_missed": [], "only_A_got": [], "only_B_got": []})
    _w(d2 / "judge" / "verdict_2.json", {"claims": [{"id": "E01", "came_true": "yes", "twin_had_it": True, "why": "o"}]})
    return run


def test_score_reel_end_to_end(tmp_path):
    run = make_run(tmp_path)
    rb, _ = mkbook(tmp_path, [{"id": "E01", "statement": "one"}, {"id": "E02", "statement": "two"}], version=1)
    out = ledger.score_reel(run, rb, fmt="list", today="2026-11-21")
    assert out["book"]["total"] == pytest.approx(5.55)
    assert out["twin"]["total"] == pytest.approx(5.6)
    assert out["lead"] == pytest.approx(-0.05)
    assert out["book"]["job"] == pytest.approx(2.2) and out["book"]["topic"] == pytest.approx(0.15)
    assert out["book"]["ends"] == pytest.approx(0.85) and out["twin"]["ends"] == pytest.approx(0.2)
    assert [(r["id"], r["round"], r["result"]) for r in out["results"]] == [
        ("E01", 1, "win"), ("E02", 1, "shared_miss"), ("E01", 2, "obvious")]
    b = ledger.load_rulebook(rb)
    e1, e2 = b["entries"]
    assert e1["tally"]["wins"] == 1 and e1["tally"]["obvious"] == 1 and e2["tally"]["shared_misses"] == 1
    assert b["version"] == 2 and b["reels"][0]["format"] == "list" and b["reels"][0]["rounds"] == 2
    report = (run / "report.md").read_text()
    assert "reel-001" in report and "sum1" in report and "shared miss" in report
    assert "reel-001" in (rb.parent / "RULEBOOK.md").read_text()
    with pytest.raises(SystemExit):
        ledger.score_reel(run, rb, today="2026-11-21")
    ledger.score_reel(run, rb, fmt="list", today="2026-11-21", redo=True)
    assert ledger.load_rulebook(rb) == b


def test_score_reel_reports_all_problems(tmp_path):
    run = make_run(tmp_path)
    (run / "rounds" / "round_2" / "guess_twin.json").unlink()
    v = run / "rounds" / "round_1" / "judge" / "verdict_1.json"
    d = json.loads(v.read_text())
    d["A"] = d["A"][:1]
    d["B"][0]["job"] = 7
    v.write_text(json.dumps(d))
    rb, _ = mkbook(tmp_path, [{"id": "E01", "statement": "one"}])
    with pytest.raises(SystemExit) as ei:
        ledger.score_reel(run, rb)
    msg = str(ei.value)
    assert "guess_twin.json" in msg and "1 scores for 2" in msg and "0-3" in msg


def test_guesser_view(tmp_path):
    _, b = mkbook(tmp_path, [
        {"id": "E01", "statement": "hyp", "source": "secret-src"},
        {"id": "E02", "statement": "rule one", "rank": "rule", "tally": {"wins": 2, "shared_misses": 1}},
        {"id": "E03", "statement": "benched", "status": "bench"},
        {"id": "E04", "statement": "retired", "status": "retired"}])
    v = ledger.guesser_view(b)
    assert "## Rules" in v and "## Hypotheses (unproven)" in v and "## Core rules" not in v
    assert "E03" not in v and "E04" not in v
    assert "(2 wins, 1 shared miss)" in v
    assert "source" not in v.lower() and "secret-src" not in v
    assert v.index("E02") < v.index("E01")


def add_hook_round(run, in_reel_json=True):
    """Round 0 (hook): book 9.0 expected, twin 4.0, one winning claim for E01."""
    rj = run / "vault" / "reel.json"
    d = json.loads(rj.read_text())
    d["rounds"] = [r for r in d["rounds"] if r["round"] != 0]
    if in_reel_json:
        d["rounds"].insert(0, {"round": 0, "predict": 0, "sees": [], "t0": 0.0, "t1": 3.0, "hook": True})
    rj.write_text(json.dumps(d))
    d0 = run / "rounds" / "round_0"
    _w(d0 / "lock.json", {"locked_at": "t0", "sealed_when_locked": True, "book_sha256": "c" * 64, "twin_sha256": "d" * 64})
    _w(d0 / "ab.json", {"A": "book", "B": "twin"})
    _w(d0 / "guess_book.json", {"candidates": [cand(100)], "reasoning": "", "files_opened": [],
                                "rules_used": [{"id": "E01", "claim": "claim E01", "follows": True}]})
    _w(d0 / "guess_twin.json", {"candidates": [cand(100)], "reasoning": "", "files_opened": [], "rules_used": []})
    _w(d0 / "judge" / "verdict_1.json", {"actual": {"job": "hook", "summary": "sum0"},
        "A": [sc(3, 3, 2, 1, True)], "B": [sc(1, 1, 1, 1, False)],
        "both_missed": [], "only_A_got": [], "only_B_got": []})
    _w(d0 / "judge" / "verdict_2.json", {"claims": [{"id": "E01", "came_true": "yes", "twin_had_it": False, "why": "h"}]})
    (d0 / "judge" / "seen.md").write_text("Subject: test notes\n")


def two_entry_book(tmp_path, **kw):
    return mkbook(tmp_path, [{"id": "E01", "statement": "one", **kw}, {"id": "E02", "statement": "two"}], version=1)


def test_guesser_view_excludes_born_from(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "old"},
                             {"id": "E02", "statement": "fresh", "born_from": "reel-001"}])
    assert "E02" in ledger.guesser_view(b)
    v = ledger.guesser_view(b, exclude_born_from="reel-001")
    assert "E02" not in v and "E01" in v


def test_born_from_entry_never_scores_on_its_own_reel(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "x", "born_from": "reel-001"},
                             {"id": "E02", "statement": "y"}])
    ledger.apply_reel(b, reel(1), [res("E01"), res("E02")], "2026-11-02")
    e1, e2 = b["entries"]
    assert e1["tally"]["wins"] == 0 and e1["log"] == [] and e1["reels"] == [] and e1["win_creators"] == []
    assert e2["tally"]["wins"] == 1 and e2["reels"] == ["reel-001"]
    ledger.apply_reel(b, reel(2), [res("E01")], "2026-11-03")
    assert e1["tally"]["wins"] == 1


def test_hook_round_added_after_the_fact(tmp_path):
    run = make_run(tmp_path)
    rb, _ = two_entry_book(tmp_path)
    ledger.score_reel(run, rb, today="2026-11-21")
    rec = ledger.load_rulebook(rb)["reels"][0]
    assert rec["hook"] is None and rec["scored_rounds"] == [1, 2]
    add_hook_round(run)
    out = ledger.score_reel(run, rb, today="2026-11-22", only_rounds=[0])
    b = ledger.load_rulebook(rb)
    e1, e2 = b["entries"]
    assert e1["tally"]["wins"] == 2 and e1["tally"]["obvious"] == 1 and e2["tally"]["shared_misses"] == 1
    assert len(e1["log"]) == 3
    assert len(b["reels"]) == 1 and b["version"] == 3
    rec = b["reels"][0]
    assert rec["scored_rounds"] == [0, 1, 2] and rec["rounds"] == 3 and rec["played"] == "2026-11-21"
    assert rec["hook"] == {"book": 9.0, "twin": 4.0, "lead": 5.0} and out["hook"] == rec["hook"]
    assert rec["book"]["total"] == pytest.approx(6.7) and rec["twin"]["total"] == pytest.approx(5.07)
    assert out["lead"] == pytest.approx(1.63) and [r["round"] for r in out["results"]] == [0]
    report = (run / "report.md").read_text()
    assert "### Hook round: predicting 0:00 to 0:03" in report and "> Subject: test notes" in report
    assert "Hook round alone" in report and "average over 3 rounds" in report
    assert "## Entries that moved (scoring round 0)" in report and "0 (hook)" in report
    assert report.index("### Hook round") < report.index("### Round 1")
    md = (rb.parent / "RULEBOOK.md").read_text()
    assert "Hook lead" in md and "+5.00" in md
    for rounds in ([0], [1]):
        with pytest.raises(SystemExit):
            ledger.score_reel(run, rb, today="2026-11-22", only_rounds=rounds)
    with pytest.raises(SystemExit):
        ledger.score_reel(run, rb, redo=True, only_rounds=[0])


def test_only_rounds_on_unscored_reel(tmp_path):
    run = make_run(tmp_path)
    add_hook_round(run)
    rb, _ = two_entry_book(tmp_path)
    with pytest.raises(SystemExit) as ei:
        ledger.score_reel(run, rb, only_rounds=[0])
    assert "has not been scored yet" in str(ei.value)


def test_reel_scored_in_one_go_with_hook(tmp_path):
    run = make_run(tmp_path)
    add_hook_round(run)
    rb, _ = two_entry_book(tmp_path)
    out = ledger.score_reel(run, rb, today="2026-11-21")
    rec = ledger.load_rulebook(rb)["reels"][0]
    assert rec["scored_rounds"] == [0, 1, 2] and rec["hook"]["lead"] == 5.0 and out["hook"]["lead"] == 5.0
    assert ledger.load_rulebook(rb)["entries"][0]["tally"]["wins"] == 2
    ledger.score_reel(run, rb, today="2026-11-21", redo=True)
    assert ledger.load_rulebook(rb)["entries"][0]["tally"]["wins"] == 2


def test_old_record_without_scored_rounds(tmp_path):
    run = make_run(tmp_path)
    rb, _ = two_entry_book(tmp_path)
    ledger.score_reel(run, rb, today="2026-11-21")
    raw = json.loads(rb.read_text())
    del raw["reels"][0]["scored_rounds"]
    del raw["reels"][0]["hook"]
    rb.write_text(json.dumps(raw))
    add_hook_round(run)
    ledger.score_reel(run, rb, today="2026-11-22", only_rounds=[0])
    rec = ledger.load_rulebook(rb)["reels"][0]
    assert rec["scored_rounds"] == [0, 1, 2] and rec["hook"]["lead"] == 5.0


def test_born_from_claims_listed_not_counted_in_report(tmp_path):
    run = make_run(tmp_path)
    rb, _ = mkbook(tmp_path, [{"id": "E01", "statement": "one", "born_from": "reel-001"},
                              {"id": "E02", "statement": "two"}], version=1)
    out = ledger.score_reel(run, rb, today="2026-11-21")
    e1, e2 = ledger.load_rulebook(rb)["entries"]
    assert e1["tally"]["wins"] == 0 and e1["log"] == [] and e2["tally"]["shared_misses"] == 1
    assert out["not_counted"] == ["E01"]
    report = (run / "report.md").read_text()
    assert "Not counted (born from this reel): E01" in report and "not counted" in report


def test_set_reel_info_relabels_wins_and_warns(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "x", "rank": "rule", "win_creators": ["reel-001", "reel-002"]},
                             {"id": "E02", "statement": "y", "win_creators": ["reel-001"]}])
    b["reels"] = [{"id": "reel-001", "creator": ""}, {"id": "reel-002", "creator": ""}]
    assert ledger.set_reel_info(b, "reel-001", creator="A", views=14000) == []
    assert b["entries"][0]["win_creators"] == ["a", "reel-002"] and b["entries"][1]["win_creators"] == ["a"]
    assert b["reels"][0]["creator"] == "A" and b["reels"][0]["views"] == 14000
    warn = ledger.set_reel_info(b, "reel-002", creator="a")      # the same creator made both reels
    assert b["entries"][0]["win_creators"] == ["a"] and b["entries"][0]["rank"] == "rule"
    assert len(warn) == 1 and "E01" in warn[0]
    with pytest.raises(SystemExit):
        ledger.set_reel_info(b, "reel-009", creator="c")


# ---------------------------------------------------------------- ranking since 21 Nov 2026

def _log(per_reel):
    """per_reel: [(reel id, ["win", "loss", ...]), ...] in play order."""
    return [{"reel": r, "round": 1, "t": "0:00", "claim": "", "result": x, "why": ""}
            for r, results in per_reel for x in results]


def test_shared_misses_never_retire_a_belief(tmp_path):
    log = _log([("a", ["shared_miss"] * 5), ("b", ["shared_miss"] * 5 + ["win"])])
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "x", "tally": {"shared_misses": 10, "wins": 1}, "log": log,
                              "win_creators": ["amy"]}])
    ledger.apply_reel(b, reel(1, "Bob"), [res("E01", "no", True)], "2026-11-21")
    e = b["entries"][0]
    assert e["status"] == "active" and ledger.net(e["tally"]) == 1


def test_recent_form_counts_each_reel_once(tmp_path):
    e = {"log": _log([("a", ["win"] * 3), ("b", ["loss"] * 15), ("c", ["win", "loss", "win"]), ("d", ["win", "loss"])])}
    assert ledger.recent_net(e, 6) == 1 and ledger.recent_net(e, 2) == 1 and ledger.recent_net(e, 3) == 0


def test_no_promotion_on_a_losing_streak(tmp_path):
    log = _log([("r1", ["win"] * 6), ("r2", ["win"] * 4), ("r3", ["loss"]), ("r4", ["loss"]), ("r5", ["loss", "win", "loss"])])
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "x", "tally": {"wins": 11, "losses": 4}, "log": log,
                              "win_creators": ["amy", "bob"]}])
    ledger.apply_reel(b, reel(6, "Cy"), [res("E01", "no")], "2026-11-21")
    e = b["entries"][0]
    assert ledger.net(e["tally"]) == 6 and ledger.recent_net(e, 6) == -2 and e["rank"] == "hypothesis"
    for i in (7, 8):                                       # each new won reel pushes an old won reel out
        ledger.apply_reel(b, reel(i, "Cy"), [res("E01")], "2026-11-21")
        assert e["rank"] == "hypothesis" and ledger.recent_net(e, 6) == -2
    ledger.apply_reel(b, reel(9, "Cy"), [res("E01")], "2026-11-21")
    assert ledger.recent_net(e, 6) == 0 and e["rank"] == "rule" and "14 wins against 5 losses" in e["history"][-1]["why"]


def test_a_rule_drops_after_a_bad_run_of_reels(tmp_path):
    log = _log([("r1", ["win"] * 9), ("r2", ["loss"]), ("r3", ["win"]), ("r4", ["loss"])])
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "r", "rank": "rule", "tally": {"wins": 10, "losses": 2},
                              "log": log, "win_creators": ["a", "b"]}])
    ledger.apply_reel(b, reel(5), [res("E01", "no")], "2026-11-21")
    e = b["entries"][0]
    assert e["rank"] == "rule"                              # won 2 of its last 5 reels, lost 3: form -1
    ledger.apply_reel(b, reel(6), [res("E01", "no")], "2026-11-21")
    assert e["rank"] == "hypothesis" and "form over its last 6 reels -2" in e["history"][-1]["why"]


def test_idle_hypotheses_retire(tmp_path):
    _, b = mkbook(tmp_path, [{"id": "E01", "statement": "lists", "applies_to": "list"},
                             {"id": "E02", "statement": "skits", "applies_to": "skit"},
                             {"id": "E03", "statement": "rants", "applies_to": "rant"}])
    b["thresholds"]["retire_idle"] = 3
    for i in range(1, 4):
        ledger.apply_reel(b, {**reel(i), "format": "list"}, [], "2026-11-21")
    e1, e2, e3 = b["entries"]
    assert e1["status"] == "retired" and "no claim on its last 3 list reels" in e1["history"][-1]["why"]
    assert e2["status"] == "active" and e2.get("idle_reels", 0) == 0
    ledger.apply_reel(b, {**reel(4), "format": "opinion"}, [], "2026-11-21")
    assert e3["idle_reels"] == 1                              # a rant is an opinion reel


def test_rerank_brings_back_beliefs_sunk_by_shared_misses(tmp_path):
    hist = [{"date": "2026-11-21", "reel": "reel-016", "from": "active", "to": "retired",
             "why": "net -6.5 after 46 wins, 31 losses, 43 shared misses on 15 reels"}]
    e10_log = _log([(f"reel-{i:03d}", ["win"] * 4) for i in range(1, 11)] + [("reel-011", ["loss"] * 31)]
                   + [("reel-012", ["win"] * 3 + ["shared_miss"] * 43)])
    gone_log = _log([("reel-001", ["loss"] * 4), ("reel-002", ["loss"] * 2)])
    _, b = mkbook(tmp_path, [
        {"id": "E10", "statement": "turns", "status": "retired", "history": hist, "log": e10_log,
         "tally": {"wins": 43, "losses": 31, "shared_misses": 43}, "win_creators": list("abcdefghijklmn")},
        {"id": "E11", "statement": "bad", "status": "retired", "history": hist, "log": gone_log,
         "tally": {"losses": 6}},
        {"id": "E12", "statement": "by hand", "status": "retired", "log": [],
         "history": [{"date": "x", "reel": "", "from": "active", "to": "retired", "why": "taken out by hand"}]}])
    b["reels"] = [{"id": f"reel-00{i}", "format": "list"} for i in range(1, 4)]
    mv = ledger.rerank(b, "2026-11-21")
    e10, e11, e12 = b["entries"]
    assert e10["status"] == "active" and e10["rank"] == "rule"            # back, and one bad reel does not sink it
    assert "that no longer retires it" in e10["history"][-2]["why"] and "43 wins against 31" in e10["history"][-1]["why"]
    assert e11["status"] == "retired" and e12["status"] == "retired"
    assert [m["id"] for m in mv] == ["E10", "E10"]



def test_retirement_counts_reels(tmp_path):
    def entry(eid, per_reel):
        log = _log(per_reel)
        t = {"wins": sum(r.count("win") for _, r in per_reel), "losses": sum(r.count("loss") for _, r in per_reel)}
        return {"id": eid, "statement": eid, "tally": t, "log": log}
    _, b = mkbook(tmp_path, [
        entry("E01", [("a", ["loss"] * 2), ("b", ["loss"] * 2)]),                     # -4 on 2 reels: a fair trial
        entry("E02", [("a", ["loss"] * 2), ("b", ["loss"]), ("c", ["loss"])]),         # lost on 3, won none: out
        entry("E03", [("a", ["win"] * 3), ("b", ["loss"] * 4), ("c", ["loss"] * 2)]),  # -3, lost 2 won 1: stays
        entry("E04", [("a", ["loss"] * 7), ("b", ["loss"])]),                          # -8, no reel won: plainly wrong
        entry("E05", [("a", ["loss"] * 9)])])                                          # one reel alone: never
    T = b["thresholds"]
    got = {e["id"]: ledger.retire_reason(e, T) for e in b["entries"]}
    assert got["E01"] is None and got["E03"] is None and got["E05"] is None
    assert got["E02"].startswith("lost on 3 reels and won on 0") and "plainly wrong" in got["E04"]
    assert ledger.reel_record(b["entries"][2]) == (1, 2)
