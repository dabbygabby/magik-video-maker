"""Floppy parts (data-drag, decision 0040) through the rig converter: reelgen/rig_convert.py.

Floppy parts in the head ride in parts.head as drawn; floppy parts that hang from the body are drawn whole in
rig parts.drag (or, if drawing them apart changes the picture, kept still with no data-drag at all).
These tests use the real library drawings (library/cast/<id>/), headless Chrome and node; they skip without them.
"""
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from reelgen import rig_convert as C
from reelgen.config import ROOT, load_config

from test_rig_convert import needs_render

CAST = ROOT / "library/cast"


def _svg(cid: str) -> str:
    p = C.cast_svg(CAST / cid)
    if p is None:
        pytest.skip(f"library/cast/{cid} is not in this checkout")
    return p.read_text(encoding="utf-8")


def _kit_markup(rig: dict) -> str:
    """The rigged character at rest as the kit mounts it (ids prefixed x1-)."""
    return C._node({"rigs": {"x": rig}})["rest"]["x/kit"]


def _mark(svg: str, gid: str, drag: str, pivot: str) -> str:
    """The first <g id=gid ...> gets data-drag and data-pivot."""
    out, n = re.subn(rf'<g id="{gid}"', f'<g id="{gid}" data-drag="{drag}" data-pivot="{pivot}"', svg, count=1)
    assert n == 1
    return out


@needs_render
def test_floppy_part_in_the_head_travels_with_the_head():
    svg = _mark(_svg("meera"), "ponytail", "0.6", "380 140")
    res = C.convert(svg, load_config(), cid="meera")
    assert res["ok"], res["problems"]
    rig = res["rig"]
    assert "drag" not in rig["parts"]                    # it hangs from the head: it is in parts.head as drawn
    assert re.search(r'<g id="ponytail" data-drag="0.6" data-pivot="380 140"', rig["parts"]["head"])
    kit = _kit_markup(rig)
    assert len(re.findall(r'<g\b[^>]*\bid="x1-ponytail"[^>]*\bdata-drag="0.6"', kit)) == 1
    assert kit.count('id="x1-ponytail"') == 1
    assert "data-pivot=\"380 140\"" in kit


@needs_render
def test_floppy_dupatta_on_the_body_is_drawn_apart_or_kept_still():
    """Sunita's dupatta is the light-green drape and its fold line (body children 13-15), drawn after the torso. Wrapping
    them in one group does not change the picture. The converter must either draw it apart (parts.drag, frame chest)
    with the rig passing, or fall back with the 'kept still' note and no data-drag anywhere in the rig."""
    root = ET.fromstring(_svg("sunita"))
    body = next(e for e in root.iter() if e.get("id") == "body")
    kids = list(body)
    run = [k for k in kids if k.get("fill") == "#9fd8c4" and k.get("d", "").startswith("M338 323")] or None
    assert run, "sunita's drape was not found: the drawing changed"
    i = kids.index(run[0])
    wrap = ET.Element("{http://www.w3.org/2000/svg}g", {"id": "dupatta", "data-drag": "0.8", "data-pivot": "350 335"})
    for k in kids[i:i + 3]:                              # drape, its hem, its fold line
        body.remove(k)
        wrap.append(k)
    body.insert(i, wrap)
    svg = ET.tostring(root, encoding="unicode")
    res = C.convert(svg, load_config(), cid="sunita")
    assert res["ok"], res["problems"]
    rig = res["rig"]
    drag = rig["parts"].get("drag")
    kept_still = [n for n in res["notes"] if n.startswith("floppy parts kept still on the rig")]
    if drag:
        print(f"\nDUPATTA SEPARATED: {[(d['id'], d['frame'], d['layer']) for d in drag]} rest_diff={res['rest_diff']} shape_diff={res['shape_diff']}")
        assert [d["id"] for d in drag] == ["dupatta"] and drag[0]["frame"] == "chest"
        assert drag[0]["layer"] in ("under", "torso", "over", "top")
        assert drag[0]["markup"].startswith('<g id="dupatta" data-drag="0.8" data-pivot="350 335"')
        # the torso copies must not carry the dupatta
        assert "dupatta" not in rig["parts"]["chest"] and "M338 323" not in rig["parts"]["pelvis"] + rig["parts"]["chest"]
        kit = _kit_markup(rig)
        assert len(re.findall(r'<g\b[^>]*\bid="x1-dupatta"[^>]*\bdata-drag=', kit)) == 1
        assert not kept_still
    else:
        print(f"\nDUPATTA KEPT STILL: {kept_still} rest_diff={res['rest_diff']} shape_diff={res['shape_diff']}")
        assert kept_still and "dupatta" in kept_still[0]
        assert "data-drag" not in json.dumps(rig)


@needs_render
def test_a_floppy_part_in_the_middle_of_the_torso_is_separated_or_kept_still():
    """Meera's two jacket flaps (body children 10-11) wrapped as a 'scarf': they sit in the middle of the drawing order,
    under things drawn after them, so taking them out of the torso may change the picture. Whichever way it goes the
    rig must pass and be consistent: separated (parts.drag), or kept still with the note and no data-drag at all."""
    root = ET.fromstring(_svg("meera"))
    body = next(e for e in root.iter() if e.get("id") == "body")
    flaps = [k for k in body if k.get("d", "").startswith(("M262,406", "M338,406"))]
    assert len(flaps) == 2, "meera's jacket flaps were not found: the drawing changed"
    i = list(body).index(flaps[0])
    wrap = ET.Element("{http://www.w3.org/2000/svg}g", {"id": "scarf", "data-drag": "0.5", "data-pivot": "300 420"})
    for k in flaps:
        body.remove(k)
        wrap.append(k)
    body.insert(i, wrap)
    res = C.convert(ET.tostring(root, encoding="unicode"), load_config(), cid="meera")
    assert res["ok"], res["problems"]
    drag = res["rig"]["parts"].get("drag")
    still = [n for n in res["notes"] if n.startswith("floppy parts kept still")]
    print(f"\nSCARF: separated={bool(drag)} kept_still={bool(still)} rest={res['rest_diff']}")
    assert bool(drag) != bool(still)
    if still:
        assert "data-drag" not in json.dumps(res["rig"])


@needs_render
@pytest.mark.parametrize("cid", ["kabir", "sunita", "meera"])
def test_drawings_without_floppy_parts_convert_as_before(cid):
    """The library's hose.json for these characters was made by this converter BEFORE the drag layer existed (made_by),
    from the same drawing. A drawing without data-drag must still convert to exactly that rig (only the stamp that
    names the drawing differs) and its parts have no 'drag' key."""
    hose = CAST / cid / "hose.json"
    if not hose.is_file():
        pytest.skip("no hose.json")
    before = json.loads(hose.read_text(encoding="utf-8"))
    if before.get("made_by") != "reelgen/rig_convert.py":
        pytest.skip("hose.json was not made by the converter")
    res = C.convert(_svg(cid), load_config(), cid=cid)
    assert res["ok"], res["problems"]
    assert "drag" not in res["rig"]["parts"]
    skip = {"drawing_sha1", "source"}
    assert {k: v for k, v in res["rig"].items() if k not in skip} == {k: v for k, v in before.items() if k not in skip}


@needs_render
def test_sort_children_puts_body_floppy_parts_in_their_layer():
    root = ET.fromstring(_svg("sunita"))
    body = next(e for e in root.iter() if e.get("id") == "body")
    kids = list(body)
    i = kids.index(next(k for k in kids if k.get("d", "").startswith("M338 323")))
    g = ET.Element("{http://www.w3.org/2000/svg}g", {"id": "dupatta", "data-drag": "0.8", "data-pivot": "350 335"})
    g.append(kids[i]); body.remove(kids[i]); body.insert(i, g)
    svg = ET.tostring(root, encoding="unicode")
    d = C.Drawing(svg)
    assert [(e.get("id"), layer) for e, layer in d.drag] == [("dupatta", "torso")]
    assert all(e.get("id") != "dupatta" for e in d.torso)
    d2 = C.Drawing(svg, drag=False)                       # kept still: back in the torso, attribute gone
    assert d2.drag == [] and any(e.get("id") == "dupatta" for e in d2.torso)
    assert "data-drag" not in ET.tostring(d2.root, encoding="unicode")


def test_convert_falls_back_to_still_when_separating_breaks_the_rest_check(monkeypatch):
    """The fallback logic alone (no rendering): the first pass (drag on) fails the rest check, the second (drag off) passes."""
    calls = []

    def fake(svg_text, cfg, cid, view, drag):
        calls.append(drag)
        return {"ok": not drag, "rig": {} if not drag else None, "notes": [], "problems": [] if not drag else ["rest"]}
    monkeypatch.setattr(C, "_convert", fake)
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><g id="body"><g id="dupatta" data-drag="0.8" '
           'data-pivot="1 1"><rect width="4" height="4"/></g></g></svg>')
    res = C.convert(svg, {})
    assert calls == [True, False] and res["ok"]
    assert res["notes"] == ["floppy parts kept still on the rig (drawn apart they changed the picture): dupatta"]
    calls.clear()
    C.convert(svg.replace(' data-drag="0.8"', ""), {})          # nothing floppy: one pass only
    assert calls == [True]
