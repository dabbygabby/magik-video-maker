"""S5: scene plan. Claude directs the clip as 4-8 shots; shot boundaries snap to word starts."""
from __future__ import annotations

import copy
import re
import time

from rich.console import Console
from rich.table import Table

from reelgen.captions import group_captions
from reelgen.job import Job
from reelgen.llm import LLM

NAME = "plan"
OUTPUTS = ["plan.json"]

ACTIONS = ["brows_raise", "brows_furrow", "eyes_wide", "eyes_narrow", "look_left", "look_right", "look_up",
           "look_down", "head_tilt_left", "head_tilt_right", "nod", "head_shake", "flinch", "shiver",
           "arm_raise_l", "arm_raise_r", "point_l", "point_r", "lean_in", "step_back", "step_forward", "freeze"]
ACTION_HELP = {
    "brows_raise": "brows go up (surprise, curiosity)",
    "brows_furrow": "brows go down and in (worry, anger)",
    "eyes_wide": "eyes grow big (shock, fear)",
    "eyes_narrow": "eyes squint (suspicion, focus)",
    "look_left": "pupils glance left",
    "look_right": "pupils glance right",
    "look_up": "pupils glance up",
    "look_down": "pupils glance down",
    "head_tilt_left": "head tilts about 8 degrees to the left (curious, uneasy)",
    "head_tilt_right": "head tilts about 8 degrees to the right",
    "nod": "two small nods (agreement, reassurance)",
    "head_shake": "three small head shakes (no, disbelief)",
    "flinch": "quick shrink and duck, then recover (a sudden scare)",
    "shiver": "small fast trembling for the duration (cold, dread)",
    "arm_raise_l": "left arm lifts about 70 degrees (shielding, reaching)",
    "arm_raise_r": "right arm lifts about 70 degrees",
    "point_l": "left arm points out, held",
    "point_r": "right arm points out, held",
    "lean_in": "body leans about 5 degrees forward (peering, tension)",
    "step_back": "character slides a little backwards, away from where it faces; persists to the end of the shot",
    "step_forward": "character slides a little forwards, the way it faces; persists to the end of the shot",
    "freeze": "all idle breathing stops from this moment to the end of the shot (dread)",
}
CAMERA_TYPES = ["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "drift"]
FRAMINGS = ["wide", "medium", "close_up"]
TRANSITIONS = ["cut", "fade", "dip_to_black"]
FX = ["dust", "fog", "flicker", "darken"]
CAPTION_BAND = (1040, 1220)  # px


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


_S = {"type": "string"}
_N = {"type": "number"}


def _enum(vals) -> dict:
    return {"type": "string", "enum": list(vals)}


def _arr(item: dict) -> dict:
    return {"type": "array", "items": item}


PLAN_SCHEMA = _obj({
    "shots": _arr(_obj({
        "id": _S, "start": _N, "end": _N, "setting": _S, "framing": _enum(FRAMINGS),
        "camera": _obj({"type": _enum(CAMERA_TYPES), "from": _N, "to": _N, "focus_x": _N, "focus_y": _N}),
        "characters": _arr(_obj({
            "id": _S, "x": _N, "y": _N, "scale": _N, "facing": _enum(["left", "right"]),
            "acting": _arr(_obj({"t": _N, "do": _enum(ACTIONS), "dur": _N})),
            "speaking": _arr(_obj({"start": _N, "end": _N})),
        })),
        "props": _arr(_obj({"id": _S, "description": _S, "x": _N, "y": _N, "enter_t": _N, "motion": _S})),
        "fx": _arr(_enum(FX)),
        "transition_out": _enum(TRANSITIONS),
        "beat": _S,
    })),
    "emphasis": _arr(_obj({"id": _S, "word": _S})),
})


# ---------------------------------------------------------------- pure helpers
def caption_groups(words: list[dict]) -> list[dict]:
    return group_captions(words, max_chars=16)


def cut_points(words: list[dict]) -> list[float]:
    return [0.0] + [float(w["start"]) for w in words]


def snap_shots(shots: list[dict], words: list[dict], duration: float, tol: float = 0.6) -> list[dict]:
    out = sorted(copy.deepcopy(shots), key=lambda s: s["start"])
    if not out:
        return out
    cuts = cut_points(words)
    bounds = [0.0]
    for s in out[1:]:
        b = float(s["start"])
        near = min(cuts, key=lambda c: abs(c - b))
        bounds.append(near if abs(near - b) <= tol else b)
    bounds.append(float(duration))
    for i, s in enumerate(out):
        s["start"] = round(bounds[i], 3)
        s["end"] = round(bounds[i + 1], 3)
    return out


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(min(max(v, lo), hi), 3)


def repair_shots(shots: list[dict]) -> list[dict]:
    """Clamp harmless near-misses (times just outside the snapped window, long durations, camera values)
    instead of burning a model retry on them. Structural problems are left for validate_plan."""
    out = copy.deepcopy(shots)
    for s in out:
        a, b = s["start"], s["end"]
        cam = s["camera"]
        for k in ("from", "to"):
            cam[k] = _clamp(cam[k], 1.0, 1.3)
        for k in ("focus_x", "focus_y"):
            cam[k] = _clamp(cam[k], 0.0, 1.0)
        for c in s["characters"]:
            for ac in c["acting"]:
                ac["t"] = _clamp(ac["t"], a, b)
                ac["dur"] = _clamp(ac["dur"], 0.1, 6.0)
            for sp in c["speaking"]:
                sp["start"] = _clamp(sp["start"], a, b)
                sp["end"] = _clamp(sp["end"], a, b)
        for p in s["props"]:
            p["enter_t"] = _clamp(p["enter_t"], a, b)
    return out


HEAD_TOP_MIN, HEAD_BOTTOM_MAX = 260, 990


def _head_bbox(bible_char: dict | None) -> list[float]:
    """Head box [x, y, w, h] in the character's 600x900 viewBox: measured if available, else estimated
    from the neck pivot."""
    try:
        return list((bible_char.get("rig") or {})["head_bbox"])
    except (KeyError, TypeError, AttributeError):
        pass
    neck = 330.0
    try:
        neck = float(bible_char["rig"]["pivots"]["head"][1])
    except (KeyError, TypeError, IndexError):
        pass
    return [200.0, neck - 230.0, 200.0, 230.0]


def head_span(char_plan: dict, head_bbox: list[float], camera: dict | None = None) -> tuple[float, float]:
    """Top and bottom of the head in frame px, including how the camera zoom (about focus_y) moves them.
    Feet sit at y=880 in the character viewBox. (Measured on lucknow-p1: a head centred at 945 px passed the
    old face-centre check but a 1.15x push-in put it on the first caption line.)"""
    y_feet, sc = char_plan["y"] * 1920, char_plan["scale"]
    top0 = y_feet - (880 - head_bbox[1]) * sc
    bot0 = y_feet - (880 - head_bbox[1] - head_bbox[3]) * sc
    zooms, fy = [1.0], 0.5 * 1920
    if camera:
        zooms = [float(camera.get("from", 1.0)), float(camera.get("to", 1.0))]
        fy = float(camera.get("focus_y", 0.5)) * 1920
    return (min(fy + (top0 - fy) * z for z in zooms), max(fy + (bot0 - fy) * z for z in zooms))


def face_y(char_plan: dict, bible_char: dict | None) -> float:
    neck = 330.0
    try:
        neck = float(bible_char["rig"]["pivots"]["head"][1])
    except (KeyError, TypeError, IndexError):
        pass
    return char_plan["y"] * 1920 - (880 - neck + 80) * char_plan["scale"]


def _norm(w: str) -> str:
    return re.sub(r"[^\w]+", "", w, flags=re.UNICODE).casefold()


def validate_plan(data: dict, ctx: dict) -> None:
    errs: list[str] = []
    shots = data.get("shots") or []
    duration = ctx["duration"]
    words = ctx["words"]
    mids = [(w["start"] + w["end"]) / 2 for w in words]
    lo, hi = CAPTION_BAND

    if not 4 <= len(shots) <= 8:
        errs.append(f"Use 4-8 shots (you gave {len(shots)}).")
    seen: set = set()
    framings = set()
    for s in shots:
        sid = s.get("id", "?")
        if sid in seen:
            errs.append(f"{sid}: duplicate shot id. Give every shot a unique id.")
        seen.add(sid)
        a, b = s["start"], s["end"]
        if b - a < 1.5:
            errs.append(f"{sid}: lasts {b - a:.2f} s after snapping to word boundaries; every shot must be at "
                        f"least 1.5 s. Merge it with a neighbour or move its start.")
        if s["setting"] not in ctx["settings"]:
            errs.append(f"{sid}: unknown setting {s['setting']!r}. Use one of: {', '.join(sorted(ctx['settings']))}.")
        framings.add(s["framing"])
        cam = s["camera"]
        for k in ("from", "to"):
            if not 1.0 <= cam[k] <= 1.3:
                errs.append(f"{sid}: camera.{k}={cam[k]} is outside 1.0-1.3. Keep the zoom between 1.0 and 1.3.")
        for k in ("focus_x", "focus_y"):
            if not 0 <= cam[k] <= 1:
                errs.append(f"{sid}: camera.{k}={cam[k]} must be between 0 and 1.")
        for f in s["fx"]:
            if f not in FX:
                errs.append(f"{sid}: unknown fx {f!r}. Use only: {', '.join(FX)}.")
        chars = s["characters"]
        if len(chars) > 3:
            errs.append(f"{sid}: {len(chars)} characters; use at most 3.")
        cseen: set = set()
        for c in chars:
            cid = c["id"]
            if cid in cseen:
                errs.append(f"{sid}: {cid} appears twice in the shot. List each character once.")
            cseen.add(cid)
            bc = ctx["characters"].get(cid)
            if bc is None:
                errs.append(f"{sid}: unknown character {cid!r}. Use one of: {', '.join(sorted(ctx['characters']))}.")
                continue
            if not 0 <= c["x"] <= 1:
                errs.append(f"{sid}: {cid} x={c['x']} must be between 0 and 1.")
            if not 0.3 <= c["y"] <= 2.2:
                errs.append(f"{sid}: {cid} y={c['y']} must be between 0.3 and 2.2.")
            if not 0.4 <= c["scale"] <= 3.0:
                errs.append(f"{sid}: {cid} scale={c['scale']} must be between 0.4 and 3.0.")
            hb = (ctx.get("heads") or {}).get(cid) or _head_bbox(bc)
            top, bot = head_span(c, hb, cam)
            if top < HEAD_TOP_MIN or bot > HEAD_BOTTOM_MAX:
                up_top, up_bot = (880 - hb[1]) * c["scale"], (880 - hb[1] - hb[3]) * c["scale"]
                y_lo, y_hi = (HEAD_TOP_MIN + up_top) / 1920, (HEAD_BOTTOM_MAX - 40 + up_bot) / 1920
                where = ("below the captions, under the platform buttons" if top >= hi else
                         "inside the caption band" if bot > HEAD_BOTTOM_MAX else "too near the top of the frame")
                fix = (f"at scale {c['scale']}, y between {y_lo:.2f} and {y_hi:.2f} keeps the head in "
                       f"{HEAD_TOP_MIN}-{HEAD_BOTTOM_MAX} px" if y_lo <= y_hi else
                       f"scale {c['scale']} is too big for this camera; reduce it")
                errs.append(f"{sid}: {cid}'s head would span y≈{top:.0f}-{bot:.0f} px after the camera move, "
                            f"{where} (keep the whole head between {HEAD_TOP_MIN} and {HEAD_BOTTOM_MAX} px; "
                            f"captions start at {lo} px). Change y or scale ({fix}), or zoom less / move "
                            f"camera.focus_y up to the head.")
            for ac in c["acting"]:
                if not a - 0.001 <= ac["t"] <= b + 0.001:
                    errs.append(f"{sid}: {cid} acting {ac['do']} at t={ac['t']} is outside the shot "
                                f"({a}-{b}). Use a time inside the shot.")
                if ac["do"] not in ACTIONS:
                    errs.append(f"{sid}: {cid} unknown action {ac['do']!r}.")
                if not 0.1 <= ac["dur"] <= 6:
                    errs.append(f"{sid}: {cid} acting {ac['do']} dur={ac['dur']} must be 0.1-6 s. Set dur to 6 or less "
                                f"(for freeze, step_back and step_forward dur is ignored: they last to the end of the shot).")
            for sp in c["speaking"]:
                if sp["start"] >= sp["end"]:
                    errs.append(f"{sid}: {cid} speaking interval {sp['start']}-{sp['end']} must have start < end.")
                    continue
                if sp["start"] < a - 0.05 or sp["end"] > b + 0.05:
                    errs.append(f"{sid}: {cid} speaking {sp['start']}-{sp['end']} is outside the shot "
                                f"({a}-{b}). Keep it inside, splitting it across shots if needed.")
                if not any(sp["start"] <= m <= sp["end"] for m in mids):
                    errs.append(f"{sid}: {cid} speaking {sp['start']}-{sp['end']} covers no spoken word. "
                                f"Align it with the quoted words.")
        for p in s["props"]:
            if not a - 0.001 <= p["enter_t"] <= b + 0.001:
                errs.append(f"{sid}: prop {p['id']} enter_t={p['enter_t']} is outside the shot ({a}-{b}). "
                            f"Use a time between {a} and {b} (shot times are absolute clip seconds).")
            for k in ("x", "y"):
                if not 0 <= p[k] <= 1:
                    errs.append(f"{sid}: prop {p['id']} {k}={p[k]} must be between 0 and 1.")
    if shots and len(framings) < 2:
        errs.append("Use at least 2 different framings across the shots (wide, medium, close_up).")

    ids = ctx["caption_ids"]
    groups = ctx.get("caption_texts", {})
    emph = data.get("emphasis") or []
    for e in emph:
        if e["id"] not in ids:
            errs.append(f"emphasis: {e['id']!r} is not a caption group id.")
            continue
        word = _norm(e["word"])
        if word and groups and word not in [_norm(t) for t in groups[e["id"]].split()]:
            errs.append(f"emphasis: {e['word']!r} does not appear in {e['id']} ({groups[e['id']]!r}). "
                        f"Copy a word exactly from the group's text or leave it empty.")
    if ids and len([e for e in emph if e["word"].strip()]) > 0.4 * len(ids):
        errs.append(f"emphasis: too many groups emphasised ({len(emph)} of {len(ids)}); keep it under 40%.")
    if errs:
        raise ValueError("\n".join(errs))


# ---------------------------------------------------------------- prompt vars
def _fmt(t: float) -> str:
    return f"{t:.2f}"


def _prompt_vars(select: dict, words: dict, bible: dict, duration: float, groups: list[dict]) -> dict:
    chars = []
    for c in bible["characters"]:
        neck = (c.get("rig") or {}).get("pivots", {}).get("head", [0, 330])[1]
        chars.append({
            "id": c["id"], "name": c["name"], "role": c["role"], "look": c["look"],
            "acting_notes": c["acting_notes"], "gestures": c["gestures"], "scale": c["scale"],
            "head": (lambda hb: f"head spans {880 - hb[1] - hb[3]:.0f}-{880 - hb[1]:.0f} px × scale above the feet "
                     f"(head top y = feet_y·1920 − {880 - hb[1]:.0f}·scale)")(_head_bbox(c)),
        })
    settings = [{k: s[k] for k in ("id", "name", "description", "time_of_day", "lighting")}
                for s in bible["settings"]]
    return {
        "story": bible["story"], "style": bible["style"], "characters": chars, "settings": settings,
        "part_label": select.get("part_label", "PART 1"), "duration": f"{duration:g}",
        "sentences": "\n".join(f"[{_fmt(s['start'])}–{_fmt(s['end'])}] {s['text']}" for s in words["sentences"]),
        "words": "\n".join(f"#{i} {_fmt(w['start'])}–{_fmt(w['end'])} {w['w']}" for i, w in enumerate(words["words"])),
        "caption_groups": "\n".join(f"{g['id']} [{_fmt(g['start'])}–{_fmt(g['end'])}] {g['text']}" for g in groups),
        "actions": "\n".join(f"{k}: {v}" for k, v in ACTION_HELP.items()),
        "camera_types": ", ".join(CAMERA_TYPES),
    }


def _measure_heads(job: Job, cfg: dict, bible: dict) -> dict:
    """Measured head boxes per character (headless Chrome, ~1 s). Falls back to estimates on failure."""
    try:
        from reelgen.preview import measure_svgs
        svgs = {c["id"]: job.path(c["svg"]).read_text() for c in bible["characters"] if c.get("svg")}
        if not svgs:
            return {}
        return {cid: m["parts"]["head"] for cid, m in measure_svgs(cfg, svgs).items() if "head" in m.get("parts", {})}
    except Exception as e:  # noqa: BLE001 - measurement improves the check but isn't required
        Console().print(f"[yellow]head measurement failed ({e}); using estimates[/yellow]")
        return {}


def build_ctx(job: Job, cfg: dict, bible: dict, words: list[dict], envelope: dict) -> dict:
    """Validation context for validate_plan. Also records the measured head boxes on the bible characters
    (rig.head_bbox, in memory only) so prompts quote the measurement, not the estimate."""
    groups = caption_groups(words)
    ctx = {
        "duration": envelope["duration"], "words": words, "caption_ids": {g["id"] for g in groups},
        "caption_texts": {g["id"]: g["text"] for g in groups},
        "characters": {c["id"]: c for c in bible["characters"]},
        "settings": {s["id"] for s in bible["settings"]},
        "heads": _measure_heads(job, cfg, bible),
    }
    for c in bible["characters"]:
        if c["id"] in ctx["heads"]:
            c.setdefault("rig", {})["head_bbox"] = ctx["heads"][c["id"]]
    return ctx


def run(job: Job, cfg: dict) -> None:
    say = Console().print
    select = job.read_json("select.json")
    wdata = job.read_json("words.json")
    envelope = job.read_json("envelope.json")
    bible = job.read_json("bible.json")
    duration = envelope["duration"]
    words = wdata["words"]
    groups = caption_groups(words)
    ctx = build_ctx(job, cfg, bible, words, envelope)

    def check(data: dict) -> None:
        data = dict(data, shots=repair_shots(snap_shots(data["shots"], words, duration)))
        validate_plan(data, ctx)

    t0 = time.time()
    llm = LLM(cfg, job.llm_dir)
    data = llm.ask("s5_plan", _prompt_vars(select, wdata, bible, duration, groups), schema=PLAN_SCHEMA,
                   model=cfg.get("model_plan", cfg["model_default"]), effort="high", max_tokens=32000,
                   validate=check, retries=2)
    shots = repair_shots(snap_shots(data["shots"], words, duration))
    emph = {e["id"]: e["word"] for e in data["emphasis"] if e["word"].strip()}
    captions = [{"id": g["id"], "text": g["text"], "start": g["start"], "end": g["end"],
                 "words": [w["w"] for w in g["words"]], "emphasis": emph.get(g["id"])} for g in groups]
    plan = {"fps": cfg.get("fps", 30), "duration": duration, "part_label": select.get("part_label", "PART 1"),
            "title": bible["story"]["title"], "shots": shots, "captions": captions}
    job.write_json("plan.json", plan)

    table = Table(title=f"plan ({time.time() - t0:.0f}s)")
    for col in ("shot", "time", "setting", "framing", "camera", "characters"):
        table.add_column(col)
    for s in shots:
        cam = s["camera"]
        table.add_row(s["id"], f"{s['start']:.1f}–{s['end']:.1f}", s["setting"], s["framing"],
                      f"{cam['type']} {cam['from']}→{cam['to']}", ", ".join(c["id"] for c in s["characters"]) or "-")
    say(table)
