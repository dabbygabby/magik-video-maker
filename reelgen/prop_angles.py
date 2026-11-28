"""Prop angles (decision 0034, phase 4 of the angles work): a prop is drawn from another side only when a shot shows it
from there.

A prop's own drawing shows it from one side (bible `props.<id>.drawn_from`: front, three_quarter, side, back or top,
`drawn_facing` right / left for a turned one; `same_all_round` when it looks alike from every side, like a glass).
Where it stands in the place it faces somewhere, like a character (reelgen/camera_angles.py headings); by default the
way its drawing shows it to the front camera (a taxi drawn in profile, facing right, is parked facing right). So:

- a free-standing prop is seen at (its heading - the shot's camera), the storyboard may give it a `heading`;
- under an orbit shot (reelgen/orbit.py) the camera moves, so a free prop's view can change during the shot: the
  changes are listed in its `orbit_views`;
- a held prop turns with its holder: seen at (the side it is drawn from + how far the holder's drawing is turned).

Either way that angle picks the view (front / three_quarter / side / back) and the mirroring. The prop's own drawing
covers its own view (mirrored for the other facing); any other view is drawn once, from the prop's drawing, into the
story's kit (`props.<id>.views.<view>`, design.ensure_prop_views) the first time a storyboard needs it. A view that
could not be drawn falls back to the prop's own drawing, as before. Props nobody has looked at yet are looked at once
(design.classify_props, a small vision call) when a shot could turn them.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from reelgen import orbit
from reelgen.camera_angles import CAMERAS, HEADINGS

VIEW_DEG = {"front": 0, "three_quarter": 45, "side": 90, "back": 180}
VIEWS = tuple(VIEW_DEG)
DRAWN_FROM = (*VIEWS, "top")
TURNED = ("three_quarter", "side")          # views with a facing; front and back are the same either way


def _norm(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def known(entry: dict | None) -> bool:
    """Has anyone said which side this prop's drawing shows?"""
    return bool(entry) and entry.get("drawn_from") in DRAWN_FROM


def turns(entry: dict | None) -> bool:
    """True for a prop that looks different from another side (not round, not a flat thing seen from above)."""
    return known(entry) and not entry.get("same_all_round") and entry["drawn_from"] in VIEW_DEG


def drawn_text(entry: dict) -> str:
    """How the planner is told a prop is drawn: "from the side, facing right (a heading of right keeps it so)"."""
    if not turns(entry):
        return "looks the same from every side" if entry.get("same_all_round") else "seen from above"
    v, f = entry["drawn_from"], entry.get("drawn_facing")
    side = {"front": "from the front", "three_quarter": "three-quarter", "side": "from the side", "back": "from behind"}[v]
    keep = next(h for h, d in HEADINGS.items() if d == drawn_deg(entry))
    return f"{side}{f', facing {f}' if v in TURNED and f in ('right', 'left') else ''} (heading {keep} keeps it as drawn)"


def drawn_deg(entry: dict) -> float:
    """The angle its own drawing shows it at: 0 from the front, +90 a profile facing right, -90 facing left, 180 back."""
    v = entry.get("drawn_from") or "front"
    d = float(VIEW_DEG.get(v, 0))
    return -d if v in TURNED and entry.get("drawn_facing") == "left" else d


def seen(deg: float) -> tuple[str, str | None]:
    """(view, facing) of something seen at `deg` (0 = its front to the camera, + = it faces the viewer's right)."""
    r = _norm(deg)
    a = abs(r)
    view = "front" if a < 22.5 else "three_quarter" if a < 67.5 else "side" if a < 112.5 else "back"
    return view, (("right" if r > 0 else "left") if view in TURNED else None)


def free_view(entry: dict, heading: str | None, camera: str) -> tuple[str, str | None]:
    """A free-standing prop facing `heading` in the place (None: the way its drawing shows it), seen from `camera`."""
    deg = HEADINGS[heading] if heading in HEADINGS else drawn_deg(entry)
    return seen(deg - CAMERAS.get(camera, 0))


def free_track(shot: dict, p: dict, entry: dict) -> list[tuple[float, str, str | None]]:
    """[(t, view, facing)] of a free prop in a shot: how it is seen when the shot starts, then each change as an orbit
    moves the camera round it (a shot without an orbit has just the start)."""
    deg = HEADINGS[p["heading"]] if p.get("heading") in HEADINGS else drawn_deg(entry)
    t0 = float(shot.get("start") or 0.0)
    start = seen(deg - (orbit.cam_deg(shot, t0) if shot.get("orbit") or shot.get("camera_deg") is not None
                        else CAMERAS.get(shot.get("camera_angle") or "front", 0)))
    out = [(t0, *start)]
    if shot.get("orbit"):
        out += [(round(t, 3), *st) for t, st in
                orbit.changes(t0, float(shot["end"]), lambda t, _c: seen(deg - orbit.cam_deg(shot, t)), start, set())]
    return out


def held_view(entry: dict, holder_view: str | None) -> tuple[str, str | None]:
    """A held prop in its holder's drawing (before the holder's own mirroring: a turned holder faces right)."""
    return seen(drawn_deg(entry) + VIEW_DEG.get(holder_view or "front", 0))


def pick(entry: dict | None, view: str | None, facing: str | None) -> tuple[str | None, bool]:
    """(the drawing to show: None = the prop's own drawing, else a view name; mirror it?). A view not drawn (yet)
    falls back to the prop's own drawing. Without a view (an older plan) `facing` "left" mirrors, as it always did."""
    if not view or not turns(entry):
        return None, facing == "left"
    own = entry.get("drawn_from")
    own_facing = entry.get("drawn_facing") if own in TURNED else None
    if view == own:
        return None, bool(view in TURNED and facing and own_facing and facing != own_facing)
    if (entry.get("views") or {}).get(view, {}).get("svg"):
        return view, facing == "left"              # turned views are drawn facing right
    return None, False


def apply(shots: list[dict], lib: dict) -> list[dict]:
    """Set `view` / `facing` on every placement of a prop that turns (in place; returns the shots). Free props from
    their heading and the shot's camera (`camera_angle`, set by camera_angles.apply); held props from the holder's
    drawing at the shot's start."""
    for s in shots:
        holders = {c["id"]: c for c in s.get("characters") or []}
        for p in s.get("props") or []:
            e = lib.get(p.get("id"))
            if not turns(e):
                continue
            if p.get("held_by"):
                h = holders.get(p["held_by"]) or {}
                p["view"], p["facing"] = held_view(e, h.get("view"))
            else:
                track = free_track(s, p, e)
                p["view"], p["facing"] = track[0][1:]
                p.pop("orbit_views", None)
                if len(track) > 1:
                    p["orbit_views"] = [{"t": t, "view": v, "facing": f} for t, v, f in track[1:]]
    return shots


def holder_views(shot: dict, cid: str) -> list[str]:
    """Every drawing (view) a character shows in a shot: where it starts and every turn."""
    c = next((x for x in shot.get("characters") or [] if x["id"] == cid), None)
    if not c:
        return []
    out = [c.get("view") or "front"]
    out += [a.get("view") for a in c.get("actions") or [] if a.get("kind") == "turn" and a.get("view")]
    return list(dict.fromkeys(out))


def candidates(shots: list[dict], lib: dict) -> list[str]:
    """Props a shot could show from another side: free ones under a turned camera or with a heading, held ones whose
    holder turns. Only these are worth looking at."""
    out = []
    for s in shots:
        cam = s.get("camera_angle") or "front"
        for p in s.get("props") or []:
            pid = p.get("id")
            if pid not in lib or pid in out:
                continue
            if p.get("held_by"):
                if any(v != "front" for v in holder_views(s, p["held_by"])):
                    out.append(pid)
            elif cam != "front" or p.get("heading") in HEADINGS or s.get("orbit") or s.get("camera_deg") is not None:
                out.append(pid)
    return out


def needed(shots: list[dict], lib: dict) -> dict[str, list[str]]:
    """{prop: [views to draw]}: the views the shots show that the prop's own drawing does not cover and that are not
    drawn yet."""
    need: dict[str, set[str]] = {}
    for s in shots:
        for p in s.get("props") or []:
            e = lib.get(p.get("id"))
            if not turns(e):
                continue
            if p.get("held_by"):
                views = [held_view(e, hv)[0] for hv in holder_views(s, p["held_by"])]
            else:
                views = [v for _, v, _f in free_track(s, p, e)]
            for v in views:
                if v != e.get("drawn_from") and not (e.get("views") or {}).get(v, {}).get("svg"):
                    need.setdefault(p["id"], set()).add(v)
    return {pid: sorted(vs, key=VIEWS.index) for pid, vs in need.items()}


# ------------------------------------------------------------------------------------------------ the storyboard
def kit_bible(job) -> Path:
    """The story's kit (the design bible a part reuses), where prop angles are drawn so every part shares them; a job
    without one draws into its own bible."""
    if getattr(job, "bible", None):
        from reelgen.stages.s4_bible import _abs
        p = _abs(job.bible)
        if p.exists():
            return p
    return job.path("bible.json")


def draw(job, cfg: dict, shots: list[dict], say=print) -> tuple[dict, set[str], dict]:
    """Look at the props a shot could turn (once each) and draw the views the shots need that are missing, into the
    story's kit. Changes neither the shots nor the part. Never raises. Returns ({"looked_at", "drawn", "failed"}, the
    props looked at or needed, the kit's props afterwards)."""
    from reelgen import design
    out = {"looked_at": [], "drawn": [], "failed": {}}
    src = kit_bible(job)
    lib = (json.loads(src.read_text(encoding="utf-8")).get("props") or {})
    cand = candidates(shots, lib)
    unknown = [pid for pid in cand if not known(lib.get(pid))]
    if unknown:
        try:
            res = design.classify_props(src, cfg, unknown)
            out["looked_at"] = sorted(res["done"])
            out["failed"].update(res["failed"])
        except Exception as e:  # noqa: BLE001 - a prop it could not look at keeps its drawing
            out["failed"].update({pid: f"could not look at it: {e}" for pid in unknown})
        lib = (json.loads(src.read_text(encoding="utf-8")).get("props") or {})
    need = needed(shots, lib)
    if need:
        try:
            res = design.ensure_prop_views(src, cfg, need)
            out["drawn"] = sorted(res["done"])
            out["failed"].update(res["failed"])
        except Exception as e:  # noqa: BLE001
            out["failed"].update({f"{pid}/{v}": str(e) for pid, vs in need.items() for v in vs})
        lib = (json.loads(src.read_text(encoding="utf-8")).get("props") or {})
    for k, v in out["failed"].items():
        say(f"· prop angle {k}: {v}")
    return out, set(cand) | set(need), lib


def ensure(job, cfg: dict, shots: list[dict], say=print) -> dict:
    """After a storyboard is planned: look at the props a shot could turn (once each), set every placement's view,
    and draw the views the shots need that are missing. Never fails the storyboard: a view that could not be drawn
    shows the prop's own drawing. Returns {"looked_at", "drawn", "failed"}."""
    out, pids, lib = draw(job, cfg, shots, say=say)
    apply(shots, lib)
    src = kit_bible(job)
    if src.resolve() != job.path("bible.json").resolve() and pids:
        _refresh(job, src, pids)
    return out


def _refresh(job, src: Path, pids: set[str]) -> None:
    """Bring the kit's newer prop entries (and their drawings) into the part's own bible."""
    kit = json.loads(src.read_text(encoding="utf-8")).get("props") or {}
    jb = job.read_json("bible.json")
    for pid in pids:
        e = kit.get(pid)
        if not e:
            continue
        jb.setdefault("props", {})[pid] = e
        for rel in [e.get("svg"), *[(v or {}).get("svg") for v in (e.get("views") or {}).values()]]:
            if rel and (src.parent / rel).is_file():
                (job.dir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src.parent / rel, job.dir / rel)
    job.write_json("bible.json", jb)
