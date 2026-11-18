import shutil
import subprocess

import pytest

from reelgen import media, render
from reelgen.config import ROOT, load_config
from reelgen.job import StageError

CFG = {"fps": 30, "width": 1080, "height": 1920, "render_preset": "fast"}


def _f(code, sev, **kw):
    return {"code": code, "severity": sev, "message": f"{code} msg", **kw}


def test_findings_lint_report():
    rep = {"ok": False, "findings": [_f("a", "error", file="index.html"), _f("b", "warning"), _f("c", "info")]}
    errs, warns = render.findings(rep)
    assert [e["code"] for e in errs] == ["a"] and errs[0]["file"] == "index.html"
    assert [w["code"] for w in warns] == ["b"]


def test_findings_check_report_sections_and_dedupe():
    lint_f = _f("x", "error", selector="#a", sourceFile="index.html")
    rep = {
        "ok": False,
        "lint": {"findings": [lint_f]},
        "runtime": {"findings": []},
        "layout": {"findings": [_f("overflow", "error", selector="#b", time=1.5)], "samples": [1]},
        "craft": {"findings": [_f("first_frame_empty", "warning", time=0)]},
        "snapshots": {"files": []},
        "saved": {"id": "x"},
    }
    errs, warns = render.findings(rep)
    assert {e["code"] for e in errs} == {"x", "overflow"}
    assert warns[0]["code"] == "first_frame_empty" and warns[0]["time"] == 0
    assert errs[0]["file"] == "index.html"
    # same finding twice is reported once
    rep["runtime"]["findings"] = [lint_f]
    assert len(render.findings(rep)[0]) == 2


def test_parse_json_skips_leading_noise():
    assert render._parse_json('noise\n{"a": {"b": 1}}\ntrailing') == {"a": {"b": 1}}
    assert render._parse_json("no json") is None


def _probe(monkeypatch, **over):
    info = {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p", "width": 1080, "height": 1920,
             "r_frame_rate": "30/1"},
            {"codec_type": "audio", "codec_name": "aac"},
        ],
        "format": {"duration": "30.0", "size": "1000"},
    }
    info.update(over)
    monkeypatch.setattr(media, "probe", lambda p: info)


def test_verify_ok(monkeypatch):
    _probe(monkeypatch)
    m = render.verify_output("x.mp4", 30.05, CFG)
    assert m["width"] == 1080 and m["fps"] == 30 and m["acodec"] == "aac"


def test_verify_lists_every_failure(monkeypatch):
    _probe(monkeypatch, streams=[{"codec_type": "video", "codec_name": "vp9", "pix_fmt": "yuv444p",
                                  "width": 720, "height": 1280, "r_frame_rate": "24/1"}],
           format={"duration": "20", "size": "1"})
    with pytest.raises(StageError) as e:
        render.verify_output("x.mp4", 30, CFG)
    msg = str(e.value)
    for needle in ("h264", "yuv420p", "1080x1920", "frame rate", "no audio stream", "duration"):
        assert needle in msg


@pytest.mark.render
def test_tiny_project_end_to_end(tmp_path):
    cfg = load_config()
    proj = tmp_path / "tiny"
    (proj / "assets/vendor").mkdir(parents=True)
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", proj / "assets/vendor/gsap.min.js")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-ar", "48000", "-ac", "1", str(proj / "assets/tone.wav")], check=True)
    (proj / "index.html").write_text("""<!doctype html>
<html lang="en"><head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<script src="assets/vendor/gsap.min.js"></script>
<style>html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#1a120c}
#box{position:absolute;left:100px;top:800px;width:200px;height:200px;background:#e0a040}</style></head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="2" data-width="1080" data-height="1920">
<audio id="voice" class="clip" src="assets/tone.wav" data-start="0" data-duration="2" data-volume="1"></audio>
<div id="box"></div>
</div>
<script>
const tl = gsap.timeline({ paused: true });
tl.fromTo("#box", {x:0}, {x:600, duration:1.9, ease:"power2.inOut"}, 0);
window.__timelines = window.__timelines || {};
window.__timelines["main"] = tl;
</script></body></html>
""")
    assert render.lint(cfg, proj)["errorCount"] == 0
    errs, _ = render.findings(render.check(cfg, proj))
    assert errs == []
    shots = render.snapshot(cfg, proj, [0.5, 1.5], tmp_path / "qa")
    assert len(shots) == 2 and all(p.stat().st_size > 0 for p in shots)
    res = render.render(cfg, proj, tmp_path / "out.mp4", quality="draft")
    m = render.verify_output(res["path"], 2.0, cfg)
    print(f"render {res['seconds']:.1f}s", m)


def test_timeouts_passed_through(monkeypatch, tmp_path):
    seen = []

    def fake(cfg, *args, cwd=None, timeout=240):
        seen.append((args[0], timeout))
        out = tmp_path / "o.mp4"
        out.write_bytes(b"x")
        frames = [{"path": str(tmp_path / "f.png")}]
        (tmp_path / "f.png").write_bytes(b"x")
        return subprocess.CompletedProcess(args, 0, stdout='{"frames": %s}' % __import__("json").dumps(frames),
                                           stderr="")

    monkeypatch.setattr(render, "run_hyperframes", fake)
    render.check(CFG, tmp_path)
    render.check(CFG, tmp_path, timeout=720)
    render.snapshot(CFG, tmp_path, [1.0], tmp_path / "s")
    render.snapshot(CFG, tmp_path, [1.0], tmp_path / "s", timeout=360)
    render.render(CFG, tmp_path, tmp_path / "o.mp4")
    render.render(CFG, tmp_path, tmp_path / "o.mp4", timeout=1800)
    assert seen == [("check", 300), ("check", 720), ("snapshot", 300), ("snapshot", 360),
                    ("render", 900), ("render", 1800)]
    assert render.scaled_timeout(300, 180, 4) == 720 and render.scaled_timeout(300, 30, 4) == 300


def test_creative_text_overlap_is_a_warning_but_captions_stay_strict():
    from reelgen import render
    rep = {"layout": {"findings": [
        {"code": "content_overlap", "severity": "error", "message": "m", "selector": "div.p1s3a-head", "time": 1},
        {"code": "text_occluded", "severity": "error", "message": "m", "selector": "#captions .cap", "time": 2},
        {"code": "missing_asset", "severity": "error", "message": "m", "selector": "div.x", "time": 3}]}}
    errs, warns = render.findings(rep)
    assert [e["code"] for e in errs] == ["text_occluded", "missing_asset"] and [w["code"] for w in warns] == ["content_overlap"]
