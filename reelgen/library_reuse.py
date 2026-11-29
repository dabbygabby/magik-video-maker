"""Library reuse (characters and places): when a new studio story's bible is written, match each new character and place
against the shared library items of the same look and reuse a drawing that truly fits. Everything else is drawn new, as
before; a fresh drawing is always the fallback, so nothing here may fail the bible step. Props are out of scope."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen import views
from reelgen.llm import LLM
from reelgen.studio import library, sound_family, stories
from reelgen.svgkit import SET_GROUPS, SET_VIEWBOX, set_ground_y

POSES = ("sitting", "kneeling", "lying")      # the pose drawings a character may have (story_design.POSE_NAMES)
VISUAL_FIELDS = ("look", "outfit", "accessories", "palette", "signature", "stance")
SHORT = 200
KINDS = ("cast", "sets")

_ROW = {"type": "object", "additionalProperties": False, "required": ["id", "library_id", "confidence", "why"],
        "properties": {"id": {"type": "string"}, "library_id": {"type": "string"},
                       "confidence": {"type": "number"}, "why": {"type": "string"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["characters", "settings"],
          "properties": {"characters": {"type": "array", "items": _ROW}, "settings": {"type": "array", "items": _ROW}}}


def _short(v: Any, n: int = SHORT) -> Any:
    if isinstance(v, str):
        return v if len(v) <= n else v[: n - 1].rstrip() + "…"
    if isinstance(v, list):
        return [_short(x, n) for x in v[:8]]
    if isinstance(v, dict):
        return {k: _short(x, n) for k, x in v.items()}
    return v


def _preview_file(folder: Path, item: Any) -> Path | None:
    name = (item.preview or "").split("?")[0].rsplit("/", 1)[-1]
    f = folder / name
    return f if name.endswith(".svg") and f.is_file() else None


def cast_files(folder: Path, main: Path) -> dict[str, Path]:
    """The turned views and poses of a library character: only `<front stem>_<view or pose>.svg` (a folder may hold
    strays of another character)."""
    out = {}
    for kind in (*views.VIEWS, *POSES):
        f = folder / f"{main.stem}_{kind}.svg"
        if f.is_file() and f != main:
            out[kind] = f
    return out


def set_files(folder: Path, item: Any, main: Path) -> dict[str, Path]:
    """The angle drawings of a library place, by angle name: `<set prefix>_<angle>.svg`, where the prefix is the
    preview's stem without its own angle."""
    tags = sorted((t for t in item.tags if main.stem.endswith(f"_{t}")), key=len, reverse=True)
    prefix = main.stem[: -len(tags[0]) - 1] if tags else main.stem
    out = {}
    for angle in item.tags:
        f = folder / f"{prefix}_{angle}.svg"
        if f.is_file():
            out[angle] = f
    if not out:
        out[tags[0] if tags else "wide"] = main
    return out


def _origin_setting(item: Any, files: dict[str, Path], lib: Path) -> dict | None:
    """The setting of the item's origin story that these drawings came from (its full description)."""
    if not item.origin:
        return None
    names = {f.name for f in files.values()}
    for base in (library.WORK, lib / "archive" / "stories"):
        bible = stories.read_json(base / f"{item.origin}-design" / "bible.json")
        if not isinstance(bible, dict):
            continue
        for s in bible.get("settings") or []:
            drawn = {Path(str(a.get("svg") or "")).name for a in (s.get("angles") or {}).values()}
            if drawn & names:
                return s
    return None


def _own(item: Any, story_id: str | None) -> bool:
    """An item collected from this very story (its origin, or used by no other story): never a candidate for it."""
    if not story_id:
        return False
    used = {u.story or u.job for u in item.used_in or []} - {None, ""}
    return item.origin == story_id or (bool(used) and used <= {story_id, f"{story_id}-p1"})


def candidates(kind: str, look: str, lib: Path | None = None, exclude: str | None = None) -> list[dict]:
    """Live library items of this look with a preview drawing, as short dicts for the prompt; `exclude`: a story id
    whose own items are left out (a redone bible must not "reuse" its own first drawings)."""
    lib = lib or library.LIB
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    out = []
    for item in library.list_items(kind, lib):
        folder = lib / kind / item.id
        main = _preview_file(folder, item)
        if item.look != look or main is None or _own(item, exclude):
            continue
        if kind == "cast":
            spec = stories.read_json(folder / "spec.json") or {}
            extra = cast_files(folder, main)
            row = {"id": item.id, "name": item.name,
                   **{k: spec.get(k) for k in ("age", "look", "outfit", "accessories", "palette", "signature") if spec.get(k)},
                   "views": [v for v in views.VIEWS if v in extra], "poses": [p for p in POSES if p in extra]}
        else:
            files = set_files(folder, item, main)
            facts = {f.label.lower(): f.value for f in item.facts if f.label in ("Time of day", "Lighting")}
            layers = [f"{f.label.lower()}: {f.value}" for f in item.facts
                      if f.label in ("Background", "Midground", "Foreground")]
            row = {"id": item.id, "name": item.name, "summary": item.summary, "tags": list(files), **facts,
                   "layers": layers}
            origin = _origin_setting(item, files, lib)
            if origin and origin.get("description"):
                row["description"] = origin["description"]
        out.append(_short(row))
    return out


def _text(v: Any) -> str:
    if isinstance(v, dict):
        return " ".join(_text(x) for k, x in v.items() if k != "id")
    if isinstance(v, (list, tuple)):
        return " ".join(_text(x) for x in v)
    return str(v or "")


def shortlist(item_text: str, cands: list[dict], k: int = 10) -> list[dict]:
    """The k candidates sharing most words with the new item (ties keep the library's order)."""
    mine = sound_family._words(item_text)
    scored = [(len(mine & sound_family._words(_text(c))), -i, c) for i, c in enumerate(cands)]
    scored.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return [c for _, _, c in scored[:k]]


def _char_text(c: dict) -> dict:
    return _short({k: c.get(k) for k in ("name", "role", "age", "look", "outfit", "accessories", "signature") if c.get(k)})


def _set_text(s: dict) -> dict:
    return _short({k: s.get(k) for k in ("name", "description", "time_of_day", "lighting", "background", "midground")
                   if s.get(k)})


def _validator(asked: dict[str, dict[str, list[str]]]) -> Callable[[Any], None]:
    def check(data: Any) -> None:
        if not isinstance(data, dict):
            raise ValueError("answer a JSON object")
        errs: list[str] = []
        for key in ("characters", "settings"):
            ids = asked[key]
            rows = data.get(key)
            if not isinstance(rows, list):
                errs.append(f"{key} must be a list")
                continue
            seen, used = [], []
            for r in rows:
                rid = r.get("id") if isinstance(r, dict) else None
                seen.append(rid)
                if rid not in ids:
                    errs.append(f"{key}: {rid!r} is not one of {sorted(ids)}")
                    continue
                lib_id, conf = r.get("library_id"), r.get("confidence")
                if not isinstance(lib_id, str) or (lib_id and lib_id not in ids[rid]):
                    errs.append(f"{key} {rid}: library_id {lib_id!r} is not one of its candidates {ids[rid]}")
                elif lib_id:
                    used.append(lib_id)
                if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
                    errs.append(f"{key} {rid}: confidence must be 0 to 1")
            errs += [f"{key}: answer {rid!r} exactly once" for rid in ids if seen.count(rid) != 1]
            errs += [f"{key}: library item {u!r} is used more than once" for u in sorted({u for u in used if used.count(u) > 1})]
        if errs:
            raise ValueError("; ".join(errs))
    return check


def match(bible: dict, look: str, cfg: dict, llm: Any = None, lib: Path | None = None, log_dir: Path | None = None,
          story_id: str | None = None) -> dict:
    """One call: which new characters and places reuse which library item. Only items with shortlisted candidates are
    asked. Returns {"characters": [...], "settings": [...]}: the matches at or above `library_reuse_min`."""
    chars, sets_ = [], []
    asked: dict[str, dict[str, list[str]]] = {"characters": {}, "settings": {}}
    cast_c, set_c = candidates("cast", look, lib, story_id), candidates("sets", look, lib, story_id)
    for c in bible.get("characters") or []:
        if c.get("library_id"):
            continue
        text = _char_text(c)
        short = shortlist(_text(text), cast_c)
        if short:
            chars.append({"id": c["id"], **text, "candidates": short})
            asked["characters"][c["id"]] = [x["id"] for x in short]
    for s in bible.get("settings") or []:
        if s.get("library_id") or s.get("angles"):
            continue
        text = _set_text(s)
        short = shortlist(_text(text), set_c)
        if short:
            sets_.append({"id": s["id"], **text, "candidates": short})
            asked["settings"][s["id"]] = [x["id"] for x in short]
    if not chars and not sets_:
        return {"characters": [], "settings": []}
    llm = llm or LLM(cfg, log_dir or Path("work/_library_reuse"))
    dump = lambda x: json.dumps(x, ensure_ascii=False, indent=1)  # noqa: E731
    got = llm.ask("library_reuse", {"look": look, "characters": dump(chars), "settings": dump(sets_)}, schema=SCHEMA,
                  model=cfg["model_default"], effort="low", max_tokens=6000, retries=2, validate=_validator(asked))
    low = cfg.get("library_reuse_min", 0.8)
    return {k: [r for r in got.get(k) or [] if r.get("library_id") and r.get("confidence", 0) >= low]
            for k in ("characters", "settings")}


def _viewbox(svg: str) -> list[float]:
    m = re.search(r'viewBox\s*=\s*"([^"]+)"', svg)
    nums = [float(x) for x in re.split(r"[\s,]+", m.group(1).strip())] if m else []
    return nums[2:4] if len(nums) == 4 else []


def apply(story_id: str, bible_path: Path, result: dict, lib: Path | None = None) -> dict:
    """Reuse the kept matches in the bible: a character takes its library item's looks and `library_id` (the story's
    own id, name, role, age and personality stay); a place copies the item's angle drawings into the story's design
    folder and records them as drawn. Writes the bible and returns what it recorded in `bible["reuse"]`."""
    lib = lib or library.LIB
    bible_path = Path(bible_path)
    bible = stories.read_json(bible_path)
    record: dict[str, list] = {"characters": [], "settings": []}
    chars = {c["id"]: c for c in bible.get("characters") or []}
    for r in result.get("characters") or []:
        c = chars.get(r["id"])
        spec = stories.read_json(lib / "cast" / r["library_id"] / "spec.json")
        if c is None or not isinstance(spec, dict):
            continue
        c.update({k: spec[k] for k in VISUAL_FIELDS if k in spec})
        c["library_id"] = r["library_id"]
        record["characters"].append({"id": c["id"], "library_id": r["library_id"],
                                     "confidence": r.get("confidence"), "why": r.get("why", "")})
    places = {s["id"]: s for s in bible.get("settings") or []}
    for r in result.get("settings") or []:
        s = places.get(r["id"])
        if s is None:
            continue
        folder = lib / "sets" / r["library_id"]
        try:
            item = library.get_item("sets", r["library_id"], lib)
        except KeyError:
            continue
        main = _preview_file(folder, item)
        if main is None:
            continue
        files = set_files(folder, item, main)
        origin = _origin_setting(item, files, lib) or {}
        (bible_path.parent / "sets").mkdir(parents=True, exist_ok=True)
        angles = {}
        for angle, src in files.items():
            text = src.read_text(encoding="utf-8")
            rel = f"sets/{s['id']}_{angle}.svg"
            (bible_path.parent / rel).write_text(text, encoding="utf-8")
            entry = {"svg": rel, "viewbox": _viewbox(text) or list(SET_VIEWBOX), "ground_y": set_ground_y(text),
                     "layers": list(SET_GROUPS), "description": ""}
            cam = ((origin.get("angles") or {}).get(angle) or {}).get("camera")
            if cam:
                entry["camera"] = cam
            angles[angle] = entry
        s["angles"] = angles
        s["library_id"] = r["library_id"]
        record["settings"].append({"id": s["id"], "library_id": r["library_id"], "confidence": r.get("confidence"),
                                   "why": r.get("why", ""), "angles": list(angles)})
    bible["reuse"] = {**record, "at": datetime.now().isoformat(timespec="seconds")}
    stories.write_json(bible_path, bible)
    return bible["reuse"]


def reuse(story_id: str, cfg: dict, step: Callable[[str], Any] = print, llm: Any = None,
          lib: Path | None = None) -> dict | None:
    """Reuse library drawings in a story's fresh bible. Never raises: on any error (or nothing to reuse) the story
    simply gets its fresh drawings."""
    try:
        if not cfg.get("library_reuse", True):
            return None
        raw = stories.load_raw(story_id)
        if raw.get("cast_from") or not raw.get("look"):
            return None
        look = raw["look"]
        if not candidates("cast", look, lib, story_id) and not candidates("sets", look, lib, story_id):
            return None
        bp = stories.abs_path(raw["bible"])
        bible = stories.read_json(bp)
        if not isinstance(bible, dict):
            return None
        result = match(bible, look, cfg, llm, lib, stories.story_dir(story_id) / "llm", story_id)
        if not result["characters"] and not result["settings"]:
            return None
        record = apply(story_id, bp, result, lib)
        names = {x["id"]: x.get("name") or x["id"] for k in ("characters", "settings") for x in bible.get(k) or []}
        step("Reused from the library: " + ", ".join(names.get(r["id"], r["id"])
                                                      for k in ("characters", "settings") for r in record[k]))
        return record
    except Exception as exc:  # noqa: BLE001 - a fresh drawing is always the fallback
        try:
            step(f"Library reuse skipped: {exc}")
        except Exception:  # noqa: BLE001
            pass
        return None
