"""M2 'hello render': a hand-written HyperFrames project (placeholder character, captions, audio).

Proves renderer + audio sync + captions before any AI-generated visuals exist.
Run:  .venv/bin/python -m reelgen.hello [job_id]
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

from reelgen.captions import group_captions
from reelgen.config import ROOT, load_config
from reelgen.job import Job

W, H = 1080, 1920


# ---------------------------------------------------------------- helpers
def mouth_keys(values: list[float], fps: int, half: float = 0.15, open_: float = 0.45,
               min_hold: int = 2) -> list[list]:
    """Per-frame mouth state (0 closed / 1 half / 2 open), debounced; [[t_seconds, state], ...] on change only."""
    def state(v: float) -> int:
        return 0 if v < half else (1 if v < open_ else 2)

    runs: list[list[int]] = []  # [state, start_frame, length]
    for i, v in enumerate(values):
        s = state(v)
        if runs and runs[-1][0] == s:
            runs[-1][2] += 1
        else:
            runs.append([s, i, 1])

    keys: list[list] = []  # [state, start_frame]
    for s, start, length in runs:
        if keys and length < min_hold:
            continue  # absorbed by the previous run
        if keys and keys[-1][0] == s:
            continue
        keys.append([s, start])
    if not keys:
        keys = [[0, 0]]
    return [[round(f / fps, 3), s] for s, f in keys]


def _mulberry32(seed: int):
    a = seed & 0xFFFFFFFF

    def rnd() -> float:
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return rnd


def short_title(select: dict) -> str:
    chunk = re.split(r"\s{2,}|_", select.get("title", "").strip())[0].strip().upper()
    label = select.get("part_label", "")
    return f"{chunk} · {label}" if chunk and label else (chunk or label)


def _dust(duration: float, n: int = 36) -> str:
    rnd = _mulberry32(1337)
    motes, tweens = [], []
    for i in range(n):
        size = 2 + rnd() * 4
        x, y = rnd() * W, 200 + rnd() * 1500
        op = 0.12 + rnd() * 0.33
        dy = -(80 + rnd() * 220)
        dx = (rnd() - 0.5) * 140
        motes.append(f'<i id="m{i}" style="left:{x:.0f}px;top:{y:.0f}px;width:{size:.1f}px;height:{size:.1f}px;opacity:{op:.2f}"></i>')
        tweens.append(f'tl.to("#m{i}", {{x:{dx:.0f}, y:{dy:.0f}, duration:D, ease:"none"}}, 0);')
    return "\n".join(motes), "\n    ".join(tweens)


def _blinks(duration: float) -> list[float]:
    rnd = _mulberry32(42)
    t, out = 1.2 + rnd() * 1.5, []
    while t < duration - 0.5:
        out.append(round(t, 3))
        t += 2 + rnd() * 3
    return out


# ---------------------------------------------------------------- template
CSS = """
  @font-face { font-family: "ReelCaption"; src: url("assets/fonts/__ROMAN__"); font-weight: 800; }
  @font-face { font-family: "ReelDeva"; src: url("assets/fonts/__DEVA__"); font-weight: 100 900; }
  html, body { margin:0; width:1080px; height:1920px; overflow:hidden; background:#120b07; }
  #root { position:absolute; left:0; top:0; width:1080px; height:1920px; overflow:hidden; background:#120b07; }
  #world { position:absolute; inset:0; }
  #wall { position:absolute; inset:0; background:linear-gradient(180deg,#1a110b 0%,#24160d 55%,#2b1a10 100%); }
  #door { position:absolute; left:250px; top:260px; width:580px; height:1040px; background:linear-gradient(180deg,#3a2415,#2a190d);
          border-radius:10px 10px 0 0; box-shadow:0 0 90px 12px rgba(214,140,60,.22), inset 0 0 0 6px #4a2f1b; }
  .panel { position:absolute; left:60px; width:460px; background:#331f12; border-radius:6px;
           box-shadow:inset 0 0 0 4px #4a2f1b, inset 0 10px 24px rgba(0,0,0,.45); }
  #panel1 { top:70px; height:380px; } #panel2 { top:520px; height:430px; }
  #floor { position:absolute; left:0; top:1300px; width:1080px; height:620px; background:linear-gradient(180deg,#1b0f08,#0d0704); }
  #floorline { position:absolute; left:0; top:1296px; width:1080px; height:6px; background:rgba(214,140,60,.25); }
  #dust { position:absolute; inset:0; }
  #dust i { position:absolute; border-radius:50%; background:#fff1d6; }
  #char { position:absolute; left:0; top:0; width:1080px; height:1920px; }
  #vignette { position:absolute; inset:0; pointer-events:none;
              background:radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,.72) 100%); }
  #label { position:absolute; left:0; top:200px; width:1080px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif;
           font-weight:800; font-size:34px; letter-spacing:7px; color:#f3e6d0; opacity:.6; }
  #captions { position:absolute; left:0; top:814px; width:1080px; height:600px; overflow:visible; }
  .slot { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; visibility:hidden; }
  .cap { display:inline-block; max-width:900px; text-align:center; font-family:"ReelCaption","ReelDeva",sans-serif; font-weight:800;
         font-size:84px; line-height:1.1; color:#fff;
         text-shadow:0 0 3px rgba(0,0,0,.9), 0 3px 0 rgba(0,0,0,.85), 0 6px 22px rgba(0,0,0,.75); }
"""

SVG = """
<svg id="char" viewBox="0 0 1080 1920">
  <g id="arm-l"><rect x="330" y="715" width="46" height="230" rx="23" fill="#e6d8c3"/><circle cx="353" cy="950" r="26" fill="#c4835a"/></g>
  <g id="arm-r"><rect x="704" y="715" width="46" height="230" rx="23" fill="#e6d8c3"/><circle cx="727" cy="950" r="26" fill="#c4835a"/></g>
  <rect id="body" x="380" y="690" width="320" height="310" rx="60" fill="#e6d8c3"/>
  <g id="head">
    <rect id="head-shape" x="395" y="430" width="290" height="285" rx="120" fill="#c4835a"/>
    <g id="brows" fill="none" stroke="#2a1a10" stroke-width="12" stroke-linecap="round">
      <path d="M455 520 Q490 500 520 518"/><path d="M560 518 Q590 500 625 520"/>
    </g>
    <g id="eyes" fill="#1c120c"><ellipse id="eye-l" cx="490" cy="566" rx="20" ry="26"/><ellipse id="eye-r" cx="590" cy="566" rx="20" ry="26"/></g>
    <path id="mouth-closed" d="M505 650 L575 650" stroke="#2a1a10" stroke-width="10" stroke-linecap="round" fill="none"/>
    <ellipse id="mouth-half" cx="540" cy="650" rx="24" ry="11" fill="#6b1f1a" opacity="0"/>
    <ellipse id="mouth-open" cx="540" cy="655" rx="32" ry="26" fill="#6b1f1a" opacity="0"/>
  </g>
</svg>
"""

JS = """
    const D = __D__;
    const MOUTH = __MOUTH__;
    const BLINKS = __BLINKS__;
    const tl = gsap.timeline({ paused: true });

    // camera: slow push-in
    tl.fromTo("#world", { scale: 1, x: 0 }, { scale: 1.06, x: -18, transformOrigin: "50% 40%", duration: D, ease: "power2.inOut" }, 0);

    // idle motion (finite repeats)
    const rep = (cycle) => Math.max(0, Math.floor(D / cycle) - 1);
    tl.fromTo("#body", { scaleY: 1 }, { scaleY: 1.012, svgOrigin: "540 1000", duration: 1.6, ease: "sine.inOut", yoyo: true, repeat: rep(1.6) }, 0);
    tl.fromTo("#head", { rotation: -1.5 }, { rotation: 1.5, svgOrigin: "540 715", duration: 3.1, ease: "sine.inOut", yoyo: true, repeat: rep(3.1) }, 0);
    tl.fromTo("#arm-l", { rotation: -2 }, { rotation: 2, svgOrigin: "353 720", duration: 2.3, ease: "sine.inOut", yoyo: true, repeat: rep(2.3) }, 0);
    tl.fromTo("#arm-r", { rotation: 2 }, { rotation: -2, svgOrigin: "727 720", duration: 2.7, ease: "sine.inOut", yoyo: true, repeat: rep(2.7) }, 0);

    // blinks at seeded intervals
    BLINKS.forEach((t) => {
      tl.to("#eye-l", { scaleY: 0.1, svgOrigin: "490 566", duration: 0.07, ease: "power1.in" }, t);
      tl.to("#eye-l", { scaleY: 1, svgOrigin: "490 566", duration: 0.07, ease: "power1.out" }, t + 0.07);
      tl.to("#eye-r", { scaleY: 0.1, svgOrigin: "590 566", duration: 0.07, ease: "power1.in" }, t + 0.02);
      tl.to("#eye-r", { scaleY: 1, svgOrigin: "590 566", duration: 0.07, ease: "power1.out" }, t + 0.09);
    });

    // lip sync (M2: whole clip, as a test)
    const MOUTHS = ["#mouth-closed", "#mouth-half", "#mouth-open"];
    MOUTH.forEach(([t, s]) => MOUTHS.forEach((m, i) => tl.set(m, { opacity: i === s ? 1 : 0 }, t)));

    // dust
    __DUST__

    // captions
    __CAPS__

    window.__timelines = window.__timelines || {};
    window.__timelines["main"] = tl;
"""


def _caption_html(groups: list[dict]) -> tuple[str, str]:
    markup, tweens = [], []
    for g in groups:
        i = g["id"]
        markup.append(f'<div class="slot" id="{i}"><span class="cap" id="{i}-t">{html.escape(g["text"])}</span></div>')
        s, e = g["start"], g["end"]
        tweens.append(
            f'tl.set("#{i}", {{ visibility: "visible" }}, {s});\n'
            f'    tl.fromTo("#{i}-t", {{ opacity: 0, scale: 0.9 }}, {{ opacity: 1, scale: 1, duration: 0.12, ease: "back.out(1.6)" }}, {s});\n'
            f'    tl.to("#{i}-t", {{ opacity: 0, duration: 0.1, ease: "power2.in" }}, {round(e - 0.1, 3)});\n'
            f'    tl.set("#{i}", {{ visibility: "hidden" }}, {e});'
        )
    return "\n      ".join(markup), "\n    ".join(tweens)


def render_index(select: dict, words: dict, envelope: dict, cfg: dict) -> str:
    D = envelope["duration"]
    fps = envelope.get("fps", cfg.get("fps", 30))
    groups = group_captions(words["words"])
    cap_html, cap_js = _caption_html(groups)
    motes, dust_js = _dust(D)
    css = CSS.replace("__ROMAN__", Path(cfg["fonts"]["caption_roman"]).name).replace("__DEVA__", Path(cfg["fonts"]["caption_devanagari"]).name)
    js = (JS.replace("__D__", str(D)).replace("__MOUTH__", json.dumps(mouth_keys(envelope["values"], fps)))
          .replace("__BLINKS__", json.dumps(_blinks(D))).replace("__DUST__", dust_js).replace("__CAPS__", cap_js))
    return f"""<!doctype html>
<html lang="hi"><head>
  <meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
  <title>ReelGen hello</title>
  <script src="assets/vendor/gsap.min.js"></script>
  <style>{css}</style>
</head><body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="1080" data-height="1920">
    <div id="world">
      <div id="wall"></div>
      <div id="door"><div class="panel" id="panel1"></div><div class="panel" id="panel2"></div></div>
      <div id="floor"></div><div id="floorline"></div>
      {SVG}
      <div id="dust" data-layout-ignore>{motes}</div>
    </div>
    <div id="vignette" data-layout-ignore></div>
    <div id="label">{html.escape(short_title(select))}</div>
    <audio id="voice" class="clip" src="assets/audio.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="0"></audio>
    <div id="captions" class="clip" data-start="0" data-duration="{D}" data-track-index="2" data-track-kind="captions">
      {cap_html}
    </div>
  </div>
  <script>{js}  </script>
</body></html>
"""


def build_hello(job: Job, cfg: dict) -> Path:
    select, words, env = job.read_json("select.json"), job.read_json("words.json"), job.read_json("envelope.json")
    out = job.path("hello")
    if out.exists():
        shutil.rmtree(out)
    (out / "assets/vendor").mkdir(parents=True)
    (out / "assets/fonts").mkdir(parents=True)
    shutil.copy(job.path("audio.wav"), out / "assets/audio.wav")
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", out / "assets/vendor/gsap.min.js")
    for key in ("caption_roman", "caption_devanagari"):
        src = ROOT / cfg["fonts"][key]
        shutil.copy(src, out / "assets/fonts" / src.name)
    (out / "index.html").write_text(render_index(select, words, env, cfg), encoding="utf-8")
    return out


if __name__ == "__main__":
    p = build_hello(Job.load(sys.argv[1] if len(sys.argv) > 1 else "lucknow-p1"), load_config())
    print(p)
