"""Looks v3 studio step: trace a look's screenshots (the looktrace modules and the LLM are faked)."""
from __future__ import annotations

import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from reelgen.llm import LLM
from reelgen.studio import library, look_trace as lt, looks, server, tasks
from reelgen.studio.schemas import LookImage, NewLookRequest

from test_studio_looks import task_for
from test_studio_stories import env  # noqa: F401  (fixture)

CFG = {"model_default": "m"}


def png(w=200, h=300, color=(200, 80, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def make_req(n=2):
    import base64
    imgs = [LookImage(filename=f"a{i}.png", content_base64=base64.b64encode(png(200, 300 + i)).decode()) for i in range(n)]
    return NewLookRequest(name="Neon Night", description="Neon nights with glowing faces.", images=imgs)


def subj(sid, kind, box, parts=("head", "body")):
    return {"id": sid, "name": sid.title(), "kind": kind, "ref": None, "box": box, "confidence": 0.9,
            "parts": [{"id": p, "name": p, "kind": "shape", "thin": False} for p in parts]}


@pytest.fixture()
def rig(env, monkeypatch):  # noqa: F811
    seen = {"clean_raises": set(), "find_raises": set(), "label_raises": set(), "cleaned": [], "steps_threads": set(),
            "subjects": {1: [subj("hero", "character", [10, 10, 110, 210]), subj("lamp", "prop", [120, 20, 160, 80]),
                             subj("title", "type", [5, 230, 190, 280]), subj("wall", "background", [0, 0, 200, 300])],
                         2: [subj("hero", "character", [20, 20, 70, 120])]}}

    def clean_reference(src, out_dir, *, name, ask=None):
        if name in seen["clean_raises"]:
            raise RuntimeError("jev down")
        seen["cleaned"].append(name)
        Image.open(src).convert("RGB").save(Path(out_dir) / f"{name}_clean.png")
        (Path(out_dir) / f"{name}_ui.json").write_text(json.dumps({"art_box": [0, 0, 200, 300], "boxes": [], "repainted": 0.25}))
        return {}

    def find_subjects(clean, *, llm, model, ask=None):
        n = int(Path(clean).name.split("_")[0])
        if n in seen["find_raises"]:
            raise RuntimeError("no boxes")
        return [dict(s) for s in seen["subjects"][n]]

    def label_parts(clean, subject, out_dir, *, llm, model, ask=None, scale=2):
        seen["steps_threads"].add(threading.get_ident())
        if subject["id"] in seen["label_raises"]:
            raise ValueError("labels\nwere bad")
        out = Path(out_dir)
        x0, y0, x1, y1 = subject["box"]
        Image.open(clean).convert("RGB").crop((x0, y0, x1, y1)).save(out / "crop.png")
        for f in ("labels.png", "figure.png"):
            Image.new("L", (x1 - x0, y1 - y0), 255).save(out / f)
        return {"parts": subject["parts"], "origin": [x0, y0], "scale": scale}

    def build_model(crop, labels, figure, parts, *, paper=None):
        w, h = Image.open(crop).size
        return {"viewBox": [0, 0, w, h], "paper": "#000000", "parts": [], "shapes": [], "gradients": {}, "dots": None,
                "stats": {"paths": 7, "points": 70}}

    def compose_svg(model, *, only=None, paper=True):
        w, h = model["viewBox"][2:]
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#c85050"/></svg>'

    def parts_sheet(model, dest):
        Image.new("RGB", (20, 20)).save(dest)

    def svg_to_png(svg, out, width, height):
        Image.new("RGB", (width, height), (190, 90, 90)).save(out)

    mods = SimpleNamespace(
        clean=SimpleNamespace(clean_reference=clean_reference),
        trace=SimpleNamespace(),
        segment=SimpleNamespace(find_subjects=find_subjects, label_parts=label_parts),
        tidy=SimpleNamespace(build_model=build_model, compose_svg=compose_svg, parts_sheet=parts_sheet),
        render=SimpleNamespace(svg_to_png=svg_to_png))
    monkeypatch.setattr(lt, "_mods", lambda: mods)
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    return seen


def new_look(n=2) -> str:
    return task_for(looks.create_look(make_req(n)))["params"]["look_id"]


def run(lid, cfg=CFG, fresh=False):
    steps: list[str] = []
    out = lt.trace_look({"id": "t1", "params": {"look_id": lid, "fresh": fresh}}, cfg, steps.append)
    assert out == {"kind": "looks", "id": lid}
    return steps


def test_full_run(env, rig) -> None:
    lid = new_look()
    steps = run(lid)
    td = env / "library/looks" / lid / "trace"
    assert (td / "refs/1_clean.png").is_file() and (td / "refs/2_clean.png").is_file()
    for f in ("crop.png", "model.json", "tidy.svg", "tidy.png", "compare.png", "diff.png", "parts_sheet.png"):
        assert (td / "r1-hero" / f).is_file(), f
    rows = {r["id"]: r for r in json.loads((td / "subjects.json").read_text())}
    assert set(rows) == {"r1-hero", "r1-lamp", "r1-title", "r1-wall", "r2-hero"}
    assert rows["r1-hero"]["paths"] == 7 and rows["r1-hero"]["diff"] is not None and rows["r1-hero"]["ref"] == 1
    state = json.loads((td / "state.json").read_text())
    assert state["approved"] is False and state["ref_errors"] == {} and state["traced_at"]
    assert "Cleaning screenshot 1 of 2" in steps and "Finding what is in screenshot 2" in steps
    assert "Cutting R1-Hero into parts".replace("R1-Hero", "Hero") in steps and steps[-1] == "Done"
    item = library.get_item("looks", lid)
    assert item.status == "draft" and item.summary == "Traced 3 drawings from 2 screenshots"
    assert item.preview.endswith("/trace/r1-hero/compare.png")
    labels = [g.label for g in item.gallery]
    assert labels[:3] == ["Hero", "Lamp", "Hero"] and labels[-2:] == ["Reference 1", "Reference 2"]
    run(lid)
    assert len(library.get_item("looks", lid).gallery) == len(labels)


def test_clean_fallback(env, rig) -> None:
    lid = new_look(1)
    rig["clean_raises"] = {"1"}
    run(lid)
    td = env / "library/looks" / lid / "trace"
    assert Image.open(td / "refs/1_clean.png").mode == "RGB"
    state = json.loads((td / "state.json").read_text())
    assert "jev down" in state["ref_errors"]["1"]
    assert lt.trace_view(lid).refs[0].repainted == 0


def test_subject_failure_isolated(env, rig) -> None:
    lid = new_look()
    rig["label_raises"] = {"r1-lamp"}
    rig["subjects"][1][1]["id"] = "lamp"
    run(lid)
    v = lt.trace_view(lid)
    by = {s.id: s for s in v.subjects}
    assert by["r1-lamp"].error == "ValueError: labels were bad" and by["r1-lamp"].tidy is None
    assert by["r1-hero"].error is None and by["r1-hero"].tidy
    assert [g.label for g in library.get_item("looks", lid).gallery][:2] == ["Hero", "Hero"]


def test_label_failure_by_subject_id(env, rig, monkeypatch) -> None:
    lid = new_look(1)
    rig["label_raises"] = {"r1-hero"}
    run(lid)
    v = lt.trace_view(lid)
    assert {s.id for s in v.subjects if s.error} == {"r1-hero"}


def test_type_and_background_get_a_crop_only(env, rig) -> None:
    lid = new_look(1)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    for sid in ("r1-title", "r1-wall"):
        assert (td / sid / "crop.png").is_file() and not (td / sid / "tidy.svg").exists()
    v = lt.trace_view(lid)
    wall = next(s for s in v.subjects if s.id == "r1-wall")
    assert wall.tidy is None and wall.compare is None and wall.crop


def test_max_subjects_largest_first(env, rig) -> None:
    lid = new_look(1)
    rig["subjects"][1] = [subj("small", "prop", [0, 0, 10, 10]), subj("big", "character", [0, 0, 100, 100]),
                          subj("mid", "prop", [0, 0, 50, 50])]
    run(lid, {**CFG, "look_trace_max_subjects": 2})
    td = env / "library/looks" / lid / "trace"
    assert (td / "r1-big/tidy.svg").is_file() and (td / "r1-mid/tidy.svg").is_file()
    assert not (td / "r1-small/tidy.svg").exists() and (td / "r1-small/crop.png").is_file()


def test_rerun_reuses_clean_unless_fresh(env, rig) -> None:
    lid = new_look(2)
    run(lid)
    assert rig["cleaned"] == ["1", "2"]
    run(lid)
    assert rig["cleaned"] == ["1", "2"]
    run(lid, fresh=True)
    assert rig["cleaned"] == ["1", "2", "1", "2"]


def test_every_ref_failing_raises(env, rig) -> None:
    lid = new_look(2)
    rig["find_raises"] = {1, 2}
    with pytest.raises(ValueError, match="screenshot 1"):
        run(lid)


def test_one_ref_failing_continues(env, rig) -> None:
    lid = new_look(2)
    rig["find_raises"] = {1}
    run(lid)
    v = lt.trace_view(lid)
    assert [s.id for s in v.subjects] == ["r2-hero"]
    assert "no boxes" in json.loads((env / "library/looks" / lid / "trace/state.json").read_text())["ref_errors"]["1"]


def test_duplicate_ids_get_a_suffix(env, rig) -> None:
    lid = new_look(1)
    rig["subjects"][1] = [subj("hero", "character", [0, 0, 50, 50]), subj("hero", "character", [60, 0, 90, 50])]
    run(lid)
    assert {s.id for s in lt.trace_view(lid).subjects} == {"r1-hero", "r1-hero-2"}


def test_view_stages_and_urls(env, rig) -> None:
    lid = new_look(2)
    v = lt.trace_view(lid)
    assert v.stage == "none" and v.subjects == [] and [r.n for r in v.refs] == [1, 2] and v.refs[0].clean is None
    run(lid)
    v = lt.trace_view(lid)
    assert v.stage == "review" and v.traced_at
    assert [s.kind for s in v.subjects] == ["character", "character", "prop", "type", "background"]
    assert [s.ref for s in v.subjects][:2] == [1, 2]
    assert v.refs[0].clean and "?v=" in v.refs[0].clean and v.refs[0].repainted == 0.25
    hero = v.subjects[0]
    assert hero.tidy and "?v=" in hero.tidy and hero.svg and hero.parts_sheet and hero.paths == 7
    assert [p.id for p in hero.parts] == ["head", "body"]
    with pytest.raises(KeyError):
        lt.trace_view("nope")


def test_approve_and_errors(env, rig) -> None:
    lid = new_look(1)
    with pytest.raises(ValueError, match="nothing traced"):
        lt.approve_trace(lid)
    with pytest.raises(KeyError):
        lt.approve_trace("nope")
    run(lid)
    assert lt.approve_trace(lid).stage == "approved"
    t = lt.start_trace(lid, True)
    assert t.action == "trace_look" and t.label == "Tracing the Neon Night look"
    assert task_for(t)["params"] == {"look_id": lid, "fresh": True}
    assert lt.trace_view(lid).stage == "review"
    rig["label_raises"] = {"r1-hero", "r1-lamp"}
    run(lid, fresh=True)
    with pytest.raises(ValueError, match="nothing traced"):
        lt.approve_trace(lid)


def test_look_without_screenshots(env, rig) -> None:
    t = looks.create_look(NewLookRequest(name="Plain Look", description="No screenshots here, just words."))
    assert t.action == "make_look"
    lid = task_for(t)["params"]["look_id"]
    with pytest.raises(ValueError, match="Add screenshots"):
        lt.start_trace(lid)
    with pytest.raises(ValueError, match="Add screenshots"):
        lt.trace_look({"id": "t1", "params": {"look_id": lid}}, CFG, lambda s: None)


def test_an_approved_look_can_be_traced_again(env, rig, monkeypatch) -> None:
    lid = new_look(1)
    d = env / "library/looks" / lid
    meta = json.loads((d / "look.json").read_text())
    (d / "look.json").write_text(json.dumps({**meta, "status": "ready"}))
    started: list = []
    monkeypatch.setattr(lt.tasks, "create", lambda action, label, params: started.append((action, params)) or "task")
    assert lt.start_trace(lid) == "task"
    assert started == [("trace_look", {"look_id": lid, "fresh": False})]
    assert json.loads((d / "look.json").read_text())["status"] == "ready"


def test_routes(env, rig) -> None:
    c = TestClient(server.app)
    lid = new_look(1)
    assert c.get(f"/api/library/looks/{lid}/trace").json()["stage"] == "none"
    assert c.get("/api/library/looks/nope/trace").status_code == 404
    assert c.post(f"/api/library/looks/{lid}/trace/approve").status_code == 400
    r = c.post(f"/api/library/looks/{lid}/trace")
    assert r.status_code == 200 and r.json()["action"] == "trace_look"
    assert tasks.read_raw(r.json()["id"])["params"]["fresh"] is False
    r = c.post(f"/api/library/looks/{lid}/trace", json={"fresh": True})
    assert tasks.read_raw(r.json()["id"])["params"]["fresh"] is True
    run(lid)
    ok = c.post(f"/api/library/looks/{lid}/trace/approve")
    assert ok.status_code == 200 and ok.json()["stage"] == "approved"
    assert c.get(f"/api/library/looks/{lid}/trace").json()["subjects"][0]["kind"] == "character"


def test_create_look_writes_it_first_then_traces(env, rig) -> None:
    """The look is written first (pickable at once, decision 0027); make_look then starts the trace."""
    t = looks.create_look(make_req(1))
    assert t.action == "make_look" and t.label == "Making the Neon Night look"
    assert task_for(t)["params"] == {"look_id": task_for(t)["params"]["look_id"], "note": None, "then_trace": True}


# --------------------------------------------------------------------------- lettering removal, completion, type reading

import numpy as np  # noqa: E402

TEXT_COLOR = (10, 20, 200)


def fake_text(calls=None, mask_true=True, remove_raises=False, read_type=None):
    calls = calls if calls is not None else {}

    def text_mask(clean, types):
        calls.setdefault("mask", []).append((Path(clean).name, [t["id"] for t in types]))
        m = np.zeros((300, 200), dtype=bool)
        if mask_true:
            m[230:280, 5:190] = True
        return m

    def remove_text(clean, mask, dest):
        if remove_raises:
            raise RuntimeError("repaint failed")
        Image.new("RGB", (200, 300), TEXT_COLOR).save(dest)
        return {"picture": str(dest), "repainted": 0.04}

    return SimpleNamespace(text_mask=text_mask, remove_text=remove_text,
                           read_type=read_type or (lambda *a, **k: {"found": False}))


def record_labels(mods) -> list:
    seen: list = []
    orig = mods.segment.label_parts

    def wrapped(clean, subject, out_dir, **kw):
        seen.append((subject["id"], Path(clean).name))
        return orig(clean, subject, out_dir, **kw)

    mods.segment.label_parts = wrapped
    return seen


def rows_of(env, lid) -> dict:
    return {r["id"]: r for r in json.loads((env / "library/looks" / lid / "trace/subjects.json").read_text())}


def test_text_removal_feeds_characters_not_type(env, rig) -> None:
    lid = new_look(2)
    mods = lt._mods()
    mods.text = fake_text()
    seen = record_labels(mods)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    assert (td / "refs/1_textfree.png").is_file() and not (td / "refs/2_textfree.png").exists()
    names = dict(seen)
    assert names["r1-hero"] == "1_textfree.png" and names["r1-lamp"] == "1_textfree.png"
    assert names["r2-hero"] == "2_clean.png"
    assert Image.open(td / "r1-hero/crop.png").getpixel((5, 5)) == TEXT_COLOR
    assert Image.open(td / "r1-title/crop.png").getpixel((5, 5)) == (200, 80, 80)
    state = json.loads((td / "state.json").read_text())
    assert state["lettering"] == {"1": 0.04}
    v = lt.trace_view(lid)
    assert v.refs[0].textfree and v.refs[0].lettering == 0.04
    assert v.refs[1].textfree is None and v.refs[1].lettering == 0


@pytest.mark.parametrize("kw", [{"remove_raises": True}, {"mask_true": False}])
def test_text_removal_failure_or_no_lettering(env, rig, kw) -> None:
    lid = new_look(1)
    mods = lt._mods()
    mods.text = fake_text(**kw)
    seen = record_labels(mods)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    assert not (td / "refs/1_textfree.png").exists()
    assert dict(seen)["r1-hero"] == "1_clean.png"
    assert Image.open(td / "r1-hero/crop.png").getpixel((5, 5)) == (200, 80, 80)
    assert json.loads((td / "state.json").read_text())["lettering"] == {}
    assert lt.trace_view(lid).refs[0].textfree is None


def test_stale_textfree_removed(env, rig) -> None:
    lid = new_look(1)
    mods = lt._mods()
    mods.text = fake_text()
    run(lid)
    td = env / "library/looks" / lid / "trace"
    assert (td / "refs/1_textfree.png").is_file()
    mods.text = fake_text(mask_true=False)
    run(lid)
    assert not (td / "refs/1_textfree.png").exists()


def complete_rig(env, hidden=0.28, raises=False, one_ref=True):
    lid = new_look(1)
    mods = lt._mods()
    front = env / "front_mask.png"
    Image.new("L", (100, 200), 255).save(front)
    calls = {"overlaps": [], "complete": []}
    model = {"viewBox": [0, 0, 100, 200], "paper": "#000", "parts": [], "gradients": {}, "dots": None,
             "stats": {"paths": 9, "points": 90},
             "shapes": [{"id": "a", "guessed": True}, {"id": "b"}]}

    def find_overlaps(pic, mine, *, llm, model):
        calls["overlaps"].append([s["id"] for s in mine])
        return [{"front": "r1-hero", "behind": "r1-lamp", "why": "in front"}]

    def relate(mine, overlaps):
        return {"r1-lamp": {"held_by": "r1-hero"}}

    def complete_subject(sid, mine, folders, overlaps, folder):
        calls["complete"].append(sid)
        if raises:
            raise RuntimeError("no completion")
        return {"hidden": hidden, "line": "the hero's hand covers it", "flag": None, "model": model,
                "files": {"front": str(front)}}

    mods.complete = SimpleNamespace(find_overlaps=find_overlaps, relate=relate, complete_subject=complete_subject)
    return lid, calls


def test_completion_updates_the_hidden_subject_only(env, rig) -> None:
    lid, calls = complete_rig(env)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    rows = rows_of(env, lid)
    lamp, hero = rows["r1-lamp"], rows["r1-hero"]
    assert calls["complete"] == ["r1-lamp"]
    assert lamp["hidden"] == 0.28 and lamp["hidden_line"] == "the hero's hand covers it"
    assert lamp["flag"] is None and lamp["guessed"] == 1 and lamp["paths"] == 9
    assert lamp["held_by"] == "r1-hero"
    assert (td / "r1-lamp/before.png").is_file()
    assert lamp["diff"] is not None and lamp["diff"] < 0.001            # the whole picture is "in front", so left out
    for k in ("hidden", "hidden_line", "guessed", "held_by"):
        assert hero[k] is None, k
    assert not (td / "r1-hero/before.png").exists() and hero["paths"] == 7
    by = {s.id: s for s in lt.trace_view(lid).subjects}
    assert by["r1-lamp"].before and by["r1-lamp"].hidden == 0.28 and by["r1-lamp"].guessed == 1
    assert by["r1-lamp"].held_by == "r1-hero"
    assert by["r1-hero"].before is None and by["r1-hero"].hidden is None
    assert all("r1-title" not in ids for ids in calls["overlaps"])      # type subjects are not passed


def test_completion_with_nothing_hidden_changes_nothing(env, rig) -> None:
    lid, calls = complete_rig(env, hidden=0)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    lamp = rows_of(env, lid)["r1-lamp"]
    assert calls["complete"] == ["r1-lamp"]
    assert lamp["hidden"] is None and lamp["paths"] == 7 and not (td / "r1-lamp/before.png").exists()
    assert lamp["held_by"] == "r1-hero"                                  # relate still applies


def test_completion_failure_keeps_the_plain_trace(env, rig) -> None:
    lid, calls = complete_rig(env, raises=True)
    run(lid)
    td = env / "library/looks" / lid / "trace"
    lamp = rows_of(env, lid)["r1-lamp"]
    assert calls["complete"] == ["r1-lamp"]
    assert lamp["hidden"] is None and lamp["paths"] == 7 and lamp["diff"] is not None and lamp["error"] is None
    assert not (td / "r1-lamp/before.png").exists() and (td / "r1-lamp/tidy.png").is_file()


def type_rig(picks, found=None, calls=None):
    """A fake read_type: the first call writes type.json (with a reading) and answers with the style picks;
    the second call (more_fonts given) is recorded."""
    calls = calls if calls is not None else []
    found = found or {}

    def read_type(clean, subject, folder, *, llm, model, install, reading, more_fonts):
        calls.append({"id": subject["id"], "reading": reading, "more": more_fonts})
        if not found.get(subject["id"], True):
            return {"found": False}
        pick = picks[subject["id"]]
        if more_fonts is None:
            Path(folder, "type.json").write_text(json.dumps({"reading": f"read-{subject['id']}"}))
        return {"found": True, "text": subject["id"].upper(), "font": dict(pick), "fill": "#ffffff",
                "outline": {"color": "#000000"}, "styles": [{"font": dict(pick)}]}

    return read_type, calls


def two_titles(rig):
    rig["subjects"][1] = [subj("hero", "character", [10, 10, 110, 210]),
                          subj("t1", "type", [5, 230, 190, 255]), subj("t2", "type", [5, 256, 190, 290])]


def test_type_second_pass_across_fonts(env, rig) -> None:
    lid = new_look(1)
    two_titles(rig)
    mods = lt._mods()
    picks = {"r1-t1": {"family": "Montserrat", "weight": 500, "italic": False, "match": "good", "score": 0.1},
             "r1-t2": {"family": "Anton", "weight": 400, "italic": True, "match": "fair", "score": 0.3}}
    rt, calls = type_rig(picks)
    mods.text = fake_text(read_type=rt, mask_true=False)
    run(lid)
    first = [c for c in calls if c["more"] is None]
    second = [c for c in calls if c["more"] is not None]
    assert len(first) == 2 and {c["id"] for c in second} == {"r1-t1", "r1-t2"}
    for c in second:
        assert c["reading"] == f"read-{c['id']}"
        assert {(m["family"], m["weight"], m["italic"]) for m in c["more"]} == {("Montserrat", 500, False), ("Anton", 400, True)}
    rows = rows_of(env, lid)
    assert rows["r1-t1"]["type"]["font"] == "Montserrat 500" and rows["r1-t1"]["type"]["match"] == "good"
    assert rows["r1-t2"]["type"]["font"] == "Anton 400 italic" and rows["r1-t2"]["type"]["match"] == "fair"
    assert rows["r1-t1"]["type"]["fill"] == "#ffffff" and rows["r1-t1"]["type"]["outline"] == "#000000"
    by = {s.id: s for s in lt.trace_view(lid).subjects}
    assert by["r1-t1"].type.font == "Montserrat 500" and by["r1-hero"].type is None


def test_type_not_found_gives_none(env, rig) -> None:
    lid = new_look(1)
    two_titles(rig)
    p = {"family": "Anton", "weight": 400, "italic": False, "match": "good", "score": 0.1}
    rt, calls = type_rig({"r1-t1": p, "r1-t2": p}, found={"r1-t2": False})
    lt._mods().text = fake_text(read_type=rt, mask_true=False)
    run(lid)
    rows = rows_of(env, lid)
    assert rows["r1-t1"]["type"]["font"] == "Anton 400" and rows["r1-t2"]["type"] is None
    assert not [c for c in calls if c["more"] is not None]               # one distinct font: no second pass


def test_type_reading_can_be_switched_off(env, rig) -> None:
    lid = new_look(1)
    two_titles(rig)
    rt, calls = type_rig({})
    lt._mods().text = fake_text(read_type=rt, mask_true=False)
    run(lid, {**CFG, "look_trace_types": False})
    assert calls == []
    assert all(r["type"] is None for r in rows_of(env, lid).values())


def test_pixel_diff_skip_mask(tmp_path) -> None:
    base = Image.new("RGB", (100, 100), (120, 120, 120))
    other = base.copy()
    other.paste(Image.new("RGB", (40, 40), (250, 10, 10)), (30, 30))
    base.save(tmp_path / "crop.png")
    other.save(tmp_path / "tidy.png")
    mask = Image.new("L", (100, 100), 0)
    mask.paste(255, (20, 20, 80, 80))
    mask.save(tmp_path / "skip.png")
    plain = lt._pixel_diff(tmp_path / "crop.png", tmp_path / "tidy.png", tmp_path / "d1.png")
    skipped = lt._pixel_diff(tmp_path / "crop.png", tmp_path / "tidy.png", tmp_path / "d2.png", skip=tmp_path / "skip.png")
    assert plain > 0 and skipped < 0.001
    assert not (tmp_path / "_ref.png").exists() and not (tmp_path / "_ours.png").exists()


def test_type_row_formats() -> None:
    f = {"family": "Montserrat", "weight": 500, "italic": False, "match": "good", "score": 0.2}
    rec = {"found": True, "text": "HI", "font": f, "fill": "#fff", "outline": {"color": "#000"}}
    assert lt._type_row(rec) == {"text": "HI", "font": "Montserrat 500", "match": "good", "score": 0.2,
                                 "fill": "#fff", "outline": "#000"}
    assert lt._type_row({**rec, "font": {**f, "italic": True}})["font"] == "Montserrat 500 italic"
    assert lt._type_row({"found": True, "font": {"family": "Anton"}})["font"] == "Anton"
    assert lt._type_row({"found": True})["font"] is None
    assert lt._type_row(None) is None and lt._type_row({}) is None and lt._type_row({"found": False, "font": f}) is None


# --------------------------------------------------------------------------- the look's switch for casting from drawings


def write_subjects(env, lid, rows) -> None:
    td = env / "library/looks" / lid / "trace"
    td.mkdir(parents=True, exist_ok=True)
    (td / "subjects.json").write_text(json.dumps(rows))


def write_kit(env, lid, faces) -> None:
    td = env / "library/looks" / lid / "trace"
    td.mkdir(parents=True, exist_ok=True)
    (td / "kit.json").write_text(json.dumps({"look": lid, "base": None, "faces": faces, "skipped": {}}))


def test_cast_state_and_switch(env, rig) -> None:
    lid = new_look(1)
    s = lt.cast_state(lid)
    assert s["possible"] is False and s["enabled"] is False and "Trace the screenshots first" in s["why"]
    assert lt.cast_dir(lid) is None
    with pytest.raises(ValueError, match="Trace the screenshots first"):
        lt.set_cast(lid, True)
    ok = {"id": "r1-hero", "name": "Hero", "ref": 1, "kind": "character", "traced": True}
    write_subjects(env, lid, [ok])
    s = lt.cast_state(lid)
    assert s["possible"] is False and "measure how this artist builds a character" in s["why"]
    with pytest.raises(ValueError, match="measure how this artist"):
        lt.set_cast(lid, True)
    write_kit(env, lid, {})
    s = lt.cast_state(lid)
    assert s["possible"] is False and s["why"].startswith("No face in these screenshots could be measured")
    with pytest.raises(ValueError, match="No face"):
        lt.set_cast(lid, True)
    write_kit(env, lid, {"r1-hero": {"eyes": 1}})
    s = lt.cast_state(lid)
    assert s == {"enabled": False, "possible": True, "why": None, "faces": ["r1-hero"]}
    assert lt.cast_dir(lid) is None
    v = lt.trace_view(lid)
    assert v.cast is False and v.can_cast is True and v.cast_note is None and v.cast_faces == ["Hero"]
    v = lt.set_cast(lid, True)
    assert v.cast is True and v.can_cast is True
    assert lt.cast_state(lid)["enabled"] is True and lt.cast_dir(lid) == env / "library/looks" / lid
    assert json.loads((env / "library/looks" / lid / "look.json").read_text())["cast_from_drawings"] is True
    v = lt.set_cast(lid, False)
    assert v.cast is False and lt.cast_state(lid)["enabled"] is False and lt.cast_dir(lid) is None
    # switching on and then losing every measurable face turns it off again
    lt.set_cast(lid, True)
    write_kit(env, lid, {})
    assert lt.cast_state(lid)["enabled"] is False and lt.cast_dir(lid) is None
    assert lt.cast_dir(None) is None and lt.cast_dir("nope") is None


# --------------------------------------------------------------------------- the clean redraw and the kit


def redraw_rig(env, raises=(), kit_raises=False, write_clean=True, with_redraw=True, with_kit=True):
    lid = new_look(2)
    mods = lt._mods()
    calls = {"redraw": [], "kit": []}

    def redraw_subject(folder):
        folder = Path(folder)
        calls["redraw"].append(folder.name)
        if folder.name in raises:
            raise RuntimeError("redraw broke")
        if write_clean:
            Image.new("RGB", (10, 10)).save(folder / "clean.png")
        return {"stats": {"shapes": 12}}

    def build_kit(look, force=False):
        calls["kit"].append((Path(look), force))
        if kit_raises:
            raise RuntimeError("no face\nmeasurable")
        return {}

    if with_redraw:
        mods.redraw = SimpleNamespace(redraw_subject=redraw_subject)
    if with_kit:
        mods.kit = SimpleNamespace(build_kit=build_kit)
    return lid, calls


def rows_of(env, lid) -> dict:
    data = json.loads((env / "library/looks" / lid / "trace/subjects.json").read_text())
    return {r["id"]: r for r in data}


def test_redraw_only_traced_characters(env, rig) -> None:
    lid, calls = redraw_rig(env)
    run(lid)
    assert sorted(calls["redraw"]) == ["r1-hero", "r2-hero"]       # not the prop, the type or the background
    rows = rows_of(env, lid)
    assert rows["r1-hero"]["clean_shapes"] == 12 and rows["r2-hero"]["clean_shapes"] == 12
    assert rows["r1-lamp"]["clean_shapes"] is None and rows["r1-title"]["clean_shapes"] is None
    v = lt.trace_view(lid)
    by = {s.id: s for s in v.subjects}
    assert by["r1-hero"].clean_shapes == 12 and by["r1-hero"].clean and "clean.png" in by["r1-hero"].clean
    assert by["r1-lamp"].clean is None and by["r1-lamp"].clean_shapes is None
    assert calls["kit"] == [(env / "library/looks" / lid, True)]


def test_redraw_skips_a_failed_character(env, rig) -> None:
    rig["label_raises"].update({"r1-hero", "r2-hero"})
    lid, calls = redraw_rig(env)
    run(lid)
    assert calls["redraw"] == []
    assert all(r["clean_shapes"] is None for r in rows_of(env, lid).values())
    assert len(calls["kit"]) == 1


def test_clean_url_only_when_the_file_exists(env, rig) -> None:
    lid, calls = redraw_rig(env, write_clean=False)
    run(lid)
    v = lt.trace_view(lid)
    hero = next(s for s in v.subjects if s.id == "r1-hero")
    assert hero.clean is None and hero.clean_shapes == 12


def test_redraw_failure_keeps_the_subject_and_the_task(env, rig) -> None:
    lid, calls = redraw_rig(env, raises={"r1-hero"})
    run(lid)
    rows = rows_of(env, lid)
    assert rows["r1-hero"]["clean_shapes"] is None and rows["r1-hero"]["error"] is None
    assert rows["r1-hero"]["traced"] is True and "tidy.svg" in rows["r1-hero"]["files"]
    assert rows["r2-hero"]["clean_shapes"] == 12
    assert len(calls["kit"]) == 1


def test_kit_failure_writes_an_empty_kit(env, rig) -> None:
    lid, calls = redraw_rig(env, kit_raises=True)
    run(lid)
    assert len(calls["kit"]) == 1 and calls["kit"][0][1] is True
    kit = json.loads((env / "library/looks" / lid / "trace/kit.json").read_text())
    assert kit["faces"] == {} and kit["error"] and "\n" not in kit["error"] and "no face" in kit["error"]
    s = lt.cast_state(lid)
    assert s["possible"] is False and s["why"].startswith("No face in these screenshots could be measured")
    assert lt.trace_view(lid).can_cast is False


def test_no_redraw_or_kit_modules_means_nothing_runs(env, rig) -> None:
    lid, calls = redraw_rig(env, with_redraw=False, with_kit=False)
    run(lid)
    assert calls == {"redraw": [], "kit": []}
    assert not (env / "library/looks" / lid / "trace/kit.json").exists()
    assert lt.cast_state(lid)["possible"] is False
    assert "measure how this artist" in lt.cast_state(lid)["why"]


def test_add_screenshots_to_an_approved_look_and_trace_again(env, rig, monkeypatch) -> None:
    """A look that is already in use can get more screenshots: they are saved after the existing ones, shown in the
    gallery, and a trace is started; too many, or a bad image, changes nothing."""
    import base64
    import io
    from types import SimpleNamespace as NS

    from PIL import Image

    lid = new_look(1)
    d = env / "library/looks" / lid
    meta = json.loads((d / "look.json").read_text())
    (d / "look.json").write_text(json.dumps({**meta, "status": "ready"}))
    before = list(meta["refs"])
    started: list = []
    monkeypatch.setattr(lt.tasks, "create", lambda action, label, params: started.append((action, params)) or "task")

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    img = NS(filename="more.png", content_base64=base64.b64encode(buf.getvalue()).decode())
    assert lt.add_refs(lid, [img, img]) == "task"
    meta = json.loads((d / "look.json").read_text())
    assert meta["refs"][:len(before)] == before and len(meta["refs"]) == len(before) + 2 and meta["status"] == "ready"
    assert all((d / r).is_file() for r in meta["refs"]) and meta["refs"][-1].endswith(".png")
    labels = [g["label"] for g in json.loads((d / "item.json").read_text())["gallery"]]
    assert labels[-2:] == [f"Reference {len(before) + 1}", f"Reference {len(before) + 2}"]
    assert started == [("trace_look", {"look_id": lid, "fresh": False})]

    with pytest.raises(ValueError, match="at most"):
        lt.add_refs(lid, [img] * 11)
    with pytest.raises(ValueError):
        lt.add_refs(lid, [NS(filename="bad.txt", content_base64=base64.b64encode(b"not an image at all").decode())])
    assert len(json.loads((d / "look.json").read_text())["refs"]) == len(before) + 2 and len(started) == 1
