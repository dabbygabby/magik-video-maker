"""Redraw a traced character with CLEAN shapes (thin caller of reelgen/looktrace/redraw.py, where the rules live).

    .venv/bin/python experiments/looks_v3/clean/redraw.py library/looks/in_a_nutshell/trace/r2-girl

Writes into experiments/looks_v3/clean/out/<subject>/: clean.svg, clean.png, shapes.json, compare.png.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from reelgen.looktrace import redraw as R  # noqa: E402

ZOOMS = {"r2-girl": [("face", (420, 740, 1100, 1220)), ("fringe", (380, 420, 1120, 760)),
                     ("pigtail", (40, 900, 460, 1500)), ("collar and shoulders", (300, 1240, 1200, 1700))]}


def main(folder: str, tol: float = 1.2) -> None:
    folder = Path(folder)
    out = HERE / "out" / folder.name
    out.mkdir(parents=True, exist_ok=True)
    data = R.redraw_subject(folder, tol=tol, write=False)
    svg = R.clean_svg(data)
    (out / "clean.svg").write_text(svg, encoding="utf-8")
    clean_png = R._render_svg(svg, data["size"], out / "clean.png", background=data["paper"])
    (out / "clean.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    stats = {"subject": data["subject"], "axis_x": data["axis_x"], **{k: v for k, v in data["stats"].items()}}
    listing = [{k: (v if k != "shape" else {kk: (round(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items() if kk != "d"})
                for k, v in e.items()} for e in data["shapes"]]
    (out / "shapes.json").write_text(json.dumps({"stats": stats, "shapes": listing}, indent=1), encoding="utf-8")
    print(json.dumps(stats, indent=1))
    for e in data["shapes"]:
        s = e["shape"]
        what = (f'{e.get("how") or "":9}{s["kind"]:7} rms {s.get("rms") or 0:.2f} max {s.get("max") or 0:.2f}'
                + (f' cover {s["cover"]:.2f}' if "cover" in s else "")
                + (f' anchors {s["anchors"]} bridged {s.get("bridged", 0)}' if s["kind"] == "path" else "")
                + (f' blur {e["blur"]}' if e["blur"] else "") + (f' holes {len(s["holes"])}' if s.get("holes") else "")
                + (" paired" if e.get("paired") else ""))
        print(f'  {e["part"]:9} {e["role"]:7} {str(e["side"] or "-"):2} area {e["area"]:7d}  {what}')
    zooms = json.loads((out / "zooms.json").read_text()) if (out / "zooms.json").is_file() else ZOOMS.get(folder.name)
    R.compare_picture(folder, out / "compare.png", zooms, clean_png=clean_png)
    print("wrote", out / "compare.png")


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 1.2)
