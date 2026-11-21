"""One picture of every library character run through the rig converter (reelgen/rig_convert.py).

    .venv/bin/python experiments/rig/library_sheet.py                       # all 26 -> experiments/rig/library_rigs.png
    .venv/bin/python experiments/rig/library_sheet.py --out x.png --poses count,phone_r,slump aarav riya

One row per character: the drawing, the rig at rest, then the poses, then "rigged" or the reason it was not.
A character that was not rigged still shows the rig that was tried (so the reason can be seen), with a red verdict.
Also writes library_run.json (verdict, rest difference, notes per character) next to the picture.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from html import escape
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
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = {};
for (const id of Object.keys(job)) {
  const j = job[id];
  out[id] = j.cells.map((name, i) => {
    try {
      const r = Hose.create(j.rig, j.poses); r.prefix = j.prefix + i + "-";
      r.pose(name);
      return r.markup({ face: (j.poses[name] || {}).face });
    } catch (e) { return ""; }
  });
}
process.stdout.write(JSON.stringify(out));
"""


def wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + ([cur] if cur else [])


def reason(res: dict) -> str:
    """The first problem, with repeated reach misses folded into one line."""
    probs = res["problems"]
    misses = [p for p in probs if p.startswith("pose ")]
    other = [p for p in probs if not p.startswith("pose ")]
    out = other[:3]
    if misses and not any(p.startswith("the arms are too short") for p in other):
        names = sorted({re.match(r"pose ([\w ]+?):", p).group(1) for p in misses})
        worst = max(float(m) for p in misses for m in re.findall(r"ends (\d+) units", p))
        out.append(f"{len(names)} poses cannot be reached (hands end up to {worst:.0f} units short): " + ", ".join(names[:6]) + ("…" if len(names) > 6 else ""))
    return "; ".join(out)


def main(argv: list[str]) -> None:
    out, poses, ids = HERE / "library_rigs.png", ["explain_r", "hands_on_head", "shrug"], []
    i = 0
    while i < len(argv):
        if argv[i] == "--out":
            out = HERE / argv[i + 1]; i += 2
        elif argv[i] == "--poses":
            poses = argv[i + 1].split(","); i += 2
        else:
            ids.append(argv[i]); i += 1
    ids = ids or sorted(d.name for d in (ROOT / "library/cast").iterdir() if d.is_dir())
    cfg = load_config()
    rows, job, run = [], {}, {}
    for n, cid in enumerate(ids):
        folder = ROOT / "library/cast" / cid
        src = C.cast_svg(folder)
        hand = folder / "hose.json"
        hand_made = hand.is_file() and json.loads(hand.read_text()).get("made_by") != "reelgen/rig_convert.py"
        res = C.convert(src.read_text(encoding="utf-8"), cfg, cid=cid)
        run[cid] = {**C.report_of(res), "limb_diff": res.get("limb_diff"), "hand_made": hand_made}
        rig = res["draft"]
        dr = C.Drawing(src.read_text(encoding="utf-8")) if rig else None
        text = src.read_text(encoding="utf-8")
        inner = C._prefixed(re.sub(r"^.*?<svg[^>]*>", "", text.strip(), flags=re.S).rsplit("</svg>", 1)[0], f"d{n}-")
        rows.append({"id": cid, "res": res, "drawing": inner, "hand_made": hand_made})
        if rig:
            table = R.poses_for(rig)
            job[cid] = {"rig": rig, "poses": table, "cells": ["rest", *poses], "prefix": f"r{n}c"}
        print(f"{cid}: {'rigged' if res['ok'] else 'NOT rigged'}  rest {100 * res['rest_diff']:.2f} %  {'legs' if res['legs'] else 'arms only'}"
              + ("" if res["ok"] else "  | " + reason(res)[:150]), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "job.json"
        f.write_text(json.dumps(job))
        p = subprocess.run(["node", "-e", NODE, str(ROOT / "assets/kit/hose.js"), str(f)], capture_output=True, text=True, check=True)
    cells = json.loads(p.stdout)

    s, pad, textw = 0.36, 10, 470
    cw, ch = 600 * s, 900 * s
    ncell = 2 + len(poses)
    roww = ncell * (cw + pad) + textw
    per_col = -(-len(rows) // 2) if len(rows) > 9 else len(rows)
    ncol = -(-len(rows) // per_col)
    head = 96
    W, H = pad + ncol * (roww + 2 * pad), head + per_col * (ch + pad) + pad
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#1f2a44"/>']
    done = sum(1 for r in rows if r["res"]["ok"] and not r["hand_made"])
    kept = [r["id"] for r in rows if r["hand_made"]]
    title = f"Library characters through the rig converter: {done} of {len(rows) - len(kept)} rigged" + (f" ({', '.join(kept)} keeps the hand-made rig)" if kept else "")
    o.append(f'<text x="{pad}" y="40" font-family="ReelTitle, sans-serif" font-weight="800" font-size="30" fill="#f6efe0">{escape(title)}</text>')
    labels = ["drawing", "rig at rest", *[p.replace("_", " ") for p in poses]]
    for c in range(ncol):
        for k, lab in enumerate(labels):
            o.append(f'<text x="{pad + c * (roww + 2 * pad) + k * (cw + pad) + 4}" y="{head - 12}" font-family="ReelGrotesk, sans-serif" font-size="17" fill="#cdd9de">{escape(lab)}</text>')
    for n, row in enumerate(rows):
        x0, y0 = pad + (n // per_col) * (roww + 2 * pad), head + (n % per_col) * (ch + pad)
        res = row["res"]
        pics = [row["drawing"], *(cells.get(row["id"]) or [])]
        for k in range(ncell):
            x = x0 + k * (cw + pad)
            o.append(f'<clipPath id="k{n}-{k}"><rect width="{cw}" height="{ch}" rx="8"/></clipPath>'
                     f'<g transform="translate({x} {y0})" clip-path="url(#k{n}-{k})"><rect width="{cw}" height="{ch}" fill="#f6efe0"/>'
                     + (f'<g transform="scale({s})">{pics[k]}</g>' if k < len(pics) and pics[k] else
                        f'<text x="{cw / 2}" y="{ch / 2}" text-anchor="middle" font-family="ReelGrotesk, sans-serif" font-size="15" fill="#b9ad93">no rig</text>') + "</g>")
        tx = x0 + ncell * (cw + pad) + 6
        o.append(f'<text x="{tx}" y="{y0 + 26}" font-family="ReelTitle, sans-serif" font-weight="800" font-size="24" fill="#f6efe0">{escape(row["id"])}</text>')
        if res["ok"]:
            verdict, colour = "rigged: " + ("arms and legs" if res["legs"] else "arms only"), "#8fe3b0"
        else:
            verdict, colour = "NOT rigged", "#ff9d8a"
        o.append(f'<text x="{tx}" y="{y0 + 54}" font-family="ReelTitle, sans-serif" font-weight="800" font-size="20" fill="{colour}">{escape(verdict)}</text>')
        sub = f"rest difference {100 * res['rest_diff']:.2f} %" if res["rest_diff"] < 1 else ""
        if row["hand_made"]:
            sub += "  (library keeps its hand-made rig)"
        o.append(f'<text x="{tx}" y="{y0 + 78}" font-family="ReelGrotesk, sans-serif" font-size="15" fill="#cdd9de">{escape(sub)}</text>')
        body = reason(res) if not res["ok"] else "; ".join(res["notes"])
        for j, line in enumerate(wrap(body, 62)[:11]):
            o.append(f'<text x="{tx}" y="{y0 + 104 + j * 19}" font-family="ReelGrotesk, sans-serif" font-size="14.5" fill="{"#ffc9bd" if not res["ok"] else "#aebdc5"}">{escape(line)}</text>')
    o.append("</svg>")
    dest = svg_to_png("".join(o), out, int(W), int(H))
    (out.with_name("library_run.json") if out.name == "library_rigs.png" else out.with_suffix(".json")).write_text(json.dumps(run, indent=1))
    print(dest, f"{int(W)}x{int(H)}")


if __name__ == "__main__":
    main(sys.argv[1:])
