"""S7: visual QA loop. Snapshot the composition, measure what code can measure, let a vision model review the
frames, apply the fixes (plan edits are free; redo_shot / redo_setting re-ask S6 for that part), repeat."""
from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from rich.console import Console

from reelgen import composer, preview, render
from reelgen.composer import assemble, part_problems
from reelgen.config import ROOT
from reelgen.job import OUT, Job, StageError, rel
from reelgen.llm import LLM
from reelgen.stages import s6_compose
from reelgen.stages.s5_plan import (CAPTION_BAND, HEAD_BOTTOM_MAX, HEAD_TOP_MIN, _head_bbox, build_ctx,
                                    head_key, pose_entry, pose_geometry, validate_plan)

NAME = "qa"
OUTPUTS = ["qa/qa.json"]

W, H = 1080, 1920
TOP_UI = 0.08 * H          # 154 px
CAP_BAND_X = (160, 920)    # where the caption text sits horizontally
BRIGHT_CAPTION_BG = 0.35
MIN_ACTOR_OPACITY = 0.15
SEVERITIES = ["major", "minor"]
CATEGORIES = ["missing_or_broken", "wrong_character", "clipped", "caption_overlap", "caption_readability",
              "safe_zone", "too_dark", "composition", "other"]
ACTIONS = ["move_character", "adjust_camera", "redo_shot", "redo_setting", "none"]
_NUM = {"type": ["number", "null"]}
_STR = {"type": ["string", "null"]}


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


QA_SCHEMA = _obj({
    "pass": {"type": "boolean"},
    "summary": {"type": "string"},
    "issues": {"type": "array", "items": _obj({
        "frame": {"type": "integer"},
        "shot": {"type": "string"},
        "severity": {"type": "string", "enum": SEVERITIES},
        "category": {"type": "string", "enum": CATEGORIES},
        "problem": {"type": "string"},
        "fix": _obj({
            "action": {"type": "string", "enum": ACTIONS},
            "character": _STR, "x": _NUM, "y": _NUM, "scale": _NUM,
            "camera_from": _NUM, "camera_to": _NUM, "focus_x": _NUM, "focus_y": _NUM,
            "instructions": {"type": "string"},
        }),
    })},
})


# ---------------------------------------------------------------- camera and box math
def ease_power2_inout(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 2 * p * p if p < 0.5 else 1 - 2 * (1 - p) ** 2


def _end_states(cam: dict) -> tuple[dict, dict, tuple[float, float]]:
    """Start and end of the camera tween, mirroring assets/kit/kit.js `camera()`."""
    typ = cam.get("type", "static")
    frm = float(cam.get("from", 1.0))
    to = float(cam.get("to", frm))
    fx, fy = float(cam.get("focus_x", 0.5)), float(cam.get("focus_y", 0.5))
    lo, hi = min(frm, to), max(frm, to)
    a = {"scale": frm, "x": 0.0, "y": 0.0}
    b = {"scale": to, "x": 0.0, "y": 0.0}
    origin = (fx, fy)
    if typ in ("push_in", "pull_out"):
        if hi - lo < 0.01:
            hi = lo + 0.08
        a["scale"], b["scale"] = (lo, hi) if typ == "push_in" else (hi, lo)
    elif typ in ("pan_left", "pan_right"):
        s = max(hi, 1.1)
        amt = (s - 1) * W / 2 * 0.8
        origin = (0.5, 0.5)
        a["scale"] = b["scale"] = s
        a["x"] = -amt if typ == "pan_left" else amt
        b["x"] = -a["x"]
    elif typ in ("tilt_up", "tilt_down"):
        s = max(hi, 1.1)
        amt = (s - 1) * H / 2 * 0.8
        origin = (0.5, 0.5)
        a["scale"] = b["scale"] = s
        a["y"] = -amt if typ == "tilt_up" else amt
        b["y"] = -a["y"]
    elif typ == "drift":
        if hi - lo < 0.01:
            lo, hi = 1.04, 1.06
        a.update(scale=lo, x=-14.0, y=6.0)
        b.update(scale=hi, x=14.0, y=-6.0)
    else:  # static: a 1% drift
        a.update(scale=frm, x=-4.0)
        b.update(scale=frm * 1.01, x=4.0)
    return a, b, origin


def camera_state(cam: dict, duration: float, t_rel: float) -> dict:
    """Camera at t_rel seconds into the shot: scale, translation and the zoom origin in px."""
    a, b, (fx, fy) = _end_states(cam)
    p = ease_power2_inout(t_rel / duration) if duration > 0 else 1.0
    return {"scale": a["scale"] + (b["scale"] - a["scale"]) * p,
            "tx": a["x"] + (b["x"] - a["x"]) * p, "ty": a["y"] + (b["y"] - a["y"]) * p,
            "ox": fx * W, "oy": fy * H}


def project_box(box: list[float], st: dict) -> list[float]:
    """[x0, y0, x1, y1] in un-zoomed frame px -> after the camera."""
    x0, y0, x1, y1 = box
    f = lambda v, o, t: o + (v - o) * st["scale"] + t  # noqa: E731
    return [f(x0, st["ox"], st["tx"]), f(y0, st["oy"], st["ty"]), f(x1, st["ox"], st["tx"]), f(y1, st["oy"], st["ty"])]


def view_box_to_frame(vb: list[float], char: dict, ground: tuple[float, float] | list[float] = (300, 880)) -> list[float]:
    """A [x, y, w, h] box in the character's pose viewBox (standing: 600x900, ground point 300,880) ->
    [x0, y0, x1, y1] frame px (no camera). The ground point sits at the plan's x,y; a left-facing character is
    mirrored about it (as the composer does)."""
    sc = float(char["scale"])
    gx, gy = float(ground[0]), float(ground[1])
    left, top = char["x"] * W - gx * sc, char["y"] * H - gy * sc
    vx, vy, vw, vh = vb
    if char.get("facing") == "left":
        vx = 2 * gx - vx - vw
    return [left + vx * sc, top + vy * sc, left + (vx + vw) * sc, top + (vy + vh) * sc]


def char_boxes(char: dict, bible_char: dict | None, head_bbox: list[float] | None, st: dict) -> dict:
    pose = char.get("pose") or "standing"
    hb = head_bbox or _head_bbox(bible_char, pose)
    body = (pose_entry(bible_char, pose).get("rig") or {}).get("bbox") \
        or ((bible_char or {}).get("rig") or {}).get("bbox") or [100, 100, 400, 790]
    ground = pose_geometry(bible_char, pose)[1]
    return {"head": project_box(view_box_to_frame(hb, char, ground), st),
            "body": project_box(view_box_to_frame(body, char, ground), st)}


def head_flags(head: list[float]) -> list[str]:
    x0, y0, x1, y1 = head
    out = []
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
        out.append("head_clipped")
    if y1 > CAPTION_BAND[0] and y0 < CAPTION_BAND[1]:
        out.append("head_in_captions")
    if y0 < TOP_UI:
        out.append("head_in_top_ui")
    return out


def luma_flags(mean: float, std: float) -> list[str]:
    return ["black_frame"] if (mean < 0.03 or std < 0.01) else []


def shot_at(plan: dict, t: float) -> dict:
    best = plan["shots"][0]
    for s in plan["shots"]:
        if s["start"] <= t + 1e-6:
            best = s
    return best


def shot_sample_time(plan: dict, shot: dict) -> float:
    """The moment reviewed for a shot: as near its middle as possible while a caption group is fully on screen
    (past its 0.12 s pop-in, before its 0.1 s fade). A mid-fade frame shows grey half-transparent captions, which
    the reviewer reported as a readability problem on lucknow-p1."""
    a, b = shot["start"] + 0.3, shot["end"] - 0.3
    mid = (shot["start"] + shot["end"]) / 2
    best = None
    for g in plan.get("captions", []):
        lo, hi = max(a, g["start"] + 0.2), min(b, g["end"] - 0.15)
        if lo <= hi:
            t = min(max(mid, lo), hi)
            if best is None or abs(t - mid) < abs(best - mid):
                best = t
    return round(best if best is not None else mid, 3)


def frame_times(plan: dict, fps: float) -> list[float]:
    times = [0.0] + [shot_sample_time(plan, s) for s in plan["shots"]]
    times.append(round(plan["duration"] - 1.0 / fps, 3))
    return times


# ---------------------------------------------------------------- pixels (ffmpeg + numpy)
def _gray(path: Path, vf: str, size: tuple[int, int]) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"{vf},format=gray",
                        "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=False)
    n = size[0] * size[1]
    if p.returncode != 0 or len(p.stdout) < n:
        raise StageError(f"ffmpeg could not decode {path}: {p.stderr.decode(errors='replace')[-200:]}")
    return np.frombuffer(p.stdout[:n], dtype=np.uint8).astype(np.float64) / 255.0


def frame_luma(path: Path) -> tuple[float, float]:
    a = _gray(path, f"scale={W // 8}:{H // 8}", (W // 8, H // 8))
    return float(a.mean()), float(a.std())


def band_luma(path: Path) -> float:
    x0, x1 = CAP_BAND_X
    y0, y1 = CAPTION_BAND
    w, h = x1 - x0, y1 - y0
    return float(_gray(path, f"scale={W}:{H},crop={w}:{h}:{x0}:{y0}", (w, h)).mean())


def downscale_and_sheet(frames: list[Path], round_dir: Path) -> tuple[list[Path], Path]:
    small_dir = round_dir / "small"
    small_dir.mkdir(parents=True, exist_ok=True)
    smalls = []
    for i, f in enumerate(frames, 1):
        out = small_dir / f"f{i:02d}.png"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(f), "-vf", "scale=540:960", str(out)],
                           capture_output=True, check=False)
        if r.returncode != 0 or not out.exists():
            raise StageError(f"ffmpeg downscale failed for {f}: {r.stderr.decode(errors='replace')[-200:]}")
        smalls.append(out)
    cols = min(5, len(smalls))
    rows = math.ceil(len(smalls) / cols)
    sheet = round_dir / "sheet.png"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-start_number", "1", "-i", str(small_dir / "f%02d.png"),
                        "-vf", f"scale=270:480,tile={cols}x{rows}:padding=4:color=black", "-frames:v", "1",
                        str(sheet)], capture_output=True, check=False)
    if r.returncode != 0 or not sheet.exists():
        raise StageError(f"ffmpeg contact sheet failed: {r.stderr.decode(errors='replace')[-200:]}")
    return smalls, sheet


# ---------------------------------------------------------------- automatic findings
def measure_samples(plan: dict, times: list[float]) -> list[tuple[float, str, list[str]]]:
    out = []
    for t in times:
        shot = shot_at(plan, t)
        out.append((t, shot["id"], [c["id"] for c in shot.get("characters", [])]))
    return out


def _xywh_to_box(b: list[float]) -> list[float]:
    return [b[0], b[1], b[0] + b[2], b[1] + b[3]]


def _is_midpoint(plan: dict, shot: dict, t: float) -> bool:
    """True for the shot's reviewed sample frame (see shot_sample_time), not its first or last frame."""
    return abs(t - shot_sample_time(plan, shot)) < 1e-6


def caption_rule(bible: dict) -> str:
    """The reviewer's caption check for this story's style: white captions on a dark band need a calm, dark
    background; card captions (dark text on their own white card) are readable on any background."""
    from reelgen import styles
    if styles.render_tokens(bible).get("caption_band_dark", True):
        return "the caption must be readable at phone size: nothing bright or busy behind it, no face behind it, and no prop or foreground shape over it."
    return ("captions sit on their own white cards with dark text, so a bright or light background behind them is fine and is NOT a problem; "
            "only flag a caption that is covered by a prop or foreground shape, sits on a face, or is clipped.")


def compute_auto(plan: dict, bible: dict, heads: dict, times: list[float], lumas: list[tuple[float, float]],
                 bands: list[float | None], measured: list[dict] | None = None) -> dict:
    """Findings from the pixels and boxes. With `measured` (preview.measure_composition output, one entry per
    time) the head and body boxes are the real ones from the page; without it they come from the plan."""
    from reelgen import styles
    dark_band = styles.render_tokens(bible).get("caption_band_dark", True)   # card captions carry their own background
    bchars = {c["id"]: c for c in bible.get("characters", [])}
    frames, flags = [], []

    def flag(i, t, shot, name, detail):
        flags.append({"frame": i, "t": t, "shot": shot, "flag": name, "detail": detail})

    for i, t in enumerate(times, 1):
        shot = shot_at(plan, t)
        st = camera_state(shot["camera"], shot["end"] - shot["start"], t - shot["start"])
        mean, std = lumas[i - 1]
        info = {"frame": i, "t": t, "shot": shot["id"], "luma_mean": round(mean, 4), "luma_std": round(std, 4),
                "caption_bg_luma": None if bands[i - 1] is None else round(bands[i - 1], 4), "characters": []}
        for name in luma_flags(mean, std):
            flag(i, t, shot["id"], name, f"mean luma {mean:.3f}, std {std:.3f}")
        mchars = ((measured[i - 1] if measured and i - 1 < len(measured) else None) or {}).get("chars") or {}
        for c in shot.get("characters", []):
            m = mchars.get(c["id"])
            if m and m.get("head") and m.get("body"):
                bx = {"head": _xywh_to_box(m["head"]), "body": _xywh_to_box(m["body"])}
                src, opacity = "measured", m.get("opacity")
            else:
                bx = char_boxes(c, bchars.get(c["id"]), heads.get(head_key(c["id"], c.get("pose") or "standing")), st)
                src, opacity = "plan", None
            info["characters"].append({"id": c["id"], "head": [round(v) for v in bx["head"]],
                                       "body": [round(v) for v in bx["body"]], "source": src,
                                       "opacity": opacity})
            h = bx["head"]
            for name in head_flags(h):
                flag(i, t, shot["id"], name, f"{c['id']} head spans x {h[0]:.0f}-{h[2]:.0f}, y {h[1]:.0f}-{h[3]:.0f} px")
            if opacity is not None and opacity < MIN_ACTOR_OPACITY and _is_midpoint(plan, shot, t):
                flag(i, t, shot["id"], "actor_invisible",
                     f"{c['id']} has opacity {opacity:.2f} at the middle of its shot (limit {MIN_ACTOR_OPACITY})")
        if dark_band and bands[i - 1] is not None and bands[i - 1] > BRIGHT_CAPTION_BG:
            flag(i, t, shot["id"], "bright_caption_background",
                 f"mean luma {bands[i - 1]:.2f} behind the caption area (limit {BRIGHT_CAPTION_BG})")
        frames.append(info)
    return {"frames": frames, "flags": flags}


def allowed_y(bible_char: dict | None, head_bbox: list[float] | None, scale: float,
              pose: str = "standing") -> tuple[float, float]:
    """The range of the plan `y` (the pose's ground point, fraction of the frame) that keeps the head in
    HEAD_TOP_MIN-HEAD_BOTTOM_MAX at this scale, ignoring the camera zoom (same maths as s5_plan.validate_plan)."""
    hb = head_bbox or _head_bbox(bible_char, pose)
    gy = pose_geometry(bible_char, pose)[1][1]
    up_top, up_bot = (gy - hb[1]) * scale, (gy - hb[1] - hb[3]) * scale
    return (HEAD_TOP_MIN + up_top) / H, (HEAD_BOTTOM_MAX - 40 + up_bot) / H


def measured_lines(plan: dict, bible: dict, heads: dict, times: list[float], measured: list[dict] | None) -> str:
    if not measured:
        return "not available (the page could not be measured; judge from the images)"
    bchars = {c["id"]: c for c in bible.get("characters", [])}
    lines = []
    for i, t in enumerate(times, 1):
        if i - 1 >= len(measured):
            break
        shot = shot_at(plan, t)
        plan_chars = {c["id"]: c for c in shot.get("characters", [])}
        for cid, m in ((measured[i - 1].get("chars")) or {}).items():
            if not m or not m.get("head"):
                lines.append(f"Image {i} (t={t:.2f} s, {shot['id']}): {cid} could not be measured")
                continue
            hx, hy, hw, hh = m["head"]
            bx, by, bw, bh = m["body"]
            text = (f"Image {i} (t={t:.2f} s, {shot['id']}): {cid} head y {hy:.0f}-{hy + hh:.0f} px, "
                    f"body x {bx:.0f}-{bx + bw:.0f}, y {by:.0f}-{by + bh:.0f}")
            pc = plan_chars.get(cid)
            if pc:
                pose = pc.get("pose") or "standing"
                lo, hi = allowed_y(bchars.get(cid), heads.get(head_key(cid, pose)), float(pc["scale"]), pose)
                text += f"; allowed y for a move at scale {float(pc['scale']):.2f}: {lo:.2f}-{hi:.2f}"
                if pose != "standing":
                    text += f" (pose {pose}; y is its ground point)"
            op = m.get("opacity")
            if op is not None and op < 0.99:
                text += f"; opacity {op:.2f}"
            lines.append(text)
    return "\n".join(lines) or "none"


def auto_lines(flags: list[dict]) -> str:
    if not flags:
        return "none"
    lines = [f"Image {f['frame']} (shot {f['shot']}, t={f['t']:.2f} s): {f['flag']} - {f['detail']}" for f in flags]
    return ("\n".join(lines) + "\nReport every flag above as an issue with a fix, unless the frame shows it is "
            "clearly intended.")


def passes(issues: list[dict], flags: list[dict]) -> bool:
    return not any(i.get("severity") == "major" for i in issues) and not flags


# ---------------------------------------------------------------- prompt variables
def _caption_at(plan: dict, t: float) -> str | None:
    for c in plan.get("captions", []):
        if c["start"] <= t < c["end"]:
            return c["text"]
    return None


def frame_descriptions(plan: dict, times: list[float]) -> str:
    out = []
    for i, t in enumerate(times, 1):
        s = shot_at(plan, t)
        cap = _caption_at(plan, t)
        props = s.get("props", [])
        entered = [p["id"] for p in props if p.get("enter_t", 0) <= t + 1e-6]
        later = [f"{p['id']} (enters at {p['enter_t']:.2f} s)" for p in props if p.get("enter_t", 0) > t + 1e-6]
        prop_txt = (f"; props on screen by now: {', '.join(entered) or 'none'}"
                    + (f"; not yet entered (don't report as missing): {', '.join(later)}" if later else ""))
        out.append(f"Image {i}: t={t:.2f} s, shot {s['id']} ({s.get('framing')}), caption on screen: "
                   f"{('' + repr(cap)) if cap else 'none'}{prop_txt}")
    return "\n".join(out)


def shots_brief(plan: dict) -> list[dict]:
    out = []
    for s in plan["shots"]:
        cam = s["camera"]
        out.append({
            "id": s["id"], "time": f"{s['start']:.2f}-{s['end']:.2f} s", "framing": s.get("framing"),
            "setting": s.get("setting"),
            "camera": f"{cam.get('type')} {cam.get('from')}->{cam.get('to')} about "
                      f"({cam.get('focus_x')}, {cam.get('focus_y')})",
            "characters": [{k: c.get(k) for k in ("id", "x", "y", "scale", "facing")} for c in s.get("characters", [])],
            "props": [{"id": p.get("id"), "description": p.get("description")} for p in s.get("props", [])],
            "beat": s.get("beat"),
        })
    return out


# ---------------------------------------------------------------- applying fixes
def _validate_errors(validate, plan: dict) -> set[str]:
    try:
        validate(plan)
    except ValueError as e:
        return {ln for ln in str(e).split("\n") if ln.strip()}
    return set()


def _entry(issue: dict, **extra) -> dict:
    return {"frame": issue.get("frame"), "shot": issue.get("shot"),
            "action": (issue.get("fix") or {}).get("action"), **extra}


def apply_plan_fixes(plan: dict, issues: list[dict], validate, restage=None) -> tuple[dict, list[dict], list[dict]]:
    """Apply move_character / adjust_camera fixes (major or minor) to a copy of the plan.
    A fix that makes validate_plan report something new is skipped with the validator's message. `restage`
    (series mode) re-runs reelgen.staging on the edited shots before validating, so a QA edit can never bypass it
    (Part 1: a QA move put Kavita under the frame's bottom edge and the beam lit nothing)."""
    plan = copy.deepcopy(plan)
    applied, skipped = [], []
    baseline = _validate_errors(validate, plan)
    for issue in issues:
        fix = issue.get("fix") or {}
        act = fix.get("action")
        if act not in ("move_character", "adjust_camera"):
            continue
        shot = next((s for s in plan["shots"] if s["id"] == issue.get("shot")), None)
        if shot is None:
            skipped.append(_entry(issue, reason=f"unknown shot {issue.get('shot')!r}"))
            continue
        trial = copy.deepcopy(plan)
        tshot = next(s for s in trial["shots"] if s["id"] == shot["id"])
        changed = {}
        if act == "move_character":
            ch = next((c for c in tshot["characters"] if c["id"] == fix.get("character")), None)
            if ch is None:
                skipped.append(_entry(issue, reason=f"character {fix.get('character')!r} is not in shot {shot['id']}"))
                continue
            for k in ("x", "y", "scale"):
                if fix.get(k) is not None:
                    changed[k] = round(float(fix[k]), 3)
                    ch[k] = changed[k]
        else:
            for src, dst in (("camera_from", "from"), ("camera_to", "to"), ("focus_x", "focus_x"),
                             ("focus_y", "focus_y")):
                if fix.get(src) is not None:
                    changed[dst] = round(float(fix[src]), 3)
                    tshot["camera"][dst] = changed[dst]
        if not changed:
            skipped.append(_entry(issue, reason="the fix gave no values"))
            continue
        if restage is not None:
            trial["shots"] = restage(trial["shots"])
        errs = _validate_errors(validate, trial)
        new = errs - baseline
        if new:
            skipped.append(_entry(issue, reason="validate_plan: " + " | ".join(sorted(new))))
            continue
        plan, baseline = trial, errs
        applied.append(_entry(issue, character=fix.get("character") if act == "move_character" else None,
                              changed=changed))
    return plan, applied, skipped


def group_redos(plan: dict, issues: list[dict]) -> dict[str, list[str]]:
    """Major redo_shot / redo_setting issues grouped by part ('shot s3' / 'setting dark_room')."""
    out: dict[str, list[str]] = {}
    shots = {s["id"]: s for s in plan["shots"]}
    for i in issues:
        fix = i.get("fix") or {}
        if i.get("severity") != "major" or fix.get("action") not in ("redo_shot", "redo_setting"):
            continue
        shot = shots.get(i.get("shot"))
        if shot is None:
            continue
        key = f"shot {shot['id']}" if fix["action"] == "redo_shot" else f"setting {shot['setting']}"
        line = f"[QA review of the rendered frame, shot {shot['id']}] {i.get('problem', '')}"
        if fix.get("instructions"):
            line += f" Fix: {fix['instructions']}"
        out.setdefault(key, []).append(line)
    return out


def latest_creative(job: Job, include_qa: bool = True) -> tuple[Path, dict]:
    files = list(job.dir.glob("creative_r*.json")) + (list(job.dir.glob("creative_qa*.json")) if include_qa else [])
    if not files:
        raise StageError(f"no creative layer in work/{job.id}/ (run the compose stage first)")
    p = max(files, key=lambda f: f.stat().st_mtime_ns)
    return p, json.loads(p.read_text())


def _next_qa_index(job: Job) -> int:
    nums = [int(m.group(1)) for f in job.dir.glob("creative_qa*.json")
            if (m := re.fullmatch(r"creative_qa(\d+)\.json", f.name))]
    return max(nums, default=0) + 1


def _part_of(creative: dict, key: str) -> dict:
    kind, pid = key.split(" ", 1)
    if kind == "setting":
        s = next((x for x in creative.get("settings", []) if x["id"] == pid), {})
        return {"css": s.get("css", ""), "html": s.get("html", ""), "notes": ""}
    s = next((x for x in creative.get("shots", []) if x["id"] == pid), {})
    # the shot's own rules out of the merged css block: given nothing, the model wrote its CSS again, unscoped
    own_css, _rest = composer.css_of_shot(creative.get("css", ""), pid)
    return {"props": s.get("props", ""), "fg": s.get("fg", ""), "fx": s.get("fx", ""), "js": s.get("js", ""),
            "css": own_css, "notes": ""}


def redo_parts(llm, cfg: dict, kit: str, creative: dict, groups: dict[str, list[str]]
               ) -> tuple[dict, list[str], list[dict]]:
    """Re-ask S6 for each flagged part, in parallel. Returns (new creative, redone keys, [{part, reason}])."""
    creative = copy.deepcopy(creative)
    if not groups:
        return creative, [], []

    def one(key):
        kind, pid = key.split(" ", 1)
        schema = s6_compose.SETTING_SCHEMA if kind == "setting" else s6_compose.SHOT_SCHEMA
        v = {"kit": kit, "part": key, "problems": "\n".join(groups[key]), "previous": _part_of(creative, key)}
        try:
            data, _meta = s6_compose._ask_part(llm, "s6_fix_part", v, schema, cfg, kind, pid, part_problems)
            return key, data, None
        except StageError as e:
            return key, None, str(e)

    keys = list(groups)
    with ThreadPoolExecutor(max_workers=max(1, min(int(cfg.get("compose_workers", 8)), len(keys)))) as ex:
        results = list(ex.map(one, keys))
    done, failed = [], []
    for key, data, err in results:
        if err is not None:
            failed.append({"part": key, "reason": err})
            continue
        kind, pid = key.split(" ", 1)
        if kind == "setting":
            for s in creative["settings"]:
                if s["id"] == pid:
                    s["css"], s["html"] = data.get("css", ""), data.get("html", "")
        else:
            for s in creative["shots"]:
                if s["id"] == pid:   # every field the shot schema has: a redo that left fx out kept the old
                    # effects markup under new code (a re-animated jump scare's flash and black never appeared)
                    for k in ("props", "fg", "fx", "js"):
                        s[k] = data.get(k, "")
            if (data.get("css") or "").strip():  # shot css lives in the merged global block: its old rules go
                _old, rest = composer.css_of_shot(creative.get("css", ""), pid)
                creative["css"] = (rest + "\n" + data["css"]).strip()
        done.append(key)
    return creative, done, failed


# ---------------------------------------------------------------- the stage
def _caption_free_copy(project: Path, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(project, dest)
    idx = dest / "index.html"
    html = idx.read_text(encoding="utf-8")
    style = "<style>#captions{display:none!important}</style>"
    idx.write_text(html.replace("</head>", style + "</head>", 1) if "</head>" in html else style + html,
                   encoding="utf-8")
    return dest


def _round_line(say, n, rec: dict) -> None:
    issues = rec["issues"]
    major = sum(1 for i in issues if i.get("severity") == "major")
    say(f"qa {n if isinstance(n, str) else f'round {n}'}: {rec['frames']} frames, {len(rec['auto'])} auto flag(s), "
        f"{major} major / {len(issues) - major} minor issue(s), "
        f"{len(rec['applied'])} fix(es) applied, {len(rec['skipped'])} skipped, {rec['seconds']:.0f}s",
        highlight=False)
    for f in rec["auto"]:
        say(f"  auto  image {f['frame']} {f['shot']}: {f['flag']} - {f['detail']}", highlight=False)
    for i in issues:
        say(f"  {i['severity']:5} image {i['frame']} {i['shot']} [{i['category']}] {i['problem']} "
            f"-> {i['fix']['action']}", highlight=False)
    for s in rec["skipped"]:
        say(f"  skipped {s.get('shot') or s.get('part')} {s.get('action') or ''}: {s['reason']}", highlight=False)


# ---------------------------------------------------------------- keep the best version of each shot
def snapshot_round(n: int, plan: dict, creative: dict, issues: list[dict], flags: list[dict]) -> dict:
    """The state that was just reviewed, with each shot's number of major / minor problems (automatic flags
    count as major). Taken before any fix is applied."""
    parts = {s["id"]: s for s in creative.get("shots", [])}
    shots = {}
    for sh in plan["shots"]:
        sid = sh["id"]
        part = parts.get(sid) or {}
        shots[sid] = {
            "plan": copy.deepcopy(sh),
            "creative": {"id": sid, **{k: part.get(k, "") for k in ("props", "fg", "fx", "js")}},
            "majors": sum(1 for i in issues if i.get("shot") == sid and i.get("severity") == "major")
                      + sum(1 for f in flags if f.get("shot") == sid),
            "minors": sum(1 for i in issues if i.get("shot") == sid and i.get("severity") != "major"),
        }
    return {"round": n, "plan": copy.deepcopy(plan), "creative": copy.deepcopy(creative),
            "settings": copy.deepcopy(creative.get("settings", [])), "shots": shots}


def _setting_ver(snap: dict, setting_id: str) -> str:
    s = next((x for x in snap["settings"] if x.get("id") == setting_id), {})
    return json.dumps({"css": s.get("css", ""), "html": s.get("html", "")}, sort_keys=True)


def _rank(snap: dict, sid: str) -> tuple:
    sh = snap["shots"][sid]
    return sh["majors"], sh["minors"], snap["round"]


def choose_best(snaps: list[dict]) -> tuple[dict[str, int], dict[str, str]]:
    """Per shot, the round whose version has the fewest majors (ties: fewer minors, then the earliest round).
    Settings are shared: when rounds disagree on a setting, pick per setting the version that minimises the
    majors of the shots using it, and choose each shot only among rounds with that version (falling back to the
    latest version if that leaves nothing). Returns ({shot_id: round}, {setting_id: chosen version key})."""
    last = snaps[-1]
    shot_ids = [sh["id"] for sh in last["plan"]["shots"]]
    users: dict[str, list[str]] = {}
    for sh in last["plan"]["shots"]:
        users.setdefault(sh.get("setting"), []).append(sh["id"])
    chosen: dict[str, str] = {}
    for setting_id, sids in users.items():
        groups: dict[str, list[dict]] = {}
        for sn in snaps:
            groups.setdefault(_setting_ver(sn, setting_id), []).append(sn)
        if len(groups) == 1:
            chosen[setting_id] = next(iter(groups))
            continue

        def cost(item):
            ver, members = item
            return (sum(min((m["shots"][sid]["majors"] for m in members if sid in m["shots"]), default=0)
                        for sid in sids), members[0]["round"])
        chosen[setting_id] = min(groups.items(), key=cost)[0]
    best: dict[str, int] = {}
    for sid in shot_ids:
        cands = [sn for sn in snaps if sid in sn["shots"]
                 and _setting_ver(sn, sn["shots"][sid]["plan"].get("setting")) == chosen.get(sn["shots"][sid]["plan"].get("setting"))]
        if not cands:
            st = last["shots"][sid]["plan"].get("setting")
            latest = _setting_ver(last, st)
            cands = [sn for sn in snaps if sid in sn["shots"]
                     and _setting_ver(sn, sn["shots"][sid]["plan"].get("setting")) == _setting_ver(last, sn["shots"][sid]["plan"].get("setting"))]
            chosen[st] = latest
        if not cands:
            cands = [last]
        best[sid] = min(cands, key=lambda sn: _rank(sn, sid))["round"]
    return best, chosen


def css_rules(css: str) -> list[str]:
    """Top-level CSS rules / at-rules, whitespace-trimmed."""
    out, depth, cur = [], 0, []
    for ch in css or "":
        cur.append(ch)
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                out.append("".join(cur).strip())
                cur = []
        elif ch == ";" and depth == 0:
            out.append("".join(cur).strip())
            cur = []
    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


def merge_css(blocks: list[str]) -> str:
    seen, out = set(), []
    for b in blocks:
        for r in css_rules(b):
            key = re.sub(r"\s+", " ", r)
            if key not in seen:
                seen.add(key)
                out.append(r)
    return "\n".join(out)


def build_mix(snaps: list[dict], best: dict[str, int], versions: dict[str, str]) -> tuple[dict, dict]:
    by_round = {sn["round"]: sn for sn in snaps}
    last = snaps[-1]
    plan = copy.deepcopy(last["plan"])
    plan["shots"] = [copy.deepcopy(by_round[best[sh["id"]]]["shots"][sh["id"]]["plan"]) for sh in plan["shots"]]
    creative = copy.deepcopy(last["creative"])
    creative["shots"] = [copy.deepcopy(by_round[best[s["id"]]]["shots"][s["id"]]["creative"])
                         if s["id"] in by_round[best[s["id"]]]["shots"] else s for s in creative.get("shots", [])]
    for i, st in enumerate(creative.get("settings", [])):
        want = versions.get(st["id"])
        src = next((sn for sn in snaps if want is not None and _setting_ver(sn, st["id"]) == want), None)
        if src is not None:
            creative["settings"][i] = copy.deepcopy(next(x for x in src["settings"] if x["id"] == st["id"]))
    used = sorted(set(best.values()))
    creative["css"] = merge_css([by_round[r]["creative"].get("css", "") for r in used])
    return plan, creative


def batch_ranges(n: int, size: int) -> list[tuple[int, int]]:
    """Split n frames (in shot order) into consecutive, evenly sized batches of at most `size`. The first frame
    lands in the first batch and the last frame in the last one. Returns [(start, stop), ...] (0-based)."""
    size = max(1, int(size))
    if n <= size:
        return [(0, n)]
    k = math.ceil(n / size)
    base, extra = divmod(n, k)
    out, a = [], 0
    for i in range(k):
        b = a + base + (1 if i < extra else 0)
        out.append((a, b))
        a = b
    return out


def batch_shots(plan: dict, times: list[float]) -> list[dict]:
    """shots_brief restricted to the shots the given frame times show, plus one shot before and after."""
    ids = [s["id"] for s in plan["shots"]]
    shown = {shot_at(plan, t)["id"] for t in times}
    idx = [i for i, sid in enumerate(ids) if sid in shown]
    lo, hi = max(0, min(idx) - 1), min(len(ids) - 1, max(idx) + 1)
    keep = set(ids[lo:hi + 1])
    return [b for b in shots_brief(plan) if b["id"] in keep]


def _review_batched(job, cfg, llm, model, plan, bible, heads, times, smalls, measured, auto, dirname) -> dict:
    """The vision review of all frames. Up to qa_batch_frames frames: one call. More: parallel calls over
    consecutive batches, each with its own images (numbered 1..k) and texts; the issues are mapped back to the
    global frame numbers and merged into one review."""
    size = int(cfg.get("qa_batch_frames", 10))
    ranges = batch_ranges(len(times), size)
    if len(ranges) == 1:
        return llm.ask(
            "s7_qa",
            {"frames": frame_descriptions(plan, times), "shots": shots_brief(plan),
             "measured": measured_lines(plan, bible, heads, times, measured),
             "auto_findings": auto_lines(auto["flags"]), "caption_rule": caption_rule(bible)},
            images=smalls, schema=QA_SCHEMA, model=model, effort="medium", max_tokens=16000, retries=1)

    def one(r):
        a, b = r
        bt = times[a:b]
        flags = [dict(f, frame=f["frame"] - a) for f in auto["flags"] if a < f["frame"] <= b]
        return llm.ask(
            "s7_qa",
            {"frames": frame_descriptions(plan, bt), "shots": batch_shots(plan, bt),
             "measured": measured_lines(plan, bible, heads, bt, measured[a:b] if measured else None),
             "auto_findings": auto_lines(flags), "caption_rule": caption_rule(bible)},
            images=smalls[a:b], schema=QA_SCHEMA, model=model, effort="medium", max_tokens=16000, retries=1)

    with ThreadPoolExecutor(max_workers=max(1, min(int(cfg.get("qa_workers", 4)), len(ranges)))) as ex:
        reviews = list(ex.map(one, ranges))
    issues, summaries = [], []
    for i, ((a, _b), rv) in enumerate(zip(ranges, reviews), 1):
        job.write_json(f"qa/{dirname}/review_batch_{i}.json", rv)
        for it in rv.get("issues", []):
            issues.append(dict(it, frame=int(it.get("frame", 0)) + a))
        if rv.get("summary"):
            summaries.append(rv["summary"])
    return {"pass": all(rv.get("pass", False) for rv in reviews), "summary": " ".join(summaries),
            "issues": issues}


def _review_frames(job, cfg, llm, model, say, plan, bible, heads, project, dirname, video_name, rec, label):
    """Snapshot the composition, measure it, run the automatic checks and the vision review (a draft video is
    rendered alongside). Fills rec's frames / sheet / auto / video and writes qa/<dirname>/*."""
    qa_dir = job.path("qa")
    fps = float(cfg.get("fps", 30))
    round_dir = qa_dir / dirname
    if round_dir.exists():
        shutil.rmtree(round_dir)
    times = frame_times(plan, fps)
    snap_to = render.scaled_timeout(300, plan["duration"], 2)
    frames = render.snapshot(cfg, project, times, round_dir, timeout=snap_to)
    smalls, sheet = downscale_and_sheet(frames, round_dir)
    rec.update(frames=len(frames), sheet=rel(sheet))

    # where everything really is on the rendered page (after the camera and every animation)
    samples = measure_samples(plan, times)
    try:
        measured = preview.measure_composition(cfg, project, samples)
    except Exception as e:  # noqa: BLE001 - fall back to the plan maths
        measured = None
        rec["measure_error"] = str(e)
        say(f"[yellow]qa {label}: could not measure the page ({e}); using plan-based boxes[/yellow]")
    job.write_json(f"qa/{dirname}/measured.json", {"samples": measured})

    # automatic findings (incl. the background behind the captions, measured with captions hidden)
    nocap = _caption_free_copy(project, round_dir / "_nocap")
    try:
        nocap_frames = render.snapshot(cfg, nocap, times, round_dir / "nocap", timeout=snap_to)
        bands = [band_luma(p) for p in nocap_frames]
    finally:
        shutil.rmtree(nocap, ignore_errors=True)
    auto = compute_auto(plan, bible, heads, times, [frame_luma(p) for p in frames], bands, measured)
    job.write_json(f"qa/{dirname}/auto.json", auto)
    rec["auto"] = auto["flags"]

    # a draft video of exactly what is being reviewed, rendered while the model reviews
    video_out = OUT / video_name
    render_thread = None
    if cfg.get("qa_render_rounds", True):
        def _video(out=video_out, holder=rec):
            try:
                render.render(cfg, project, out, quality="draft",
                              timeout=render.scaled_timeout(900, plan["duration"], 10))
                holder["video"] = rel(out)
            except Exception as e:  # noqa: BLE001 - the video is a convenience
                holder["video_error"] = str(e)
        render_thread = threading.Thread(target=_video)
        render_thread.start()

    try:
        review = _review_batched(job, cfg, llm, model, plan, bible, heads, times, smalls, measured, auto,
                                 dirname)
    finally:
        if render_thread is not None:
            render_thread.join()
    job.write_json(f"qa/{dirname}/review.json", review)
    return review, auto


def _keep_best(job, cfg, llm, model, say, snaps, rounds, bible, heads, project):
    """Assemble the best mix of the reviewed rounds when it differs from the last one and review it once.
    Returns ({shot_id: round}, final dict or None when the last reviewed round already is the result)."""
    last = snaps[-1]
    best, versions = choose_best(snaps)
    plan, creative = build_mix(snaps, best, versions)
    if (plan == last["plan"] and creative["shots"] == last["creative"].get("shots", [])
            and creative.get("settings") == last["creative"].get("settings")):
        for sid, r in best.items():  # shots whose parts did not change between rounds make no difference
            say(f"qa best: {sid} from round {r}", highlight=False)
        return best, None
    t0 = time.time()
    assemble(job, cfg, plan, bible, creative, project)
    errors, _warn = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, plan["duration"], 4)))
    fallback = None
    if errors:
        fallback = min(snaps, key=lambda sn: (sum(v["majors"] for v in sn["shots"].values()), sn["round"]))
        say(f"[yellow]qa: the best mix has {len(errors)} HyperFrames error(s); using round {fallback['round']} "
            f"as a whole[/yellow]")
        best = {sid: fallback["round"] for sid in best}
        plan, creative = copy.deepcopy(fallback["plan"]), copy.deepcopy(fallback["creative"])
        assemble(job, cfg, plan, bible, creative, project)
    job.write_json("plan.json", plan)
    job.write_json("creative_qa_best.json", creative)
    for sid, r in best.items():
        say(f"qa best: {sid} from round {r}", highlight=False)
    if plan == last["plan"] and creative == last["creative"]:
        return best, None
    rec: dict = {"auto": [], "issues": [], "applied": [], "skipped": [], "frames": 0}
    review, auto = _review_frames(job, cfg, llm, model, say, plan, bible, heads, project, "final",
                                  f"{job.id}_qa_final.mp4", rec, "final")
    rec["issues"] = review.get("issues", [])
    rec["seconds"] = round(time.time() - t0, 1)
    _round_line(say, "final", rec)
    majors = sum(1 for i in rec["issues"] if i.get("severity") == "major") + len(auto["flags"])
    return best, {"issues": rec["issues"], "majors": majors, "sheet": rec["sheet"], "video": rec["video"],
                  "auto": auto["flags"], "fallback_round": fallback["round"] if fallback else None}


def fresh_start(job: Job, say=None) -> bool:
    """Make sure a QA run starts from the plan compose produced, never on the previous QA run's edits.
    Returns True when plan.json was restored from the baseline (so creative_qa*.json must be ignored)."""
    backup = job.path("qa/plan_before_qa.json")
    compose = job.path("compose.json")
    if backup.exists() and (not compose.exists() or compose.stat().st_mtime_ns < backup.stat().st_mtime_ns):
        shutil.copy(backup, job.path("plan.json"))
        if say:
            say("qa: compose has not re-run since the last QA; restored plan.json from qa/plan_before_qa.json")
        return True
    shutil.copy(job.path("plan.json"), backup)
    return False


def run(job: Job, cfg: dict) -> None:
    t_start = time.time()
    console = Console()
    say = console.print
    qa_dir = job.path("qa")
    qa_dir.mkdir(parents=True, exist_ok=True)
    restored = fresh_start(job, say)

    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    envelope = job.read_json("envelope.json")
    words = job.read_json("words.json")["words"]
    _, creative = latest_creative(job, include_qa=not restored)
    kit = (ROOT / "docs" / "compose-kit.md").read_text()
    ctx = build_ctx(job, cfg, bible, words, envelope)
    heads = ctx.get("heads") or {}
    validate = lambda p: validate_plan(p, ctx)  # noqa: E731
    restage = None
    if plan.get("mode") == "series":
        from reelgen import staging
        from reelgen.stages.s5_plan import series_ctx, series_lines, staging_args, staging_geo
        sctx = series_ctx(job, cfg, bible, job.read_json("words.json"), envelope, job.read_json("part.json"),
                          series_lines(job))
        geo = staging_geo(sctx)
        restage = lambda shots: staging.stage(shots, geo, **staging_args(sctx))  # noqa: E731

        def validate(p):                                    # noqa: F811 - series plans: staging is the judge
            errs = []
            try:
                validate_plan(p, sctx)
            except ValueError as e:
                errs.append(str(e))
            errs += [x for g in staging.groups_of(p["shots"]) for x in staging.problems(g, geo, staging_args(sctx)["opts"])]
            if errs:
                raise ValueError("\n".join(errs))
    fps = float(cfg.get("fps", 30))
    max_rounds = int(cfg.get("qa_max_rounds", 3))
    model = cfg.get("model_qa", cfg["model_default"])
    project = job.path("composition")
    llm = LLM(cfg, job.llm_dir)

    rounds: list[dict] = []
    last_majors: list[dict] = []
    passed = False
    prev_state: tuple[dict, dict, Path | None] | None = None
    snaps: list[dict] = []

    for n in range(max_rounds + 1):
        t0 = time.time()
        rec: dict = {"round": n, "auto": [], "issues": [], "applied": [], "skipped": [], "sheet": None,
                     "video": None, "frames": 0}
        assemble(job, cfg, plan, bible, creative, project)
        errors, _warn = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, plan["duration"], 4)))
        if errors:
            lines = [f"[{e.get('code', '')}] {e.get('selector', '')}: {e.get('message', '')}" for e in errors[:10]]
            if prev_state is None:
                raise StageError(f"composition has {len(errors)} HyperFrames error(s) before QA:\n- " + "\n- ".join(lines))
            plan, creative, written = prev_state
            job.write_json("plan.json", plan)
            if written is not None:
                written.unlink(missing_ok=True)
            assemble(job, cfg, plan, bible, creative, project)
            rec.update(reverted=True, errors=lines, seconds=round(time.time() - t0, 1))
            rounds.append(rec)
            say(f"[yellow]qa round {n}: the fixes broke the composition ({len(errors)} errors); reverted and stopped[/yellow]")
            break

        review, auto = _review_frames(job, cfg, llm, model, say, plan, bible, heads, project, f"round_{n}",
                                      f"{job.id}_qa{n}.mp4", rec, n)
        issues = review.get("issues", [])
        rec["issues"] = issues
        last_majors = [i for i in issues if i.get("severity") == "major"]
        snaps.append(snapshot_round(n, plan, creative, issues, auto["flags"]))
        job.write_json(f"qa/round_{n}/snapshot.json", {"shots": snaps[-1]["shots"]})

        if passes(issues, auto["flags"]):
            passed = True
            rec["seconds"] = round(time.time() - t0, 1)
            rounds.append(rec)
            _round_line(say, n, rec)
            break
        if n == max_rounds:
            rec["seconds"] = round(time.time() - t0, 1)
            rounds.append(rec)
            _round_line(say, n, rec)
            break

        # fixes
        old_plan, old_creative = copy.deepcopy(plan), copy.deepcopy(creative)
        plan, applied, skipped = apply_plan_fixes(plan, issues, validate, restage)
        groups = group_redos(plan, issues)
        creative_file: Path | None = None
        if groups:
            say(f"qa round {n}: re-asking {', '.join(groups)}")
            new_creative, done, failed = redo_parts(llm, cfg, kit, creative, groups)
            applied += [{"part": k, "action": "redo", "problems": groups[k]} for k in done]
            skipped += [{"part": f["part"], "action": "redo", "reason": f["reason"]} for f in failed]
            if done:
                creative = new_creative
                creative_file = job.write_json(f"creative_qa{_next_qa_index(job)}.json", creative)
        for i in issues:  # fixes we don't attempt are logged, not silently dropped
            act = (i.get("fix") or {}).get("action")
            if act == "none":
                skipped.append(_entry(i, reason="no automatic fix"))
            elif i.get("severity") != "major" and act in ("redo_shot", "redo_setting"):
                skipped.append(_entry(i, reason="minor issue; redoing a part is not worth the call"))
        rec.update(applied=applied, skipped=skipped, seconds=round(time.time() - t0, 1))
        rounds.append(rec)
        _round_line(say, n, rec)
        if not applied:
            say("[yellow]qa: no fix could be applied; stopping[/yellow]")
            break
        job.write_json("plan.json", plan)
        prev_state = (old_plan, old_creative, creative_file)

    best, final = _keep_best(job, cfg, llm, model, say, snaps, rounds, bible, heads, project)
    if final is None:  # the last reviewed round is the result; nothing was re-reviewed
        last_rec = next(r for r in reversed(rounds) if not r.get("reverted"))
        n_major = sum(1 for i in last_rec["issues"] if i.get("severity") == "major") + len(last_rec["auto"])
        final = {"issues": last_rec["issues"], "majors": n_major, "sheet": last_rec["sheet"],
                 "video": last_rec["video"], "auto": last_rec["auto"], "reviewed": False}
        remaining = last_majors
    else:
        remaining = [i for i in final["issues"] if i.get("severity") == "major"]
    passed = passes(final["issues"], final["auto"])
    out_final = {k: final[k] for k in ("issues", "majors", "sheet", "video")}
    job.write_json("qa/qa.json", {
        "model": model, "rounds": rounds, "pass": passed, "best": best, "final": out_final,
        "remaining": [] if passed else remaining,
        "seconds": round(time.time() - t_start, 1),
    })
    say(f"qa: {'pass' if passed else 'NOT clean'} after {len(rounds)} round(s)")
