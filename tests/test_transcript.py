import json

import pytest

from reelgen.transcript import load_transcript, parse_time, segments_in_window


@pytest.mark.parametrize("s,exp", [
    ("252.3", 252.3), ("4:12", 252.0), ("00:04:12", 252.0), ("00:04:12.5", 252.5),
    ("00:04:12,500", 252.5), ("1:02:03", 3723.0), (7, 7.0), (1.5, 1.5),
])
def test_parse_time(s, exp):
    assert parse_time(s) == pytest.approx(exp)


@pytest.mark.parametrize("bad", ["abc", "", "1:2:3:4", "12:xx"])
def test_parse_time_errors(bad):
    with pytest.raises(ValueError):
        parse_time(bad)


def test_srt(tmp_path):
    p = tmp_path / "a.SRT"
    p.write_bytes(("﻿1\r\n00:00:01,000 --> 00:00:02,500\r\nHello <i>world</i>\r\nline two\r\n\r\n"
                   "2\r\n00:00:03.000 --> 00:00:04.000\r\n{\\an8}Tom &amp; Jerry\r\n\r\n"
                   "3\r\n00:00:05,000 --> 00:00:06,000\r\n  \r\n").encode())
    segs = load_transcript(p)
    assert segs == [
        {"start": 1.0, "end": 2.5, "text": "Hello world line two"},
        {"start": 3.0, "end": 4.0, "text": "Tom & Jerry"},
    ]


def test_vtt(tmp_path):
    p = tmp_path / "a.vtt"
    p.write_text("WEBVTT\nKind: captions\n\nNOTE a comment\nmore\n\nSTYLE\n::cue {}\n\n"
                 "cue1\n00:01.000 --> 00:02.000 align:start position:0%\nHello there\n\n"
                 "00:02.000 --> 00:03.500\nHello there\nsecond <00:00:02.500><c>line</c>\n\n"
                 "00:03.500 --> 00:04.000\nsecond line\n\n"
                 "01:00:00.000 --> 01:00:01.000\nlate\n")
    segs = load_transcript(p)
    assert [s["text"] for s in segs] == ["Hello there", "second line", "late"]
    assert segs[0]["start"] == 1.0 and segs[1]["end"] == 3.5 and segs[2]["start"] == 3600.0


def test_json_list_and_dict(tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps([{"start": "1.5", "duration": "2", "text": "a"}, {"offset": 4, "end": 5, "text": "b"}]))
    assert load_transcript(p) == [{"start": 1.5, "end": 3.5, "text": "a"}, {"start": 4.0, "end": 5.0, "text": "b"}]
    p.write_text(json.dumps({"segments": [{"start": 0, "dur": 1, "text": "x  y"}]}))
    assert load_transcript(p) == [{"start": 0.0, "end": 1.0, "text": "x y"}]
    p.write_text(json.dumps({"transcript": [{"start": 0, "end": 1, "text": "t"}]}))
    assert load_transcript(p)[0]["text"] == "t"


def test_json3(tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"events": [
        {"tStartMs": 0, "dDurationMs": 500},
        {"tStartMs": 1000, "dDurationMs": 1500, "segs": [{"utf8": "Hi "}, {"utf8": "there"}]},
        {"tStartMs": 3000, "dDurationMs": 500, "segs": [{"utf8": "\n"}]},
    ]}))
    assert load_transcript(p) == [{"start": 1.0, "end": 2.5, "text": "Hi there"}]


def test_unsupported_and_empty(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("x")
    with pytest.raises(ValueError, match="unsupported transcript format: .txt"):
        load_transcript(p)
    q = tmp_path / "e.srt"
    q.write_text("")
    with pytest.raises(ValueError, match="no captions found in e.srt"):
        load_transcript(q)


def test_segments_in_window():
    segs = [{"start": 0, "end": 2, "text": "a"}, {"start": 2, "end": 4, "text": "b"},
            {"start": 4, "end": 6, "text": "c"}]
    assert [s["text"] for s in segments_in_window(segs, 1, 4)] == ["a", "b"]
    assert [s["text"] for s in segments_in_window(segs, 2, 4)] == ["b"]
