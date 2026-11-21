"""Contact sheet of the kit's pose library on one character.

    .venv/bin/python scripts/rig_sheet.py <hose.json> <out.png>
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelgen import rig as R  # noqa: E402
from reelgen.looktrace.render import svg_to_png  # noqa: E402

NODE = r"""
const Hose = require(process.argv[1]), fs = require("fs");
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = job.cells.map((c, i) => {
  const table = Object.assign({}, job.poses); if (c.stance) table.rest = job.poses[c.stance];
  const r = Hose.create(job.rig, table); r.prefix = "c" + i + "-";
  r.pose(c.name || "rest");
  return { markup: (c.seat || "") + r.markup({ face: c.face }), limits: r.report.map(x => x.joint) };
});
process.stdout.write(JSON.stringify(out));
"""


def main(hose: str, out: str) -> None:
    rig = R.load(hose)
    if rig is None:
        sys.exit(f"not a hose file: {hose}")
    poses = R.poses_for(rig)
    own = set(rig.get("stances") or {})
    for sp in R.spot_names():
        poses["spot: " + sp] = {"from": R.STANCE, **R.spot_reach(sp, "r", rig)}
    names = [n for n in poses if n != "standing" and n not in own]
    cells = [{"name": n, "face": poses[n].get("face")} for n in names]
    for st, d in (rig.get("stances") or {}).items():       # every cell again, with that stance as the resting pose
        cells += [{"name": n, "label": f"{st}/{n}", "stance": st, "seat": d.get("seat", ""), "face": poses[n].get("face")} for n in names]
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job.json"
        job.write_text(json.dumps({"rig": rig, "poses": poses, "cells": cells}))
        p = subprocess.run(["node", "-e", NODE, str(ROOT / "assets/kit/hose.js"), str(job)], capture_output=True, text=True, check=True)
    res = json.loads(p.stdout)
    vw, vh = rig["viewbox"]
    cols, s, pad, lab = 8, 0.5, 14, 46
    cw, ch = vw * s, vh * s
    rows = -(-len(cells) // cols)
    W, H = pad + cols * (cw + pad), pad + rows * (ch + lab + pad)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#1f2a44"/>']
    for i, (c, r) in enumerate(zip(cells, res)):
        x, y = pad + (i % cols) * (cw + pad), pad + (i // cols) * (ch + lab + pad)
        note = (" [" + ",".join(r["limits"]) + "]") if r["limits"] else ""
        o.append(f'<g transform="translate({x} {y})"><clipPath id="k{i}"><rect width="{cw}" height="{ch}" rx="10"/></clipPath>'
                 f'<g clip-path="url(#k{i})"><rect width="{cw}" height="{ch}" fill="#f6efe0"/><g transform="scale({s})">{r["markup"]}</g></g>'
                 f'<text x="4" y="{ch + 28}" font-family="sans-serif" font-weight="800" font-size="22" fill="#f6efe0">{escape(c.get("label", c["name"]))}</text>'
                 f'<text x="4" y="{ch + 44}" font-family="sans-serif" font-size="13" fill="#ff9d8a">{escape(note)}</text></g>')
    o.append("</svg>")
    dest = svg_to_png("".join(o), out, int(W), int(H))
    print(dest)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
