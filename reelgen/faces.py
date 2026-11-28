"""Face boxes for the closer framing (rule storyboard.framing-sizes): where a drawing's face is, brows top to mouth
bottom, in its viewBox. A head box swings with hair and hoods (a hooded grandmother's face is a fifth of her head box,
a bald man's two thirds), so staging sizes close-ups and mediums on this box instead.

Measured once per drawing the way the head boxes are (`preview.measure_svgs`, headless Chrome, about a second for a
cast) and keyed like them (`s5_plan.head_key`). `wrap(geo, faces)` adds `"face"` to a staging geometry callback;
staging estimates the box from the head when a drawing has none."""
from __future__ import annotations

import inspect

FACE_PARTS = ("brows", "eyes", "mouth-closed")


def union(boxes: list) -> list[float] | None:
    """[x, y, w, h] around the given [x, y, w, h] boxes (empty ones skipped)."""
    bs = [b for b in boxes if b and b[2] > 0 and b[3] > 0]
    if not bs:
        return None
    x0, y0 = min(b[0] for b in bs), min(b[1] for b in bs)
    x1, y1 = max(b[0] + b[2] for b in bs), max(b[1] + b[3] for b in bs)
    return [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)]


def from_parts(parts: dict) -> list[float] | None:
    """The face box from a measured drawing's parts (measure_svgs' "parts")."""
    return union([parts.get(p) for p in FACE_PARTS])


def measure(job, cfg: dict, bible: dict) -> dict[str, list[float]]:
    """{head_key: face box} for every pose and view drawing of the bible's characters; {} when nothing can be measured
    (staging then estimates)."""
    from reelgen import preview
    from reelgen.stages.s5_plan import head_key, pose_entry, pose_geometry, pose_names, view_entry, view_names
    try:
        svgs, vbs, keys = {}, {}, {}
        for c in bible["characters"]:
            for pose in pose_names(c):
                rel = c.get("svg") if pose == "standing" else pose_entry(c, pose).get("svg")
                if rel and job.path(rel).exists():
                    k = f"{c['id']}__{pose}"
                    svgs[k], vbs[k], keys[k] = (job.path(rel).read_text(), list(pose_geometry(c, pose)[0]),
                                                head_key(c["id"], pose))
            for view in view_names(c)[1:]:
                rel = view_entry(c, view).get("svg")
                if rel and job.path(rel).exists():
                    k = f"{c['id']}__v_{view}"
                    svgs[k], vbs[k], keys[k] = (job.path(rel).read_text(), list(pose_geometry(c, "standing", view)[0]),
                                                head_key(c["id"], "standing", view))
        if not svgs:
            return {}
        kw = {"viewboxes": vbs} if "viewboxes" in inspect.signature(preview.measure_svgs).parameters else {}
        out = preview.measure_svgs(cfg, svgs, **kw)
    except Exception:  # noqa: BLE001 - the framing estimates a face it can't measure
        return {}
    res = {}
    for k, m in out.items():
        f = from_parts(m.get("parts") or {})
        if f:
            res[keys[k]] = f
    return res


def wrap(geo, faces: dict | None):
    """A staging geometry callback that also returns each drawing's measured `"face"` (when there is one); attributes
    of the wrapped callback (height_drawing) are kept."""
    if not faces:
        return geo
    from reelgen.stages.s5_plan import head_key

    def g(cid: str, pose: str, view: str) -> dict:
        out = geo(cid, pose, view)
        f = faces.get(head_key(cid, pose, view)) or faces.get(head_key(cid, pose))
        return {**out, "face": f} if f and "face" not in out else out

    for name in ("height_drawing",):
        if hasattr(geo, name):
            setattr(g, name, getattr(geo, name))
    return g
