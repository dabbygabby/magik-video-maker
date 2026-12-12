"""Extra drawings (sitting / kneeling / lying) per character, redrawn from the approved standing SVG."""
from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console

from reelgen import look_drawing
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.preview import geometry_problems, measure_svgs, render_pose_sheets
from reelgen.stages.s4_bible import SVG_SCHEMA
from reelgen.svgkit import drag_parts, drag_problems, parts_info, validate_svg

POSES = {
    "standing": {"viewbox": (600, 900), "ground": (300, 880)},
    "sitting": {"viewbox": (600, 900), "ground": (300, 880), "min_fill": ("h", 0.45),
                "brief": "Sitting on the ground (cross-legged or legs folded to one side), torso upright or slightly slumped, hands resting on the knees or ground. The seat touches the ground at the ground point. Facing the viewer or a slight three-quarter turn."},
    "kneeling": {"viewbox": (600, 900), "ground": (300, 880), "min_fill": ("h", 0.45),
                 "brief": "Kneeling on ONE knee, seen from the side in a three-quarter turn towards the viewer's right (as if bending over someone lying on the ground to the right): the near knee down on the ground with its shin and foot flat on the ground behind it; the other foot planted forward with that knee raised to about hip height; torso leaning forward about 20 degrees, head tilted down towards the ground in front; the forward arm reaching down and out in front (hand at about knee height, the palm towards the ground), the other hand resting on the raised knee. The whole figure, top of head to ground, is about 62-68% of the standing height, so it can never read as a standing person with short legs: the bent legs and the forward lean must read at a glance. Knee and foot rest on the ground line at the ground point."},
    "lying": {"viewbox": (900, 600), "ground": (450, 560), "min_fill": ("w", 0.65),
              "brief": "Lying on the ground on the back or side, body stretched along the horizontal with the head towards the viewer's left, face visible (turned towards the viewer), one arm resting on the ground and one free. The body rests on the ground line at y≈560, centred on x=450."},
}
DEFAULT_POSES = ("sitting", "kneeling", "lying")


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _save(path: Path, bible: dict) -> None:
    _atomic_write(path, json.dumps(bible, ensure_ascii=False, indent=2))


def _rig(svg: str, m: dict) -> dict:
    info = parts_info(svg)
    return {"pivots": info.get("pivots"), "bbox": m.get("bbox"),
            "head_bbox": (m.get("parts") or {}).get("head"), "accessories": info.get("accessories"),
            "drag": drag_parts(svg)}


def _merge(bible_path: Path, chars: list[dict], previews: dict | None = None) -> None:
    """Write these characters' poses (and pose-sheet previews) into bible.json under the design kit's lock, so set
    angles, props and views drawn at the same time aren't overwritten."""
    from reelgen import design   # design doesn't import this module; imported late to keep startup light

    by_id = {c["id"]: c for c in chars}

    def fn(b: dict) -> None:
        for x in b["characters"]:
            if x["id"] in by_id:
                x["poses"] = by_id[x["id"]]["poses"]
        if previews:
            b.setdefault("previews", {}).update(previews)

    design._update(bible_path, fn)


def _pose_order(names) -> list[str]:
    order = list(POSES)
    return sorted(names, key=lambda n: order.index(n) if n in order else 99)


def _draw_call(cfg: dict) -> dict:
    """Effort, model and token ceiling of a pose drawing, from the same setting the studio's path uses."""
    from reelgen import design
    return design.draw_call(cfg, "s4_pose_svg")


def ensure_poses(bible_path: Path, cfg: dict, poses=DEFAULT_POSES, characters=None, force: bool = False,
                 briefs: dict | None = None) -> dict:
    """Draw the missing pose SVGs for the given characters, write them next to the bible, record them in
    bible.json and render one pose sheet per character. Returns {"added": [(cid, pose)], "failed":
    [(cid, pose, problems)], "sheets": {cid: Path}}. `briefs` ({pose: brief}) replaces POSES[pose]["brief"] for
    this call (an armchair for one story, a hospital bed for another)."""
    console = Console()
    say = console.print
    bible_path = Path(bible_path).resolve()
    bdir = bible_path.parent
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    cfg = look_drawing.apply_bible(cfg, bible)   # a rich look's prompt lines, references and limits (0055)
    for p in poses:
        if p not in POSES or p == "standing":
            raise ValueError(f"unknown pose {p!r}; choose from {', '.join(k for k in POSES if k != 'standing')}")
    chars = [c for c in bible["characters"] if characters is None or c["id"] in set(characters)]
    if characters is not None:
        unknown = sorted(set(characters) - {c["id"] for c in bible["characters"]})
        if unknown:
            raise ValueError(f"unknown character(s): {', '.join(unknown)}")
    cdir = bdir / "characters"
    cdir.mkdir(parents=True, exist_ok=True)

    # standing entries (derived from the existing svg/rig), with a measured head_bbox
    standing_txt = {c["id"]: (bdir / c["svg"]).read_text(encoding="utf-8") for c in chars}
    need_m = [c["id"] for c in chars
              if not ((c.get("poses") or {}).get("standing") or {}).get("rig", {}).get("head_bbox")]
    meas = measure_svgs(cfg, {cid: standing_txt[cid] for cid in need_m}) if need_m else {}
    for c in chars:
        poses_d = c.setdefault("poses", {})
        old = (poses_d.get("standing") or {}).get("rig") or {}
        if c["id"] in meas:
            m = meas[c["id"]]
            rig = _rig(standing_txt[c["id"]], m)
            rig["bbox"] = (c.get("rig") or {}).get("bbox") or rig["bbox"]
        else:
            rig = old
        poses_d["standing"] = {"svg": c["svg"], "viewbox": list(POSES["standing"]["viewbox"]),
                               "ground": list(POSES["standing"]["ground"]), "rig": rig}

    tasks = [(c, p) for c in chars for p in poses if force or p not in (c.get("poses") or {})]
    model = cfg.get("model_bible", cfg["model_compose"])
    added: list = []
    failed: list = []
    lock = threading.Lock()
    llm = LLM(cfg, bdir / "llm") if tasks else None

    def one(task):
        c, pose = task
        spec = POSES[pose]
        vb, gr = spec["viewbox"], spec["ground"]
        attempts = {"n": 0}
        last: dict = {}

        def validate(data):
            attempts["n"] += 1
            probs = validate_svg(data["svg"], viewbox=vb, limits=look_drawing.limits(cfg)) + drag_problems(data["svg"], vb)
            if not probs:
                m = measure_svgs(cfg, {c["id"]: data["svg"]}, {c["id"]: vb})[c["id"]]
                probs = geometry_problems(m, viewbox=vb, min_fill=spec["min_fill"])
                if not probs:
                    last["m"] = m
            if probs:
                raise ValueError("; ".join(probs))

        char_info = {k: v for k, v in c.items() if k not in ("svg", "rig", "poses")}
        try:
            data = llm.ask("s4_pose_svg", {
                "character": char_info, "standing_svg": standing_txt[c["id"]], "pose": pose,
                "pose_brief": (briefs or {}).get(pose) or spec["brief"], "viewbox": f"0 0 {vb[0]} {vb[1]}", "ground": f"{gr[0]} {gr[1]}",
            }, schema=SVG_SCHEMA, validate=validate, retries=2,
                **{"model": model, **_draw_call(cfg)})       # effort and model as set for pose drawings
        except StageError as e:
            say(f"[red]✗ {c['id']} {pose}[/red]  {e}", highlight=False)
            with lock:
                failed.append((c["id"], pose, str(e)))
            return
        n = attempts["n"]
        rel_path = f"characters/{c['id']}_{pose}.svg"
        (bdir / rel_path).write_text(data["svg"], encoding="utf-8")
        entry = {"svg": rel_path, "viewbox": list(vb), "ground": list(gr), "rig": _rig(data["svg"], last["m"]),
                 "brief": (briefs or {}).get(pose) or spec.get("brief", "")}
        with lock:
            c["poses"][pose] = entry
            added.append((c["id"], pose))
        say(f"✓ {c['id']} {pose} {len(data['svg'].encode()) / 1024:.1f} KB {n} attempt{'s' if n != 1 else ''}",
            highlight=False)

    if tasks:
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(one, tasks))
    for c in chars:  # keep a stable order
        c["poses"] = {k: c["poses"][k] for k in _pose_order(c["poses"])}
    _merge(bible_path, chars)

    sheets: dict[str, Path] = {}
    draw = {}
    for c in chars:
        if len(c["poses"]) > 1:
            draw[c["id"]] = {k: ((bdir / v["svg"]).read_text(encoding="utf-8"), tuple(v["viewbox"]), tuple(v["ground"]))
                             for k, v in c["poses"].items()}
    if draw:
        sheets = render_pose_sheets(cfg, bible, draw, cdir)
        _merge(bible_path, chars, {f"poses_{cid}": f"characters/{Path(path).name}" for cid, path in sheets.items()})
    return {"added": added, "failed": failed, "sheets": sheets}
