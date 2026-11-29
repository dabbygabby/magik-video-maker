import json
import shutil
import subprocess
import time

import pytest

from reelgen import analysts as A
from reelgen.llm import LLM


def good(kind, duration=15):
    details = {
        "hook": {"first_frame": "ff", "first_words": "SECRET OPENING WORDS", "card": "SECRET CARD", "first_sound": "s",
                 "moments": [{"t": 0.5, "viewer_thinks": "a"}, {"t": 1.5, "viewer_thinks": "b"}],
                 "mechanism": "m", "question_planted": "q", "promise": "p", "payoff_at": None, "hook_type": "scene"},
        "script": {"beats": [{"t0": 0, "t1": 5, "role": "hook", "move": "x"}],
                   "setups": [{"setup_t": 1, "payoff_t": 6, "what": "w"}], "turns": [{"t": 3, "how": "h"}],
                   "rhythm": "r", "register": "g",
                   "carrying_lines": [{"t": 2, "line": "SECRET CARRYING LINE", "why": "y"}],
                   "dips": [{"t": 8, "risk": "r", "save": "s"}]},
        "cta": {"ending_type": "loop", "ending": "e", "ask_kind": "none", "ask": "a",
                "comment_drivers": [{"why": "praise", "share": 0.5, "trigger": "t"}], "share_trigger": "s",
                "loop": "l", "follow_reason": "f"},
        "composition": {"shots": [{"t0": 0, "t1": 2, "size": "close", "subject": "s", "move": "m"}], "cut_rhythm": "c",
                        "opening": "o", "text_on_screen": [{"t0": 0, "t1": 1, "text": "SECRET SCREEN TEXT",
                                                             "place": "top", "style": "bold"}],
                        "faces": "f", "palette": "p", "characters": "c", "sound": "s", "sync": "y"},
    }[kind]
    return {"summary": "sum", "findings": [{"t0": 0, "t1": 1, "what": "w", "why": "y"}],
            "recipe": ["a", "b", "c"], "must_keep": ["a", "b"], "free_to_change": ["a", "b"], "risks": ["a"],
            "lessons": [{"text": "t", "evidence": "e"}] * 2,
            "checklist": [{"id": f"{kind[0]}{i}", "question": f"q{i}", "weight": 2} for i in range(1, 5)],
            "details": details}


def test_schemas_valid_and_keys():
    for k, s in A.SCHEMAS.items():
        json.dumps(s)
        assert set(s["required"]) == {"summary", "findings", "recipe", "must_keep", "free_to_change", "risks",
                                      "lessons", "checklist", "details"}
        assert set(s["properties"]["details"]["required"]) == set(good(k)["details"])


def test_validate():
    for k in A.KINDS:
        A.validate(k, good(k), 15)
    d = good("script"); d["recipe"] = ["a"]
    with pytest.raises(ValueError, match="recipe"):
        A.validate("script", d, 15)
    d = good("script"); d["checklist"][1]["id"] = d["checklist"][0]["id"]
    with pytest.raises(ValueError, match="unique"):
        A.validate("script", d, 15)
    d = good("script"); d["checklist"][0]["weight"] = 5
    with pytest.raises(ValueError, match="weight"):
        A.validate("script", d, 15)
    d = good("cta"); d["details"]["comment_drivers"] = d["details"]["comment_drivers"]; d["findings"][0]["t1"] = 99
    with pytest.raises(ValueError, match="outside"):
        A.validate("cta", d, 15)
    d = good("hook"); d["details"]["moments"] = d["details"]["moments"][:1]
    with pytest.raises(ValueError, match="moments"):
        A.validate("hook", d, 15)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_make_sheets(tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=15:size=320x568:rate=30",
                    "-pix_fmt", "yuv420p", str(v)], check=True)
    s = A.make_sheets(v, tmp_path / "an", 15)
    for k in ("sheet_hook", "sheet_open", "sheet_end"):
        assert s[k].is_file()
    assert s["seconds"] and all(p.is_file() for p in s["seconds"])
    mt = s["sheet_hook"].stat().st_mtime_ns
    A.make_sheets(v, tmp_path / "an", 15)
    assert s["sheet_hook"].stat().st_mtime_ns == mt
    assert len(A.IMAGES_FOR("composition", s)) <= 7


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "make_sheets", lambda v, d, dur, force=False: {
        "sheet_hook": d / "h.jpg", "sheet_open": d / "o.jpg", "sheet_end": d / "e.jpg", "seconds": [d / "s1.jpg"]})
    monkeypatch.setattr(A, "measure", lambda *a, **k: {"errors": {}})
    calls = []
    fail = set()

    def ask(self, name, variables, **kw):
        kind = name.replace("analyst_", "")
        calls.append(kind)
        time.sleep(0.2)
        if kind in fail:
            raise RuntimeError("boom")
        assert {"meta", "whose", "transcript", "words", "measures", "comments", "kind_brief"} <= set(variables)
        return good(kind)

    monkeypatch.setattr(LLM, "ask", ask)
    return calls, fail


def run(tmp_path, **kw):
    cfg = {"model_default": "m"}
    return A.analyse_video(tmp_path / "v.mp4", [], [{"w": "hi", "start": 0.1, "end": 0.3}], {"duration": 15},
                           tmp_path / "an", cfg, subject="yt-x", step=lambda s: None, **kw)


def test_analyse_video(tmp_path, fake):
    calls, fail = fake
    t = time.time()
    out = run(tmp_path)
    assert time.time() - t < 0.7  # parallel
    assert set(out) == set(A.KINDS)
    d = json.loads((tmp_path / "an" / "hook.json").read_text())
    assert list(d)[:3] == ["kind", "subject", "whose"] and d["subject"] == "yt-x" and d["read_by"]
    run(tmp_path)
    assert len(calls) == 4  # skipped
    run(tmp_path, force=True)
    assert len(calls) == 8


def test_analyse_failure_keeps_others(tmp_path, fake):
    calls, fail = fake
    fail.add("cta")
    with pytest.raises(RuntimeError, match="cta"):
        run(tmp_path)
    assert (tmp_path / "an" / "hook.json").is_file() and not (tmp_path / "an" / "cta.json").exists()


def analyses():
    return {k: {**good(k), "kind": k, "subject": "s", "whose": "winner"} for k in A.KINDS}


def test_texts():
    an = analyses()
    w = A.writer_text(an)
    for bad in ("SECRET OPENING", "SECRET CARD", "SECRET CARRYING", "SECRET SCREEN"):
        assert bad not in w
    assert "### Hook" in w and "bold" in w
    g = A.grader_text(an["script"])
    assert "[s1]" in g and "SECRET CARRYING LINE" in g and "must not reuse" in g
    assert "SECRET OPENING" in A.grader_text(an["hook"])
    assert "Recipe" in A.reader_text(an)
    assert "worked" in A.whose_text("winner", {"views": 5000}, {"views_vs_usual": 20}) 
    assert "OUR reel" in A.whose_text("ours", {}, None, "T")
    assert A.words_text([{"w": "a", "start": 0.4, "end": 0.7}, {"w": "z", "start": 20, "end": 21},
                         {"text": "s", "type": "spacing", "start": 1, "end": 2}]) == "0.40-0.70 a"


def test_grade(fake, tmp_path, monkeypatch):
    an = analyses()
    assert A.grade("hook", "d", {}, "", "", "", {"model_default": "m"}, tmp_path) is None
    seen = {}

    def ask(self, name, variables, **kw):
        res = seen["res"]
        kw["validate"](res)
        return res

    monkeypatch.setattr(LLM, "ask", ask)
    cfg = {"model_default": "m"}
    seen["res"] = {"score": 6, "checks": [{"id": "zz9", "pass": True, "note": ""}], "fixes": [], "verdict": "v"}
    with pytest.raises(ValueError, match="zz9"):
        A.grade("hook", "d", an, "", "s", "l", cfg, tmp_path)
    seen["res"] = {"score": 4, "checks": [{"id": "h1", "pass": False, "note": "n"}, {"id": "L:x", "pass": True, "note": ""}],
                   "fixes": [{"where": "w", "problem": "p", "fix": "f"}], "verdict": "weak"}
    g = A.grade("hook", "d", an, "", "s", "l", cfg, tmp_path)
    assert g["kind"] == "hook"
    gs = A.grade_all({"hook": "d", "cta": "d"}, {"hook": an["hook"]}, {}, "s", "l", cfg, tmp_path)
    assert set(gs) == {"hook"}
    assert not A.passed(gs, cfg) and A.passed({}, cfg) and A.passed(gs, {"analyst_pass": 4})
    gs["script"] = {**g, "kind": "script", "score": 9, "fixes": [], "checks": []}
    txt = A.notes_text(gs)
    assert txt.index("Hook") < txt.index("Script") and "w: p → f" in txt and "[h1]" in txt
    assert A.mean_score(gs) == 6.5 and A.mean_score({}) is None


def test_finder_lookup(tmp_path, monkeypatch):
    f = tmp_path / "chan"
    f.mkdir()
    (f / "candidates.json").write_text(json.dumps({"candidates": [
        {"video_id": "abc123", "url": "https://youtube.com/shorts/abc123", "views": 10, "usual_views": 2,
         "views_vs_usual": 5.0, "creator_name": "C"}]}))
    monkeypatch.setattr(A, "FINDER_ROOT", tmp_path)
    assert A.finder_lookup("yt-abc123") == {"views": 10, "usual_views": 2, "views_vs_usual": 5.0, "creator_name": "C"}
    assert A.finder_lookup("https://youtube.com/shorts/abc123")["views"] == 10
    assert A.finder_lookup("yt-nope") is None
