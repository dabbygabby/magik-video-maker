import json
from pathlib import Path

import pytest

from reelgen import job as jobmod
from reelgen.stages import s1_select as s1
from reelgen.transcript import load_transcript, sentences

ROOT = Path(__file__).resolve().parents[1]


def seg(s, e, t):
    return {"start": s, "end": e, "text": t}


def test_interpolation():
    out = sentences([seg(0, 10, "abcdefghij.")])
    assert len(out) == 1
    assert out[0]["start"] == 0
    assert out[0]["end"] == pytest.approx(10.0)
    out = sentences([seg(0, 10, "aaaa. bbbb.")])  # 11 chars
    assert out[1]["start"] == pytest.approx(6 / 11 * 10)


def test_overlap_clamped():
    out = sentences([seg(0, 10, "ab cd"), seg(4, 8, "ef.")])
    assert out[0]["text"] == "ab cd ef."
    # first cue's chars squeezed into 0..4
    segs = [seg(0, 10, "ab।"), seg(4, 8, "cd।")]
    s = sentences(segs)
    assert s[0]["end"] <= 4.0 + 1e-9
    assert s[1]["start"] >= 4.0


@pytest.mark.parametrize("d", ["।", "॥", "?", "!", "."])
def test_split_delims(d):
    out = sentences([seg(0, 4, f"one{d} two{d} three")])
    assert [x["text"] for x in out] == [f"one{d}", f"two{d}", "three"]
    assert [x["i"] for x in out] == [0, 1, 2]


def test_decimal_not_split():
    out = sentences([seg(0, 4, "it cost 1.5 lakh. ok")])
    assert [x["text"] for x in out] == ["it cost 1.5 lakh.", "ok"]


def test_sound_tag_own_sentence():
    out = sentences([seg(0, 6, "वो चिल्लाया [चीखने की आवाज़] फिर भागा।")])
    assert [x["text"] for x in out] == ["वो चिल्लाया", "[चीखने की आवाज़]", "फिर भागा।"]


def test_sentence_spans_cues():
    out = sentences([seg(0, 2, "कौन है? सामने"), seg(1.5, 4, "आ।")])
    assert out[1]["text"] == "सामने आ।"
    assert out[1]["end"] == pytest.approx(4.0)


def test_real_file():
    segs = load_transcript(ROOT / "input" / "captions.srt")
    out = sentences(segs)
    assert out[0]["text"].startswith("कौन है?")
    assert out[0]["text"] == "कौन है?"
    assert out[0]["start"] == pytest.approx(0.08, abs=0.05)
    assert len(out) > 200
    starts = [s["start"] for s in out]
    assert starts == sorted(starts)
    assert all(s["end"] >= s["start"] for s in out)


SENTS = [{"i": i, "start": i * 4.0, "end": i * 4.0 + 3.5, "text": "x"} for i in range(20)]


def test_validator_messages():
    v = s1.make_validator(SENTS, 26, 34)
    v({"start_sentence": 0, "end_sentence": 7})  # 31.5 s ok
    with pytest.raises(ValueError, match="between #0 and #19"):
        v({"start_sentence": 0, "end_sentence": 25})
    with pytest.raises(ValueError, match="before"):
        v({"start_sentence": 5, "end_sentence": 3})
    with pytest.raises(ValueError, match=r"#0–#5 runs 23\.5 s.*add sentences at the end or start one earlier"):
        v({"start_sentence": 0, "end_sentence": 5})
    with pytest.raises(ValueError, match=r"runs 39\.5 s.*drop sentences"):
        v({"start_sentence": 0, "end_sentence": 9})


def test_snap_pure():
    # start estimate 10.0; silence 9.5-10.4 contains it -> 10.4-0.05
    v, info = s1.snap_start(10.0, [(9.5, 10.4), (14, 15)])
    assert v == pytest.approx(10.35) and info["snapped"]
    # nearest wins
    v, _ = s1.snap_start(10.0, [(10.9, 11.0), (8.9, 9.2)])
    assert v == pytest.approx(9.15)
    v, info = s1.snap_end(40.0, [(40.3, 40.9), (38.0, 38.2)])
    assert v == pytest.approx(40.4) and info["silence"] == [40.3, 40.9]
    # out of range -> keep estimate
    v, info = s1.snap_start(10.0, [(20, 21)])
    assert v == 10.0 and info["snapped"] is False
    v, info = s1.snap_end(40.0, [])
    assert v == 40.0 and info["snapped"] is False


def test_snap_cuts_fallback():
    s, e, snap = s1.snap_cuts(10, 40, [(9.9, 10.5)], [(39.9, 40.2)], 26, 34)
    assert (s, e) == (pytest.approx(10.45), pytest.approx(40.0))
    assert snap["start"]["snapped"] and snap["end"]["snapped"]
    # snapped result would be too long -> estimates kept
    s, e, snap = s1.snap_cuts(10, 36, [(10.0, 12.0)], [(36.0, 36.2)], 26, 26)
    assert (s, e) == (10, 36) and not snap["start"]["snapped"]


def test_parse_silences():
    err = "silence_start: 0.5\nsilence_end: 0.9 | silence_duration: 0.4\nsilence_start: 3.5\n"
    assert s1.parse_silences(err, 100, 104) == [(100.5, 100.9), (103.5, 104)]


class StubLLM:
    def __init__(self, cfg, d):
        pass

    def ask(self, name, vars_, *, schema, validate, **kw):
        assert name == "s1_select" and "#0 [" in vars_["sentences"]
        d = {"start_sentence": 1, "end_sentence": 8, "title": "Lucknow Horror",
             "hook": "Kaun hai?", "reason": "strong"}
        validate(d)
        return d


def test_run_auto_stubbed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(jobmod, "WORK", tmp_path)
    monkeypatch.setattr(s1.media, "duration", lambda p: 1300.0)
    monkeypatch.setattr(s1, "detect_silences", lambda v, c, rng=1.2: [(c - 0.3, c + 0.2)])
    import reelgen.llm as llm
    monkeypatch.setattr(llm, "LLM", StubLLM)
    srt = tmp_path / "t.srt"
    lines = []
    for i in range(40):
        t0, t1 = i * 4, i * 4 + 4
        f = lambda t: f"00:{int(t // 60):02d}:{int(t % 60):02d},000"
        lines.append(f"{i + 1}\n{f(t0)} --> {f(t1)}\nवाक्य {i} है।\n")
    srt.write_text("\n".join(lines), encoding="utf-8")
    job = jobmod.Job(id="stub", video=str(tmp_path / "v.mp4"), transcript=str(srt), auto=True)
    s1.run(job, {"model_default": "m", "target_duration": 30, "select_min": 26, "select_max": 34})
    d = json.loads((tmp_path / "stub" / "select.json").read_text())
    assert d["mode"] == "auto" and d["sentences"] == [1, 8]
    assert 26 <= d["duration"] <= 35 and d["part_label"] == "PART 1"
    assert d["snap"]["start"]["snapped"] and d["segments"]
    assert (tmp_path / "stub" / "transcript.json").exists()
    assert "auto: #1–#8" in capsys.readouterr().out


def test_select_window():
    assert s1.select_window({"target_duration": 30, "select_min": 26, "select_max": 34}, 30) == (26, 34)
    assert s1.select_window({"target_duration": 30}, 180) == (162, 198)


def test_validator_uses_derived_window():
    lo, hi = s1.select_window({"target_duration": 30}, 180)
    sents = [{"i": i, "start": i * 10.0, "end": i * 10.0 + 9.0, "text": "x"} for i in range(40)]
    v = s1.make_validator(sents, lo, hi)
    v({"start_sentence": 0, "end_sentence": 17})  # 179 s
    with pytest.raises(ValueError, match="minimum 162 s"):
        v({"start_sentence": 0, "end_sentence": 10})
    with pytest.raises(ValueError, match="maximum 198 s"):
        v({"start_sentence": 0, "end_sentence": 20})
