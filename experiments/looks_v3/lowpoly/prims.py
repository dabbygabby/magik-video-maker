"""Primitive builders for the low-poly kit: every function returns (vertices (N, 3), faces (M, 3)).

Facets are deliberate (few sides, few subdivisions) and vertices get a seeded jitter, so the shading breaks into
flat planes. Winding does not matter: the renderer flips normals towards the camera.
"""
from __future__ import annotations

import zlib

import numpy as np

from render import Mesh, hex_rgb, unit

SEED = 7


def rng_for(name: str, seed: int = SEED) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(name.encode()) + seed)


# ---------------------------------------------------------------------------------------------------- transforms

def rot_x(deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def xf(vf, R=None, t=(0, 0, 0), pivot=(0, 0, 0)):
    """Rotate about `pivot`, then move by `t`."""
    v, f = vf
    p = np.asarray(pivot, dtype=np.float64)
    v = v - p
    if R is not None:
        v = v @ np.asarray(R).T
    return v + p + np.asarray(t, dtype=np.float64), f


def merge(parts):
    vs, fs, n = [], [], 0
    for v, f in parts:
        vs.append(v); fs.append(f + n); n += len(v)
    return np.concatenate(vs), np.concatenate(fs)


# ---------------------------------------------------------------------------------------------------- shapes

_ICO: dict = {}


def icosphere(sub: int = 1):
    """Unit sphere: 20 x 4^sub facets."""
    if sub in _ICO:
        return _ICO[sub]
    t = (1 + 5 ** 0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    v = [tuple(unit(p)) for p in v]
    for _ in range(sub):
        cache, nf = {}, []

        def mid(a, b):
            key = (min(a, b), max(a, b))
            if key not in cache:
                v.append(tuple(unit((np.array(v[a]) + np.array(v[b])) / 2)))
                cache[key] = len(v) - 1
            return cache[key]

        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    _ICO[sub] = (np.array(v, dtype=np.float64), np.array(f, dtype=np.int64))
    return _ICO[sub]


def blob(radii, sub=1, jitter=0.0, rng=None, center=(0, 0, 0), shape=None):
    """A faceted ball. `shape(dirs) -> points` replaces the plain ellipsoid when given."""
    d, f = icosphere(sub)
    v = shape(d) if shape is not None else d * np.asarray(radii, dtype=np.float64)
    if jitter and rng is not None:
        v = v + d * rng.normal(0, jitter, (len(d), 1)) * np.mean(np.abs(radii))
    return v + np.asarray(center, dtype=np.float64), f


def _ring_basis(axis):
    a = unit(axis)
    ref = np.array([0.0, 1.0, 0.0]) if abs(a[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = unit(np.cross(a, ref))
    return u, np.cross(a, u)


def limb(p0, p1, r0, r1, sides=6, rng=None, jitter=0.0, caps=True, segs=1, twist=0.0):
    """A tapered prism from p0 to p1 (arms, legs, trunks, branches)."""
    p0, p1 = np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
    u, w = _ring_basis(p1 - p0)
    v, f = [], []
    for s in range(segs + 1):
        k = s / segs
        c, r = p0 + (p1 - p0) * k, r0 + (r1 - r0) * k
        for i in range(sides):
            a = 2 * np.pi * (i + 0.5 * (s % 2) * 0) / sides + twist * k
            v.append(c + r * (np.cos(a) * u + np.sin(a) * w))
    v = np.array(v)
    if jitter and rng is not None:
        v = v + rng.normal(0, jitter, v.shape)
    for s in range(segs):
        for i in range(sides):
            a, b = s * sides + i, s * sides + (i + 1) % sides
            c, d = a + sides, b + sides
            f += [(a, b, c), (b, d, c)] if (i + s) % 2 else [(a, b, d), (a, d, c)]
    if caps:
        n = len(v)
        v = np.vstack([v, p0, p1])
        for i in range(sides):
            f.append((n, (i + 1) % sides, i))
            f.append((n + 1, segs * sides + i, segs * sides + (i + 1) % sides))
    return v, np.array(f, dtype=np.int64)


def lathe(profile, sides=8, sx=1.0, sz=1.0, gap=None, rng=None, jitter=0.0, phase=0.0):
    """Surface of revolution about y. profile: [(y, radius)...]. gap=(centre_deg, half_width_deg) leaves the facets
    whose middle falls inside that angle (measured from +z towards +x) out: an open jacket front."""
    v, f = [], []
    for y, r in profile:
        for i in range(sides):
            a = 2 * np.pi * (i + phase) / sides
            v.append((np.sin(a) * r * sx, y, np.cos(a) * r * sz))
    v = np.array(v, dtype=np.float64)
    if jitter and rng is not None:
        v = v + rng.normal(0, jitter, v.shape)
    for s in range(len(profile) - 1):
        for i in range(sides):
            if gap is not None:
                am = np.degrees(2 * np.pi * (i + 0.5 + phase) / sides)
                if abs((am - gap[0] + 180) % 360 - 180) < gap[1]:
                    continue
            a, b = s * sides + i, s * sides + (i + 1) % sides
            c, d = a + sides, b + sides
            f += [(a, b, c), (b, d, c)] if (i + s) % 2 else [(a, b, d), (a, d, c)]
    return v, np.array(f, dtype=np.int64)


def box(size, center=(0, 0, 0)):
    sx, sy, sz = (s / 2 for s in size)
    v = np.array([(x, y, z) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)], dtype=np.float64)
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4),
         (1, 5, 7), (1, 7, 3)]
    return v + np.asarray(center, dtype=np.float64), np.array(f, dtype=np.int64)


def cone(radius, height, sides=7, base_y=0.0, rng=None, jitter=0.0, skirt=0.0):
    """Cone with its base at base_y; `skirt` pushes every other base vertex out and down (ragged conifer tier)."""
    v = []
    for i in range(sides):
        a = 2 * np.pi * i / sides
        k = 1 + (skirt if i % 2 else 0)
        v.append((np.cos(a) * radius * k, base_y - (0.12 * height * skirt * 4 if i % 2 else 0), np.sin(a) * radius * k))
    v = np.array(v + [(0, base_y + height, 0), (0, base_y + 0.15 * height, 0)], dtype=np.float64)
    if jitter and rng is not None:
        v[:sides] += rng.normal(0, jitter, (sides, 3))
    f = []
    for i in range(sides):
        f += [(i, (i + 1) % sides, sides), ((i + 1) % sides, i, sides + 1)]
    return v, np.array(f, dtype=np.int64)


def disc(rx, ry, sides=10):
    """Flat fan in the xy plane, facing +z."""
    v = [(0.0, 0.0, 0.0)] + [(np.cos(2 * np.pi * i / sides) * rx, np.sin(2 * np.pi * i / sides) * ry, 0.0)
                             for i in range(sides)]
    f = [(0, 1 + i, 1 + (i + 1) % sides) for i in range(sides)]
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.int64)


def diamond(w, h, sides=4, low=0.35):
    """Bipyramid: flame tongue, ember."""
    v = [(np.cos(2 * np.pi * i / sides) * w, 0.0, np.sin(2 * np.pi * i / sides) * w) for i in range(sides)]
    v += [(0, h * (1 - low), 0), (0, -h * low, 0)]
    f = []
    for i in range(sides):
        f += [(i, (i + 1) % sides, sides), ((i + 1) % sides, i, sides + 1)]
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.int64)


def grid(xs, zs, height, rng=None, jitter=0.0, hjitter=0.0):
    """A sheet over the xz plane; height(x, z) gives y. Diagonals alternate at random so facets do not line up."""
    xs, zs = np.asarray(xs, dtype=np.float64), np.asarray(zs, dtype=np.float64)
    X, Z = np.meshgrid(xs, zs)
    if jitter and rng is not None:
        jx, jz = rng.uniform(-jitter, jitter, X.shape), rng.uniform(-jitter, jitter, Z.shape)
        jx[:, [0, -1]] = 0; jz[[0, -1], :] = 0
        dx = np.gradient(xs)[None, :]; dz = np.gradient(zs)[:, None]
        X, Z = X + jx * dx, Z + jz * dz
    Y = height(X, Z)
    if hjitter and rng is not None:
        Y = Y + rng.normal(0, hjitter, Y.shape)
    v = np.stack([X, Y, Z], axis=2).reshape(-1, 3)
    nx, nz = len(xs), len(zs)
    f = []
    flip = rng.random((nz, nx)) < 0.5 if rng is not None else np.zeros((nz, nx), dtype=bool)
    for j in range(nz - 1):
        for i in range(nx - 1):
            a, b, c, d = j * nx + i, j * nx + i + 1, (j + 1) * nx + i, (j + 1) * nx + i + 1
            f += [(a, b, c), (b, d, c)] if flip[j, i] else [(a, b, d), (a, d, c)]
    return v, np.array(f, dtype=np.int64)


def ray_hit(origin, dirs, v, f):
    """Distance along each ray (origin + t * dir) to the nearest facet of (v, f); inf when it misses."""
    o = np.asarray(origin, dtype=np.float64)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    e1, e2 = b - a, c - a
    out = np.full(len(dirs), np.inf)
    for k, d in enumerate(np.asarray(dirs, dtype=np.float64)):
        p = np.cross(d, e2)
        det = (e1 * p).sum(axis=1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = o - a
        u = (s * p).sum(axis=1) * inv
        q = np.cross(s, e1)
        w = (q @ d) * inv
        t = (e2 * q).sum(axis=1) * inv
        good = ok & (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9) & (t > 1e-9)
        if good.any():
            out[k] = t[good].min()
    return out


# ---------------------------------------------------------------------------------------------------- mesh factory

def mesh(name, vf, color, vary=0.06, emissive=0.0, layer="mid", group="", bias=0.0, recolor=None, glow=0.0,
         soft=0.0) -> Mesh:
    """Wrap (v, f) as a Mesh: one base colour, a seeded +-vary value change per facet, an optional
    recolor(centroids, colours) -> colours hook (bands, caps, hot cores)."""
    v, f = vf
    rng = rng_for(name)
    col = np.tile(hex_rgb(color) if isinstance(color, str) else np.asarray(color, dtype=np.float64), (len(f), 1))
    em = np.full(len(f), float(emissive))
    if recolor is not None:
        res = recolor(v[f].mean(axis=1), col, em)
        col, em = res if isinstance(res, tuple) else (res, em)
    if vary:
        col = np.clip(col * (1 + rng.uniform(-vary, vary, (len(f), 1))), 0, 1)
    return Mesh(name, np.asarray(v, dtype=np.float64), f, col, em, layer, group, bias, glow, soft)
