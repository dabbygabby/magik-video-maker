import re
import struct
from pathlib import Path

import pytest

from reelgen import svgkit
from reelgen.svgkit import inline_svg, parts_info, prefix_ids, validate_svg

FIX = Path(__file__).parent / "fixtures" / "sample_character.svg"
SVG = FIX.read_text()


def problems(text):
    return validate_svg(text)


def has(probs, *needles):
    return any(all(n in p for n in needles) for p in probs)


def test_fixture_valid():
    assert problems(SVG) == []
    assert 2000 < len(SVG.encode()) < 8000


def test_not_xml():
    assert has(problems("<svg><g></svg>"), "XML")


def test_missing_part():
    t = SVG.replace('id="eyes"', 'id="oops"')
    probs = problems(t)
    assert has(probs, "missing", '"eyes"')


def test_wrong_viewbox_and_width():
    assert has(problems(SVG.replace('viewBox="0 0 600 900"', 'viewBox="0 0 500 900"')), "viewBox")
    assert problems(SVG.replace('viewBox="0 0 600 900"', 'viewBox="0,0, 600 900"')) == []
    assert has(problems(SVG.replace("<svg ", '<svg width="600" ', 1)), "width")


def test_wrong_namespace():
    assert has(problems(SVG.replace('xmlns="http://www.w3.org/2000/svg"', "")), "root")


def test_disallowed_tags_and_attrs():
    assert has(problems(SVG.replace("</defs>", "</defs><text>hi</text>")), "<text>")
    assert has(problems(SVG.replace("<defs>", "<style>a{}</style><defs>")), "<style>")
    assert has(problems(SVG.replace('<g id="brows"', '<g class="x" id="brows"')), "class")
    assert has(problems(SVG.replace('<g id="brows"', '<g onclick="x()" id="brows"')), "onclick")
    assert has(problems(SVG.replace("</defs>", '</defs><use href="http://x.com/a.svg#b"/>')), "href")


def test_url_to_missing_id():
    assert has(problems(SVG.replace("url(#glow)", "url(#nope)")), "url(#nope)")
    assert has(problems(SVG.replace("url(#glow)", "url(http://x/y.png)")), "url(")


def test_duplicate_id():
    probs = problems(SVG.replace('<g id="moustache">', '<g id="brows">'))
    assert has(probs, "unique")


def test_mouth_visibility():
    assert has(problems(SVG.replace('id="mouth-half" opacity="0"', 'id="mouth-half" opacity="1"')), "mouth-half")
    assert has(problems(SVG.replace('<g id="mouth-closed">', '<g id="mouth-closed" opacity="0">')), "mouth-closed")


def test_pivots():
    assert has(problems(SVG.replace(' data-pivot="215 365"', "")), "arm-l", "data-pivot")
    assert has(problems(SVG.replace('data-pivot="300 335"', 'data-pivot="300 1335"')), "head", "outside")
    assert has(problems(SVG.replace('data-pivot="300 880"', 'data-pivot="a b"')), "body", "data-pivot")


def test_structure():
    # head moved out of body
    t = SVG.replace('<g id="head"', '</g><g id="head"').replace("</g>\n  </g>\n</svg>", "</g>\n</svg>")
    assert has(problems(t), "#head must be a descendant of #body")
    # eye-l / eye-r not inside #eyes
    t = SVG.replace('<g id="eyes">', '<g id="eyes"><rect width="1" height="1"/></g><g id="eyes-x">', 1)
    assert has(problems(t), "#eye-l", "#eyes")


def test_empty_group_and_oversize():
    t = re.sub(r'(<g id="brows"[^>]*>).*?(</g>)', r"\1\2", SVG, count=1, flags=re.S)
    assert has(problems(t), "#brows", "no drawn shape")
    big = SVG.replace("</defs>", "</defs><path d=\"" + "M0 0 L1 1 " * 5000 + '" fill="#000"/>')
    assert has(problems(big), "bytes")


def test_parts_info():
    info = parts_info(SVG)
    assert info["pivots"]["arm-l"] == [215.0, 365.0]
    assert set(info["pivots"]) == set(svgkit.PIVOT_PARTS)
    assert info["accessories"] == ["moustache"]
    assert info["bytes"] == len(SVG.encode())


def test_prefix_ids_all_reference_forms():
    src = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 600 900">'
           '<defs><linearGradient id="g1"/></defs><g id="a" data-id="keep" data-pivot="1 2" fill="url(#g1)" '
           'stroke="url(\'#g1\')"><use href="#a"/><use xlink:href="#a"/></g></svg>')
    out = prefix_ids(src, "p")
    assert 'id="p-g1"' in out and 'id="p-a"' in out
    assert 'data-id="keep"' in out and 'data-pivot="1 2"' in out
    assert 'fill="url(#p-g1)"' in out and "url('#p-g1')" in out
    assert 'href="#p-a"' in out and 'xlink:href="#p-a"' in out
    assert out.replace("p-", "") == src


def test_inline_svg():
    src = '<?xml version="1.0"?>\n<!DOCTYPE svg>\n' + SVG
    out = inline_svg(src, "zed", width=300, height="450", class_="char", style="position:absolute")
    assert not out.startswith("<?xml") and "DOCTYPE" not in out
    root = out[: out.index(">") + 1]
    assert 'width="300"' in root and 'height="450"' in root and 'class="char"' in root and "position:absolute" in root
    assert root.count("width=") == 1
    assert 'id="zed-body"' in out and "url(#zed-glow)" in out
    inline_svg(SVG.replace("<svg ", '<svg width="1" ', 1), "q", width=5).count('width="')


@pytest.mark.render
def test_render_measure_and_previews(tmp_path):
    from reelgen import preview
    from reelgen.config import load_config

    cfg = load_config()
    svgs = {"papa": SVG, "beta": SVG}
    m = preview.measure_svgs(cfg, svgs)
    assert set(m) == {"papa", "beta"}
    for r in m.values():
        assert preview.geometry_problems(r) == []
        assert r["bbox"][3] > 630
    bible = {"style": {"ground": "#1a110b"},
             "characters": [{"id": "papa", "name": "Papa", "role": "father", "scale": 1.0},
                            {"id": "beta", "name": "Beta", "role": "son", "scale": 0.75}]}
    out = preview.render_previews(cfg, bible, svgs, tmp_path)
    assert set(out) == {"papa", "beta", "lineup"}
    for p in out.values():
        head = p.read_bytes()[:24]
        assert head[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", head[16:24]) == (1080, 1920)


LYING = SVG.replace('viewBox="0 0 600 900"', 'viewBox="0 0 900 600"').replace(
    'data-pivot="300 880"', 'data-pivot="450 560"')


def test_validate_custom_viewbox():
    assert validate_svg(LYING, viewbox=(900, 600)) == []
    # a 900x600 drawing is rejected by the default 600x900 check, and vice versa
    assert has(problems(LYING), "viewBox", "0 0 600 900")
    assert has(validate_svg(SVG, viewbox=(900, 600)), "viewBox", "0 0 900 600")
    assert has(validate_svg(LYING.replace('viewBox="0 0 900 600"', 'viewBox="0 0 900 700"'), viewbox=(900, 600)), "viewBox")
    # pivot inside 600x900 but outside 900x600
    bad = LYING.replace('data-pivot="215 365"', 'data-pivot="215 700"')
    assert has(validate_svg(bad, viewbox=(900, 600)), "arm-l", "outside", "0 0 900 600")


def test_geometry_min_fill_per_dimension():
    from reelgen.preview import geometry_problems

    parts = {p: [10, 10, 20, 20] for p in svgkit.REQUIRED_PARTS}
    parts["head"] = [10, 5, 20, 20]
    m = {"bbox": [100, 100, 600, 300], "parts": parts, "pivots": {}}
    # wide figure on a 900x600 canvas: 600 px wide is 0.667 >= 0.65
    assert geometry_problems(m, viewbox=(900, 600), min_fill=("w", 0.65)) == []
    probs = geometry_problems(m, viewbox=(900, 600), min_fill=("w", 0.70))
    assert has(probs, "wide", "630")
    # the default (standing) check is on height: 300 < 630
    assert has(geometry_problems({**m, "bbox": [10, 10, 100, 300]}), "tall", "630")
    # outside the given viewBox (not the default one)
    out = geometry_problems({**m, "bbox": [500, 100, 600, 300]}, viewbox=(900, 600), min_fill=("w", 0.5))
    assert has(out, "outside", "900x600")
    assert geometry_problems({**m, "bbox": [500, 100, 600, 300]}, viewbox=(1200, 600), min_fill=("w", 0.5)) == []


def test_measure_svgs_sizes_each_svg_to_its_viewbox(monkeypatch):
    from reelgen import preview

    seen = {}

    def fake(cfg, page, **kw):
        seen["html"] = page.read_text()
        return '<pre id="out">{"a": {"bbox": [0,0,1,1], "parts": {}}, "b": {"bbox": [0,0,1,1], "parts": {}}}</pre>'

    monkeypatch.setattr(preview, "_run_chrome", fake)
    preview.measure_svgs({}, {"a": SVG, "b": LYING}, {"b": (900, 600)})
    h = seen["html"]
    tag_a = re.search(r'<svg[^>]*data-char="a"[^>]*>', h).group(0)
    tag_b = re.search(r'<svg[^>]*data-char="b"[^>]*>', h).group(0)
    assert 'width="600"' in tag_a and 'height="900"' in tag_a
    assert 'width="900"' in tag_b and 'height="600"' in tag_b
