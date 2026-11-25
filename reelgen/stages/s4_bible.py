"""S4: story bible (characters, settings, style) + one layered SVG per character."""
from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console

from reelgen.config import ROOT
from reelgen.job import Job, StageError, rel
from reelgen.llm import LLM

NAME = "bible"
OUTPUTS = ["bible.json"]

ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": list(props), "properties": props}


_S = {"type": "string"}
_SL = {"type": "array", "items": {"type": "string"}}

BIBLE_SCHEMA = _obj({
    "story": _obj({k: _S for k in ("title", "logline", "genre", "mood", "part_summary")}),
    "style": _obj({k: _S for k in ("ground", "ink", "accent", "shadow", "lighting", "texture",
                                    "motion", "mood_rules")}),
    "characters": {"type": "array", "items": _obj({
        "id": _S, "name": _S, "role": _S, "age": _S, "look": _S, "outfit": _S,
        "accessories": _SL,
        "palette": _obj({k: _S for k in ("skin", "hair", "outfit", "outfit_accent", "detail")}),
        "personality": _S, "acting_notes": _S, "gestures": _SL,
        # appeal (decision 0040): the feature the drawing pushes, and how they stand when not acting
        "signature": _S, "stance": {"type": "string", "enum": ["hip", "pocket", "loose"]},
        "scale": {"type": "number"},
    })},
    "settings": {"type": "array", "items": _obj({
        "id": _S, "name": _S, "description": _S, "time_of_day": _S, "lighting": _S,
        "palette": _SL, "background": _SL, "midground": _SL, "foreground": _SL,
    })},
})

SVG_SCHEMA = _obj({"svg": _S, "notes": _S})


def _nonempty(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def validate_bible(data: dict) -> None:
    errs: list[str] = []

    def color(where: str, v) -> None:
        if not (isinstance(v, str) and HEX_RE.match(v)):
            errs.append(f"{where} must be a #rrggbb hex colour, got {v!r}")

    def strings(where: str, d: dict, keys) -> None:
        for k in keys:
            if not _nonempty(d.get(k)):
                errs.append(f"{where}.{k} must be a non-empty string")

    story = data.get("story") or {}
    strings("story", story, ("title", "logline", "genre", "mood", "part_summary"))
    style = data.get("style") or {}
    strings("style", style, ("lighting", "texture", "motion", "mood_rules"))
    for k in ("ground", "ink", "accent", "shadow"):
        color(f"style.{k}", style.get(k))

    chars = data.get("characters") or []
    if not 2 <= len(chars) <= 4:
        errs.append(f"need 2-4 characters, got {len(chars)}")
    seen: set = set()
    for i, c in enumerate(chars):
        w = f"characters[{i}]"
        cid = c.get("id")
        if not (isinstance(cid, str) and ID_RE.match(cid)):
            errs.append(f"{w}.id {cid!r} must match {ID_RE.pattern}")
        elif cid in seen:
            errs.append(f"duplicate character id {cid!r}")
        seen.add(cid)
        strings(w, c, ("name", "role", "age", "look", "outfit", "personality", "acting_notes", "signature"))
        pal = c.get("palette") or {}
        for k in ("skin", "hair", "outfit", "outfit_accent", "detail"):
            color(f"{w}.palette.{k}", pal.get(k))
        sc = c.get("scale")
        if not isinstance(sc, (int, float)) or isinstance(sc, bool) or not 0.5 <= sc <= 1.5:
            errs.append(f"{w}.scale must be a number between 0.5 and 1.5, got {sc!r}")

    sets = data.get("settings") or []
    if not 2 <= len(sets) <= 3:
        errs.append(f"need 2-3 settings, got {len(sets)}")
    seen = set()
    for i, s in enumerate(sets):
        w = f"settings[{i}]"
        sid = s.get("id")
        if not (isinstance(sid, str) and ID_RE.match(sid)):
            errs.append(f"{w}.id {sid!r} must match {ID_RE.pattern}")
        elif sid in seen:
            errs.append(f"duplicate setting id {sid!r}")
        seen.add(sid)
        strings(w, s, ("name", "description", "time_of_day", "lighting"))
        pal = s.get("palette") or []
        if not 3 <= len(pal) <= 6:
            errs.append(f"{w}.palette needs 3-6 colours, got {len(pal)}")
        for j, v in enumerate(pal):
            color(f"{w}.palette[{j}]", v)
    if errs:
        raise ValueError("; ".join(errs))


def _mmss(t: float) -> str:
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def _transcript_text(segments: list[dict], every: int = 20) -> str:
    lines = []
    for i, s in enumerate(segments):
        text = s["text"].strip()
        if not text:
            continue
        if i % every == 0:
            lines.append(f"[{_mmss(s['start'])}] {text}")
        else:
            lines.append(text)
    return "\n".join(lines)


def _abs(p: str) -> Path:
    path = Path(p).expanduser()
    return path if path.is_absolute() else ROOT / path


def _finish(job: Job, cfg: dict, bible: dict, svgs: dict, say) -> None:
    from reelgen.preview import render_previews

    chars_dir = job.dir / "characters"
    previews = render_previews(cfg, bible, svgs, chars_dir)
    kept = {k: v for k, v in (bible.get("previews") or {}).items() if k.startswith("poses_")}
    bible["previews"] = {k: rel_in_job(job, Path(v)) for k, v in previews.items()}
    for k, v in kept.items():
        if (job.dir / v).exists():
            bible["previews"][k] = v
    for k, v in bible["previews"].items():
        say(f"preview {k}: {v}")


def rel_in_job(job: Job, p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(job.dir.resolve()))
    except ValueError:
        return str(p)


def _svg_refs(node) -> list[str]:
    """Every job-relative `.svg` path stored in a bible (views, poses, props, set angles)."""
    out = []
    if isinstance(node, dict):
        for v in node.values():
            out += _svg_refs(v)
    elif isinstance(node, list):
        for v in node:
            out += _svg_refs(v)
    elif isinstance(node, str) and node.endswith(".svg") and "<" not in node and not node.startswith("/"):
        out.append(node)
    return out


def _reuse(job: Job, cfg: dict, say) -> None:
    from reelgen.svgkit import validate_svg

    src = _abs(job.bible)
    if not src.exists():
        raise StageError(f"--bible file not found: {src}")
    import json
    bible = json.loads(src.read_text())
    cdir = job.dir / "characters"
    for f in (src.parent / "characters").glob("poses_*.png"):
        shutil.copyfile(f, cdir / f.name)
    svgs = {}
    for c in bible.get("characters", []):
        f = src.parent / "characters" / f"{c['id']}.svg"
        if not f.exists():
            raise StageError(f"reused bible is missing {f}")
        text = f.read_text()
        probs = validate_svg(text)
        if probs:
            raise StageError(f"reused SVG {c['id']} is invalid: " + "; ".join(probs))
        shutil.copyfile(f, cdir / f"{c['id']}.svg")
        svgs[c["id"]] = text
        for pose, pe in (c.get("poses") or {}).items():
            if pose == "standing" or ((pe or {}).get("hose") and not (pe or {}).get("svg")):
                continue                      # a stance the rig plays has no drawing of its own (docs/rig.md)
            pf = src.parent / "characters" / f"{c['id']}_{pose}.svg"
            if pf.exists():
                shutil.copyfile(pf, cdir / pf.name)
            else:
                raise StageError(f"reused bible is missing pose drawing {pf}")
    # design kit v2 files (three-quarter views, rig-upgraded drawings, props, set angles) are referenced by
    # job-relative paths, so the whole asset folders come along
    for sub in ("characters", "props", "sets"):
        if (src.parent / sub).is_dir():
            shutil.copytree(src.parent / sub, job.dir / sub, dirs_exist_ok=True)
    missing = [r for r in _svg_refs(bible) if not (job.dir / r).exists()]
    if missing:
        raise StageError("reused bible points at missing drawings: " + ", ".join(sorted(set(missing))))
    _finish(job, cfg, bible, svgs, say)
    bible["reused_from"] = rel(src)
    job.write_json("bible.json", bible)


def run(job: Job, cfg: dict) -> None:
    console = Console()
    say = console.print
    (job.dir / "characters").mkdir(parents=True, exist_ok=True)
    if job.bible:
        return _reuse(job, cfg, say)

    from reelgen.preview import geometry_problems, measure_svgs, render_previews  # noqa: F401
    from reelgen.svgkit import parts_info, validate_svg

    tr = job.read_json("transcript.json")
    sel = job.read_json("select.json")
    model = cfg.get("model_bible", cfg["model_compose"])
    llm = LLM(cfg, job.llm_dir)

    from reelgen import styles
    style_name = job.extra.get("style") or cfg.get("style_direction") or styles.DEFAULT
    bible = llm.ask("s4_bible", {
        "house_style": styles.section(style_name, "House style"),
        "title": sel.get("title", ""),
        "transcript": _transcript_text(tr["segments"]),
        "part_label": sel.get("part_label", "PART 1"),
        "part_start": _mmss(sel["start"]),
        "part_end": _mmss(sel["end"]),
        "part_text": " ".join(s["text"].strip() for s in sel.get("segments", [])),
    }, schema=BIBLE_SCHEMA, model=model, effort="high", max_tokens=32000,
        validate=validate_bible, retries=1)
    bible["style"]["direction"] = style_name
    say(f"bible: {len(bible['characters'])} characters, {len(bible['settings'])} settings, style {style_name}")

    def make_validator(cid: str):
        def validate(data):
            probs = validate_svg(data["svg"])
            if not probs:
                m = measure_svgs(cfg, {cid: data["svg"]})
                probs = geometry_problems(m[cid])
            if probs:
                raise ValueError("; ".join(probs))
        return validate

    def one(c: dict):
        attempts = {"n": 0}
        inner = make_validator(c["id"])

        def validate(data):
            attempts["n"] += 1
            inner(data)

        try:
            data = llm.ask("s4_character_svg",
                           {"character": c, "style": bible["style"], "mood": bible["story"]["mood"]},
                           schema=SVG_SCHEMA, model=model, effort="high", max_tokens=32000,
                           validate=validate, retries=2)
        except StageError as e:
            say(f"[red]✗ {c['id']}[/red]  {e}")
            return c["id"], None, str(e)
        n = attempts["n"]
        say(f"✓ {c['id']}  {len(data['svg'].encode()) / 1024:.1f} KB  {n} attempt{'s' if n != 1 else ''}")
        return c["id"], data, None

    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(one, bible["characters"]))

    svgs: dict[str, str] = {}
    failed = []
    cdir = job.dir / "characters"
    for cid, data, err in results:
        if data is None:
            failed.append(f"{cid}: {err}")
            continue
        (cdir / f"{cid}.svg").write_text(data["svg"])
        svgs[cid] = data["svg"]
    if failed:
        raise StageError("could not draw " + " | ".join(failed))

    measured = measure_svgs(cfg, svgs)
    for (cid, data, _), c in zip(results, bible["characters"]):
        info = parts_info(svgs[cid])
        c["svg"] = f"characters/{cid}.svg"
        c["rig"] = {"pivots": info.get("pivots"), "accessories": info.get("accessories"),
                    "bbox": measured.get(cid, {}).get("bbox")}
        c["design_notes"] = data["notes"]

    _finish(job, cfg, bible, svgs, say)
    bible["model"] = model
    bible["source"] = {"video": job.video, "transcript": job.transcript}
    job.write_json("bible.json", bible)
