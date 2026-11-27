"""Props in staging (rule storyboard.prop-subjects, reelgen/staging.py has the rest): a prop too big for a hand is not
hung from it. The planner sometimes gives a scooter or a cart `held_by` to show someone dragging it; the kit then draws
it inside the arm, tilted with it, over the holder's head. Such a prop stands on the ground beside its holder instead:
on the side of that hand (ahead of the holder when it walks or faces a side), facing the way the holder faces, carried
along the holder's walks by the kit (`follow`), and a jointed holder that stands still reaches its grip.

Big against the holder: the prop's drawn box (its library `rig.bbox` at its scale) covers more than
`prop_hand_max_area` of the holder's body box. Measured on 18 stories' held props (27 Nov 2026): a scooter 1.44, a
cloth bag 0.51, a diya 0.47, a broom 0.42, a steel cup 0.13, a phone 0.10."""
from __future__ import annotations

from reelgen import camera_angles
from reelgen import staging as st

ACTION_KEYS = ("dur", "x", "y", "view", "facing", "heading", "pose", "hand", "to", "speed", "mood")


def prop_geometry(bible: dict) -> dict:
    """{prop id: {"ground": (gx, gy), "box": [x, y, w, h]}} in each library prop's viewBox (its drawn box, else the
    whole viewBox)."""
    out = {}
    for pid, e in (bible.get("props") or {}).items() if isinstance(bible.get("props"), dict) else []:
        if not isinstance(e, dict):
            continue
        vb = e.get("viewbox") or [100, 100]
        gr = e.get("ground") or [vb[0] / 2, vb[1]]
        box = (e.get("rig") or {}).get("bbox") or [0, 0, vb[0], vb[1]]
        try:
            out[pid] = {"ground": (float(gr[0]), float(gr[1])), "box": [float(v) for v in box]}
        except (TypeError, ValueError, IndexError):
            continue
    return out


def size_against(p: dict, holder: dict, prop_geo: dict, geo) -> float | None:
    """The prop's drawn area over the holder's body box area, both at their scales; None without geometry."""
    g = prop_geo.get(p.get("id"))
    if not g:
        return None
    hb = geo(holder["id"], holder.get("pose") or "standing", holder.get("view") or "front")["body"]
    ps, cs = float(p.get("scale") or 1.0), float(holder.get("scale") or 1.0)
    pa = g["box"][2] * g["box"][3] * ps * ps
    ha = hb[2] * hb[3] * cs * cs
    return pa / ha if ha > 0 else None


def _walk_of(c: dict) -> dict | None:
    return next((a for a in c.get("actions") or [] if a.get("kind") == "walk_to" and a.get("x") is not None), None)


def _side(c: dict, hand: str, camera: str) -> int:
    """Where the prop stands on screen: -1 left, +1 right. Ahead of a walker; ahead of a holder seen from a side; else
    on the side of its hand (a holder facing us has its right hand on our left)."""
    w = _walk_of(c)
    if w is not None and abs(float(w["x"]) - float(c.get("x", 0.5))) > 0.01:
        return 1 if float(w["x"]) > float(c.get("x", 0.5)) else -1
    view, facing = (camera_angles.view_for(c["heading"], camera) if c.get("heading") in camera_angles.HEADINGS
                    else (c.get("view") or "front", c.get("facing")))
    facing = facing or c.get("facing") or "right"
    if view in ("side", "three_quarter"):
        return 1 if facing == "right" else -1
    right_hand_left = (view != "back") == (facing != "left")
    on_left = right_hand_left if hand == "r" else not right_hand_left
    return -1 if on_left else 1


def stand_big_props(shots: list[dict], geo, prop_geo: dict | None, cameras: dict | None, jointed: set | None,
                    o: dict, log: list | None = None) -> list[dict]:
    """Every held prop too big for its holder's hand stands beside the holder (see the module doc). In place; returns
    the shots. Each change is logged (kind `big_prop`) in words a creator reads."""
    prop_geo, cameras, jointed = prop_geo or {}, cameras or {}, jointed or set()
    limit = float(o.get("prop_hand_max_area", st.PROP_DEFAULTS["prop_hand_max_area"]))
    overlap = float(o.get("prop_beside_overlap", st.PROP_DEFAULTS["prop_beside_overlap"]))
    for s in shots:
        cast = {c["id"]: c for c in s.get("characters") or [] if c.get("id")}
        for p in s.get("props") or []:
            c = cast.get(p.get("held_by") or "")
            if c is None:
                continue
            ratio = size_against(p, c, prop_geo, geo)
            if ratio is None or ratio <= limit:
                continue
            hand = p.get("hand") if p.get("hand") in ("l", "r") else "r"
            cam = cameras.get((s.get("setting"), s.get("angle")), "front")
            side = _side(c, hand, cam)
            g = prop_geo[p["id"]]
            ps, cs = float(p.get("scale") or 1.0), float(c.get("scale") or 1.0)
            hg = geo(c["id"], c.get("pose") or "standing", c.get("view") or "front")
            body = st.frame_box(hg["body"], hg["ground"], {"x": float(c.get("x", 0.5)), "y": float(c.get("y", 0.7)),
                                                           "scale": cs, "facing": c.get("facing")})
            pw = g["box"][2] * ps
            off = (g["box"][0] + g["box"][2] / 2 - g["ground"][0]) * ps      # the drawing's middle from its ground point
            mid = (body[2] - overlap * pw + pw / 2) if side > 0 else (body[0] + overlap * pw - pw / 2)
            p["x"] = round(min(1.0, max(0.0, (mid - off) / st.W)), 4)
            p["y"] = float(c.get("y", p.get("y") or 0.7))
            p["held_by"], p["hand"] = None, None
            for k in ("view", "facing"):
                p.pop(k, None)                       # set again from the heading after staging (prop_angles.apply)
            if c.get("heading"):
                p["heading"] = c["heading"]
            walk = _walk_of(c)
            what = (f"{_name(p['id'])} is too big to hang from {_name(c['id'])}'s hand "
                    f"({ratio:.1f} of their body): it stands on the ground at their {'right' if side > 0 else 'left'}")
            if walk is not None:
                p["follow"] = c["id"]
                what += " and goes with them as they walk"
            elif c["id"] in jointed and float(s["end"]) - float(s["start"]) > 0.8:
                t = round(float(s["start"]) + 0.15, 3)
                inst = p.get("inst") or p["id"]
                reach = {"kind": "reach", "t": t, **{k: None for k in ACTION_KEYS}}
                reach.update(hand=hand, to=inst, dur=round(max(0.3, float(s["end"]) - t - 0.2), 3))
                c.setdefault("actions", []).append(reach)
                what += f", and {_name(c['id'])}'s hand rests on it"
            if log is not None:
                log.append({"kind": "big_prop", "shot": s.get("id"), "what": what})
    return shots


def _name(i: str) -> str:
    return i.replace("_", " ")
