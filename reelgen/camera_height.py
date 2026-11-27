"""Camera height (decision 0041, the last piece of principle 3, staging, in docs/animation-principles.md).

The camera so far only went round a place (decision 0031). Now each shot also says how high it stands:
`camera_height` is `eye` (the default; every older plan and set is eye level), `low` (near the floor, looking up:
power, menace, a towering threat) or `high` (above the heads, looking down: small, helpless, overwhelmed).

- **The set.** A set angle is drawn from that height only when a storyboard uses it, after the plan (`ensure`, the way
  `prop_angles.ensure` draws a prop's other side): the same place, palette and props, its horizon moved (a low camera
  sees more ceiling or sky, a high one more floor). The drawing is asked to put its ground line and horizon where
  `set_spec` says and is kept only when it does, with the eye-level angle's colours (design.ensure_set_heights). A
  height that could not be drawn falls back to eye level for those shots.
- **The characters.** Every character gets a deterministic default that works for any drawing, rig or not: a
  perspective tilt about its feet (`tilt_css`, mirrored here by `tilt_point` so staging measures what the kit shows).
  From below the figure leans back into the picture: a little taller, longer legs, a smaller head, the sides
  converging upwards; from above it leans towards us: a bigger head, shorter legs. On top of that, a drawing "from
  below" or "from above" is drawn on demand from the character's own drawing of that view, only where a shot needs it
  (rule cast.height-views, design.ensure_height_views), and checked like a turnaround angle (`view_problems`). A
  rigged character's new drawing is rigged again when rig_convert can; otherwise it plays as a drawing, except in a
  group where it gestures or reaches (then its rigged eye-level drawing plays, tilted).
- **Props.** A held prop is inside its holder, so it tilts with it; a free prop tilts with the camera.
- **Staging** (reelgen/staging.py) takes the horizon from the height (`depth_lines`), so the depth scale of decision
  0039 is right on low and high angles; the cast stands bigger on a low angle and smaller on a high one, about its feet
  (`camera_low_grow`, `camera_high_shrink`); heads and close-ups are measured on the tilted (or drawn) figure.

Every number is a rulebook setting (rules storyboard.camera-height, cast.height-views, storyboard.walk-depth); the
defaults here equal the published ones (a test checks it).
"""
from __future__ import annotations

import json
import math
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

HEIGHTS = ("eye", "low", "high")
DRAWN = ("low", "high")                     # heights with their own drawings (eye level is the angle itself)
LABELS = {"eye": "Eye level", "low": "From below", "high": "From above"}
SHOTS = {"eye": "eye level", "low": "low angle", "high": "high angle"}

RULE = "storyboard.camera-height"           # the planner picks heights; sets drawn from them; staging and the tilt
VIEWS_RULE = "cast.height-views"            # characters drawn from below and above where a shot needs it
WALK_RULE = "storyboard.walk-depth"         # a walk into the distance shrinks

FRAME_H = 1920.0
STANDARD_H = 900.0                          # a character's canvas height (scale 1 = 900 px tall)

# rule storyboard.camera-height (the published settings override these; a test checks they are equal)
DEFAULTS: dict[str, float] = {
    "camera_low_horizon": 0.35,       # low camera: the horizon at this share of a standing figure's eye height
    "camera_high_horizon": 1.9,       # high camera: the horizon this many eye heights above the feet
    "camera_eye_px": 640.0,           # a standing figure's eye height above its feet, in set units (= frame px)
    "camera_low_ground_shift": 0.06,  # a low angle's ground line sits this share of the frame lower
    "camera_high_ground_shift": -0.04,  # a high angle's ground line (negative: higher up the frame)
    "camera_low_grow": 1.15,          # on a low angle the cast stands this much bigger, about its feet
    "camera_high_shrink": 0.85,       # on a high angle this much smaller
    "camera_tilt_low": 12.0,          # degrees a figure leans back into the picture, seen from below
    "camera_tilt_high": 14.0,         # degrees a figure leans towards us, seen from above
    "camera_tilt_depth": 2.4,         # the tilt's perspective distance, in standard figure heights (900 units)
    "camera_low_stretch": 1.2,        # the figure's height is stretched by this before the low tilt
    "camera_high_stretch": 0.85,      # ... and by this before the high tilt
    "camera_set_line_tol": 30.0,      # a height drawing's ground line and horizon within this of where they were asked
    "camera_set_colour_share": 0.7,   # at least this share of its colours the eye-level angle's own
}
# rule cast.height-views
VIEW_DEFAULTS: dict[str, float] = {
    "height_view_head_low": 0.97,     # a drawing from below: its head at most this size of the eye drawing's head
    "height_view_head_high": 1.03,    # a drawing from above: its head at least this size
    "height_view_head_change": 0.3,   # ... and never more than this change either way
    "height_view_height_tol": 0.2,    # the figure within this share of the eye drawing's height
    "height_view_ground_tol": 15.0,   # its feet within this many units of the eye drawing's ground line
    "height_view_width_min": 0.75,    # its width at least this share of the eye drawing's
    "height_view_width_max": 1.3,     # ... and at most this
    "height_view_colour_share": 0.7,  # at least this share of its colours the eye drawing's own
}
# rule storyboard.walk-depth
WALK_DEFAULTS: dict[str, float] = {
    "walk_depth_grow_max": 1.6,       # a walk towards the camera grows at most this much
    "walk_depth_tol": 0.01,           # a smaller change of size is not animated
}
ALL_DEFAULTS = {**DEFAULTS, **VIEW_DEFAULTS, **WALK_DEFAULTS}


def numbers(cfg: dict | None = None) -> dict[str, float]:
    """Every camera-height, height-view and walk-depth number: the config's (the rulebook's), else the defaults."""
    c = cfg or {}
    return {k: float(c.get(k, v)) for k, v in ALL_DEFAULTS.items()}


# ------------------------------------------------------------------------------------------------ shots
def height_of(shot: dict | None) -> str:
    """A shot's camera height; anything missing or unknown is eye level (every older plan)."""
    h = (shot or {}).get("camera_height")
    return h if h in HEIGHTS else "eye"


def normalize(shots: list[dict], on: bool, fallback: set | None = None) -> list[dict]:
    """In place (returns the shots). Rule off: no shot keeps a camera height (the plan stays as it was before decision
    0041). Rule on: an unknown height is eye level, and a shot whose set could not be drawn from its height
    ((setting, angle, height) in `fallback`) goes back to eye level, keeping what was asked as `camera_height_wanted`."""
    for s in shots:
        if not on:
            s.pop("camera_height", None)
            s.pop("camera_height_wanted", None)
            continue
        h = height_of(s)
        if fallback and (s.get("setting"), s.get("angle"), h) in fallback:
            s["camera_height_wanted"] = h
            h = "eye"
        s["camera_height"] = h
    return shots


# ------------------------------------------------------------------------------------------------ sets
def _vb_h(angle: dict | None) -> float:
    try:
        return float(((angle or {}).get("viewbox") or [1296, 2304])[1])
    except (TypeError, ValueError, IndexError):
        return 2304.0


def set_spec(angle: dict, height: str, n: dict | None = None) -> dict[str, float]:
    """Where a set angle drawn from `height` puts its ground line and its horizon, in the set's canvas units (the
    eye-level angle's own ground line moved by the height's shift; the horizon an eye height times the height's
    share above it). A high camera's horizon may lie above the canvas: then only floor shows."""
    n = n or numbers()
    gy = float((angle or {}).get("ground_y") or 1500.0)
    ground = gy + n[f"camera_{height}_ground_shift"] * FRAME_H
    return {"ground_y": round(ground, 1), "horizon_y": round(ground - n[f"camera_{height}_horizon"] * n["camera_eye_px"], 1)}


def set_entry(angle: dict | None, height: str) -> dict | None:
    """The angle's drawing from `height` ({svg, viewbox, ground_y, horizon_y, ...}), when one was drawn."""
    if height not in DRAWN:
        return None
    e = ((angle or {}).get("heights") or {}).get(height)
    return e if isinstance(e, dict) and e.get("svg") else None


def set_horizon_y(svg: str) -> float | None:
    """The horizon a set drawing declares (`data-horizon-y` on its #ground group), in canvas units."""
    try:
        root = ET.fromstring((svg or "").strip())
    except ET.ParseError:
        return None
    for el in root.iter():
        if el.get("id") == "ground":
            try:
                return float(el.get("data-horizon-y"))
            except (TypeError, ValueError):
                return None
    return None


def lines_of(angle: dict, height: str, n: dict | None = None) -> dict[str, float]:
    """{"ground_y", "horizon_y"} in canvas units of an angle seen from `height`: its drawing's, else where it will be
    drawn (`set_spec`)."""
    e = set_entry(angle, height)
    spec = set_spec(angle, height, n)
    if e:
        return {"ground_y": float(e.get("ground_y") if e.get("ground_y") is not None else spec["ground_y"]),
                "horizon_y": float(e.get("horizon_y") if e.get("horizon_y") is not None else spec["horizon_y"])}
    return spec


def depth_lines(settings: list[dict], cfg: dict | None = None) -> dict[tuple[str, str, str], dict]:
    """{(setting, angle, height): {"ground", "horizon"}} in frame px for every drawn set angle seen from low and high
    (staging's depth map, next to s5_plan.depth_map's eye-level entries keyed (setting, angle)). Always deep."""
    n = numbers(cfg)
    out = {}
    for st in settings or []:
        for name, a in (st.get("angles") or {}).items():
            # an angle the kit has planned but not drawn yet (s5_plan.add_provisional) is staged like a drawn one
            if not isinstance(a, dict) or not (a.get("svg") or a.get("provisional")):
                continue
            off = (_vb_h(a) - FRAME_H) / 2
            for h in DRAWN:
                ln = lines_of(a, h, n)
                out[(st["id"], name, h)] = {"ground": ln["ground_y"] - off, "horizon": ln["horizon_y"] - off}
    return out


def ground_line(angle: dict, height: str, n: dict | None = None) -> float:
    """Where the angle's ground line falls in the frame from `height`, as a share of the frame height (the planner's
    `ground_line_y`)."""
    gy = float((angle or {}).get("ground_y") or 1500.0) if height == "eye" else lines_of(angle, height, n)["ground_y"]
    return round((gy - (_vb_h(angle) - FRAME_H) / 2) / FRAME_H, 3)


def needed_sets(shots: list[dict], settings: list[dict], bdir: Path | None = None) -> dict[tuple[str, str], list[str]]:
    """{(setting, angle): [heights]}: the heights the shots use that their angle has no drawing for (with `bdir`, a
    drawing whose file is missing counts as missing). Angles that aren't drawn at eye level can't be redrawn."""
    by_id = {st["id"]: st for st in settings or []}
    need: dict[tuple[str, str], set[str]] = {}
    for s in shots:
        h = height_of(s)
        if h == "eye":
            continue
        a = ((by_id.get(s.get("setting")) or {}).get("angles") or {}).get(s.get("angle"))
        if not isinstance(a, dict) or not a.get("svg"):
            continue
        e = set_entry(a, h)
        if e and (bdir is None or (Path(bdir) / e["svg"]).is_file()):
            continue
        need.setdefault((s["setting"], s["angle"]), set()).add(h)
    return {k: sorted(v, key=HEIGHTS.index) for k, v in need.items()}


# ------------------------------------------------------------------------------------------------ characters
def char_entry(bc: dict | None, view: str | None, height: str) -> dict | None:
    """A character's drawing of `view` from `height` ({svg, viewbox, ground, rig, hose?}), when one was drawn."""
    if height not in DRAWN:
        return None
    e = (((bc or {}).get("heights") or {}).get(height) or {}).get(view or "front")
    return e if isinstance(e, dict) and e.get("svg") else None


def view_drawn(bc: dict | None, view: str) -> str | None:
    """The eye-level drawing a height drawing is made from: the front's own svg, or the turned view's."""
    if view == "front":
        return (bc or {}).get("svg")
    e = ((bc or {}).get("views") or {}).get(view)
    return e.get("svg") if isinstance(e, dict) else None


def shot_views(shot: dict, cid: str) -> list[str]:
    """Every drawing (view) a standing character shows in a shot: where it starts and every turn (prop_angles'
    holder_views, standing only: a seated, kneeling or lying pose keeps its pose drawing)."""
    c = next((x for x in shot.get("characters") or [] if x.get("id") == cid), None)
    if not c or (c.get("pose") or "standing") != "standing":
        return []
    out = [c.get("view") or "front"]
    out += [a.get("view") for a in c.get("actions") or [] if a.get("kind") == "turn" and a.get("view")]
    return list(dict.fromkeys(out))


def needed_views(shots: list[dict], characters: list[dict], bdir: Path | None = None) -> dict[str, list[tuple[str, str]]]:
    """{character: [(view, height)]}: the drawings from below / above the shots show that are not drawn yet. Only
    views the character has at eye level (the drawing is made from it)."""
    by_id = {c["id"]: c for c in characters or []}
    need: dict[str, list[tuple[str, str]]] = {}
    for s in shots:
        h = height_of(s)
        if h == "eye":
            continue
        for c in s.get("characters") or []:
            bc = by_id.get(c.get("id"))
            if not bc:
                continue
            for v in shot_views(s, c["id"]):
                src = view_drawn(bc, v)
                if not src or (bdir is not None and not (Path(bdir) / src).is_file()):
                    continue
                e = char_entry(bc, v, h)
                if e and (bdir is None or (Path(bdir) / e["svg"]).is_file()):
                    continue
                key = (v, h)
                if key not in need.setdefault(c["id"], []):
                    need[c["id"]].append(key)
    return {k: v for k, v in need.items() if v}


def head_size(box: list[float] | None) -> float | None:
    """A head box's size: the geometric mean of its width and height."""
    if not box or box[2] <= 0 or box[3] <= 0:
        return None
    return math.sqrt(float(box[2]) * float(box[3]))


def view_problems(height: str, eye_m: dict, m: dict, eye_svg: str, svg: str, n: dict | None = None) -> list[str]:
    """Why a drawing from `height` is not the same character as its eye-level drawing seen from there ([] = it is):
    about as tall, standing on the same ground, about as wide, the eye drawing's colours, and the head smaller from
    below or bigger from above, within limits."""
    from reelgen import views as vw
    n = n or numbers()
    probs: list[str] = []
    eb, b = eye_m.get("bbox"), m.get("bbox")
    if eb and b and float(eb[3]) > 0:
        r = float(b[3]) / float(eb[3])
        if abs(r - 1) > n["height_view_height_tol"]:
            probs.append(f"the figure is {b[3]:.0f} units tall but the eye-level drawing is {eb[3]:.0f}: keep about the "
                         f"same height (within {n['height_view_height_tol']:.0%})")
        w = float(b[2]) / float(eb[2]) if float(eb[2]) > 0 else 1.0
        if not n["height_view_width_min"] <= w <= n["height_view_width_max"]:
            probs.append(f"the figure is {b[2]:.0f} units wide, {w:.0%} of the eye-level drawing's {eb[2]:.0f}; keep it "
                         f"{n['height_view_width_min']:.0%}-{n['height_view_width_max']:.0%} of it")
        if abs((float(b[1]) + float(b[3])) - (float(eb[1]) + float(eb[3]))) > n["height_view_ground_tol"]:
            probs.append(f"the feet end at y={float(b[1]) + float(b[3]):.0f} but the eye-level drawing's at "
                         f"y={float(eb[1]) + float(eb[3]):.0f}: stand on the same ground line")
    eh, hh = head_size((eye_m.get("parts") or {}).get("head")), head_size((m.get("parts") or {}).get("head"))
    if eh and hh:
        r = hh / eh
        if abs(r - 1) > n["height_view_head_change"]:
            probs.append(f"the head is {r:.0%} of the eye-level drawing's: change its size by at most "
                         f"{n['height_view_head_change']:.0%}")
        elif height == "low" and r > n["height_view_head_low"]:
            probs.append(f"seen from below the head should look smaller than at eye level (it is {r:.0%} of it; at most "
                         f"{n['height_view_head_low']:.0%}): the head is further from the camera than the legs")
        elif height == "high" and r < n["height_view_head_high"]:
            probs.append(f"seen from above the head should look bigger than at eye level (it is {r:.0%} of it; at "
                         f"least {n['height_view_head_high']:.0%}): the head is nearest the camera")
    share = vw.colour_share(eye_svg, svg)
    if share < n["height_view_colour_share"]:
        probs.append(f"only {share:.0%} of the colours are the eye-level drawing's: reuse its exact palette")
    return probs


# ------------------------------------------------------------------------------------------------ the tilt
def tilt(height: str, n: dict | None = None) -> tuple[float, float] | None:
    """(rotateX degrees, vertical stretch) of a figure seen from `height`; None at eye level. A positive angle leans
    the top back into the picture (seen from below), a negative one towards us (seen from above)."""
    n = n or numbers()
    if height == "low":
        return float(n["camera_tilt_low"]), float(n["camera_low_stretch"])
    if height == "high":
        return -float(n["camera_tilt_high"]), float(n["camera_high_stretch"])
    return None


def tilt_depth(n: dict | None = None) -> float:
    """The tilt's perspective distance in drawing units (a standard figure's canvas, 900 units, times the setting)."""
    return float((n or numbers())["camera_tilt_depth"]) * STANDARD_H


def tilt_point(u: float, v: float, height: str, n: dict | None = None) -> tuple[float, float]:
    """Where a point (u, v) of a drawing, relative to its ground point (v < 0 above it), shows under the tilt: the
    CSS `tilt_css` transform about the ground point, worked out the way Chrome does (checked against it)."""
    t = tilt(height, n)
    if t is None:
        return u, v
    th, k = math.radians(t[0]), t[1]
    p = tilt_depth(n)
    kv = k * v
    y, z = kv * math.cos(th), kv * math.sin(th)
    w = 1.0 - z / p
    return u / w, y / w


def tilt_box(box: list[float], ground, height: str, n: dict | None = None) -> list[float]:
    """A viewBox box [x, y, w, h] of a drawing whose ground point is `ground`, as the tilt shows it (the box round
    its four tilted corners)."""
    if tilt(height, n) is None:
        return list(box)
    gx, gy = float(ground[0]), float(ground[1])
    pts = [tilt_point(x - gx, y - gy, height, n) for x in (box[0], box[0] + box[2]) for y in (box[1], box[1] + box[3])]
    xs, ys = [gx + p[0] for p in pts], [gy + p[1] for p in pts]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def tilt_geo(g: dict, height: str, n: dict | None = None) -> dict:
    """A staging geometry ({"ground", "head", "body", ...}) as the tilt shows it: the ground point stays."""
    if tilt(height, n) is None:
        return g
    return {**g, "head": tilt_box(g["head"], g["ground"], height, n), "body": tilt_box(g["body"], g["ground"], height, n),
            "tilted": height}


def tilt_css(height: str, n: dict | None = None, scale: float = 1.0) -> str | None:
    """The CSS transform of the tilt for an element drawn at `scale` px a unit, with its transform-origin at the
    ground point; None at eye level."""
    t = tilt(height, n)
    if t is None:
        return None
    return f"perspective({tilt_depth(n) * float(scale):.1f}px) rotateX({t[0]:g}deg) scaleY({t[1]:g})"


# ------------------------------------------------------------------------------------------------ the storyboard
def draw_sets(job, cfg: dict, shots: list[dict], say=print) -> dict:
    """Draw the set angles the shots see from low or high that aren't drawn yet, into the story's kit. Never raises.
    Returns {"drawn", "failed": {key: why}, "failed_sets": [(setting, angle, height)], "needed", "waiting"}: `waiting`
    lists heights of angles not drawn at eye level yet (a height is drawn from that drawing: ask again once it is
    there). Nothing is copied into the part (`refresh` does that)."""
    from reelgen import design, prop_angles
    out: dict = {"drawn": [], "failed": {}, "failed_sets": [], "needed": False, "waiting": []}
    src = prop_angles.kit_bible(job)
    bdir = src.parent

    def load() -> dict:
        return json.loads(src.read_text(encoding="utf-8"))

    bible = load()
    out["waiting"] = waiting_sets(shots, bible.get("settings") or [], bdir)
    need = needed_sets(shots, bible.get("settings") or [], bdir)
    if need:
        out["needed"] = True
        try:
            res = design.ensure_set_heights(src, cfg, need)
            out["drawn"] += sorted(res["done"])
            out["failed"].update(res["failed"])
        except Exception as e:  # noqa: BLE001 - a height that can't be drawn falls back to eye level
            out["failed"].update({f"{sid}/{a}/{h}": str(e) for (sid, a), hs in need.items() for h in hs})
        bible = load()
    missing = needed_sets(shots, bible.get("settings") or [], bdir)
    out["failed_sets"] = sorted((sid, a, h) for (sid, a), hs in missing.items() for h in hs)
    for k, v in out["failed"].items():
        say(f"· camera height {k}: {v}")
    return out


def draw_views(job, cfg: dict, shots: list[dict], skip_sets=(), say=print) -> dict:
    """Rule cast.height-views: draw the characters' drawings from below and above that the shots show, into the
    story's kit, leaving out shots on a (setting, angle, height) in `skip_sets`. Never raises. Returns {"drawn",
    "failed"}."""
    from reelgen import design, prop_angles
    out: dict = {"drawn": [], "failed": {}}
    src = prop_angles.kit_bible(job)
    gone = {tuple(k) for k in skip_sets or ()}
    live = [s for s in shots if (s.get("setting"), s.get("angle"), height_of(s)) not in gone]
    vneed = needed_views(live, json.loads(src.read_text(encoding="utf-8")).get("characters") or [], src.parent)
    if vneed:
        try:
            res = design.ensure_height_views(src, cfg, vneed)
            out["drawn"] += sorted(res["done"])
            out["failed"].update(res["failed"])
        except Exception as e:  # noqa: BLE001 - a character without its drawing is tilted instead
            out["failed"].update({f"{cid}/{v}@{h}": str(e) for cid, vs in vneed.items() for v, h in vs})
    for k, v in out["failed"].items():
        say(f"· camera height {k}: {v}")
    return out


def waiting_sets(shots: list[dict], settings: list[dict], bdir: Path | None = None) -> list[tuple[str, str, str]]:
    """(setting, angle, height) of the shots' low and high angles whose eye-level drawing isn't there yet."""
    by_id = {st["id"]: st for st in settings or []}
    out = set()
    for s in shots:
        h = height_of(s)
        if h == "eye":
            continue
        a = ((by_id.get(s.get("setting")) or {}).get("angles") or {}).get(s.get("angle"))
        drawn = isinstance(a, dict) and a.get("svg") and (bdir is None or (Path(bdir) / a["svg"]).is_file())
        if not drawn:
            out.add((s.get("setting"), s.get("angle"), h))
    return sorted(out)


def ensure(job, cfg: dict, shots: list[dict], views_on: bool = True, say=print) -> dict:
    """Draw the set angles the shots see from low or high that aren't drawn yet, then (rule cast.height-views) the
    characters' drawings from below and above the shots show, into the story's kit so every part shares them, and
    bring them into the part. Never fails. Returns {"drawn": [...], "failed": {key: why}, "failed_sets": [(setting,
    angle, height)]}: a height whose set could not be drawn sends its shots back to eye level (the caller re-stages
    them). The storyboard runs the two at once instead (s5_plan.plan_extras)."""
    from reelgen import prop_angles
    sets = draw_sets(job, cfg, shots, say=say)
    out: dict = {"drawn": list(sets["drawn"]), "failed": dict(sets["failed"]), "failed_sets": sets["failed_sets"]}
    if views_on:
        vs = draw_views(job, cfg, shots, skip_sets=sets["failed_sets"], say=say)
        out["drawn"] += vs["drawn"]
        out["failed"].update(vs["failed"])
    src = prop_angles.kit_bible(job)
    if src.resolve() != job.path("bible.json").resolve() and (sets["needed"] or out["drawn"]):
        refresh(job, src)
    return out


def _copy(src_dir: Path, dst_dir: Path, rel: str | None) -> None:
    if rel and (src_dir / rel).is_file():
        (dst_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_dir / rel, dst_dir / rel)


def refresh(job, src: Path) -> None:
    """Bring the kit's drawings from other heights (set angles' `heights`, characters' `heights`, and their files and
    rigs) into the part's own bible."""
    kit = json.loads(Path(src).read_text(encoding="utf-8"))
    jb = job.read_json("bible.json")
    sdir = Path(src).parent
    ksets = {st["id"]: st for st in kit.get("settings") or []}
    for st in jb.get("settings") or []:
        for name, a in (st.get("angles") or {}).items():
            ka = ((ksets.get(st["id"]) or {}).get("angles") or {}).get(name) or {}
            if isinstance(a, dict) and ka.get("heights") and ka.get("svg") == a.get("svg"):
                a["heights"] = ka["heights"]
                for e in ka["heights"].values():
                    _copy(sdir, job.dir, (e or {}).get("svg"))
    kchars = {c["id"]: c for c in kit.get("characters") or []}
    for c in jb.get("characters") or []:
        kc = kchars.get(c["id"]) or {}
        if kc.get("heights") and kc.get("svg") == c.get("svg"):
            c["heights"] = kc["heights"]
            for by_view in kc["heights"].values():
                for e in (by_view or {}).values():
                    _copy(sdir, job.dir, (e or {}).get("svg"))
                    _copy(sdir, job.dir, ((e or {}).get("hose") or {}).get("file"))
    job.write_json("bible.json", jb)
