"""Studio looks v3: learn a look by tracing its reference screenshots (contract: docs/looktrace.md).

Per screenshot: repaint the phone app's interface away, find what is drawn in it (characters, props, type,
background), repaint the lettering away and record it as type set in a font, cut each character / prop into parts and
trace them into a tidy SVG, then complete what was hidden behind something else. The tracing modules live in
`reelgen.looktrace`; they are reached only through `_mods()` so tests can replace them (`text` and `complete` are
optional there: without them those two stages are skipped).
"""
from __future__ import annotations

import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pydantic import BaseModel, Field

from reelgen.llm import LLM
from reelgen.studio import look_measure, tasks
from reelgen.studio.library import read_json
from reelgen.studio.looks import Step, _decode_image, _meta, _url, _write_item, _write_json, look_dir
from reelgen.studio.schemas import LookImage, LookTrace, Task, TracedPart, TracedRef, TracedSubject, TracedType

TRACED_KINDS = ("character", "prop")
KIND_ORDER = {"character": 0, "prop": 1, "type": 2, "background": 3}


class TraceRequest(BaseModel):
    fresh: bool = False


class CastRequest(BaseModel):
    enabled: bool


MAX_REFS = 12


class AddRefsRequest(BaseModel):
    """POST /api/library/looks/{id}/refs: more reference screenshots for a look that exists."""
    images: list[LookImage] = Field(min_length=1, max_length=6)


def _mods() -> SimpleNamespace:
    from reelgen.looktrace import clean, complete, kit, redraw, render, segment, text, tidy, trace
    return SimpleNamespace(clean=clean, trace=trace, segment=segment, tidy=tidy, render=render, text=text, complete=complete,
                           redraw=redraw, kit=kit)


# --------------------------------------------------------------------------- files


def _tdir(look_id: str) -> Path:
    return look_dir(look_id) / "trace"


def _state(look_id: str) -> dict:
    data = read_json(_tdir(look_id) / "state.json")
    return data if isinstance(data, dict) else {}


def _surl(look_id: str, rel: str) -> str | None:
    p = look_dir(look_id) / rel
    return f"{_url(look_id, rel)}?v={int(p.stat().st_mtime)}" if p.is_file() else None


def _one_line(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {text}"[:300]


def _rgb_copy(src: Path, dest: Path) -> None:
    from PIL import Image
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.open(src).convert("RGB").save(dest, "PNG")


def _cut(clean: Path, box: list[float], dest: Path, margin: float = 0.04) -> None:
    from PIL import Image
    im = Image.open(clean).convert("RGB")
    x0, y0, x1, y1 = box
    mx, my = (x1 - x0) * margin, (y1 - y0) * margin
    crop = im.crop((max(0, int(x0 - mx)), max(0, int(y0 - my)),
                    min(im.width, int(x1 + mx) + 1), min(im.height, int(y1 + my) + 1)))
    if crop.width < 1 or crop.height < 1:
        crop = im
    dest.parent.mkdir(parents=True, exist_ok=True)
    crop.save(dest, "PNG")


def _area(s: dict) -> float:
    x0, y0, x1, y1 = s["box"]
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


# --------------------------------------------------------------------------- the task


def _clean_refs(mods: SimpleNamespace, refs: list[Path], td: Path, fresh: bool, step: Step) -> tuple[list[Path], dict]:
    out_dir = td / "refs"
    out_dir.mkdir(parents=True, exist_ok=True)
    cleans: list[Path] = []
    errors: dict[str, str] = {}
    for n, src in enumerate(refs, 1):
        step(f"Cleaning screenshot {n} of {len(refs)}")
        dest = out_dir / f"{n}_clean.png"
        if dest.is_file() and not fresh:
            cleans.append(dest)
            continue
        try:
            mods.clean.clean_reference(src, out_dir, name=str(n))
        except Exception as exc:  # noqa: BLE001 - fall back to the raw screenshot
            errors[str(n)] = _one_line(exc)
            from PIL import Image
            _rgb_copy(src, dest)
            w, h = Image.open(dest).size
            _write_json(out_dir / f"{n}_ui.json", {"art_box": [0, 0, w, h], "boxes": [], "repainted": 0})
        cleans.append(dest)
    return cleans, errors


def _find(mods: SimpleNamespace, cleans: list[Path], llm: LLM, model: str, step: Step) -> tuple[list[dict], dict]:
    subjects: list[dict] = []
    errors: dict[str, str] = {}
    seen: set[str] = set()
    for n, clean in enumerate(cleans, 1):
        step(f"Finding what is in screenshot {n}")
        try:
            found = mods.segment.find_subjects(clean, llm=llm, model=model)
        except Exception as exc:  # noqa: BLE001 - the other screenshots continue
            errors[str(n)] = _one_line(exc)
            continue
        for s in found:
            base = f"r{n}-{s['id']}"
            sid, k = base, 2
            while sid in seen:
                sid, k = f"{base}-{k}", k + 1
            seen.add(sid)
            subjects.append({**s, "ref": n, "id": sid})
    if not subjects and errors:
        raise ValueError("Could not find anything to trace: " + "; ".join(f"screenshot {k}: {v}" for k, v in errors.items()))
    return subjects, errors


def _remove_text(mods: SimpleNamespace, cleans: list[Path], subjects: list[dict], td: Path, step: Step) -> tuple[list[Path], dict]:
    """Per screenshot, repaint its lettering away so no letter is traced into a character or a prop. Returns the
    picture to cut and trace from (the cleaned one when it has no lettering or the repaint fails) and, per screenshot
    number, the share of the picture that was lettering."""
    text = getattr(mods, "text", None)
    pics, shares = [], {}
    for n, clean in enumerate(cleans, 1):
        dest = td / "refs" / f"{n}_textfree.png"
        types = [s for s in subjects if s["ref"] == n and s["kind"] == "type"]
        pic = clean
        if text is not None and types:
            step(f"Taking the lettering out of screenshot {n}")
            try:
                mask = text.text_mask(clean, types)
                if mask.any():
                    shares[str(n)] = float(text.remove_text(clean, mask, dest)["repainted"])
                    pic = dest
            except Exception:  # noqa: BLE001 - trace from the cleaned picture instead
                pic = clean
        if pic is clean:
            dest.unlink(missing_ok=True)
        pics.append(pic)
    return pics, shares


def _read_types(mods: SimpleNamespace, cleans: list[Path], subjects: list[dict], td: Path, llm: LLM, model: str, step: Step) -> None:
    """Record each block of lettering as type set in a font (one Claude call each reads the words and proposes
    fonts; code picks by setting them). A second pass, with no model call, also tries the fonts that won elsewhere
    in this look: lettering of one look usually shares its faces."""
    text = getattr(mods, "text", None)
    types = [s for s in subjects if s["kind"] == "type"]
    if text is None or not types:
        return
    lock = threading.Lock()

    def install(family, weight=400, italic=False):
        from reelgen import fonts
        with lock:                               # fonts.json is one file: one writer at a time
            return fonts.install(family, weight, italic)

    def one(job) -> None:
        s, more = job
        d = td / s["id"]
        try:
            old = read_json(d / "type.json") if more is not None else None
            s["type"] = text.read_type(cleans[s["ref"] - 1], s, d, llm=llm, model=model, install=install,
                                       reading=(old or {}).get("reading") if isinstance(old, dict) else None, more_fonts=more)
            s.pop("type_error", None)
        except Exception as exc:  # noqa: BLE001 - lettering is recorded when it can be
            if more is None:
                s["type_error"] = _one_line(exc)

    step(f"Reading {len(types)} blocks of lettering")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, [(s, None) for s in types]))
        won: list[dict] = []
        for s in types:
            for st in (s.get("type") or {}).get("styles") or []:
                f = st.get("font") or {}
                pick = {k: f.get(k) for k in ("family", "weight", "italic")}
                if f.get("family") and f.get("match") != "poor" and pick not in won:
                    won.append(pick)
        if len(won) > 1:
            step("Matching fonts across the look")
            list(pool.map(one, [(s, won) for s in types if s.get("type")]))


def _type_row(rec: dict | None) -> dict | None:
    """The few facts of a type record the page shows."""
    if not isinstance(rec, dict) or not rec.get("found"):
        return None
    f = rec.get("font") or {}
    name = f"{f['family']} {f.get('weight') or ''}{' italic' if f.get('italic') else ''}".strip() if f.get("family") else None
    return {"text": rec.get("text") or "", "font": name, "match": f.get("match"), "score": f.get("score"),
            "fill": rec.get("fill"), "outline": (rec.get("outline") or {}).get("color")}


def _trace_subject(mods: SimpleNamespace, clean: Path, subject: dict, td: Path, llm: LLM, model: str, step: Step) -> None:
    from PIL import Image
    d = td / subject["id"]
    d.mkdir(parents=True, exist_ok=True)
    try:
        step(f"Cutting {subject['name']} into parts")
        labels = mods.segment.label_parts(clean, subject, d, llm=llm, model=model)
        parts = labels.get("parts") or subject.get("parts") or []
        subject["parts"] = parts
        crop = d / "crop.png"
        model_json = mods.tidy.build_model(crop, d / "labels.png", d / "figure.png", parts)
        _write_json(d / "model.json", model_json)
        (d / "tidy.svg").write_text(mods.tidy.compose_svg(model_json), encoding="utf-8")
        w, h = Image.open(crop).size
        mods.render.svg_to_png(d / "tidy.svg", d / "tidy.png", w, h)
        look_measure.compare_image(crop, d / "tidy.png", d / "compare.png")
        subject["diff"] = _pixel_diff(crop, d / "tidy.png", d / "diff.png")
        mods.tidy.parts_sheet(model_json, d / "parts_sheet.png")
        subject["paths"] = (model_json.get("stats") or {}).get("paths")
    except Exception as exc:  # noqa: BLE001 - one subject must not fail the task
        subject["error"] = _one_line(exc)


def _complete(mods: SimpleNamespace, pics: list[Path], subjects: list[dict], td: Path, llm: LLM, model: str, step: Step) -> None:
    """Where something stood in front of a traced subject, carry the subject's own shapes on under it, so the
    drawing has no hole (complete.py). One Claude call per screenshot whose boxes meet says who is in front of whom;
    the rest is code. A subject that was too hidden gets a `flag` (pick another screenshot) but keeps its drawing."""
    comp = getattr(mods, "complete", None)
    if comp is None:
        return
    for n, pic in enumerate(pics, 1):
        mine = [s for s in subjects if s["ref"] == n and s["kind"] != "type"]
        folders = {s["id"]: td / s["id"] for s in mine
                   if s.get("traced") and not s.get("error") and (td / s["id"] / "labels.png").is_file()}
        if not folders:
            continue
        step(f"Checking what overlaps in screenshot {n}")
        try:
            overlaps = comp.find_overlaps(pic, mine, llm=llm, model=model)
            facts = comp.relate(mine, overlaps)
        except Exception:  # noqa: BLE001 - the plain traces stay
            continue
        for s in mine:
            s["held_by"] = (facts.get(s["id"]) or {}).get("held_by")
        behind = {o["behind"] for o in overlaps} & set(folders)
        todo = [s for s in mine if s["id"] in behind]

        def one(s: dict) -> None:
            from PIL import Image
            d = td / s["id"]
            try:
                step(f"Completing {s['name']}")
                res = comp.complete_subject(s["id"], mine, folders, overlaps, d)
                if not res.get("hidden"):
                    return
                model_json = res["model"]
                if (d / "tidy.png").is_file():
                    shutil.copyfile(d / "tidy.png", d / "before.png")          # the trace with its hole, for comparison
                _write_json(d / "model.json", model_json)
                (d / "tidy.svg").write_text(mods.tidy.compose_svg(model_json), encoding="utf-8")
                crop = d / "crop.png"
                w, h = Image.open(crop).size
                mods.render.svg_to_png(d / "tidy.svg", d / "tidy.png", w, h)
                look_measure.compare_image(crop, d / "tidy.png", d / "compare.png")
                front = (res.get("files") or {}).get("front")
                s["diff"] = _pixel_diff(crop, d / "tidy.png", d / "diff.png", skip=Path(front) if front else None)
                mods.tidy.parts_sheet(model_json, d / "parts_sheet.png")
                s["paths"] = (model_json.get("stats") or {}).get("paths")
                s["hidden"] = round(float(res["hidden"]), 3)
                s["hidden_line"], s["flag"] = res.get("line"), res.get("flag")
                s["guessed"] = sum(1 for sh in model_json.get("shapes") or [] if sh.get("guessed"))
            except Exception as exc:  # noqa: BLE001 - the plain trace stays
                s["complete_error"] = _one_line(exc)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(one, todo))


def _redraw_clean(mods: SimpleNamespace, look_id: str, subjects: list[dict], td: Path, step: Step) -> None:
    """Redraw every traced character with clean shapes (the screenshot is only measured: true circles, smooth
    few-point curves; reelgen/looktrace/redraw.py), then measure the look's rules on them (kit.json): what new
    characters are built from. A look where no face can be measured simply cannot build characters."""
    redraw, kit = getattr(mods, "redraw", None), getattr(mods, "kit", None)
    if redraw is None:
        return
    for s in subjects:
        d = td / s["id"]
        if s["kind"] != "character" or not s.get("traced") or s.get("error") or not (d / "model.json").is_file():
            continue
        try:
            step(f"Redrawing {s['name']} with clean shapes")
            data = redraw.redraw_subject(d)
            s["clean_shapes"] = (data.get("stats") or {}).get("shapes")
        except Exception as exc:  # noqa: BLE001 - the traced drawing stays
            s["clean_error"] = _one_line(exc)
    if kit is None:
        return
    step("Measuring how this artist builds a character")
    dest = td / "kit.json"
    try:
        kit.build_kit(look_dir(look_id), force=True)
    except Exception as exc:  # noqa: BLE001 - no measurable face: the look keeps its traces and cannot cast
        _write_json(dest, {"look": look_id, "base": None, "faces": {}, "skipped": {}, "error": _one_line(exc)})


def _pixel_diff(crop: Path, tidy: Path, dest: Path, skip: Path | None = None) -> float:
    """diff_map works on 1080-wide pictures of equal size: scale both to that width first. `skip` is a mask (white =
    leave out): the pixels that show something in front of the subject, where the screenshot and a completed drawing
    are meant to differ."""
    from PIL import Image
    ref = Image.open(crop).convert("RGB")
    ours = Image.open(tidy).convert("RGB").resize(ref.size, Image.LANCZOS)
    if skip is not None and Path(skip).is_file():
        mask = Image.open(skip).convert("L").resize(ref.size, Image.NEAREST).point(lambda v: 255 if v > 127 else 0)
        grey = Image.new("RGB", ref.size, (128, 128, 128))
        ref.paste(grey, (0, 0), mask)
        ours.paste(grey, (0, 0), mask)
    h = max(1, round(ref.height * look_measure.CANVAS_W / ref.width))
    size = (look_measure.CANVAS_W, h)
    a, b = dest.with_name("_ref.png"), dest.with_name("_ours.png")
    ref.resize(size, Image.LANCZOS).save(a)
    ours.resize(size, Image.LANCZOS).save(b)
    try:
        return float(look_measure.diff_map(a, b, [], dest)["mean"])
    finally:
        a.unlink(missing_ok=True)
        b.unlink(missing_ok=True)


def _update_item(look_id: str, meta: dict, subjects: list[dict], n_refs: int) -> None:
    old = read_json(look_dir(look_id) / "item.json") or {}
    done = [s for s in subjects if s.get("traced") and not s.get("error") and (_tdir(look_id) / s["id"] / "compare.png").is_file()]
    kept = [g for g in old.get("gallery") or [] if "/trace/" not in str(g.get("src", ""))]
    shots = [{"label": s["name"], "src": _url(look_id, f"trace/{s['id']}/compare.png")} for s in done]
    first = next((s for s in done if s["kind"] == "character"), done[0] if done else None)
    preview = _url(look_id, f"trace/{first['id']}/compare.png") if first else old.get("preview")
    summary = old.get("summary") or ""
    if not summary or summary == "Drafting…":
        summary = f"Traced {len(done)} drawings from {n_refs} screenshots"
    _write_item(look_id, meta["name"], summary, old.get("palette") or [], preview, [*shots, *kept],
                old.get("facts") or [], status=old.get("status") or "draft")


def trace_look(task: dict, cfg: dict, step: Step) -> dict:
    """Clean every screenshot, find its subjects, cut the main ones into parts and trace them."""
    p = task["params"]
    look_id, fresh = p["look_id"], bool(p.get("fresh"))
    meta = _meta(look_id)
    d = look_dir(look_id)
    refs = [d / r for r in meta.get("refs") or [] if (d / r).is_file()]
    if not refs:
        raise ValueError("Add screenshots to trace from")
    mods = _mods()
    td = _tdir(look_id)
    td.mkdir(parents=True, exist_ok=True)
    model = cfg.get("model_look") or cfg.get("model_compose") or cfg["model_default"]
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")

    cleans, ref_errors = _clean_refs(mods, refs, td, fresh, step)
    subjects, find_errors = _find(mods, cleans, llm, model, step)
    ref_errors = {**ref_errors, **{k: v for k, v in find_errors.items() if k not in ref_errors}}

    cap = int(cfg.get("look_trace_max_subjects", 12))
    ranked = sorted((s for s in subjects if s["kind"] in TRACED_KINDS),
                    key=lambda s: (s["kind"] == "character", _area(s)), reverse=True)
    chosen = {s["id"] for s in ranked[:cap]}
    pics, lettering = _remove_text(mods, cleans, subjects, td, step)     # what characters and props are traced from
    for s in subjects:
        s["traced"] = s["id"] in chosen
        _cut((cleans if s["kind"] == "type" else pics)[s["ref"] - 1], s["box"], td / s["id"] / "crop.png")
    todo = [s for s in subjects if s["traced"]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda s: _trace_subject(mods, pics[s["ref"] - 1], s, td, llm, model, step), todo))
    _complete(mods, pics, subjects, td, llm, model, step)
    _redraw_clean(mods, look_id, subjects, td, step)
    if cfg.get("look_trace_types", True):
        _read_types(mods, cleans, subjects, td, llm, model, step)

    rows = []
    for s in subjects:
        sd = td / s["id"]
        files = {f: (sd / f).is_file() for f in ("crop.png", "tidy.png", "tidy.svg", "compare.png", "parts_sheet.png")}
        rows.append({"id": s["id"], "ref": s["ref"], "name": s["name"], "kind": s["kind"], "box": s["box"],
                     "confidence": s.get("confidence"), "parts": s.get("parts") or [], "traced": s["traced"],
                     "paths": s.get("paths"), "diff": s.get("diff"), "error": s.get("error"),
                     "hidden": s.get("hidden"), "hidden_line": s.get("hidden_line"), "flag": s.get("flag"),
                     "guessed": s.get("guessed"), "held_by": s.get("held_by"), "type": _type_row(s.get("type")),
                     "clean_shapes": s.get("clean_shapes"),
                     "files": [f for f, ok in files.items() if ok]})
    _write_json(td / "subjects.json", rows)
    keep = {r["id"] for r in rows} | {"refs"}
    for old_dir in td.iterdir():                 # subjects of an earlier run that this one did not find again
        if old_dir.is_dir() and old_dir.name not in keep:
            shutil.rmtree(old_dir, ignore_errors=True)
    _write_json(td / "state.json", {"traced_at": datetime.now().isoformat(timespec="seconds"), "approved": False,
                                    "ref_errors": ref_errors, "lettering": lettering})
    _update_item(look_id, meta, subjects, len(refs))
    step("Done")
    return {"kind": "looks", "id": look_id}


# --------------------------------------------------------------------------- the view and the actions


def trace_view(look_id: str) -> LookTrace:
    meta = _meta(look_id)
    d = look_dir(look_id)
    td = _tdir(look_id)
    rows = read_json(td / "subjects.json")
    rows = rows if isinstance(rows, list) else None
    state = _state(look_id)
    refs = []
    for n, rel in enumerate(meta.get("refs") or [], 1):
        ui = read_json(td / "refs" / f"{n}_ui.json")
        refs.append(TracedRef(n=n, original=_url(look_id, rel), clean=_surl(look_id, f"trace/refs/{n}_clean.png"),
                              repainted=float(ui.get("repainted") or 0) if isinstance(ui, dict) else 0.0,
                              textfree=_surl(look_id, f"trace/refs/{n}_textfree.png"),
                              lettering=float((state.get("lettering") or {}).get(str(n)) or 0)))
    subjects = []
    for r in sorted(rows or [], key=lambda r: (KIND_ORDER.get(r.get("kind"), 9), r.get("ref", 0))):
        base = f"trace/{r['id']}"
        subjects.append(TracedSubject(
            id=r["id"], ref=r["ref"], name=r["name"], kind=r["kind"],
            crop=_surl(look_id, f"{base}/crop.png") or _url(look_id, f"{base}/crop.png"),
            tidy=_surl(look_id, f"{base}/tidy.png"), svg=_surl(look_id, f"{base}/tidy.svg"),
            compare=_surl(look_id, f"{base}/compare.png"), parts_sheet=_surl(look_id, f"{base}/parts_sheet.png"),
            parts=[TracedPart(id=x["id"], name=x.get("name") or x["id"], kind=x.get("kind") or "")
                   for x in r.get("parts") or [] if isinstance(x, dict) and "id" in x],
            paths=r.get("paths"), diff=r.get("diff"), error=r.get("error"),
            before=_surl(look_id, f"{base}/before.png"), hidden=r.get("hidden"), hidden_line=r.get("hidden_line"),
            flag=r.get("flag"), guessed=r.get("guessed"), held_by=r.get("held_by"),
            clean=_surl(look_id, f"{base}/clean.png"), clean_shapes=r.get("clean_shapes"),
            type=TracedType(**r["type"]) if isinstance(r.get("type"), dict) else None))
    stage = "approved" if state.get("approved") else ("review" if rows is not None else "none")
    cast = cast_state(look_id)
    names = {r["id"]: r.get("name") or r["id"] for r in rows or []}
    return LookTrace(stage=stage, refs=refs, subjects=subjects, traced_at=state.get("traced_at"),
                     cast=cast["enabled"], can_cast=cast["possible"], cast_note=cast["why"],
                     cast_faces=[names.get(f, f) for f in cast["faces"]])


def cast_state(look_id: str) -> dict:
    """Whether stories in this look build their characters with the look's own shapes and proportions
    (reelgen/looktrace/kit.py). `possible`: the look's rules could be measured on at least one of its characters
    (trace/kit.json has a face); `enabled`: the creator switched it on (look.json `cast_from_drawings`) and it is
    possible. `faces`: the subjects it can build from."""
    try:
        meta = _meta(look_id)
    except (KeyError, ValueError):
        return {"enabled": False, "possible": False, "why": "There is no such look", "faces": []}
    rows = read_json(_tdir(look_id) / "subjects.json")
    kit = read_json(_tdir(look_id) / "kit.json")
    faces = list((kit.get("faces") or {})) if isinstance(kit, dict) else []
    if faces:
        why = None
    elif not isinstance(rows, list):
        why = "Trace the screenshots first"
    elif not isinstance(kit, dict):
        why = "Trace the screenshots again to measure how this artist builds a character"
    else:
        why = ("No face in these screenshots could be measured. It needs a character facing the camera with open, "
               "round eyes and an uncovered face")
    return {"enabled": bool(meta.get("cast_from_drawings")) and bool(faces), "possible": bool(faces), "why": why,
            "faces": faces}


def cast_dir(look_id: str | None) -> Path | None:
    """The look's folder when its stories cast from its own drawings, else None."""
    if not look_id or not (look_dir(look_id) / "look.json").is_file():
        return None
    return look_dir(look_id) if cast_state(look_id)["enabled"] else None


def set_cast(look_id: str, enabled: bool) -> LookTrace:
    meta = _meta(look_id)
    if enabled and not cast_state(look_id)["possible"]:
        raise ValueError(cast_state(look_id)["why"] or "This look cannot build characters yet")
    _write_json(look_dir(look_id) / "look.json", {**meta, "cast_from_drawings": bool(enabled)})
    return trace_view(look_id)


def add_refs(look_id: str, images: list) -> Task:
    """Add reference screenshots to a look, draft or approved, and trace it again: the new screenshots are cleaned
    and traced, and the look's rules are measured again on every character. More kinds of people in the screenshots
    (an adult, an elder, someone full-length, a closed mouth) are what turn the maker's guesses into measurements."""
    meta = _meta(look_id)
    d = look_dir(look_id)
    refs = list(meta.get("refs") or [])
    if len(refs) + len(images) > MAX_REFS:
        raise ValueError(f"A look can have at most {MAX_REFS} screenshots; this one has {len(refs)}")
    decoded = [_decode_image(img) for img in images]            # all or nothing: nothing is written on a bad image
    n = max([int(m.group(1)) for r in refs if (m := re.search(r"ref_(\d+)\.", r))] or [0])
    item = read_json(d / "item.json")
    gallery = list(item.get("gallery") or []) if isinstance(item, dict) else []
    (d / "refs").mkdir(parents=True, exist_ok=True)
    for raw, ext in decoded:
        n += 1
        rel = f"refs/ref_{n}.{ext}"
        (d / rel).write_bytes(raw)
        refs.append(rel)
        gallery.append({"label": f"Reference {n}", "src": _url(look_id, rel)})
    _write_json(d / "look.json", {**meta, "refs": refs})
    if isinstance(item, dict):
        _write_json(d / "item.json", {**item, "gallery": gallery})
    return start_trace(look_id)


def start_trace(look_id: str, fresh: bool = False) -> Task:
    meta = _meta(look_id)               # an approved look can be traced again too (after adding screenshots)
    d = look_dir(look_id)
    if not any((d / r).is_file() for r in meta.get("refs") or []):
        raise ValueError("Add screenshots to trace from")
    state = _state(look_id)
    if state:
        _write_json(_tdir(look_id) / "state.json", {**state, "approved": False})
    return tasks.create("trace_look", f"Tracing the {meta['name']} look", {"look_id": look_id, "fresh": bool(fresh)})


def approve_trace(look_id: str) -> LookTrace:
    _meta(look_id)
    rows = read_json(_tdir(look_id) / "subjects.json")
    ok = [r for r in rows or [] if isinstance(r, dict) and r.get("traced") and not r.get("error")]
    if not ok:
        raise ValueError("There is nothing traced to approve")
    _write_json(_tdir(look_id) / "state.json", {**_state(look_id), "approved": True})
    return trace_view(look_id)
