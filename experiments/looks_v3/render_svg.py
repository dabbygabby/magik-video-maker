"""Render an SVG file (or SVG text) to a PNG with the headless Chrome the project already uses. No network.

    from render_svg import svg_to_png
    svg_to_png("drawing.svg", "drawing.png", width=1170, height=2280)

The SVG is scaled to fill width x height (give the same aspect as its viewBox). Local fonts in assets/fonts are
available as ReelTitle (Poppins ExtraBold), ReelRound (Baloo 2 ExtraBold), ReelGrotesk, ReelHand, plus anything in
assets/fonts/google under its own family name.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

_BROWSER: str | None = None


def _browser() -> str:
    global _BROWSER
    if _BROWSER is None:
        from reelgen import render
        from reelgen.config import load_config
        _BROWSER = render.browser_path(load_config())
    return _BROWSER


def _font_css() -> str:
    fonts = [("ReelTitle", "Poppins-ExtraBold.ttf", 800, "normal"), ("ReelRound", "Baloo2-ExtraBold.ttf", 800, "normal"),
             ("ReelGrotesk", "BricolageGrotesque.ttf", 400, "normal"), ("ReelHand", "Caveat.ttf", 400, "normal")]
    css = ""
    for fam, f, w, st in fonts:
        p = ROOT / "assets/fonts" / f
        if p.is_file():
            css += f'@font-face{{font-family:"{fam}";src:url("{p.as_uri()}");font-weight:{w};font-style:{st}}}'
    try:
        for f in json.loads((ROOT / "assets/fonts/google/fonts.json").read_text()):
            p = ROOT / f["file"]
            if p.is_file():
                css += (f'@font-face{{font-family:"{f["family"]}";src:url("{p.as_uri()}");font-weight:{f["weight"]};'
                        f'font-style:{"italic" if f.get("italic") else "normal"}}}')
    except (OSError, ValueError):
        pass
    return css


def svg_to_png(svg, out, width: int, height: int, background: str = "transparent", timeout: float = 90.0) -> Path:
    text = Path(svg).read_text(encoding="utf-8") if not str(svg).lstrip().startswith("<") else str(svg)
    out = Path(out).resolve()
    page = (f'<!doctype html><html><head><meta charset="utf-8"><style>{_font_css()}html,body{{margin:0;background:{background}}}'
            f'svg{{display:block;width:{width}px;height:{height}px}}</style></head><body>{text}</body></html>')
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "page.html"
        html.write_text(page, encoding="utf-8")
        cmd = [_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
               "--default-background-color=00000000", f"--window-size={width},{height}", f"--user-data-dir={tmp}/profile",
               f"--screenshot={out}", html.as_uri()]
        subprocess.run(cmd, check=True, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not out.is_file():
        raise RuntimeError("the browser wrote no screenshot")
    return out


if __name__ == "__main__":
    src, dest, w, h = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    print(svg_to_png(src, dest, w, h))
