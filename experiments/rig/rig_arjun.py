"""Rig Arjun for rubber-hose limbs (prototype; reads library/cast/arjun/arjun.svg, writes only into experiments/rig/).

    .venv/bin/python experiments/rig/rig_arjun.py

Outputs
  arjun_rig.json    joints, limb lengths, widths and colours measured from his drawing, plus his own torso, head,
                    hands, watch and shoes as markup pieces with attachment points
  arjun_rigged.svg  the rig in its rest pose, drawn by hose.js (every hand shape is inside, hidden)

What is kept as drawn: torso (cut once at the waist so the spine can bend), neck, head, face groups.
What becomes rig data: both arms and both legs (drawn by code from joint angles).
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = ROOT / "library/cast/arjun/arjun.svg"
SITTING = ROOT / "library/cast/arjun/arjun_sitting.svg"
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def q(name: str) -> str:
    return f"{{{NS}}}{name}"


def tag(el) -> str:
    return el.tag.split("}")[-1]


def ser(el) -> str:
    return re.sub(r'\s+xmlns="[^"]+"', "", ET.tostring(el, encoding="unicode")).strip()


def nums(s: str) -> list[float]:
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", s)]


def f(el, name: str) -> float:
    return float(el.get(name))


def r(v: float, n: int = 2) -> float:
    return round(float(v), n)


def phi(dx: float, dy: float) -> float:
    """Angle of a limb direction: 0 = straight down, + = clockwise on screen (SVG rotate)."""
    return math.degrees(math.atan2(-dx, dy))


def dist(a, b) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


# ---------------------------------------------------------------- arms
def read_arm(g, side: str) -> tuple[dict, dict]:
    kids = list(g)
    upper, cuff, fore = kids[0], kids[1], kids[2]
    assert tag(upper) == "line" and tag(cuff) == "ellipse" and tag(fore) == "line", "unexpected arm drawing"
    rest = kids[3:]
    watch = [k for k in rest if tag(k) == "rect"]
    hand = [k for k in rest if tag(k) != "rect"]
    shoulder = (f(upper, "x1"), f(upper, "y1"))
    elbow = (f(cuff, "cx"), f(cuff, "cy"))
    wrist = (f(fore, "x2"), f(fore, "y2"))
    palm = tuple(nums(g.get("data-hand")))
    sgn = 1 if side == "l" else -1                     # + = away from the body for this side
    p1 = phi(elbow[0] - shoulder[0], elbow[1] - shoulder[1])
    p2 = phi(wrist[0] - elbow[0], wrist[1] - elbow[1])
    l1, l2 = dist(shoulder, elbow), dist(elbow, wrist)
    arm = {
        "shoulder": [r(shoulder[0]), r(shoulder[1])],
        "upper": r(l1), "fore": r(l2), "palm": r(dist(wrist, palm)),
        "width": [f(upper, "stroke-width"), f(upper, "stroke-width") - 1, f(fore, "stroke-width") + 1, f(fore, "stroke-width") - 1],
        "colors": {"upper": upper.get("stroke"), "fore": fore.get("stroke"), "cuff": cuff.get("fill")},
        "cuff": {"rx": f(cuff, "rx"), "ry": f(cuff, "ry")},
        # where the drawn sleeve ends and the bare forearm starts, as a fraction along the limb (1 = elbow)
        "sleeve_u": r(dist(shoulder, (f(upper, "x2"), f(upper, "y2"))) / l1, 3),
        "fore_u": r(1 + dist(elbow, (f(fore, "x1"), f(fore, "y1"))) / l2, 3),
        "rest": {"shoulder": r(sgn * p1), "elbow": r(sgn * (p2 - p1)), "wrist": 0},
    }
    # his own hand and watch, verbatim, re-anchored: wrist at 0,0 and the forearm pointing down (+y)
    anchor = f'rotate({r(-p2, 3)}) translate({r(-wrist[0])} {r(-wrist[1])})'
    pieces = {
        "hand": f'<g transform="{anchor}">' + "".join(ser(k) for k in hand) + "</g>",
        "watch": (f'<g transform="{anchor}">' + "".join(ser(k) for k in watch) + "</g>") if watch else "",
        "skin": hand[0].get("fill"), "thumb": hand[1].get("fill"), "crease": hand[2].get("stroke"),
        "palm_rx": f(hand[0], "rx"), "palm_ry": f(hand[0], "ry"),
    }
    return arm, pieces


def hand_shapes(skin: str, thumb: str, crease: str, own: str, mirror: bool) -> dict:
    """Hand shapes in the hand's own frame: wrist at 0,0, fingers towards +y, thumb towards +x (viewer's-left arm).

    rest     his drawn hand, untouched
    fist     ADAPTED from his hand: his palm ellipse made rounder, his thumb ellipse laid across it, two knuckle creases
    point    ADAPTED: the fist plus one drawn finger
    open     DRAWN new in his colours: his palm ellipse, four finger strokes, his thumb ellipse turned outwards
    hold     DRAWN new: palm behind the thing, four finger strokes wrapped over it in front
    """
    cr = f'fill="none" stroke="{crease}" stroke-width="2" stroke-linecap="round"'
    fing = f'fill="none" stroke="{skin}" stroke-linecap="round"'
    fist = (f'<ellipse cx="0" cy="18" rx="18" ry="17.5" fill="{skin}"/>'
            f'<ellipse cx="3" cy="25" rx="12.5" ry="7" fill="{thumb}" transform="rotate(-14 3 25)"/>'
            f'<path d="M-11,11 q4.5,-4 9,-1 M0,9 q4.5,-3 9,0" {cr}/>')
    point = (f'<path d="M7,26 L8,55" {fing} stroke-width="10.5"/>'
             f'<ellipse cx="-1" cy="18" rx="17.5" ry="17" fill="{skin}"/>'
             f'<ellipse cx="-2" cy="26" rx="12" ry="7" fill="{thumb}" transform="rotate(-10 -2 26)"/>'
             f'<path d="M-12,11 q4.5,-4 9,-1" {cr}/>')
    opened = (f'<path d="M10,12 L25,6" fill="none" stroke="{thumb}" stroke-width="10.5" stroke-linecap="round"/>'
              f'<path d="M-10,21 L-14,34 M-3.5,23 L-5.5,40 M3.5,23 L5,42 M10,21 L14.5,37" {fing} stroke-width="9.6"/>'
              f'<ellipse cx="0" cy="14" rx="15.5" ry="14.5" fill="{skin}"/>'
              f'<path d="M-8,14 Q0,21 8,12" {cr}/>')
    hold_back = (f'<ellipse cx="0" cy="17" rx="15" ry="17" fill="{skin}"/>'
                 f'<ellipse cx="13" cy="17" rx="6" ry="11" fill="{thumb}"/>')
    hold_front = (f'<path d="M-14,8 L3,8 M-15,16 L5,16 M-15,24 L5,24 M-13,32 L2,32" {fing} stroke-width="7.4"/>'
                  f'<path d="M-13,12 L3,12 M-14,20 L4,20 M-13,28 L3,28" fill="none" stroke="{crease}" stroke-width="1.4" stroke-linecap="round"/>')
    shapes = {"fist": [fist, ""], "point": [point, ""], "open": [opened, ""], "hold": [hold_back, hold_front]}
    out = {"rest": {"back": own, "front": ""}}
    for name, (back, front) in shapes.items():
        if mirror:
            back = f'<g transform="scale(-1 1)">{back}</g>'
            front = f'<g transform="scale(-1 1)">{front}</g>' if front else ""
        out[name] = {"back": back, "front": front}
    return out


# ---------------------------------------------------------------- legs
def read_leg(g, side: str) -> tuple[dict, str]:
    kids = list(g)
    trouser, shoe = kids[0], kids[1:]
    p = nums(trouser.get("d"))
    assert len(p) == 8, "unexpected trouser shape"
    tl, tr, br, bl = (p[0], p[1]), (p[2], p[3]), (p[4], p[5]), (p[6], p[7])
    hip = tuple(nums(g.get("data-pivot")))
    shoe_top = min(nums(shoe[0].get("d"))[1::2])
    ankle = ((bl[0] + br[0]) / 2, shoe_top + 3)
    sgn = 1 if side == "l" else -1
    length = dist(hip, ankle)
    w_top, w_bot = abs(tr[0] - tl[0]), abs(br[0] - bl[0])
    leg = {
        "hip": [r(hip[0]), r(hip[1])], "thigh": r(length / 2), "shin": r(length / 2),
        "ankle": [r(ankle[0]), r(ankle[1])],
        "width": [w_top, r((w_top + w_bot) / 2), w_bot], "color": trouser.get("fill"),
        "rest": {"hip": r(sgn * phi(ankle[0] - hip[0], ankle[1] - hip[1])), "knee": 0, "ankle": 0},
    }
    foot = f'<g transform="translate({r(-ankle[0])} {r(-ankle[1])})">' + "".join(ser(k) for k in shoe) + "</g>"
    return leg, foot


def knee_tints() -> dict:
    """The lighter knee-cap colours he already has in his drawn sitting pose (used when a thigh points at the viewer)."""
    out = {}
    body = ET.parse(SITTING).getroot().find(f"{q('g')}[@id='body']")
    for side in "lr":
        g = body.find(f"{q('g')}[@id='leg-{side}']")
        out[side] = [k for k in g if tag(k) == "ellipse"][-1].get("fill")
    return out


# ---------------------------------------------------------------- torso
def split_torso(torso, shade, waist_y: float) -> dict:
    """Cut the one-piece torso at the waist: chest above (bends with the spine), pelvis below; a disc hides the joint."""
    p = nums(torso.get("d"))
    assert re.sub(r"[^A-Za-z]", "", torso.get("d")) == "MQLQLQLQZ" and len(p) == 24, "unexpected torso shape"
    pt = [(p[i], p[i + 1]) for i in range(0, 24, 2)]
    # sides: right edge pt[5] -> pt[6], left edge pt[11] -> pt[0]
    def x_at(a, b):
        return a[0] + (b[0] - a[0]) * (waist_y - a[1]) / (b[1] - a[1])
    xr, xl = x_at(pt[5], pt[6]), x_at(pt[0], pt[11])
    fill = torso.get("fill")
    P = lambda v: f"{r(v[0])},{r(v[1])}"  # noqa: E731
    chest = (f'M{P(pt[0])} Q{P(pt[1])} {P(pt[2])} L{P(pt[3])} Q{P(pt[4])} {P(pt[5])} '
             f'L{r(xr)},{waist_y} L{r(xl)},{waist_y} Z')
    pelvis = (f'M{r(xl)},{waist_y} L{r(xr)},{waist_y} L{P(pt[6])} Q{P(pt[7])} {P(pt[8])} L{P(pt[9])} '
              f'Q{P(pt[10])} {P(pt[11])} Z')
    s = nums(shade.get("d"))
    assert len(s) == 14, "unexpected torso shade"
    sp = [(s[i], s[i + 1]) for i in range(0, 14, 2)]
    sx = sp[0][0] + (sp[6][0] - sp[0][0]) * (waist_y - sp[0][1]) / (sp[6][1] - sp[0][1])
    sfill = shade.get("fill")
    chest_shade = f'M{P(sp[0])} Q{P(sp[1])} {P(sp[2])} L{r(xr)},{waist_y} L{r(sx)},{waist_y} Z'
    pelvis_shade = f'M{r(sx)},{waist_y} L{r(xr)},{waist_y} L{P(sp[3])} Q{P(sp[4])} {P(sp[5])} L{P(sp[6])} Z'
    cx = (xl + xr) / 2
    return {
        "waist": [r(cx), waist_y], "radius": r((xr - xl) / 2),
        "chest": f'<path d="{chest}" fill="{fill}"/><path d="{chest_shade}" fill="{sfill}"/>',
        "pelvis": f'<path d="{pelvis}" fill="{fill}"/><path d="{pelvis_shade}" fill="{sfill}"/>',
        "disc": f'<circle cx="{r(cx)}" cy="{waist_y}" r="{r((xr - xl) / 2)}" fill="{fill}"/>',
    }


def build() -> dict:
    svg = ET.parse(SRC).getroot()
    body = svg.find(f"{q('g')}[@id='body']")
    kids = list(body)
    ids = [k.get("id") for k in kids]
    i_ll, i_lr, i_al, i_ar, i_head = (ids.index(n) for n in ("leg-l", "leg-r", "arm-l", "arm-r", "head"))
    shadow = kids[0]
    crotch = kids[i_lr + 1]
    neck = kids[i_lr + 2]
    torso, shade, hem = kids[i_lr + 3], kids[i_lr + 4], kids[i_lr + 5]
    details = kids[i_lr + 6:i_al]
    assert tag(shadow) == "ellipse" and tag(neck) == "rect" and tag(hem) == "rect"

    arm_l, pc_l = read_arm(kids[i_al], "l")
    arm_r, pc_r = read_arm(kids[i_ar], "r")
    leg_l, foot_l = read_leg(kids[i_ll], "l")
    leg_r, foot_r = read_leg(kids[i_lr], "r")
    tints = knee_tints()
    leg_l["knee_tint"], leg_r["knee_tint"] = tints["l"], tints["r"]

    waist_y = 548.0                                   # below the badge, above the hem
    cut = split_torso(torso, shade, waist_y)
    pelvis_c = [r((leg_l["hip"][0] + leg_r["hip"][0]) / 2), r((leg_l["hip"][1] + leg_r["hip"][1]) / 2)]
    # the seat of the trousers behind the leg tops (his crotch line colour), so no gap opens when a leg swings out
    x0, x1 = leg_l["hip"][0] - leg_l["width"][0] / 2 + 2, leg_r["hip"][0] + leg_r["width"][0] / 2 - 2
    seat = (f'<path d="M{r(x0)},{pelvis_c[1] - 12} L{r(x1)},{pelvis_c[1] - 12} L{r(x1)},{pelvis_c[1] + 8} '
            f'Q{r(x1 - 8)},{pelvis_c[1] + 34} {pelvis_c[0]},{pelvis_c[1] + 62} '
            f'Q{r(x0 + 8)},{pelvis_c[1] + 34} {r(x0)},{pelvis_c[1] + 8} Z" fill="{crotch.get("fill")}"/>')

    head = kids[i_head]
    hk = list(head)
    i_brows = [k.get("id") for k in hk].index("brows")
    face = ET.Element(q("g"), {"id": "face"})          # wrapper only: nose, brows, eyes, mouths, glasses stay as drawn
    for k in hk[i_brows - 1:]:
        head.remove(k)
        face.append(k)
    head.append(face)
    neck_pivot = nums(head.get("data-pivot"))
    ears = [k for k in hk if tag(k) == "ellipse"]
    skull = next(k for k in hk if tag(k) == "rect")
    hair_top = min(f(k, "cy") - f(k, "r") for k in hk if tag(k) == "circle")
    eyes = [face.find(f".//{q('g')}[@id='eye-{s}']/{q('ellipse')}") for s in "lr"]
    cx = f(skull, "x") + f(skull, "width") / 2
    anchors = {
        "head": [r(cx), r(f(skull, "y") + f(skull, "height") / 2)], "head_top": [r(cx), r(hair_top)],
        "chin": [r(cx), r(f(skull, "y") + f(skull, "height"))],
        "ear_l": [f(ears[0], "cx"), f(ears[0], "cy")], "ear_r": [f(ears[2], "cx"), f(ears[2], "cy")],
        "eyes": [r((f(eyes[0], "cx") + f(eyes[1], "cx")) / 2), r((f(eyes[0], "cy") + f(eyes[1], "cy")) / 2)],
        "eye_l": [f(eyes[0], "cx"), f(eyes[0], "cy")], "eye_r": [f(eyes[1], "cx"), f(eyes[1], "cy")],
    }

    rig = {
        "id": "arjun", "view": "front", "source": str(SRC.relative_to(ROOT)),
        "viewbox": [600, 900], "ground": nums(body.get("data-pivot")),
        "pelvis": pelvis_c, "waist": cut["waist"], "neck": [r(neck_pivot[0]), r(neck_pivot[1])], "head": anchors,
        "softness": {"arm": 0.5, "leg": 0.34},      # share of each bone the bend may round off (arms noodle more than legs)
        "arms": {"l": arm_l, "r": arm_r},
        "legs": {"l": leg_l, "r": leg_r},
        "watch": "r" if pc_r["watch"] else ("l" if pc_l["watch"] else None),
        "shadow": {"cx": f(shadow, "cx"), "cy": f(shadow, "cy"), "rx": f(shadow, "rx"), "ry": f(shadow, "ry"),
                   "fill": shadow.get("fill")},
        "parts": {
            "seat": seat,
            "pelvis": cut["disc"] + cut["pelvis"] + ser(hem),
            "chest": ser(neck) + cut["chest"] + "".join(ser(k) for k in details),
            "head": ser(head),
            "hands": {
                "l": hand_shapes(pc_l["skin"], pc_l["thumb"], pc_l["crease"], pc_l["hand"], mirror=False),
                "r": hand_shapes(pc_r["skin"], pc_r["thumb"], pc_r["crease"], pc_r["hand"], mirror=True),
            },
            "feet": {"l": foot_l, "r": foot_r},
            "watch": pc_r["watch"] or pc_l["watch"],
        },
        "hand_notes": {"rest": "his drawn hand, untouched", "fist": "adapted from his hand",
                       "point": "adapted from his hand plus one drawn finger", "open": "drawn new in his colours",
                       "hold": "drawn new in his colours"},
    }
    return rig


def props() -> dict:
    """Things for the prototype's poses. The armchair is copied from his drawn sitting pose (lowered to the rig's seat
    height); phone, box and laptop are plain shapes in his palette. Held things are in the hand's frame (wrist at 0,0,
    fingers towards +y); the others are in his drawing space."""
    body = ET.parse(SITTING).getroot().find(f"{q('g')}[@id='body']")
    kids = list(body)
    end = next(i for i, k in enumerate(kids) if tag(k) == "rect" and k.get("fill") == "#a56a48")   # his neck
    drop = 36.0
    chair = ""
    for k in kids[1:end]:
        if tag(k) == "polygon":                       # chair legs: keep the feet on the floor, lower the tops
            pts = nums(k.get("points"))
            pts = [v + drop if i % 2 and v < 800 else v for i, v in enumerate(pts)]
            k.set("points", " ".join(f"{r(pts[i])},{r(pts[i + 1])}" for i in range(0, len(pts), 2)))
            chair += ser(k)
        else:
            chair += f'<g transform="translate(0 {drop})">{ser(k)}</g>'
    return {
        "chair": {"kind": "scene", "markup": chair, "note": "copied from arjun_sitting.svg, lowered"},
        "phone": {"kind": "held", "markup": '<rect x="-17" y="-18" width="32" height="68" rx="8" fill="#2fbfa9"/>'
                  '<rect x="-13" y="-14" width="13" height="13" rx="4" fill="#1a1410"/>'},
        "box": {"kind": "held", "markup": '<rect x="-36" y="14" width="68" height="60" rx="7" fill="#f2b632"/>'
                '<rect x="-36" y="58" width="68" height="16" rx="7" fill="#d99a1c"/>'
                '<rect x="-9" y="14" width="14" height="60" fill="#fbf8f2"/>'},
        "laptop": {"kind": "scene", "markup": '<rect x="222" y="716" width="156" height="12" rx="6" fill="#aebdc5"/>'
                   '<rect x="232" y="632" width="136" height="90" rx="9" fill="#cdd9de"/>'
                   '<rect x="236" y="636" width="128" height="82" rx="6" fill="#dbe5e9"/>'
                   '<circle cx="300" cy="677" r="8" fill="#f2b632"/>'},
    }


def main() -> None:
    rig = build()
    (HERE / "props.json").write_text(json.dumps(props(), indent=1), encoding="utf-8")
    (HERE / "arjun_rig.json").write_text(json.dumps(rig, indent=1), encoding="utf-8")
    a, l = rig["arms"]["l"], rig["legs"]["l"]
    print(f"arjun_rig.json: arm {a['upper']} + {a['fore']} (+ palm {a['palm']}), widths {a['width']}, "
          f"leg {l['thigh']} + {l['shin']}, widths {l['width']}, rest {a['rest']} / {l['rest']}")
    tools = HERE / "tools.js"
    if tools.exists():
        svg = subprocess.run(["node", str(tools), "rest"], capture_output=True, text=True, check=True, cwd=str(ROOT)).stdout
        (HERE / "arjun_rigged.svg").write_text(svg, encoding="utf-8")
        print(f"arjun_rigged.svg: {len(svg)} bytes")


if __name__ == "__main__":
    main()
