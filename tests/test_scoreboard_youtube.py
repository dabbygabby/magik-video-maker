"""The YouTube side of the scoreboard: the Studio script, its two hand-offs and recording a read."""
import json
import shutil
import subprocess
from urllib.parse import unquote

import pytest

from reelgen.scoreboard import store, youtube

RR = "UC2eaWt5dueorwIt001gFTfQ"


@pytest.fixture()
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("REELGEN_SCOREBOARD_ROOT", str(tmp_path))
    ch = tmp_path / "library" / "channels"
    ch.mkdir(parents=True)
    (ch / "theredriverr.json").write_text(json.dumps(
        {"id": "theredriverr", "name": "The Red Riverr", "accounts": {"instagram": "theredriverr"}}))
    store.save_settings("theredriverr", {"youtube": {"channel_id": RR, "browser": "chrome"}})
    return tmp_path


def _video(**kw):
    v = {"id": "UV3GGk9agb4", "title": "Biwi saath chal rahi thi", "published_at": "2026-11-25T06:00:00Z",
         "length_s": 64, "views": 2102, "engaged_views": 1092, "likes": 17, "comments": 0, "shares": 0, "subs": 3,
         "stayed_pct": 57.29, "avg_view_s": 37.9, "avg_pct": 59.29, "curve": [100 - i * 0.5 for i in range(100)],
         "rel": [0.0] * 100}
    v.update(kw)
    return v


def _payload(**kw):
    p = {"kind": "reelgen-youtube", "v": youtube.SNIPPET_VERSION, "yt_channel_id": RR, "browser": "chrome",
         "read_at": "2026-11-26T00:00:00Z", "videos": [_video()]}
    p.update(kw)
    return p


def test_snippet_fills_its_settings_and_checks_them():
    js = youtube.snippet("http://localhost:4100")
    assert 'STUDIO = "http://localhost:4100"' in js and "EXPECT = null" in js and 'HANDOFF = "page"' in js
    js2 = youtube.snippet("http://localhost:4300", RR, handoff="chunks")
    assert f'EXPECT = "{RR}"' in js2 and "__reelgenChunk" in js2
    for bad in ("javascript:alert(1)", "localhost:4100", ""):
        with pytest.raises(ValueError):
            youtube.snippet(bad)
    with pytest.raises(ValueError):
        youtube.snippet("http://localhost:4100", "not-a-channel")
    with pytest.raises(ValueError):
        youtube.snippet("http://localhost:4100", handoff="chunks")   # chunks needs the expected channel


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_script_and_bookmark_parse_as_javascript(tmp_path):
    for i, js in enumerate([youtube.snippet("http://localhost:4100"),
                            youtube.snippet("http://localhost:4100", RR, handoff="chunks"),
                            unquote(youtube.bookmarklet("http://localhost:4100")[len("javascript:"):])]):
        f = tmp_path / f"s{i}.js"
        f.write_text(js)
        assert subprocess.run(["node", "--check", str(f)], capture_output=True).returncode == 0, js[:200]


def test_record_import_files_the_read_under_its_channel(root):
    out = youtube.record_import(_payload(browser="edge"))
    assert out["channel"] == "theredriverr" and out["videos"] == 1
    reads = store.yt_reads("theredriverr")
    assert len(reads) == 1 and reads[0]["via"] == "studio-snippet"
    v = reads[0]["videos"][0]
    assert v["views"] == 2102 and v["stayed_pct"] == 57.29 and len(v["curve"]) == 100
    assert "set to chrome" in reads[0]["notes"]                     # read in the other browser: noted, still kept


def test_record_import_refuses_bad_payloads(root):
    with pytest.raises(ValueError, match="isn't a ReelGen"):
        youtube.record_import({"kind": "other"})
    with pytest.raises(ValueError, match="out of date"):
        youtube.record_import(_payload(v=0))
    with pytest.raises(ValueError, match="isn't set on any channel"):
        youtube.record_import(_payload(yt_channel_id="UC" + "x" * 22))
    # bad videos are dropped, short curves become None
    youtube.record_import(_payload(videos=[_video(id="bad id"), _video(curve=[1, 2, 3])]))
    v = store.yt_reads("theredriverr")[-1]["videos"]
    assert len(v) == 1 and v[0]["curve"] is None


def test_chunks_rebuild_the_payload_from_tool_answers():
    text = json.dumps(_payload(yt_channel_id="EXPECTED"))
    size = 700
    parts = [text[i:i + size] for i in range(0, len(text), size)]
    answers = [f"C{i}/{len(parts)} {p}\n\nTab Context:\n- Executed on tabId: 1" for i, p in enumerate(parts)]
    data = youtube.chunks_payload(list(reversed(answers)) + ["READY 3", "chrome|studio"], RR)
    assert data["yt_channel_id"] == RR and data["videos"][0]["views"] == 2102
    assert youtube.chunks_payload(answers[:-1], RR) is None          # a missing piece: nothing
    assert youtube.chunks_payload([], RR) is None


def test_tool_texts_reads_a_stream_json_run():
    lines = [
        {"type": "system", "subtype": "init", "tools": ["Bash", "mcp__claude-in-chrome__javascript_tool"]},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "C0/1 {}"}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result",
                                                  "content": [{"type": "text", "text": "READY 1"}]}]}},
        {"type": "result", "result": "DONE"},
    ]
    tools, texts, final = youtube._tool_texts("\n".join(json.dumps(x) for x in lines) + "\nnot json")
    assert tools == ["mcp__claude-in-chrome__javascript_tool"] and texts == ["C0/1 {}", "READY 1"] and final == "DONE"


def test_refresh_needs_the_channel_settings_and_names_the_right_browser(root, monkeypatch):
    prompt = youtube.refresh_prompt("theredriverr", "http://localhost:4100")
    assert RR in prompt and "chrome|studio" in prompt and "await (async" in prompt
    store.save_settings("theredriverr", {"youtube": {"channel_id": None}})
    with pytest.raises(ValueError, match="channel id"):
        youtube.start_refresh("theredriverr")


def test_refresh_task_explains_when_chrome_tools_are_missing(root, monkeypatch):
    monkeypatch.setattr(youtube.shutil, "which", lambda _: "/usr/bin/claude")

    class Done:
        stdout = json.dumps({"type": "system", "subtype": "init", "tools": ["Bash"]})

    monkeypatch.setattr(youtube.subprocess, "run", lambda *a, **k: Done())
    with pytest.raises(store.ScoreError, match="Read it yourself"):
        youtube.run_refresh_task({"params": {"channel": "theredriverr"}}, {}, lambda _: None)


def test_refresh_task_records_the_chunks(root, monkeypatch):
    monkeypatch.setattr(youtube.shutil, "which", lambda _: "/usr/bin/claude")
    text = json.dumps(_payload(yt_channel_id="EXPECTED"))
    events = [{"type": "system", "subtype": "init", "tools": ["mcp__claude-in-chrome__javascript_tool"]},
              {"type": "user", "message": {"content": [{"type": "tool_result", "content": f"C0/1 {text}"}]}},
              {"type": "result", "result": "DONE"}]

    class Done:
        stdout = "\n".join(json.dumps(e) for e in events)

    monkeypatch.setattr(youtube.subprocess, "run", lambda *a, **k: Done())
    out = youtube.run_refresh_task({"params": {"channel": "theredriverr"}}, {}, lambda _: None)
    assert out["videos"] == 1 and store.yt_reads("theredriverr")[-1]["via"] == "claude-in-chrome"
