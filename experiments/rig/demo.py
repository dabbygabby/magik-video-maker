"""The rig demo clip: a standalone HyperFrames project in experiments/rig/demo/ -> rig_demo.mp4 + rig_demo_frames.png.

The whole body is a pure function of time: draw(t) evaluates a list of pose keys with hose.js and sets the rig.
GSAP only carries the clock (one dummy tween whose onUpdate calls draw, the kit's own pattern) and plays the face the
way the kit does today (blinks = scaleY on #eye-l / #eye-r, mouths = opacity on the three mouth groups).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

D = 8.9
BG = "#f6efe0"
# frames for the strip: (time, caption)
STRIP = [(1.25, "explain"), (2.0, "point"), (2.7, "hands on head"), (3.7, "slump"), (4.45, "phone to ear"),
         (5.75, "sits and types"), (7.12, "walks"), (8.24, "fist pump")]

HTML = """<!doctype html>
<html lang="en"><head>
  <meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
  <title>Rubber-hose rig demo</title>
  <script src="assets/vendor/gsap.min.js"></script>
  <style>
    @font-face { font-family: "RigLabel"; src: url("assets/fonts/Poppins-ExtraBold.ttf"); font-weight: 800; }
    html, body { margin:0; width:1080px; height:1920px; overflow:hidden; background:__BG__; }
    #root { position:absolute; left:0; top:0; width:1080px; height:1920px; overflow:hidden; background:__BG__; }
    #floor { position:absolute; left:0; top:1500px; width:1080px; height:420px; background:#eae1cd; }
    #stage { position:absolute; left:0; top:0; width:1080px; height:1920px; }
    #label { position:absolute; left:120px; top:1600px; width:840px; font-family:"RigLabel",sans-serif; font-weight:800;
             font-size:52px; line-height:1.15; color:#1f2a44; }
    #label small { display:block; font-size:28px; letter-spacing:3px; color:#6f6650; }
  </style>
</head><body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="__D__" data-width="1080" data-height="1920">
    <div id="floor"></div>
    <svg id="stage" viewBox="0 0 1080 1920" width="1080" height="1920" xmlns="http://www.w3.org/2000/svg">
      <g id="ticks"></g>
      <g id="chair"></g>
      <g id="actor"></g>
      <g id="laptop"></g>
    </svg>
    <div id="label"><small>RUBBER-HOSE RIG TEST</small><span id="label-pose">idle</span></div>
  </div>
  <script>__HOSE__</script>
  <script>__TRACK__</script>
  <script>
  (function () {
    var RIG = __RIG__, POSES = __POSES__, PROPS = __PROPS__;
    var D = __D__, S = 1.6, GY = 1500, X0 = 390;
    var HELD = {}; Object.keys(PROPS).forEach(function (k) { if (PROPS[k].kind === "held") HELD[k] = PROPS[k].markup; });
    var rig = Hose.create(RIG, POSES);
    var actor = document.getElementById("actor"), chair = document.getElementById("chair"), laptop = document.getElementById("laptop");
    var labelEl = document.getElementById("label-pose"), ticks = document.getElementById("ticks");
    rig.mount(actor, { prefix: "a-", held: HELD });
    chair.innerHTML = PROPS.chair.markup; laptop.innerHTML = PROPS.laptop.markup;
    var tk = "";
    for (var i = 0; i < 12; i++) tk += '<rect x="' + (i * 96 + 20) + '" y="1536" width="44" height="6" rx="3" fill="#d6cfc1"/>';
    ticks.innerHTML = tk;

    var DEMO = RigDemo(Hose, POSES, RIG), TRACK = DEMO.TRACK, xAt = DEMO.xAt;
    function pulse(t, t0, up, down, amp) {            // squash and stretch accent: up fast, ease back
      if (t <= t0 || t >= t0 + up + down) return 0;
      if (t < t0 + up) return amp * (t - t0) / up;
      var p = (t - t0 - up) / down; return amp * (1 - p) * (1 - p);
    }
    function win(t, a, b, e) { return Math.max(0, Math.min(1, (t - a) / e, (b - t) / e)); }
    function outC(p) { p = Math.max(0, Math.min(1, p)); return 1 - Math.pow(1 - p, 3); }

    function draw(t) {
      t = Math.max(0, Math.min(D, t));
      var pose = rig.at(TRACK, t);
      pose.shrug += 0.9 * Math.sin(t * 2.4);                                   // breathing, always
      pose.crunch += 0.8 + 0.8 * Math.sin(t * 2.4 + 1.1);
      pose.squash += pulse(t, 2.27, 0.08, 0.22, -0.04) + pulse(t, 5.06, 0.06, 0.28, 0.085) + pulse(t, 6.2, 0.1, 0.26, -0.05) +
        pulse(t, 8.37, 0.05, 0.24, 0.075);
      var talk = win(t, 0.95, 2.1, 0.15) + win(t, 4.2, 4.68, 0.1);
      pose.head_tilt += 1.6 * talk * Math.sin(t * 9);
      pose.head_nod += 1.2 * talk * Math.sin(t * 13);
      rig.set(pose);
      var wP = win(t, 4.18, 4.70, 0.1);                                        // the phone hand follows the ear
      if (wP >= 1) { var e = rig.anchor("ear_r"); rig.reach("r", e[0] + 24, e[1] + 8); }
      var wT = win(t, 5.44, 6.10, 0.08);                                       // typing: both hands reach for the keys
      if (wT > 0) {
        rig.reach("l", 272, 652 - 8 * wT * Math.max(0, Math.sin(t * 36)));
        rig.reach("r", 328, 646 - 8 * wT * Math.max(0, Math.sin(t * 36 + Math.PI)));
      }
      var X = X0 + xAt(t) * S, place = "translate(" + (X - 300 * S).toFixed(2) + " " + (GY - 880 * S).toFixed(2) + ") scale(" + S + ")";
      actor.setAttribute("transform", place);
      var cin = outC((t - 4.22) / 0.42), cout = Math.pow(Math.max(0, Math.min(1, (t - 6.45) / 0.4)), 2);
      var cx = (cin - 1) * 760 - cout * 780;
      chair.setAttribute("transform", "translate(" + (X0 - 300 * S + cx).toFixed(2) + " " + (GY - 880 * S).toFixed(2) + ") scale(" + S + ")");
      chair.setAttribute("opacity", t < 4.22 || t > 6.85 ? 0 : 1);
      var lk = Math.min(outC((t - 5.14) / 0.14), 1 - Math.max(0, Math.min(1, (t - 6.04) / 0.1)));
      laptop.setAttribute("opacity", lk > 0.02 ? 1 : 0);
      laptop.setAttribute("transform", place + " translate(300 690) scale(" + Math.max(0.02, lk).toFixed(3) + ") translate(-300 -690)");
      var name = "";
      for (var i = 0; i < TRACK.length; i++) if (TRACK[i].t <= t && TRACK[i].label) name = TRACK[i].label;
      if (labelEl.textContent !== name) labelEl.textContent = name;
      window.__rigReport = rig.report;
    }

    // ---- clock + face, the kit's way
    var tl = gsap.timeline({ paused: true });
    var beat = { p: 0 };
    function redraw() { draw(tl.time()); }
    tl.fromTo(beat, { p: 0 }, { p: 1, duration: D, ease: "none", onStart: redraw, onUpdate: redraw }, 0);
    function el(id) { return document.getElementById("a-" + id); }
    var H = RIG.head, oL = H.eye_l.join(" "), oR = H.eye_r.join(" "), oE = H.eyes.join(" ");
    [0.36, 3.42, 6.3].forEach(function (t) {                                    // blinks
      [["eye-l", oL, 0], ["eye-r", oR, 0.02]].forEach(function (b) {
        tl.fromTo(el(b[0]), { scaleY: 1 }, { scaleY: 0.1, svgOrigin: b[1], duration: 0.07, ease: "power1.in", immediateRender: false }, t + b[2]);
        tl.fromTo(el(b[0]), { scaleY: 0.1 }, { scaleY: 1, svgOrigin: b[1], duration: 0.07, ease: "power1.out", immediateRender: false }, t + b[2] + 0.07);
      });
    });
    var MOUTH = [[0, 0], [0.86, 1], [0.99, 2], [1.12, 1], [1.24, 2], [1.38, 1], [1.5, 0], [1.64, 1], [1.76, 2], [1.9, 1], [2.04, 0],
      [2.27, 2], [3.04, 0], [4.22, 1], [4.33, 2], [4.44, 1], [4.55, 2], [4.66, 0], [8.14, 2]];
    var MG = ["mouth-closed", "mouth-half", "mouth-open"].map(el);
    MOUTH.forEach(function (m) { MG.forEach(function (g, i) { tl.set(g, { opacity: i === m[1] ? 1 : 0 }, m[0]); }); });
    tl.fromTo(el("brows"), { y: 0 }, { y: -10, duration: 0.1, ease: "power2.out", immediateRender: false }, 2.27);
    tl.fromTo(el("brows"), { y: -10 }, { y: 5, duration: 0.5, ease: "power2.inOut", immediateRender: false }, 3.0);
    tl.fromTo(el("brows"), { y: 5 }, { y: 0, duration: 0.3, ease: "power2.inOut", immediateRender: false }, 3.8);
    tl.fromTo(el("brows"), { y: 0 }, { y: -9, duration: 0.12, ease: "power2.out", immediateRender: false }, 8.12);
    tl.fromTo(el("eyes"), { scale: 1 }, { scale: 1.13, svgOrigin: oE, duration: 0.1, ease: "power2.out", immediateRender: false }, 2.27);
    tl.fromTo(el("eyes"), { scale: 1.13 }, { scale: 1, svgOrigin: oE, duration: 0.3, ease: "power2.inOut", immediateRender: false }, 3.0);

    window.__timelines = window.__timelines || {};
    window.__timelines["main"] = tl;
    window.addEventListener("hf-seek", function (e) { draw(e.detail.time); });
    window.__rigDraw = draw;
    draw(0);
  })();
  </script>
</body></html>
"""


def build() -> Path:
    out = HERE / "demo"
    if out.exists():
        shutil.rmtree(out)
    (out / "assets/vendor").mkdir(parents=True)
    (out / "assets/fonts").mkdir(parents=True)
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", out / "assets/vendor/gsap.min.js")
    shutil.copy(ROOT / "assets/fonts/Poppins-ExtraBold.ttf", out / "assets/fonts/Poppins-ExtraBold.ttf")
    rd = lambda n: (HERE / n).read_text(encoding="utf-8")  # noqa: E731
    mini = lambda n: json.dumps(json.loads(rd(n)), separators=(",", ":")).replace("</", "<\\/")  # noqa: E731
    html = (HTML.replace("__BG__", BG).replace("__D__", str(D)).replace("__HOSE__", rd("hose.js").replace("</script", "<\\/script")).replace("__TRACK__", rd("demo_track.js"))
            .replace("__RIG__", mini("arjun_rig.json")).replace("__POSES__", mini("poses.json")).replace("__PROPS__", mini("props.json")))
    (out / "index.html").write_text(html, encoding="utf-8")
    return out


def strip(mp4: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    w, h, pad, lab = 360, 640, 12, 54
    font = ImageFont.truetype(str(ROOT / "assets/fonts/Poppins-ExtraBold.ttf"), 26)
    sheet = Image.new("RGB", (pad + len(STRIP) * (w + pad), pad + h + lab), "#1f2a44")
    d = ImageDraw.Draw(sheet)
    for i, (t, cap) in enumerate(STRIP):
        f = HERE / f"_f{i}.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(f)], check=True)
        im = Image.open(f).convert("RGB").resize((w, h), Image.LANCZOS)
        x = pad + i * (w + pad)
        sheet.paste(im, (x, pad))
        d.text((x + 4, pad + h + 8), f"{t:.2f}s  {cap}", font=font, fill="#f6efe0")
        f.unlink()
    dest = HERE / "rig_demo_frames.png"
    sheet.save(dest)
    return dest


def build_and_render(quality: str = "looks") -> None:
    from reelgen import render
    from reelgen.config import load_config
    cfg = load_config()
    project = build()
    rep = render.check(cfg, project)
    errors, warnings = render.findings(rep)
    print(f"hyperframes check: {len(errors)} errors, {len(warnings)} warnings")
    for e in errors:
        print("  error:", e.get("code"), e.get("message", "")[:160])
    mp4 = HERE / "rig_demo.mp4"
    t0 = time.monotonic()
    res = render.render(cfg, project, mp4, quality=quality)
    frames = round(D * cfg["fps"])
    print(f"{mp4.relative_to(ROOT)}  rendered {frames} frames in {res['seconds']:.1f} s ({1000 * res['seconds'] / frames:.0f} ms per frame, all in)")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height,r_frame_rate,codec_name,pix_fmt:format=duration", "-of", "json", str(mp4)],
                           capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)
    print("  ", info["streams"][0], "duration", info["format"]["duration"])
    print(strip(mp4).relative_to(ROOT), f"({time.monotonic() - t0:.0f} s)")


if __name__ == "__main__":
    build_and_render()
