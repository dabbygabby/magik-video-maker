import base64
import io
import json
import re
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compare_judges  # noqa: E402
import jev_judge  # noqa: E402
from jev_judge import JevError  # noqa: E402


def w(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


def jpg(path: Path, size) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 80, 40)).save(path, "JPEG")


def cand(conf, said, ends=False):
    return {"confidence": conf, "said": said, "job": "list_item", "job_note": "n", "shown": "a face",
            "on_screen_text": "TXT", "change": "cut", "ends": ends}


CLAIM_TEXT = ["UNIQUE-CLAIM-ONE", "UNIQUE-CLAIM-TWO"]


def opus_v1(a_n, b_n):
    row = {"job": 2, "shape": 1, "picture": 3, "topic": 0, "ends_right": True, "note": "opus note"}
    return {"actual": {"job": "hook", "summary": "s"}, "A": [dict(row) for _ in range(a_n)],
            "B": [dict(row) for _ in range(b_n)], "both_missed": [], "only_A_got": [], "only_B_got": []}


def opus_v2():
    return {"claims": [{"id": "E01", "inverted": False, "came_true": "yes", "twin_had_it": True, "why": "w"},
                       {"id": "E02", "inverted": False, "came_true": "no", "twin_had_it": False, "why": "w"}]}


def make_round(run: Path, k: int, ab: dict, sizes):
    d = run / "rounds" / f"round_{k}"
    j = d / "judge"
    w(d / "ab.json", ab)
    guess_a = {"candidates": [cand(60, "a one", False), cand(40, "a two", False)]}
    guess_b = {"candidates": [cand(100, "b one", False)]}
    w(j / "guess_A.json", guess_a)
    w(j / "guess_B.json", guess_b)
    book, twin = (guess_a, guess_b) if ab["A"] == "book" else (guess_b, guess_a)
    w(d / "guess_book.json", book)
    w(d / "guess_twin.json", twin)
    w(j / "claims.json", {"claims": [{"id": "E01", "rule": "rule one", "claim": CLAIM_TEXT[0]},
                                     {"id": "E02", "rule": "rule two", "claim": CLAIM_TEXT[1]}],
                          "other_guessers_top_guess": cand(50, "other")})
    w(j / "seen.md", "# What you have seen\nSaid: \"hello there\"\n")
    w(j / "actual.md", "# What really came next\n\nSaid: \"the real words here\"\nThe video continued.\n")
    for s in (3, 4, 5, 6, 7):
        jpg(j / f"shot_0m{s:02d}s.jpg", sizes[0])
    for s in (9, 10, 11):
        jpg(j / f"actual_0m{s:02d}s.jpg", sizes[1])
    w(j / "verdict_1.json", opus_v1(len(guess_a["candidates"]), len(guess_b["candidates"])))
    w(j / "verdict_2.json", opus_v2())
    return d


@pytest.fixture
def run(tmp_path):
    r = tmp_path / "runs" / "reel-x"
    w(r / "vault" / "reel.json", {"id": "reel-x", "rounds": [
        {"round": 0, "predict": 0, "sees": [], "t0": 0.0, "t1": 3.0, "hook": True},
        {"round": 1, "predict": 1, "sees": [0], "t0": 3.0, "t1": 6.0}]})
    w(r / "vault" / "pieces.json", {"pieces": [{"i": 0, "ends_reel": False}, {"i": 1, "ends_reel": True}]})
    make_round(r, 0, {"A": "book", "B": "twin"}, [(720, 1280), (1080, 1920)])
    make_round(r, 1, {"A": "twin", "B": "book"}, [(1080, 1920), (720, 1280)])
    w(tmp_path / "rulebook.json", {"version": 1, "updated": "2026-11-21", "reels": [], "entries": [
        {"id": "E01", "statement": "belief one", "born_from": None},
        {"id": "E02", "statement": "belief two", "born_from": "reel-x"}]})
    return r


class Fake:
    """Stands in for jev_judge.POST: checks every request and answers deterministically."""

    def __init__(self, drop=None, fail_first=0):
        self.bodies = []
        self.drop = drop
        self.fail_first = fail_first

    def __call__(self, body, timeout=120):
        if self.fail_first > 0:
            self.fail_first -= 1
            raise JevError("Jev returned 429: slow down", status=429, retryable=True)
        self.bodies.append(body)
        assert set(body) == {"model", "state", "questions", "assets"}
        assert body["model"] == "jev-latest"
        blob = json.dumps(body["state"])
        for ref, asset in body["assets"].items():
            assert ref in blob, "asset not referenced in state"
            assert asset["type"] == "image" and asset["format"] == "jpg"
            assert "\n" not in asset["data_base64"] and not asset["data_base64"].startswith("data:")
            with Image.open(io.BytesIO(base64.b64decode(asset["data_base64"]))) as im:
                assert max(im.size) <= 960 and min(im.size) >= 280
        answers = {}
        for qid, q in body["questions"].items():
            assert q["instructions"]
            if q["type"] == "score":
                assert len(q["criteria"]) == 4
                answers[qid] = {"type": "score", "score": 2.0, "confidence": 0.5, "probabilities": {}}
            elif q["type"] == "choice":
                first = next(iter(q["criteria"]))
                answers[qid] = {"type": "choice", "choice": first, "confidence": 0.5,
                                "probabilities": {first: 0.9}}
            else:
                answers[qid] = {"type": "noul", "noul": 0.8}
        if self.drop:
            answers.pop(self.drop, None)
        return {"model": "jev-1.14.0", "answers": answers, "usage": {"input_tokens": 1000, "output_tokens": 5}}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(jev_judge.time, "sleep", lambda s: None)


def test_image_asset_sizes(tmp_path):
    big, small = tmp_path / "big.jpg", tmp_path / "small.jpg"
    jpg(big, (1080, 1920))
    jpg(small, (300, 500))
    ref, asset = jev_judge.image_asset(big)
    assert re.match(r"^[0-9a-f]{8}-big$", ref)
    with Image.open(io.BytesIO(base64.b64decode(asset["data_base64"]))) as im:
        assert im.size == (540, 960)
    _, asset2 = jev_judge.image_asset(small)
    with Image.open(io.BytesIO(base64.b64decode(asset2["data_base64"]))) as im:
        assert im.size[0] >= 280 and im.size == (300, 500)


def test_judge_round_writes_verdicts(run, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(jev_judge, "POST", fake)
    res0 = jev_judge.judge_round(run / "rounds" / "round_0", hook=True, ended=False)
    res1 = jev_judge.judge_round(run / "rounds" / "round_1", hook=False, ended=True)
    assert res0["usage_tokens"] == 2000 and res0["model"] == "jev-1.14.0"
    out = run / "rounds" / "round_0" / "judge" / "jev"
    v1 = json.loads((out / "verdict_1.json").read_text())
    v2 = json.loads((out / "verdict_2.json").read_text())
    assert len(v1["A"]) == 2 and len(v1["B"]) == 1
    assert v1["A"][0] == {"job": 2.0, "shape": 2.0, "picture": 2.0, "topic": 2.0, "ends_right": True, "note": "Jev"}
    assert v1["actual"]["summary"] == 'Said: "the real words here"'
    assert v1["actual"]["job"] == "hook"
    assert v1["judge"] == "jev-1.14.0" and v1["probabilities"]["actual_job"]
    assert [c["id"] for c in v2["claims"]] == ["E01", "E02"]
    c0 = v2["claims"][0]
    assert c0["came_true"] == "yes" and c0["twin_had_it"] is True and c0["inverted"] is True
    assert c0["why"].startswith("Jev: yes 0.90")
    v1b = json.loads((run / "rounds" / "round_1" / "judge" / "jev" / "verdict_1.json").read_text())
    assert v1b["A"][0]["ends_right"] is False and res1["requests"] == 2  # ended=True, candidates said ends False
    # request 1 (scores) never sees the claims; the hook round uses the hook wording
    first = fake.bodies[0]
    assert CLAIM_TEXT[0] not in json.dumps(first) and "rule one" not in json.dumps(first)
    assert "opening device" in first["questions"]["actual_job"]["instructions"]
    assert first["state"]["before"]["last_frames"] == []
    assert first["state"]["before"]["text"].startswith("The players had not seen the reel.")
    assert "confidence" not in first["state"]["guesses"]["A1"] and set(first["state"]["guesses"]) == {"A1", "A2", "B1"}
    assert CLAIM_TEXT[0] in json.dumps(fake.bodies[1]["state"])
    normal = fake.bodies[2]
    assert len(normal["state"]["before"]["last_frames"]) == 3
    assert normal["state"]["before"]["last_frames"][0]["time"] == "0:05"
    assert "opening device" not in normal["questions"]["actual_job"]["instructions"]


def test_missing_answer_raises_and_429_is_retried(run, monkeypatch):
    monkeypatch.setattr(jev_judge, "POST", Fake(drop="A1_shape"))
    with pytest.raises(JevError, match="A1_shape"):
        jev_judge.judge_round(run / "rounds" / "round_0", hook=True, ended=False)
    flaky = Fake(fail_first=1)
    monkeypatch.setattr(jev_judge, "POST", flaky)
    res = jev_judge.judge_round(run / "rounds" / "round_0", hook=True, ended=False)
    assert res["requests"] == 2 and flaky.fail_first == 0
    # a non-retryable error is not retried
    def bad(body, timeout=120):
        raise JevError("Jev returned 400: bad", status=400, retryable=False)
    monkeypatch.setattr(jev_judge, "POST", bad)
    with pytest.raises(JevError, match="400"):
        jev_judge._call({})


def test_judge_reel_skips_done_and_compare(run, tmp_path, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(jev_judge, "POST", fake)
    results = jev_judge.judge_reel(run, workers=2)
    assert [r["round"] for r in results] == [0, 1] and len(fake.bodies) == 4
    usage = json.loads((run / "judge_jev_usage.json").read_text())
    assert usage["input_tokens"] == 4000 and usage["requests"] == 4 and usage["model"] == "jev-1.14.0"
    again = jev_judge.judge_reel(run, workers=2)
    assert all(r.get("skipped") for r in again) and len(fake.bodies) == 4

    # make the other judge identical to Opus: gaps 0, every claim agrees
    for k in (0, 1):
        j = run / "rounds" / f"round_{k}" / "judge"
        v1 = json.loads((j / "verdict_1.json").read_text())
        v1.update({"judge": "same", "probabilities": {}})
        w(j / "jev" / "verdict_1.json", v1)
        v2 = json.loads((j / "verdict_2.json").read_text())
        for c in v2["claims"]:
            c["p_true"] = {"yes": 1.0}
        w(j / "jev" / "verdict_2.json", v2)
    r = compare_judges.compare(run, "jev", rulebook_path=tmp_path / "rulebook.json")
    assert r["rounds_compared"] == 2
    assert r["layers"]["all"]["average_gap"] == 0 and r["layers"]["all"]["within_half"] == 1.0
    assert r["layers"]["all"]["pairs"] == 2 * 3 * 4  # 2 rounds x 3 candidates x 4 layers
    assert r["claims"]["count"] == 4 and r["claims"]["came_true_same"] == 4 and r["claims"]["other_same"] == 4
    assert r["claims"]["not_counted"] == ["E02"] and r["claims"]["result_counted"] == 2
    assert r["claims"]["result_same"] == 2 and r["claims"]["disagreements"] == []
    assert r["same_sign_rounds"] == 2 and r["game"]["opus"] == r["game"]["jev"]
    assert r["game"]["opus"]["hook_lead"] is not None
    assert r["cost"] == pytest.approx(4000 / 1e6 * 0.042, abs=1e-4)
    (run / "judge_compare.md").write_text(compare_judges.render(r), encoding="utf-8")
    assert compare_judges.main(["reel-x", "--runs", str(run.parent)]) == 0
    assert (run / "judge_compare.json").exists()
    assert "# reel-x: Opus judge against Jev" in (run / "judge_compare.md").read_text()
