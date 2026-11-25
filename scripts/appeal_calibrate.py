"""Calibrate the look-alike check (reelgen/appeal.py) on the real library, read only.

    .venv/bin/python scripts/appeal_calibrate.py [--pairs] [--twins N]

Renders every library/cast/<id>/<id>.svg once, then prints per look: the distribution of different-people scores
(old = whole-silhouette IoU, new = look-alike score), the pairs over the limit, the old false alarms, near-twins built
from real characters (recolour, one arm 20 deg, both arms, head moved, hair scaled) and the real twins.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import re
import sys
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reelgen import appeal  # noqa: E402

NS = "http://www.w3.org/2000/svg"
TWIN_IDS = ["sharma_uncle", "ammi", "raghav", "kabir", "meera", "priya", "arjun", "asha", "dabral_sir", "bunty"]
OLD_LIMIT = 0.85  # the old whole-silhouette limit


def load() -> dict[str, dict]:
    out = {}
    for d in sorted((ROOT / "library/cast").iterdir()):
        svg, item = d / f"{d.name}.svg", d / "item.json"
        if not svg.is_file():  # e.g. meera-chalawa/meera.svg: the front drawing without a pose or angle suffix
            svg = next((f for f in sorted(d.glob("*.svg")) if not re.search(r"_(kneeling|sitting|lying|three_quarter|side|back)", f.stem)), svg)
        if svg.is_file() and item.is_file():
            out[d.name] = {"svg": svg.read_text(encoding="utf-8"), "look": json.loads(item.read_text()).get("look")}
    return out


def _hue(m, deg=140):
    h = m.group(0)
    if len(h) == 4:
        h = "#" + "".join(c * 2 for c in h[1:])
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hh, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((hh + deg / 360) % 1, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def recolour(svg):
    return re.sub(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", _hue, svg)


def _wrap(el, transform):
    kids = list(el)
    g = ET.Element(f"{{{NS}}}g", {"transform": transform})
    for k in kids:
        el.remove(k)
        g.append(k)
    el.append(g)


def _edit(svg, fn):
    ET.register_namespace("", NS)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    by = {e.get("id"): e for e in root.iter() if e.get("id")}
    fn(by)
    return ET.tostring(root, encoding="unicode")


def arm(svg, which, deg):
    def f(by):
        e = by[which]
        px, py = e.get("data-pivot").split()[:2]
        _wrap(e, f"rotate({deg} {px} {py})")
    return _edit(svg, f)


def head_moved(svg, dy=-15):
    return _edit(svg, lambda by: _wrap(by["head"], f"translate(0 {dy})"))


def hair_scaled(svg, k=1.05):
    def f(by):
        head = by["head"]
        hair = next((e for i, e in by.items() if "hair" in i.lower() and "grad" not in i.lower() and "clip" not in i.lower()
                     and e.tag.endswith("}g")), None) or next(c for c in head if not c.tag.endswith("defs"))
        px, py = (head.get("data-pivot") or "300 330").split()[:2]
        px, py = float(px), float(py)
        t = f"translate({px * (1 - k):.2f} {py * (1 - k):.2f}) scale({k})"
        if hair.tag.endswith("}g"):
            _wrap(hair, t)
        else:
            hair.set("transform", t + " " + (hair.get("transform") or ""))
    return _edit(svg, f)


def twins(svg):
    return {"recolour": recolour(svg), "arm_l_20": arm(svg, "arm-l", 20),
            "both_arms": arm(arm(svg, "arm-l", -25), "arm-r", 30), "head_15": head_moved(svg),
            "hair_5pct": hair_scaled(svg)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", action="store_true", help="print every pair, not just the top ones")
    ap.add_argument("--twins", type=int, default=len(TWIN_IDS))
    a = ap.parse_args()
    lib = load()
    lim = appeal.APPEAL_DEFAULTS["cast_silhouette_max"]
    print(f"{len(lib)} characters, limit {lim}\nrendering...", flush=True)
    looks = {i: appeal.Look(c["svg"]) for i, c in lib.items()}
    sil = {i: appeal.silhouette(c["svg"]) for i, c in lib.items()}
    allnew, flagged = [], []
    for look in sorted({c["look"] for c in lib.values()}, key=str):
        ids = [i for i, c in lib.items() if c["look"] == look]
        rows = []
        for x, y in combinations(ids, 2):
            r = appeal.compare(looks[x], looks[y])
            rows.append((r["score"], appeal.overlap(sil[x], sil[y]), x, y, r["parts"]))
        sc = np.array([r[0] for r in rows]) if rows else np.array([0.0])
        allnew += [r[0] for r in rows]
        print(f"\n== {look}: {len(ids)} chars, {len(rows)} pairs; new median {np.median(sc):.2f} p95 "
              f"{np.percentile(sc, 95):.2f} max {sc.max():.2f}")
        for s, o, x, y, p in sorted(rows, reverse=True)[: (len(rows) if a.pairs else 6)]:
            print(f"   {x:>16} {y:<16} new {s:.3f} old {o:.3f} {p}" + ("  <-- FLAGGED" if s > lim else ""))
        flagged += [(s, x, y, p) for s, o, x, y, p in rows if s > lim]
    arr = np.array(allnew)
    print(f"\nall different-people pairs within a look: n={len(arr)} median {np.median(arr):.3f} p95 "
          f"{np.percentile(arr, 95):.3f} max {arr.max():.3f}; flagged {len(flagged)}")
    for s, x, y, p in sorted(flagged, reverse=True):
        print(f"   FLAGGED {x} / {y}: {s:.3f} {p}")
    print(f"\nold limit {OLD_LIMIT}: pairs within a look the old measure flagged, and the new score:")
    for look in sorted({c["look"] for c in lib.values()}, key=str):
        for x, y in combinations([i for i, c in lib.items() if c["look"] == look], 2):
            o = appeal.overlap(sil[x], sil[y])
            if o > OLD_LIMIT:
                r = appeal.compare(looks[x], looks[y])
                print(f"   {x}/{y} ({look}): old {o:.3f} new {r['score']:.3f} {r['parts']}" + ("  FLAGGED" if r["score"] > lim else ""))
    print("\nnear-twins (score vs the original):")
    for i in [t for t in TWIN_IDS if t in lib and 'id="head"' in lib[t]["svg"]][: a.twins]:
        row = []
        for name, svg in twins(lib[i]["svg"]).items():
            try:
                s = appeal.compare(looks[i], appeal.Look(svg))["score"]
                row.append(f"{name} {s:.3f}{'' if s > lim else ' MISS'}")
            except Exception as e:  # noqa: BLE001
                row.append(f"{name} ERR {e!r}"[:60])
        print(f"   {i:>14}: " + "  ".join(row))
    print("\nreal twins:")
    for x, y in [("ammi", "nakli_ammi"), ("meera-chalawa", "meera_chalawa"), ("meera", "meera_chalawa")]:
        if x in lib and y in lib:
            r = appeal.compare(looks[x], looks[y])
            print(f"   {x}/{y}: {r['score']:.3f} {r['parts']}" + ("" if r["score"] > lim else "  MISS"))


if __name__ == "__main__":
    main()
