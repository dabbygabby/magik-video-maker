"""A look drawn as a rich illustration (decision 0055): its prompt lines, references, limits and rig switch."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from reelgen import look_drawing, rig_convert, styles, svgkit
from reelgen.config import ROOT
from reelgen.llm import LLM

RICH_CFG = {"drawing_variant": "rich", "drawing_refs": [], "model_default": "m"}
_VAR = re.compile(r"\{\{[^}]+\}\}")


def test_every_replacement_still_matches_its_prompt_once():
    for name, items in look_drawing.patches("rich").items():
        text = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
        for p in items:
            assert text.count(p["find"]) == 1, f"{name}: the line to replace has changed: {p['find'][:70]!r}"


def test_patches_add_no_variables_and_drop_the_flat_rules():
    for name in look_drawing.patches("rich"):
        text = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
        out = look_drawing.patch_prompt(RICH_CFG, name, text)
        assert set(_VAR.findall(out)) == set(_VAR.findall(text)), name
        assert "flat-vector" not in out and "filter, mask, clipPath" not in out, name
        assert out != text


def test_flat_looks_get_the_prompt_unchanged():
    text = (ROOT / "prompts" / "s4_character_svg.md").read_text(encoding="utf-8")
    assert look_drawing.patch_prompt({}, "s4_character_svg", text) == text
    assert look_drawing.patch_prompt(None, "s4_character_svg", text) == text
    assert look_drawing.patch_prompt(RICH_CFG, "s5_plan", "x") == "x"


def test_a_replacement_whose_line_is_gone_is_appended():
    out = look_drawing.patch_prompt(RICH_CFG, "s4_prop_svg", "A prop prompt rewritten since.\n")
    assert out.startswith("A prop prompt rewritten since.")
    assert "## This look's drawing rules" in out and "Up to 60 KB" in out


def test_render_prompt_uses_the_variant_only_for_a_rich_story(tmp_path):
    flat = LLM({"model_default": "m"}, tmp_path).render_prompt("s4_prop_view_svg", _fill("s4_prop_view_svg"))
    rich = LLM(RICH_CFG, tmp_path).render_prompt("s4_prop_view_svg", _fill("s4_prop_view_svg"))
    assert "flat-vector" in flat and "flat-vector" not in rich and "feTurbulence" in rich
    assert "Under 25 KB" in flat and "Up to 60 KB" in rich


def _fill(name: str) -> dict:
    text = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
    return {v: "X" for v in re.findall(r"\{\{(?!rules:)([a-z_]+)\}\}", text)}


@pytest.fixture
def looks(tmp_path, monkeypatch):
    monkeypatch.setattr(styles, "LIB_LOOKS", tmp_path)
    rich = tmp_path / "inky"
    (rich / "refs").mkdir(parents=True)
    (rich / "refs" / "a.jpg").write_bytes(b"x")
    (rich / "style.json").write_text(json.dumps({"style": {"drawing": "rich", "hose": False}}))
    (rich / "look.json").write_text(json.dumps({"refs": ["refs/a.jpg", "refs/missing.jpg"]}))
    flat = tmp_path / "flat"
    flat.mkdir()
    (flat / "style.json").write_text(json.dumps({"style": {"cartoon": 0.4}}))
    return tmp_path


def test_apply_puts_the_look_in_the_config(looks):
    cfg = {"a": 1}
    out = look_drawing.apply(cfg, "inky")
    assert out["drawing_variant"] == "rich" and out["hose_rig"] is False
    assert out["framing_zoom_max"] == look_drawing.RICH_ZOOM_MAX
    assert look_drawing.apply({"framing_zoom_max": 9}, "inky")["framing_zoom_max"] == 9
    assert out["drawing_refs"] == [str(looks / "inky" / "refs" / "a.jpg")]
    assert look_drawing.apply(cfg, "flat") is cfg
    assert look_drawing.apply(cfg, None) is cfg and look_drawing.apply(cfg, "nope") is cfg
    assert look_drawing.apply_bible(cfg, {"style": {"direction": "inky"}})["drawing_variant"] == "rich"
    assert look_drawing.apply_bible(cfg, {"style": {"direction": "flat"}}) is cfg
    assert not look_drawing.hose_allowed(out) and look_drawing.hose_allowed(cfg)


def test_drawing_calls_get_more_room_and_the_references(looks):
    cfg = look_drawing.apply({}, "inky")
    assert look_drawing.call_overrides(cfg, "s4_set_angle", "medium", 32000) == ("high", 64000)
    assert look_drawing.call_overrides(cfg, "s4_set_angle", "max", 80000) == ("max", 80000)
    assert look_drawing.call_overrides(cfg, "s5_plan", "low", 8000) == ("low", 8000)
    assert look_drawing.call_overrides({}, "s4_set_angle", "medium", 32000) == ("medium", 32000)
    assert [p.name for p in look_drawing.ref_images(cfg, "s4_character_svg")] == ["a.jpg"]
    assert look_drawing.ref_images(cfg, "s4_view_svg") == []      # drawn from the character's own drawing
    assert look_drawing.ref_images({}, "s4_character_svg") == []


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304"><defs>{defs}</defs>'
       '<g id="sky"><rect width="1296" height="900" fill="#123"{attr}/></g><g id="far"><rect width="9" height="9"/></g>'
       '<g id="mid"><rect width="9" height="9"/></g><g id="ground" data-ground-y="1500"><rect y="1500" width="9" '
       'height="9"/></g><g id="fg-left"/><g id="fg-right"/></svg>')


def test_rich_limits_allow_effects_and_bigger_files():
    fx = SVG.format(defs='<filter id="g"><feTurbulence baseFrequency="0.8"/><feColorMatrix type="saturate" '
                         'values="0"/></filter><clipPath id="c"><rect width="5" height="5"/></clipPath>',
                    attr=' filter="url(#g)" clip-path="url(#c)"')
    assert any("<filter> is not allowed" in p for p in svgkit.validate_set_svg(fx))
    assert svgkit.validate_set_svg(fx, limits=svgkit.RICH) == []
    big = SVG.format(defs="", attr="").replace("</svg>", f'<!--{"x" * 60_000}--></svg>')
    assert any("bytes" in p for p in svgkit.validate_set_svg(big))
    assert not any("bytes" in p for p in svgkit.validate_set_svg(big, limits=svgkit.RICH))
    image = SVG.format(defs='<filter id="g"><feImage href="#sky"/></filter>', attr="")
    assert any("<feImage> is not allowed" in p for p in svgkit.validate_set_svg(image, limits=svgkit.RICH))
    assert look_drawing.limits(RICH_CFG) is svgkit.RICH and look_drawing.limits({}) is svgkit.FLAT


def test_hoist_defs_moves_effects_to_one_root_defs():
    t = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><linearGradient id="a"><stop/>'
         '</linearGradient></defs><g id="x"><defs><filter id="f"><feGaussianBlur stdDeviation="1"/></filter></defs>'
         '<clipPath id="c"><rect width="5" height="5"/></clipPath><rect fill="url(#a)" filter="url(#f)" '
         'clip-path="url(#c)" width="9" height="9"/></g></svg>')
    out, notes = svgkit.hoist_defs(t)
    assert len(notes) == 2 and out.count("<defs>") == 1
    assert re.match(r'<svg[^>]*><defs><linearGradient id="a">.*<filter id="f">.*<clipPath id="c">.*</defs><g id="x">'
                    r'<rect ', out)
    assert svgkit.hoist_defs(out) == (out, [])
    plain = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><g><rect width="1" height="1"/></g></svg>'
    assert svgkit.hoist_defs(plain) == (plain, [])


def test_a_look_without_the_hose_rig_gets_none():
    res = rig_convert.convert("<svg/>", {"hose_rig": False}, cid="x")
    assert res["ok"] is False and res["rig"] is None and "rubber-hose" in res["problems"][0]
    assert rig_convert.report_of(res)["ok"] is False


def test_the_shipped_look_is_rich():
    look = ROOT / "library" / "looks" / "ink_horror"
    if not (look / "style.json").is_file():
        pytest.skip("the library is not in this checkout")
    assert look_drawing.variant_of("ink_horror") == "rich"
    assert styles.usable("ink_horror")
    assert Path(look_drawing.refs_of("ink_horror")[0]).is_file()
