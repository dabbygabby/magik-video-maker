"""Anatomy (A), playbook (C) and research passes (B)."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import anatomy  # noqa: E402
import playbook  # noqa: E402
import research  # noqa: E402

DUR = 6.0


# ------------------------------------------------------------------ a tiny played reel on disk

def make_run(tmp_path, reel="reel-001", sealed=False, judged=True):
    from PIL import Image
    runs = tmp_path / "runs"
    bd = tmp_path / "out" / reel
    bd.mkdir(parents=True)
    words = [{"w": "Stop", "start": 0.2, "end": 0.5, "speaker": "s0"}, {"w": "doing", "start": 0.6, "end": 0.9, "speaker": "s0"},
             {"w": "this", "start": 2.0, "end": 2.3, "speaker": "s1"}, {"w": "now", "start": 4.0, "end": 4.3, "speaker": "s0"}]
    (bd / "transcript.json").write_text(json.dumps({"duration": DUR, "language": "eng", "words": words,
                                                    "phrases": [{"start": 0.2, "end": 0.9, "text": "Stop doing"}],
                                                    "events": [{"text": "[laughs]", "start": 5.0}]}))
    run = runs / reel
    (run / "vault").mkdir(parents=True)
    (run / "vault" / "reel.json").write_text(json.dumps({"id": reel, "breakdown": str(bd)}))
    (run / "seal.json").write_text(json.dumps({"sealed": sealed}))
    for k, ts in ((0, (0, 1, 2)), (1, (3, 4, 5))):
        j = run / "rounds" / f"round_{k}" / "judge"
        j.mkdir(parents=True)
        if judged:
            (j / "verdict_1.json").write_text(json.dumps({"both_missed": [f"missed thing {k}"]}))
        for t in ts:
            grey = 250 if t >= 3 else 10          # a big change between second 2 and 3
            Image.new("RGB", (60, 106), (grey, grey, grey)).save(j / f"actual_0m{t:02d}s.jpg")
    return runs


def good_read(ts=range(6), face=True):
    return {"format": "list", "format_detail": "tips", "production": "talking_head", "topic": "habits",
            "audience": "anyone",
            "hook": {"said": "Stop doing", "on_screen": "STOP", "picture": "face", "type": "bold_claim",
                     "promise": "a fix", "promise_clear_at": 1.5},
            "first_proof": {"t": 2.0, "what": "a chart"},
            "beats": [{"t0": 0, "t1": 3, "role": "hook", "what": "w", "picture": "p"},
                      {"t0": 3, "t1": 6, "role": "payoff", "what": "w", "picture": "same"}],
            "turns": [{"t": 3.0, "kind": "but", "what": "w"}], "payoff": {"t": 4.5, "what": "w"},
            "retention_devices": [{"t": 1, "device": "list_counter", "what": "1/3"}],
            "frames": [{"t": t, "face": face and t < 4, "text": "x" if t else "", "framing": "close"} for t in ts],
            "on_screen_text_style": "word_captions",
            "sound": {"music": "unknown", "sound_effects": "unknown", "voice": "one_narrator", "notes": ""},
            "ending": {"type": "ask", "last_line": "follow", "ask": "follow", "ask_text": "Follow", "loops": False},
            "emotions": ["curiosity"], "structure": "claim, then proof", "notable": ["fast"]}


class FakeCall:
    def __init__(self, answers):
        self.answers = list(answers)
        self.texts = []

    def __call__(self, blocks, schema):
        self.texts.append("\n".join(b["text"] for b in blocks if b["type"] == "text"))
        data = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {"data": data, "seconds": 1.0, "model": "fake", "cost_usd": 0.0}


# ------------------------------------------------------------------ A: anatomy

def test_measure(tmp_path):
    runs = make_run(tmp_path)
    run = runs / "reel-001"
    m = anatomy.measure(anatomy.transcript(run), anatomy.screenshots(run))
    assert m["first_word_s"] == 0.2 and m["words"] == 4 and m["words_in_first_3s"] == 3
    assert m["silences"] == 2 and m["longest_silence_s"] == 1.7 and m["speakers"] == 2 and m["speaker_switches"] == 2
    assert m["picture"]["big_changes"] == 1 and m["picture"]["change_seconds"] == [3]
    assert m["sound_tags"] == [{"t": 5.0, "tag": "[laughs]"}] and m["hook_words"] == "Stop doing this"


def test_problems():
    sent = list(range(6))
    assert anatomy.problems(good_read(), DUR, sent) == []
    bad = good_read(ts=range(5))
    bad["beats"][1]["t0"] = 5.0
    out = anatomy.problems(bad, DUR, sent)
    assert any("missing [5]" in p for p in out) and any("without gaps" in p for p in out)


def test_make_retries_then_saves(tmp_path, monkeypatch):
    runs = make_run(tmp_path)
    fake = FakeCall([good_read(ts=range(5)), good_read()])
    monkeypatch.setattr(anatomy, "CALL", fake)
    an = anatomy.make("reel-001", runs, log=lambda *_: None)
    assert len(fake.texts) == 2 and "give exactly one frame per screenshot" in fake.texts[1]
    assert "## Transcript" in fake.texts[0] and "0.2-0.9: Stop doing" in fake.texts[0]
    assert an["format"] == "list" and an["screenshots_sent"] == 6
    d = an["derived"]
    assert d["face_share"] == 0.67 and d["text_share"] == 0.83 and d["payoff_position"] == 0.75
    assert d["turns_per_min"] == 10.0 and d["first_proof_s"] == 2.0 and d["roles"] == {"hook": 1, "payoff": 1}
    assert json.loads((runs / "reel-001" / "anatomy.json").read_text())["reel"] == "reel-001"
    # made once: a second call reads the file
    monkeypatch.setattr(anatomy, "CALL", None)
    assert anatomy.make("reel-001", runs)["made"] == an["made"]
    assert "reel-001" in anatomy.summary_md(an)


def test_sealed_or_unjudged_reels_wait(tmp_path, monkeypatch):
    monkeypatch.setattr(anatomy, "CALL", FakeCall([good_read()]))
    runs = make_run(tmp_path, sealed=True)
    with pytest.raises(anatomy.AnatomyError, match="sealed"):
        anatomy.make("reel-001", runs)
    runs2 = make_run(tmp_path / "b", judged=False)
    with pytest.raises(anatomy.AnatomyError, match="not been judged"):
        anatomy.make("reel-001", runs2)
    assert anatomy.played_reels(runs) == [] and anatomy.played_reels(runs2) == []


def test_make_all(tmp_path, monkeypatch):
    runs = make_run(tmp_path)
    monkeypatch.setattr(anatomy, "CALL", FakeCall([good_read()]))
    assert anatomy.played_reels(runs) == ["reel-001"]
    assert anatomy.make_all(runs, log=lambda *_: None) == {"made": ["reel-001"], "failed": {}}
    assert anatomy.make_all(runs, log=lambda *_: None) == {"made": [], "failed": {}}


def test_task_lock(tmp_path):
    folder = tmp_path / "tasks"
    with anatomy.task_lock("research", folder):
        assert anatomy.task_running("research", folder)["pid"] == os.getpid()
    assert anatomy.task_running("research", folder) is None
    folder.mkdir(exist_ok=True)
    (folder / "research.pid.json").write_text(json.dumps({"pid": os.getppid(), "started": "x"}))
    with pytest.raises(anatomy.AnatomyError, match="already going"):
        with anatomy.task_lock("research", folder):
            pass


# ------------------------------------------------------------------ C: playbook

def fake_anatomy(reel, fmt="list", first=0.3, wps=3.4, face=0.9, payoff=0.8):
    return {"reel": reel, "format": fmt,
            "measured": {"first_word_s": first, "words_per_second": wps, "duration_s": 60.0, "silent_share": 0.0,
                         "picture": {"changes_per_10s": 3.0, "longest_still_s": 1}},
            "derived": {"face_share": face, "text_share": 1.0, "payoff_position": payoff, "turns_per_min": 5.0,
                        "beat_length_s": 4.0, "promise_clear_s": 5.0, "first_proof_s": 7.0, "devices_per_min": 6.0,
                        "face_in_first_3s": True, "text_in_first_3s": True},
            "read": {"hook": {"type": "bold_claim"}, "production": "talking_head", "ending": {"type": "ask",
                     "ask": "follow", "loops": False}, "on_screen_text_style": "mixed",
                     "sound": {"voice": "one_narrator", "music": "unknown"}}}


def entry(eid, status="active", rank="hypothesis", applies="all", tally=None):
    return {"id": eid, "statement": f"belief {eid}", "applies_to": applies, "rank": rank, "status": status,
            "source": "s", "born_from": None, "added": "2026-11-21", "note": "",
            "tally": tally or {"wins": 0, "obvious": 0, "losses": 0, "shared_misses": 0, "cannot_tell": 0},
            "reels": [], "win_creators": [], "log": [], "history": [{"why": "net -3"}]}


def book():
    t = lambda w, o, l, s: {"wins": w, "obvious": o, "losses": l, "shared_misses": s, "cannot_tell": 0}  # noqa: E731
    return {"version": 9, "thresholds": {"cap_active": 40}, "reels": [], "entries": [
        entry("E01", rank="rule"), entry("E02"), entry("E03", applies="skit"),
        entry("E04", status="common_sense"), entry("E05", status="retired", tally=t(40, 160, 30, 40)),
        entry("E06", status="retired", tally=t(2, 1, 5, 4))]}


ANS = {"reel-001": fake_anatomy("reel-001", first=0.1), "reel-002": fake_anatomy("reel-002", first=0.3),
       "reel-003": fake_anatomy("reel-003", first=0.5), "reel-004": fake_anatomy("reel-004", "skit", first=0.9, wps=2.0)}


def test_numbers_and_choices():
    nums = playbook.numbers(ANS)
    row = {r["id"]: r for r in nums["rows"]}
    assert nums["reels"] == 4 and row["N01"]["median"] == 0.4 and row["N01"]["low"] == 0.25 and row["N01"]["high"] == 0.6
    assert playbook.numbers(ANS, "list")["reels"] == 3 and playbook.numbers(ANS, "list")["scope"] == "list"
    ch = {c["label"]: c["counts"] for c in playbook.choices(ANS)}
    assert ch["Hook type"] == [("bold_claim", 4)] and ch["Loops back to the start"] == [("no", 4)]
    assert playbook.formats_present(ANS) == [("list", 3), ("skit", 1)]


def test_confirmed_keeps_true_but_obvious_beliefs():
    got = {e["id"]: e for e in playbook.confirmed(book())}
    assert sorted(got) == ["E04", "E05"] and got["E05"]["held_share"] == 0.74 and got["E05"]["checks"] == 270
    assert [e["id"] for e in playbook.proven(book())] == ["E01"]
    assert [e["id"] for e in playbook.testing(book(), "list")] == ["E02"]


def test_writer_view():
    pb = {"version": 2, "patterns": [
        {"id": "P01", "status": "active", "aspect": "hook", "applies_to": "all", "statement": "Speak at once.",
         "number": "first word by 0.5 s", "evidence": ["reel-001", "reel-002", "reel-003"], "against": ["reel-004"],
         "scope_reels": 4, "support": 0.75},
        {"id": "P02", "status": "active", "aspect": "pacing", "applies_to": "skit", "statement": "Pause.", "number": "",
         "evidence": ["reel-004"], "against": [], "scope_reels": 1, "support": 1.0},
        {"id": "P03", "status": "dropped", "aspect": "hook", "applies_to": "all", "statement": "Old.", "number": "",
         "evidence": [], "against": [], "scope_reels": 4, "support": 0.0}]}
    text, ids = playbook.writer_view(book(), pb, ANS, "list")
    assert "## 1. Proven rules" in text and "**E01**" in text
    assert "**P01** [all] Speak at once. Target: first word by 0.5 s. (most: 3 of 4 reels, 1 against)" in text
    assert "P02" not in ids and "P03" not in ids and "P01" in ids and "N01" in ids
    assert "held in 74% of 270 checks" in text and "E06" not in text
    assert "### Numbers measured on 3 reels (list)" in text and "### Numbers measured on 4 reels (all formats)" in text
    text_all, ids_all = playbook.writer_view(book(), pb, ANS)
    assert "P02" in ids_all and "E03" in ids_all


def test_check_script():
    beats = [{"t0": 0, "t1": 10, "job": "hook", "said": " ".join(["w"] * 34)},
             {"t0": 10, "t1": 20, "job": "proof", "said": " ".join(["w"] * 34)},
             {"t0": 20, "t1": 30, "job": "payoff", "said": " ".join(["w"] * 34)}]
    out = {c["id"]: c for c in playbook.check_script({"beats": beats}, playbook.numbers(ANS))}
    assert out["N04"]["ok"] and out["N04"]["script"] == "3.4"
    assert not out["N03"]["ok"] and out["N03"]["verdict"] == "later than most winners"
    assert not out["N06"]["ok"] and out["N06"]["verdict"] == "fewer than most winners"
    assert not out["N11"]["ok"] and out["N11"]["verdict"] == "lower than most winners"


# ------------------------------------------------------------------ B: research passes

def aspects():
    return [{"aspect": k, "finding": f"about {k}"} for k in research.ASPECT_KEYS]


def answer(patterns=None, dropped=None, hyps=None, skip_aspect=False):
    a = aspects()
    return {"aspects": a[1:] if skip_aspect else a, "patterns": patterns or [], "dropped": dropped or [],
            "hypotheses": hyps or []}


def pat(pid="new", action="new", ev=("reel-001", "reel-002", "reel-003"), applies="all", statement="Speak at once."):
    return {"id": pid, "action": action, "aspect": "hook", "applies_to": applies, "statement": statement,
            "number": "first word by 0.5 s", "evidence": list(ev), "against": []}


def test_due():
    assert research.due({"passes": []}, {f"reel-00{i}": {} for i in range(1, 5)})["due"] is False
    d = research.due({"passes": [{"reels": ["reel-001"]}]}, {f"reel-00{i}": {} for i in range(1, 7)})
    assert d["due"] is True and d["new_reels"] == ["reel-002", "reel-003", "reel-004", "reel-005", "reel-006"]


def test_check_answers():
    pb = {"patterns": [{"id": "P01", "status": "active"}]}
    bk = book()
    probs, parts = research.check(answer([pat(ev=("reel-001", "reel-002"))], skip_aspect=True), ANS, pb, bk)
    assert any("aspect 'hook'" in p for p in probs)
    assert any("2 of 4 all reels is not a pattern" in p for p in probs)
    assert any("P01 is neither kept, changed nor dropped" in p for p in probs)
    assert parts["patterns"] == []
    probs, _ = research.check(answer([pat(applies="skit", ev=("reel-004",))], dropped=[{"id": "P01", "why": "x"}]),
                              ANS, pb, bk)
    assert any("only 1 skit reels" in p for p in probs)
    probs, _ = research.check(answer([pat(ev=("reel-001", "reel-002", "reel-004"), applies="list")],
                                     dropped=[{"id": "P01", "why": "x"}]), ANS, pb, bk)
    assert any("reel-004 are not list reels" in p for p in probs)
    bad = lambda s, what: ["it names a creator (maker.one)"] if "maker.one" in s else []  # noqa: E731
    probs, parts = research.check(answer([pat(), pat(statement="Do it like maker.one.")],
                                         dropped=[{"id": "P01", "why": "x"}],
                                         hyps=[{"statement": "belief E02", "applies_to": "all", "aspect": "hook",
                                                "why": "w"},
                                               {"statement": "A new idea.", "applies_to": "all", "aspect": "hook",
                                                "why": "w"}]), ANS, pb, bk, bad)
    assert len(parts["patterns"]) == 1 and any("names a creator" in p for p in probs)
    assert any("hypothesis 1 is already in the rulebook" in p for p in probs)
    assert [h["statement"] for h in parts["hypotheses"]] == ["A new idea."]


def test_run_a_pass_end_to_end(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    for r, a in ANS.items():
        (runs / r).mkdir(parents=True)
        read = {**good_read(), "format": a["format"]}
        measured = {**a["measured"], "words_per_second_by_third": [3.0, 3.0, 3.0]}
        derived = {**anatomy.derive(read, measured), **a["derived"]}
        (runs / r / "anatomy.json").write_text(json.dumps({**a, "read": read, "measured": measured,
                                                           "derived": derived}))
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps(book()))
    pbp = tmp_path / "playbook.json"
    monkeypatch.setattr(research, "_guards", lambda runs, ans, bk: (lambda s, what: []))
    hyp = {"statement": "Item numbers are never said aloud.", "applies_to": "list", "aspect": "language", "why": "w"}
    fake = FakeCall([answer([pat()], skip_aspect=True), answer([pat()], hyps=[hyp])])
    monkeypatch.setattr(research, "CALL", fake)
    logs = []
    rec = research.run(runs=runs, rulebook=rb, path=pbp, folder=tmp_path / "research", log=logs.append)
    assert rec is None and "not due" in logs[-1]                # 4 reels < EVERY
    rec = research.run(force=True, runs=runs, rulebook=rb, path=pbp, folder=tmp_path / "research", log=logs.append)
    assert rec["n"] == 1 and rec["new"] == ["P01"] and rec["attempts"] == 2 and rec["left_out"] == []
    assert "Your last answer had these problems" in fake.texts[1] and "## The reels (4: list 3, skit 1)" in fake.texts[0]
    assert "### reel-001\n- the opening: missed thing 0" not in fake.texts[0]   # no rounds on disk here
    pb = json.loads(pbp.read_text())
    p = pb["patterns"][0]
    assert pb["version"] == 1 and p["id"] == "P01" and p["support"] == 0.75 and p["strength"] == "most"
    bk = json.loads(rb.read_text())
    new = [e for e in bk["entries"] if e.get("born_from") == "research-1"]
    assert len(new) == 1 and new[0]["source"] == "research pass 1" and new[0]["applies_to"] == "list"
    assert rec["hypotheses"] == [new[0]["id"]]
    assert (tmp_path / "research" / "pass_1.json").exists() and (tmp_path / "PLAYBOOK.md").exists()
    # pass 2 changes P01 and the readable copy and page data follow
    fake2 = FakeCall([answer([pat("P01", "change", statement="Speak on the first frame.")])])
    monkeypatch.setattr(research, "CALL", fake2)
    rec2 = research.run(force=True, runs=runs, rulebook=rb, path=pbp, folder=tmp_path / "research", log=logs.append)
    assert rec2["changed"] == ["P01"] and "## The playbook's patterns now" in fake2.texts[0]
    p = json.loads(pbp.read_text())["patterns"][0]
    assert p["statement"] == "Speak on the first frame." and p["history"][-1]["was"] == "Speak at once."
    data = playbook.page_data(None, rb, pbp, runs)
    assert data["version"] == 2 and data["patterns"][0]["id"] == "P01" and len(data["passes"]) == 2
    assert data["passes"][0]["n"] == 2 and "P01" in data["citable"] and data["reels"] == 4


# ------------------------------------------------------------------ the page's routes

def test_server_routes(tmp_path, monkeypatch):
    import http.client
    import threading
    import server
    import service
    runs = make_run(tmp_path)
    monkeypatch.setattr(anatomy, "CALL", FakeCall([good_read()]))
    anatomy.make("reel-001", runs, log=lambda *_: None)
    make_run(tmp_path / "s", reel="reel-002", sealed=True)
    (runs / "reel-002").symlink_to(tmp_path / "s" / "runs" / "reel-002")
    (runs / "reel-002" / "anatomy.json").write_text("{}")
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps(book()))
    for k, v in (("RUNS", runs), ("RULEBOOK_PATH", rb), ("PLAYBOOK_PATH", tmp_path / "pb.json"),
                 ("TASKS", tmp_path / "tasks"), ("JOBS", tmp_path / "jobs")):
        monkeypatch.setattr(service, k, v)
    spawned = []
    monkeypatch.setattr(service, "spawn_task", lambda kind: spawned.append(kind) or 4321)
    srv = server.make_server("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def req(method, path):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        c.request(method, path)
        r = c.getresponse()
        out = (r.status, json.loads(r.read() or b"null"))
        c.close()
        return out
    try:
        st, pb = req("GET", "/api/playbook")
        assert st == 200 and pb["reels"] == 1 and pb["proven"][0]["id"] == "E01" and pb["research"]["due"] is False
        assert pb["anatomy"]["made"] == ["reel-001"] and pb["research"]["running"] is None
        assert pb["writer_view"].startswith("# The playbook") and "N01" in pb["citable"]
        assert req("GET", "/api/playbook?format=list")[1]["format"] == "list"
        st, an = req("GET", "/api/reels/reel-001/anatomy")
        assert st == 200 and an["reel"] == "reel-001" and an["read"]["hook"]["type"] == "bold_claim"
        assert req("GET", "/api/reels/reel-002/anatomy")[0] == 404      # still being played
        assert req("GET", "/api/reels/reel-009/anatomy")[0] == 404
        assert req("POST", "/api/research") == (202, {"ok": True, "kind": "research", "pid": 4321})
        (tmp_path / "tasks").mkdir(exist_ok=True)
        (tmp_path / "tasks" / "anatomy.pid.json").write_text(json.dumps({"pid": os.getppid(), "started": "x"}))
        st, out = req("POST", "/api/anatomy")
        assert st == 409 and "already going" in out["error"] and spawned == ["research"]
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------ families, techniques, waiting

import ledger  # noqa: E402


def specific_book():
    b = book()
    b["reels"] = [{"id": f"reel-00{i}", "format": f, "creator": "c", "book": {"total": 8.0}, "twin": {"total": 8.0},
                   "lead": 0.0} for i, f in
                  enumerate(["list", "skit", "list", "skit", "explainer"], 1)]
    extra = [("E10", "skit", "reel-002", "In the AI skit the robot answers the boast with a two-word jab."),
             ("E11", "skit", "reel-004", "In the office skit the boss answers the excuse with a one-word comeback."),
             ("E12", "list", "reel-003", "Item three is a cat."),
             ("E13", "explainer", "reel-005", "The explainer ends on a joke."),
             ("E14", "rant", "reel-005", "A rant names who the news hurts.")]
    for eid, kind, born, st in extra:
        b["entries"].append({**entry(eid, applies=kind), "statement": st, "born_from": born})
    return b


def test_waiting_and_the_cap():
    b = specific_book()
    w = {e["id"] for e in b["entries"] if ledger.is_waiting(e, b)}
    assert w == {"E11", "E12", "E13", "E14"}    # no reel of their kind since; E03 [skit] met skits and said nothing
    b = specific_book()
    b["entries"][2]["born_from"] = "reel-004"   # E03 [skit] written after the last skit: waiting
    assert ledger.is_waiting(b["entries"][2], b)
    b["entries"][2]["tally"]["wins"] = 1        # once checked, never waiting
    assert not ledger.is_waiting(b["entries"][2], b)


def test_check_and_apply_compress():
    b = specific_book()
    cands = research.candidates(b)
    assert [e["id"] for e in cands] == ["E10", "E11", "E12", "E13", "E14"]
    ans = {"decisions": [{"id": "E10", "decision": "family", "family": "F1", "technique": "End a boast on a 2-word jab."},
                         {"id": "E11", "decision": "family", "family": "F1", "technique": "Answer an excuse in one word."},
                         {"id": "E12", "decision": "technique", "family": "", "technique": "Make one item absurd."},
                         {"id": "E13", "decision": "keep", "family": "", "technique": ""},
                         {"id": "E14", "decision": "family", "family": "F2", "technique": "Name who it hurts."}],
           "families": [{"key": "F1", "statement": "In a skit, a setup line gets an instant 1-4 word comeback.",
                         "applies_to": "skit", "aspect": "language", "why": "both"},
                        {"key": "F2", "statement": "Rants name a victim.", "applies_to": "opinion",
                         "aspect": "hook", "why": "one"}]}
    probs, parts = research.check_compress(ans, cands, b)
    assert len(probs) == 1 and "family F2" in probs[0] and "1 reel(s)" in probs[0]
    assert [f["key"] for f in parts["families"]] == ["F1"] and sorted(parts["techniques"]) == ["E10", "E11", "E12"]
    assert parts["kept"] == ["E13", "E14"]
    out = research.apply_compress(b, parts, 2, "2026-11-21")
    by = {e["id"]: e for e in b["entries"]}
    parent = by[out["families"][0]["id"]]
    assert parent["family_of"] == ["E10", "E11"] and parent["born_from"] == "research-2" and parent["status"] == "active"
    assert by["E10"]["status"] == "technique" and by["E10"]["merged_into"] == parent["id"]
    assert by["E12"]["status"] == "technique" and "merged_into" not in by["E12"]
    assert "merged into" in by["E10"]["history"][-1]["why"] and by["E14"]["status"] == "active"
    text, ids = playbook.writer_view(b, {"patterns": []}, {}, None)
    assert "## 3. Techniques seen in winning reels" in text and "**E10** End a boast on a 2-word jab." in text
    assert "## 4. Being tested" in text and "E10" in ids and parent["id"] in ids
    assert [e["id"] for e in playbook.techniques(b, "list")] == ["E12"]
    probs, _ = research.check_compress({"decisions": [{"id": "E10", "decision": "technique", "family": "",
                                                       "technique": ""}], "families": []}, cands, b)
    assert any("needs its `technique` line" in p for p in probs) and any("E11 has no decision" in p for p in probs)


def test_wanted():
    b = specific_book()
    out = {w["format"]: w for w in playbook.wanted(b, ANS)}
    assert out["explainer"]["waiting"] == ["E13"] and "1 hypothesis waits" in out["explainer"]["why"]
    assert out["opinion"]["waiting"] == ["E14"]
    assert out["skit"]["taken_apart"] == 1 and "needs 3 skit reels" in out["skit"]["why"]
    assert out["list"]["waiting"] == ["E12"] and "playbook needs" not in out["list"]["why"]


def test_a_pass_compresses(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    for r, a in ANS.items():
        (runs / r).mkdir(parents=True)
        read = {**good_read(), "format": a["format"]}
        measured = {**a["measured"], "words_per_second_by_third": [3.0, 3.0, 3.0]}
        (runs / r / "anatomy.json").write_text(json.dumps({**a, "read": read, "measured": measured,
                                                           "derived": {**anatomy.derive(read, measured), **a["derived"]}}))
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps(specific_book()))
    monkeypatch.setattr(research, "_guards", lambda runs, ans, bk: (lambda s, what: []))
    squeeze = {"decisions": [{"id": i, "decision": "technique", "family": "", "technique": f"move {i}"}
                             for i in ("E10", "E11", "E12", "E13", "E14")], "families": []}

    class Two:
        texts = []

        def __call__(self, blocks, schema):
            text = "\n".join(b["text"] for b in blocks)
            self.texts.append(text)
            data = squeeze if "## The hypotheses to decide" in text else answer([pat()])
            return {"data": data, "seconds": 1.0, "model": "fake", "cost_usd": 0.0}
    two = Two()
    monkeypatch.setattr(research, "CALL", two)
    logs = []
    rec = research.run(force=True, runs=runs, rulebook=rb, path=tmp_path / "pb.json", folder=tmp_path / "r",
                       log=logs.append)
    assert rec["compress"] is not None, logs
    assert rec["compress"]["techniques"] == ["E10", "E11", "E12", "E13", "E14"] and "answer" not in rec["compress"]
    assert "no reel has been added" not in two.texts[0].lower()     # first pass: every reel is new
    bk = json.loads(rb.read_text())
    assert bk["version"] == 10 and all(e["status"] == "technique" for e in bk["entries"] if e["id"] >= "E10")
    saved = json.loads((tmp_path / "r" / "pass_1.json").read_text())
    assert saved["compress_answer"] == squeeze
    rec2 = research.run(force=True, runs=runs, rulebook=rb, path=tmp_path / "pb.json", folder=tmp_path / "r",
                        log=lambda *_: None)
    assert "No reel has been added since the last pass" in two.texts[-1] and rec2["compress"] is None


# ------------------------------------------------------------------ creator advice

import advice  # noqa: E402


class FakeJev:
    def __init__(self, teaches=0.9, agree=None, contra=None):
        self.teaches, self.agree, self.contra, self.states = teaches, agree or {}, contra or {}, []

    def __call__(self, state, questions, assets):
        self.states.append(state)
        if "teaches" in questions:
            return {"answers": {"teaches": {"noul": self.teaches}}, "usage": {"input_tokens": 100}}
        ans = {}
        for bid, text in state["beliefs"].items():
            key = (state["advice"], text)
            p = {"agrees": 0.9 if key in self.agree else 0.05, "contradicts": 0.9 if key in self.contra else 0.05}
            p["unrelated"] = 1 - p["agrees"] - p["contradicts"]
            ans[f"q_{bid}"] = {"probabilities": p}
        return {"answers": ans, "usage": {"input_tokens": 50}}


def _advice_world(tmp_path, monkeypatch):
    runs = make_run(tmp_path)
    monkeypatch.setattr(anatomy, "CALL", FakeCall([good_read()]))
    anatomy.make("reel-001", runs, log=lambda *_: None)
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps({**book(), "reels": [{"id": "reel-001", "creator": "maker.one", "book": {"total": 1},
                                                   "twin": {"total": 1}, "lead": 0}]}))
    pbp = tmp_path / "pb.json"
    pbp.write_text(json.dumps({"version": 1, "patterns": [
        {"id": "P01", "status": "active", "aspect": "hook", "applies_to": "all", "statement": "Speak at once.",
         "number": "", "evidence": [], "against": [], "scope_reels": 1, "support": 1.0}], "passes": []}))
    return runs, rb, pbp


ITEMS = {"items": [
    {"advice": "Say the hook in the first second.", "quote": "talk right away", "t": 1, "aspect": "hook",
     "platform": "short_video", "visible": "in_reel", "followed_here": "yes", "followed_why": "it does"},
    {"advice": "Hold a long silent pause before the hook.", "quote": "pause", "t": 2, "aspect": "pacing",
     "platform": "short_video", "visible": "in_reel", "followed_here": "no", "followed_why": "it does not"},
    {"advice": "End on a [question to the viewer].", "quote": "ask them", "t": 3, "aspect": "ending_ask",
     "platform": "any_social", "visible": "in_reel", "followed_here": "no", "followed_why": "no"},
    {"advice": "Post at 9 am.", "quote": "post at nine", "t": 4, "aspect": "off_screen",
     "platform": "any_social", "visible": "off_screen", "followed_here": "not_applicable", "followed_why": "-"}]}


def test_advice_detect_extract_match(tmp_path, monkeypatch):
    runs, rb, pbp = _advice_world(tmp_path, monkeypatch)
    jev = FakeJev(agree={("Say the hook in the first second.", "Speak at once.")},
                  contra={("Hold a long silent pause before the hook.", "Speak at once.")})
    monkeypatch.setattr(advice, "JEV", jev)
    bad = {"items": [{**ITEMS["items"][0], "advice": "Do it the way maker.one does."}]}
    fake = FakeCall([bad, ITEMS])
    monkeypatch.setattr(advice, "CALL", fake)
    rec = advice.make("reel-001", runs, rb, pbp, log=lambda *_: None)
    assert rec["teaches"] and rec["teaches_p"] == 0.9 and len(fake.texts) == 2
    assert "names a creator (maker.one)" in fake.texts[1]
    st = {it["id"]: it["status"] for it in rec["items"]}
    assert st == {"reel-001#1": "backs", "reel-001#2": "clashes", "reel-001#3": "new", "reel-001#4": "off_screen"}
    assert rec["items"][1]["contradicts"] == ["P01"] and rec["items"][0]["agrees"] == ["P01"]
    assert rec["items"][0]["match_p"] == {"P01": {"agrees": 0.9, "contradicts": 0.05}}
    # re-matching against today's beliefs: P01 is gone, so the item that backed it is new again
    pb = json.loads(pbp.read_text())
    pb["patterns"][0]["status"] = "dropped"
    pbp.write_text(json.dumps(pb))
    assert advice.rematch(runs, rb, pbp, log=lambda *_: None) == 1
    assert json.loads((runs / "reel-001" / "advice.json").read_text())["items"][0]["status"] == "new"
    assert "Stop doing this now" in jev.states[0]["transcript"]
    lds = advice.leads(advice.load_all(runs), {})
    assert [x["id"] for x in lds] == ["reel-001#1", "reel-001#2", "reel-001#3"]   # P01 gone: nothing backs #1
    assert [x["id"] for x in advice.leads(advice.load_all(runs), {"reel-001#2": {}})] == ["reel-001#1", "reel-001#3"]
    # a reel that does not teach stops after Jev
    monkeypatch.setattr(advice, "JEV", FakeJev(teaches=0.1))
    monkeypatch.setattr(advice, "CALL", None)
    rec2 = advice.make("reel-001", runs, rb, pbp, force=True, log=lambda *_: None)
    assert rec2["teaches"] is False and rec2["items"] == []


def test_research_gives_leads_a_verdict(tmp_path, monkeypatch):
    lead_ids = ["reel-001#2", "reel-001#3"]
    pb = {"patterns": []}
    hyp = {"statement": "Reels end on a question to the viewer.", "applies_to": "all", "aspect": "ending_ask",
           "why": "w", "from_advice": "reel-001#3"}
    base = {"aspects": aspects(), "patterns": [pat()], "dropped": []}
    probs, parts = research.check({**base, "hypotheses": [hyp], "advice": [
        {"id": "reel-001#3", "verdict": "hypothesis", "why": "two reels"}]}, ANS, pb, book(), lead_ids=lead_ids)
    assert probs == ["creator-advice lead reel-001#2 has no verdict (pattern, hypothesis or not_seen)"]
    probs, _ = research.check({**base, "hypotheses": [], "advice": [
        {"id": "reel-001#3", "verdict": "hypothesis", "why": "x"}, {"id": "reel-001#2", "verdict": "not_seen",
                                                                  "why": "x"}]}, ANS, pb, book(), lead_ids=lead_ids)
    assert any("no hypothesis has from_advice reel-001#3" in p for p in probs)
    probs, _ = research.check({**base, "hypotheses": [{**hyp, "from_advice": ""}], "advice": [
        {"id": i, "verdict": "not_seen", "why": "x"} for i in lead_ids]}, ANS, pb, book(), lead_ids=lead_ids,
        advice_only=True)
    assert any("may only come from a creator-advice lead" in p for p in probs)
    b = book()
    out = research.apply({"patterns": []}, b, {"patterns": [], "dropped": [], "hypotheses": [hyp], "advice": [
        {"id": "reel-001#3", "verdict": "hypothesis", "why": "two reels"},
        {"id": "reel-001#2", "verdict": "not_seen", "why": "nobody pauses"}]}, ANS, 3, "2026-11-21")
    e = b["entries"][-1]
    assert e["from_advice"] == "reel-001#3" and "creator advice reel-001#3" in e["source"]
    assert out["advice"] == {"pattern": [], "hypothesis": ["reel-001#3"], "not_seen": ["reel-001#2"]}
    md = research.leads_md([{"id": "reel-001#2", "aspect": "pacing", "platform": "short_video",
                             "contradicts": ["P01"], "followed_here": "no", "advice": "Pause."}])
    assert "**reel-001#2** (pacing, for short_video; clashes with P01; the reel itself follows it: no) Pause." in md
