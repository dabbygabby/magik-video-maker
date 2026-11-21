"""Step 4: tidy the trace without redrawing it.

Every part (from step 3's label map) becomes ONE base shape (its whole silhouette, also under the parts drawn on top
of it) plus a few tone shapes: the part's pixels are clustered into 2-6 tones (k-means on the clean picture's own
colours), each tone's mask is traced again with vtracer (binary, spline, simplify). So a soft gradient that vtracer
had cut into many bands becomes a base and one or two shade shapes, specks vanish, layers are ordered and named.
The halftone shadow becomes one traced region filled with a dot <pattern> (two dot sizes: near / far).

    .venv/bin/python experiments/looks_v3/presenter/s4_tidy.py

Writes traced_tidy.svg / .png, work/tidy_parts.json (the model the next steps edit) and work/s4_report.json.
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
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT))
import svgpath as sp  # noqa: E402
from render_svg import svg_to_png  # noqa: E402
from s3_parts import ORDER  # noqa: E402

S = 2
W, H = 570, 677
PAPER = "#ECEAE6"
# part: (tones, speckle side in trace px, simplify tolerance, erode before clustering)
PLAN = {
    "neck": (3, 10, 1.6, 2), "tshirt": (2, 10, 1.6, 2), "jacket": (4, 9, 1.6, 2), "ears": (3, 6, 0.8, 1),
    "earring": (1, 3, 0.5, 0), "face_skin": (4, 10, 1.6, 2), "beard": (4, 8, 0.8, 2), "mouth": (4, 4, 0.5, 1),
    "nose": (3, 6, 0.8, 1), "eyes": (5, 3, 0.4, 1), "brows": (2, 5, 0.6, 1), "glasses": (2, 5, 0.6, 1),
    "cap": (3, 10, 2.0, 2), "cap_brim": (3, 8, 1.4, 2), "cap_badge": (6, 4, 0.5, 1),
}
THIN = {"eyes", "mouth", "brows", "earring", "glasses", "cap_badge", "nose"}


def dil(m: np.ndarray, r: int) -> np.ndarray:
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * r + 1))) > 127


def ero(m: np.ndarray, r: int) -> np.ndarray:
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(2 * r + 1))) > 127


def fill_holes(m: np.ndarray) -> np.ndarray:
    """`m` with its enclosed holes filled (flood from the border at half size, then back up)."""
    small = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize((m.shape[1] // 2, m.shape[0] // 2), Image.BOX)) > 100
    p = np.pad(~small, 1, constant_values=True)
    reach = np.zeros_like(p)
    reach[0, :] = reach[-1, :] = reach[:, 0] = reach[:, -1] = True
    while True:
        g = reach.copy()
        g[1:] |= reach[:-1]
        g[:-1] |= reach[1:]
        g[:, 1:] |= reach[:, :-1]
        g[:, :-1] |= reach[:, 1:]
        g &= p
        if (g == reach).all():
            break
        reach = g
    holes = ~reach[1:-1, 1:-1] & ~small
    big = np.asarray(Image.fromarray((holes * 255).astype(np.uint8)).resize((m.shape[1], m.shape[0]), Image.NEAREST)) > 127
    return m | dil(big, 1)


def propagate(lab: np.ndarray, target: np.ndarray, iters: int) -> np.ndarray:
    """Spread known labels (>= 0) into unknown (-1) pixels of `target`, nearest first."""
    lab = lab.copy()
    for _ in range(iters):
        unk = (lab < 0) & target
        if not unk.any():
            break
        new = lab.copy()
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            sh = np.roll(lab, (dy, dx), axis=(0, 1))
            take = unk & (new < 0) & (sh >= 0)
            new[take] = sh[take]
        if (new == lab).all():
            break
        lab = new
    return lab


def kmeans(px: np.ndarray, k: int, rounds: int = 14) -> np.ndarray:
    px = px.astype(np.float32)
    lum = px.mean(axis=1)
    order = np.argsort(lum)
    centres = np.stack([px[order[int((i + 0.5) / k * (len(px) - 1))]] for i in range(k)])
    for _ in range(rounds):
        d = ((px[:, None, :] - centres[None]) ** 2).sum(axis=2)
        a = d.argmin(axis=1)
        for i in range(k):
            if (a == i).any():
                centres[i] = px[a == i].mean(axis=0)
    return centres


def merge_close(centres: np.ndarray, min_dist: float) -> np.ndarray:
    keep: list[np.ndarray] = []
    for c in centres:
        if all(np.linalg.norm(c - o) >= min_dist for o in keep):
            keep.append(c)
    return np.stack(keep)


def trace_mask(mask: np.ndarray, ox: int, oy: int, speck: int, simplify: float, blur: float = 2.0) -> list[np.ndarray]:
    """Trace a mask to closed cubic paths. The mask is first doubled in size and blurred, so the stair-steps of the
    pixel grid do not end up as wobble in the curve; coordinates come back in the mask's own units."""
    if not mask.any():
        return []
    m = np.pad(mask, 4)
    im = Image.fromarray(np.where(m, 0, 255).astype(np.uint8))
    im = im.resize((im.width * 2, im.height * 2), Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur))
    im = im.point(lambda v: 255 if v > 127 else 0).convert("RGBA")
    cfg = vtracer.Config(clustering="binary", mode="spline", filter_speckle=speck * 2, corner_threshold=60,
                         length_threshold=4.0, splice_threshold=45, path_precision=2)
    cfg.simplify = simplify * 2
    svg = cfg.convert_pixels(im.tobytes(), im.width, im.height)
    subs: list[np.ndarray] = []
    for d in re.findall(r'<path d="([^"]*)"', svg):
        subs += sp.parse_d(d)
    return [s / 2 + np.array([ox - 4, oy - 4]) for s in subs]


def bbox(m: np.ndarray, pad: int = 6) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(m)
    return max(0, xs.min() - pad), max(0, ys.min() - pad), min(m.shape[1], xs.max() + pad + 1), min(m.shape[0], ys.max() + pad + 1)


def build_part(name: str, vis: np.ndarray, sil: np.ndarray, img: np.ndarray, side: str | None = None,
               ignore: np.ndarray | None = None, planes_on: np.ndarray | None = None) -> list[dict]:
    """Base + tone shapes of one part. `vis` = pixels where the part shows, `sil` = its whole silhouette."""
    k, speck, simp, er = PLAN[name]
    x0, y0, x1, y1 = bbox(sil)
    v, s, im = vis[y0:y1, x0:x1], sil[y0:y1, x0:x1], img[y0:y1, x0:x1]
    core = ero(v, er) if er else v
    if ignore is not None:
        core = core & ~ignore[y0:y1, x0:x1]
    if core.sum() < max(30, 0.25 * v.sum()):
        core = v
    px = im[core]
    step = max(1, len(px) // 30000)
    centres = merge_close(kmeans(px[::step], k), 9.0) if k > 1 else px.mean(axis=0, keepdims=True)
    lab = np.full(v.shape, -1, dtype=np.int16)
    d = ((im[core].astype(np.float32)[:, None, :] - centres[None]) ** 2).sum(axis=2)
    lab[core] = d.argmin(axis=1)
    lab = propagate(lab, s, 12)                              # hidden pixels next to visible ones: nearest tone
    known = lab[lab >= 0]
    lab[(lab < 0) & s] = np.bincount(known, minlength=len(centres)).argmax()   # further under other parts: base tone
    # smooth the tone map a little (mode filter), keeping it inside the silhouette
    sm = np.asarray(Image.fromarray((lab + 1).astype(np.uint8)).filter(ImageFilter.ModeFilter(5))).astype(np.int16) - 1
    lab = np.where(s & (sm >= 0), sm, lab)
    counts = [(int((lab == i).sum()), i) for i in range(len(centres))]
    counts.sort(reverse=True)
    base_i = counts[0][1]
    out = []
    tag = name if side is None else f"{name}:{side}"
    todo = counts[1:]
    if planes_on is None:
        subs = trace_mask(s, x0, y0, speck, simp, blur=3.2 if er == 2 else 2.0)
        if subs:
            out.append({"part": tag, "role": "base", "fill": sp.rgb_hex(centres[base_i]), "d": sp.to_d(subs, 1), "px": int(s.sum())})
    else:                                                    # planes lying on another part: only tones that differ from it
        todo = [(n, i) for n, i in counts if np.linalg.norm(centres[i] - planes_on) >= 11]
    for n, i in todo:
        if n < speck * speck:
            continue
        subs = trace_mask(lab == i, x0, y0, speck, simp)
        if subs:
            out.append({"part": tag, "role": "tone", "fill": sp.rgb_hex(centres[i]), "d": sp.to_d(subs, 1), "px": n})
    return out


GRADIENT = {"jacket": 9.0, "neck": 9.0, "tshirt": 9.0, "cap": 10.0}   # part: residual (0-255 lightness) that counts as a shade


def build_gradient_part(name: str, vis: np.ndarray, sil: np.ndarray, img: np.ndarray, grads: dict) -> list[dict]:
    """A part painted with a soft gradient: base = silhouette filled with a fitted linear gradient; only what is
    clearly darker or lighter than that gradient (fold lines, cast shadows, highlights) becomes a shade shape."""
    k, speck, simp, er = PLAN[name]
    thr = GRADIENT[name]
    x0, y0, x1, y1 = bbox(sil)
    v, s, im = vis[y0:y1, x0:x1], sil[y0:y1, x0:x1], img[y0:y1, x0:x1].astype(np.float32)
    core = ero(v, er)
    ys, xs = np.nonzero(core)
    px = im[core]
    A = np.stack([np.ones(len(xs)), xs, ys], axis=1).astype(np.float32)
    keep = np.ones(len(xs), dtype=bool)
    for _ in range(3):                                       # fit, drop what is far off (lines, shadows), fit again
        coef, *_ = np.linalg.lstsq(A[keep], px[keep], rcond=None)
        res = (px - A @ coef).mean(axis=1)
        keep = np.abs(res) < thr * 0.8
    yy, xx = np.mgrid[0:v.shape[0], 0:v.shape[1]]
    fit = coef[0][None, None, :] + xx[..., None] * coef[1][None, None, :] + yy[..., None] * coef[2][None, None, :]
    resid = im.mean(axis=2) - fit.mean(axis=2)
    out = []
    g = np.array([coef[1].mean(), coef[2].mean()])          # lightness change per pixel along x and y
    sy, sx = np.nonzero(s)
    if np.hypot(*g) * max(np.ptp(sx), np.ptp(sy)) < 6:       # under 6 levels across the part: flat
        fill = sp.rgb_hex(np.median(px[keep], axis=0))
    else:
        u = g / np.hypot(*g)
        t = sx * u[0] + sy * u[1]
        p0, p1 = u * t.min(), u * t.max()
        c0 = coef[0] + p0[0] * coef[1] + p0[1] * coef[2]
        c1 = coef[0] + p1[0] * coef[1] + p1[1] * coef[2]
        gid = f"grad-{name.replace('_', '-')}"
        grads[gid] = {"x1": round(float(p0[0] + x0), 1), "y1": round(float(p0[1] + y0), 1), "x2": round(float(p1[0] + x0), 1),
                      "y2": round(float(p1[1] + y0), 1), "stops": [sp.rgb_hex(c0), sp.rgb_hex(c1)]}
        fill = f"url(#{gid})"
    out.append({"part": name, "role": "base", "fill": fill, "d": sp.to_d(trace_mask(s, x0, y0, speck, simp, blur=3.2), 1), "px": int(s.sum())})
    for role, m in (("shade", v & (resid < -thr)), ("light", v & (resid > thr))):
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.ModeFilter(5))) > 127
        if m.sum() < 4 * speck * speck:
            continue
        subs = trace_mask(m, x0, y0, max(3, speck // 2), simp * 0.7, blur=1.2)
        if subs:
            out.append({"part": name, "role": role, "fill": sp.rgb_hex(np.median(im[m], axis=0)), "d": sp.to_d(subs, 1), "px": int(m.sum())})
    return out


def build_hi(kind: str, tag: str, box: list[int], clean: Image.Image, k: int = 6) -> list[dict]:
    """Eyes and mouth are ~45 px wide in the screenshot: trace them from a x6 enlargement of the picture itself, one
    mask per material (white / iris / dark / lip), instead of from the part's tone clusters."""
    pad = 9
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    big = clean.crop((x0, y0, x1, y1))
    big = big.resize((big.width * k, big.height * k), Image.LANCZOS)
    a = np.asarray(big).astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    white = (lum > 212) & (sat < 38)
    dark = lum < 92
    out: list[dict] = []

    def add(role: str, m: np.ndarray, speck: int = 5, simp: float = 0.6, colour=None) -> None:
        if m.sum() < 40:
            return
        subs = trace_mask(m, 0, 0, speck, simp, blur=1.6)
        subs = [sub / k * S + np.array([x0 * S, y0 * S]) for sub in subs]
        if subs:
            c = colour if colour is not None else sp.rgb_hex(np.median(a[m], axis=0))
            out.append({"part": tag, "role": role, "fill": c, "d": sp.to_d(subs, 1), "px": int(m.sum() / k / k * S * S)})

    if kind == "eye":
        grey = (b >= r - 8) & (lum >= 92) & (lum <= 212) & (sat < 46)
        iris = dil(ero(grey, 4), 4) & grey                   # the antialias fringe of the lash line is grey too: open it away
        seed = white | iris
        near = dil(seed, int(4.5 * k))                       # the glasses frame is 7+ px from the eye, the pupil under 4
        dark &= near
        ball = fill_holes(dil(ero(dil(white | iris | dark, 3), 3), 1)) & near    # the eye's whole opening
        pupil = dil(ero(dark, 8), 8) & dark                  # the lash line is thin, the pupil is a blob
        disc = fill_holes(ero(dil(iris | pupil, 9), 9)) & near   # iris with pupil and glint filled in
        pupil &= disc
        lash = dark & ~dil(pupil, 2)
        glint = white & ero(disc, 3)
        add("white", ball & ~lash, colour=sp.rgb_hex(np.median(a[white & ~glint], axis=0)))
        add("iris", disc)
        add("pupil", pupil, speck=3)
        add("glint", glint, speck=2, simp=0.4)
        add("lash", lash, speck=3, simp=0.5)
    else:
        lip = (g - b < 30) & (r > 150) & ~white & (sat > 30)
        lip = dil(ero(lip, 3), 3) & lip
        teeth = dil(ero(white, 2), 2) & white
        whole = fill_holes(ero(dil(lip | teeth, 4), 4))
        add("lip", whole, colour=sp.rgb_hex(np.median(a[lip], axis=0)))
        add("teeth", teeth)
        darker = lip & (lum < np.percentile(lum[lip], 35))
        darker = dil(ero(darker, 3), 3) & lip
        add("lipshade", darker, speck=6)
    return out


def dot_phase(img_l: np.ndarray, region: np.ndarray, period: int = 6) -> tuple[float, float]:
    """Where the halftone dots sit on the 6 px grid (circular mean of the dark pixels' positions)."""
    ys, xs = np.nonzero(region & (img_l < 70))
    out = []
    for v in (xs, ys):
        a = v / period * 2 * np.pi
        out.append(float((np.arctan2(np.sin(a).mean(), np.cos(a).mean()) / (2 * np.pi) * period) % period))
    return out[0] + 0.5, out[1] + 0.5


def main() -> None:
    t0 = time.time()
    clean = Image.open(HERE / "presenter_clean.png").convert("RGB")
    img = np.asarray(clean.resize((W * S, H * S), Image.LANCZOS))
    lab0 = np.asarray(Image.open(WORK / "part_labels.png")).astype(np.int16)
    fig = np.asarray(Image.open(WORK / "figure_mask.png").resize((W * S, H * S), Image.BICUBIC)) > 127
    idx = {n: i + 1 for i, n in enumerate(ORDER)}
    # ---- label clean-up: inside the figure every pixel belongs to a real part; slivers are smoothed away
    lab = lab0.copy()
    lab[~fig] = 0
    unknown = fig & ((lab == 0) | (lab == idx["shadow"]))
    lab = np.where(unknown, -1, lab)
    lab = propagate(lab, fig, 60)
    lab[lab < 0] = 0
    sm = np.asarray(Image.fromarray(lab.astype(np.uint8)).filter(ImageFilter.ModeFilter(7))).astype(np.int16)
    thin = np.array([0] + [n in THIN for n in ORDER], dtype=bool)
    ok = ~thin[lab] & ~thin[sm] & (sm > 0) & fig
    lab = np.where(ok, sm, lab)
    Image.fromarray((lab * 14).astype(np.uint8)).save(WORK / "part_labels_clean.png")
    M = {n: lab == idx[n] for n in ORDER}
    M["jacket"] = M["jacket"] | M["collar"]                 # the collar is drawn as lines on the jacket, not a fill
    above = {}
    order = [n for n in ORDER if n not in ("shadow", "collar")]
    for i, n in enumerate(order):
        u = np.zeros_like(fig)
        for m in order[i + 1:]:
            u |= M[m]
        above[n] = u
    # ---- silhouettes: what each part covers including what hides under the parts on top of it
    sil = {}
    for n in order:
        sil[n] = M[n] | (dil(M[n], 3) & above[n])
    face_u = M["face_skin"] | M["beard"] | M["mouth"] | M["nose"] | M["eyes"] | M["brows"]
    closed = ero(dil(face_u, 11), 11) & (face_u | M["glasses"] | M["cap_brim"])
    face = fill_holes(face_u | closed)
    rows = np.arange(face.shape[0])[:, None]
    has = face.any(axis=0)
    top = np.where(has, face.argmax(axis=0), 0)
    bot = np.where(has, face.shape[0] - 1 - face[::-1].argmax(axis=0), -1)
    col_hull = (rows >= top[None, :]) & (rows <= bot[None, :])
    face |= col_hull & (M["glasses"] | M["cap_brim"])
    face &= dil(ero(face, 11), 12)                           # opening: drops strips thinner than ~22 trace px (mislabelled edges)
    hat = M["cap"] | M["cap_brim"] | M["cap_badge"]
    cols = np.nonzero(face.any(axis=0))[0]
    mid = np.zeros_like(face)
    mid[:, int(np.percentile(cols, 6)):int(np.percentile(cols, 90))] = True   # not along the ear or the hat's side
    grow = face & mid
    for _ in range(4):                                       # forehead continues 40 trace px up under the hat
        grow |= np.roll(grow, -10, axis=0) & hat & mid
    sil["face_skin"] = face | (grow & hat) | (dil(face, 3) & above["face_skin"])
    sil["beard"] = M["beard"] | (dil(M["beard"], 4) & (M["mouth"] | above["beard"]))
    sil["cap"] = fill_holes(M["cap"] | M["cap_badge"]) | sil["cap"]
    sil["cap_badge"] = fill_holes(M["cap_badge"])
    sil["neck"] = M["neck"] | (dil(M["neck"], 8) & above["neck"])
    sil["tshirt"] = M["tshirt"] | (dil(M["tshirt"], 6) & above["tshirt"])

    shapes: list[dict] = []
    grads: dict[str, dict] = {}
    jev = {k: v["box"] for k, v in json.loads((WORK / "part_boxes.json").read_text()).items()}
    # ---- shadow: one traced region (it also runs a little under the figure), two dot sizes
    sh = np.asarray(Image.open(WORK / "shadow_mask.png").resize((W * S, H * S), Image.BICUBIC)) > 127
    region = (sh | (dil(sh, 12) & fig)) & ~ero(fig, 12)
    region = ero(dil(region, 4), 4)
    near = region & dil(fig, 30)
    px_, py_ = dot_phase(np.asarray(clean.convert("L")), np.asarray(Image.open(WORK / "shadow_mask.png")) > 127)
    shapes.append({"part": "shadow", "role": "far", "fill": "url(#dots-far)", "d": sp.to_d(trace_mask(region, 0, 0, 12, 1.5), 1), "px": int(region.sum())})
    shapes.append({"part": "shadow", "role": "near", "fill": "url(#dots-near)", "d": sp.to_d(trace_mask(near, 0, 0, 12, 1.5), 1), "px": int(near.sum())})
    mid_x = W * S * 0.5
    for n in order:
        if not M[n].any():
            continue
        if n == "eyes":
            for side in ("l", "r"):
                shapes += build_hi("eye", f"eyes:{side}", jev[f"eye_{side}"], clean)
        elif n == "mouth":
            shapes += build_hi("mouth", "mouth", jev["mouth"], clean)
        elif n == "brows":
            xs = np.nonzero(M[n])[1]
            cut = (xs.min() + xs.max()) / 2
            left = np.zeros_like(fig)
            left[:, :int(cut)] = True
            for side, half in (("l", left), ("r", ~left)):
                if (M[n] & half).any():
                    shapes += build_part(n, M[n] & half, sil[n] & half, img, side)
        elif n in GRADIENT:
            shapes += build_gradient_part(n, M[n], sil[n], img, grads)
        elif n == "face_skin":
            # the thin rim of skin along the glasses frame is its contact shadow: not a plane of the face
            got = build_part(n, M[n], sil[n], img, ignore=dil(M["glasses"], 8))
            face_rgb = np.array(sp.hex_rgb(got[0]["fill"]), dtype=np.float32)
            shapes += got
        elif n == "nose":
            shapes += build_part(n, M[n], M[n], img, ignore=dil(M["glasses"], 8), planes_on=face_rgb)
        else:
            shapes += build_part(n, M[n], sil[n], img)
    model = {"viewBox": [0, 0, W * S, H * S], "dots": {"period": 6 * S, "x": round(px_ * S, 2), "y": round(py_ * S, 2),
                                                        "r_near": 2.55 * S, "r_far": 1.6 * S, "fill": "#14110F"},
             "gradients": grads, "shapes": shapes}
    (WORK / "tidy_parts.json").write_text(json.dumps(model))
    svg = compose(model)
    (HERE / "traced_tidy.svg").write_text(svg)
    flat = svg.replace("<!--paper-->", f'<rect width="100%" height="100%" fill="{PAPER}"/>')
    svg_to_png(flat, HERE / "traced_tidy.png", W, H)
    # ---- numbers
    from reelgen.studio import look_measure as lm
    raw = (HERE / "traced_raw.svg").read_text()
    d_tidy = measure_diff(lm, HERE / "traced_tidy.png", WORK / "diff_tidy.png")
    d_raw = measure_diff(lm, HERE / "traced_raw.png", WORK / "diff_raw.png")
    pts = sum(sp.points({"subs": sp.parse_d(s["d"])}) for s in shapes)
    rep = {"paths_raw": raw.count("<path"), "kb_raw": round(len(raw) / 1024), "paths_tidy": svg.count("<path"),
           "kb_tidy": round(len(svg) / 1024, 1), "points_tidy": pts,
           "diff_vs_clean": {"raw_trace_mean": round(d_raw["mean"], 4), "tidy_mean": round(d_tidy["mean"], 4), "tidy_hot": d_tidy["hot"]},
           "per_part": {}, "seconds": round(time.time() - t0, 1)}
    for s in shapes:
        p = s["part"].split(":")[0]
        rep["per_part"][p] = rep["per_part"].get(p, 0) + 1
    (WORK / "s4_report.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


def measure_diff(lm, ours: Path, dest: Path, ref: Path | None = None) -> dict:
    """look_measure.diff_map wants the reference at the studio's canvas width: hand it resized copies."""
    ref = ref or (HERE / "presenter_clean.png")
    h = round(lm.CANVAS_W * H / W)
    tmp_r, tmp_o = WORK / "_diff_ref.png", WORK / "_diff_ours.png"
    Image.open(ref).convert("RGB").resize((lm.CANVAS_W, h), Image.LANCZOS).save(tmp_r)
    Image.open(ours).convert("RGB").resize((lm.CANVAS_W, h), Image.LANCZOS).save(tmp_o)
    return lm.diff_map(tmp_r, tmp_o, [], dest)


def defs(model: dict) -> str:
    d = model["dots"]
    p = d["period"]
    out = "<defs>"
    for name, r in (("dots-near", d["r_near"]), ("dots-far", d["r_far"])):
        out += (f'<pattern id="{name}" width="{p}" height="{p}" patternUnits="userSpaceOnUse" x="{d["x"] - p / 2}" y="{d["y"] - p / 2}">'
                f'<circle cx="{p / 2}" cy="{p / 2}" r="{r}" fill="{d["fill"]}"/></pattern>')
    for gid, g in model.get("gradients", {}).items():
        out += (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{g["x1"]}" y1="{g["y1"]}" x2="{g["x2"]}" y2="{g["y2"]}">'
                f'<stop offset="0" stop-color="{g["stops"][0]}"/><stop offset="1" stop-color="{g["stops"][1]}"/></linearGradient>')
    return out + "</defs>"


def compose(model: dict) -> str:
    vb = model["viewBox"]
    groups: dict[str, list[dict]] = {}
    for s in model["shapes"]:
        groups.setdefault(s["part"], []).append(s)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb[0]} {vb[1]} {vb[2]} {vb[3]}" width="{vb[2] // 2}" height="{vb[3] // 2}">',
           defs(model), "<!--paper-->"]
    done = set()
    for part in ["shadow", "neck", "tshirt", "jacket", "ears", "earring", "face_skin", "beard", "mouth", "nose", "eyes",
                 "brows", "glasses", "cap", "cap_brim", "cap_badge"]:
        keys = [k for k in groups if k.split(":")[0] == part]
        if not keys:
            continue
        inner = ""
        if len(keys) == 1 and ":" not in keys[0]:
            inner = "".join(f'<path d="{s["d"]}" fill="{s["fill"]}"/>' for s in groups[keys[0]])
        else:
            for k in sorted(keys):
                side = k.split(":")[1]
                single = {"eyes": "eye", "brows": "brow"}[part]
                inner += f'<g id="{single}-{side}">' + "".join(f'<path d="{s["d"]}" fill="{s["fill"]}"/>' for s in groups[k]) + "</g>"
        out.append(f'<g id="{part.replace("_", "-")}">{inner}</g>')
        done.add(part)
    out.append("</svg>")
    return "\n".join(out)


if __name__ == "__main__":
    main()
