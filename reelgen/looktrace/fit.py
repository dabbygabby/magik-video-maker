"""Recover clean vector shapes (circle, ellipse, rounded rectangle, smooth path) from a picture region.

Coordinate convention (one, everywhere): continuous picture coordinates, x to the right, y down, where pixel (column i,
row j) covers x in [i, i+1] and y in [j, j+1]. Its centre is (i + 0.5, j + 0.5) and the picture's top-left corner is
(0, 0). An SVG whose viewBox is ``0 0 width height`` and that is shown at width x height pixels therefore lands exactly
on the picture: ``shape_svg`` output needs no offset. ``rasterise`` follows the same convention.

Pipeline: ``outline`` (pixel-boundary of a mask) -> ``edge_points`` (the true sub-pixel edge, found in the picture's
own colours) -> ``fit_circle`` / ``fit_ellipse`` / ``fit_roundrect`` / ``fit_path`` -> ``best_shape`` (simplest that
fits) -> ``shape_svg``.

Run indices: ``edge_points`` returns ``runs`` as half-open index ranges ``(start, end)`` (end excluded) into its arrays
of ``pts``; ``fit_path(pts, runs)`` takes the same indices (all points, ok or not).

Rotations are in degrees, in the SVG sense: positive turns clockwise on screen (y down). An ellipse / rect with
rotation ``rot`` has its local x axis (rx / w) along (cos rot, sin rot). Fitted shapes are normalised so |rot| <= 45
(the radii / w, h are swapped as needed).
"""
from __future__ import annotations

import math
import re
import warnings

import numpy as np

_INF = float("inf")


# ======================================================================================================== outline

def _trace_loops(m: np.ndarray) -> list[tuple[float, np.ndarray]]:
    """Outer pixel-boundary loops (area > 0) of a bool mask: [(area, N x 2 vertices)], vertices at pixel corners.

    Boundary edges are directed with the inside on the right (clockwise on screen for an outer loop); at diagonal
    contacts the loop turns right, so pieces that only touch at a corner are separate loops.
    """
    H, W = m.shape
    p = np.zeros((H + 2, W + 2), bool)
    p[1:-1, 1:-1] = m
    c = p[1:-1, 1:-1]
    sxs, sys_, dds = [], [], []
    for d, nb in ((0, p[:-2, 1:-1]), (1, p[1:-1, 2:]), (2, p[2:, 1:-1]), (3, p[1:-1, :-2])):
        ys, xs = np.nonzero(c & ~nb)
        if d == 0:
            sx, sy = xs, ys
        elif d == 1:
            sx, sy = xs + 1, ys
        elif d == 2:
            sx, sy = xs + 1, ys + 1
        else:
            sx, sy = xs, ys + 1
        sxs.append(sx)
        sys_.append(sy)
        dds.append(np.full(len(xs), d, dtype=np.int64))
    sx = np.concatenate(sxs).astype(np.int64)
    sy = np.concatenate(sys_).astype(np.int64)
    dd = np.concatenate(dds)
    E = len(sx)
    if E == 0:
        return []
    DX = np.array([1, 0, -1, 0])
    DY = np.array([0, 1, 0, -1])
    ex, ey = sx + DX[dd], sy + DY[dd]
    W1 = W + 1
    skey = sy * W1 + sx
    ekey = ey * W1 + ex
    order = np.argsort(skey, kind="stable")
    ssorted = skey[order]
    lo = np.searchsorted(ssorted, ekey, "left")
    hi = np.searchsorted(ssorted, ekey, "right")
    c0 = order[np.minimum(lo, E - 1)]
    c1 = order[np.minimum(lo + 1, E - 1)]
    rank = np.array([1, 0, 3, 2])  # turn = (dir_out - dir_in) % 4 -> preference (0 = right turn, best)
    r0 = rank[(dd[c0] - dd) % 4]
    r1 = rank[(dd[c1] - dd) % 4]
    nxt = np.where((hi - lo == 2) & (r1 < r0), c1, c0).tolist()
    visited = [False] * E
    loops = []
    for e in range(E):
        if visited[e]:
            continue
        cur = e
        idx = []
        while not visited[cur]:
            visited[cur] = True
            idx.append(cur)
            cur = nxt[cur]
        ii = np.asarray(idx)
        V = np.column_stack([sx[ii], sy[ii]]).astype(float)
        area = 0.5 * float(np.sum(V[:, 0] * np.roll(V[:, 1], -1) - np.roll(V[:, 0], -1) * V[:, 1]))
        if area > 0:
            loops.append((area, V))
    return loops


def _resample_closed(V: np.ndarray, spacing: float = 1.0) -> np.ndarray:
    Vc = np.vstack([V, V[:1]])
    seg = np.hypot(*np.diff(Vc, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    L = s[-1]
    if L <= 0:
        return V.copy()
    n = max(8, int(round(L / spacing)))
    q = np.arange(n) * (L / n)
    return np.column_stack([np.interp(q, s, Vc[:, 0]), np.interp(q, s, Vc[:, 1])])


def outline(mask) -> list[np.ndarray]:
    """Ordered closed outlines of a bool mask: the outer boundary of every connected piece, largest first (holes are
    ignored). Each is an N x 2 float array along the pixel boundary, lightly smoothed (moving average over about 5 px)
    and resampled about every 1 px. Clockwise on screen (positive shoelace area with y down)."""
    m = np.asarray(mask).astype(bool)
    if m.ndim != 2:
        raise ValueError("mask must be 2-D")
    loops = _trace_loops(m)
    loops.sort(key=lambda t: -t[0])
    out = []
    for _, V in loops:
        if len(V) >= 8:
            V = (np.roll(V, 2, 0) + np.roll(V, 1, 0) + V + np.roll(V, -1, 0) + np.roll(V, -2, 0)) / 5.0
            V = _resample_closed(V, 1.0)
        out.append(V)
    return out


# ======================================================================================================== edge points

def _bilinear(img: np.ndarray, X: np.ndarray, Y: np.ndarray):
    H, W = img.shape[:2]
    inside = (X >= 0) & (X <= W) & (Y >= 0) & (Y <= H)
    u = np.clip(X - 0.5, 0, W - 1)
    v = np.clip(Y - 0.5, 0, H - 1)
    x0 = np.floor(u).astype(np.int64)
    y0 = np.floor(v).astype(np.int64)
    x1 = np.minimum(x0 + 1, W - 1)
    y1 = np.minimum(y0 + 1, H - 1)
    fx = (u - x0)[..., None]
    fy = (v - y0)[..., None]
    out = (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x1] * fx * (1 - fy)
           + img[y1, x0] * (1 - fx) * fy + img[y1, x1] * fx * fy)
    return out, inside


def _nanmedian(a: np.ndarray, axis: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.nanmedian(a, axis=axis)


def _runs_of(ok: np.ndarray) -> list[tuple[int, int]]:
    if not len(ok):
        return []
    z = np.concatenate([[0], ok.astype(np.int8), [0]])
    d = np.diff(z)
    return [(int(a), int(b)) for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])]


def edge_points(rgb, mask, *, exclude=None, step: float = 2.0, reach: float = 7.0) -> dict:
    """The true edge of the region ``mask`` (bool H x W) in the picture ``rgb`` (H x W x 3 uint8), for its largest
    outline: every ``step`` px along the outline the picture is sampled along the outline normal from -reach to +reach
    (bilinear, 0.5 px apart); the inside colour is the median of the samples at least reach/2 inside, the outside
    colour that of the samples at least reach/2 outside; the profile is projected on the inside -> outside colour axis
    and the edge is where it crosses half-way (linear interpolation).

    Returns {"pts" N x 2, "normals" N x 2 (unit, out), "soft" N (10 % -> 90 % transition width in px, nan where not
    ok), "ok" N bool, "runs" [(start, end)] half-open ranges of consecutive ok points, "closed" (all ok), "inside"
    (r, g, b)}. For blurred edges give a ``reach`` of about twice the blur width, or the colours (and soft) are
    underestimated. Samples that fall on ``exclude`` or outside the picture are ignored.
    """
    img = np.asarray(rgb, np.float32)
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, axis=2)
    H, W = img.shape[:2]
    loops = outline(mask)
    nanc = (float("nan"),) * 3
    if not loops:
        return {"pts": np.zeros((0, 2)), "normals": np.zeros((0, 2)), "soft": np.zeros(0), "ok": np.zeros(0, bool),
                "runs": [], "closed": False, "inside": nanc}
    O = loops[0]
    n = len(O)
    seg = np.hypot(*(np.roll(O, -1, 0) - O).T)
    ds = max(float(seg.sum()) / n, 1e-9)
    t = np.roll(O, -2, 0) - np.roll(O, 2, 0)
    t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-12)[:, None]
    nrm_all = np.column_stack([t[:, 1], -t[:, 0]])  # outward for a clockwise-on-screen loop
    stride = max(1.0, step / ds)
    idx = np.unique(np.round(np.arange(0, n, stride)).astype(int) % n)
    P = O[idx]
    Nn = nrm_all[idx]
    M = len(idx)

    s = np.arange(-reach, reach + 1e-9, 0.5)
    K = len(s)
    X = P[:, None, 0] + Nn[:, None, 0] * s[None, :]
    Y = P[:, None, 1] + Nn[:, None, 1] * s[None, :]
    val, inb = _bilinear(img, X, Y)
    valid = inb.copy()
    if exclude is not None:
        ex = np.asarray(exclude).astype(bool)
        xi = np.clip(np.floor(X).astype(int), 0, W - 1)
        yi = np.clip(np.floor(Y).astype(int), 0, H - 1)
        valid &= ~ex[yi, xi]
    half = 0.5 * reach
    cols_in = s <= -half
    cols_out = s >= half

    def colour(cols):
        v = np.where(valid[:, cols, None], val[:, cols, :], np.nan)
        c = _nanmedian(v, 1)
        c[valid[:, cols].sum(1) < 2] = np.nan
        return c

    cin, cout = colour(cols_in), colour(cols_out)
    a = cout - cin
    d = np.sqrt((a ** 2).sum(1))
    good_col = np.isfinite(d) & (d >= 12.0)
    aa = np.where(good_col, d ** 2, 1.0)
    tt = ((val - np.nan_to_num(cin)[:, None, :]) * np.nan_to_num(a)[:, None, :]).sum(-1) / aa[:, None]
    tt = np.where(valid, tt, np.nan)

    pos = np.full(M, np.nan)
    soft = np.full(M, np.nan)
    ok = np.zeros(M, bool)
    h = 0.5
    for i in range(M):
        if not good_col[i]:
            continue
        r = tt[i]
        j = np.nonzero((r[:-1] < 0.5) & (r[1:] >= 0.5))[0]
        if not len(j):
            continue
        xs_ = s[j] + (0.5 - r[j]) / (r[j + 1] - r[j]) * h
        b = int(np.argmin(np.abs(xs_)))
        j0, p0 = int(j[b]), float(xs_[b])
        # 10 % -> 90 % width
        k = j0
        while k >= 0 and not (np.isfinite(r[k]) and r[k] <= 0.1):
            k -= 1
        if k < 0:
            lo = s[0]
        elif k + 1 < K and np.isfinite(r[k + 1]) and r[k + 1] > r[k]:
            lo = s[k] + (0.1 - r[k]) / (r[k + 1] - r[k]) * h
        else:
            lo = s[k]
        k = j0 + 1
        while k < K and not (np.isfinite(r[k]) and r[k] >= 0.9):
            k += 1
        if k >= K:
            hi_ = s[-1]
        elif k - 1 >= 0 and np.isfinite(r[k - 1]) and r[k] > r[k - 1]:
            hi_ = s[k - 1] + (0.9 - r[k - 1]) / (r[k] - r[k - 1]) * h
        else:
            hi_ = s[k]
        pos[i] = p0
        soft[i] = max(hi_ - lo, 0.0)
        ok[i] = True
    if exclude is not None:
        q = P + 2.0 * Nn
        xi = np.floor(q[:, 0]).astype(int)
        yi = np.floor(q[:, 1]).astype(int)
        within = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        hit = np.zeros(M, bool)
        hit[within] = ex[yi[within], xi[within]]
        ok &= ~hit
    pts = P + Nn * np.where(ok, pos, 0.0)[:, None]
    soft = np.where(ok, soft, np.nan)
    inside = tuple(float(v) for v in _nanmedian(cin[ok], 0)) if ok.any() else nanc
    return {"pts": pts, "normals": Nn, "soft": soft, "ok": ok, "runs": _runs_of(ok), "closed": bool(ok.all()),
            "inside": inside}


# ======================================================================================================== distances

def _rot(rot_deg: float):
    th = math.radians(rot_deg)
    return math.cos(th), math.sin(th)


def _ellipse_sd(px, py, cx, cy, rx, ry, rot) -> np.ndarray:
    a, b = abs(float(rx)), abs(float(ry))
    a = max(a, 1e-9)
    b = max(b, 1e-9)
    c, s = _rot(rot)
    dx = np.asarray(px, float) - cx
    dy = np.asarray(py, float) - cy
    x = c * dx + s * dy
    y = -s * dx + c * dy
    sx = np.where(x < 0, -1.0, 1.0)
    sy = np.where(y < 0, -1.0, 1.0)
    ax, ay = np.abs(x), np.abs(y)
    # start on the minor-axis side so a point on (or at the centre of) the major axis does not stall on the far vertex
    tx, ty = ax / a, np.maximum(ay / b, 1e-2)
    nrm = np.hypot(tx, ty)
    tx, ty = tx / nrm, ty / nrm
    for _ in range(10):
        X, Y = a * tx, b * ty
        ex_ = (a * a - b * b) * tx ** 3 / a
        ey_ = (b * b - a * a) * ty ** 3 / b
        rx_, ry_ = X - ex_, Y - ey_
        qx, qy = ax - ex_, ay - ey_
        r = np.hypot(rx_, ry_)
        q = np.maximum(np.hypot(qx, qy), 1e-12)
        tx = np.clip((qx * r / q + ex_) / a, 0, 1)
        ty = np.clip((qy * r / q + ey_) / b, 0, 1)
        t = np.maximum(np.hypot(tx, ty), 1e-12)
        tx, ty = tx / t, ty / t
    dist = np.hypot(ax - a * tx, ay - b * ty)
    inside = (ax / a) ** 2 + (ay / b) ** 2 < 1.0
    return np.where(inside, -dist, dist)


def _rect_sd(px, py, cx, cy, w, h, r, rot) -> np.ndarray:
    c, s = _rot(rot)
    dx = np.asarray(px, float) - cx
    dy = np.asarray(py, float) - cy
    x = c * dx + s * dy
    y = -s * dx + c * dy
    hx, hy = abs(w) / 2.0, abs(h) / 2.0
    r = min(max(float(r), 0.0), min(hx, hy))
    qx = np.abs(x) - (hx - r)
    qy = np.abs(y) - (hy - r)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def distance(shape: dict, pts) -> np.ndarray:
    """Signed distance of points to a circle / ellipse / rect (or path) shape, in px; positive outside."""
    P = np.asarray(pts, float).reshape(-1, 2)
    k = shape["kind"]
    if k == "circle":
        return np.hypot(P[:, 0] - shape["cx"], P[:, 1] - shape["cy"]) - shape["r"]
    if k == "ellipse":
        return _ellipse_sd(P[:, 0], P[:, 1], shape["cx"], shape["cy"], shape["rx"], shape["ry"], shape["rot"])
    if k == "rect":
        return _rect_sd(P[:, 0], P[:, 1], shape["cx"], shape["cy"], shape["w"], shape["h"], shape["r"], shape["rot"])
    if k == "path":
        polys = _path_polys(shape["d"])
        d = np.full(len(P), _INF)
        inside = np.zeros(len(P), bool)
        for q in polys:
            d = np.minimum(d, _poly_dist(q, P))
            inside ^= _in_poly(q, P)
        return np.where(inside, -d, d)
    raise ValueError(f"unknown shape kind {k!r}")


def _poly_dist(poly: np.ndarray, pts: np.ndarray, closed: bool = True) -> np.ndarray:
    A = poly
    B = np.roll(poly, -1, 0) if closed else poly[1:]
    if not closed:
        A = poly[:-1]
    best = np.full(len(pts), _INF)
    for i in range(0, len(A), 256):
        a, b = A[i:i + 256], B[i:i + 256]
        ab = b - a
        l2 = np.maximum((ab ** 2).sum(1), 1e-12)
        ap = pts[:, None, :] - a[None, :, :]
        t = np.clip((ap * ab[None]).sum(-1) / l2[None], 0, 1)
        proj = a[None] + t[..., None] * ab[None]
        best = np.minimum(best, np.sqrt(((pts[:, None, :] - proj) ** 2).sum(-1)).min(1))
    return best


def _in_poly(poly: np.ndarray, pts: np.ndarray) -> np.ndarray:
    x0, y0 = poly[:, 0], poly[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    px, py = pts[:, 0][:, None], pts[:, 1][:, None]
    cond = (y0[None] > py) != (y1[None] > py)
    dy = np.where(y1 == y0, 1.0, y1 - y0)
    xi = x0[None] + (py - y0[None]) * (x1 - x0)[None] / dy[None]
    return (cond & (px < xi)).sum(1) % 2 == 1


# ======================================================================================================== perimeters

def _ellipse_poly(cx, cy, rx, ry, rot, n):
    t = np.linspace(0, 2 * math.pi, int(n), endpoint=False)
    x, y = abs(rx) * np.cos(t), abs(ry) * np.sin(t)
    c, s = _rot(rot)
    return np.column_stack([cx + c * x - s * y, cy + s * x + c * y])


def _rect_poly(cx, cy, w, h, r, rot, step=0.4):
    hx, hy = abs(w) / 2, abs(h) / 2
    r = min(max(r, 0.0), min(hx, hy))
    if r < 1e-9:
        loc = np.array([[hx, -hy], [hx, hy], [-hx, hy], [-hx, -hy]], float)
    else:
        na = max(3, int(math.ceil(r * math.pi / 2 / step)) + 1)
        parts = []
        for (ox, oy, a0) in ((hx - r, -(hy - r), -90), (hx - r, hy - r, 0), (-(hx - r), hy - r, 90),
                             (-(hx - r), -(hy - r), 180)):
            th = np.radians(np.linspace(a0, a0 + 90, na))
            parts.append(np.column_stack([ox + r * np.cos(th), oy + r * np.sin(th)]))
        loc = np.vstack(parts)
    c, s = _rot(rot)
    return np.column_stack([cx + c * loc[:, 0] - s * loc[:, 1], cy + s * loc[:, 0] + c * loc[:, 1]])


def _shape_polys(shape: dict, fine: float = 0.4) -> list[np.ndarray]:
    k = shape["kind"]
    if k == "circle":
        r = abs(shape["r"])
        return [_ellipse_poly(shape["cx"], shape["cy"], r, r, 0, max(64, math.ceil(2 * math.pi * r / fine)))]
    if k == "ellipse":
        m = max(abs(shape["rx"]), abs(shape["ry"]))
        return [_ellipse_poly(shape["cx"], shape["cy"], shape["rx"], shape["ry"], shape["rot"],
                              max(64, math.ceil(2 * math.pi * m / fine)))]
    if k == "rect":
        return [_rect_poly(shape["cx"], shape["cy"], shape["w"], shape["h"], shape["r"], shape["rot"], fine)]
    if k == "path":
        return _path_polys(shape["d"])
    raise ValueError(f"unknown shape kind {k!r}")


def _perimeter_samples(shape: dict, spacing: float = 1.0) -> np.ndarray:
    return _resample_closed(_shape_polys(shape, 0.3)[0], spacing)


def _cover(shape: dict, pts: np.ndarray, within: float = 3.0) -> float:
    samples = _perimeter_samples(shape, 1.0)
    per = len(samples)
    if per > 2500:
        samples = _perimeter_samples(shape, per / 2500.0)
    near = np.zeros(len(samples), bool)
    for i in range(0, len(samples), 200):
        d2 = ((samples[i:i + 200, None, :] - pts[None, :, :]) ** 2).sum(-1).min(1)
        near[i:i + 200] = d2 <= within * within
    return float(near.mean())


# ======================================================================================================== fitting

def _jac(resid, p):
    J = np.empty((len(resid(p)), len(p)))
    for k in range(len(p)):
        h = 1e-3
        dp = np.zeros_like(p)
        dp[k] = h
        J[:, k] = (resid(p + dp) - resid(p - dp)) / (2 * h)
    return J


def _huber_lm(resid, p0, iters: int = 80):
    """Levenberg-Marquardt with Huber (IRLS) weights on the residual function ``resid(p)``."""
    p = np.asarray(p0, float).copy()
    r = resid(p)

    def delta_of(r_):
        sc = 1.4826 * float(np.median(np.abs(r_)))
        return max(1.345 * sc, 0.4)

    def hcost(r_, dl):
        a = np.abs(r_)
        return float(np.sum(np.where(a <= dl, 0.5 * a * a, dl * (a - 0.5 * dl))))

    lam = 1e-3
    for _ in range(iters):
        dl = delta_of(r)
        cost = hcost(r, dl)
        J = _jac(resid, p)
        w = np.where(np.abs(r) <= dl, 1.0, dl / np.maximum(np.abs(r), 1e-12))
        A = J.T @ (J * w[:, None])
        g = J.T @ (w * r)
        improved = False
        dp = np.zeros_like(p)
        for _t in range(14):
            try:
                dp = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), -g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            rn = resid(p + dp)
            if np.all(np.isfinite(rn)) and hcost(rn, dl) < cost:
                p, r = p + dp, rn
                lam = max(lam / 5, 1e-10)
                improved = True
                break
            lam *= 5
        if not improved or float(np.max(np.abs(dp))) < 1e-7:
            break
    return p, hcost(r, delta_of(r))


def _clean(pts) -> np.ndarray:
    P = np.asarray(pts, float).reshape(-1, 2)
    return P[np.isfinite(P).all(1)]


def _failed(kind: str, **extra) -> dict:
    d = {"kind": kind}
    d.update(extra)
    d.update({"rms": _INF, "max": _INF, "cover": 0.0})
    return d


def _stats(shape: dict, P: np.ndarray) -> dict:
    d = np.abs(distance(shape, P))
    shape["rms"] = float(np.sqrt(np.mean(d ** 2)))
    shape["max"] = float(d.max())
    shape["cover"] = _cover(shape, P)
    return shape


def fit_circle(pts) -> dict:
    """Robust (Huber) geometric circle fit; works from an arc. {"kind": "circle", cx, cy, r, rms, max, cover}."""
    P = _clean(pts)
    nan = float("nan")
    if len(P) < 4:
        return _failed("circle", cx=nan, cy=nan, r=nan)
    m = P.mean(0)
    Q = P - m
    A = np.column_stack([Q[:, 0], Q[:, 1], np.ones(len(Q))])
    sol, *_ = np.linalg.lstsq(A, -(Q ** 2).sum(1), rcond=None)
    cx, cy = -sol[0] / 2, -sol[1] / 2
    r2 = cx * cx + cy * cy - sol[2]
    if not np.isfinite(r2) or r2 <= 1e-9:
        return _failed("circle", cx=nan, cy=nan, r=nan)
    p0 = np.array([cx, cy, math.sqrt(r2)])

    def resid(p):
        return np.hypot(Q[:, 0] - p[0], Q[:, 1] - p[1]) - p[2]

    p, _ = _huber_lm(resid, p0)
    shape = {"kind": "circle", "cx": float(p[0] + m[0]), "cy": float(p[1] + m[1]), "r": float(abs(p[2]))}
    if not (shape["r"] > 1e-6):
        return _failed("circle", cx=nan, cy=nan, r=nan)
    return _stats(shape, P)


def _norm_axes(cx, cy, a, b, rot):
    """Positive sizes, |rot| <= 45 (swap the sizes when turning by 90)."""
    a, b = abs(a), abs(b)
    rot = ((rot + 90.0) % 180.0) - 90.0
    if rot > 45.0:
        rot -= 90.0
        a, b = b, a
    elif rot <= -45.0:
        rot += 90.0
        a, b = b, a
    return a, b, rot


def _conic_to_ellipse(A, B, C, D, E, F):
    M = np.array([[A, B / 2], [B / 2, C]])
    det = np.linalg.det(M)
    if det <= 0:
        return None
    c = np.linalg.solve(M, [-D / 2, -E / 2])
    Fp = F + (D * c[0] + E * c[1]) / 2
    w, v = np.linalg.eigh(M)
    if np.any(-Fp / w <= 0):
        return None
    ax = np.sqrt(-Fp / w)
    rot = math.degrees(math.atan2(v[1, 0], v[0, 0]))
    return c[0], c[1], ax[0], ax[1], rot


def _ellipse_init(Q: np.ndarray):
    """Direct least-squares ellipse (Halir-Flusser) on centred points; None if it fails."""
    sc = max(float(np.abs(Q).max()), 1e-9)
    x, y = Q[:, 0] / sc, Q[:, 1] / sc
    D1 = np.column_stack([x * x, x * y, y * y])
    D2 = np.column_stack([x, y, np.ones_like(x)])
    S1, S2, S3 = D1.T @ D1, D1.T @ D2, D2.T @ D2
    try:
        T = -np.linalg.solve(S3, S2.T)
        M = S1 + S2 @ T
        M = np.array([M[2] / 2, -M[1], M[0] / 2])
        ev, evec = np.linalg.eig(M)
    except np.linalg.LinAlgError:
        return None
    cond = 4 * evec[0] * evec[2] - evec[1] ** 2
    good = np.nonzero((cond > 0) & np.isfinite(cond) & (np.abs(evec.imag).sum(0) < 1e-9))[0]
    if not len(good):
        return None
    a1 = evec[:, good[0]].real
    a = np.concatenate([a1, T @ a1])
    res = _conic_to_ellipse(*a)
    if res is None:
        return None
    cx, cy, rx, ry, rot = res
    return cx * sc, cy * sc, rx * sc, ry * sc, rot


def fit_ellipse(pts) -> dict:
    """Robust geometric ellipse fit; works from an arc.
    {"kind": "ellipse", cx, cy, rx, ry, rot (degrees), rms, max, cover}."""
    P = _clean(pts)
    nan = float("nan")
    bad = lambda: _failed("ellipse", cx=nan, cy=nan, rx=nan, ry=nan, rot=nan)  # noqa: E731
    if len(P) < 6:
        return bad()
    m = P.mean(0)
    Q = P - m
    init = _ellipse_init(Q)
    if init is None or not all(np.isfinite(init)) or min(init[2], init[3]) < 1e-3:
        c = fit_circle(P)
        if not np.isfinite(c["rms"]):
            return bad()
        init = (c["cx"] - m[0], c["cy"] - m[1], c["r"], c["r"], 0.0)

    def resid(p):
        return _ellipse_sd(Q[:, 0], Q[:, 1], p[0], p[1], p[2], p[3], p[4])

    p, _ = _huber_lm(resid, np.array(init, float))
    a, b, rot = _norm_axes(0, 0, p[2], p[3], p[4])
    if not (a > 1e-6 and b > 1e-6) or not np.isfinite([a, b, rot]).all():
        return bad()
    shape = {"kind": "ellipse", "cx": float(p[0] + m[0]), "cy": float(p[1] + m[1]), "rx": float(a), "ry": float(b),
             "rot": float(rot)}
    return _stats(shape, P)


def _tangent_angles(P: np.ndarray) -> np.ndarray:
    T = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    L = np.hypot(T[:, 0], T[:, 1])
    spacing = np.median(np.hypot(*(np.roll(P, -1, 0) - P).T))
    keep = (L > 1e-9) & (L < 3.0 * max(2 * spacing, 1e-9))
    return np.arctan2(T[keep, 1], T[keep, 0]), L[keep]


def fit_roundrect(pts) -> dict:
    """Robust geometric rounded-rectangle fit; works from a partial outline.
    {"kind": "rect", cx, cy, w, h, r (0 sharp .. min(w, h) / 2 pill), rot, rms, max, cover}."""
    P = _clean(pts)
    nan = float("nan")
    bad = lambda: _failed("rect", cx=nan, cy=nan, w=nan, h=nan, r=nan, rot=nan)  # noqa: E731
    if len(P) < 8:
        return bad()
    m = P.mean(0)
    Q = P - m
    ang, wts = _tangent_angles(Q)
    th0 = 0.0
    if len(ang) >= 4:
        z = np.sum(np.exp(4j * ang))
        if abs(z) > 1e-9:
            th0 = math.degrees(np.angle(z)) / 4.0
    best, best_cost = None, _INF
    for dth in (0.0,):
        th = th0 + dth
        c, s = _rot(th)
        lx = c * Q[:, 0] + s * Q[:, 1]
        ly = -s * Q[:, 0] + c * Q[:, 1]
        x0, x1, y0, y1 = lx.min(), lx.max(), ly.min(), ly.max()
        w0, h0 = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
        lcx, lcy = (x0 + x1) / 2, (y0 + y1) / 2
        cx0 = c * lcx - s * lcy
        cy0 = s * lcx + c * lcy
        for f in (0.0, 0.08, 0.2, 0.35, 0.5):
            p0 = np.array([cx0, cy0, w0, h0, f * min(w0, h0), th])

            def resid(p):
                return _rect_sd(Q[:, 0], Q[:, 1], p[0], p[1], p[2], p[3], p[4], p[5])

            p, cost = _huber_lm(resid, p0)
            if cost < best_cost:
                best, best_cost = p, cost
    p = best
    w, h = abs(p[2]), abs(p[3])
    if not (w > 1e-6 and h > 1e-6) or not np.isfinite(p).all():
        return bad()
    r = min(max(float(p[4]), 0.0), min(w, h) / 2)
    w, h, rot = _norm_axes(0, 0, w, h, p[5])
    shape = {"kind": "rect", "cx": float(p[0] + m[0]), "cy": float(p[1] + m[1]), "w": float(w), "h": float(h),
             "r": float(r), "rot": float(rot)}
    return _stats(shape, P)


# ======================================================================================================== path fitting

def _bez(c: np.ndarray, u: np.ndarray) -> np.ndarray:
    u = np.asarray(u)[:, None]
    v = 1 - u
    return v ** 3 * c[0] + 3 * u * v ** 2 * c[1] + 3 * u ** 2 * v * c[2] + u ** 3 * c[3]


def _bez1(c, u):
    u = np.asarray(u)[:, None]
    v = 1 - u
    return 3 * v ** 2 * (c[1] - c[0]) + 6 * v * u * (c[2] - c[1]) + 3 * u ** 2 * (c[3] - c[2])


def _bez2(c, u):
    u = np.asarray(u)[:, None]
    v = 1 - u
    return 6 * v * (c[2] - 2 * c[1] + c[0]) + 6 * u * (c[3] - 2 * c[2] + c[1])


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.hypot(v[0], v[1]))
    return v / n if n > 1e-12 else np.array([1.0, 0.0])


def _generate(P, u, t1, t2):
    p0, p3 = P[0], P[-1]
    v = 1 - u
    b0, b1, b2, b3 = v ** 3, 3 * u * v ** 2, 3 * u ** 2 * v, u ** 3
    A1 = t1[None] * b1[:, None]
    A2 = t2[None] * b2[:, None]
    c11, c12, c22 = (A1 * A1).sum(), (A1 * A2).sum(), (A2 * A2).sum()
    tmp = P - (p0[None] * (b0 + b1)[:, None] + p3[None] * (b2 + b3)[:, None])
    x1, x2 = (A1 * tmp).sum(), (A2 * tmp).sum()
    det = c11 * c22 - c12 * c12
    seg = float(np.hypot(*(p3 - p0)))
    al = ar = seg / 3.0
    if abs(det) > 1e-12:
        a_l = (x1 * c22 - x2 * c12) / det
        a_r = (c11 * x2 - c12 * x1) / det
        eps = 1e-6 * seg
        if a_l >= eps and a_r >= eps and a_l <= 4 * seg and a_r <= 4 * seg:
            al, ar = a_l, a_r
    return np.array([p0, p0 + t1 * al, p3 + t2 * ar, p3])


def _reparam(P, u, c):
    d = _bez(c, u) - P
    d1, d2 = _bez1(c, u), _bez2(c, u)
    num = (d * d1).sum(1)
    den = (d1 * d1).sum(1) + (d * d2).sum(1)
    out = u.copy()
    ok = np.abs(den) > 1e-12
    out[ok] = u[ok] - num[ok] / den[ok]
    return np.clip(out, 0.0, 1.0)


def _straight(P: np.ndarray, tol: float) -> bool:
    a, b = P[0], P[-1]
    ab = b - a
    L = float(np.hypot(*ab))
    if L < 1e-9:
        return bool(np.hypot(*(P - a).T).max() <= tol)
    u = ab / L
    rel = P - a
    perp = np.abs(rel[:, 0] * u[1] - rel[:, 1] * u[0])
    along = rel @ u
    return bool(perp.max() <= tol and along.min() >= -tol and along.max() <= L + tol)


def _fit_cubic(P: np.ndarray, t1: np.ndarray, t2: np.ndarray, tol: float, depth: int = 0) -> list:
    """Schneider's FitCurve: list of segments ("L", p) / ("C", c1, c2, p)."""
    if _straight(P, 0.5):
        return [("L", P[-1])]
    n = len(P)
    if n == 2:
        d = float(np.hypot(*(P[1] - P[0]))) / 3.0
        return [("C", P[0] + t1 * d, P[1] + t2 * d, P[1])]
    seg = np.hypot(*np.diff(P, axis=0).T)
    u = np.concatenate([[0.0], np.cumsum(seg)])
    u = u / max(u[-1], 1e-12)
    c = _generate(P, u, t1, t2)

    def err(c_, u_):
        e = np.hypot(*(_bez(c_, u_) - P).T)
        e[0] = e[-1] = 0
        k = int(np.argmax(e))
        return float(e[k]), k

    e, k = err(c, u)
    if e < tol:
        return [("C", c[1], c[2], c[3])]
    if e < 4 * tol:
        for _ in range(5):
            u = _reparam(P, u, c)
            c = _generate(P, u, t1, t2)
            e, k = err(c, u)
            if e < tol:
                return [("C", c[1], c[2], c[3])]
    if depth > 24:
        return [("C", c[1], c[2], c[3])]
    k = min(max(k, 1), n - 2)
    a, b = max(k - 2, 0), min(k + 2, n - 1)
    tc = _unit(P[a] - P[b])
    return _fit_cubic(P[:k + 1], t1, tc, tol, depth + 1) + _fit_cubic(P[k:], -tc, t2, tol, depth + 1)


class _Chain:
    """Arclength helpers on a (closed or open) polyline of points."""

    def __init__(self, R: np.ndarray, closed: bool):
        self.R, self.closed = R, closed
        self.Pc = np.vstack([R, R[:1]]) if closed else R
        seg = np.hypot(*np.diff(self.Pc, axis=0).T)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])
        self.L = float(self.s[-1])

    def pos(self, q):
        q = np.asarray(q, float)
        q = np.mod(q, self.L) if self.closed else np.clip(q, 0, self.L)
        return np.column_stack([np.interp(q, self.s, self.Pc[:, 0]), np.interp(q, self.s, self.Pc[:, 1])])

    def cdist(self, a: float, b: float) -> float:
        d = abs(a - b)
        return min(d, self.L - d) if self.closed else d


def _find_corners(ch: _Chain, corner_deg: float, w: float = 4.0) -> list[int]:
    m = len(ch.R)
    s = ch.s[:m]
    A = ch.pos(s - w)
    B = ch.pos(s + w)
    v1, v2 = ch.R - A, B - ch.R
    n1, n2 = np.hypot(*v1.T), np.hypot(*v2.T)
    cosang = np.clip((v1 * v2).sum(1) / np.maximum(n1 * n2, 1e-12), -1, 1)
    ang = np.degrees(np.arccos(cosang))
    if not ch.closed:
        ang[(s - w < 0) | (s + w > ch.L)] = 0.0
    ang[(n1 < 1e-9) | (n2 < 1e-9)] = 0.0
    chosen: list[int] = []
    for i in np.argsort(-ang):
        if ang[i] <= corner_deg:
            break
        if all(ch.cdist(s[i], s[j]) > 1.5 * w for j in chosen):
            chosen.append(int(i))
    return sorted(chosen)


def _line_dir(ch: _Chain, s0: float, sign: int, lo: float, hi: float):
    q = s0 + sign * np.linspace(lo, hi, 7)
    Q = ch.pos(q)
    c = Q.mean(0)
    u, sv, vt = np.linalg.svd(Q - c)
    d = vt[0]
    return c, d


def _break_info(ch: _Chain, i: int, kind: str, lim_back: float, lim_fwd: float) -> dict:
    """Position and the two tangent directions (pointing away from the anchor along the curve) of an anchor."""
    s0 = float(ch.s[i]) if i < len(ch.s) else ch.L
    P0 = ch.Pc[i]
    info = {"pos": P0.copy(), "fwd": None, "back": None, "refined": False}
    if kind == "smooth":
        t = _unit(ch.pos([s0 - 4.0])[0] - ch.pos([s0 + 4.0])[0])  # backward direction
        info["back"], info["fwd"] = t, -t
        return info
    probe = 5.0
    f = ch.pos([s0 + min(probe, 0.5 * lim_fwd)])[0] - P0 if lim_fwd > 0 else None
    b = ch.pos([s0 - min(probe, 0.5 * lim_back)])[0] - P0 if lim_back > 0 else None
    info["fwd"] = _unit(f) if f is not None else None
    info["back"] = _unit(b) if b is not None else None
    if kind != "corner":
        return info
    lo = 2.5
    hf, hb = min(14.0, lim_fwd - 2.5), min(14.0, lim_back - 2.5)
    if hf - lo < 3.0 or hb - lo < 3.0:
        return info
    cf, df = _line_dir(ch, s0, +1, lo, hf)
    cb, db = _line_dir(ch, s0, -1, lo, hb)
    if np.dot(df, cf - P0) < 0:
        df = -df
    if np.dot(db, cb - P0) < 0:
        db = -db
    cross = df[0] * db[1] - df[1] * db[0]
    if abs(cross) < 0.3:
        return info
    # intersection of the two lines: cf + a df = cb + b db
    A = np.array([[df[0], -db[0]], [df[1], -db[1]]])
    a, _b = np.linalg.solve(A, cb - cf)
    X = cf + a * df
    if float(np.hypot(*(X - P0))) > 6.0:
        return info
    info.update(pos=X, fwd=df, back=db, refined=True)
    return info


def _fit_chain(R: np.ndarray, closed: bool, tol: float, corner_deg: float):
    """Fit one run (open) or one closed loop. Returns (start point, [segments])."""
    m = len(R)
    if m < 2:
        return None
    ch = _Chain(R, closed)
    corners = _find_corners(ch, corner_deg) if m >= 5 else []
    kinds: dict[int, str] = {}
    if closed:
        if corners:
            k0 = corners[0]
            R = np.roll(R, -k0, axis=0)
            corners = sorted((c - k0) % m for c in corners)
            ch = _Chain(R, True)
        breaks = [0, m]
        for c in corners:
            if c != 0:
                breaks.insert(-1, c)
        for c in corners:
            kinds[c] = "corner"
        if len(corners) <= 1:
            base = corners[0] if corners else 0
            half_s = (ch.s[base] + ch.L / 2) % ch.L
            hidx = int(np.argmin(np.abs(ch.s[:m] - half_s)))
            if hidx not in breaks:
                breaks.append(hidx)
                breaks.sort()
                kinds.setdefault(hidx, "smooth")
        kinds.setdefault(0, "smooth")
        kinds[m] = kinds[0]
        if 0 in corners:
            kinds[0] = kinds[m] = "corner"
    else:
        breaks = [0] + [c for c in corners if 0 < c < m - 1] + [m - 1]
        for c in breaks[1:-1]:
            kinds[c] = "corner"
        kinds[0] = kinds[m - 1] = "end"
    breaks = sorted(set(breaks))
    infos: dict[int, dict] = {}
    for bi, i in enumerate(breaks):
        s_i = ch.s[i]
        prev_s = ch.s[breaks[bi - 1]] if bi > 0 else (ch.s[breaks[-2]] - ch.L if closed else s_i)
        next_s = ch.s[breaks[bi + 1]] if bi + 1 < len(breaks) else (ch.s[breaks[1]] + ch.L if closed else s_i)
        if closed and i == breaks[-1]:
            infos[i] = infos[0]
            continue
        infos[i] = _break_info(ch, i, kinds[i], max(s_i - prev_s, 0.0), max(next_s - s_i, 0.0))
    Pc = ch.Pc
    segs: list = []
    start = infos[breaks[0]]["pos"]
    for bi in range(len(breaks) - 1):
        ia, ib = breaks[bi], breaks[bi + 1]
        A, B = infos[ia], infos[ib]
        ma = 2.5 if A["refined"] else 0.0
        mb = 2.5 if B["refined"] else 0.0
        inner = [Pc[i] for i in range(ia + 1, ib)
                 if ch.s[i] - ch.s[ia] >= ma and ch.s[ib] - ch.s[i] >= mb]
        S = np.array([A["pos"]] + inner + [B["pos"]])
        t1 = A["fwd"] if A["fwd"] is not None else _unit(S[-1] - S[0])
        t2 = B["back"] if B["back"] is not None else _unit(S[0] - S[-1])
        segs += _fit_cubic(S, t1, t2, tol)
    return start, segs


def _fmt(v) -> str:
    return f"{float(v):.2f}"


def _seg_d(seg) -> str:
    if seg[0] == "L":
        return f"L{_fmt(seg[1][0])} {_fmt(seg[1][1])}"
    return "C" + " ".join(f"{_fmt(p[0])} {_fmt(p[1])}" for p in seg[1:])


_TOK = re.compile(r"[MLCZmlcz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _parse_d(d: str) -> list[tuple[str, list[float]]]:
    out: list[tuple[str, list[float]]] = []
    for t in _TOK.findall(d):
        if t.isalpha():
            out.append((t.upper(), []))
        elif out:
            out[-1][1].append(float(t))
    return out


def _path_polys(d: str, n: int = 24) -> list[np.ndarray]:
    polys: list[list] = []
    cur = None
    for cmd, v in _parse_d(d):
        if cmd == "M":
            cur = [np.array(v[:2])]
            polys.append(cur)
        elif cmd == "L" and cur is not None:
            for i in range(0, len(v) - 1, 2):
                cur.append(np.array(v[i:i + 2]))
        elif cmd == "C" and cur is not None:
            for i in range(0, len(v) - 5, 6):
                c = np.array([cur[-1], v[i:i + 2], v[i + 2:i + 4], v[i + 4:i + 6]], float)
                pts = _bez(c, np.linspace(0, 1, n + 1)[1:])
                cur.extend(list(pts))
    return [np.array(p) for p in polys if len(p) >= 3]


def fit_path(pts, runs=None, *, tol: float = 1.0, corner_deg: float = 35.0) -> dict:
    """A closed path through ordered points. Corners (direction turns by more than ``corner_deg`` within about 8 px)
    are kept sharp, and put exactly where the two sides' straight lines cross; between corners Schneider's cubic Bezier
    fitting (to within ``tol``) with tangent-continuous joins at the splits; a stretch straight to within 0.5 px is a
    line. ``runs`` (half-open index ranges, as ``edge_points`` returns) leaves hidden gaps; each gap is closed with
    one straight line and counted in "bridged". {"kind": "path", d, anchors, rms, max, bridged}."""
    P = np.asarray(pts, float).reshape(-1, 2)
    empty = {"kind": "path", "d": "", "anchors": 0, "rms": _INF, "max": _INF, "bridged": 0}
    N = len(P)
    if N < 2:
        return empty
    if runs is None:
        runs = [(0, N)]
    rr = sorted((max(0, int(a)), min(N, int(b))) for a, b in runs if int(b) - int(a) >= 2)
    merged: list[tuple[int, int]] = []
    for a, b in rr:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    if not merged:
        return empty
    closed = len(merged) == 1 and merged[0] == (0, N)
    if len(merged) > 1 and merged[0][0] == 0 and merged[-1][1] == N:
        arrays = [np.vstack([P[merged[-1][0]:N], P[0:merged[0][1]]])] + [P[a:b] for a, b in merged[1:-1]]
    else:
        arrays = [P[a:b] for a, b in merged]

    def dedup(R):
        keep = np.concatenate([[True], np.hypot(*np.diff(R, axis=0).T) > 1e-6])
        R = R[keep]
        if closed and len(R) > 1 and np.hypot(*(R[0] - R[-1])) < 1e-6:
            R = R[:-1]
        return R

    arrays = [dedup(R) for R in arrays]
    arrays = [R for R in arrays if len(R) >= 2]
    if not arrays:
        return empty
    path_segs: list = []
    first = None
    prev_end = None
    bridged = 0
    for R in arrays:
        res = _fit_chain(R, closed, tol, corner_deg)
        if res is None:
            continue
        start, segs = res
        if first is None:
            first = start
        else:
            path_segs.append(("L", start))
            bridged += 1
        path_segs += segs
        prev_end = segs[-1][-1] if segs else start
    if first is None:
        return empty
    if not closed:
        path_segs.append(("L", first))
        bridged += 1
    d = f"M{_fmt(first[0])} {_fmt(first[1])} " + " ".join(_seg_d(s) for s in path_segs) + " Z"
    allpts = np.vstack(arrays)
    dist = _poly_dist(_path_polys(d)[0], allpts) if len(_path_polys(d)) else np.array([_INF])
    return {"kind": "path", "d": d, "anchors": len(path_segs), "rms": float(np.sqrt(np.mean(dist ** 2))),
            "max": float(dist.max()), "bridged": bridged}


# ======================================================================================================== best shape

def _fits(c: dict, tol: float) -> bool:
    return bool(np.isfinite(c["rms"]) and c["rms"] <= tol and c["max"] <= 3 * tol and c["cover"] >= 0.4)


def _hex(rgb) -> str:
    v = [int(round(min(255.0, max(0.0, x)))) if np.isfinite(x) else 0 for x in rgb]
    return "#%02x%02x%02x" % tuple(v)


def best_shape(edge: dict, *, tol: float = 1.2) -> dict:
    """The simplest clean shape that fits the ok points of ``edge`` (what ``edge_points`` returns): circle, ellipse,
    rounded rectangle, else path. Adds "soft" (median transition width) and "fill" (the inside colour, "#rrggbb")."""
    ok = np.asarray(edge["ok"], bool)
    P = np.asarray(edge["pts"], float)[ok]
    soft = float(_nanmedian(np.asarray(edge["soft"], float)[ok], 0)) if ok.any() else float("nan")
    fill = _hex(edge.get("inside", (0, 0, 0)))
    if len(P) < 6:
        shape = {"kind": "path", "d": "", "anchors": 0, "rms": _INF, "max": _INF, "bridged": 0}
    else:
        best = None
        for fit in (fit_circle, fit_ellipse, fit_roundrect):
            c = fit(P)
            if _fits(c, tol) and (best is None or c["rms"] <= 0.75 * best["rms"]):
                best = c
        if best is None:
            shape = fit_path(edge["pts"], edge.get("runs"), tol=tol)
        else:
            shape = dict(best)
            if shape["kind"] == "ellipse":
                if abs(shape["rx"] - shape["ry"]) < 0.02 * max(shape["rx"], shape["ry"]):
                    r = (shape["rx"] + shape["ry"]) / 2
                    shape = {"kind": "circle", "cx": shape["cx"], "cy": shape["cy"], "r": r, "rms": shape["rms"],
                             "max": shape["max"], "cover": shape["cover"]}
                elif abs(shape["rot"]) < 1.5:
                    shape["rot"] = 0.0
            elif shape["kind"] == "rect":
                if abs(shape["rot"]) < 1.5:
                    shape["rot"] = 0.0
                half = min(shape["w"], shape["h"]) / 2
                if abs(shape["r"] - half) <= 0.03 * half:
                    shape["r"] = half
    shape["soft"] = soft
    shape["fill"] = fill
    return shape


# ======================================================================================================== shape algebra

_PARAMS = {"circle": ("cx", "cy", "r"), "ellipse": ("cx", "cy", "rx", "ry", "rot"),
           "rect": ("cx", "cy", "w", "h", "r", "rot")}


def mirror(shape: dict, axis_x: float) -> dict:
    """The shape reflected about the vertical line x = axis_x (paths too)."""
    out = dict(shape)
    k = shape["kind"]
    if k == "path":
        toks = []
        for cmd, v in _parse_d(shape["d"]):
            vv = list(v)
            for i in range(0, len(vv) - 1, 2):
                vv[i] = 2 * axis_x - vv[i]
            toks.append(cmd + " ".join(_fmt(x) for x in vv))
        out["d"] = " ".join(toks)
        return out
    out["cx"] = 2 * axis_x - shape["cx"]
    if "rot" in shape:
        out["rot"] = -shape["rot"]
    return out


def average(a: dict, b: dict) -> dict:
    """Two shapes of the same kind averaged parameter by parameter (not for paths)."""
    if a["kind"] != b["kind"] or a["kind"] == "path":
        raise ValueError("average needs two primitives of the same kind")
    out = dict(a)
    for key, va in a.items():
        vb = b.get(key)
        if key != "kind" and isinstance(va, (int, float)) and isinstance(vb, (int, float)) \
                and not isinstance(va, bool):
            out[key] = (va + vb) / 2.0
    return out


def symmetrise(shape: dict, axis_x: float, *, snap: float = 3.0) -> dict:
    """A primitive whose centre is within ``snap`` px of the axis gets cx = axis_x and rot = 0."""
    out = dict(shape)
    if shape["kind"] in _PARAMS and abs(shape["cx"] - axis_x) <= snap:
        out["cx"] = float(axis_x)
        if "rot" in out:
            out["rot"] = 0.0
    return out


# ======================================================================================================== output

def shape_svg(shape: dict, fill=None, *, blur: float = 0.0, attrs: str = "") -> str:
    """The shape as one SVG element (viewBox 0 0 picture-width picture-height): <circle>, <ellipse>, <rect rx> or
    <path>. ``fill`` defaults to shape["fill"]; ``blur`` > 0 adds a CSS blur filter."""
    f = fill if fill is not None else shape.get("fill", "#000000")
    tail = f' fill="{f}"'
    if blur and blur > 0:
        tail += f' style="filter:blur({_fmt(blur)}px)"'
    if attrs:
        tail += " " + attrs.strip()
    k = shape["kind"]

    def rot_attr():
        rot = shape.get("rot", 0.0)
        if abs(rot) < 1e-9:
            return ""
        return f' transform="rotate({_fmt(rot)} {_fmt(shape["cx"])} {_fmt(shape["cy"])})"'

    if k == "circle":
        return f'<circle cx="{_fmt(shape["cx"])}" cy="{_fmt(shape["cy"])}" r="{_fmt(shape["r"])}"{tail}/>'
    if k == "ellipse":
        return (f'<ellipse cx="{_fmt(shape["cx"])}" cy="{_fmt(shape["cy"])}" rx="{_fmt(shape["rx"])}" '
                f'ry="{_fmt(shape["ry"])}"{rot_attr()}{tail}/>')
    if k == "rect":
        x, y = shape["cx"] - shape["w"] / 2, shape["cy"] - shape["h"] / 2
        rx = f' rx="{_fmt(shape["r"])}"' if shape["r"] > 1e-9 else ""
        return (f'<rect x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(shape["w"])}" height="{_fmt(shape["h"])}"{rx}'
                f'{rot_attr()}{tail}/>')
    if k == "path":
        return f'<path d="{shape["d"]}"{tail}/>'
    raise ValueError(f"unknown shape kind {k!r}")


def rasterise(shape: dict, size, *, scale: int = 4) -> np.ndarray:
    """Float coverage map (H x W, 0..1) of the shape on a picture of ``size`` = (width, height), same convention as
    everything here (pixel (i, j) covers [i, i+1] x [j, j+1]). Exact in x, ``scale`` samples per pixel in y."""
    W, H = int(size[0]), int(size[1])
    S = max(1, int(scale))
    cols = W + 2
    acc = np.zeros(H * cols)
    for poly in _shape_polys(shape):
        x0, y0 = poly[:, 0], poly[:, 1]
        x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
        keep = y0 != y1
        x0, y0, x1, y1 = x0[keep], y0[keep], x1[keep], y1[keep]
        if not len(x0):
            continue
        j0 = np.maximum(np.ceil(np.minimum(y0, y1) * S - 0.5), 0).astype(np.int64)
        j1 = np.minimum(np.ceil(np.maximum(y0, y1) * S - 0.5), H * S).astype(np.int64)
        cnt = np.maximum(j1 - j0, 0)
        tot = int(cnt.sum())
        if tot == 0:
            continue
        e = np.repeat(np.arange(len(x0)), cnt)
        start = np.cumsum(cnt) - cnt
        j = j0[e] + (np.arange(tot) - np.repeat(start, cnt))
        yc = (j + 0.5) / S
        x = x0[e] + (yc - y0[e]) * (x1[e] - x0[e]) / (y1[e] - y0[e])
        sig = np.where(y1[e] > y0[e], 1.0, -1.0) / S
        x = np.clip(x, 0, W)
        f = np.floor(x).astype(np.int64)
        pfrac = f + 1 - x
        row = j // S
        base = row * cols + f
        acc += np.bincount(base, weights=sig * pfrac, minlength=H * cols)
        acc += np.bincount(base + 1, weights=sig * (1 - pfrac), minlength=H * cols)
    cov = np.cumsum(acc.reshape(H, cols), axis=1)[:, :W]
    return np.clip(np.abs(cov), 0.0, 1.0)
