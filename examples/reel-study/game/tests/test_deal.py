import copy
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deal as D  # noqa: E402

SOURCE = "Video-1.mp4"
RULE_IDS = ["E07", "E08"]
SNAPSHOT = {"version": 3, "entries": [{"id": "E07", "statement": "A card appears"},
                                      {"id": "E08", "statement": "Another"}]}


def make_words():
    words = []
    for i in range(6):
        words.append({"w": f"w{i}a", "start": i * 3 + 0.5, "end": i * 3 + 0.9})
        words.append({"w": f"w{i}b", "start": i * 3 + 1.5, "end": i * 3 + 1.9})
    words.append({"w": "extra", "start": 2.9, "end": 3.2})
    return sorted(words, key=lambda w: w["start"])


def make_frames(n=18):
    return [{"t": t, "file": f"frames/frame_{t:03d}s.jpg"} for t in range(n)]


def make_breakdown(tmp_path, duration=17.39):
    bd = tmp_path / "out" / "slug"
    (bd / "frames").mkdir(parents=True)
    frames = make_frames(int(duration) + 1)
    for f in frames:
        (bd / f["file"]).write_bytes(b"\xff\xd8fake" + str(f["t"]).encode())
    (bd / "frames" / "index.json").write_text(json.dumps(frames))
    (bd / "transcript.json").write_text(json.dumps({"source": SOURCE, "duration": duration,
                                                    "words": make_words()}))
    inp = tmp_path / "input"
    inp.mkdir()
    (inp / SOURCE).write_bytes(b"video")
    return bd, inp


def do_deal(tmp_path, seal_it=False, hook=False):
    bd, inp = make_breakdown(tmp_path)
    res = D.deal(bd, tmp_path / "runs", "# rulebook text", RULE_IDS, SNAPSHOT,
                 seal_it=seal_it, input_dir=inp, hook=hook)
    return bd, res


def test_build_pieces():
    p = D.build_pieces(make_words(), make_frames(18), 17.39)
    assert len(p) == 6
    assert p[-1]["t0"] == 15.0 and p[-1]["t1"] == 17.39 and p[-1]["ends_reel"]
    assert [f["t"] for f in p[-1]["frames"]] == [15, 16, 17]
    assert not any(x["ends_reel"] for x in p[:-1])
    assert "extra" in p[0]["said"].split()
    p2 = D.build_pieces(make_words(), make_frames(19), 18.4)
    assert len(p2) == 6 and p2[-1]["t1"] == 18.4
    assert [f["t"] for f in p2[-1]["frames"]] == [15, 16, 17, 18]


def test_round_plan():
    plan = D.round_plan(6)
    assert len(plan) == 5
    by = {r["round"]: r["sees"] for r in plan}
    assert by[1] == [0] and by[3] == [0, 1, 2] and by[4] == [1, 2, 3] and by[5] == [2, 3, 4]


def test_helpers():
    assert D.mmss(3) == "0:03" and D.mmss(65.9) == "1:05"
    assert D.shot_name(3) == "shot_0m03s.jpg" and D.shot_name(65) == "shot_1m05s.jpg"
    assert D.shot_name(9, "actual") == "actual_0m09s.jpg"


def test_no_future_leak(tmp_path):
    bd, res = do_deal(tmp_path)
    pieces = D.build_pieces(make_words(), make_frames(18), 17.39)
    plan = {r["round"]: r for r in D.round_plan(len(pieces))}
    assert res["rounds"] == 5 and len(res["tables"]) == 10
    for t in res["tables"]:
        tdir = Path(t["path"])
        meta = json.loads((tdir / "table.json").read_text())
        sees = plan[t["round"]]["sees"]
        seen = (tdir / "seen.md").read_text()
        for i, p in enumerate(pieces):
            for w in p["said"].split():
                assert (w in seen.split()) == (i in sees), (t["round"], i, w)
        if t["round"] == 4:
            assert "w0a" not in seen and "extra" not in seen
        shots = {D.shot_name(f["t"]) for i in sees for f in pieces[i]["frames"]}
        expected = {"seen.md", "table.json"} | shots
        if t["guesser"] == "book":
            expected.add("rulebook.md")
            assert meta["rule_ids"] == RULE_IDS
        else:
            assert meta["rule_ids"] == []
        assert {p.name for p in tdir.iterdir()} == expected
        for blob in (seen, (tdir / "table.json").read_text()):
            assert "17.39" not in blob and SOURCE not in blob and "Video-1" not in blob
        assert re.fullmatch(r"[0-9a-f]{8}", tdir.name)


def good_guess(guesser="book", reasoning="because"):
    g = {"candidates": [
        {"confidence": 40, "said": "a", "job": "list_item", "job_note": "n", "shown": "a card",
         "on_screen_text": "", "change": "cut", "ends": False},
        {"confidence": 60, "said": "b", "job": "payoff", "job_note": "n", "shown": "a face",
         "on_screen_text": "5", "change": "", "ends": True}],
        "reasoning": reasoning,
        "rules_used": [{"id": "E07", "claim": "a card numbered 5 appears", "follows": True}] if guesser == "book" else [],
        "files_opened": ["seen.md", "shot_0m00s.jpg"]}
    return g


def test_validate_guess():
    ids = set(RULE_IDS)
    assert D.validate_guess(good_guess("book"), "book", ids) == []
    assert D.validate_guess(good_guess("twin"), "twin", ids) == []
    assert D.validate_guess([1], "book", ids)

    g = good_guess()
    g["candidates"] = g["candidates"] * 2
    assert D.validate_guess(g, "book", ids)
    g = good_guess()
    g["candidates"][0]["confidence"] = 30
    assert D.validate_guess(g, "book", ids)
    g = good_guess()
    g["candidates"][0]["job"] = "dance"
    assert D.validate_guess(g, "book", ids)
    g = good_guess("twin")
    g["rules_used"] = [{"id": "E07", "claim": "x", "follows": True}]
    assert D.validate_guess(g, "twin", ids)
    g = good_guess()
    g["rules_used"][0]["id"] = "Z99"
    assert D.validate_guess(g, "book", ids)
    g = good_guess()
    g["rules_used"] = g["rules_used"] * 2
    assert D.validate_guess(g, "book", ids)
    g = good_guess()
    del g["rules_used"][0]["follows"]
    assert D.validate_guess(g, "book", ids)


needs_user = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")


@needs_user
def test_seal_unseal(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True)
    run = Path(res["run"])
    try:
        with pytest.raises(PermissionError):
            os.listdir(run / "vault")
        with pytest.raises(PermissionError):
            os.listdir(run / "tables")
        with pytest.raises(PermissionError):
            os.listdir(bd)
        tdir = Path(res["tables"][0]["path"])
        assert (tdir / "seen.md").read_text()
        (tdir / "guess.json").write_text("{}")
        modes = {e["path"]: e["mode"] for e in json.loads((run / "seal.json").read_text())["paths"]}
        assert json.loads((run / "seal.json").read_text())["sealed"] is True
    finally:
        D.unseal(run)
    assert os.listdir(run / "vault") and os.listdir(run / "tables") and os.listdir(bd)
    for p, m in modes.items():
        assert os.stat(p).st_mode & 0o777 == m
    assert json.loads((run / "seal.json").read_text())["sealed"] is False


@needs_user
def test_lock_and_reveal(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True)
    run = Path(res["run"])
    try:
        tables = res["tables"]
        for t in tables[1:]:
            (Path(t["path"]) / "guess.json").write_text(json.dumps(good_guess(t["guesser"])))
        probs = D.lock(run)
        assert probs and "round 1 book" in probs[0] and "no guess.json" in probs[0]
        with pytest.raises(PermissionError):
            os.listdir(run / "vault")
        assert json.loads((run / "seal.json").read_text())["sealed"] is True

        (Path(tables[0]["path"]) / "guess.json").write_text(json.dumps(good_guess("book")))
        assert D.lock(run) == []
    finally:
        D.unseal(run)
    assert json.loads((run / "seal.json").read_text())["sealed"] is False
    assert os.listdir(run / "vault")

    for k in range(1, 6):
        rd = run / "rounds" / f"round_{k}"
        lk = json.loads((rd / "lock.json").read_text())
        assert re.fullmatch(r"[0-9a-f]{64}", lk["book_sha256"])
        assert re.fullmatch(r"[0-9a-f]{64}", lk["twin_sha256"])
        assert lk["sealed_when_locked"] is True
        gb = json.loads((rd / "guess_book.json").read_text())
        assert [c["confidence"] for c in gb["candidates"]] == [60, 40]

    judges = D.reveal(run)
    assert len(judges) == 5
    for k, j in enumerate(judges, 1):
        rd = run / "rounds" / f"round_{k}"
        for name in ("actual.md", "guess_A.json", "guess_B.json", "claims.json", "seen.md"):
            assert (j / name).exists()
        assert not (j / "ab.json").exists() and (rd / "ab.json").exists()
        for name in ("guess_A.json", "guess_B.json"):
            assert list(json.loads((j / name).read_text())) == ["candidates"]
        claims = json.loads((j / "claims.json").read_text())
        assert claims["claims"][0]["rule"] == "A card appears"
        assert "follows" not in claims["claims"][0]
        assert claims["other_guessers_top_guess"]["confidence"] == 60
        ab = json.loads((rd / "ab.json").read_text())
        assert set(ab.values()) == {"book", "twin"}
    assert "ENDED" in (judges[-1] / "actual.md").read_text()
    assert "continued" in (judges[0] / "actual.md").read_text()

    (judges[0] / "verdict_1.json").write_text('{"v": 1}')
    judges2 = D.reveal(run)
    assert (judges2[0] / "verdict_1.json").read_text() == '{"v": 1}'
    assert (judges2[0] / "actual.md").exists()


# ---------------------------------------------------------------- hook round

BRIEF = {"subject": "a tea seller", "format": "talking head with cards", "length_seconds": 17,
         "on_screen": "big numbers", "delivers": ["a story", "a twist"], "ending": "a question"}


def tokens(text):
    return set(re.findall(r"\w+", text))


def piece0_tokens():
    return {"w0a", "w0b", "extra"}


def write_guesses(tables):
    for t in tables:
        (Path(t["path"]) / "guess.json").write_text(json.dumps(good_guess(t["guesser"])))


def test_thin_seconds():
    assert D.thin_seconds(list(range(10)), 20) == list(range(10))
    out = D.thin_seconds(list(range(3, 63)), 20)
    assert len(out) == 20 and out[0] == 3 and out[-1] == 62
    assert all(a < b for a, b in zip(out, out[1:]))


def test_briefer_folder(tmp_path):
    bd, res = do_deal(tmp_path, hook=True)
    run = Path(res["run"])
    b = Path(res["briefer"])
    assert b.is_absolute() and b.parent == run / "tables"
    body = tokens((b / "body.md").read_text())
    assert not (body & piece0_tokens())
    for i in range(1, 6):
        assert {f"w{i}a", f"w{i}b"} <= body
    shots = [p.name for p in b.iterdir() if p.name.startswith("shot_")]
    assert shots and all(int(n[5]) * 60 + int(n[7:9]) >= 3 for n in shots)
    reel = json.loads((run / "vault" / "reel.json").read_text())
    r0 = reel["rounds"][0]
    assert r0["round"] == 0 and r0["hook"] is True and r0["predict"] == 0 and r0["sees"] == []
    assert reel["rounds"][1]["round"] == 1
    assert res["rounds"] == 5
    assert json.loads((b / "table.json").read_text())["guesser"] == "briefer"


def test_validate_brief():
    assert D.validate_brief(BRIEF) == []
    assert D.validate_brief({**BRIEF, "subject": ""})
    assert D.validate_brief({**BRIEF, "delivers": ["one"]})
    assert D.validate_brief({**BRIEF, "length_seconds": "17"})
    assert D.validate_brief({**BRIEF, "length_seconds": True})
    assert D.validate_brief([])


@needs_user
def test_reseal_after_unseal(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True)
    run = Path(res["run"])
    try:
        D.unseal(run)
        assert os.listdir(run / "vault")
        D.seal(run)
        with pytest.raises(PermissionError):
            os.listdir(run / "vault")
        with pytest.raises(PermissionError):
            os.listdir(bd)
        assert json.loads((run / "seal.json").read_text())["sealed"] is True
    finally:
        D.unseal(run)
    assert os.listdir(bd)


@needs_user
def test_build_hook_tables_sealed(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True, hook=True)
    run = Path(res["run"])
    try:
        b = Path(res["briefer"])
        (b / "brief_of_reel.json").write_text(json.dumps(BRIEF))
        out = D.build_hook_tables(run, b, "# rb", RULE_IDS)
        assert [t["guesser"] for t in out] == ["book", "twin"]
        for t in out:
            d = Path(t["path"])
            seen = (d / "seen.md").read_text()
            assert "a tea seller" in seen and "0:00 to 0:03" in seen
            assert not (tokens(seen) & {f"w{i}{c}" for i in range(6) for c in "ab"})
            assert (d / "rulebook.md").exists() == (t["guesser"] == "book")
            assert not [p for p in d.iterdir() if p.name.startswith("shot_")]
        with pytest.raises(PermissionError):
            os.listdir(run / "tables")
        with pytest.raises(PermissionError):
            os.listdir(run / "vault")
        with pytest.raises(SystemExit):
            D.build_hook_tables(run, b, "# rb", RULE_IDS)
        with pytest.raises(PermissionError):
            os.listdir(run / "tables")
    finally:
        D.unseal(run)


@needs_user
def test_full_hook_flow(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True, hook=True)
    run = Path(res["run"])
    try:
        b = Path(res["briefer"])
        (b / "brief_of_reel.json").write_text(json.dumps(BRIEF))
        hook = D.build_hook_tables(run, b, "# rb", RULE_IDS)
        write_guesses(res["tables"] + hook)
        assert D.lock(run) == []
    finally:
        D.unseal(run)
    assert (run / "rounds" / "round_0" / "lock.json").exists()
    judges = D.reveal(run)
    assert len(judges) == 6
    j0 = run / "rounds" / "round_0" / "judge"
    assert judges[0] == j0
    book_seen = [Path(t["path"]) / "seen.md" for t in hook if t["guesser"] == "book"][0]
    assert (j0 / "seen.md").read_text() == book_seen.read_text()
    assert "0:00 to 0:03" in (j0 / "actual.md").read_text()
    assert {p.name for p in j0.iterdir() if p.name.startswith("actual_")} == {
        "actual_0m00s.jpg", "actual_0m01s.jpg", "actual_0m02s.jpg"}
    assert not [p for p in j0.iterdir() if p.name.startswith("shot_")]


@needs_user
def test_add_on_flow(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True, hook=False)
    run = Path(res["run"])
    assert res["briefer"] is None
    try:
        write_guesses(res["tables"])
        assert D.lock(run) == []
    finally:
        D.unseal(run)
    D.reveal(run)
    j1 = run / "rounds" / "round_1" / "judge"
    for n in ("verdict_1.json", "brief.md", "audit.json"):
        (j1 / n).write_text("keep " + n)
    lock1 = (run / "rounds" / "round_1" / "lock.json").read_bytes()
    try:
        b = D.add_hook_round(run)
        D.seal(run)
        (b / "brief_of_reel.json").write_text(json.dumps(BRIEF))
        hook = D.build_hook_tables(run, b, "# rb", RULE_IDS)
        if os.geteuid() != 0:   # earlier rounds' judge folders are sealed too while the hook is guessed
            with pytest.raises(PermissionError):
                os.listdir(run / "rounds")
        assert "rounds: sealed" in D._status_one(run)
        write_guesses(hook)
        assert D.lock(run) == []
    finally:
        D.unseal(run)
    assert (run / "rounds" / "round_1" / "lock.json").read_bytes() == lock1
    assert (run / "rounds" / "round_0" / "lock.json").exists()
    D.reveal(run)
    for n in ("verdict_1.json", "brief.md", "audit.json"):
        assert (j1 / n).read_text() == "keep " + n
    assert (run / "rounds" / "round_0" / "judge" / "actual.md").exists()


@needs_user
def test_lock_ignores_briefer_and_reveal_needs_round0(tmp_path):
    bd, res = do_deal(tmp_path, seal_it=True, hook=True)
    run = Path(res["run"])
    try:
        write_guesses(res["tables"])
        assert D.lock(run) == []
    finally:
        D.unseal(run)
    with pytest.raises(SystemExit, match="round 0"):
        D.reveal(run)
