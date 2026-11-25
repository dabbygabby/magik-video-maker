"""SVG contract for generated characters: validation, id prefixing, inlining. Pure stdlib."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

VIEWBOX = (0.0, 0.0, 600.0, 900.0)
REQUIRED_PARTS = ["body", "head", "brows", "eyes", "eye-l", "eye-r", "mouth-closed", "mouth-half",
                  "mouth-open", "arm-l", "arm-r"]
PIVOT_PARTS = ["body", "head", "arm-l", "arm-r"]
ALLOWED_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon", "defs",
                "linearGradient", "radialGradient", "stop"}
SHAPES = {"path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
MAX_BYTES = 40_000
SVG_NS = "http://www.w3.org/2000/svg"
_XLINK = "http://www.w3.org/1999/xlink"
_NUM = r"-?\d+(?:\.\d+)?"


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else str(tag)


def _parse(text: str):
    return ET.fromstring(text)


def _parents(root) -> dict:
    return {c: p for p in root.iter() for c in p}


def _is_within(el, ancestor_id: str, parents: dict) -> bool:
    p = parents.get(el)
    while p is not None:
        if p.get("id") == ancestor_id:
            return True
        p = parents.get(p)
    return False


def _hidden(el) -> bool:
    op = el.get("opacity")
    try:
        if op is not None and float(op) == 0:
            return True
    except ValueError:
        pass
    return el.get("display") == "none" or el.get("visibility") == "hidden"


def _pivot(el):
    m = re.fullmatch(rf"\s*({_NUM})[\s,]+({_NUM})\s*", el.get("data-pivot") or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def validate_svg(text: str, viewbox: tuple = (600, 900), empty_ok: set[str] | frozenset = frozenset()) -> list[str]:
    """Return a list of problems ([] = valid). `viewbox` is the expected (width, height). `empty_ok`: required parts
    that may be empty groups (a turned view hides them: the far eye in a profile, the face from behind)."""
    vbox = (0.0, 0.0, float(viewbox[0]), float(viewbox[1]))
    vbs = f"0 0 {vbox[2]:g} {vbox[3]:g}"
    probs: list[str] = []
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        probs.append(f"SVG is {size} bytes; the limit is {MAX_BYTES}. Simplify paths and drop detail.")
    try:
        root = _parse(text)
    except ET.ParseError as e:
        return probs + [f"SVG is not well-formed XML: {e}"]

    if root.tag != f"{{{SVG_NS}}}svg":
        probs.append(f"root element must be <svg xmlns=\"{SVG_NS}\">; got <{_local(root.tag)}> (tag {root.tag})")
    vb = re.split(r"[\s,]+", (root.get("viewBox") or "").strip())
    try:
        vbn = tuple(float(v) for v in vb)
    except ValueError:
        vbn = None
    if vbn != vbox:
        probs.append(f'root viewBox must be exactly "{vbs}"; got "{root.get("viewBox")}"')
    for a in ("width", "height"):
        if a in root.attrib:
            probs.append(f"root <svg> must not have a {a} attribute (remove {a}=\"{root.get(a)}\")")

    ids: dict[str, list] = {}
    for el in root.iter():
        i = el.get("id")
        if i is not None:
            ids.setdefault(i, []).append(el)
    for i, els in ids.items():
        if len(els) > 1:
            probs.append(f'id "{i}" is used {len(els)} times; ids must be unique')

    seen_tags: set[str] = set()
    for el in root.iter():
        t = _local(el.tag)
        if (not isinstance(el.tag, str)) or t not in ALLOWED_TAGS or (
                el.tag.startswith("{") and not el.tag.startswith(f"{{{SVG_NS}}}")):
            if t not in seen_tags:
                probs.append(f"element <{t}> is not allowed (allowed: {', '.join(sorted(ALLOWED_TAGS))})")
            seen_tags.add(t)
        for k, v in el.attrib.items():
            ln = _local(k)
            if ln in ("class", "style"):
                probs.append(f'<{t}> has a {ln} attribute ("{v[:30]}"); {ln} is not allowed, use presentation attributes like fill=""')
            elif ln.lower().startswith("on"):
                probs.append(f"<{t}> has an event-handler attribute {ln}; not allowed")
            elif ln == "href":
                if not re.fullmatch(r"#[^\s#]+", v.strip()):
                    probs.append(f'<{t}> has an external/non-local {ln}="{v[:40]}"; only local "#id" references are allowed')
                elif v.strip()[1:] not in ids:
                    probs.append(f'<{t}> {ln}="{v}" points to a missing id')
            if "url(" in v:
                for m in re.finditer(r"url\(\s*([^)]*)\)", v):
                    arg = m.group(1).strip().strip("'\"")
                    if not arg.startswith("#"):
                        probs.append(f'<{t}> {ln} uses url({arg[:40]}); only url(#id) is allowed')
                    elif arg[1:] not in ids:
                        probs.append(f'<{t}> {ln} uses url({arg}) but no element has id="{arg[1:]}"')

    parents = _parents(root)
    found: dict[str, object] = {}
    for part in REQUIRED_PARTS:
        els = ids.get(part, [])
        if not els:
            probs.append(f'missing required group id="{part}"')
            continue
        if len(els) > 1:
            continue  # already reported as duplicate id
        el = els[0]
        found[part] = el
        if _local(el.tag) != "g":
            probs.append(f'#{part} must be a <g>, not <{_local(el.tag)}>')
        elif part not in empty_ok and not any(_local(d.tag) in SHAPES for d in el.iter()):
            probs.append(f'#{part} contains no drawn shape (path/circle/ellipse/rect/...); it must have visible content')

    def need_inside(part: str, anc: str):
        if part in found and anc in found and not _is_within(found[part], anc, parents):
            probs.append(f"#{part} must be a descendant of #{anc}")

    for p in ("head", "arm-l", "arm-r"):
        need_inside(p, "body")
    for p in ("brows", "eyes", "mouth-closed", "mouth-half", "mouth-open"):
        need_inside(p, "head")
    for p in ("eye-l", "eye-r"):
        need_inside(p, "eyes")

    for p in ("mouth-half", "mouth-open"):
        if p in found:
            try:
                ok = float(found[p].get("opacity", "")) == 0
            except ValueError:
                ok = False
            if not ok:
                probs.append(f'#{p} must have opacity="0" by default')
    if "mouth-closed" in found and _hidden(found["mouth-closed"]):
        probs.append("#mouth-closed must be visible by default (no opacity 0 / display none / visibility hidden)")

    for p in PIVOT_PARTS:
        if p not in found:
            continue
        xy = _pivot(found[p])
        if xy is None:
            probs.append(f'#{p} needs data-pivot="x y" with two numbers (got {found[p].get("data-pivot")!r})')
        elif not (vbox[0] <= xy[0] <= vbox[2] and vbox[1] <= xy[1] <= vbox[3]):
            probs.append(f'#{p} data-pivot "{found[p].get("data-pivot")}" is outside the {vbs} viewBox')
    return probs


def parts_info(text: str) -> dict:
    root = _parse(text)
    pivots, acc = {}, []
    parents = _parents(root)
    for el in root.iter():
        i = el.get("id")
        if i in PIVOT_PARTS:
            xy = _pivot(el)
            if xy:
                pivots[i] = [xy[0], xy[1]]
        if i and i not in REQUIRED_PARTS and _local(el.tag) == "g" and (
                _is_within(el, "head", parents) or _is_within(el, "body", parents)):
            acc.append(i)
    return {"pivots": pivots, "accessories": acc, "bytes": len(text.encode("utf-8"))}


# ------------------------------------------------------------------ floppy parts (the drag layer, decision 0040)
# A drawing names the parts that should swing on their own: hair, a dupatta or saree pallu, a bag strap, a tail, ears,
# accessories, held cloth. Each is a <g id="hair-back" data-drag="0.6" data-pivot="x y"> (data-drag: how floppy, 0.05
# stiff ... 1 very floppy; data-pivot: where it hangs from, in viewBox units). The kit simulates each one as a damped
# spring driven by how its pivot moves. It hangs from the head (anywhere inside #head, not inside a face part) or from
# the body (a direct child of #body), never from a limb; floppy parts do not nest; nothing above one carries a transform,
# so its pivot is in viewBox units.
DRAG_ATTR = "data-drag"
DRAG_RANGE = (0.05, 1.0)
DRAG_NAMES = ("hair-back", "hair-l", "hair-r", "ponytail", "braid", "pigtail-l", "pigtail-r", "dupatta", "pallu",
              "scarf", "strap", "bag", "tail", "ear-l", "ear-r", "earring-l", "earring-r", "tie", "cloth")
_FACE_PARTS = ("brows", "eyes", "eye-l", "eye-r", "mouth-closed", "mouth-half", "mouth-open")
_LIMBS = ("arm-l", "arm-r", "leg-l", "leg-r")
_CONTRACT_IDS = (*REQUIRED_PARTS, "leg-l", "leg-r", "face")


def _drag_value(el) -> float | None:
    try:
        v = float(el.get(DRAG_ATTR))
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def drag_parts(text: str) -> list[dict]:
    """The drawing's floppy parts in drawing order: [{"id", "drag", "pivot": [x, y] | None, "on": "head" | "body"}]."""
    root = _parse(text)
    parents = _parents(root)
    out = []
    for el in root.iter():
        if el.get(DRAG_ATTR) is None:
            continue
        xy = _pivot(el)
        out.append({"id": el.get("id") or "", "drag": _drag_value(el), "pivot": [xy[0], xy[1]] if xy else None,
                    "on": "head" if _is_within(el, "head", parents) else "body"})
    return out


def drag_problems(text: str, viewbox: tuple = (600, 900)) -> list[str]:
    """Why the drawing's floppy parts break the contract above ([] = they keep it, or there are none)."""
    try:
        root = _parse(text)
    except ET.ParseError as e:
        return [f"SVG is not well-formed XML: {e}"]
    parents = _parents(root)
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}
    body = by_id.get("body")
    vw, vh = float(viewbox[0]), float(viewbox[1])
    probs: list[str] = []
    for el in root.iter():
        if el.get(DRAG_ATTR) is None:
            continue
        gid = el.get("id")
        name = f"#{gid}" if gid else "a floppy part"
        if _local(el.tag) != "g" or not gid:
            probs.append(f"{name}: data-drag goes on a <g> with an id (e.g. <g id=\"hair-back\" data-drag=\"0.6\" "
                         "data-pivot=\"x y\">)")
            continue
        if gid in _CONTRACT_IDS:
            probs.append(f"#{gid} is a part the animation already moves; wrap the floppy shapes in their own group")
            continue
        v = _drag_value(el)
        if v is None or not DRAG_RANGE[0] <= v <= DRAG_RANGE[1]:
            probs.append(f'#{gid} data-drag="{el.get(DRAG_ATTR)}" must be a number from {DRAG_RANGE[0]:g} (stiff) to '
                         f"{DRAG_RANGE[1]:g} (very floppy)")
        xy = _pivot(el)
        if xy is None:
            probs.append(f'#{gid} needs data-pivot="x y": the point it hangs from (got {el.get("data-pivot")!r})')
        elif not (0 <= xy[0] <= vw and 0 <= xy[1] <= vh):
            probs.append(f'#{gid} data-pivot "{el.get("data-pivot")}" is outside the viewBox')
        if not any(_local(d.tag) in SHAPES for d in el.iter()):
            probs.append(f"#{gid} contains no drawn shape")
        in_head = _is_within(el, "head", parents)
        if not in_head and parents.get(el) is not body:
            probs.append(f"#{gid} must hang from the head (inside #head) or the body (a direct child of #body)")
        for part in (*_FACE_PARTS, *_LIMBS):
            if _is_within(el, part, parents):
                probs.append(f"#{gid} is inside #{part}; a floppy part hangs from the head or the body, not from "
                             f"{'a limb' if part in _LIMBS else 'a face part'}")
                break
        p, chain = parents.get(el), [el]
        while p is not None:
            chain.append(p)
            if p.get(DRAG_ATTR) is not None:
                probs.append(f"#{gid} is inside another floppy part #{p.get('id')}; floppy parts may not nest")
            p = parents.get(p)
        if any(c.get("transform") for c in chain):
            probs.append(f"#{gid} or a group around it carries a transform: draw it without one so its pivot is in "
                         "viewBox units")
    return probs


def prefix_ids(text: str, prefix: str) -> str:
    text = re.sub(r"""(?<![\w:.-])id=(["'])([^"']*)\1""", lambda m: f'id={m.group(1)}{prefix}-{m.group(2)}{m.group(1)}', text)
    text = re.sub(r"""url\(\s*(["']?)#([^)"'\s]+)\1\s*\)""", lambda m: f"url({m.group(1)}#{prefix}-{m.group(2)}{m.group(1)})", text)
    text = re.sub(r"""((?<![\w:.-])href|xlink:href)=(["'])#([^"']*)\2""",
                  lambda m: f"{m.group(1)}={m.group(2)}#{prefix}-{m.group(3)}{m.group(2)}", text)
    return text


def inline_svg(text: str, prefix: str, **attrs) -> str:
    text = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", text)
    text = re.sub(r"<!DOCTYPE[^>]*>\s*", "", text, flags=re.I)
    text = prefix_ids(text, prefix).strip()
    m = re.search(r"<svg\b[^>]*>", text)
    if not m or not attrs:
        return text
    tag = m.group(0)
    for k, v in attrs.items():
        name = k.rstrip("_").replace("_", "-")
        val = str(v).replace("&", "&amp;").replace('"', "&quot;")
        pat = re.compile(rf"""\s{re.escape(name)}=(["']).*?\1""", re.S)
        tag = pat.sub("", tag)
        tag = re.sub(r"\s*(/?)>$", lambda mm: f' {name}="{val}"{mm.group(1)}>', tag)
    return text[:m.start()] + tag + text[m.end():]


# ================================================================== design kit v2 (rigs, props, set angles)
MAX_PROP_BYTES = 32_000
MAX_SET_BYTES = 40_000
SET_VIEWBOX = (1296, 2304)
SET_BACK_GROUPS = ("sky", "far", "mid", "ground")
SET_FG_GROUPS = ("fg-left", "fg-right")
SET_GROUPS = SET_BACK_GROUPS + SET_FG_GROUPS
PROP_ANCHOR_ATTRS = {"grip": "data-grip", "beam": "data-beam", "flame": "data-flame"}
_PAIR = rf"\s*({_NUM})[\s,]+({_NUM})\s*"


def parse_xy(value) -> tuple | None:
    """'x y' / 'x,y' -> (float, float) or None."""
    m = re.fullmatch(_PAIR, value or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def _generic_problems(text: str, viewbox: tuple, max_bytes: int):
    """Shared structural checks (size, XML, root, viewBox, ids, allowed elements/attributes, url refs).
    Returns (problems, root_or_None, ids)."""
    vbox = (0.0, 0.0, float(viewbox[0]), float(viewbox[1]))
    vbs = f"0 0 {vbox[2]:g} {vbox[3]:g}"
    probs: list[str] = []
    size = len(text.encode("utf-8"))
    if size > max_bytes:
        probs.append(f"SVG is {size} bytes; the limit is {max_bytes}. Simplify paths and drop detail.")
    try:
        root = _parse(text)
    except ET.ParseError as e:
        return probs + [f"SVG is not well-formed XML: {e}"], None, {}
    if root.tag != f"{{{SVG_NS}}}svg":
        probs.append(f"root element must be <svg xmlns=\"{SVG_NS}\">; got <{_local(root.tag)}> (tag {root.tag})")
    try:
        vbn = tuple(float(v) for v in re.split(r"[\s,]+", (root.get("viewBox") or "").strip()))
    except ValueError:
        vbn = None
    if vbn != vbox:
        probs.append(f'root viewBox must be exactly "{vbs}"; got "{root.get("viewBox")}"')
    for a in ("width", "height"):
        if a in root.attrib:
            probs.append(f"root <svg> must not have a {a} attribute (remove {a}=\"{root.get(a)}\")")
    ids: dict[str, list] = {}
    for el in root.iter():
        i = el.get("id")
        if i is not None:
            ids.setdefault(i, []).append(el)
    for i, els in ids.items():
        if len(els) > 1:
            probs.append(f'id "{i}" is used {len(els)} times; ids must be unique')
    seen: set[str] = set()
    for el in root.iter():
        t = _local(el.tag)
        if (not isinstance(el.tag, str)) or t not in ALLOWED_TAGS or (
                el.tag.startswith("{") and not el.tag.startswith(f"{{{SVG_NS}}}")):
            if t not in seen:
                probs.append(f"element <{t}> is not allowed (allowed: {', '.join(sorted(ALLOWED_TAGS))})")
            seen.add(t)
        for k, v in el.attrib.items():
            ln = _local(k)
            if ln in ("class", "style"):
                probs.append(f'<{t}> has a {ln} attribute; {ln} is not allowed, use presentation attributes like fill=""')
            elif ln.lower().startswith("on"):
                probs.append(f"<{t}> has an event-handler attribute {ln}; not allowed")
            elif ln == "href":
                probs.append(f'<{t}> has {ln}; references other than url(#id) are not allowed')
            if "url(" in v:
                for m in re.finditer(r"url\(\s*([^)]*)\)", v):
                    arg = m.group(1).strip().strip("'\"")
                    if not arg.startswith("#"):
                        probs.append(f'<{t}> {ln} uses url({arg[:40]}); only url(#id) is allowed')
                    elif arg[1:] not in ids:
                        probs.append(f'<{t}> {ln} uses url({arg}) but no element has id="{arg[1:]}"')
    return probs, root, ids


def _group_problems(root, ids: dict, name: str) -> tuple[list[str], object | None]:
    els = ids.get(name, [])
    if not els:
        return [f'missing required group id="{name}"'], None
    if len(els) > 1:
        return [], None  # duplicate already reported
    el = els[0]
    if _local(el.tag) != "g":
        return [f"#{name} must be a <g>, not <{_local(el.tag)}>"], None
    if not any(_local(d.tag) in SHAPES for d in el.iter()):
        return [f"#{name} contains no drawn shape; it must have visible content"], el
    return [], el


def rig_anchors(text: str) -> dict:
    """{"legs": {"l": [x, y], "r": [x, y]}, "hands": {"l": [x, y], "r": [x, y]}} from data-pivot (legs) and
    data-hand (arms); sides that are missing/unparseable are left out."""
    root = _parse(text)
    out: dict = {"legs": {}, "hands": {}}
    for el in root.iter():
        i = el.get("id")
        if i in ("leg-l", "leg-r"):
            xy = _pivot(el)
            if xy:
                out["legs"][i[-1]] = [xy[0], xy[1]]
        elif i in ("arm-l", "arm-r"):
            xy = parse_xy(el.get("data-hand"))
            if xy:
                out["hands"][i[-1]] = [xy[0], xy[1]]
    return out


def validate_rig_extras(text: str, viewbox: tuple = (600, 900)) -> list[str]:
    """Rig v2 additions on top of validate_svg: #leg-l / #leg-r inside #body with a hip data-pivot, and
    data-hand="x y" (inside the viewBox) on both arms."""
    try:
        root = _parse(text)
    except ET.ParseError as e:
        return [f"SVG is not well-formed XML: {e}"]
    vw, vh = float(viewbox[0]), float(viewbox[1])
    ids: dict[str, list] = {}
    for el in root.iter():
        if el.get("id") is not None:
            ids.setdefault(el.get("id"), []).append(el)
    parents = _parents(root)
    probs: list[str] = []
    for leg in ("leg-l", "leg-r"):
        gp, el = _group_problems(root, ids, leg)
        probs += gp
        if el is None:
            continue
        if not _is_within(el, "body", parents):
            probs.append(f"#{leg} must be a descendant of #body")
        xy = _pivot(el)
        if xy is None:
            probs.append(f'#{leg} needs data-pivot="x y" at the hip (got {el.get("data-pivot")!r})')
        elif not (0 <= xy[0] <= vw and 0 <= xy[1] <= vh):
            probs.append(f'#{leg} data-pivot "{el.get("data-pivot")}" is outside the viewBox')
    for arm in ("arm-l", "arm-r"):
        els = ids.get(arm, [])
        if len(els) != 1:
            continue  # validate_svg reports missing/duplicate arms
        xy = parse_xy(els[0].get("data-hand"))
        if xy is None:
            probs.append(f'#{arm} needs data-hand="x y" (the palm centre; got {els[0].get("data-hand")!r})')
        elif not (0 <= xy[0] <= vw and 0 <= xy[1] <= vh):
            probs.append(f'#{arm} data-hand "{els[0].get("data-hand")}" is outside the viewBox')
    return probs


def prop_anchors(text: str) -> dict:
    """Anchors on the root <svg>: {"grip": [x, y], "beam": [x, y], "flame": [x, y]} (only those present and valid)."""
    root = _parse(text)
    out = {}
    for key, attr in PROP_ANCHOR_ATTRS.items():
        xy = parse_xy(root.get(attr))
        if xy:
            out[key] = [xy[0], xy[1]]
    return out


def prop_groups_info(text: str, groups) -> dict:
    """{gid: {"pivot": [x, y] | None}} for the named groups."""
    root = _parse(text)
    out = {}
    for el in root.iter():
        if el.get("id") in groups:
            xy = _pivot(el)
            out[el.get("id")] = {"pivot": [xy[0], xy[1]] if xy else None}
    return out


def validate_prop_svg(text: str, viewbox: tuple, groups, anchors=()) -> list[str]:
    """Props: structural checks + the named groups (a dict {id: needs_pivot} or a list of ids; groups that
    rotate need a data-pivot inside the viewBox) + root anchors (names from PROP_ANCHOR_ATTRS, each a valid
    "x y" attribute inside the viewBox)."""
    probs, root, ids = _generic_problems(text, viewbox, MAX_PROP_BYTES)
    if root is None:
        return probs
    vw, vh = float(viewbox[0]), float(viewbox[1])
    need = groups if isinstance(groups, dict) else {g: False for g in groups}
    for g, needs_pivot in need.items():
        gp, el = _group_problems(root, ids, g)
        probs += gp
        if el is not None and needs_pivot:
            xy = _pivot(el)
            if xy is None:
                probs.append(f'#{g} needs data-pivot="x y" with two numbers (got {el.get("data-pivot")!r})')
            elif not (0 <= xy[0] <= vw and 0 <= xy[1] <= vh):
                probs.append(f'#{g} data-pivot "{el.get("data-pivot")}" is outside the viewBox')
    for a in anchors:
        attr = PROP_ANCHOR_ATTRS[a]
        xy = parse_xy(root.get(attr))
        if xy is None:
            probs.append(f'root <svg> needs {attr}="x y" (got {root.get(attr)!r})')
        elif not (0 <= xy[0] <= vw and 0 <= xy[1] <= vh):
            probs.append(f'{attr} "{root.get(attr)}" is outside the viewBox')
    return probs


def set_ground_y(text: str) -> float | None:
    try:
        root = _parse(text)
    except ET.ParseError:
        return None
    for el in root.iter():
        if el.get("id") == "ground":
            try:
                return float(el.get("data-ground-y"))
            except (TypeError, ValueError):
                return None
    return None


def validate_set_svg(text: str, viewbox: tuple = SET_VIEWBOX) -> list[str]:
    """Set angles: structure + exactly the six layer groups (back to front: sky, far, mid, ground, fg-left,
    fg-right) as the only drawn children of the root + data-ground-y on #ground."""
    probs, root, ids = _generic_problems(text, viewbox, MAX_SET_BYTES)
    if root is None:
        return probs
    for g in SET_GROUPS:
        gp, _ = _group_problems(root, ids, g)
        if g in SET_FG_GROUPS:  # foreground groups may be empty
            gp = [p for p in gp if "no drawn shape" not in p]
        probs += gp
    order = []
    for ch in list(root):
        t = _local(ch.tag)
        if t == "defs":
            continue
        cid = ch.get("id")
        if t == "g" and cid in SET_GROUPS:
            order.append(cid)
        else:
            probs.append(f"<{t}{' id=' + repr(cid) if cid else ''}> sits outside the six layer groups; "
                         f"every drawn element must be inside #{', #'.join(SET_GROUPS)}")
    if order and order != [g for g in SET_GROUPS if g in order]:
        probs.append(f"layer groups must be in back-to-front order {', '.join(SET_GROUPS)}; got {', '.join(order)}")
    for g in SET_GROUPS:
        if g in ids and len(ids[g]) == 1 and ids[g][0] not in list(root):
            probs.append(f"#{g} must be a direct child of the root <svg>")
    gy = None
    if ids.get("ground") and len(ids["ground"]) == 1:
        try:
            gy = float(ids["ground"][0].get("data-ground-y"))
        except (TypeError, ValueError):
            probs.append(f'#ground needs data-ground-y="<number>" (got {ids["ground"][0].get("data-ground-y")!r})')
        else:
            if not (0.4 * viewbox[1] <= gy <= viewbox[1]):
                probs.append(f"data-ground-y {gy:g} is outside the plausible range for the {viewbox[1]:g}px-tall canvas")
    return probs


def fg_confinement_problems(bboxes: dict, width: float = 1296, frac: float = 0.18, tol: float = 2.0) -> list[str]:
    """#fg-left must lie in x <= frac*width, #fg-right in x >= (1-frac)*width. bboxes: {"fg-left": [x, y, w, h] | None, ...}
    in viewBox units (None / zero size = empty group, fine)."""
    probs = []
    lim = frac * width
    bb = bboxes.get("fg-left")
    if bb and bb[2] > 0 and bb[0] + bb[2] > lim + tol:
        probs.append(f"#fg-left reaches x={bb[0] + bb[2]:.0f}; it must stay within the outer {frac * 100:.0f}% "
                     f"(x < {lim:.0f}). Shrink it or move it to the edge")
    bb = bboxes.get("fg-right")
    if bb and bb[2] > 0 and bb[0] < width - lim - tol:
        probs.append(f"#fg-right starts at x={bb[0]:.0f}; it must stay within the outer {frac * 100:.0f}% "
                     f"(x > {width - lim:.0f}). Shrink it or move it to the edge")
    return probs
