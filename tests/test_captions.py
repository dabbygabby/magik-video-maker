import json
import shutil
import wave

import pytest

from reelgen.captions import SENTENCE_END, display_text, group_captions
from reelgen.config import ROOT, load_config
from reelgen.hello import build_hello, mouth_keys
from reelgen.job import Job


def W(w, s, e):
    return {"w": w, "start": s, "end": e}


def seq(words, step=0.2, dur=0.15):
    return [W(w, round(i * step, 3), round(i * step + dur, 3)) for i, w in enumerate(words)]


def test_display_text():
    assert display_text(["Papa", "hans.", "diye,", "ho।", "ok॥"]) == "Papa hans diye ho ok"
    assert display_text(["kaun", "hai?", "aa!"]) == "kaun hai? aa!"


def test_max_words():
    g = group_captions(seq(list("abcdefghij")), max_words=4, max_chars=99)
    assert [len(x["words"]) for x in g] == [4, 4, 2]
    assert g[0]["id"] == "cap-0" and g[2]["id"] == "cap-2"


def test_max_chars_and_long_word():
    g = group_captions(seq(["hello", "world", "again", "x"]), max_chars=11)
    assert [x["text"] for x in g] == ["hello world", "again x"]
    g = group_captions(seq(["a", "supercalifragilistic", "b"]), max_chars=10)
    assert [x["text"] for x in g] == ["a", "supercalifragilistic", "b"]


def test_pause_break():
    ws = [W("a", 0, 0.2), W("b", 0.3, 0.5), W("c", 0.7, 0.9)]  # gap .1 then .2
    g = group_captions(ws, pause=0.15)
    assert [x["text"] for x in g] == ["a b", "c"]


@pytest.mark.parametrize("end", [".", "?", "!", "।", "॥", "…"])
def test_sentence_end_break(end):
    assert end in SENTENCE_END
    g = group_captions(seq(["a" + end, "b", "c"], step=0.16, dur=0.15))
    assert [x["text"] for x in g][0].startswith("a") and len(g) == 2 and g[1]["text"] == "b c"


def test_comma_rule():
    g = group_captions(seq(["a,", "b", "c"], step=0.16, dur=0.15))
    assert len(g) == 1  # only one word before the comma: no break
    g = group_captions(seq(["a", "b,", "c"], step=0.16, dur=0.15))
    assert [x["text"] for x in g] == ["a b", "c"]


def test_hold_and_clamp():
    g = group_captions([W("a", 0, 1), W("b", 2, 3)], hold=0.25)
    assert g[0]["end"] == 1.25  # held
    g = group_captions([W("a", 0, 1), W("b", 1.1, 2)], pause=0.05, hold=0.25)
    assert g[0]["end"] == 1.1  # clamped to next start
    assert g[1]["end"] == 2.25


def test_min_dur():
    g = group_captions([W("a", 0, 0.05), W("b", 5, 5.05)], hold=0.1, min_dur=0.35)
    assert g[0]["end"] == 0.35
    g = group_captions([W("a", 0, 0.05), W("b", 0.2, 0.3)], pause=0.1, hold=0.1, min_dur=0.35)
    assert g[0]["end"] == 0.2  # never past next start


def test_no_overlap():
    ws = seq([f"w{i}" for i in range(40)], step=0.17, dur=0.16)
    g = group_captions(ws)
    for a, b in zip(g, g[1:]):
        assert a["end"] <= b["start"]
        assert a["start"] < a["end"]


def test_mouth_thresholds_and_change_only():
    vals = [0.0, 0.1, 0.2, 0.3, 0.5, 0.9, 0.05, 0.05]
    k = mouth_keys(vals, 10, min_hold=1)
    assert k == [[0.0, 0], [0.2, 1], [0.4, 2], [0.6, 0]]
    assert k[0][0] == 0


def test_mouth_min_hold():
    vals = [0.0, 0.0, 0.0, 0.3, 0.0, 0.0, 0.0]  # 1-frame blip
    assert mouth_keys(vals, 10, min_hold=2) == [[0.0, 0]]
    vals = [0.0, 0.0, 0.3, 0.3, 0.0, 0.0]
    assert mouth_keys(vals, 10, min_hold=2) == [[0.0, 0], [0.2, 1], [0.4, 0]]
    assert mouth_keys([0.3], 10)[0] == [0.0, 1]


@pytest.fixture
def fake_job():
    jid = "pytest-hello"
    d = ROOT / "work" / jid
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    (d / "select.json").write_text(json.dumps({"title": "Test Title  extra", "part_label": "PART 1"}))
    words = [W("Hello", 0.3, 0.6), W("world.", 0.7, 1.0), W("Aur", 2.0, 2.3), W("kuch", 2.4, 2.8)]
    (d / "words.json").write_text(json.dumps({"script": "roman", "words": words, "sentences": []}))
    (d / "envelope.json").write_text(json.dumps({"fps": 30, "frames": 90, "duration": 3.0, "values": [0.0, 0.3, 0.7] * 30}))
    with wave.open(str(d / "audio.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 24000)
    Job(id=jid).save()
    yield Job.load(jid)
    shutil.rmtree(d, ignore_errors=True)


def test_build_hello(fake_job):
    out = build_hello(fake_job, load_config())
    html = (out / "index.html").read_text()
    assert 'window.__timelines["main"] = tl' in html
    assert 'data-duration="3.0"' in html
    assert "Math.random(" not in html
    assert "http" not in html
    assert "TEST TITLE · PART 1" in html
    for g in group_captions(json.loads((fake_job.dir / "words.json").read_text())["words"]):
        assert f'id="{g["id"]}"' in html
    assert (out / "assets/audio.wav").exists() and (out / "assets/vendor/gsap.min.js").exists()
