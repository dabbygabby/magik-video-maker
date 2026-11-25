"""New look: make a design language (look.md, style.json, render.json) from a description and reference screenshots.

Files under `library/looks/<id>/`: `look.json` (status draft | ready, refs, notes), `look.md` (House style / Sets /
Motion, written by Claude), `render.json` (grain, vignette, dust, caption, texture), `style.json` (the bible style block
the drawing prompts read), `refs/` (the screenshots), `sample/` (a sample character, set, frame and sheet) and `item.json`.
A look with screenshots is written from them first (so stories can use it within minutes), then traced (look_trace.py).
Once its files are written `styles.names()` lists it, draft or approved (decision 0027), so New story and New character
can pick it at once; approving it marks it reviewed.
"""
from __future__ import annotations

import base64
import binascii
import html
import io
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen import design, look_motion, look_source, preview, sound_match, sound_profile, styles
from reelgen.config import ROOT
from reelgen.llm import LLM
from reelgen.studio import drawing, library, tasks
from reelgen.studio.library import _facts, new_item_id, read_json, truncate, write_studio_item
from reelgen.studio.schemas import (LibraryItem, LookApplied, LookMotion, LookSource, LookSourceFrame,
                                    LookSourceLink, NewLookRequest, Task)

Step = Callable[[str], None]

MAX_IMAGE_BYTES = 5 * 1024 * 1024
HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")
SAMPLE_SET = "sample_set"
SAMPLE_ANGLE = {"wide": {"ground_y": 1500}}   # brief and description come from the sample


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


_S = {"type": "string"}
_B = {"type": "boolean"}
_HEX = {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}

LOOK_SCHEMA = _obj({
    "summary": _S, "house_style": _S, "sets": _S, "motion": _S,
    "style": _obj({"ground": _HEX, "ink": _HEX, "accent": _HEX, "shadow": _HEX,
                   "lighting": _S, "texture": _S, "motion": _S, "mood_rules": _S,
                   "cartoon": {"type": "number"},              # the cartoony dial, 0-1 (decision 0037)
                   "on_twos": _B,                              # characters' poses every other frame (decision 0038)
                   "smear": {"type": "string", "enum": ["stretch", "multiples"]}}),   # how fast moves smear (0042)
    "palette": {"type": "array", "items": _HEX},
    "render": _obj({
        "grain": _B, "vignette": _B, "dust": _B,
        "caption": {"type": "string", "enum": list(styles.CAPTIONS)}, "caption_band_dark": _B,
        "texture": _obj({"kind": {"type": "string", "enum": list(styles.TEXTURES)},
                         "strength": {"type": "number"}, "scale": {"type": "number"},
                         "blend": {"type": "string", "enum": list(styles.TEXTURE_BLENDS)}}),
    }),
    "sample": _obj({k: _S for k in ("character_name", "character_brief", "setting_name", "setting_description",
                                    "caption", "sticker")}),
})


def validate_look(data: Any) -> None:
    """Raise ValueError (so LLM.ask retries) when the answer breaks a rule the schema can't express."""
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    for key in ("summary", "house_style", "sets", "motion"):
        if not str(data.get(key) or "").strip():
            raise ValueError(f"`{key}` is empty")
    style = data.get("style") or {}
    for key in ("ground", "ink", "accent", "shadow"):
        if not HEX6.match(str(style.get(key) or "")):
            raise ValueError(f"style.{key} must be a #rrggbb colour, got {style.get(key)!r}")
    c = style.get("cartoon")
    if c is not None and (isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1):
        raise ValueError(f"style.cartoon must be a number from 0 to 1, got {c!r}")
    if style.get("on_twos") is not None and not isinstance(style.get("on_twos"), bool):
        raise ValueError(f"style.on_twos must be true or false, got {style.get('on_twos')!r}")
    if style.get("smear") is not None and style.get("smear") not in ("stretch", "multiples"):
        raise ValueError(f"style.smear must be \"stretch\" or \"multiples\", got {style.get('smear')!r}")
    palette = data.get("palette")
    if not isinstance(palette, list) or not 5 <= len(palette) <= 9:
        raise ValueError("palette must list 5 to 9 colours")
    for c in palette:
        if not HEX6.match(str(c)):
            raise ValueError(f"palette colour {c!r} is not #rrggbb")
    r = data.get("render") or {}
    for key in ("grain", "vignette", "dust", "caption_band_dark"):
        if not isinstance(r.get(key), bool):
            raise ValueError(f"render.{key} must be true or false")
    if r.get("caption") not in styles.CAPTIONS:
        raise ValueError(f"render.caption must be one of {', '.join(styles.CAPTIONS)}")
    tex = r.get("texture") or {}
    if tex.get("kind") not in styles.TEXTURES:
        raise ValueError(f"render.texture.kind must be one of {', '.join(styles.TEXTURES)}")
    if tex.get("blend") not in styles.TEXTURE_BLENDS:
        raise ValueError(f"render.texture.blend must be one of {', '.join(styles.TEXTURE_BLENDS)}")
    if not isinstance(tex.get("strength"), (int, float)) or not 0 <= tex["strength"] <= 0.6:
        raise ValueError("render.texture.strength must be a number from 0 to 0.6")
    if not isinstance(tex.get("scale"), (int, float)) or not 0.5 <= tex["scale"] <= 3:
        raise ValueError("render.texture.scale must be a number from 0.5 to 3")
    sample = data.get("sample") or {}
    for key in ("character_name", "character_brief", "setting_name", "setting_description", "caption", "sticker"):
        if not str(sample.get(key) or "").strip():
            raise ValueError(f"sample.{key} is empty")
    if len(str(sample["sticker"]).split()) > 3:
        raise ValueError("sample.sticker must be at most 3 words")


# --------------------------------------------------------------------------- files


def look_dir(look_id: str) -> Path:
    if Path(look_id).name != look_id or look_id.startswith("."):
        raise KeyError(f"looks/{look_id}")
    return library.LIB / "looks" / look_id


def _url(look_id: str, rel: str) -> str:
    return f"{library.URL_PREFIX}/looks/{look_id}/{rel}"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _meta(look_id: str) -> dict:
    d = look_dir(look_id)
    item = read_json(d / "item.json")
    meta = read_json(d / "look.json")
    if not isinstance(item, dict) or item.get("source") != "studio" or not isinstance(meta, dict):
        raise KeyError(f"looks/{look_id}")
    return meta


def _decode_image(img: Any) -> tuple[bytes, str]:
    """(bytes, extension) of a real PNG / JPEG / WebP of at most 5 MB; WebP is converted to PNG. ValueError otherwise."""
    name = img.filename
    try:
        raw = base64.b64decode(img.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(f"{name}: the image data is not valid base64") from None
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(f"{name}: the image is larger than 5 MB")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw, "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return raw, "jpg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        try:   # the model reads PNG and JPEG, so a WebP screenshot is stored as PNG
            from PIL import Image
            buf = io.BytesIO()
            Image.open(io.BytesIO(raw)).convert("RGBA").save(buf, "PNG")
            return buf.getvalue(), "png"
        except Exception:  # noqa: BLE001
            raise ValueError(f"{name}: could not read this WebP image; use PNG or JPEG") from None
    raise ValueError(f"{name}: only PNG, JPEG or WebP images are accepted")


def _fresh_id(name: str) -> str:
    taken = set(styles.names(include_drafts=True))
    cand = new_item_id("looks", name)
    while cand in taken:
        cand = new_item_id("looks", f"{cand}_look")
    return cand


def create_look(req: NewLookRequest) -> Task:
    """Save the screenshots and a draft record, then start drafting the look in a worker."""
    decoded = [_decode_image(img) for img in req.images]   # all or nothing: nothing is written on a bad image
    links = [{"url": u, "code": c, "status": "pending"} for u, c in look_source.parse_links(req.links)]
    name = req.name.strip()
    look_id = _fresh_id(name)
    d = look_dir(look_id)
    refs = []
    for i, (raw, ext) in enumerate(decoded, 1):
        rel = f"refs/ref_{i}.{ext}"
        (d / "refs").mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(raw)
        refs.append(rel)
    d.mkdir(parents=True, exist_ok=True)
    # refs: every picture the look is written and traced from = the uploads + the frames picked from the reels
    _write_json(d / "look.json", {"status": "draft", "name": name, "description": req.description.strip(),
                                  "created_at": _now(), "approved_at": None, "refs": refs, "uploads": refs,
                                  "links": links, "frames": [], "notes": []})
    _write_item(look_id, name, "Drafting…", [], _url(look_id, refs[0]) if refs else None,
                [{"label": f"Reference {i}", "src": _url(look_id, r)} for i, r in enumerate(refs, 1)], [])
    # write the look (look.md, style.json, render.json, sample) first so it can be picked at once; a look with
    # screenshots is then traced (looks v3, look_trace.py), which adds its drawings and kit
    return tasks.create("make_look", f"Making the {name} look",
                        {"look_id": look_id, "note": None, "then_trace": bool(refs or links)})


def _write_item(look_id: str, name: str, summary: str, palette: list[str], preview_url: str | None,
                gallery: list[dict], facts: list[dict], status: str = "draft") -> LibraryItem:
    old = read_json(look_dir(look_id) / "item.json")
    item = write_studio_item("looks", {
        "id": look_id, "name": name, "look": look_id, "summary": summary, "tags": [], "preview": preview_url,
        "audio": None, "gallery": gallery, "palette": palette, "facts": facts, "origin": "studio",
        "status": status})
    if isinstance(old, dict) and (old.get("used_in") or old.get("uses")):   # keep what a harvest recorded
        data = {**json.loads(item.model_dump_json()), **{k: old.get(k) for k in ("used_in", "uses", "last_used")}}
        (look_dir(look_id) / "item.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return LibraryItem(**data)
    return item


# --------------------------------------------------------------------------- the worker action


def _previous(look_id: str) -> dict | None:
    d = look_dir(look_id)
    if not (d / "look.md").is_file():
        return None
    out: dict[str, Any] = {}
    for key, title in (("house_style", "House style"), ("sets", "Sets"), ("motion", "Motion")):
        out[key] = styles.section(look_id, title)
    style = read_json(d / "style.json")
    item = read_json(d / "item.json")
    out["style"] = (style or {}).get("style") if isinstance(style, dict) else None
    out["palette"] = (item or {}).get("palette") if isinstance(item, dict) else None
    out["render"] = read_json(d / "render.json")
    out["sample"] = read_json(d / "sample" / "sample.json")
    return out


def _examples() -> dict[str, str]:
    prose = ROOT / "prompts" / "styles"
    return {
        "example_dark": (prose / "dark_storybook.md").read_text(encoding="utf-8"),
        "example_cartoon": (prose / "cartoon_stage.md").read_text(encoding="utf-8"),
        "example_style": json.dumps((read_json(ROOT / "library" / "looks" / "cartoon_stage" / "style.json") or {}).get("style")
                                    or _FALLBACK_STYLE, indent=2, ensure_ascii=False),
    }


_FALLBACK_STYLE = {"ground": "#f6efe0", "ink": "#1f2a44", "accent": "#f2b632", "shadow": "#d6cfc1", "lighting": "...",
                   "texture": "...", "motion": "...", "mood_rules": "...", "direction": "cartoon_stage"}


def _dial_fact(look_id: str) -> list[tuple[str, str]]:
    """The look's cartoony dial for its page (decision 0037), when it has one."""
    dial = look_motion.cartoon(look_id)
    st = look_motion.steps(look_id)
    return ([("Characters move", f"{look_motion.dial_text(dial[0])} ({dial[0]:g}, {dial[1]})")] if dial else []) + \
        ([("Poses", look_motion.steps_text(st[0]))] if st else [])


def _look_md(name: str, ans: dict) -> str:
    return (f"# {name}\n\n## House style\n{ans['house_style'].strip()}\n\n## Sets\n{ans['sets'].strip()}\n\n"
            f"## Motion\n{ans['motion'].strip()}\n")


def make_look(task: dict, cfg: dict, step: Step) -> dict:
    """Read the screenshots, write the look's files, draw the sample character, set and frame, leave a draft."""
    p = task["params"]
    look_id, note = p["look_id"], p.get("note")
    d = look_dir(look_id)
    meta = _meta(look_id)
    previous = _previous(look_id) if note else None
    if meta.get("links") and (p.get("refetch") or not look_source.read_candidates(d)):
        step("Fetching the reels")
        got = look_source.build(d, meta["links"], step)       # downloads, measures, picks frames (decision 0029)
        links = [{k: ln.get(k) for k in ("url", "code", "status", "error", "file", "audio", "creator")} for ln in got["links"]]
        meta = {**meta, "links": links, "frames": got["frames"], "refs": [*_uploads(meta), *got["frames"]]}
        _write_json(d / "look.json", meta)
        try:    # how the reels sound, matched by every story in the look's Sound step (decision 0036); never fatal
            sound_profile.measure_look(d, links, step, sound_profile._fetch_audio)
        except Exception as exc:  # noqa: BLE001
            step(f"Couldn't measure the reels' sound: {str(exc)[:120]}")
    refs = [d / r for r in meta.get("refs") or [] if (d / r).is_file()]
    step("Reading your screenshots")
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")
    ans = llm.ask("studio_look", {
        "name": meta["name"], "description": meta["description"], **_examples(),
        "texture_kinds": ", ".join(f'"{k}"' for k in styles.TEXTURES),
        "texture_blends": ", ".join(f'"{k}"' for k in styles.TEXTURE_BLENDS),
        "caption_kinds": ", ".join(f'"{k}"' for k in styles.CAPTIONS),
        "motion": look_motion.prompt_text(look_source.read_motion(d)),
    }, schema=LOOK_SCHEMA, images=refs,
        model=cfg.get("model_look") or cfg.get("model_compose") or cfg["model_default"],
        effort="medium", max_tokens=16000, note=note, previous=previous, validate=validate_look)

    (d / "look.md").write_text(_look_md(meta["name"], ans), encoding="utf-8")
    _write_json(d / "style.json", {"style": {**ans["style"], "direction": look_id}, "mood": ans["summary"]})
    _write_json(d / "render.json", ans["render"])
    notes = [*(meta.get("notes") or []), *([note.strip()] if note and note.strip() else [])]
    _write_json(d / "look.json", {**meta, "status": "draft", "notes": notes})

    sample = ans["sample"]
    shutil.rmtree(d / "sample", ignore_errors=True)
    (d / "sample").mkdir(parents=True)
    _write_json(d / "sample" / "sample.json", sample)
    frame_png, sheet_png = _make_sample(task, cfg, step, look_id, meta["name"], ans)

    old_item = read_json(d / "item.json") or {}
    traced = [g for g in old_item.get("gallery") or [] if "/trace/" in str(g.get("src", ""))]   # kept across a redo
    gallery = [{"label": "Sample frame", "src": _url(look_id, f"sample/{frame_png.name}")},
               {"label": "Look sheet", "src": _url(look_id, f"sample/{sheet_png.name}")},
               *[{"label": f"Reference {i}", "src": _url(look_id, r)} for i, r in enumerate(meta.get("refs") or [], 1)],
               *traced]
    tex = ans["render"]["texture"]
    texture = "none" if tex["kind"] == "none" else f"{tex['kind']}, {round(tex['strength'] * 100)}% {tex['blend']}"
    _write_item(look_id, meta["name"], ans["summary"], ans["palette"], gallery[0]["src"], gallery, _facts([
        ("House style", library._plain(ans["house_style"])), ("Sets", library._plain(ans["sets"])),
        ("Motion", library._plain(ans["motion"])), ("Texture", texture), ("Captions", ans["render"]["caption"]),
        *_dial_fact(look_id),
    ]))
    if p.get("then_trace") and meta.get("refs"):
        step("Starting to trace the screenshots")
        tasks.create("trace_look", f"Tracing the {meta['name']} look",
                     {"look_id": look_id, "fresh": bool(p.get("fresh_trace"))})
    step("Done")
    return {"kind": "looks", "id": look_id}


# --------------------------------------------------------------------------- the sample sheet


def _make_sample(task: dict, cfg: dict, step: Step, look_id: str, name: str, ans: dict) -> tuple[Path, Path]:
    d = look_dir(look_id) / "sample"
    sample, style = ans["sample"], ans["style"]
    llm = LLM(cfg, tasks.task_dir(task["id"]) / "llm")

    step("Drawing a sample character")
    spec = llm.ask("studio_character_spec", {
        "name": sample["character_name"], "brief": sample["character_brief"],
        "style": f"{ans['house_style']}\n\n{json.dumps(ans['style'], ensure_ascii=False)}", "cast": "[]",
    }, schema=drawing.SPEC_SCHEMA, model=cfg["model_default"], effort="low", max_tokens=8000)
    character = {"id": "sample", **spec, "scale": 1.0, "rig_requirements": design._EXTRA_RIG_TEXT}
    char_svg, _ = drawing._draw_svg(cfg, task, character, look_id, step)   # NOT saved into the cast library
    (d / "characters").mkdir(parents=True, exist_ok=True)
    (d / "characters" / "sample.svg").write_text(char_svg, encoding="utf-8")

    step("Drawing a sample set")
    bible = {
        "story": {"title": name, "mood": ans["summary"]},
        "style": {**style, "direction": look_id},
        "characters": [{"id": "sample", "name": spec["name"], "role": spec.get("role", ""),
                        "palette": spec.get("palette", {}), "svg": "characters/sample.svg", "scale": 1.0}],
        "settings": [{"id": SAMPLE_SET, "name": sample["setting_name"], "description": sample["setting_description"],
                      "palette": {k: style[k] for k in ("ground", "ink", "accent", "shadow")}}],
        "props": {},
    }
    bible_path = d / "bible.json"
    _write_json(bible_path, bible)
    brief = (f"{sample['setting_description']} Frame it as an establishing wide shot at adult eye height, with a "
             "clear open floor or ground where a person can stand at centre.")
    res = design.ensure_set_angles(bible_path, cfg, SAMPLE_SET, force=True, angles={
        "wide": {"description": sample["setting_description"], "ground_y": SAMPLE_ANGLE["wide"]["ground_y"],
                 "brief": brief}})
    if res and res.get("failed"):
        raise ValueError(f"The sample set could not be drawn: {next(iter(res['failed'].values()))}")
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    angle = bible["settings"][0]["angles"]["wide"]
    set_svg = (d / angle["svg"]).read_text(encoding="utf-8")

    step("Rendering the sample frame")
    tokens = styles.look_tokens(look_id)
    frame = _frame_page(set_svg, float(angle["ground_y"]), char_svg, sample, style, tokens)
    thumb = _frame_page(set_svg, float(angle["ground_y"]), char_svg, sample, style, tokens, pfx="st")   # own ids
    sheet = _sheet_page(name, ans, spec["name"], sample["setting_name"], char_svg, thumb)
    out = preview.render_html_sheets(cfg, bible, {"frame": _full(frame), "sheet": sheet}, d, extra_css=_SAMPLE_CSS)
    return Path(out["frame"]), Path(out["sheet"])


_SAMPLE_CSS = (design._SHEET_CSS
               + ".gline,.band,.safe{display:none!important} .scap,.stk,.sw{position:absolute}"
               ".sw{width:96px;height:96px;border-radius:18px;border:3px solid rgba(128,128,128,.5);box-sizing:border-box}")


def _full(frame: str) -> str:
    return f'<div class="frame" style="left:0;top:0;width:1080px;height:1920px;outline:none">{frame}</div>'


def _texture(tokens: dict) -> tuple[str, str]:
    """The composer's texture overlay with its PNG inlined (the sample sheet project has no assets/textures)."""
    from reelgen import composer
    make = getattr(composer, "texture_layer", None)
    if make is None or (tokens.get("texture") or {}).get("kind", "none") == "none":
        return "", ""
    html_, css, files = make(tokens)
    for rel, data in (files or {}).items():
        css = css.replace(rel, "data:image/png;base64," + base64.b64encode(data).decode())
        html_ = html_.replace(rel, "data:image/png;base64," + base64.b64encode(data).decode())
    return html_, css


def _caption(text: str, style: dict, tokens: dict) -> str:
    ink, accent = style["ink"], style["accent"]
    words = text.split()
    font = "font-family:'ReelCaption',sans-serif;font-weight:800;text-align:center;line-height:1.12;"   # sits in style="..."
    box = "position:absolute;left:90px;width:900px;top:1060px;display:flex;justify-content:center;z-index:8;"
    if tokens.get("caption") == "card":
        inner = "".join(f'<span style="display:inline-block;margin:0 10px">{html.escape(w)}</span>' for w in words)
        return (f'<div class="scap" style="{box}"><div style="{font}font-size:68px;color:{ink};background:#fbf8f2;'
                f'padding:22px 40px;border-radius:30px;box-shadow:0 10px 0 rgba(31,42,68,.16),0 22px 44px rgba(31,42,68,.22)">'
                f'{inner}</div></div>')
    o = "#120a06"
    shadow = (f"-4px -4px 0 {o},4px -4px 0 {o},-4px 4px 0 {o},4px 4px 0 {o},0 -5px 0 {o},0 5px 0 {o},"
              f"-5px 0 0 {o},5px 0 0 {o},0 8px 26px rgba(0,0,0,.8)")
    last = html.escape(words[-1]) if words else ""
    body = " ".join(html.escape(w) for w in words[:-1])
    punch = (f'<span style="color:#160e09;background:{accent};padding:0 14px;border-radius:16px;text-shadow:none;'
             f'box-shadow:0 6px 0 rgba(0,0,0,.35)">{last}</span>')
    return (f'<div class="scap" style="{box}"><div style="position:relative;{font}font-size:72px;color:#fff;'
            f'text-shadow:{shadow};max-width:640px"><div style="position:absolute;left:-70px;right:-70px;top:-34px;'
            f'bottom:-34px;z-index:-1;background:radial-gradient(closest-side,rgba(10,6,4,.64),rgba(10,6,4,.38) 55%,'
            f'rgba(10,6,4,0) 100%)"></div>{body} {punch}</div></div>')


def _frame_page(set_svg: str, ground_y: float, char_svg: str, sample: dict, style: dict, tokens: dict,
                pfx: str = "sf") -> str:
    """One 1080x1920 frame: the set, the character on the ground line, the caption in the look's treatment, a sticker
    in the top-left (clear of the face and the caption band), and the look's texture overlay."""
    tex_html, tex_css = _texture(tokens)
    sticker = (f'<div class="stk" style="left:70px;top:235px;transform:rotate(-6deg);padding:14px 32px 18px;'
               f'border-radius:22px;background:{style["accent"]};color:{style["ink"]};font-family:\'ReelCaption\',sans-serif;'
               f'font-weight:800;font-size:56px;line-height:1.1;box-shadow:0 8px 0 rgba(0,0,0,.28);z-index:8">'
               f'{html.escape(sample["sticker"])}</div>')
    css = f"<style>{tex_css}</style>" if tex_css else ""
    return (design._frame_html(set_svg, ground_y, char_svg, pfx) + sticker + _caption(sample["caption"], style, tokens)
            + tex_html + css)


def _sheet_page(name: str, ans: dict, char_name: str, set_name: str, char_svg: str, frame: str) -> str:
    style = ans["style"]
    g = style["ground"].lstrip("#")
    luma = (0.299 * int(g[0:2], 16) + 0.587 * int(g[2:4], 16) + 0.114 * int(g[4:6], 16)) / 255
    fg = "#f3e6d0" if luma < 0.5 else style["ink"]
    from reelgen.svgkit import inline_svg
    swatches = "".join(
        f'<div class="sw" style="left:{60 + i * 110}px;top:300px;background:{c}"></div>'
        f'<div style="position:absolute;left:{60 + i * 110}px;top:404px;width:96px;text-align:center;font-size:17px;'
        f'color:{fg};opacity:.8">{c}</div>' for i, c in enumerate(ans["palette"]))
    k = 420 / 1080
    top = 470   # below the title, a summary of up to 4 lines and the swatches
    thumb = (f'<div class="frame" style="left:600px;top:{top}px;width:420px;height:{round(1920 * k)}px">'
             f'<div style="position:absolute;left:0;top:0;width:1080px;height:1920px;transform:scale({k:.5f});'
             f'transform-origin:0 0">{frame}</div></div>')
    return (f'<div style="position:absolute;inset:0;background:{style["ground"]};color:{fg}">'
            f'<div style="position:absolute;left:60px;top:50px;width:960px;font-size:64px;line-height:1.05">{html.escape(name)}</div>'
            f'<div style="position:absolute;left:60px;top:130px;width:960px;font-size:28px;line-height:1.3;opacity:.85;'
            f'font-weight:400">{html.escape(truncate(ans["summary"], 200))}</div>'
            f'{swatches}'
            f'<div style="position:absolute;left:0;top:{top}px;width:600px;height:900px">'
            f'{inline_svg(char_svg, "sc", width=600, height=900)}</div>'
            f'<div style="position:absolute;left:0;top:{top + 930}px;width:600px;text-align:center;font-size:30px;opacity:.85">{html.escape(char_name)}</div>'
            f'<div style="position:absolute;left:600px;top:{top + round(1920 * k) + 20}px;width:420px;text-align:center;font-size:30px;'
            f'opacity:.85">{html.escape(set_name)}</div>{thumb}</div>')


# --------------------------------------------------------------------------- approve, redo, delete


def _draft(look_id: str) -> dict:
    meta = _meta(look_id)
    if meta.get("status") != "draft":
        raise ValueError("Only a draft look can be changed this way")
    return meta


def approve_look(look_id: str) -> LibraryItem:
    meta = _draft(look_id)
    d = look_dir(look_id)
    if not (d / "look.md").is_file() or not (d / "sample" / "frame.png").is_file():
        raise ValueError("The sample isn't ready yet; wait for the draft to finish before approving it")
    _write_json(d / "look.json", {**meta, "status": "ready", "approved_at": _now()})
    item = read_json(d / "item.json")
    (d / "item.json").write_text(json.dumps({**item, "status": "ready"}, indent=2, ensure_ascii=False), encoding="utf-8")
    return library.get_item("looks", look_id)


def redo_look(look_id: str, note: str) -> Task:
    meta = _draft(look_id)
    return tasks.create("make_look", f"Redoing the {meta['name']} look", {"look_id": look_id, "note": note.strip()})


def delete_look(look_id: str) -> None:
    _draft(look_id)
    shutil.rmtree(look_dir(look_id))


# --------------------------------------------------------------------------- looks learnt from reels (decision 0029)


def _uploads(meta: dict) -> list[str]:
    """The screenshots the creator uploaded (a look made before reel links: all its refs)."""
    return list(meta["uploads"]) if isinstance(meta.get("uploads"), list) else list(meta.get("refs") or [])


def source_view(look_id: str) -> LookSource:
    """The reels a look was learnt from, their candidate frames, the measured movement and what it sets."""
    meta = _meta(look_id)
    d = look_dir(look_id)
    links = [LookSourceLink(url=ln["url"], code=ln["code"], status=ln.get("status") or "pending", error=ln.get("error"))
             for ln in meta.get("links") or []]
    frames = [LookSourceFrame(file=c["file"], src=_url(look_id, c["file"]), reel=c["reel"], t=float(c["t"]),
                              picked=bool(c.get("picked"))) for c in look_source.read_candidates(d)]
    m = look_source.read_motion(d)
    motion = LookMotion(**{k: m[k] for k in LookMotion.model_fields}) if m else None
    return LookSource(links=links, frames=frames, motion=motion,
                      applied=[LookApplied(**a) for a in [*look_motion.describe(m, look_id), *_sound_applied(look_id)]],
                      can_swap=meta.get("status") == "draft" and bool(frames))


def _sound_applied(look_id: str) -> list[dict]:
    """What the reels' measured sound sets in the Sound step of stories in this look (decision 0036)."""
    prof = sound_profile.look_profile(look_id)
    rows = [r for r in sound_match.describe(prof) if r["label"] != "Learnt from"] if prof else []
    rows += [{"label": "On Instagram", "value": f"add {t['title']}" + (f" by {t['artist']}" if t.get("artist") else "")}
             for t in (prof or {}).get("tracks") or []]
    return [{"label": f"Sound: {r['label'].lower()}" if not r["label"].startswith("On ") else r["label"],
             "value": r["value"]} for r in rows]


def set_frames(look_id: str, picked: list[str]) -> Task:
    """Learn the look from these candidate frames instead: the refs change, the look is written and traced again."""
    meta = _draft(look_id)
    if not meta.get("links"):
        raise ValueError("This look was not made from reels")
    d = look_dir(look_id)
    frames = look_source.set_picked(d, meta["links"], picked)
    _write_json(d / "look.json", {**meta, "frames": frames, "refs": [*_uploads(meta), *frames]})
    return tasks.create("make_look", f"Redoing the {meta['name']} look with new frames",
                        {"look_id": look_id, "note": None, "then_trace": True, "fresh_trace": True})
