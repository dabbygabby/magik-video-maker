"""Step 2: trace the clean presenter with vtracer (1.0 pre-release API) and render it back.

The paper behind him (cream with a fine 6 px dot grid) is flattened first: it is not part of the drawing and would
trace into thousands of specks. The figure and its dotted shadow are kept as they are.

    .venv/bin/python experiments/looks_v3/presenter/s2_trace.py            # tries the settings, writes traced_raw.*
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import vtracer
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
sys.path.insert(0, str(HERE.parent))
from render_svg import svg_to_png  # noqa: E402

PAPER = (236, 234, 230)                 # #ECEAE6


def flood(passable: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """Pixels of `passable` connected (4-neighbour) to `seeds`."""
    reach = seeds & passable
    while True:
        grown = reach.copy()
        grown[1:] |= reach[:-1]
        grown[:-1] |= reach[1:]
        grown[:, 1:] |= reach[:, :-1]
        grown[:, :-1] |= reach[:, 1:]
        grown &= passable
        if (grown == reach).all():
            return reach
        reach = grown


def cut_out(clean: Path) -> dict:
    """Split the clean crop into figure / dotted shadow / paper. Paper and shadow dots are grey (no colour), the
    figure's outline colours are not, so: everything grey that connects to the top-left corner is outside him."""
    a = np.asarray(Image.open(clean).convert("RGB")).astype(np.int16)
    sat = a.max(axis=2) - a.min(axis=2)
    lum = a.mean(axis=2)
    grey = (sat < 13) | ((lum > 185) & (sat < 24))          # the paper has a faint warm glow near the top
    seeds = np.zeros(grey.shape, dtype=bool)
    seeds[0, :] = seeds[:, 0] = seeds[:, -1] = True
    seeds[-1, :60] = True                                   # bottom row left of the jacket; the t-shirt is grey too
    outside = flood(grey, seeds)
    # close pin-holes the antialiased outline leaves, then take the figure as one solid piece
    fig = ~outside
    fig = np.asarray(Image.fromarray((fig * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5))) > 127
    fig = flood(fig, _largest_seed(fig))
    # the glasses are grey too and the flood leaks into the frame along the arm at the ear: close gaps up to 10 px
    # wide (the frame is 8), then fill what is now enclosed
    im_f = Image.fromarray((fig * 255).astype(np.uint8))
    closed = np.asarray(im_f.filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.MinFilter(11))) > 127
    seeds2 = np.zeros_like(fig)
    seeds2[0, :] = seeds2[:, 0] = seeds2[:, -1] = True
    fig = ~flood(~closed, seeds2)
    dots = (~fig) & (lum < 140)                             # the paper itself darkens to ~175 near the bottom
    # shadow region = where dots are, closed over the gaps between dots (period 6); only the band that reaches the
    # right edge of the crop counts (antialiased slivers along the rest of the outline are not shadow)
    reg = Image.fromarray((dots * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(7))
    band = (np.asarray(reg) > 127) & ~fig
    seeds3 = np.zeros_like(fig)
    seeds3[:, -40:] = True
    shadow = flood(band, seeds3)
    shadow = (np.asarray(Image.fromarray((shadow * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 127) & ~fig
    dots = (~fig) & (lum < 185) & shadow
    out = a.copy()
    out[~fig & ~dots] = PAPER
    # antialiased dot edges: keep the dots' own pixels, lighten nothing else
    soft = (~fig) & (lum < 215) & shadow
    out[soft] = a[soft]
    Image.fromarray(out.astype(np.uint8)).save(WORK / "presenter_cut.png")
    Image.fromarray((fig * 255).astype(np.uint8)).save(WORK / "figure_mask.png")
    Image.fromarray((shadow * 255).astype(np.uint8)).save(WORK / "shadow_mask.png")
    rgba = np.dstack([a.astype(np.uint8), (fig * 255).astype(np.uint8)])
    Image.fromarray(rgba, "RGBA").save(WORK / "figure_only.png")
    return {"figure_px": int(fig.sum()), "shadow_px": int(shadow.sum()), "size": [a.shape[1], a.shape[0]]}


def _largest_seed(mask: np.ndarray) -> np.ndarray:
    seeds = np.zeros_like(mask)
    seeds[mask.shape[0] // 2, mask.shape[1] // 2] = True     # the face is at the centre of the crop
    return seeds


SETTINGS = {
    "default_1x": dict(scale=1),
    "default_2x": dict(scale=2),
    "fine_2x": dict(scale=2, filter_speckle=6, color_precision=7, layer_difference=8, corner_threshold=60,
                    length_threshold=4.0, splice_threshold=45, path_precision=2),
    "coarse_2x": dict(scale=2, filter_speckle=10, color_precision=5, layer_difference=24, path_precision=1),
    "mid_2x": dict(scale=2, filter_speckle=8, color_precision=6, layer_difference=12, path_precision=1),
    "mid_3x": dict(scale=3, filter_speckle=12, color_precision=6, layer_difference=12, path_precision=1),
    "poster_2x": dict(scale=2, preset="poster"),
    "colors32_2x": dict(scale=2, filter_speckle=8, max_colors=32, path_precision=1),
    "cutout_2x": dict(scale=2, filter_speckle=8, color_precision=6, layer_difference=12, path_precision=1,
                      hierarchical="cutout"),
    # same as fine_2x but shapes do not overlap: step 3 groups this one into parts
    "fine_cutout_2x": dict(scale=2, filter_speckle=6, color_precision=7, layer_difference=8, path_precision=2,
                           hierarchical="cutout"),
}


def trace(src: Path, name: str, opts: dict) -> dict:
    opts = dict(opts)
    scale = opts.pop("scale", 1)
    preset = opts.pop("preset", None)
    im = Image.open(src).convert("RGBA")
    if scale != 1:
        im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    cfg = getattr(vtracer.Config, preset)() if preset else vtracer.Config(clustering="color-cluster", hierarchical="stacked", mode="spline")
    for k, v in opts.items():
        setattr(cfg, k, v)
    t = time.time()
    svg = cfg.convert_pixels(im.tobytes(), im.width, im.height)
    secs = time.time() - t
    # one viewBox for every variant: the crop's own pixel size, whatever the tracing scale
    w0, h0 = im.width // scale, im.height // scale
    svg = re.sub(r"<svg[^>]*>", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {im.width} {im.height}" width="{w0}" height="{h0}">', svg, count=1)
    out = WORK / f"trace_{name}.svg"
    out.write_text(svg)
    png = svg_to_png(out, WORK / f"trace_{name}.png", w0, h0)
    ref = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    got = np.asarray(Image.open(png).convert("RGB")).astype(np.float32)
    err = float(np.abs(ref - got).mean())
    return {"name": name, "paths": svg.count("<path"), "kb": round(len(svg) / 1024, 1), "mean_abs_err": round(err, 2),
            "trace_s": round(secs, 2), "scale": scale}


def main() -> None:
    t0 = time.time()
    info = cut_out(HERE / "presenter_clean.png")
    print(info)
    rows = []
    for name, opts in SETTINGS.items():
        try:
            rows.append(trace(WORK / "presenter_cut.png", name, opts))
        except Exception as e:                                # an alpha API: report what a setting does not accept
            rows.append({"name": name, "error": f"{type(e).__name__}: {e}"})
        print(rows[-1])
    best = "fine_2x"                                         # lowest error among the settings that keep soft shading
    svg = (WORK / f"trace_{best}.svg").read_text()
    (HERE / "traced_raw.svg").write_text(svg)
    svg_to_png(HERE / "traced_raw.svg", HERE / "traced_raw.png", info["size"][0], info["size"][1])
    print("traced_raw.svg:", svg.count("<path"), "paths,", round(len(svg) / 1024), "KB")
    (WORK / "s2_report.json").write_text(json.dumps({"cut": info, "settings": {k: v for k, v in SETTINGS.items()},
                                                     "results": rows, "seconds": round(time.time() - t0, 1)}, indent=1))


if __name__ == "__main__":
    main()
