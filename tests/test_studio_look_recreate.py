"""Looks v2 phase 1: analyse, regions, whole and detail rounds, critique, view, approve, routes (LLM and renderer faked)."""
from __future__ import annotations

import base64
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from reelgen import preview
from reelgen.llm import LLM
from reelgen.studio import library, look_recreate as lr, looks, server, tasks
from reelgen.studio.schemas import LookImage, NewLookRequest

from test_studio_looks import task_for
from test_studio_stories import env  # noqa: F401  (fixture)

CFG = {"model_default": "m", "look_recreate_rounds": 4, "look_recreate_target": 8.5, "look_detail_tries": 2,
       "look_detail_target": 8.5, "look_body_region": False}   # the flows below use two parts; body has its own tests
BODY_CFG = {**CFG, "look_body_region": True}
H = 1262   # the art crop is 600 x 701 -> canvas 1080 x 1262


def svg(h: int = H, face: str = "#a55") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 {h}"><defs><radialGradient id="g"><stop offset="0" '
            'stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient><clipPath id="c"><rect width="10" '
            f'height="10"/></clipPath></defs><g id="bg"><rect width="1080" height="{h}" fill="url(#g)"/></g>'
            f'<g id="subject"><circle cx="540" cy="300" r="50" fill="#333" clip-path="url(#c)"/>'
            f'<g id="r-face"><circle cx="540" cy="600" r="200" fill="{face}"/></g></g>'
            '<g id="title"><g id="r-title"><text x="540" y="200" text-anchor="middle" font-family="ReelTitle">HELLO'
            '</text></g></g></svg>')


SVG = svg()


def png(w: int = 600, h: int = 1000, color=(200, 80, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def req(n_images: int = 2) -> NewLookRequest:
    imgs = [LookImage(filename=f"a{i}.png", content_base64=base64.b64encode(png(600, 1000 + i)).decode())
            for i in range(n_images)]
    return NewLookRequest(name="Neon Night", description="Neon nights with glowing faces.", images=imgs)


def analysis(count: int = 2) -> dict:
    return {"summary": "Glowing neon faces.",
            "layers": [{"name": n, "findings": [f"{n} finding"]} for n in lr.ANALYSIS_LAYERS],
            "absent": ["no outlines", "no texture"],
            "fonts": [{"role": "accent", "family": "Playfair Display", "weight": 700, "italic": True, "like": "a calligraphic italic"},
                      {"role": "label", "family": "No Such Family", "weight": 400, "italic": False, "like": "a mono"}],
            "palette": ["#101020", "#ff44aa", "#44ffee"],
            "pick": {"index": 2, "why": "Shows face and title.", "art_box": [0, 0.1, 1, 0.8], "ignore": "like icons",
                     "must_capture": ["Head fills 60% of the width", "Cyan rim light", "Title at 15%"]}}


def regions_answer() -> dict:
    return {"overlays": [[0, 0, 120, 80]], "measurements": ["Head: box x 300-800, y 400-900, tilted 8°"],
            "regions": [{"id": "face", "what": "The head.", "box": [300, 400, 800, 900], "parts": ["head", "mouth"]},
                        {"id": "title", "what": "The title.", "box": [100, 100, 980, 300], "parts": ["line 1"]}]}


def checklist(ok: bool = True) -> list[dict]:
    return [{"item": i, "ok": ok or i != "sharp_corners", "note": f"{i} note"} for i in lr.CHECK_ITEMS]


def critique(overall: float, first: str = "Head is too small by 40%", framing: float | None = None) -> dict:
    scores = [{"layer": n, "score": (8.0 if framing is None else framing) if n == "framing" else overall,
               "note": f"{n} note"} for n in lr.CRITIQUE_LAYERS]
    return {"checklist": checklist(), "scores": scores, "overall": overall, "differences": [first, "second"],
            "keep": ["palette"], "verdict": "match" if overall >= 8.5 else "close"}


@pytest.fixture()
def rig(env, monkeypatch):  # noqa: F811
    seen: dict = {"asks": [], "overalls": [], "framing": [], "scores": {}, "fail_critique": False,
                  "detail_fail": set(), "check_fail": set(), "counter": 0, "sheets": 0}

    monkeypatch.setattr(lr.gfonts, "install", lambda *a, **k: None)   # never the network; one test fakes a hit

    def ask(self, name, variables, **kw):
        seen["asks"].append((name, variables, kw))
        LLM.render_prompt(None, name, variables)   # every {{var}} must be passed
        if name == "studio_look_analyse":
            ans = analysis()
            kw["validate"](ans)
            return ans
        if name == "studio_look_regions":
            ans = regions_answer()
            kw["validate"](ans)
            return ans
        if name == "studio_look_recreate":
            out = {"svg": svg(variables["canvas_h"]), "notes": f"drew round {variables['round']}"}
            kw["validate"](out)
            return out
        if name == "studio_look_detail_check":
            rid = variables["region_id"]
            if rid in seen["check_fail"]:
                raise RuntimeError("check boom")
            queue = seen["scores"].setdefault(rid, [])
            score = queue.pop(0) if queue else 9.0
            out = {"checklist": checklist(score >= 8.5), "score": score,
                   "differences": [] if score >= 8.5 else [f"fix {rid} mouth"], "verdict": "close"}
            kw["validate"](out)
            return out
        if name == "studio_look_detail":
            rid = variables["region_id"]
            if rid in seen["detail_fail"]:
                raise RuntimeError("detail boom")
            seen["counter"] += 1
            ids = [g.strip("`") for g in variables["group_ids"].split(", ")]
            out = {"fragments": [{"id": g, "svg": f'<g id="{g}"><circle cx="540" cy="600" r="{200 + seen["counter"]}" '
                                                  f'fill="#00{seen["counter"]:02d}ff"/></g>'} for g in ids],
                   "notes": f"redrew {rid}"}
            kw["validate"](out)
            return out
        if name == "studio_look_critique":
            if seen["fail_critique"]:
                raise RuntimeError("boom")
            fr = seen["framing"].pop(0) if seen["framing"] else None
            out = critique(seen["overalls"].pop(0), framing=fr)
            kw["validate"](out)
            return out
        raise AssertionError(name)

    def sheets(cfg, bible, pages, out_dir, extra_css="", fonts=None):
        seen["fonts"], seen["css"], seen["pages"] = fonts, extra_css, pages
        seen["sheets"] += 1
        out = {}
        for n in pages:
            p = Path(out_dir) / f"{n}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(png(1080, 1920, (30, 30, 60)))
            out[n] = p
        return out

    monkeypatch.setattr(LLM, "ask", ask)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(preview, "render_html_sheets", sheets)
    return seen


def new_look(env_) -> str:
    return task_for(looks.create_look(req()))["params"]["look_id"]


def run(lid: str, note=None, cfg=CFG) -> list[str]:
    steps: list[str] = []
    out = lr.recreate_look({"id": "t1", "params": {"look_id": lid, "note": note}}, cfg, steps.append)
    assert out == {"kind": "looks", "id": lid}
    return steps


def asks(rig, name):
    return [a for a in rig["asks"] if a[0] == name]


def rdir(env_, lid) -> Path:
    return env_ / "library/looks" / lid / "recreation"


def rjson(env_, lid, n) -> dict:
    return json.loads((rdir(env_, lid) / f"round_{n}.json").read_text())


def group(svg_text: str, gid: str) -> str:
    root = ET.fromstring(svg_text)
    return lr._plain(next(e for e in root.iter() if e.get("id") == gid))


# --------------------------------------------------------------------------- the flow


def test_first_run_is_whole_then_detail_and_stops_at_target(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0, 9.5]
    rig["scores"] = {"face": [6.0, 9.0], "title": [6.0, 9.0]}
    steps = run(lid)
    d = env / "library/looks" / lid
    assert len(asks(rig, "studio_look_analyse")) == 1 and len(asks(rig, "studio_look_regions")) == 1
    assert len(asks(rig, "studio_look_recreate")) == 1
    assert sorted(a[1]["region_id"] for a in asks(rig, "studio_look_detail")) == ["face", "title"]
    assert [(r["n"], r["kind"]) for r in (rjson(env, lid, 1), rjson(env, lid, 2))] == [(1, "whole"), (2, "detail")]
    assert not (rdir(env, lid) / "round_3.json").exists()   # round 2 reached 9.0 >= 8.5
    an = json.loads((d / "analysis.json").read_text())
    assert an["v"] == 2 and an["canvas_h"] == H and len(an["regions"]) == 2 and an["overlays"] == [[0, 0, 120, 80]]
    assert Image.open(rdir(env, lid) / "reference.png").size == (600, round(0.7 * 1001))
    assert Image.open(rdir(env, lid) / "reference_fit.png").size == (1080, H)
    assert Image.open(rdir(env, lid) / "reference_grid.png").size == (1080, H)
    for f in ("round_1.svg", "round_1.png", "round_1_compare.png", "round_1_diff.png", "round_2_face_ref.png",
              "round_2_face_ours.png", "round_2_title_ref.png", "round_2_diff.png"):
        assert (rdir(env, lid) / f).is_file(), f
    assert Image.open(rdir(env, lid) / "round_1.png").size == (1080, H)
    assert Image.open(rdir(env, lid) / "round_2_compare.png").size[1] == 1280
    assert rjson(env, lid, 2)["critique"]["overall"] == 9.0 and rjson(env, lid, 2)["critique"]["checklist"]
    assert [r["id"] for r in rjson(env, lid, 2)["regions"]] == ["face", "title"]
    assert steps[:2] == ["Studying your screenshots", "Measuring the picked screenshot"]
    assert "Recreating the screenshot (round 1)" in steps and "Refining face, title in close-up (round 2)" in steps
    assert "Rendering round 2" in steps and "Comparing round 2 with the original" in steps and steps[-1] == "Done"
    assert {f.name for f in rig["fonts"]} == {p.name for p in lr.font_files()}
    assert "ReelTitle" in rig["css"] and "assets/fonts/Caveat.ttf" in rig["css"]
    assert 'preserveAspectRatio="xMidYMid meet"' in next(iter(rig["pages"].values()))
    # the critique gets the reference, the render and the heat map, plus measured text
    crit_ask = asks(rig, "studio_look_critique")[0]
    assert [p.name for p in crit_ask[2]["images"]] == ["reference_fit.png", "round_1.png", "round_1_diff.png"]
    assert crit_ask[1]["measured"] and "heat map" in crit_ask[1]["diff_note"]
    wh = asks(rig, "studio_look_recreate")[0]
    assert [p.name for p in wh[2]["images"]] == ["reference_fit.png", "reference_grid.png"]
    assert wh[1]["images_note"] == "1: the reference. 2: the same reference with a measuring grid in canvas units."
    assert "`r-face`" in wh[1]["regions"] and "Area 300-800, 400-900" in wh[1]["regions"]
    assert "**Line**" in wh[1]["rules"] and "- no outlines" in wh[1]["absent"] and "- Head: box" in wh[1]["measurements"]
    assert wh[1]["must_capture"].startswith("1. Head fills")


def test_detail_replaces_only_region_groups(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0]
    rig["scores"] = {"face": [6.0, 9.0], "title": [9.0]}   # the title is already good: untouched
    run(lid)
    r1 = (rdir(env, lid) / "round_1.svg").read_text()
    r2 = (rdir(env, lid) / "round_2.svg").read_text()
    assert lr.region_groups(r2, "face") != lr.region_groups(r1, "face") and "#00" in r2
    for gid in ("bg", "subject", "r-title"):
        if gid != "subject":
            assert group(r2, gid) == group(r1, gid)
    # the circle outside r-face, inside subject, is unchanged
    assert '<circle cx="540" cy="300" r="50" fill="#333" clip-path="url(#c)" />' in r2
    assert "ns0:" not in r2 and 'viewBox="0 0 1080 1262"' in r2
    assert lr.check_recreation_svg(r2, H, ["face", "title"]) == []
    # the title was at target with no creator note: no close-up try at all
    assert [a[1]["region_id"] for a in asks(rig, "studio_look_detail")] == ["face"]
    rec = {r["id"]: r for r in rjson(env, lid, 2)["regions"]}
    assert rec["face"]["before"] == 6.0 and rec["face"]["score"] == 9.0 and rec["title"]["score"] == 9.0


def test_detail_prompt_has_issues_and_current_groups(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0]
    rig["scores"] = {"face": [6.0, 9.0], "title": [9.0]}
    run(lid)
    v = asks(rig, "studio_look_detail")[0][1]
    assert v["issues"].startswith("1. sharp_corners:") and "fix face mouth" in v["issues"]
    assert v["group_ids"] == "`r-face`" and v["current"].startswith('<g id="r-face">') and "xmlns" not in v["current"]
    assert v["box"] == "x 260-840, y 360-940" and v["parts"] == "head, mouth" and v["note"] == ""
    kw = asks(rig, "studio_look_detail")[0][2]
    assert [p.name for p in kw["images"]] == ["ref.png", "ours.png"] and kw["max_tokens"] == 24000
    chk = next(a for a in asks(rig, "studio_look_detail_check") if a[1]["region_id"] == "face")
    assert chk[2]["max_tokens"] == 6000 and chk[2]["effort"] == "medium" and chk[2]["retries"] == 1


def test_low_scoring_try_is_discarded_best_version_wins(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0]
    rig["scores"] = {"face": [8.0, 5.0, 6.0], "title": [9.0]}
    run(lid)
    r1 = (rdir(env, lid) / "round_1.svg").read_text()
    r2 = (rdir(env, lid) / "round_2.svg").read_text()
    assert len(asks(rig, "studio_look_detail")) == 2   # both tries ran, neither beat the baseline 8.0
    assert lr.region_groups(r2, "face") == lr.region_groups(r1, "face")
    face = {r["id"]: r for r in rjson(env, lid, 2)["regions"]}["face"]
    assert face["before"] == 8.0 and face["score"] == 8.0
    # the second try started from the same (best) groups
    assert asks(rig, "studio_look_detail")[1][1]["current"] == asks(rig, "studio_look_detail")[0][1]["current"]


def test_failing_region_keeps_groups_and_round_completes(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0]
    rig["scores"] = {"face": [6.0, 9.0], "title": [6.0]}
    rig["detail_fail"] = {"title"}
    run(lid)
    r1 = (rdir(env, lid) / "round_1.svg").read_text()
    r2 = (rdir(env, lid) / "round_2.svg").read_text()
    assert lr.region_groups(r2, "title") == lr.region_groups(r1, "title")
    assert lr.region_groups(r2, "face") != lr.region_groups(r1, "face")
    rec = {r["id"]: r for r in rjson(env, lid, 2)["regions"]}
    assert rec["title"]["score"] is None and "failed" in rec["title"]["differences"][0] and "detail boom" in rec["title"]["differences"][0]
    assert rec["face"]["score"] == 9.0 and rjson(env, lid, 2)["critique"]["overall"] == 9.0


def test_failing_baseline_check_keeps_groups(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0]
    rig["check_fail"] = {"face"}
    run(lid)
    rec = {r["id"]: r for r in rjson(env, lid, 2)["regions"]}
    assert rec["face"]["score"] is None and "check failed" in rec["face"]["differences"][0]
    assert [a[1]["region_id"] for a in asks(rig, "studio_look_detail")] == []   # title already scores 9.0 by default
    assert (rdir(env, lid) / "round_2_face_ours.png").is_file()


def test_weak_regions_only_third_round(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 7.0, 9.0]
    rig["scores"] = {"face": [6.0, 9.0], "title": [6.0, 7.0, 7.5]}
    run(lid)
    assert [r["id"] for r in rjson(env, lid, 3)["regions"]] == ["title"]
    assert rjson(env, lid, 3)["kind"] == "detail"
    details = [a[1]["region_id"] for a in asks(rig, "studio_look_detail")]
    assert sorted(details) == ["face", "title", "title", "title"]
    # round 3's baseline for the title is round 2's stored score: no new baseline check, only the try's check
    checks = [a[1]["region_id"] for a in asks(rig, "studio_look_detail_check")]
    assert sorted(checks) == ["face", "face", "title", "title", "title", "title"]
    assert rjson(env, lid, 3)["regions"][0]["before"] == 7.5
    assert not (rdir(env, lid) / "round_4.json").exists()


def test_stops_when_every_region_is_good_even_if_overall_is_low(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 7.0, 7.0]
    run(lid)   # all close-up scores default to 9.0
    assert (rdir(env, lid) / "round_2.json").exists() and not (rdir(env, lid) / "round_3.json").exists()


def test_weak_framing_triggers_whole_revision_first(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [5.0, 6.0, 9.0]
    rig["framing"] = [5.0, 8.0]
    run(lid, note="make the eyes bigger")
    assert [rjson(env, lid, n)["kind"] for n in (1, 2, 3)] == ["whole", "whole", "detail"]
    r1, r2 = [a[1] for a in asks(rig, "studio_look_recreate")]
    imgs = [[p.name for p in a[2]["images"]] for a in asks(rig, "studio_look_recreate")]
    assert imgs[1] == ["reference_fit.png", "reference_grid.png", "round_1.png"]
    assert r2["images_note"].endswith("3: the render of your previous attempt.")
    assert "## The creator's note" in r1["revision"] and "make the eyes bigger" in r1["revision"]
    assert "revision of your round 1" in r2["revision"] and "5/10" in r2["revision"]
    assert "1. Head is too small" in r2["revision"] and "- palette" in r2["revision"]
    assert "make the eyes bigger" in r2["revision"]   # the note rides along on every round of the run
    # the whole revision sits on top of the previous svg; detail then starts from round 2
    assert asks(rig, "studio_look_detail")[0][1]["note"].startswith("## The creator's note")


def test_runs_at_most_look_recreate_rounds(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [5.0, 6.0, 7.0, 7.5, 8.0]
    rig["scores"] = {"face": [5.0, 6.0, 6.0, 6.0, 6.0, 6.0], "title": [5.0, 6.0, 6.0, 6.0, 6.0, 6.0]}
    run(lid)
    assert len(list(rdir(env, lid).glob("round_*.json"))) == 4


def test_later_run_is_one_detail_round_with_note_in_every_region(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 9.0, 7.0]
    run(lid)
    before = len(asks(rig, "studio_look_detail"))
    run(lid, note="rim light thicker")
    assert len(asks(rig, "studio_look_analyse")) == 1 and len(asks(rig, "studio_look_regions")) == 1
    assert len(asks(rig, "studio_look_recreate")) == 1
    new = asks(rig, "studio_look_detail")[before:]
    assert sorted(a[1]["region_id"] for a in new) == ["face", "title"]   # one try each despite the 9.0 baselines
    assert all("rim light thicker" in a[1]["note"] and "Apply it where it concerns this part." in a[1]["note"] for a in new)
    rec = rjson(env, lid, 3)
    assert rec["kind"] == "detail" and rec["note"] == "rim light thicker" and rjson(env, lid, 2)["note"] is None
    assert not (rdir(env, lid) / "round_4.json").exists()


def test_failing_critique_stops_and_keeps_round(env, rig) -> None:
    lid = new_look(env)
    rig["fail_critique"] = True
    run(lid)
    assert len(asks(rig, "studio_look_recreate")) == 1 and not asks(rig, "studio_look_detail")
    view = lr.recreation_view(lid)
    assert len(view.rounds) == 1 and view.rounds[0].overall is None and view.stage == "review"
    assert view.best_round == 1


def test_v1_data_gets_a_fresh_start(env, rig) -> None:
    lid = new_look(env)
    d = env / "library/looks" / lid
    (d / "recreation").mkdir(parents=True)
    (d / "recreation/round_1.json").write_text(json.dumps({"n": 1, "notes": "", "note": None, "critique": None}))
    (d / "recreation/state.json").write_text(json.dumps({"approved_round": 1}))
    (d / "recreation_v1").mkdir()
    (d / "recreation_v1/stale.txt").write_text("old")
    (d / "analysis.json").write_text(json.dumps({"summary": "old", "layers": [], "palette": ["#000000"]}))
    rig["overalls"] = [9.0]
    run(lid)
    assert (d / "recreation_v1/round_1.json").is_file() and not (d / "recreation_v1/stale.txt").exists()
    assert json.loads((d / "analysis.json").read_text())["v"] == 2 and len(asks(rig, "studio_look_analyse")) == 1
    assert not (d / "recreation/state.json").exists()
    assert (d / "recreation/round_1.svg").is_file()
    assert lr.recreation_view(lid).stage == "review"


# --------------------------------------------------------------------------- validators and surgery


def test_svg_checks() -> None:
    assert lr.check_recreation_svg(SVG, H) == []
    bad = SVG.replace("</g></svg>", '</g><image href="x.png"/></svg>')
    assert any("image" in p for p in lr.check_recreation_svg(bad, H))
    assert any("viewBox" in p for p in lr.check_recreation_svg(SVG, 1920))   # canvas height must match
    assert any("viewBox" in p for p in lr.check_recreation_svg(SVG.replace("0 0 1080 1262", "0 0 600 900"), H))
    assert any("filter" in p for p in lr.check_recreation_svg(SVG.replace("<defs>", '<defs><filter id="f"/>'), H))
    assert any("subject" in p for p in lr.check_recreation_svg(SVG.replace('id="subject"', 'id="hero"'), H))
    assert any("class" in p for p in lr.check_recreation_svg(SVG.replace("<circle ", '<circle class="a" '), H))
    assert any("onclick" in p for p in lr.check_recreation_svg(SVG.replace("<circle ", '<circle onclick="x" '), H))
    assert any("external" in p for p in lr.check_recreation_svg(SVG.replace("url(#g)", "url(http://x.com/a)"), H))
    assert any("XML" in p for p in lr.check_recreation_svg("<svg", H))
    assert any("KB" in p for p in lr.check_recreation_svg(SVG.replace("</g></svg>", "<!-- " + "x" * 90000 + " --></g></svg>"), H))
    # regions: every region needs its group
    assert lr.check_recreation_svg(SVG, H, ["face", "title"]) == []
    probs = lr.check_recreation_svg(SVG.replace('id="r-face"', 'id="face"'), H, ["face", "title"])
    assert len(probs) == 1 and "r-face" in probs[0]
    assert lr.check_recreation_svg(SVG.replace('id="r-title"', 'id="r-title-b"'), H, ["title"]) != []


def test_check_fragment() -> None:
    ok = '<g id="r-face"><path d="M0 0"/><linearGradient id="rc-face-a"><stop offset="0"/></linearGradient></g>'
    assert lr.check_fragment(ok, "r-face", "face") == []
    assert any("r-face" in p for p in lr.check_fragment('<g id="r-title"/>', "r-face", "face"))
    assert any("<g" in p for p in lr.check_fragment('<svg xmlns="http://www.w3.org/2000/svg"/>', "r-face", "face"))
    assert any("not valid" in p for p in lr.check_fragment('<g id="r-face">', "r-face", "face"))
    assert any("filter" in p for p in lr.check_fragment('<g id="r-face"><filter id="f"/></g>', "r-face", "face"))
    assert any("image" in p for p in lr.check_fragment('<g id="r-face"><image/></g>', "r-face", "face"))
    assert any("rc-face-" in p for p in lr.check_fragment('<g id="r-face"><clipPath id="c"/></g>', "r-face", "face"))
    assert any("KB" in p for p in lr.check_fragment('<g id="r-face"><text>' + "x" * 25000 + "</text></g>", "r-face", "face"))
    assert any("class" in p for p in lr.check_fragment('<g id="r-face" class="a"/>', "r-face", "face"))


def test_region_groups_and_splice_round_trip() -> None:
    s = SVG.replace('</g></g><g id="title">', '</g><g id="r-face-b"><rect width="5" height="5"/></g></g><g id="title">')
    groups = lr.region_groups(s, "face")
    assert list(groups) == ["r-face", "r-face-b"] and all("xmlns" not in g for g in groups.values())
    assert list(lr.region_groups(s, "title")) == ["r-title"] and lr.region_groups(s, "hands") == {}
    # a nested r-face-eyes group belongs to its outer r-face group, not a group of its own
    nested = s.replace('fill="#a55"/>', 'fill="#a55"/><g id="r-face-eyes"/>')
    assert list(lr.region_groups(nested, "face")) == ["r-face", "r-face-b"]
    out = lr.splice(s, {"r-face": '<g id="r-face"><rect width="9" height="9"/></g>',
                        "r-title": '<g id="r-title"><text x="1" y="2">NEW &amp; OLD</text></g>'})
    assert "ns0:" not in out and 'viewBox="0 0 1080 1262"' in out and out.startswith("<svg xmlns=")
    root = ET.fromstring(out)
    assert [c.get("id") for c in root] == [None, "bg", "subject", "title"]   # order preserved
    assert lr.check_recreation_svg(out, H, ["face", "title"]) == []
    assert "NEW &amp; OLD" in out and "<rect width=\"9\" height=\"9\" />" in out and "r-face-b" in out
    assert lr.region_groups(out, "face")["r-face-b"] == groups["r-face-b"]   # untouched sibling is identical
    with pytest.raises(ValueError, match="r-hands"):
        lr.splice(s, {"r-hands": '<g id="r-hands"/>'})
    with pytest.raises(ValueError):
        lr.splice(s, {"r-face": '<g id="r-face"/><g/>'})


def test_analysis_validation() -> None:
    lr.validate_analysis(analysis(), 2)
    bad = analysis()
    bad["layers"].pop()
    with pytest.raises(ValueError, match="ten"):
        lr.validate_analysis(bad, 2)
    bad = analysis()
    bad["absent"] = []
    with pytest.raises(ValueError, match="absent"):
        lr.validate_analysis(bad, 2)
    bad = analysis()
    bad["pick"]["index"] = 3
    with pytest.raises(ValueError, match="pick.index"):
        lr.validate_analysis(bad, 2)
    bad = analysis()
    bad["pick"]["art_box"] = [0.5, 0, 0.4, 1]
    with pytest.raises(ValueError, match="art_box"):
        lr.validate_analysis(bad, 2)
    bad = analysis()
    bad["pick"]["must_capture"] = ["one"]
    with pytest.raises(ValueError, match="must_capture"):
        lr.validate_analysis(bad, 2)
    bad = analysis()
    bad["palette"] = ["red"]
    with pytest.raises(ValueError, match="palette"):
        lr.validate_analysis(bad, 2)
    lr.validate_critique(critique(7))
    bad = critique(7)
    bad["overall"] = 11
    with pytest.raises(ValueError, match="overall"):
        lr.validate_critique(bad)
    bad = critique(7)
    bad["verdict"] = "great"
    with pytest.raises(ValueError, match="verdict"):
        lr.validate_critique(bad)
    bad = critique(7)
    bad["scores"].pop()
    with pytest.raises(ValueError, match="scores"):
        lr.validate_critique(bad)
    bad = critique(7)
    bad["checklist"].pop()
    with pytest.raises(ValueError, match="checklist"):
        lr.validate_critique(bad)
    bad = critique(7)
    bad["checklist"][0]["ok"] = "yes"
    with pytest.raises(ValueError, match="ok"):
        lr.validate_critique(bad)
    chk = {"checklist": checklist(), "score": 7, "differences": ["x"], "verdict": "close"}
    lr.validate_check(chk)
    with pytest.raises(ValueError, match="score"):
        lr.validate_check({**chk, "score": -1})
    with pytest.raises(ValueError, match="checklist"):
        lr.validate_check({**chk, "checklist": checklist()[::-1]})


def test_regions_validation_clamps_and_rejects() -> None:
    ans = regions_answer()
    ans["regions"][0]["box"] = [-20, 400, 800, 1262 + 30]
    ans["overlays"] = [[-5, 0, 1100, 80]]
    lr.validate_regions(ans, H)   # a little outside: clamped in place
    assert ans["regions"][0]["box"] == [0, 400, 800, 1262] and ans["overlays"] == [[0, 0, 1080, 80]]
    for mutate, msg in [
        (lambda a: a["regions"][0].update(id="Face Part"), "kebab"),
        (lambda a: a["regions"][1].update(id="face"), "twice"),
        (lambda a: a["regions"][1].update(id="face-b"), "share group names"),
        (lambda a: a["regions"].pop(), "2 to 6"),
        (lambda a: a["regions"][0].update(box=[500, 400, 300, 900]), "x0 < x1"),
        (lambda a: a["regions"][0].update(box=[0, 0, 2000, 900]), "outside"),
        (lambda a: a["regions"][0].update(box=[0, 0, 5]), "four numbers"),
        (lambda a: a.update(overlays=[[0, 0, 10, 10]] * 9), "at most 8"),
        (lambda a: a.update(measurements=[]), "measurements"),
    ]:
        bad = regions_answer()
        mutate(bad)
        with pytest.raises(ValueError, match=msg):
            lr.validate_regions(bad, H)
    seven = regions_answer()
    seven["regions"] = [{"id": f"r{i}", "what": "x", "box": [0, 0, 10, 10], "parts": []} for i in range(7)]
    with pytest.raises(ValueError, match="2 to 6"):
        lr.validate_regions(seven, H)
    assert lr.clean_regions(regions_answer(), H)["regions"][1]["id"] == "title"


def test_fonts_variable_with_and_without_baloo(tmp_path: Path, monkeypatch) -> None:
    assert "ReelRound" not in lr.font_prompt() or (lr.FONT_DIR / lr.ROUND_FONT).is_file()
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    monkeypatch.setattr(lr, "FONT_DIR", fonts)
    plain = lr.font_prompt()
    assert 'font-family="ReelTitle"' in plain and 'font-family="ReelGrotesk"' in plain and 'font-family="ReelHand"' in plain
    assert "ReelRound" not in plain and "ReelRound" not in lr.font_css()
    assert [p.name for p in lr.font_files()] == ["Poppins-ExtraBold.ttf", "BricolageGrotesque.ttf", "Caveat.ttf"]
    (fonts / lr.ROUND_FONT).write_bytes(b"x")
    rich = lr.font_prompt()
    assert rich.startswith('`font-family="ReelRound"` (a heavy rounded, bubbly display face; use it for rounded titles)')
    assert "ReelRound" in lr.font_css() and f"assets/fonts/{lr.ROUND_FONT}" in lr.font_css()
    assert lr.font_files()[0].name == lr.ROUND_FONT


# --------------------------------------------------------------------------- view, item, routes


def test_view_best_round_urls_and_approve(env, rig) -> None:
    lid = new_look(env)
    assert lr.recreation_view(lid).stage == "none"
    rig["overalls"] = [7.0, 7.0, 6.0]
    rig["scores"] = {"face": [6.0, 7.0, 7.0], "title": [9.0]}
    run(lid)
    v = lr.recreation_view(lid)
    assert v.stage == "review" and [r.n for r in v.rounds] == [1, 2, 3]
    assert v.best_round == 2   # tie goes to the later round
    assert v.reference.startswith(f"/files/library/looks/{lid}/recreation/reference.png?v=")
    assert v.rounds[0].svg.endswith(tuple("0123456789")) and "round_1.svg?v=" in v.rounds[0].svg
    assert v.summary == "Glowing neon faces." and v.why and len(v.layers) == 10 and len(v.must_capture) == 3
    assert v.absent == ["no outlines", "no texture"]
    assert v.rounds[0].scores[0].layer == "framing" and v.rounds[0].differences[0].startswith("Head")
    r1, r2 = v.rounds[0], v.rounds[1]
    assert r1.kind == "whole" and r1.regions == [] and r1.diff and "round_1_diff.png?v=" in r1.diff
    assert [c.item for c in r1.checklist] == lr.CHECK_ITEMS and r1.checklist[0].ok is True
    assert r2.kind == "detail" and [g.id for g in r2.regions] == ["face", "title"]
    g = r2.regions[0]
    assert "round_2_face_ref.png?v=" in g.reference and "round_2_face_ours.png?v=" in g.ours
    assert g.before == 6.0 and g.score == 7.0 and g.what == "The head." and len(g.checklist) == 7
    a = lr.approve_recreation(lid, 2)
    assert a.stage == "approved" and a.approved_round == 2
    assert json.loads((env / "library/looks" / lid / "recreation/state.json").read_text()) == {"approved_round": 2}
    with pytest.raises(ValueError, match="round 9"):
        lr.approve_recreation(lid, 9)
    with pytest.raises(KeyError):
        lr.recreation_view("nope")
    with pytest.raises(KeyError):
        lr.approve_recreation("nope", 1)
    lr.start_recreation(lid, "again")   # a new round clears the approval
    assert lr.recreation_view(lid).stage == "review"


def test_view_is_tolerant_of_missing_keys(env, rig) -> None:
    lid = new_look(env)
    d = env / "library/looks" / lid / "recreation"
    d.mkdir(parents=True)
    (d / "round_1.svg").write_text(SVG)
    (d / "round_1.png").write_bytes(png(10, 10))
    (d / "round_1.json").write_text(json.dumps({"n": 1, "notes": "x", "note": None, "critique": {
        "scores": [{"layer": "framing", "score": 5, "note": "n"}], "overall": 5, "differences": ["d"], "keep": [],
        "verdict": "off"}}))
    v = lr.recreation_view(lid)
    assert v.rounds[0].kind == "whole" and v.rounds[0].regions == [] and v.rounds[0].diff is None
    assert v.rounds[0].checklist == [] and v.absent == []


def test_start_recreation_errors_and_task(env) -> None:
    lid = new_look(env)
    t = lr.start_recreation(lid, "  push it  ")
    assert t.action == "recreate_look" and t.label == "Recreating a screenshot · Neon Night"
    assert task_for(t)["params"] == {"look_id": lid, "note": "push it"}
    t2 = looks.create_look(NewLookRequest(name="Plain Look", description="No screenshots here, just words."))
    with pytest.raises(ValueError, match="Add screenshots"):
        lr.start_recreation(task_for(t2)["params"]["look_id"], None)
    d = env / "library/looks" / lid
    meta = json.loads((d / "look.json").read_text())
    (d / "look.json").write_text(json.dumps({**meta, "status": "ready"}))
    with pytest.raises(ValueError):
        lr.start_recreation(lid, None)


def test_create_picks_recreate_or_make(env) -> None:
    t = looks.create_look(req())
    assert t.action == "make_look" and t.label == "Making the Neon Night look"   # written first, traced after
    assert tasks.read_raw(t.id)["params"]["then_trace"] is True
    t2 = looks.create_look(NewLookRequest(name="Words Only", description="Only a description of the look."))
    assert t2.action == "make_look"


def test_item_preview_and_gallery_after_run(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [5.0, 7.5, 6.0, 6.5]
    rig["scores"] = {"face": [6.0, 7.0, 7.0, 7.5, 7.5], "title": [6.0, 7.0, 7.0, 7.5, 7.5]}
    run(lid)
    item = library.get_item("looks", lid)
    assert item.status == "draft" and item.summary == "Glowing neon faces."
    assert item.palette == ["#101020", "#ff44aa", "#44ffee"]
    assert item.preview.endswith("/recreation/round_2_compare.png")
    labels = [g.label for g in item.gallery]
    assert labels[:3] == ["Round 2 · 7.5/10", "Round 4 · 6.5/10", "Round 3 · 6/10"] and labels[-2:] == ["Reference 1", "Reference 2"]
    rig["overalls"] = [8.0]
    run(lid)
    labels = [g.label for g in library.get_item("looks", lid).gallery]
    assert labels[0] == "Round 5 · 8/10" and labels.count("Reference 1") == 1 and len(labels) == 7


def test_routes(env, rig) -> None:
    c = TestClient(server.app)
    lid = new_look(env)
    assert c.get(f"/api/library/looks/{lid}/recreation").json()["stage"] == "none"
    assert c.get("/api/library/looks/nope/recreation").status_code == 404
    r = c.post(f"/api/library/looks/{lid}/recreate", json={"note": "bolder"})
    assert r.status_code == 200 and r.json()["action"] == "recreate_look"
    assert c.post(f"/api/library/looks/{lid}/recreation/approve", json={"round": 1}).status_code == 400
    rig["overalls"] = [9.0]
    run(lid)
    ok = c.post(f"/api/library/looks/{lid}/recreation/approve", json={"round": 1})
    assert ok.status_code == 200 and ok.json()["stage"] == "approved"
    body = c.get(f"/api/library/looks/{lid}/recreation").json()
    assert body["rounds"][0]["kind"] == "whole" and body["absent"]
    assert c.post(f"/api/library/looks/{lid}/recreation/approve", json={"round": 0}).status_code == 422


# ----------------------------------------------------------------------------- the body as a part of its own


def test_with_body_adds_the_rest_of_the_subject_once():
    regions = [{"id": "face", "what": "", "box": [0, 0, 10, 10], "parts": []}]
    out = lr.with_body(regions, 2104)
    assert [r["id"] for r in out] == ["face", "body", "backdrop"] and out[1]["box"] == out[2]["box"] == [0.0, 0.0, 1080.0, 2104.0]
    assert lr.with_body(out, 2104) is out
    assert "r-backdrop" not in lr.regions_text(out) and "`r-body`" in lr.regions_text(out)


def test_wrap_body_groups_loose_shapes_in_place():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 2104"><g id="bg"><rect width="5" height="5"/></g>'
           '<g id="subject"><path id="coat" d="M0 0"/><g id="r-face"><circle r="3"/></g>'
           '<path id="sleeve" d="M1 1"/><path id="leg" d="M2 2"/><g id="r-hands"><circle r="2"/></g></g></svg>')
    out = lr.wrap_body(svg)
    assert "ns0:" not in out
    order = re.findall(r'id="([^"]+)"', out)
    assert order == ["bg", "subject", "r-body", "coat", "r-face", "r-body-b", "sleeve", "leg", "r-hands"]
    groups = lr.region_groups(out, "body")
    assert list(groups) == ["r-body", "r-body-b"] and 'id="leg"' in groups["r-body-b"]
    assert lr.check_recreation_svg(out, 2104, ["face", "hands", "body"]) == []
    assert lr.wrap_body(out) == out, "a drawing that has r-body is left alone"
    only_regions = svg.replace('<path id="coat" d="M0 0"/>', "").replace('<path id="sleeve" d="M1 1"/><path id="leg" d="M2 2"/>', "")
    assert lr.wrap_body(only_regions) == only_regions


def test_body_is_refined_too_and_old_drawings_get_wrapped(env, rig) -> None:
    """With the body part on, a drawing made before it existed gets its loose subject shapes grouped as r-body, and
    the next detail round refines body next to the other parts."""
    lid = new_look(env)
    rig["overalls"] = [9.0, 7.0]          # the first run (two parts) stops after round 1
    run(lid)
    assert "r-body" not in (rdir(env, lid) / "round_1.svg").read_text()
    run(lid, note="slimmer coat", cfg=BODY_CFG)
    new = [a[1] for a in asks(rig, "studio_look_detail")]
    assert sorted(v["region_id"] for v in new) == ["backdrop", "body", "face", "title"]
    backdrop = next(v for v in new if v["region_id"] == "backdrop")
    assert backdrop["group_ids"] == "`bg`" and backdrop["current"].startswith('<g id="bg">')
    body = next(v for v in new if v["region_id"] == "body")
    assert body["group_ids"] == "`r-body`" and "x 0-1080" in body["box"] and "slimmer coat" in body["note"]
    out = (rdir(env, lid) / "round_2.svg").read_text()
    assert list(lr.region_groups(out, "body")) == ["r-body"]
    assert [r["id"] for r in rjson(env, lid, 2)["regions"]] == ["face", "title", "body", "backdrop"]
    view = lr.recreation_view(lid)
    assert [r.id for r in view.rounds[1].regions] == ["face", "title", "body", "backdrop"]


def test_whole_round_must_draw_the_body_group(env, rig) -> None:
    lid = new_look(env)
    with pytest.raises(Exception, match="r-body"):
        run(lid, cfg=BODY_CFG)            # the fake drawing has no r-body group, so the validator rejects it
    assert "`r-body`" in asks(rig, "studio_look_recreate")[0][1]["regions"]


# ----------------------------------------------------------------------------- no background-coloured patches


def test_background_colours_and_patch_problems():
    drawing = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1262"><defs><linearGradient id="rc-bg">'
               '<stop offset="0" stop-color="#6A0A8A"/><stop offset="1" stop-color="#F08AD0"/></linearGradient></defs>'
               '<g id="bg"><rect width="1080" height="1262" fill="url(#rc-bg)"/></g>'
               '<g id="glow"><circle r="500" fill="#E27AC6"/></g><g id="subject"><g id="r-face"><circle r="5" fill="#fff"/></g></g></svg>')
    bg = lr.background_colours(drawing)
    assert bg == [(0x6A, 0x0A, 0x8A), (0xF0, 0x8A, 0xD0), (0xE2, 0x7A, 0xC6)]
    patched = '<g id="r-prop-tank"><rect width="9" height="9" fill="#3D5FC8"/><polygon points="640,1500 760,1500 760,1900 640,1900" fill="#F28AD0"/></g>'
    probs = lr.patch_problems(patched, bg)
    assert len(probs) == 1 and "#F28AD0" in probs[0] and "background" in probs[0]
    assert lr.patch_problems('<g id="r-face"><circle r="5" fill="#F4A0B0"/><circle r="2" fill="none"/></g>', bg) == []
    highlight = '<g id="r-face"><ellipse cx="300" cy="1010" rx="18" ry="9" fill="#E27AC6"/></g>'   # a nose highlight
    assert lr.patch_problems(highlight, bg) == [], "a small shape may share a colour with the background"
    assert lr.patch_problems(highlight.replace('rx="18" ry="9"', 'rx="80" ry="60"'), bg) != []
    validate = lr._detail_validator(["r-prop-tank"], "prop-tank", bg)
    with pytest.raises(ValueError, match="background"):
        validate({"fragments": [{"id": "r-prop-tank", "svg": patched}]})
    validate({"fragments": [{"id": "r-prop-tank", "svg": patched.replace("#F28AD0", "#2C4AA0")}]})


def test_a_patched_part_is_replaced_even_by_a_lower_scoring_clean_version(env, rig, monkeypatch) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 7.0, 7.0]
    patched = svg().replace('<circle cx="540" cy="600" r="200" fill="#a55"/>',
                            '<circle cx="540" cy="600" r="200" fill="#a55"/><rect width="90" height="90" fill="#fefefe"/>')
    monkeypatch.setattr(lr, "background_colours", lambda s: [(255, 255, 255)])
    rig["scores"] = {"face": [9.0], "title": [9.0]}       # round 2 baselines: nothing to refine
    run(lid)
    (rdir(env, lid) / "round_2.svg").write_text(patched)   # as if a pass had left a white patch in r-face
    rig["scores"] = {"face": [6.0]}                         # the clean try scores below the stored 9.0 ...
    run(lid, note="clean it")
    out = (rdir(env, lid) / "round_3.svg").read_text()
    assert "#fefefe" not in group(out, "r-face"), "... but the patched baseline only counts for 5, so the clean one wins"
    face = next(v for v in [a[1] for a in asks(rig, "studio_look_detail")] if v["region_id"] == "face")
    assert "background's colour" in face["issues"]


# ----------------------------------------------------------------------------- the look's own fonts and patterns


def test_look_fonts_are_installed_and_offered(env, rig, monkeypatch, tmp_path) -> None:
    font = tmp_path / "PlayfairDisplay-700i.ttf"
    font.write_bytes(b"\x00\x01\x00\x00font")
    calls = []

    def install(family, weight=400, italic=False):
        calls.append((family, weight, italic))
        if family != "Playfair Display":
            return None                                   # Google Fonts has no such family: skipped
        return {"family": family, "weight": 700, "italic": True, "file": str(font), "source": "s"}

    monkeypatch.setattr(lr.gfonts, "install", install)
    lid = new_look(env)
    rig["overalls"] = [9.0]
    steps = run(lid)
    assert "Getting the look's fonts" in steps and calls == [("Playfair Display", 700, True), ("No Such Family", 400, False)]
    saved = json.loads((env / "library/looks" / lid / "analysis.json").read_text())["fonts"]
    assert [f["family"] for f in saved] == ["Playfair Display"] and saved[0]["role"] == "accent"
    prompt = asks(rig, "studio_look_recreate")[0][1]["fonts"]
    assert prompt.startswith("Use this look's own typefaces") and 'font-family="Playfair Display" font-weight="700" font-style="italic"' in prompt
    assert "a calligraphic italic" in prompt and 'font-family="ReelTitle"' in prompt
    assert 'font-family: "Playfair Display"' in rig["css"] and "font-style: italic" in rig["css"]
    assert font in rig["fonts"]


def test_patterns_are_allowed_with_the_part_prefix() -> None:
    whole = SVG.replace("</defs>", '<pattern id="rc-dots" width="8" height="8" patternUnits="userSpaceOnUse">'
                                   '<circle cx="2" cy="2" r="1.5"/></pattern></defs>')
    assert lr.check_recreation_svg(whole, H, ["face", "title"]) == []
    ok = '<g id="r-face"><defs><pattern id="rc-face-dots" width="8" height="8"><circle r="1"/></pattern></defs><rect width="9" height="9" fill="url(#rc-face-dots)"/></g>'
    assert lr.check_fragment(ok, "r-face", "face") == []
    assert any("rc-face-" in p for p in lr.check_fragment(ok.replace("rc-face-dots", "dots"), "r-face", "face"))


def test_backdrop_part_is_the_bg_and_glow_groups() -> None:
    drawing = SVG.replace('<g id="subject">', '<g id="glow"><circle r="400" fill="#f0c2b0"/></g><g id="subject">')
    groups = lr.region_groups(drawing, "backdrop")
    assert list(groups) == ["bg", "glow"]
    assert lr.check_recreation_svg(drawing, H, ["face", "title", "backdrop"]) == [], "no r-backdrop group is asked for"
    out = lr.splice(drawing, {"glow": '<g id="glow"><circle r="500" fill="#e8a890"/></g>'})
    assert 'r="500"' in group(out, "glow") and group(out, "bg") == groups["bg"]
    assert lr.check_fragment('<g id="glow"><defs><radialGradient id="rc-backdrop-g"><stop offset="0"/></radialGradient></defs></g>',
                             "glow", "backdrop") == []


def test_a_note_is_followed_unless_the_result_is_clearly_worse(env, rig) -> None:
    lid = new_look(env)
    rig["overalls"] = [6.0, 7.0, 7.0, 7.0]
    rig["scores"] = {"face": [9.0], "title": [9.0]}
    run(lid)                                              # round 2: both parts at 9.0, nothing redrawn
    before = (rdir(env, lid) / "round_2.svg").read_text()
    rig["scores"] = {"face": [8.0], "title": [6.0]}       # the noted versions: a little lower / clearly worse
    run(lid, note="a different person", cfg={**CFG, "look_detail_tries": 1})   # one try each, so the scores are exact
    after = (rdir(env, lid) / "round_3.svg").read_text()
    assert group(after, "r-face") != group(before, "r-face"), "8.0 is within the slack of 9.0: the note wins"
    assert group(after, "r-title") == group(before, "r-title"), "6.0 is clearly worse: the old title stays"
    scores = {r["id"]: r["score"] for r in rjson(env, lid, 3)["regions"]}
    assert scores == {"face": 8.0, "title": 9.0}
