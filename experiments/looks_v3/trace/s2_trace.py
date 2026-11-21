"""Trace the two clean pictures with vtracer at three detail levels (+ a few variants) and measure how close they get.

Run from the repo root:  .venv/bin/python experiments/looks_v3/trace/s2_trace.py
Writes next to this file, per picture <name>: <name>_trace_{fine,medium,coarse}.svg/.png/_diff.png, variants/<name>_<key>.svg/.png/_diff.png,
tmp1080/ (1080-wide copies + masked heat maps), <name>_trace_compare.png, <name>_zoom_<label>.png, <name>_trace_metrics.json.
"""
from __future__ import annotations

import json
import re
import time

import numpy as np
import vtracer
from PIL import Image

from common import HERE, LEVELS, PICS, VARIANTS, ZOOMS, art_image, font, svg_paths, svg_to_png
from reelgen.studio import look_measure

TMP = HERE / "tmp1080"
VAR = HERE / "variants"
GAP, PANEL_W, CAP_H = 10, 585, 64
BG = (24, 24, 24)


def to1080(im: Image.Image, dest):
    w, h = im.size
    im.convert("RGB").resize((1080, round(1080 * h / w)), Image.LANCZOS).save(dest)
    return dest


def trace(clean, svg, png, cfg, size):
    t0 = time.time()
    vtracer.convert_file(str(clean), str(svg), vtracer.Config(**cfg))
    trace_s = time.time() - t0
    text = svg.read_text()
    t0 = time.time()
    svg_to_png(svg, png, *size)
    render_s = time.time() - t0
    paths = svg_paths(text)
    return {"trace_s": round(trace_s, 2), "render_s": round(render_s, 2), "paths": len(paths),
            "svg_kb": round(svg.stat().st_size / 1024, 1), "fills": len({f.lower() for _, f in paths})}


def masked_overlays(ui, w):
    boxes = [d["box"] for d in ui.get("details", {}).values() if d.get("used")]
    boxes += list(ui.get("bands", {}).values()) + list(ui.get("manual", {}).values())
    s = 1080 / w
    return [[(b[0] - 20) * s, (b[1] - 20) * s, (b[2] + 20) * s, (b[3] + 20) * s] for b in boxes]


def measure(name, tag, png, heat_clean, ref_clean1080, ref_orig1080, overlays, size, palette=None):
    ours = to1080(Image.open(png), TMP / f"{name}_{tag}_ours.png")
    clean = np.asarray(Image.open(HERE / f"{name}_clean.png").convert("RGB"), dtype=np.float32)
    render = np.asarray(Image.open(png).convert("RGB").resize(size, Image.LANCZOS), dtype=np.float32)
    out = {"diff_full": round(float(np.abs(clean - render).mean() / 255), 5)}
    d = look_measure.diff_map(ref_clean1080, ours, [], heat_clean)
    out["diff_map_clean"] = round(d["mean"], 5)
    out["hot"] = d["hot"]
    m = look_measure.diff_map(ref_orig1080, ours, overlays, TMP / f"{name}_{tag}_masked_diff.png")
    out["diff_map_original_masked"] = round(m["mean"], 5)
    if palette:
        out["colour_masses"] = look_measure.colour_masses(ref_clean1080, ours, palette, [])
    return out


def captioned(panel: Image.Image, l1: str, l2: str = "") -> Image.Image:
    cap = Image.new("RGB", (panel.width, CAP_H), BG)
    from PIL import ImageDraw
    dr = ImageDraw.Draw(cap)
    dr.text((10, 6), l1, fill="white", font=font(22))
    if l2:
        dr.text((10, 36), l2, fill="white", font=font(18))
    out = Image.new("RGB", (panel.width, panel.height + CAP_H), BG)
    out.paste(panel, (0, 0))
    out.paste(cap, (0, panel.height))
    return out


def sheet(panels: list[Image.Image]) -> Image.Image:
    w = sum(p.width for p in panels) + GAP * (len(panels) - 1)
    out = Image.new("RGB", (w, max(p.height for p in panels)), BG)
    x = 0
    for p in panels:
        out.paste(p, (x, 0))
        x += p.width + GAP
    return out


def do_picture(name):
    clean_path = HERE / f"{name}_clean.png"
    clean = Image.open(clean_path).convert("RGB")
    W, H = clean.size
    ui = json.loads((HERE / f"{name}_ui.json").read_text())
    orig = art_image(name)
    TMP.mkdir(exist_ok=True)
    VAR.mkdir(exist_ok=True)
    ref_clean = to1080(clean, TMP / f"{name}_ref_clean.png")
    ref_orig = to1080(orig, TMP / f"{name}_ref_original.png")
    overlays = masked_overlays(ui, W)
    q = clean.quantize(8, method=Image.Quantize.MEDIANCUT, kmeans=4)
    pal = q.getpalette()[:24]
    palette = ["#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]) for i in range(8)]

    res = {"size": [W, H], "palette": palette, "levels": {}, "variants": {}}
    for lv, cfg in LEVELS.items():
        svg, png = HERE / f"{name}_trace_{lv}.svg", HERE / f"{name}_trace_{lv}.png"
        r = trace(clean_path, svg, png, cfg, (W, H))
        r.update(measure(name, lv, png, HERE / f"{name}_trace_{lv}_diff.png", ref_clean, ref_orig, overlays, (W, H), palette))
        res["levels"][lv] = r
    for key, cfg in VARIANTS.items():
        svg, png = VAR / f"{name}_{key}.svg", VAR / f"{name}_{key}.png"
        r = trace(clean_path, svg, png, cfg, (W, H))
        r.update(measure(name, key, png, VAR / f"{name}_{key}_diff.png", ref_clean, ref_orig, overlays, (W, H)))
        res["variants"][key] = r

    # compare sheet
    ph = round(PANEL_W * H / W)
    panels = [captioned(orig.resize((PANEL_W, ph), Image.LANCZOS), "original (app icons still on it)")]
    for lv in LEVELS:
        r = res["levels"][lv]
        im = Image.open(HERE / f"{name}_trace_{lv}.png").convert("RGB").resize((PANEL_W, ph), Image.LANCZOS)
        panels.append(captioned(im, lv, f"{r['paths']:,} paths · {r['svg_kb']:,.0f} KB · trace {r['trace_s']:.1f} s · "
                                       f"diff {r['diff_full'] * 100:.1f}%"))
    sheet(panels).save(HERE / f"{name}_trace_compare.png")

    # 3x zoom crops
    for label, (x0, y0, x1, y1) in ZOOMS[name].items():
        cw, ch = x1 - x0, y1 - y0
        ps = [captioned(clean.crop((x0, y0, x1, y1)).resize((3 * cw, 3 * ch), Image.LANCZOS), "original (clean)")]
        for lv in LEVELS:
            text = (HERE / f"{name}_trace_{lv}.svg").read_text()
            text = re.sub(r'width="\d+" height="\d+"',
                          f'width="{3 * cw}" height="{3 * ch}" viewBox="{x0} {y0} {cw} {ch}" preserveAspectRatio="none"',
                          text, count=1)
            tmp = TMP / f"{name}_zoom_{label}_{lv}.png"
            svg_to_png(text, tmp, 3 * cw, 3 * ch)
            ps.append(captioned(Image.open(tmp).convert("RGB"), lv))
        sheet(ps).save(HERE / f"{name}_zoom_{label}.png")

    (HERE / f"{name}_trace_metrics.json").write_text(json.dumps(res, indent=1))
    return res


def table(name, res):
    print(f"\n== {name}  {res['size'][0]}x{res['size'][1]}")
    print(f"{'run':20s} {'paths':>7s} {'KB':>7s} {'fills':>6s} {'trace s':>8s} {'render s':>8s} {'diff%':>6s} {'map_cl':>7s} {'map_orig':>8s}")
    for grp in ("levels", "variants"):
        for k, r in res[grp].items():
            print(f"{k:20s} {r['paths']:7,d} {r['svg_kb']:7,.0f} {r['fills']:6d} {r['trace_s']:8.2f} {r['render_s']:8.2f} "
                  f"{r['diff_full'] * 100:6.2f} {r['diff_map_clean'] * 100:7.2f} {r['diff_map_original_masked'] * 100:8.2f}")
    print("colour shares % (palette: reference / fine / medium / coarse)")
    by = {lv: {m["hex"]: m for m in res["levels"][lv]["colour_masses"]} for lv in LEVELS}
    for hx in res["palette"]:
        ref = by["fine"][hx]["reference"] * 100
        print(f"  {hx}  {ref:6.1f}  " + "  ".join(f"{by[lv][hx]['ours'] * 100:6.1f}" for lv in LEVELS))


def main():
    for name in PICS:
        table(name, do_picture(name))


if __name__ == "__main__":
    main()
