"""What the camera does in a reel, shot by shot, and which moments its moves serve. Measured locally (no paid AI).

    python camera.py reel-004            # one reel, from its kept video (runs/<reel>/media/small.mp4)
    python camera.py all [--force]       # every reel with a kept video and no camera.json

Saved as runs/<reel>/camera.json. ReelGen's camera playbook (reelgen/camera_playbook.py, decision 0035) is learnt from
these files, and from the same measure of a look's reference reels (reelgen/look_source.py).

How it measures (12 frames a second, 240 px wide, grey):
- every step between two frames: a 4x4 grid of blocks, one phase correlation each (media.phase_shift), and a robust
  least-squares fit of a similarity (zoom, a small rotation, a shift); plus how sharp the frame is along x and along y
  (a sideways motion blur wipes out the x detail and leaves the y detail);
- cuts are media.find_cuts' spikes, except a spike that is really the same picture blown up (a crash zoom done in one
  frame) or a smeared swing (a whip pan);
- in each shot: push in / pull out / pan (the slow moves, from the summed motion), a crash zoom (12%+ of zoom inside
  half a second), a whip pan (a short run of frames smeared sideways, `joins` when it straddles a cut), handheld shake
  (a jitter left after taking the slow path out, a few px at 1080 wide that changes direction several times a second)
  and an orbit (the middle of the frame held while the edges slide: parallax round a held subject; a camera that
  follows a walking subject looks the same, so an orbit is reported with `confidence: "low"`);
- each move is tied to the moments around its start: the hook, a turn, a reveal (the payoff, a "reveal" device), a
  sound hit (a sudden sound or a jump in loudness), an emphasised word, the ask (the CTA), from the reel's
  anatomy.json and media.json when it has them. Without them (a look's reels) only the hook and sound hits are known.
Nothing here imports ReelGen.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import media  # noqa: E402

RUNS = media.RUNS
VERSION = 1
FPS = 12                    # the kept videos (runs/<reel>/media/small.mp4) are 12 frames a second
FRAME_W = 240
GRID = 4
FLAT_STD = 4.0              # a block this even (grey levels) has nothing to track
PEAK_CAP = 0.5              # a block's vote is weighted by its phase-correlation peak, up to this
MIN_BLOCKS = 8              # fewer textured blocks than this: the step's motion is unknown (counted as none)
OVERLAY_MOVING = 1.5        # a shot whose blocks change this much (median, grey levels) is moving ...
OVERLAY_SHARE = 0.25        # ... and a block changing less than this share of that is an overlay
OUT_W = 1080.0              # sizes in px are given at this width (a reel's frame)
ASPECT = 9 / 16             # width / height of a reel (shifts are measured in widths)

# slow moves over a whole shot (measured SLOW_BASE seconds apart, chained)
SLOW_BASE = 1 / 3
PUSH_MIN = 0.03             # 3% of zoom over the shot is a push in / pull out
PAN_MIN = 0.05              # 5% of the frame width over the shot is a pan / drift
# crash zoom: this much zoom inside CRASH_WINDOW seconds, at least CRASH_STEP a step on average
CRASH_MIN = 0.12
CRASH_WINDOW = 0.5
CRASH_STEP = 0.03
SNAP_SCALES = (1.12, 1.25, 1.4, 1.6, 1.85, 2.2)     # a one-frame zoom is looked for at these scales (refined) ...
SNAP_NCC = 0.82                                     # ... and must match this well (and much better than as a cut)
# whip pan: frames smeared along one axis (x/y sharpness ratio off the reel's own by WHIP_ANISO), softer than
# around them, in a run of at most WHIP_MAX seconds; or a sideways jump of WHIP_STEP widths a step
WHIP_ANISO = float(np.log(2.2))
WHIP_SOFT = 0.75
WHIP_MAX = 0.5
WHIP_STEP = 0.1
# handheld: jitter around the smoothed path
SHAKE_SMOOTH = 0.5          # seconds of the moving average the jitter is measured against
SHAKE_PX = 2.5              # RMS at 1080 px wide
SHAKE_STEP_PX = 0.6         # a step "moves" at this many px (at 1080 wide) ...
SHAKE_MOVING = 0.6          # ... and a shaking camera moves on this share of its steps
SHAKE_TURNS = 2.5           # direction changes a second
SHAKE_MIN_SHOT = 1.0
# orbit (parallax round a held subject)
ORBIT_EDGE = 0.004          # edges slide at least this much of the width a step ...
ORBIT_SPLIT = 0.6           # ... and the middle at most (1 - this) of that, the same way or the other
ORBIT_MIN = 0.6             # for at least this long (seconds)
ORBIT_SHARE = 0.7           # with this share of the run's steps agreeing
# moments
NEAR = 0.5                  # a move serves a moment that starts within this many seconds of the move
HIT_NEAR = 0.25
HOOK_S = 2.5
HIT_RISE_DB = 12.0          # a look's reel has no word times: only a big jump in loudness is a hit
MOMENTS = ("hook", "turn", "reveal", "hit", "emphasis", "cta")
MOVES = ("static", "push_in", "pull_out", "pan", "crash_zoom", "snap_out", "whip_pan", "handheld", "orbit")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _r(x, n=3):
    return None if x is None else round(float(x), n)


# ------------------------------------------------------------------ one step


def sharpness(g: np.ndarray) -> tuple[float, float]:
    """(detail, x/y balance) of a grey frame: the median over the grid's blocks of the gradient energy along x plus
    along y, and of log(x energy / y energy). A frame smeared sideways keeps its y detail and loses its x detail, so
    its balance drops; the median keeps sharp captions or a still logo in a few blocks from hiding the smear."""
    gx = np.diff(g, axis=1)[:-1, :] ** 2
    gy = np.diff(g, axis=0)[:, :-1] ** 2
    h, w = gx.shape
    bh, bw = h // GRID, w // GRID
    det, bal = [], []
    for by in range(GRID):
        for bx in range(GRID):
            ex = float(gx[by * bh:(by + 1) * bh, bx * bw:(bx + 1) * bw].mean())
            ey = float(gy[by * bh:(by + 1) * bh, bx * bw:(bx + 1) * bw].mean())
            if ex + ey < 1.0:          # a flat block (sky, a plain wall) says nothing about blur
                continue
            det.append(ex + ey)
            bal.append(np.log((ex + 1e-3) / (ey + 1e-3)))
    if not det:
        return 0.0, 0.0
    return float(np.median(det)), float(np.median(bal))


def block_activity(a: np.ndarray, b: np.ndarray) -> list[float]:
    """How much each block of the grid changes from a to b (mean absolute difference), row by row."""
    h, w = a.shape
    bh, bw = h // GRID, w // GRID
    return [float(np.abs(a[gy * bh:(gy + 1) * bh, gx * bw:(gx + 1) * bw] - b[gy * bh:(gy + 1) * bh, gx * bw:(gx + 1) * bw]).mean())
            for gy in range(GRID) for gx in range(GRID)]


def overlay_blocks(frames: list[np.ndarray], k0: int, k1: int) -> frozenset[int]:
    """Blocks that hold still through a shot while the rest of the picture moves: captions, a logo, a label laid over
    the video. They don't move with the camera, so they would outvote it; they are left out of that shot's camera.
    Nothing is left out of a shot where the whole picture holds still."""
    if k1 - k0 < 3:
        return frozenset()
    step = max(1, (k1 - k0) // 12)
    acts = np.array([block_activity(frames[j], frames[min(j + step, k1 + 1)]) for j in range(k0, k1 + 1, step)])
    per = acts.mean(axis=0)
    med = float(np.median(per))
    if med < OVERLAY_MOVING:
        return frozenset()
    still = frozenset(i for i, v in enumerate(per) if v < OVERLAY_SHARE * med)
    return still if len(still) <= GRID * GRID - MIN_BLOCKS else frozenset()


def step_motion(a: np.ndarray, b: np.ndarray, skip: frozenset[int] = frozenset()) -> dict:
    """How the picture moves from frame a to frame b: zoom (fraction), rotation (degrees), shift (fractions of the
    width), how well a rigid camera move explains it (residual, fraction of the width), and the horizontal shift of
    the middle blocks and of the edge blocks (for parallax). Phase correlation per block of a GRID x GRID grid, then a
    weighted least-squares fit of dx = s*cx - r*cy + tx, dy = s*cy + r*cx + ty, dropping blocks that disagree."""
    h, w = a.shape
    bh, bw = h // GRID, w // GRID
    rows = []
    for gy in range(GRID):
        for gx in range(GRID):
            y0, x0 = gy * bh, gx * bw
            ba, bb = a[y0:y0 + bh, x0:x0 + bw], b[y0:y0 + bh, x0:x0 + bw]
            if gy * GRID + gx in skip:
                continue                # an overlay (captions, a label): it doesn't move with the camera
            if min(float(ba.std()), float(bb.std())) < FLAT_STD:
                continue                # a flat block (black, a plain wall) votes for "no motion" whatever happens
            dx, dy, peak = media.phase_shift(ba, bb)
            # the weight is capped: a caption or label laid over the video is pixel-identical frame to frame, a
            # perfect match that would otherwise outvote the moving picture under it
            rows.append((x0 + bw / 2 - w / 2, y0 + bh / 2 - h / 2, dx, dy, min(max(peak, 1e-3), PEAK_CAP) ** 2,
                         0 < gx < GRID - 1 and 0 < gy < GRID - 1))
    diff = float(np.abs(a - b).mean())
    if len(rows) < MIN_BLOCKS - len(skip) or len(rows) < 4:    # too little texture to tell how the camera moves
        return {"zoom": 0.0, "rot": 0.0, "tx": 0.0, "ty": 0.0, "res": 0.0, "mid_dx": 0.0, "edge_dx": 0.0,
                "diff": diff, "flat": True}
    A, rhs, wt = [], [], []
    for cx, cy, dx, dy, wi, _ in rows:
        A += [[cx, -cy, 1.0, 0.0], [cy, cx, 0.0, 1.0]]
        rhs += [dx, dy]
        wt += [wi, wi]
    A, rhs, wt = np.array(A), np.array(rhs), np.sqrt(np.array(wt))
    keep = np.ones(len(rhs), dtype=bool)
    sol = np.zeros(4)
    for _ in range(4):
        sol, *_ = np.linalg.lstsq(A[keep] * wt[keep, None], rhs[keep] * wt[keep], rcond=None)
        res = np.abs(A @ sol - rhs)
        new = res <= max(0.5, 2.0 * float(np.median(res[keep])))
        if new.sum() < 10 or (new == keep).all():
            break
        keep = new
    res = np.abs(A @ sol - rhs)
    s, r, tx, ty = (float(v) for v in sol)
    mid = [d for _, _, d, _, _, c in rows if c]
    edge = [d for _, _, d, _, _, c in rows if not c]
    return {"zoom": s, "rot": float(np.degrees(r)), "tx": tx / w, "ty": ty / w,
            "res": float(np.median(res[keep])) / w if keep.any() else 0.0,
            "mid_dx": float(np.median(mid)) / w if mid else 0.0, "edge_dx": float(np.median(edge)) / w if edge else 0.0,
            "diff": diff, "flat": False}


def _warp_zoom(img: np.ndarray, s: float, fx: float, fy: float) -> np.ndarray:
    """img seen s times closer about the point (fx, fy) (fractions): bilinear sampling, edges clamped."""
    h, w = img.shape
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = fx * (w - 1), fy * (h - 1)
    sx = np.clip(cx + (xs - cx) / s, 0, w - 1)
    sy = np.clip(cy + (ys - cy) / s, 0, h - 1)
    x0, y0 = np.floor(sx).astype(int), np.floor(sy).astype(int)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    ax, ay = sx - x0, sy - y0
    top = img[y0, x0] * (1 - ax) + img[y0, x1] * ax
    bot = img[y1, x0] * (1 - ax) + img[y1, x1] * ax
    return top * (1 - ay) + bot * ay


def _ncc(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    den = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 1e-6 else 0.0


def _small(g: np.ndarray, w: int = 60) -> np.ndarray:
    h = max(8, int(round(g.shape[0] * w / g.shape[1])))
    ys = np.linspace(0, g.shape[0] - 1, h).astype(int)
    xs = np.linspace(0, g.shape[1] - 1, w).astype(int)
    return g[np.ix_(ys, xs)].astype(np.float32)


def _ncc_blocks(a: np.ndarray, b: np.ndarray, n: int = 3) -> float:
    """The median NCC over an n x n grid of blocks with some texture: a caption or a label laid over the picture (it
    doesn't zoom with it) spoils a block or two, not the whole match."""
    h, w = a.shape
    bh, bw = h // n, w // n
    vals = []
    for gy in range(n):
        for gx in range(n):
            x, y = a[gy * bh:(gy + 1) * bh, gx * bw:(gx + 1) * bw], b[gy * bh:(gy + 1) * bh, gx * bw:(gx + 1) * bw]
            if max(float(x.std()), float(y.std())) >= 2.0:
                vals.append(_ncc(x, y))
    return float(np.median(vals)) if len(vals) >= 3 else _ncc(a, b)


def snap_zoom(a: np.ndarray, b: np.ndarray) -> dict | None:
    """b is a blown up (a crash zoom in one frame) or a is b blown up (a snap out): {"zoom", "focus_x", "focus_y"},
    else None. Tries SNAP_SCALES about a 3x3 grid of points on small copies."""
    sa, sb = _small(a), _small(b)
    plain = _ncc_blocks(sa, sb)
    best = (plain, None)
    for s in SNAP_SCALES:
        for fy in (0.3, 0.5, 0.7):
            for fx in (0.3, 0.5, 0.7):
                for sign, src, dst in ((1, sa, sb), (-1, sb, sa)):
                    c = _ncc_blocks(_warp_zoom(src, s, fx, fy), dst)
                    if c > best[0]:
                        best = (c, (sign * (s - 1.0), fx, fy))
    c, got = best
    if got is not None:             # refine round the best guess: a punch-in between the grid's scales
        sign, s0 = (1 if got[0] > 0 else -1), abs(got[0]) + 1.0
        for s in (s0 - 0.06, s0 - 0.03, s0 + 0.03, s0 + 0.06):
            for fy in (got[2] - 0.1, got[2], got[2] + 0.1):
                for fx in (got[1] - 0.1, got[1], got[1] + 0.1):
                    if s <= 1.02:
                        continue
                    src, dst = (sa, sb) if sign > 0 else (sb, sa)
                    cc = _ncc_blocks(_warp_zoom(src, s, fx, fy), dst)
                    if cc > c:
                        c, got = cc, (sign * (s - 1.0), round(fx, 2), round(fy, 2))
    if got is None or c < SNAP_NCC or c - plain < 0.15:
        return None
    z, fx, fy = got
    zoom = z if z > 0 else 1.0 / (1.0 - z) - 1.0        # a snap out by s is a change of 1/s - 1
    return {"zoom": round(zoom, 3), "focus_x": fx, "focus_y": fy}


# ------------------------------------------------------------------ a whole video


def steps_of(frames: list[np.ndarray]) -> tuple[list[dict], list[tuple[float, float]]]:
    """(per-step motion, per-frame (detail, balance))."""
    return ([step_motion(a, b) for a, b in zip(frames, frames[1:])], [sharpness(g) for g in frames])


def whip_runs(sharp: list[tuple[float, float]], steps: list[dict], fps: int = FPS) -> list[dict]:
    """Runs of smeared frames (at most WHIP_MAX seconds): softer than the frames on both sides of the run and smeared
    along one axis BEYOND both of them (the x/y balance below both by WHIP_ANISO for a sideways smear, above both
    for an up/down one). A dissolve between two pictures is softer too, but its balance lies between theirs, so it is
    not a whip. Also a sideways jump of WHIP_STEP widths in one step that is not a cut-sized change of picture (a whip
    drawn without blur). {"i0", "i1" (frames), "axis": "x" | "y"}."""
    n = len(sharp)
    if n < 3:
        return []
    det = np.array([d for d, _ in sharp])
    bal = np.array([b for _, b in sharp])
    most = max(1, int(round(WHIP_MAX * fps)))
    runs: list[dict] = []
    i = 1
    while i < n - 1:
        found = None
        for j in range(i, min(n - 1, i + most)):
            lo, hi = i - 1, j + 1
            if det[lo] <= 0 or det[hi] <= 0:
                continue
            seg_det, seg_bal = det[i:j + 1], bal[i:j + 1]
            soft = float(seg_det.max()) <= WHIP_SOFT * min(det[lo], det[hi])
            if not soft:
                continue
            if float(seg_bal.max()) <= min(bal[lo], bal[hi]) - WHIP_ANISO:
                found = (j, "x")
            elif float(seg_bal.min()) >= max(bal[lo], bal[hi]) + WHIP_ANISO:
                found = (j, "y")
            if found:
                break
        if found:
            runs.append({"i0": i, "i1": found[0], "axis": found[1]})
            i = found[0] + 1
        else:
            i += 1
    for k, st in enumerate(steps):               # a sideways jump with no smear (a whip drawn without blur)
        if abs(st["tx"]) >= WHIP_STEP and st["res"] < 0.01 and st["diff"] < media.CUT_DIFF \
                and not any(r["i0"] - 1 <= k <= r["i1"] for r in runs):
            runs.append({"i0": k, "i1": k + 1, "axis": "x"})
    return sorted(runs, key=lambda r: r["i0"])


def find_shots(steps: list[dict], frames: list[np.ndarray], fps: int = FPS) -> tuple[list[int], list[dict]]:
    """(cut steps, snap zooms {"k", zoom, focus}). Cuts are found the reel study's way, media.find_cuts on frames
    media.FPS a second (an animated cut that spreads over a few frames at 12 a second is one spike at 6), then placed
    on the bigger of the two steps it spans; minus the spikes that are the same picture blown up (a crash zoom done in
    one frame). A cut inside a whip run stays a cut (the whip joins the two shots)."""
    every = max(1, int(round(fps / media.FPS)))
    sub = frames[::every]
    cuts6 = media.find_cuts([float(np.abs(a - b).mean()) for a, b in zip(sub, sub[1:])])
    keep, snaps = [], []
    for c in cuts6:
        ks = [k for k in range(c * every, (c + 1) * every) if k < len(steps)]
        if not ks:
            continue
        k = max(ks, key=lambda x: steps[x]["diff"])
        z = snap_zoom(frames[c * every], frames[min(len(frames) - 1, (c + 1) * every)])
        if z is not None:
            snaps.append({"k": k, **z})
        else:
            keep.append(k)
    return keep, snaps


def _sum_zoom(steps: list[dict]) -> float:
    return float(np.prod([1.0 + s["zoom"] for s in steps]) - 1.0) if steps else 0.0


def _crash_runs(seg: list[dict], fps: int) -> list[tuple[int, int, float]]:
    """(first, last step, zoom) of sudden zooms in a shot's steps: CRASH_MIN of zoom (in or out) within CRASH_WINDOW s
    and at least CRASH_STEP a step on average; overlapping windows are one."""
    most = max(1, int(round(CRASH_WINDOW * fps)))
    found = []
    for i in range(len(seg)):
        for n in range(1, most + 1):
            if i + n > len(seg):
                break
            z = _sum_zoom(seg[i:i + n])
            if abs(z) >= CRASH_MIN and abs(z) / n >= CRASH_STEP:
                found.append((i, i + n - 1, z))
                break
    merged: list[list] = []
    for i, j, z in found:
        if merged and i <= merged[-1][1] + 1 and np.sign(z) == np.sign(merged[-1][2]):
            merged[-1][1] = max(merged[-1][1], j)
            merged[-1][2] = _sum_zoom(seg[merged[-1][0]:merged[-1][1] + 1])
        else:
            merged.append([i, j, z])
    out = []
    for i, j, z in merged:          # a window may start on still steps before the zoom: trim it to the zoom itself
        sign = 1 if z > 0 else -1
        while i < j and seg[i]["zoom"] * sign < CRASH_STEP / 3:
            i += 1
        while j > i and seg[j]["zoom"] * sign < CRASH_STEP / 3:
            j -= 1
        out.append((i, j, float(_sum_zoom(seg[i:j + 1]))))
    return out


def _rigid(st: dict) -> bool:
    """The step moves like a camera (the blocks agree), not like things moving inside the picture."""
    m = float(np.hypot(st["tx"], st["ty"])) * OUT_W
    return not st.get("flat") and st["res"] * OUT_W <= max(1.5, 0.35 * m)


def _shake(seg: list[dict], fps: int) -> dict | None:
    """Handheld shake in a shot: the camera moves a little on most steps (rigidly: the blocks agree), and its path
    jitters round its moving average (SHAKE_SMOOTH s) by SHAKE_PX or more, changing direction SHAKE_TURNS+ times a
    second. A few big moves (an element sliding in, a cut-like change) are not a shake.
    {"px": RMS at 1080 px wide, "hz": oscillations a second, "rot": RMS degrees} or None."""
    if len(seg) / fps < SHAKE_MIN_SHOT:
        return None
    rig = [_rigid(s) for s in seg]
    moving = [r and float(np.hypot(s["tx"], s["ty"])) * OUT_W >= SHAKE_STEP_PX for s, r in zip(seg, rig)]
    if sum(moving) / len(seg) < SHAKE_MOVING:
        return None
    x = np.cumsum([s["tx"] if r else 0.0 for s, r in zip(seg, rig)])
    y = np.cumsum([s["ty"] if r else 0.0 for s, r in zip(seg, rig)])
    rot = np.cumsum([s["rot"] if r else 0.0 for s, r in zip(seg, rig)])
    k = max(3, int(round(SHAKE_SMOOTH * fps)) | 1)

    def jitter(v):
        pad = np.pad(v, (k // 2, k // 2), mode="edge")
        return v - np.convolve(pad, np.ones(k) / k, mode="valid")
    jx, jy, jr = jitter(x), jitter(y), jitter(rot)
    px = float(np.sqrt(np.mean(jx ** 2 + jy ** 2))) * OUT_W
    main = jx if np.abs(jx).sum() >= np.abs(jy).sum() else jy
    vel = np.diff(main)
    turns = int(np.sum(np.sign(vel[1:]) * np.sign(vel[:-1]) < 0))
    per_s = turns / (len(seg) / fps)
    if px < SHAKE_PX or per_s < SHAKE_TURNS:
        return None
    return {"px": round(px, 1), "hz": round(per_s / 2, 1), "rot": round(float(np.sqrt(np.mean(jr ** 2))), 2)}


def _orbit(seg: list[dict], fps: int) -> tuple[int, int, float] | None:
    """(first, last step, edge slide in widths) of the longest run where the edges slide one way and the middle holds
    (or slides less, or the other way): parallax round a held subject."""
    ok = []
    for s in seg:
        e, m = s["edge_dx"], s["mid_dx"]
        ok.append(int(np.sign(e)) if abs(e) >= ORBIT_EDGE and abs(e - m) >= ORBIT_SPLIT * abs(e) else 0)
    best = None
    n_min = max(2, int(round(ORBIT_MIN * fps)))
    for sign in (1, -1):
        i = 0
        while i < len(ok):
            if ok[i] != sign:
                i += 1
                continue
            j, good = i, 1
            while j + 1 < len(ok) and (ok[j + 1] == sign or (j + 2 < len(ok) and ok[j + 2] == sign)):
                j += 1
                good += ok[j] == sign
            n = j - i + 1
            if n >= n_min and good / n >= ORBIT_SHARE and (best is None or n > best[1] - best[0] + 1):
                best = (i, j, float(sum(s["edge_dx"] for s in seg[i:j + 1])))
            i = j + 1
    return best


def slow_motion(frames: list[np.ndarray], k0: int, k1: int, fps: int,
                skip: frozenset[int] = frozenset()) -> tuple[float, float, float]:
    """(zoom, tx, ty) of the camera from frame k0 to frame k1 + 1, chained over SLOW_BASE seconds at a time: a slow
    push moves a block a fraction of a pixel per frame, which video compression rounds away, but several frames apart
    it is a clear shift."""
    k = max(1, int(round(SLOW_BASE * fps)))
    zoom, tx, ty = 1.0, 0.0, 0.0
    j = k0
    while j <= k1:
        b = min(j + k, k1 + 1)
        m = step_motion(frames[j], frames[b], skip)
        if not m.get("flat") and m["diff"] < media.CUT_DIFF:
            zoom *= 1.0 + m["zoom"]
            tx += m["tx"]
            ty += m["ty"]
        j = b
    return zoom - 1.0, tx, ty


def moves_in_shot(k0: int, k1: int, steps: list[dict], whips: list[dict], snaps: list[dict], fps: int,
                  frames: list[np.ndarray] | None = None) -> tuple[dict, list[dict]]:
    """The shot from step k0 to step k1 (both inside it): its base move and the moves inside it. With the frames, the
    shot's overlays are found and its steps measured again without them."""
    skip = overlay_blocks(frames, k0, k1) if frames is not None else frozenset()
    if skip:
        steps = list(steps)
        for k in range(k0, k1 + 1):
            steps[k] = step_motion(frames[k], frames[k + 1], skip)
    seg = steps[k0:k1 + 1]
    t0, t1 = k0 / fps, (k1 + 1) / fps
    out = []
    crash_steps = set()
    crash_zoom = 1.0
    runs = _crash_runs(seg, fps)
    for i, j, z in runs:
        sub = seg[i:j + 1]
        s_sum = sum(s["zoom"] for s in sub) or 1e-6
        fx = 0.5 - sum(s["tx"] for s in sub) / s_sum
        fy = 0.5 - sum(s["ty"] for s in sub) / s_sum * ASPECT
        after = seg[j + 1:j + 1 + int(round(0.5 * fps))]
        za = _sum_zoom(after)
        settle = "hold" if abs(za) < 0.03 else ("settle" if np.sign(za) != np.sign(z) else "continues")
        out.append({"move": "crash_zoom" if z > 0 else "snap_out", "t0": _r((k0 + i) / fps), "t1": _r((k0 + j + 1) / fps),
                    "dur": _r((j - i + 1) / fps), "zoom": _r(z), "focus": [_r(min(1, max(0, fx)), 2), _r(min(1, max(0, fy)), 2)],
                    "after": settle})
        crash_steps.update(range(i, j + 1))
        crash_zoom *= 1.0 + z
    for sn in snaps:
        if k0 - 1 <= sn["k"] <= k1 and not any(k0 + i - 2 <= sn["k"] <= k0 + j + 2 for i, j, _ in runs):
            out.append({"move": "crash_zoom" if sn["zoom"] > 0 else "snap_out", "t0": _r(sn["k"] / fps), "t1": _r((sn["k"] + 1) / fps),
                        "dur": _r(1 / fps), "zoom": sn["zoom"], "focus": [sn["focus_x"], sn["focus_y"]],
                        "after": "hold", "snap": True})
    base = [s for i, s in enumerate(seg) if i not in crash_steps]
    if frames is not None and len(seg) >= 2:      # the slow moves on a longer baseline, without the crash zooms
        z_all, x_all, y_all = slow_motion(frames, k0, k1, fps, skip)
        zoom = (1.0 + z_all) / crash_zoom - 1.0
        crash = [s for i, s in enumerate(seg) if i in crash_steps]
        pan_x, pan_y = x_all - sum(s["tx"] for s in crash), y_all - sum(s["ty"] for s in crash)
    else:
        zoom = _sum_zoom(base)
        pan_x, pan_y = sum(s["tx"] for s in base), sum(s["ty"] for s in base)
    dur = max(1e-6, t1 - t0)
    shake = _shake(seg, fps)
    orb = _orbit(seg, fps)
    if orb and (orb[1] - orb[0] + 1) / fps >= 0.5 * dur:
        i, j, e = orb
        main = {"move": "orbit", "dir": "right" if e > 0 else "left", "slide": _r(abs(e)), "confidence": "low"}
        out.append({"move": "orbit", "t0": _r((k0 + i) / fps), "t1": _r((k0 + j + 1) / fps),
                    "dur": _r((j - i + 1) / fps), "slide": _r(abs(e)), "dir": main["dir"], "confidence": "low"})
    elif abs(zoom) >= PUSH_MIN and abs(zoom) >= 0.6 * float(np.hypot(pan_x, pan_y)):
        main = {"move": "push_in" if zoom > 0 else "pull_out", "zoom": _r(zoom), "rate": _r(zoom / dur)}
    elif float(np.hypot(pan_x, pan_y)) >= PAN_MIN:
        d = ("right" if pan_x < 0 else "left") if abs(pan_x) >= abs(pan_y) else ("down" if pan_y < 0 else "up")
        main = {"move": "pan", "dir": d, "travel": _r(float(np.hypot(pan_x, pan_y))),
                "rate": _r(float(np.hypot(pan_x, pan_y)) / dur)}
    else:
        main = {"move": "static"}
    if main["move"] in ("push_in", "pull_out", "pan"):
        out.append({"move": main["move"], "t0": _r(t0), "t1": _r(t1), "dur": _r(dur),
                    **{k: v for k, v in main.items() if k != "move"}})
    if shake:
        main["shake"] = shake
        out.append({"move": "handheld", "t0": _r(t0), "t1": _r(t1), "dur": _r(dur), **shake})
    return main, out


def analyse(frames: list[np.ndarray], fps: int = FPS) -> dict:
    """Shots and moves of one video's frames (no moments yet)."""
    steps, sharp = steps_of(frames)
    whips = whip_runs(sharp, steps, fps)
    cuts, snaps = find_shots(steps, frames, fps)
    n = len(steps)
    bounds = [0] + [c + 1 for c in cuts] + [n]
    shots, moves = [], []
    for si, (a, b) in enumerate(zip(bounds, bounds[1:])):
        k0, k1 = a + (1 if si else 0), b - 2 if b < n else b - 1      # leave out the steps that touch a cut
        t0, t1 = a / fps, b / fps
        if k1 < k0:
            shots.append({"t0": _r(t0), "t1": _r(t1), "move": "static"})
            continue
        main, inside = moves_in_shot(k0, k1, steps, whips, snaps, fps, frames)
        for m in inside:
            m["shot"] = si
        shots.append({"t0": _r(t0), "t1": _r(t1), **main})
        moves += inside
    for w in whips:
        t0, t1 = w["i0"] / fps, (w["i1"] + 1) / fps
        joins = any(w["i0"] - 2 <= c + 1 <= w["i1"] + 2 for c in cuts)
        travel = sum(abs(s["tx"]) if w["axis"] == "x" else abs(s["ty"]) for s in steps[max(0, w["i0"] - 1):w["i1"] + 1])
        si = max(i for i, b in enumerate(bounds[:-1]) if b <= max(0, w["i0"] - 1)) if bounds else 0
        moves.append({"move": "whip_pan", "t0": _r(t0), "t1": _r(t1), "dur": _r(t1 - t0), "axis": w["axis"],
                      "joins": joins, "travel": _r(travel), "shot": si})
    moves.sort(key=lambda m: (m["t0"], m["move"]))
    seconds = len(frames) / fps
    return {"fps": fps, "seconds": _r(seconds, 2), "cuts": [_r((c + 1) / fps) for c in cuts], "shots": shots,
            "moves": moves}


# ------------------------------------------------------------------ moments


def loudness_hits(y: np.ndarray, sr: int = media.SR) -> list[float]:
    """Times where the sound jumps HIT_RISE_DB above the half second before it (a hit, a scare sting, a slam)."""
    hop = int(0.05 * sr)
    if len(y) < hop * 12:
        return []
    lv = np.array([media._db(media._rms(y[i:i + hop])) for i in range(0, len(y) - hop, hop)])
    out = []
    for i in range(10, len(lv) - 3):
        before = float(np.median(lv[i - 10:i - 1]))
        if lv[i:i + 3].max() - before >= HIT_RISE_DB and lv[i] > lv[i - 1] + 3:
            t = round(i * hop / sr, 2)
            if not out or t - out[-1] >= 0.5:
                out.append(t)
    return out


def moments_of(anatomy: dict | None, media_json: dict | None, hits: list[float] | None = None,
               seconds: float | None = None) -> dict[str, list[float]]:
    """{moment kind: [times]} the reel study knows about a reel."""
    read = (anatomy or {}).get("read") or {}
    out: dict[str, list[float]] = {k: [] for k in MOMENTS}
    beats = read.get("beats") or []
    hook = next((b for b in beats if b.get("role") == "hook"), None)
    out["hook"] = [0.0] if (hook or seconds or anatomy is None) else []
    out["turn"] = [float(t["t"]) for t in read.get("turns") or [] if isinstance(t.get("t"), (int, float))]
    rev = []
    pay = read.get("payoff") or {}
    if isinstance(pay.get("t"), (int, float)):
        rev.append(float(pay["t"]))
    rev += [float(d["t"]) for d in read.get("retention_devices") or []
            if d.get("device") == "reveal" and isinstance(d.get("t"), (int, float))]
    rev += [float(b["t0"]) for b in beats if b.get("role") == "payoff" and isinstance(b.get("t0"), (int, float))]
    out["reveal"] = sorted(set(round(t, 2) for t in rev))
    out["cta"] = [float(b["t0"]) for b in beats if b.get("role") == "ask" and isinstance(b.get("t0"), (int, float))]
    snd = (media_json or {}).get("sound") or {}
    sfx = [float(e["t"]) for e in snd.get("sfx") or [] if isinstance(e.get("t"), (int, float))]
    allhits = sorted(set(round(t, 2) for t in sfx + list(hits or [])))
    merged: list[float] = []
    for t in allhits:
        if not merged or t - merged[-1] >= 0.3:
            merged.append(t)
    out["hit"] = merged
    vo = (media_json or {}).get("voice") or {}
    out["emphasis"] = [float(e["t"]) for e in vo.get("emphasised") or [] if isinstance(e.get("t"), (int, float))]
    return out


FAST = ("crash_zoom", "snap_out", "whip_pan")


def _opens(t: float, m: dict) -> bool:
    """Part of the hook: the first shot's own move, or a fast move inside the first HOOK_S seconds."""
    return m.get("shot") == 0 if m["move"] not in FAST else t <= HOOK_S


def tie(measure: dict, moments: dict[str, list[float]]) -> dict:
    """Each move gets `serves` (the moments it starts on), and the reel gets `moments`: {kind: {"n", "moves": {move:
    count}}} (which move, if any, starts on each moment; a cut counts as "cut", nothing as "none"). The hook is the
    opening: the first shot's move and any fast move (crash zoom, snap out, whip) in the first HOOK_S seconds, plus
    "cut" when the picture cuts inside them."""
    starts = []
    for m in measure["moves"]:
        t = m["t0"] if m["move"] in FAST else measure["shots"][m["shot"]]["t0"]
        starts.append((t, m))
    for t, m in starts:
        m["serves"] = []
        for kind, times in moments.items():
            near = HIT_NEAR if kind == "hit" else NEAR
            if kind == "hook":
                if times and _opens(t, m):
                    m["serves"].append("hook")
                continue
            if any(abs(t - x) <= near for x in times):
                m["serves"].append(kind)
    out = {}
    cuts = measure.get("cuts") or []
    for kind, times in moments.items():
        if not times:
            continue
        counts: dict[str, int] = {}
        for x in times:
            near = HIT_NEAR if kind == "hit" else NEAR
            if kind == "hook":
                got = {m["move"] for t, m in starts if _opens(t, m)}
                if any(c <= HOOK_S for c in cuts):
                    got.add("cut")
            else:
                got = {m["move"] for t, m in starts if abs(t - x) <= near}
                if any(abs(c - x) <= near for c in cuts):
                    got.add("cut")
            for g in got or {"none"}:
                counts[g] = counts.get(g, 0) + 1
        out[kind] = {"n": len(times), "moves": dict(sorted(counts.items(), key=lambda kv: -kv[1]))}
    return {**measure, "moments": out}


def summary(measure: dict) -> dict:
    """Per-reel numbers: shots, the average shot, and per move: count, per 10 s, the share of shots it is the base
    move of, the median length and size."""
    sec = float(measure["seconds"]) or 1.0
    shots = measure["shots"]
    out = {"shots": len(shots), "avg_shot_s": _r(sec / max(1, len(shots)), 2), "moves": {}}
    for mv in MOVES:
        rows = [m for m in measure["moves"] if m["move"] == mv]
        base = sum(1 for s in shots if s["move"] == mv)
        if mv == "static":
            rows = []
        if not rows and not base:
            continue
        e = {"n": len(rows), "per_10s": _r(10 * len(rows) / sec, 2), "shot_share": _r(base / max(1, len(shots)), 3)}
        durs = [m["dur"] for m in rows if m.get("dur") is not None]
        if durs:
            e["dur_s"] = _r(float(np.median(durs)), 2)
        for key in ("zoom", "travel", "px", "hz", "slide", "rate"):
            vals = [abs(m[key]) for m in rows if isinstance(m.get(key), (int, float))]
            if vals:
                e[key] = _r(float(np.median(vals)), 3)
        if mv == "whip_pan" and rows:
            e["joins_share"] = _r(sum(1 for m in rows if m.get("joins")) / len(rows), 2)
        out["moves"][mv] = e
    return out


# ------------------------------------------------------------------ files


def measure_video(video: Path, anatomy: dict | None = None, media_json: dict | None = None,
                  audio: Path | None = None) -> dict:
    """The camera of one video, tied to its moments. `audio` (any file ffmpeg reads; default the video) gives the
    loudness hits."""
    frames = media.load_frames(Path(video), fps=FPS, width=FRAME_W)
    res = analyse(frames, FPS)
    hits = None
    if media_json is None:
        try:                    # no study measure of the sound (a look's reel): sudden jumps in loudness
            hits = loudness_hits(media.load_audio(Path(audio or video)))
        except RuntimeError:
            pass
    res = tie(res, moments_of(anatomy, media_json, hits, res["seconds"]))
    return {"version": VERSION, "made": _now(), **res, "summary": summary(res)}


def write(reel: str, runs: Path | None = None, log=print) -> dict:
    runs = Path(runs or RUNS)
    run = runs / reel
    src = media.sources(reel, runs)
    if not src:
        raise RuntimeError(f"{reel}: no kept video to measure (runs/{reel}/media/small.mp4)")
    an = media._load(run / "anatomy.json") if (run / "anatomy.json").exists() else None
    mj = media._load(run / "media.json") if (run / "media.json").exists() else None
    res = measure_video(src[1], an, mj, audio=src[0])
    (run / "camera.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"{reel}: camera measured ({res['summary']['shots']} shots, {len(res['moves'])} moves)")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="a reel id (reel-004) or 'all'")
    ap.add_argument("--force", action="store_true", help="with 'all': measure again reels that have a camera.json")
    a = ap.parse_args()
    if a.what == "all":
        reels = [p.name for p in sorted(RUNS.glob("*")) if p.is_dir() and media.sources(p.name) and
                 (a.force or not (p / "camera.json").exists())]
        for r in reels:
            try:
                write(r)
            except Exception as exc:  # noqa: BLE001
                print(f"{r}: skipped ({type(exc).__name__}: {str(exc)[:200]})")
        print(f"{len(reels)} reel(s) measured")
    else:
        res = write(a.what)
        print(json.dumps({"summary": res["summary"], "moments": res["moments"]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
