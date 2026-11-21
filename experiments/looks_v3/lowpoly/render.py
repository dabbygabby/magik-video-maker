"""A small software renderer: 3D triangles -> flat-shaded facets -> PNG (z-buffer) and SVG (painter-sorted polygons).

Kept simple on purpose so it ports to JavaScript: everything is "per facet" arithmetic on arrays.

    scene = Scene(meshes, lights, camera, sky)
    out = render(scene)            # out["layers"][name] = RGBA float image, out["svg"] = text, out["stats"]

A facet's colour = base colour x (hemisphere ambient + directional lights + point lights, all with a soft "wrap")
+ base colour x emissive. Normals are flipped towards the camera, so winding never matters. Layers ("far", "mid",
"front") are drawn separately so the page can blur them one by one for depth of field.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

LAYERS = ("far", "mid", "front")


def unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)


def hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0


@dataclass
class Mesh:
    name: str
    v: np.ndarray                 # (N, 3) world positions
    f: np.ndarray                 # (M, 3) vertex indices
    color: np.ndarray             # (M, 3) base colour per facet, sRGB 0..1
    emissive: np.ndarray          # (M,) 0 = only lit; > 0 = glows by itself (x base colour)
    layer: str = "mid"            # far | mid | front
    group: str = ""               # what moves together ("boy", "creature", ...)
    bias: float = 0.0             # painter-sort depth bias in world units (SVG only; + = drawn earlier)
    glow: float = 0.0             # 0..1: how much of this mesh feeds the glow layer (flames, lamp, embers)
    soft: float = 0.0             # 0..1: bend facet normals towards "away from the mesh's middle" (softer bevels)


@dataclass
class Lights:
    sky: tuple = (0.10, 0.12, 0.30)        # ambient on facets that face up
    ground: tuple = (0.10, 0.06, 0.05)     # ambient on facets that face down
    dirs: list = field(default_factory=list)     # [(direction towards the light, colour)]
    points: list = field(default_factory=list)   # [(position, colour, radius, reach)]: 1 / (1 + (d / radius)^2), 0 at reach
    wrap: float = 0.25                     # 0 = hard terminator, higher = softer
    exposure: float = 1.0
    # cheap stand-ins for soft shadows, all per facet:
    floor: tuple = (0.0, 1.0)              # (strength, height): facets low down that do not face up get darker
    occluders: list = field(default_factory=list)   # [(p0, p1, r_in, r_out, strength, skip_prefix)] dark near a capsule


class Camera:
    """Perspective (fov in degrees, vertical) or orthographic (ortho_height = world units shown top to bottom)."""

    def __init__(self, eye, target, fov=32.0, width=1080, height=1920, ortho_height=None, up=(0, 1, 0), near=0.3):
        self.eye = np.asarray(eye, dtype=np.float64)
        self.fwd = unit(np.asarray(target, dtype=np.float64) - self.eye)
        self.right = unit(np.cross(self.fwd, np.asarray(up, dtype=np.float64)))
        self.up = np.cross(self.right, self.fwd)
        self.width, self.height, self.near = width, height, near
        self.ortho_height = ortho_height
        self.focal = (height / 2) / np.tan(np.radians(fov) / 2)

    def project(self, P):
        """World points (..., 3) -> screen x, y (pixels, y down) and depth along the view direction."""
        d = np.asarray(P, dtype=np.float64) - self.eye
        xc, yc, zc = d @ self.right, d @ self.up, d @ self.fwd
        if self.ortho_height:
            s = self.height / self.ortho_height
            return self.width / 2 + s * xc, self.height / 2 - s * yc, zc
        z = np.maximum(zc, 1e-6)
        return self.width / 2 + self.focal * xc / z, self.height / 2 - self.focal * yc / z, zc

    def to_viewer(self, C):
        """Unit vectors from points C towards the viewer."""
        if self.ortho_height:
            return np.broadcast_to(-self.fwd, C.shape)
        return unit(self.eye - C)


@dataclass
class Scene:
    meshes: list
    lights: Lights
    camera: Camera
    sky: tuple = ("#08122f", "#111d42", "#313a69")   # top, middle, horizon (backdrop gradient, not triangles)
    horizon: float = 0.56                            # where the last stop sits, as a share of the height
    fx: dict = field(default_factory=dict)           # finishing hints: halos, washes, fire position (see post.py)


# ---------------------------------------------------------------------------------------------------- shading

def facets(meshes) -> dict:
    """All triangles of the meshes as flat arrays."""
    P = np.concatenate([m.v[m.f] for m in meshes]) if meshes else np.zeros((0, 3, 3))
    return {
        "P": P,
        "base": np.concatenate([m.color for m in meshes]) if meshes else np.zeros((0, 3)),
        "emis": np.concatenate([m.emissive for m in meshes]) if meshes else np.zeros(0),
        "bias": np.concatenate([np.full(len(m.f), m.bias) for m in meshes]) if meshes else np.zeros(0),
        "glow": np.concatenate([np.full(len(m.f), m.glow) for m in meshes]) if meshes else np.zeros(0),
        "soft": np.concatenate([np.full(len(m.f), m.soft) for m in meshes]) if meshes else np.zeros(0),
        "mid": np.concatenate([np.tile(m.v.mean(axis=0), (len(m.f), 1)) for m in meshes]) if meshes else np.zeros((0, 3)),
        "mesh": np.concatenate([np.full(len(m.f), i) for i, m in enumerate(meshes)]) if meshes else np.zeros(0, int),
    }


def normals(P, cam: Camera):
    n = unit(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]))
    c = P.mean(axis=1)
    back = (n * cam.to_viewer(c)).sum(axis=1) < 0
    n[back] *= -1
    return n, c


def seg_dist(c, p0, p1):
    """Distance from points c to the segment p0-p1."""
    p0, p1 = np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
    ab = p1 - p0
    t = np.clip(((c - p0) @ ab) / (ab @ ab + 1e-12), 0, 1)
    return np.linalg.norm(c - (p0 + t[:, None] * ab), axis=1)


def occlusion(n, c, lights: Lights, names=None, mesh_id=None) -> np.ndarray:
    """0..1 per facet: 1 = open, lower = tucked in near the floor or near an occluder capsule."""
    occ = np.ones(len(c))
    strength, height = lights.floor
    if strength:
        occ *= 1 - strength * np.clip(1 - c[:, 1] / height, 0, 1) * (1 - np.clip(n[:, 1], 0, 1))
    for p0, p1, r_in, r_out, k, skip in lights.occluders:
        t = np.clip((seg_dist(c, p0, p1) - r_in) / (r_out - r_in), 0, 1)
        dark = k * (1 - t * t * (3 - 2 * t))
        if skip and names is not None:
            mine = np.array([nm.startswith(skip) for nm in names])[mesh_id]
            dark = np.where(mine, 0.0, dark)
        occ *= 1 - dark
    return occ


def shade(P, base, emis, lights: Lights, cam: Camera, names=None, mesh_id=None, soft=None, mid=None) -> np.ndarray:
    """Flat colour per facet, sRGB 0..1."""
    n, c = normals(P, cam)
    if soft is not None and (soft > 0).any():
        n = unit(n * (1 - soft[:, None]) + unit(c - mid) * soft[:, None])
    w = lights.wrap
    up = n[:, 1:2] * 0.5 + 0.5
    L = up * np.asarray(lights.sky) + (1 - up) * np.asarray(lights.ground)
    for d, col in lights.dirs:
        k = np.clip(((n @ unit(d)) + w) / (1 + w), 0, None)
        L = L + k[:, None] * np.asarray(col)
    for pos, col, radius, reach in lights.points:
        to = np.asarray(pos) - c
        dist = np.linalg.norm(to, axis=1)
        k = np.clip(((n * to).sum(axis=1) / (dist + 1e-9) + w) / (1 + w), 0, None) / (1 + (dist / radius) ** 2)
        k = k * np.clip(1 - (dist / reach) ** 4, 0, 1) ** 2
        L = L + k[:, None] * np.asarray(col)
    L = L * occlusion(n, c, lights, names, mesh_id)[:, None]
    lin = base ** 2.2
    out = lin * (L * lights.exposure + emis[:, None])
    return np.clip(out, 0, 1) ** (1 / 2.2)


def three_tone(P, base, cam: Camera, tones=(1.0, 0.70, 0.45)) -> np.ndarray:
    """Isometric look: every facet gets one of three tones of its own colour (top, left side, right side)."""
    n, _ = normals(P, cam)
    side = np.where((n @ cam.right) < 0, 1, 2)
    idx = np.where(n[:, 1] > 0.55, 0, side)
    return np.clip(base * np.asarray(tones)[idx][:, None], 0, 1)


# ---------------------------------------------------------------------------------------------------- raster

def rasterize(xy, depth, W, H):
    """Z-buffer. xy (T, 3, 2) pixels, depth (T, 3). Returns the facet index per pixel (-1 = empty)."""
    idbuf = np.full((H, W), -1, dtype=np.int32)
    zbuf = np.zeros((H, W), dtype=np.float64)                 # holds 1/depth: bigger = nearer
    x, y = xy[:, :, 0], xy[:, :, 1]
    iz = 1.0 / np.maximum(depth, 1e-6)
    den = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
    ok = np.abs(den) > 1e-9
    den = np.where(ok, den, 1.0)
    a0, b0 = (y[:, 1] - y[:, 2]) / den, (x[:, 2] - x[:, 1]) / den
    a1, b1 = (y[:, 2] - y[:, 0]) / den, (x[:, 0] - x[:, 2]) / den
    c0, c1 = -(a0 * x[:, 2] + b0 * y[:, 2]), -(a1 * x[:, 2] + b1 * y[:, 2])
    d0, d1 = iz[:, 0] - iz[:, 2], iz[:, 1] - iz[:, 2]
    za, zb, zc = a0 * d0 + a1 * d1, b0 * d0 + b1 * d1, c0 * d0 + c1 * d1 + iz[:, 2]
    x0 = np.clip(np.floor(x.min(axis=1)), 0, W).astype(int)
    x1 = np.clip(np.ceil(x.max(axis=1)) + 1, 0, W).astype(int)
    y0 = np.clip(np.floor(y.min(axis=1)), 0, H).astype(int)
    y1 = np.clip(np.ceil(y.max(axis=1)) + 1, 0, H).astype(int)
    eps = -1e-7
    for i in np.nonzero(ok & (x1 > x0) & (y1 > y0))[0]:
        xs = np.arange(x0[i], x1[i]) + 0.5
        ys = np.arange(y0[i], y1[i]) + 0.5
        l0 = (a0[i] * xs)[None, :] + (b0[i] * ys + c0[i])[:, None]
        l1 = (a1[i] * xs)[None, :] + (b1[i] * ys + c1[i])[:, None]
        m = (l0 >= eps) & (l1 >= eps) & (l0 + l1 <= 1 - eps)
        if not m.any():
            continue
        z = (za[i] * xs)[None, :] + (zb[i] * ys + zc[i])[:, None]
        zs = zbuf[y0[i]:y1[i], x0[i]:x1[i]]
        m &= z > zs
        zs[m] = z[m]
        idbuf[y0[i]:y1[i], x0[i]:x1[i]][m] = i
    return idbuf


def _down(a, ss):
    if ss == 1:
        return a
    h, w = a.shape[0] // ss, a.shape[1] // ss
    return a.reshape(h, ss, w, ss, -1).mean(axis=(1, 3))


def sky_image(scene: Scene) -> np.ndarray:
    """Backdrop gradient (H, W, 3), 0..1. CSS: linear-gradient(top, middle, horizon)."""
    W, H = scene.camera.width, scene.camera.height
    top, mid, low = (hex_rgb(c) for c in scene.sky)
    t = np.clip(np.linspace(0, 1, H) / scene.horizon, 0, 1)[:, None]
    col = np.where(t < 0.5, top + (mid - top) * (t / 0.5), mid + (low - mid) * ((t - 0.5) / 0.5))
    return np.broadcast_to(col[:, None, :], (H, W, 3)).copy()


# ---------------------------------------------------------------------------------------------------- render

def render(scene: Scene, ss: int = 2, mode: str = "facets", svg: bool = True) -> dict:
    """mode: "facets" (lit, flat per facet) or "iso" (three tones per colour).
    Returns layers (RGBA float, premultiplied), emissive-only layers (RGB), the SVG text and the numbers."""
    cam = scene.camera
    W, H = cam.width, cam.height
    t_start = time.perf_counter()
    out = {"layers": {}, "glow": {}, "stats": {}, "polys": {}}
    times = {"shade": 0.0, "project": 0.0, "raster": 0.0, "svg": 0.0}
    n_tri = n_vis = 0
    for layer in LAYERS:
        meshes = [m for m in scene.meshes if m.layer == layer]
        fa = facets(meshes)
        P = fa["P"]
        if not len(P):
            out["layers"][layer] = np.zeros((H, W, 4))
            out["glow"][layer] = np.zeros((H, W, 3))
            out["polys"][layer] = None
            continue
        t0 = time.perf_counter()
        names = [m.name for m in meshes]
        col = (three_tone(P, fa["base"], cam) if mode == "iso"
               else shade(P, fa["base"], fa["emis"], scene.lights, cam, names, fa["mesh"], fa["soft"], fa["mid"]))
        times["shade"] += time.perf_counter() - t0
        t0 = time.perf_counter()
        sx, sy, sz = cam.project(P)
        keep = (sz > cam.near).all(axis=1)
        keep &= (sx.max(axis=1) > 0) & (sx.min(axis=1) < W) & (sy.max(axis=1) > 0) & (sy.min(axis=1) < H)
        sx, sy, sz, col, emis, glo = sx[keep], sy[keep], sz[keep], col[keep], fa["emis"][keep], fa["glow"][keep]
        bias, mesh_id = fa["bias"][keep], fa["mesh"][keep]
        xy = np.stack([sx, sy], axis=2)
        times["project"] += time.perf_counter() - t0
        t0 = time.perf_counter()
        idbuf = rasterize(xy * ss, sz, W * ss, H * ss)
        times["raster"] += time.perf_counter() - t0
        hit = idbuf >= 0
        rgb = np.zeros((H * ss, W * ss, 3))
        rgb[hit] = col[idbuf[hit]]
        alpha = hit.astype(np.float64)[:, :, None]
        out["layers"][layer] = np.concatenate([_down(rgb, ss), _down(alpha, ss)], axis=2)   # premultiplied
        glow = np.zeros((H * ss, W * ss, 3))
        if mode != "iso" and (glo > 0).any():
            glow[hit] = (col * glo[:, None])[idbuf[hit]]
        out["glow"][layer] = _down(glow, ss)
        visible = np.zeros(len(col), dtype=bool)
        visible[np.unique(idbuf[hit])] = True
        n_tri += len(P)
        n_vis += int(visible.sum())
        out["polys"][layer] = {"xy": xy[visible], "depth": sz[visible], "col": col[visible], "bias": bias[visible],
                               "mesh": mesh_id[visible], "names": names, "emis": emis[visible]}
    t0 = time.perf_counter()
    if svg:
        out["svg"] = to_svg(scene, out["polys"])
    times["svg"] = time.perf_counter() - t0
    out["stats"] = {"triangles": n_tri, "visible": n_vis, "seconds": time.perf_counter() - t_start,
                    **{k + "_s": v for k, v in times.items()}, "svg_bytes": len(out.get("svg", "").encode())}
    return out


def painter_order(poly) -> np.ndarray:
    """Far to near by the facet's mean depth (plus the mesh's bias)."""
    return np.argsort(-(poly["depth"].mean(axis=1) + poly["bias"]), kind="stable")


def _hex(c) -> str:
    r, g, b = (int(round(float(v) * 255)) for v in c)
    return f"#{r:02x}{g:02x}{b:02x}"


def to_svg(scene: Scene, polys: dict, seam: float = 0.8) -> str:
    """Flat polygons, one <g> per layer (so CSS can blur a layer), painter-sorted. Each polygon is stroked in its own
    colour (`seam` px) so no hairlines show between neighbours."""
    W, H = scene.camera.width, scene.camera.height
    top, mid, low = scene.sky
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
             f'<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
             f'<stop offset="{scene.horizon / 2:.3f}" stop-color="{mid}"/>'
             f'<stop offset="{scene.horizon:.3f}" stop-color="{low}"/></linearGradient></defs>',
             f'<rect width="{W}" height="{H}" fill="url(#sky)"/>']
    for layer in LAYERS:
        poly = polys.get(layer)
        parts.append(f'<g id="layer-{layer}" stroke-width="{seam}" stroke-linejoin="round">')
        if poly is not None:
            xy = np.round(poly["xy"], 1)
            for i in painter_order(poly):
                c = _hex(poly["col"][i])
                (ax, ay), (bx, by), (cx, cy) = xy[i]
                parts.append(f'<path fill="{c}" stroke="{c}" d="M{ax:g} {ay:g}L{bx:g} {by:g}L{cx:g} {cy:g}z"/>')
        parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts)


def flatten(scene: Scene, out: dict) -> np.ndarray:
    """Sky + the three layers composited without any finishing (H, W, 3) 0..1."""
    img = sky_image(scene)
    for layer in LAYERS:
        la = out["layers"][layer]
        img = la[:, :, :3] + img * (1 - la[:, :, 3:4])
    return img


def to_png(img: np.ndarray, path) -> None:
    from PIL import Image
    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)
