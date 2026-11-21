"""Steps 5 + 6: a NEW person built only from the traced parts (work/tidy_parts.json), written as an animatable SVG.

Nothing here writes a fresh outline. Every path is one of the traced paths after: picking sub-paths, deleting,
duplicating, an affine move (scale / rotate / shift about a point), one smooth jaw warp, and a new fill.

Who changes: cap + brim + badge -> a dark beanie (crown and cuff are the cap's crown path, squashed; the cuff is the
same path again, so its edge is the artist's curve); glasses, earring and beard go; the beard's moustache sub-path
stays as a black moustache; skin, eyes (rounder, brown, looking ahead), brows (thicker, black, other tilt), nose
(wider), jaw (narrower, longer) change; the green collared jacket becomes a terracotta collarless cardigan over a
cream t-shirt. What stays: head construction and tilt, where the shade planes sit, the edge quality, the proportions,
the halftone shadow (the measured dot grid; the band is the new silhouette shifted, as in the original).

    .venv/bin/python experiments/looks_v3/presenter/s5_new.py      # writes new_character.svg + .png, acting_sheet.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import svgpath as sp  # noqa: E402
from render_svg import svg_to_png  # noqa: E402

W2, H2 = 1140, 1354
PAPER = "#ECEAE6"
CX = 628.0                      # the face's centre line (trace units)
PIVOT = (612.0, 930.0)          # where the head turns on the neck
MODEL = json.loads((WORK / "tidy_parts.json").read_text())
STATS = {"traced_points_reused": 0, "paths": 0, "fresh_points": 0}


# ------------------------------------------------------------------ picking traced shapes
def get(part: str, role: str | None = None, n: int = 0) -> dict:
    hits = [s for s in MODEL["shapes"] if s["part"] == part and (role is None or s["role"] == role)]
    s = hits[n]
    return {"subs": sp.parse_d(s["d"]), "fill": s["fill"], "src": f'{part}/{s["role"]}/{n}'}


def subs(shape: dict, keep=None, min_area: float = 0.0, box=None) -> dict:
    """Keep some sub-paths: by index list, by minimum area, and / or by bbox centre inside `box`."""
    out = []
    for i, s in enumerate(shape["subs"]):
        m = sp.measure({"subs": [s]})
        if keep is not None and i not in keep:
            continue
        if m["area"] < min_area:
            continue
        if box is not None:
            cx, cy = (m["box"][0] + m["box"][2]) / 2, (m["box"][1] + m["box"][3]) / 2
            if not (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]):
                continue
        out.append(s)
    return {**shape, "subs": out}


def biggest(shape: dict, n: int = 1) -> dict:
    order = sorted(shape["subs"], key=lambda s: -sp.measure({"subs": [s]})["area"])
    return {**shape, "subs": order[:n]}


def centre(shape: dict) -> tuple[float, float]:
    b = sp.measure(shape)["box"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def fill(shape: dict, colour: str) -> dict:
    return {**shape, "fill": colour}


def mv(shape: dict, fn) -> dict:
    return sp.move(shape, fn)


# ------------------------------------------------------------------ the few transforms
def skin(hex_or_rgb) -> str:
    """The original's skin tones, deeper and browner, keeping their steps."""
    c = np.array(sp.hex_rgb(hex_or_rgb) if isinstance(hex_or_rgb, str) else hex_or_rgb, dtype=float)
    return sp.rgb_hex(c * np.array([0.80, 0.715, 0.635]))


def jaw(p: np.ndarray) -> np.ndarray:
    """Narrower, slightly longer lower face: nothing above the cheek line moves."""
    y0, y1 = 640.0, 957.0
    t = np.clip((p[:, 1] - y0) / (y1 - y0), 0, 1)
    t = t * t * (3 - 2 * t)
    x = CX + (p[:, 0] - CX) * (1 - 0.085 * t)
    y = p[:, 1] + 20.0 * t
    return np.stack([x, y], axis=1)


def then(*fns):
    def fn(p):
        for f in fns:
            p = f(p)
        return p
    return fn


# ------------------------------------------------------------------ build
def build(diagnostic: bool = False) -> dict:
    """`diagnostic` puts the traced glasses and the whole traced beard (dark brown) back on the new character. It is
    NOT a deliverable (too close to the original person): it only tells us whether a judge reacts to what is
    depicted (glasses, beard) or to how it is drawn."""
    L: dict[str, list[dict]] = {}

    def put(group: str, *shapes: dict) -> None:
        for s in shapes:
            if s["subs"]:
                L.setdefault(group, []).append(s)

    # ---- body: neck (plus a hidden stub up into the head so a tilt never opens a gap), t-shirt, cardigan
    neck = get("neck", "base")
    g = MODEL["gradients"]["grad-neck"]
    grads = {"grad-neck": {**g, "stops": [skin(g["stops"][0]), skin(g["stops"][1])]}}
    stub = fill(mv(biggest(neck), sp.about(*centre(neck), sx=0.74, sy=1.0, dy=-58)), skin(g["stops"][1]))
    put("body/neck", stub, fill(biggest(neck), "url(#grad-neck)"))
    tee = get("tshirt", "base")
    put("body/tshirt", fill(biggest(tee), "#E7E0D3"))
    put("body/tshirt", fill(subs(get("tshirt", "shade"), min_area=200), "#CDC4B3"))       # the neckline rib
    jg = MODEL["gradients"]["grad-jacket"]
    grads["grad-cardigan"] = {**jg, "stops": ["#C3654A", "#DA7A5C"]}
    put("body/cardigan", fill(subs(get("jacket", "base"), min_area=5000), "url(#grad-cardigan)"))
    folds = get("jacket", "shade")
    keep = [i for i, s in enumerate(folds["subs"])
            if (lambda b: (b[2] - b[0]) < 30 and (b[3] - b[1]) > 60 and b[1] > 1030)(sp.measure({"subs": [s]})["box"])]
    put("body/cardigan", fill(subs(folds, keep=keep), "#AD5640"))                         # front edges and sleeve folds; collar lines dropped

    # ---- head
    ears = get("ears", "base")
    put("head/ears", fill(mv(ears, jaw), skin(ears["fill"])))
    et = get("ears", "tone", 0)
    put("head/ears", fill(subs(et, min_area=150), skin(et["fill"])))
    face = get("face_skin", "base")
    base_col = skin(face["fill"])
    put("head/face", fill(mv(biggest(face), jaw), base_col))
    for i in range(sum(1 for q in MODEL["shapes"] if q["part"] == "face_skin" and q["role"] == "tone")):
        t = get("face_skin", "tone", i)
        band = [j for j, q in enumerate(t["subs"]) if (lambda b: b[2] - b[0] > 300 and b[1] < 440)(sp.measure({"subs": [q]})["box"])]
        if band:                                              # the shadow under the brim -> the shadow under the cuff
            put("head/face", fill(mv(subs(t, keep=band), jaw), skin(t["fill"])))
        bags = subs(t, box=(480, 555, 720, 600), min_area=200)   # the two under-eye planes
        if bags["subs"] and sp.hex_rgb(t["fill"])[0] > 200:
            put("head/face", fill(mv(bags, sp.affine(f=9)), skin(t["fill"])))
    stubble = biggest(get("beard", "base"))                   # the beard's whole outline, kept only as a faint plane of the lower face
    plane_col = sp.rgb_hex(np.array(sp.hex_rgb(base_col)) * 0.95)
    put("head/face", fill(mv(stubble, then(sp.about(CX, 800, sx=0.985, sy=0.97), jaw)), plane_col))
    strap = subs(get("beard", "tone", 0), keep=[1])           # the beard's lower band, kept as the plane under the jaw
    put("head/face", fill(mv(strap, then(sp.about(CX, 880, sx=0.97, sy=0.92, dy=4), jaw)), plane_col))   # same colour as the plane: it carries the jaw's outline
    nbox = (534, 519, 662, 700)
    nfn = sp.about(598, 610, sx=1.16, sy=1.03)
    for i in range(sum(1 for q in MODEL["shapes"] if q["part"] == "nose")):
        t = get("nose", "tone", i)
        solid = [j for j, q in enumerate(t["subs"]) if (lambda m: m["area"] > 300 and m["area"] > 0.27 * (m["box"][2] - m["box"][0]) * (m["box"][3] - m["box"][1]))(sp.measure({"subs": [q]}))]
        put("head/nose", fill(mv(subs(t, keep=solid, box=nbox), nfn), skin(t["fill"])))   # solid planes only: thin arcs are the glasses' shadow

    # ---- mouths: the traced mouth (lip outline, teeth, lip shade) is "half"; closed and open are the same paths squashed / stretched
    lip, teeth, lshade = get("mouth", "lip"), get("mouth", "teeth"), get("mouth", "lipshade")
    mcx, mcy = centre(lip)
    top = sp.measure(lip)["box"][1]
    LIP, LIPD, INSIDE = "#9A5646", "#7E4034", "#3D1B17"
    mfix = then(sp.about(mcx, mcy, sx=0.94, sy=1.0, dy=8), jaw)
    put("head/mouth-half", fill(mv(lip, mfix), LIP), fill(mv(teeth, mfix), "#F6EFE2"), fill(mv(biggest(lshade), mfix), LIPD))
    put("head/mouth-closed", fill(mv(lip, then(sp.about(mcx, mcy, sx=0.9, sy=0.42), mfix)), LIP),
        fill(mv(biggest(lshade), then(sp.about(mcx, mcy, sx=1.0, sy=0.5, dy=-8), mfix)), LIPD))
    put("head/mouth-open", fill(mv(lip, then(sp.about(mcx, top, sx=0.86, sy=2.5), mfix)), LIP),
        fill(mv(lip, then(sp.about(mcx, top, sx=0.72, sy=2.0, dy=5), mfix)), INSIDE),
        fill(mv(teeth, then(sp.about(mcx, top, sx=0.82, sy=1.25, dy=3), mfix)), "#F6EFE2"),
        fill(mv(biggest(lshade), then(sp.about(mcx, top, sx=0.5, sy=1.4, dy=30), mfix)), "#B4614F"))
    tache = subs(get("beard", "tone", 0), keep=[0])
    tcx, tcy = centre(tache)
    put("head/moustache", fill(mv(tache, then(sp.about(tcx, tcy, sx=1.02, sy=1.0, dy=8), jaw)), "#241C18"))

    # ---- eyes: rounder, a touch closer to level, brown, looking straight ahead
    for side, rot, dx in (("l", -5.0, 4.0), ("r", 4.0, -4.0)):
        white, iris, pupil = get(f"eyes:{side}", "white"), get(f"eyes:{side}", "iris"), get(f"eyes:{side}", "pupil")
        glint, lash = get(f"eyes:{side}", "glint"), get(f"eyes:{side}", "lash")
        white = biggest(white)
        ecx, ecy = centre(white)
        efn = sp.about(ecx, ecy, sx=1.04, sy=1.42, deg=rot, dx=dx, dy=6)
        icx, _ = centre(iris)
        gaze = sp.affine(e=(ecx - icx) * 0.8)                # slide iris, pupil and glint to the middle of the eye
        ifn = then(gaze, efn)
        put(f"head/eyes/eye-{side}", fill(mv(white, efn), "#F7F3EA"), fill(mv(iris, ifn), "#5A3523"),
            fill(mv(pupil, ifn), "#17110E"), fill(mv(glint, ifn), "#F3EEE6"), fill(mv(lash, efn), "#1F1713"))
    for side, rot in (("l", 5.0), ("r", -6.0)):
        brow = get(f"brows:{side}", "base")
        bcx, bcy = centre(brow)
        put(f"head/brows/brow-{side}", fill(mv(brow, sp.about(bcx, bcy, sx=0.93, sy=1.22, deg=rot, dy=-12)), "#261D19"))

    if diagnostic:
        L["head/moustache"] = []
        bb = get("beard", "base")
        put("head/moustache", fill(mv(bb, jaw), "#5E3D2B"))
        for i, col in enumerate(("#4A2E20", "#553626", "#6B4733")):
            try:
                put("head/moustache", fill(mv(get("beard", "tone", i), jaw), col))
            except IndexError:
                pass
        put("head/brows/brow-r", get("glasses", "base"), fill(get("glasses", "tone", 0), "#E9D2B8"))

    # ---- beanie from the cap's crown path
    crown = biggest(get("cap", "base"))
    b = sp.measure(crown)["box"]
    hx, hy = (b[0] + b[2]) / 2, b[3]
    top_y, left_x = b[1], b[0]

    def dome(p: np.ndarray) -> np.ndarray:
        """Round the boxy trucker crown into a dome (narrower towards the top) and pull in the pointed corner the
        brim left at the bottom-left."""
        u = np.clip((hy - p[:, 1]) / (hy - top_y), 0, 1)
        x = hx + (p[:, 0] - hx) * (1 - 0.20 * u ** 2)
        lim = left_x + 88
        x = np.where(x < lim, lim - (lim - x) * 0.12, x)
        return np.stack([x, p[:, 1]], axis=1)

    cuff_fn = then(dome, sp.about(hx, hy, sx=0.965, sy=0.80, dy=18))
    crown_fn = then(dome, sp.about(hx, hy, sx=0.965, sy=0.70, dy=18 - 72))
    put("head/beanie", fill(mv(crown, cuff_fn), "#443A34"), fill(mv(crown, crown_fn), "#2B2521"))
    side_panel = subs(get("cap", "shade"), min_area=1500)
    put("head/beanie", fill(mv(side_panel, crown_fn), "#1B1714"))
    return {"layers": L, "grads": grads}


# ------------------------------------------------------------------ write
def tag(shape: dict, extra: str = "") -> str:
    STATS["paths"] += 1
    STATS["traced_points_reused"] += sp.points(shape)
    return sp.path_tag(shape, 1, extra)


def defs(grads: dict) -> str:
    d = MODEL["dots"]
    p = d["period"]
    out = "<defs>"
    for name, r in (("dots-near", d["r_near"]), ("dots-far", d["r_far"])):
        out += (f'<pattern id="{name}" width="{p}" height="{p}" patternUnits="userSpaceOnUse" x="{d["x"] - p / 2}" y="{d["y"] - p / 2}">'
                f'<circle cx="{p / 2}" cy="{p / 2}" r="{r}" fill="{d["fill"]}"/></pattern>')
    for gid, g in grads.items():
        out += (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{g["x1"]}" y1="{g["y1"]}" x2="{g["x2"]}" y2="{g["y2"]}">'
                f'<stop offset="0" stop-color="{g["stops"][0]}"/><stop offset="1" stop-color="{g["stops"][1]}"/></linearGradient>')
    return out + "</defs>"


def shadow(layers: dict, prefix: str, names: list[str]) -> str:
    """The halftone band: the silhouette's own base paths again, shifted right and a little up, filled with dots."""
    sil = [s for n in names for s in layers.get(f"{prefix}/{n}", [])[:2]]
    out = ""
    for pat, dx, dy in (("dots-far", 50, -14), ("dots-near", 28, -8)):
        out += f'<g transform="translate({dx},{dy})">' + "".join(
            f'<path d="{sp.to_d(s["subs"], 1)}" fill="url(#{pat})"/>' for s in sil) + "</g>"
    return out


def svg_text(model: dict, mouth: str = "closed", head_deg: float = 0.0, blink: bool = False, inner_only: bool = False) -> str:
    L = model["layers"]

    def grp(key: str) -> str:
        return "".join(tag(s) for s in L.get(key, []))

    rot = f' transform="rotate({head_deg} {PIVOT[0]} {PIVOT[1]})"' if head_deg else ""
    eyes = ""
    for side in ("l", "r"):
        shapes = L[f"head/eyes/eye-{side}"]
        ex, ey = centre(shapes[0])
        sq = f' transform="translate({ex:.1f} {ey:.1f}) scale(1 0.1) translate({-ex:.1f} {-ey:.1f})"' if blink else ""
        eyes += f'<g id="eye-{side}"{sq}>' + "".join(tag(s) for s in shapes) + "</g>"
    brows = "".join(f'<g id="brow-{side}">' + grp(f"head/brows/brow-{side}") + "</g>" for side in ("l", "r"))
    mouths = ""
    for m in ("closed", "half", "open"):
        hide = "" if m == mouth else ' display="none"'
        mouths += f'<g id="mouth-{m}"{hide}>' + grp(f"head/mouth-{m}") + "</g>"
    body = (
        f'<g id="shadow"><g id="shadow-body">{shadow(L, "body", ["neck", "cardigan"])}</g>'
        f'<g id="shadow-head"{rot}>{shadow(L, "head", ["ears", "face", "beanie"])}</g></g>'
        f'<g id="body"><g id="neck">{grp("body/neck")}</g><g id="tshirt">{grp("body/tshirt")}</g><g id="cardigan">{grp("body/cardigan")}</g></g>'
        f'<g id="head"{rot}><g id="ears">{grp("head/ears")}</g><g id="face">{grp("head/face")}</g><g id="nose">{grp("head/nose")}</g>'
        f'{mouths}<g id="moustache">{grp("head/moustache")}</g><g id="eyes">{eyes}</g><g id="brows">{brows}</g>'
        f'<g id="beanie">{grp("head/beanie")}</g></g>')
    if inner_only:
        return body
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W2} {H2}" width="{W2 // 2}" height="{H2 // 2}">'
            f'{defs(model["grads"])}{body}</svg>')


def acting_sheet(model: dict, dest: Path) -> None:
    panels = [("head -6°", dict(head_deg=-6.0, mouth="closed")), ("head +6°", dict(head_deg=6.0, mouth="closed")),
              ("blink", dict(blink=True, mouth="closed")), ("mouth half", dict(mouth="half")), ("mouth open", dict(mouth="open"))]
    vb = (150, 150, 900, 1000)                      # head and shoulders
    pw, ph = 450, 500
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {pw * 5} {ph + 44}">{defs(model["grads"])}'
           f'<rect width="100%" height="100%" fill="{PAPER}"/>']
    for i, (label, kw) in enumerate(panels):
        inner = svg_text(model, inner_only=True, **kw)
        out.append(f'<svg x="{i * pw}" y="44" width="{pw}" height="{ph}" viewBox="{vb[0]} {vb[1]} {vb[2]} {vb[3]}">{inner}</svg>'
                   f'<text x="{i * pw + 16}" y="30" font-family="ReelGrotesk" font-size="22" fill="#1A1714">{label}</text>'
                   + (f'<line x1="{i * pw}" y1="0" x2="{i * pw}" y2="{ph + 44}" stroke="#C9C5BE"/>' if i else ""))
    out.append("</svg>")
    svg_to_png("".join(out), dest, pw * 5, ph + 44, background=PAPER)


def main() -> None:
    model = build()
    STATS.update(paths=0, traced_points_reused=0)
    svg = svg_text(model)
    (HERE / "new_character.svg").write_text(svg)
    stats = dict(STATS)
    stats["points_by_source_part"] = {}
    for shapes in model["layers"].values():
        for sh in shapes:
            k = sh.get("src", "?").split("/")[0]
            stats["points_by_source_part"][k] = stats["points_by_source_part"].get(k, 0) + sp.points(sh)
    flat = svg.replace("</defs>", f'</defs><rect width="100%" height="100%" fill="{PAPER}"/>', 1)
    svg_to_png(flat, HERE / "new_character.png", W2 // 2, H2 // 2)
    half = svg_text(model, mouth="half").replace("</defs>", f'</defs><rect width="100%" height="100%" fill="{PAPER}"/>', 1)
    svg_to_png(half, WORK / "new_character_half.png", W2 // 2, H2 // 2)
    acting_sheet(model, HERE / "acting_sheet.png")
    diag = svg_text(build(diagnostic=True), mouth="half").replace("</defs>", f'</defs><rect width="100%" height="100%" fill="{PAPER}"/>', 1)
    svg_to_png(diag, WORK / "diagnostic_glasses_beard.png", W2 // 2, H2 // 2)
    stats["kb"] = round(len(svg) / 1024, 1)
    stats["groups"] = sorted(model["layers"])
    (WORK / "s5_report.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
