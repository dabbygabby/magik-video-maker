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


def validate_svg(text: str) -> list[str]:
    """Return a list of problems ([] = valid)."""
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
    if vbn != VIEWBOX:
        probs.append(f'root viewBox must be exactly "0 0 600 900"; got "{root.get("viewBox")}"')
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
        elif not any(_local(d.tag) in SHAPES for d in el.iter()):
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
        elif not (VIEWBOX[0] <= xy[0] <= VIEWBOX[2] and VIEWBOX[1] <= xy[1] <= VIEWBOX[3]):
            probs.append(f'#{p} data-pivot "{found[p].get("data-pivot")}" is outside the 0 0 600 900 viewBox')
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
