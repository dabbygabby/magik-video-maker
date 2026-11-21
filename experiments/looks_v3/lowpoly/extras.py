"""Everything the same geometry gives for free: turned characters, a moved light, a wireframe and an isometric
version, plus the checks and timings for the report.

    .venv/bin/python experiments/looks_v3/lowpoly/extras.py      # turns.png, styles.png, compare.png, numbers.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT))

import scene as S                                                   # noqa: E402
from post import blur, finish, screen                               # noqa: E402
from render import LAYERS, Camera, facets, flatten, painter_order, render, shade, to_png   # noqa: E402

FONT = ROOT / "assets" / "fonts" / "Poppins-ExtraBold.ttf"


def pil(img: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))


def sheet(panels, labels, path, panel_w=540):
    """Panels side by side with a caption strip under each."""
    font = ImageFont.truetype(str(FONT), 26)
    ims = [p.resize((panel_w, round(p.height * panel_w / p.width)), Image.LANCZOS) for p in panels]
    gap, strip = 16, 56
    out = Image.new("RGB", (len(ims) * panel_w + (len(ims) - 1) * gap, ims[0].height + strip), (14, 14, 18))
    d = ImageDraw.Draw(out)
    for i, (im, label) in enumerate(zip(ims, labels)):
        x = i * (panel_w + gap)
        out.paste(im, (x, 0))
        w = d.textlength(label, font=font)
        d.text((x + (panel_w - w) / 2, im.height + 10), label, font=font, fill=(235, 235, 240))
    out.save(path)


def wireframe(scene, out, ss=2) -> Image.Image:
    """Edges and vertex dots of the visible facets on a dark ground. Each facet is first filled with the ground
    colour, so nearer facets hide the lines behind them. SVG: the same polygons with fill = background, a stroke."""
    W, H = scene.camera.width, scene.camera.height
    bg = (7, 10, 24)
    im = Image.new("RGB", (W * ss, H * ss), bg)
    d = ImageDraw.Draw(im)
    for layer in LAYERS:
        poly = out["polys"][layer]
        if poly is None:
            continue
        xy = poly["xy"] * ss
        line = np.clip(poly["col"] * 1.5 + 0.24, 0, 1)
        dot = np.clip(poly["col"] * 1.0 + 0.62, 0, 1)
        thin = layer == "far"
        for i in painter_order(poly):
            pts = [tuple(p) for p in xy[i]]
            c = tuple(int(v * 255) for v in line[i])
            d.polygon(pts, fill=bg)
            d.line(pts + [pts[0]], fill=c, width=1 if thin else 2)
            if not thin:
                r = 4
                cd = tuple(int(v * 255) for v in dot[i])
                for (x, y) in pts:
                    d.ellipse((x - r, y - r, x + r, y + r), fill=cd)
    a = np.asarray(im.resize((W, H), Image.LANCZOS), dtype=np.float64) / 255
    return pil(screen(a, blur(a, 5) * 0.55))                         # CSS: a blurred copy on top, mix-blend-mode: screen


def isometric() -> Image.Image:
    """The same meshes under an orthographic camera at the classic angle, three tones per colour."""
    from prims import grid, mesh, rng_for
    scene = S.build()
    target = np.array([-0.05, 1.25, 0.45])
    a, e = np.radians(45), np.radians(35.264)
    eye = target + 30 * np.array([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)])
    scene.camera = Camera(eye, target, width=S.W, height=S.H, ortho_height=6.2)
    scene.sky = ("#141b3c", "#141b3c", "#141b3c")
    scene.meshes = [m for m in scene.meshes if not m.name.startswith(("moon", "cloud"))]
    apron = grid(np.linspace(-12, 12, 40), np.linspace(-12, 12, 40), lambda X, Z: S.ground_h(X, Z) - 0.06,
                 rng_for("ground.apron"), 0.4, 0.03)             # more snow, so the tilted view has no bare corners
    scene.meshes.insert(0, mesh("ground.apron", apron, S.SNOW, vary=0.05, layer="far", bias=60))
    out = render(scene, mode="iso", svg=False)
    return pil(flatten(scene, out))


def svg_check() -> dict:
    """Draw final.svg with the browser and count the pixels that differ from the z-buffer picture."""
    from render_svg import svg_to_png
    t0 = time.perf_counter()
    svg_to_png(HERE / "final.svg", HERE / "final_svg.png", S.W, S.H)
    secs = time.perf_counter() - t0
    a = np.asarray(Image.open(HERE / "final_svg.png").convert("RGB"), dtype=np.int16)
    b = np.asarray(Image.open(HERE / "final_flat.png").convert("RGB"), dtype=np.int16)
    diff = np.abs(a - b).max(axis=2)
    return {"svg_pixels_off_pct": round(float((diff > 40).mean() * 100), 2), "browser_seconds": round(secs, 2)}


def timings() -> dict:
    """What one frame costs in this (Python) renderer."""
    t0 = time.perf_counter()
    scene = S.build()
    t_build = time.perf_counter() - t0
    t0 = time.perf_counter()
    S.build_boy(head_yaw=30, blink=1.0, mouth="half")                 # rebuilding one character with a new pose
    t_boy = time.perf_counter() - t0
    out = render(scene)
    st = out["stats"]
    fa = facets(scene.meshes)
    reps = 20
    t0 = time.perf_counter()
    for _ in range(reps):
        col = shade(fa["P"], fa["base"], fa["emis"], scene.lights, scene.camera)
        sx, sy, sz = scene.camera.project(fa["P"])
        np.argsort(-sz.mean(axis=1))
    t_frame = (time.perf_counter() - t0) / reps
    t0 = time.perf_counter()
    finish(scene, out)
    t_finish = time.perf_counter() - t0
    return {"triangles": st["triangles"], "visible_facets": st["visible"], "meshes": len(scene.meshes),
            "build_scene_ms": round(t_build * 1000, 1), "rebuild_boy_ms": round(t_boy * 1000, 1),
            "shade_project_sort_ms": round(t_frame * 1000, 1), "zbuffer_raster_s": round(st["raster_s"], 2),
            "svg_write_ms": round(st["svg_s"] * 1000, 1), "svg_kb": round(st["svg_bytes"] / 1024),
            "finishing_numpy_s": round(t_finish, 2), "render_total_s": round(st["seconds"], 2)}


def main():
    # 1. turned characters and a moved light, all from the same builders
    panels = []
    for kw in (dict(turn=-25.0), dict(turn=25.0), dict(light_side=1.0)):
        if "--styles-only" in sys.argv:
            break
        img, _ = S.draw(S.build(**kw), svg=False)
        panels.append(pil(img))
    if panels:
        sheet(panels, ["boy + creature turned -25°", "turned +25°", "fire light moved right"], HERE / "turns.png")

    # 2. three styles from one geometry
    scene = S.build()
    out = render(scene, svg=False)
    facets_img = Image.open(HERE / "final.png").convert("RGB")
    sheet([facets_img, wireframe(scene, out), isometric()], ["low-poly facets", "wireframe mesh", "isometric, 3 tones"],
          HERE / "styles.png")

    # 3. reference | final
    from reelgen.studio import look_measure as lm
    lm.compare_image(HERE / "ref_916.png", HERE / "final.png", HERE / "compare.png")

    # 4. numbers
    nums = timings()
    nums.update(svg_check())
    bench = HERE / "canvas_bench.json"
    if bench.is_file():
        nums["canvas_in_page"] = json.loads(bench.read_text())
    (HERE / "numbers.json").write_text(json.dumps(nums, indent=2))
    print(json.dumps({k: v for k, v in nums.items() if k != "canvas_in_page"}, indent=2))


if __name__ == "__main__":
    main()
