"""The plan check (rule storyboard.plan-check): what a staged storyboard really shows, judged before animation is paid
for, with no render.

For every shot it samples the start, middle and end of the camera move and the start, middle and end of every walk,
places each figure and free prop the way staging and the composer do (staging's simulation, boxes and camera; the
composer's draw order), and reports what a viewer would see:

- `subject_covered`   the shot's subject (a character's face, or a prop's drawing) is hidden behind something drawn
                      in front of it (must);
- `subject_out`       the subject is partly or wholly outside the frame (must);
- `face_captions`     the subject's face sits in the caption band (must);
- `face_top`          the subject's face sits in the platform's top band (must);
- `never_in_frame`    a character the plan puts in the shot is never inside the frame (must);
- `prop_hidden`       a free prop (not the subject) is mostly behind a body (should: advice);
- `subject_small`     a close-up's or medium's subject face is smaller than a floor size (should: advice).

A finding holds only when it is true for at least half of the shot's samples (`check_hold_share`), so a passing walk
or the far end of a push does not raise it. Staging is the fixer; this is the judge: it only reports, except that
with `check_reask` on (off by default) a must finding left after staging is sent back through the planner's one
targeted retry, which the opening's pace shares (s5_plan.opening_reask). Every number is a setting of the rule.
"""
from __future__ import annotations

import copy

from reelgen import scriptgen, staging

RULE = "storyboard.plan-check"
W, H = staging.W, staging.H
# the caption band, as s5_plan.CAPTION_BAND (1040-1220 px), in shares of the frame height
DEFAULTS: dict = {
    "check_face_covered": 0.5,       # a subject's face counts as covered with this share of it hidden
    "check_prop_covered": 0.5,       # a subject prop counts as covered with this share of its drawing hidden
    "check_in_frame": 0.6,           # a subject counts as out of the frame with less than this share of it inside
    "check_face_top": 0.07,          # the platform's top band: no face above this line (share of H)
    "check_caption_top": 0.542,      # the caption band's top (share of H)
    "check_caption_bottom": 0.635,   # ... and its bottom
    "check_face_band_share": 0.5,    # a face counts as in a band with this share of it inside the band
    "check_free_prop_covered": 0.6,  # advice: a free prop with this share of its drawing behind a body
    "check_close_face_min": 0.08,    # advice: a close-up's subject face under this share of H is small
    "check_medium_face_min": 0.035,  # advice: a medium's subject face under this share of H is small
    "check_hold_share": 0.5,         # a fault holds when it is true at this share of the shot's samples
    "check_reask": 0,                # 1: a must finding left after staging asks the planner again (once, shared)
}
KINDS = ("subject_covered", "subject_out", "face_captions", "face_top", "never_in_frame", "prop_hidden",
         "subject_small")
MUST = {"subject_covered", "subject_out", "face_captions", "face_top", "never_in_frame"}
TITLES = {
    "subject_covered": "The subject is hidden",
    "subject_out": "The subject is out of the frame",
    "face_captions": "A face under the captions",
    "face_top": "A face in the top band",
    "never_in_frame": "Someone is never in the frame",
    "prop_hidden": "A prop behind a body",
    "subject_small": "The subject is small",
}
GRID = 12          # samples across and down a box when measuring how much of it is covered
PROP_IN_FRAME = 0.3  # a free prop with less of its drawing inside the frame is not judged as hidden behind a body
PROP_SHRINK = 0.1  # a prop's drawn box loses this share of its width and height on each side (its corners are empty)


# ---------------------------------------------------------------------------------------------------- settings
def options(cfg: dict | None, strengths: dict | None = None, bible: dict | None = None) -> dict:
    """The check's settings for a plan: {"on", the numbers, "props": the bible's prop drawings}. `on` while the rule
    is published for the config's kind of reel (strengths as s5_plan's ctx has them)."""
    c = cfg or {}
    if strengths is None:
        strengths = scriptgen.strengths_of(c) if c else {}
    o = {k: float(c.get(k, v)) for k, v in DEFAULTS.items()}
    o["on"] = bool(strengths) and scriptgen.rule_on(strengths, RULE)
    o["props"] = copy.deepcopy((bible or {}).get("props") or {}) if isinstance((bible or {}).get("props"), dict) else {}
    return o


def enabled(ctx: dict | None) -> bool:
    return bool(((ctx or {}).get("plan_check") or {}).get("on"))


# ---------------------------------------------------------------------------------------------------- boxes
def _area(b: list[float]) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inside_share(b: list[float], lo_x: float, lo_y: float, hi_x: float, hi_y: float) -> float:
    a = _area(b)
    if a <= 0:
        return 0.0
    return _area([max(b[0], lo_x), max(b[1], lo_y), min(b[2], hi_x), min(b[3], hi_y)]) / a


def covered_share(target: list[float], occluders: list[list[float]]) -> float:
    """The share of the target box under any of the occluder boxes (a grid of samples: boxes overlap)."""
    if not occluders or _area(target) <= 0:
        return 0.0
    hit = 0
    for i in range(GRID):
        x = target[0] + (i + 0.5) * (target[2] - target[0]) / GRID
        for j in range(GRID):
            y = target[1] + (j + 0.5) * (target[3] - target[1]) / GRID
            if any(o[0] <= x <= o[2] and o[1] <= y <= o[3] for o in occluders):
                hit += 1
    return hit / (GRID * GRID)


def prop_drawing(entry: dict | None, view: str | None = None) -> dict | None:
    """{"vb", "ground", "box"} of a library prop's drawing in its viewBox (box = the measured visible box [x, y, w, h],
    else the whole viewBox), the side `view` when the prop has it (decision 0034)."""
    if not isinstance(entry, dict):
        return None
    e = entry
    if view and isinstance((entry.get("views") or {}).get(view), dict):
        e = {**entry, **entry["views"][view]}
    try:
        vb = [float(v) for v in (e.get("viewbox") or [100, 100])]
        gr = e.get("ground") or [vb[0] / 2, vb[1]]
        gr = [float(gr[0]), float(gr[1])]
    except (TypeError, ValueError, IndexError):
        return None
    bb = (e.get("rig") or {}).get("bbox")
    box = [float(v) for v in bb] if isinstance(bb, (list, tuple)) and len(bb) == 4 else [0.0, 0.0, vb[0], vb[1]]
    return {"vb": vb, "ground": gr, "box": box}


def prop_box(d: dict, p: dict) -> list[float]:
    """A free prop's drawn box in frame px before the camera, as the composer places it (its ground point at x, y)."""
    ps = float(p.get("scale", 1.0) or 1.0)
    left, top = float(p.get("x", 0.5)) * W - d["ground"][0] * ps, float(p.get("y", 0.8)) * H - d["ground"][1] * ps
    b = d["box"]
    return [left + b[0] * ps, top + b[1] * ps, left + (b[0] + b[2]) * ps, top + (b[1] + b[3]) * ps]


def _shrink(b: list[float], k: float) -> list[float]:
    dx, dy = (b[2] - b[0]) * k, (b[3] - b[1]) * k
    return [b[0] + dx, b[1] + dy, b[2] - dx, b[3] - dy]


BODY_CORE = 0.7      # an upright figure surely covers the middle this share of its body box's width, from its face down
LYING_SHRINK = 0.15  # a lying figure covers its body box less this share on each side
HIP, LEGS_CORE = 0.6, 0.55   # below this share of its height an upright figure is only its legs: this share of the width


def _figure(a: dict) -> list[list[float]]:
    """The boxes a figure surely covers what is behind it with (boxes are coarse, so the check takes the least a
    drawing covers: arms, ears, hair and the furniture a pose is drawn with are left out): an upright figure's face
    and the middle of its body box under it; a lying figure's body box, shrunk."""
    head, face, body = a["head"], a["face"], a["body"]
    if a.get("pose") == "lying":
        return [_shrink(body, LYING_SHRINK)]
    cx, half, legs = (body[0] + body[2]) / 2, (body[2] - body[0]) * BODY_CORE / 2, (body[2] - body[0]) * LEGS_CORE / 2
    hip = body[1] + HIP * (body[3] - body[1])
    top = max(head[1], face[1] - (face[3] - face[1]))
    return [[min(face[0], cx - half), top, max(face[2], cx + half), hip], [cx - legs, hip, cx + legs, body[3]]]


# ---------------------------------------------------------------------------------------------------- the frame
def _free(p: dict) -> bool:
    return p.get("held_by") in (None, "", "none")


def subject_of(shot: dict) -> tuple[str, str] | None:
    """("character" | "prop", id) of a shot's subject: `shot.subject` names a character on screen or a free prop of
    the shot (by its instance or library id); None when there is none or it can't be found."""
    sub = shot.get("subject")
    if not sub:
        return None
    if any(c.get("id") == sub for c in shot.get("characters") or []):
        return ("character", sub)
    if any(_free(p) and sub in (p.get("inst"), p.get("id")) for p in shot.get("props") or []):
        return ("prop", sub)
    return None


def _state_at(states: list[dict], si: int, t: float) -> dict | None:
    """An actor's simulated state at time t of shot si (staging.simulate's key states; a walk in progress lies
    between the state before it and where it arrives, linearly)."""
    prev = None
    for st in states:
        if st["shot"] > si:
            break
        if st["src"][0] == "walk" and st["shot"] == si:
            t0, t1 = float(st["src"][1].get("t", st["t"])), float(st["t"])
            if t < t0 - 1e-6:
                break
            if t < t1 and prev is not None:
                p = (t - t0) / max(t1 - t0, 1e-6)
                return dict(st, x=prev["x"] + (st["x"] - prev["x"]) * p, y=prev["y"] + (st["y"] - prev["y"]) * p,
                            scale=prev["scale"] + (st["scale"] - prev["scale"]) * p,
                            view=prev["view"], pose=prev["pose"], facing=prev["facing"])
            prev = st
            continue
        if st["shot"] < si or st["t"] <= t + 1e-6:
            prev = st
        else:
            break
    return prev


def _times(shot: dict) -> list[float]:
    a, b = float(shot["start"]), float(shot["end"])
    d = max(b - a, 1e-3)
    ts = [a + 0.05 * d, (a + b) / 2, b - 0.05 * d]
    for c in shot.get("characters") or []:
        for act in c.get("actions") or []:
            if (act.get("kind") or act.get("do")) == "walk_to" and isinstance(act.get("t"), (int, float)):
                t0, t1 = float(act["t"]), float(act["t"]) + float(act.get("dur") or 0)
                ts += [t for t in (t0, (t0 + t1) / 2, t1) if a < t < b]
    return sorted(set(round(t, 3) for t in ts))


def _order(group: list[dict]) -> dict[str, tuple]:
    """Each actor's draw key in a group as the composer sorts it: (its first entry's y, 1, its place in the cast)."""
    out = {}
    for ci, cid in enumerate(staging._cast(group)):
        first = next(c for s in group for c in s.get("characters") or [] if c.get("id") == cid)
        out[cid] = (float(first.get("y", 0) or 0), 1, ci)
    return out


def _spots(group: list[dict]) -> list[tuple]:
    """(y, x, pose) of the group's actors where they start: what the composer's prop_depth is given."""
    out = []
    for cid in staging._cast(group):
        first = next(c for s in group for c in s.get("characters") or [] if c.get("id") == cid)
        out.append((float(first.get("y", 0.8) or 0.8), float(first.get("x", 0.5) or 0.5), first.get("pose") or "standing"))
    return out


def _prop_key(p: dict, entry: dict | None, spots: list[tuple], pi: int) -> tuple:
    """A free prop's draw key, from the composer's own rule (a prop on someone's ground line is drawn in front of them
    unless they sit, kneel or lie on it), so the check sees what the page draws."""
    from reelgen import composer
    hp = {"y": float(p.get("y", 0.8) or 0.8), "x": float(p.get("x", 0.5) or 0.5), "scale": p.get("scale"),
          "held_by": p.get("held_by"), "entry": entry or {}}
    return (*composer.prop_depth(hp, spots), pi)


def frames(shots: list[dict], geo, ctx: dict) -> list[dict]:
    """What the frame shows for each shot at each sample: [{"shot", "framing", "subject", "samples": [{"t",
    "actors": {cid: {"head", "face", "body", "key"}}, "props": {inst: {"box", "key", "id"}}}]}], boxes on screen in
    frame px (after the camera)."""
    o = (ctx or {}).get("plan_check") or {}
    lib = o.get("props") or {}
    sopts = (ctx or {}).get("staging_opts") or {}
    out = []
    for group in staging.groups_of(shots):
        g_geo = staging._height_geo(geo, staging._group_height(group, sopts), sopts)
        sims = {cid: staging.simulate(group, cid) for cid in staging._cast(group)}
        order, spots = _order(group), _spots(group)
        for si, shot in enumerate(group):
            here = [c.get("id") for c in shot.get("characters") or []]
            props = []
            for pi, p in enumerate(shot.get("props") or []):
                d = prop_drawing(lib.get(p.get("id")), p.get("view")) if _free(p) else None
                if d is not None:
                    props.append((p.get("inst") or p.get("id"), p, d, _prop_key(p, lib.get(p.get("id")), spots, pi)))
            samples = []
            for t in _times(shot):
                cs = staging.cam_at(shot, t)
                actors = {}
                for cid in here:
                    st = _state_at(sims.get(cid) or [], si, t)
                    if st is None:
                        continue
                    gg = g_geo(cid, st["pose"], st["view"])
                    head = staging.frame_box(gg["head"], gg["ground"], st)
                    body = staging.frame_box(gg["body"], gg["ground"], st)
                    face = staging.frame_box(staging._face_vb(gg), gg["ground"], st)
                    actors[cid] = {"head": staging.on_screen(head, cs), "body": staging.on_screen(body, cs),
                                   "face": staging.on_screen(face, cs), "key": order.get(cid, (0, 1, 0)),
                                   "pose": st["pose"]}
                pboxes = {}
                for inst, p, d, key in props:
                    et = p.get("enter_t", p.get("t"))
                    if isinstance(et, (int, float)) and t < float(et) - 1e-6:
                        continue
                    pboxes[inst] = {"box": staging.on_screen(prop_box(d, p), cs), "key": key, "id": p.get("id")}
                samples.append({"t": t, "actors": actors, "props": pboxes})
            out.append({"shot": shot, "samples": samples})
    return out


# ---------------------------------------------------------------------------------------------------- findings
def _pct(v: float) -> str:
    return f"{round(100 * v)}%"


def _names(ids: list[str]) -> str:
    ids = list(dict.fromkeys(ids))
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + " and " + ids[-1]


def _held(values: list, o: dict) -> bool:
    """Whether a per-sample fault holds for the shot: true at at least check_hold_share of its samples."""
    return bool(values) and sum(1 for v in values if v) >= o["check_hold_share"] * len(values) - 1e-9


def _in_front(key: tuple, s: dict, me: str) -> list[tuple[str, list[list[float]]]]:
    """Everything drawn after `key` in a sample: (name, its covering boxes)."""
    out = []
    for cid, a in s["actors"].items():
        if cid != me and a["key"] > key:
            out.append((cid, _figure(a)))
    for inst, p in s["props"].items():
        if inst != me and p["key"] > key:
            out.append((p["id"], [_shrink(p["box"], PROP_SHRINK)]))
    return out


def _cover(target: list[float], front: list) -> tuple[float, list[str]]:
    boxes = [b for _, bs in front for b in bs]
    v = covered_share(target, boxes)
    who = [n for n, bs in front if covered_share(target, bs) > 0.1]
    return v, who


def shot_findings(f: dict, o: dict) -> list[dict]:
    shot, samples = f["shot"], f["samples"]
    sid = shot.get("id")
    out: list[dict] = []
    if not samples:
        return out

    def add(kind, who, value, text, at):
        out.append({"shot": sid, "kind": kind, "who": who, "value": round(float(value), 3),
                    "severity": "must" if kind in MUST else "should", "t": at, "text": f"{sid}: {text}"})

    # someone the plan puts in the shot who is never inside the frame; in a framed close-up or medium (staging's
    # closer framing, `framed`) a listener is left out on purpose, so only the subject counts there
    framed = shot.get("framed") is not None
    for cid in [c.get("id") for c in shot.get("characters") or []]:
        if framed and cid != shot.get("subject"):
            continue
        seen = [s["actors"][cid] for s in samples if cid in s["actors"]]
        if seen and all(_inside_share(a["body"], 0, 0, W, H) <= 0.0 and _inside_share(a["head"], 0, 0, W, H) <= 0.0
                        for a in seen):
            add("never_in_frame", cid, 0.0, f"{cid} is in the shot but never inside the frame", samples[0]["t"])

    sub = subject_of(shot)
    if sub is not None:
        kind, sname = sub
        cov, outs, caps, tops, small, whos = [], [], [], [], [], []
        for s in samples:
            if kind == "character":
                a = s["actors"].get(sname)
                if a is None:
                    continue
                target, key = a["face"], a["key"]
            else:
                p = s["props"].get(sname) or next((q for q in s["props"].values() if q["id"] == sname), None)
                if p is None:
                    continue
                target, key = p["box"], p["key"]
            v, who = _cover(target, _in_front(key, s, sname))
            cov.append((v, s["t"]))
            whos += who if v >= (o["check_face_covered"] if kind == "character" else o["check_prop_covered"]) else []
            outs.append((_inside_share(target, 0, 0, W, H), s["t"]))
            if kind == "character":
                caps.append((_inside_share(target, -1e9, o["check_caption_top"] * H, 1e9, o["check_caption_bottom"] * H),
                             s["t"]))
                tops.append((_inside_share(target, -1e9, -1e9, 1e9, o["check_face_top"] * H), s["t"]))
                small.append(((target[3] - target[1]) / H, s["t"]))
        lim = o["check_face_covered"] if kind == "character" else o["check_prop_covered"]
        what = f"{sname}'s face" if kind == "character" else f"the {sname}"
        if _held([v >= lim for v, _ in cov], o):
            v, at = max(cov)
            add("subject_covered", sname, v, f"the shot is about {sname}, but {_pct(v)} of {what} is hidden behind "
                f"{_names(whos) or 'what is in front'} (drawn in front of it)", at)
        if _held([v < o["check_in_frame"] for v, _ in outs], o):
            v, at = min(outs)
            add("subject_out", sname, 1 - v, f"the shot is about {sname}, but only {_pct(v)} of {what} is inside "
                "the frame", at)
        if _held([v >= o["check_face_band_share"] for v, _ in caps], o):
            v, at = max(caps)
            add("face_captions", sname, v, f"{_pct(v)} of {sname}'s face sits in the caption band", at)
        if _held([v >= o["check_face_band_share"] for v, _ in tops], o):
            v, at = max(tops)
            add("face_top", sname, v, f"{_pct(v)} of {sname}'s face sits in the platform's top band", at)
        floor = {"close_up": o["check_close_face_min"], "medium": o["check_medium_face_min"]}.get(shot.get("framing"))
        if kind == "character" and floor and _held([v < floor for v, _ in small], o):
            v, at = min(small)
            add("subject_small", sname, v, f"{sname}'s face is {_pct(v)} of the frame's height in a "
                f"{shot.get('framing', '').replace('_', '-')} (at least {_pct(floor)} reads at phone size)", at)

    # a free prop that is not the subject, mostly behind a body
    names = {inst for s in samples for inst in s["props"]}
    for inst in sorted(names):
        if sub is not None and sub[1] in (inst, next((s["props"][inst]["id"] for s in samples if inst in s["props"]),
                                                     None)):
            continue
        vals, whos = [], []
        for s in samples:
            p = s["props"].get(inst)
            if p is None:
                continue
            box = p["box"]
            if _inside_share(box, 0, 0, W, H) < PROP_IN_FRAME:
                continue                     # mostly out of the frame: the camera's choice, not a body in the way
            box = [max(box[0], 0.0), max(box[1], 0.0), min(box[2], W), min(box[3], H)]
            front = [(n, bs) for n, bs in _in_front(p["key"], s, inst) if n in s["actors"]]
            v, who = _cover(box, front)
            vals.append((v, s["t"]))
            whos += who
        if _held([v >= o["check_free_prop_covered"] for v, _ in vals], o):
            v, at = max(vals)
            pid = next(s["props"][inst]["id"] for s in samples if inst in s["props"])
            add("prop_hidden", pid, v, f"{_pct(v)} of the {pid} is behind {_names(whos) or 'the cast'}", at)
    return out


def check_shots(shots: list[dict], geo, ctx: dict) -> list[dict]:
    """Every finding of a staged plan's shots, in shot order."""
    o = {**DEFAULTS, **((ctx or {}).get("plan_check") or {})}
    out = []
    for f in frames(shots, geo, {**(ctx or {}), "plan_check": o}):
        out += shot_findings(f, o)
    return out


def attach(plan: dict, ctx: dict, geo) -> dict:
    """The plan with its `checks` (a list, empty when nothing was found) while the rule is published; untouched
    otherwise."""
    if not enabled(ctx):
        return plan
    plan["checks"] = check_shots(plan.get("shots") or [], geo, ctx)
    return plan


# ---------------------------------------------------------------------------------------------------- the re-ask
def reask_wanted(ctx: dict | None) -> bool:
    return enabled(ctx) and float(((ctx or {}).get("plan_check") or {}).get("check_reask", 0) or 0) >= 1


def reask_findings(full: dict, ctx: dict) -> dict | None:
    """For the planner's one targeted retry: the must findings of an answer once code has repaired and staged it,
    as {"errs": one line per finding, starting with its shot id, "ids": the staged shot ids, "shots": the staged
    shots, "count": how many}, or None when the re-ask is off or nothing must be fixed."""
    if not reask_wanted(ctx):
        return None
    from reelgen.stages import s5_plan
    try:
        shots = s5_plan.prepare_series_shots(s5_plan.repair_answer(copy.deepcopy(full), ctx)["shots"], ctx, log=[])
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    musts = [f for f in check_shots(shots, s5_plan.staging_geo(ctx), ctx) if f["severity"] == "must"]
    if not musts:
        return None
    hint = {"subject_covered": "put the subject in front of the others or move them aside",
            "subject_out": "keep the subject inside the frame (another place, scale or camera)",
            "face_captions": "lift the face above the captions (scale, place or framing)",
            "face_top": "lower the face out of the top band",
            "never_in_frame": "place this character inside the frame or leave it out of the shot"}
    return {"errs": [f"{f['text']}: {hint[f['kind']]}." for f in musts],
            "ids": list(dict.fromkeys(f["shot"] for f in musts)), "shots": shots, "count": len(musts)}


# ---------------------------------------------------------------------------------------------------- showing it
def as_checks(plan: dict, version: int | None = None) -> list[dict]:
    """The plan's findings as the studio's check list (RetentionCheck shape): one row per kind found, fail for a must,
    warn for advice; none when the plan carries no `checks`."""
    found = plan.get("checks")
    if not isinstance(found, list) or not found:
        return []
    why = (f"Checked on the staged storyboard before animation (rule {RULE}"
           + (f", rulebook v{version}" if version else "") + "): what the frame really shows, with no render.")
    out = []
    for kind in KINDS:
        mine = [f for f in found if isinstance(f, dict) and f.get("kind") == kind]
        if not mine:
            continue
        detail = "; ".join(str(f.get("text", "")) for f in mine[:4]) + (f"; and {len(mine) - 4} more" if len(mine) > 4
                                                                        else "")
        out.append({"id": f"plan-check-{kind.replace('_', '-')}", "title": TITLES[kind],
                    "status": "fail" if kind in MUST else "warn", "detail": detail, "why": why, "line": None})
    return out


def warning_lines(plan: dict, prefix: str = "") -> list[str]:
    """The plan's must findings as one line each, for a run's warnings."""
    return [f"{prefix}{f['text']}" for f in plan.get("checks") or []
            if isinstance(f, dict) and f.get("severity") == "must" and f.get("text")]
