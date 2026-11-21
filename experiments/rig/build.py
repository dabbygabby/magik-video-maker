"""Rebuild the rig prototype's pictures and clip (everything stays in experiments/rig/).

    .venv/bin/python experiments/rig/build.py            # rig + rest check + poses.png + rig_demo.mp4 + rig_demo_frames.png
    .venv/bin/python experiments/rig/build.py sheet      # poses.png only        (--out NAME.png, --bones, --only a,b)
    .venv/bin/python experiments/rig/build.py rest       # check_rest.png: his drawing | the rig at rest | difference
    .venv/bin/python experiments/rig/build.py clip       # rig_demo.mp4 + rig_demo_frames.png
    .venv/bin/python experiments/rig/build.py checks     # foot slide + joint limits over the clip, cost per frame, seek order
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
sys.path.insert(0, str(HERE))

from reelgen.looktrace.render import svg_to_png  # noqa: E402

BG = "#f6efe0"  # the cartoon_stage look's ground colour (library/looks/cartoon_stage/style.json)


def node(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(HERE / "tools.js"), *args], capture_output=True, text=True, check=True, cwd=str(ROOT))


def rig() -> None:
    import rig_arjun
    rig_arjun.main()


def sheet(out: str = "poses.png", *flags: str) -> Path:
    p = node("sheet", *flags)
    info = json.loads(p.stderr.strip().splitlines()[-1])
    dest = svg_to_png(p.stdout, HERE / out, info["width"], info["height"])
    for n in info["notes"]:
        print("  limit:", n)
    print(f"{dest.relative_to(ROOT)}  {info['width']}x{info['height']}")
    return dest


def rest_check() -> Path:
    """His drawing, the rig at rest, and where they differ (the idle pose must reproduce the drawing)."""
    from PIL import Image, ImageChops
    w, h = 600, 900
    a = svg_to_png(ROOT / "library/cast/arjun/arjun.svg", HERE / "_rest_a.png", w, h, background=BG)
    b = svg_to_png(node("rest").stdout, HERE / "_rest_b.png", w, h, background=BG)
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    diff = ImageChops.difference(ia, ib)
    import numpy as np
    changed = int((np.asarray(diff).max(axis=2) > 24).sum())
    out = Image.new("RGB", (w * 3, h), BG)
    out.paste(ia, (0, 0)); out.paste(ib, (w, 0)); out.paste(diff.point(lambda v: min(255, v * 4)), (w * 2, 0))
    dest = HERE / "check_rest.png"
    out.save(dest)
    a.unlink(); b.unlink()
    print(f"{dest.relative_to(ROOT)}  pixels that differ visibly: {changed} of {w * h} ({100 * changed / (w * h):.2f} %)")
    return dest


def clip() -> None:
    import demo
    demo.build_and_render()


def cost() -> None:
    """Cost per frame: the maths alone (Node), and maths + rewriting the SVG attributes in headless Chrome."""
    import re
    import tempfile
    from reelgen import render
    from reelgen.config import load_config
    print("node:  ", node("bench").stdout.strip())
    rd = lambda n: (HERE / n).read_text(encoding="utf-8")  # noqa: E731
    page = f"""<!doctype html><html><body><svg id="s" viewBox="0 0 600 900" width="600" height="900"><g id="a"></g></svg><pre id="out"></pre>
<script>{rd("hose.js")}</script><script>{rd("demo_track.js")}</script><script>
var RIG = {rd("arjun_rig.json")}, POSES = {rd("poses.json")};
var rig = Hose.create(RIG, POSES), demo = RigDemo(Hose, POSES, RIG);
rig.mount(document.getElementById("a"), {{prefix: "b-"}});
var n = Math.round(demo.D * 30), rounds = 8, t0 = performance.now();
for (var r = 0; r < rounds; r++) for (var i = 0; i <= n; i++) rig.set(rig.at(demo.TRACK, i / 30));
var ms = (performance.now() - t0) / (rounds * (n + 1));
document.getElementById("out").textContent = "BENCH " + ms.toFixed(4) + " ms per frame over " + (rounds * (n + 1)) + " frames";
</script></body></html>"""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "bench.html"
        f.write_text(page, encoding="utf-8")
        out = subprocess.run([render.browser_path(load_config()), "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/p",
                              "--dump-dom", f.as_uri()], capture_output=True, text=True, timeout=120).stdout
    m = re.search(r"BENCH [^<]+", out)
    print("chrome:", m.group(0) if m else "no result")


def seek_check() -> None:
    """The same frames drawn in a different order must come out identical (the renderer seeks, it does not play)."""
    import demo
    import hashlib
    from reelgen import render
    from reelgen.config import load_config
    cfg, proj = load_config(), demo.build()
    times = [7.12, 2.7, 5.02, 8.2]
    a = render.snapshot(cfg, proj, times, HERE / "_seek_a")
    b = render.snapshot(cfg, proj, sorted(times), HERE / "_seek_b")
    h = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]  # noqa: E731
    da = {p.name: h(p) for p in a}
    db = {p.name.split("-at-")[1]: h(p) for p in b}
    same = all(db.get(n.split("-at-")[1]) == v for n, v in da.items())
    print("frames drawn in two different orders are", "identical" if same else "DIFFERENT", da)
    shutil.rmtree(HERE / "_seek_a"); shutil.rmtree(HERE / "_seek_b")


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "all"
    if cmd == "sheet":
        out, flags, i = "poses.png", [], 1
        while i < len(argv):
            if argv[i] == "--out":
                out = argv[i + 1]; i += 2
            else:
                flags.append(argv[i]); i += 1
        sheet(out, *flags)
    elif cmd == "rest":
        rest_check()
    elif cmd == "clip":
        clip()
    elif cmd == "rig":
        rig()
    elif cmd == "cost":
        cost()
    elif cmd == "seek":
        seek_check()
    elif cmd == "checks":
        print(node("slide").stdout.strip()); cost(); seek_check()
    elif cmd == "all":
        t0 = time.monotonic()
        rig(); rest_check(); sheet(); clip()
        print(f"done in {time.monotonic() - t0:.0f} s")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
