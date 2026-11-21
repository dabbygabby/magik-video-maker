"""Trace a picture to SVG with vtracer, using the settings the experiments settled on.

    from reelgen.looktrace.trace import trace_image
    info = trace_image(Path("1_clean.png"), Path("1.svg"))             # medium detail, cutout
    info = trace_image(crop_png, svg, level="fine", mode="stacked", scale=2)

    python -m reelgen.looktrace.trace <png> <svg> [level] [mode]

Settings (experiments/looks_v3/trace/REPORT.md, vtracer 1.0.0-alpha.4):
- `color_precision` is always 8. At the library's default of 6 a dark picture collapses into one muddy background
  (11.5 % mean error against 2.1 %) and close tones merge (a beard into skin).
- Detail is `filter_speckle` (smallest patch kept, px) and `layer_difference` (colour step): fine 4 / 8,
  medium 8 / 24, coarse 16 / 48. On a 1170 x 2280 picture that is about 11,000 / 1,500 / 300 paths.
- `mode="cutout"` (default): no two shapes overlap, so shapes can be regrouped and measured freely. `"stacked"`:
  big shapes continue under smaller ones (fewer seams, but regrouping a stacked trace changes the picture).
- `simplify=1.0, path_precision=1`: same error, the file is about 60 % smaller.

The SVG always carries a `viewBox` in the INPUT picture's pixels. `scale` enlarges the picture before tracing (small
crops trace more smoothly at 2x) and the viewBox is that enlarged size, so `scale=2` coordinates are 2x the input's.
Tracing cannot keep soft glow (it becomes bands), halftone, or text under about 25 px.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

LEVELS: dict[str, dict] = {
    "fine": dict(color_precision=8, filter_speckle=4, layer_difference=8, simplify=1.0, path_precision=1),
    "medium": dict(color_precision=8, filter_speckle=8, layer_difference=24, simplify=1.0, path_precision=1),
    "coarse": dict(color_precision=8, filter_speckle=16, layer_difference=48, simplify=1.0, path_precision=1),
}
MODES = ("cutout", "stacked")
_ROOT = re.compile(r"<svg\b[^>]*>")
_PATH = re.compile(r"<path\b")


def count_paths(svg_text: str) -> int:
    return len(_PATH.findall(svg_text))


def trace_image(png: Path, svg: Path, *, level: str = "medium", mode: str = "cutout", scale: int = 1) -> dict:
    """Trace `png` into `svg`. Returns {"paths", "bytes", "seconds", "width", "height"} (size = the SVG's viewBox)."""
    import vtracer
    from PIL import Image

    if level not in LEVELS:
        raise ValueError(f"level must be one of {sorted(LEVELS)}, not {level!r}")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, not {mode!r}")
    if not isinstance(scale, int) or scale < 1:
        raise ValueError("scale must be a whole number >= 1")
    png, svg = Path(png), Path(svg)
    svg.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    im = Image.open(png).convert("RGBA")
    if scale > 1:
        im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    w, h = im.size
    cfg = vtracer.Config(hierarchical=mode, mode="spline", **LEVELS[level])
    text = vtracer.convert_pixels(im.tobytes(), w, h, cfg)
    root = _ROOT.search(text)
    if root is None:
        raise RuntimeError("vtracer returned no <svg> element")
    text = (text[:root.start()] + f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            + text[root.end():])
    svg.write_text(text, encoding="utf-8")
    return {"paths": count_paths(text), "bytes": svg.stat().st_size, "seconds": round(time.time() - t0, 2),
            "width": w, "height": h}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print("usage: python -m reelgen.looktrace.trace <png> <svg> [fine|medium|coarse] [cutout|stacked]")
        return 2
    r = trace_image(Path(args[0]), Path(args[1]), level=args[2] if len(args) > 2 else "medium",
                    mode=args[3] if len(args) > 3 else "cutout")
    print(f"{args[1]}: {r['paths']} paths, {r['bytes'] // 1024} KB, {r['seconds']} s, viewBox 0 0 {r['width']} {r['height']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
