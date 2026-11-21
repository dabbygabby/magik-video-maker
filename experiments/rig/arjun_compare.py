"""Arjun through the general converter, next to his hand-made rig (the converter's first test).

    .venv/bin/python experiments/rig/arjun_compare.py     # -> arjun_converted.json, arjun_compare.png, numbers on stdout
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from reelgen import rig as R  # noqa: E402
from reelgen import rig_convert as C  # noqa: E402
from reelgen.config import load_config  # noqa: E402
from reelgen.looktrace.render import svg_to_png  # noqa: E402

NODE = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8")), out = {};
for (const id of Object.keys(job.rigs)) out[id] = job.cells.map((name, i) => {
  const r = Hose.create(job.rigs[id], job.poses[id]); r.prefix = id + i + "-"; r.pose(name);
  return r.markup({ face: (job.poses[id][name] || {}).face });
});
process.stdout.write(JSON.stringify(out));
"""


def main() -> None:
    src = ROOT / "library/cast/arjun/arjun.svg"
    hand = json.loads((ROOT / "library/cast/arjun/hose.json").read_text())
    res = C.convert(src.read_text(), load_config(), cid="arjun")
    conv = res["draft"]
    (HERE / "arjun_converted.json").write_text(json.dumps(conv, indent=1))
    dr = C.Drawing(src.read_text())
    original = "".join(C._ser(k) for k in dr.root if C._tag(k) != "defs")
    rest = C._node({"rigs": {"hand": hand, "conv": conv}})["rest"]
    d = C.rest_difference(original, {"hand": rest["hand"], "conv": rest["conv"]}, dr.defs())
    rows = [("rest difference, % of picture", f"{100 * d['hand']['rest']:.2f}", f"{100 * d['conv']['rest']:.2f}")]
    for k in "lr":
        a, b = hand["arms"][k], conv["arms"][k]
        rows += [(f"shoulder {k}", a["shoulder"], b["shoulder"]), (f"upper arm {k}", a["upper"], b["upper"]), (f"forearm {k}", a["fore"], b["fore"]),
                 (f"palm {k}", a["palm"], b["palm"]), (f"rest angles {k}", [a["rest"]["shoulder"], a["rest"]["elbow"]], [b["rest"]["shoulder"], b["rest"]["elbow"]])]
    for k in "lr":
        a, b = hand["legs"][k], conv["legs"][k]
        rows += [(f"hip {k}", a["hip"], b["hip"]), (f"ankle {k}", a["ankle"], b["ankle"]), (f"thigh = shin {k}", a["thigh"], b["thigh"]),
                 (f"leg widths {k}", a["width"], b["width"])]
    rows += [("waist", hand["waist"], conv["waist"]), ("neck", hand["neck"], conv["neck"])]
    rows += [(f"head: {n}", hand["head"][n], conv["head"][n]) for n in ("head_top", "chin", "ear_l", "ear_r", "eyes")]
    print(f"converter verdict: ok={res['ok']} legs={res['legs']} problems={res['problems']}")
    print(f"{'':32}{'hand-made':>22}{'converter':>24}")
    for n, a, b in rows:
        print(f"{n:32}{str(a):>22}{str(b):>24}")
    cells = ["rest", "explain_r", "shrug", "count", "hands_on_head", "phone_r", "hold_up_r", "slump"]
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "job.json"
        f.write_text(json.dumps({"rigs": {"hand": hand, "conv": conv}, "poses": {"hand": R.poses_for(hand), "conv": R.poses_for(conv)}, "cells": cells}))
        p = subprocess.run(["node", "-e", NODE, str(ROOT / "assets/kit/hose.js"), str(f)], capture_output=True, text=True, check=True)
    pics = json.loads(p.stdout)
    s, pad = 0.42, 12
    cw, ch = 600 * s, 900 * s
    W, H = pad + (len(cells) + 1) * (cw + pad), 70 + 2 * (ch + 40)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#1f2a44"/>',
         f'<text x="{pad}" y="42" font-family="ReelTitle, sans-serif" font-weight="800" font-size="28" fill="#f6efe0">Arjun: hand-made rig (top) and the general converter (bottom); first cell is his drawing</text>']
    for r, key in enumerate(("hand", "conv")):
        y = 70 + r * (ch + 40)
        row = [C._prefixed(original, f"o{r}-"), *pics[key]]
        for i, m in enumerate(row):
            x = pad + i * (cw + pad)
            o.append(f'<clipPath id="q{r}{i}"><rect width="{cw}" height="{ch}" rx="8"/></clipPath><g transform="translate({x} {y})" clip-path="url(#q{r}{i})">'
                     f'<rect width="{cw}" height="{ch}" fill="#f6efe0"/><g transform="scale({s})">{m}</g></g>')
            o.append(f'<text x="{x + 4}" y="{y + ch + 24}" font-family="ReelGrotesk, sans-serif" font-size="17" fill="#cdd9de">{(["drawing", *cells][i]).replace("_", " ")}</text>')
    o.append("</svg>")
    print(svg_to_png("".join(o), HERE / "arjun_compare.png", int(W), int(H)))


if __name__ == "__main__":
    main()
