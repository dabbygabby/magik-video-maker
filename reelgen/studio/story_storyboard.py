"""The storyboard step of a studio story: plan every part (shots, cast, staging, camera) and show the frames.

The storyboard comes before the voice: a part with no voice (or a voice of older wording) is planned on line times
estimated from the script (`write_estimated_timing`), and the voice step re-times the plan to the real voice
(`reelgen.retime`).

`run_storyboard` re-uses the story's design bible in each part job (fresh copy of the drawings), runs the planner
(`s5_plan`, optionally with a note so only what the note asks changes) and drops the later stages' outputs so the
animation is rebuilt from the new plan. `storyboard_view` places each shot's set, actors and props with the same
formula the composer uses, so the browser can draw the frame without rendering anything.

For a run that starts each piece as soon as its inputs exist, the step also comes in three pieces (`plan`, `extras`,
`restage`, below): planning before every set, prop and pose is drawn, drawing the extras the plan uses on the side,
and staging again on the real drawings with no model call. `run_storyboard` is the three in order.
"""
from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import acting, camera_height
from reelgen import job as jobmod
from reelgen import pipeline, prop_angles, retention, rule_checks
from reelgen.job import Job, StageError
from reelgen.stages import s5_plan, series_part
from reelgen.stages.s3_words import build_sentences
from reelgen.studio import stories, story_audio
from reelgen.studio.schemas import (
    ShotCamera,
    LineCheck,
    LineCheckSummary,
    ShotLine,
    StoryboardActor,
    StoryboardPart,
    StoryboardProp,
    StoryboardShot,
    StoryStoryboard,
)

Step = Callable[[str], None]

W, H = 1080, 1920
LATER_STAGES = ("compose", "qa", "render")


def _pdir(story_id: str, part: int) -> Path:
    return jobmod.WORK / f"{story_id}-p{part}"


def _url(path: Path, must_exist: bool = True) -> str | None:
    if not path.is_file():
        if must_exist:
            return None
        return f"/files/work/{path.relative_to(jobmod.WORK).as_posix()}?v=0"
    return f"/files/work/{path.relative_to(jobmod.WORK).as_posix()}?v={int(path.stat().st_mtime)}"


def _script_parts(story_id: str) -> list[dict[str, Any]]:
    script = stories.read_json(stories.story_dir(story_id) / "script.json")
    if not isinstance(script, dict) or not script.get("parts"):
        raise KeyError("Write the script first")
    return script["parts"]


# ---------------------------------------------------------------------------------------------------- the run


def _clear_later(job: Job) -> None:
    for name in LATER_STAGES:
        try:
            mod = pipeline.stage_module(job, name)
        except StageError:
            continue
        for out in mod.OUTPUTS:
            p = job.path(out)
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()


def write_estimated_timing(job: Job, cfg: dict) -> None:
    """Line, word and loudness files estimated from the script, so the planner can run before the voice exists
    (the voice step overwrites them and re-times the plan)."""
    part = job.read_json("part.json")
    est, duration = retention.estimate_timing(part, cfg)
    lines = [{"scene": ln["scene"], "i": ln["i"], "speaker": ln["speaker"], "delivery": "", "hinglish": ln["hinglish"],
              "start": round(ln["start"], 3), "end": round(ln["end"], 3)} for ln in est]
    words = []
    for ln in lines:
        toks = ln["hinglish"].split()
        total = sum(len(t) for t in toks) or 1
        t = ln["start"]
        for tok in toks:
            d = (ln["end"] - ln["start"]) * len(tok) / total
            words.append({"w": tok, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    fps = int(cfg.get("fps", 30))
    frames = int(duration * fps) + 1
    job.write_json("lines.json", lines)
    job.write_json("words.json", {"script": "roman", "source": "estimated from the script", "duration": round(duration, 3),
                                  "words": words, "sentences": build_sentences(words)})
    job.write_json("envelope.json", {"fps": fps, "frames": frames, "duration": round(duration, 3), "sample_rate": 0,
                                     "speech_ratio": 0.0, "method": "estimated from the script (no voice yet)",
                                     "values": [0.0] * frames})


def _plan_part(story_id: str, bible: str | None, part: int, cfg: dict, note: str | None,
               provisional: bool = False, drawn_only: bool = False) -> None:
    """Plan one part: the whole step (s5_plan.run: plan, extras, restage), or with `provisional` only the planner's
    answer staged on what is drawn plus the kit's plan for the rest (s5_plan.plan_series); with `drawn_only` too,
    the answer staged on what is drawn alone."""
    job = story_audio._job_for(story_id, part, bible)
    series_part.run(job, cfg)
    if not story_audio.voice_matches(job):   # not voiced yet, or voiced from older wording: plan on the estimate
        write_estimated_timing(job, cfg)
    pipeline.stage_module(job, "bible").run(job, cfg)
    if note:
        job.extra["plan_note"] = note
    else:
        job.extra.pop("plan_note", None)
    job.save()
    try:
        if provisional:
            s5_plan.plan_series(job, cfg, provisional=not drawn_only)
        else:
            pipeline.stage_module(job, "plan").run(job, cfg)
    finally:
        job.extra.pop("plan_note", None)
        job.save()
    _clear_later(job)


def run_storyboard(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    story_id = raw["id"]
    parts = [int(p["part"]) for p in _script_parts(story_id)]
    note = (note or "").strip() or None
    kind = (item or {}).get("kind")
    if kind in ("part", "shot"):
        n = int(item["part"])
        if n not in parts:
            raise KeyError(f"part {n}")
        chosen = [n]
        if kind == "shot":
            plan = stories.read_json(_pdir(story_id, n) / "plan.json") or {}
            if item["id"] not in {s.get("id") for s in plan.get("shots") or []}:
                raise KeyError(f"shot {item['id']}")
            if not note:
                raise ValueError("Say what to change in this shot")
            note = (f"Change only shot {item['id']}: {note}. Keep every other shot exactly as it is "
                    f"(timing, framing, cast, positions and camera).")
    else:
        chosen = parts
    bible = raw.get("bible")
    step(f"Planning {len(chosen)} part(s)")
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        futures = {n: pool.submit(_plan_part, story_id, bible, n, cfg, note) for n in chosen}
        for n, fut in futures.items():
            try:
                fut.result()
                step(f"Planned part {n}")
            except Exception as e:  # noqa: BLE001 - reported together below
                errors.append(f"part {n}: {e}")
    if errors:
        raise StageError("Couldn't plan " + "; ".join(errors))


# ---------------------------------------------------------------------------------------------------- for the run
# The storyboard in three pieces, for a run that starts each one as soon as its inputs exist. Every part runs side by
# side; each piece touches only its own part's folder (work/<story>-p<N>/) and, for `extras`, the story's kit. None
# deletes anything another step writes, except `plan`, which drops the part's animation and render (they were made from
# the old plan). Call `plan` after the part's voice is made (or with none being made): it writes estimated line times
# when the part has no voice that matches the script.


def _each_part(raw: dict[str, Any], what: str, fn: Callable[[Job], Any], step: Step) -> dict[int, Any]:
    story_id = raw["id"]
    parts = [int(p["part"]) for p in _script_parts(story_id)]
    out: dict[int, Any] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=len(parts)) as pool:
        futures = {n: pool.submit(lambda n=n: fn(Job.load(_pdir(story_id, n).name))) for n in parts}
        for n, fut in futures.items():
            try:
                out[n] = fut.result()
                step(f"{what}: part {n} done")
            except Exception as e:  # noqa: BLE001 - reported together below
                errors.append(f"part {n}: {e}")
    if errors:
        raise StageError(f"Couldn't {what.lower()} " + "; ".join(errors))
    return out


def plan(raw: dict[str, Any], cfg: dict, note: str | None = None, step: Step = print, provisional: bool = True) -> None:
    """Ask the planner for every part, before the kit is fully drawn: what is drawn is used, what the kit's plan
    (design_spec.json) promises stands in for the rest (marked `provisional` in the plan). Needs the story's script,
    the cast's front drawings and the kit's plan. No extras are drawn. With `provisional` off (the quick run) the
    planner gets only what is drawn, so nothing has to be drawn after it.

    Reads: work/<story>/script.json; the part's job.json, voice files (audio_voice.wav, lines.json, words.json, to
    tell whether its voice matches the script); the kit's bible.json, design_spec.json and drawings. Writes, in the
    part's folder: job.json, part.json, select.json, transcript.json; lines.json, words.json, envelope.json only when
    the part has no matching voice (estimated times); bible.json, characters/, props/, sets/ (its copy of the kit and
    the preview PNGs); llm/ (the planner's calls); plan_raw.json, plan.json. Deletes plan_extras.json and the
    animation and render outputs (composition/, compose.json, qa/, render.json)."""
    note = (note or "").strip() or None
    story_id, bible = raw["id"], raw.get("bible")
    parts = [int(p["part"]) for p in _script_parts(story_id)]
    step(f"Planning {len(parts)} part(s) on " + ("the kit's plan" if provisional else "what is drawn"))
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=len(parts)) as pool:
        futures = {n: pool.submit(_plan_part, story_id, bible, n, cfg, note, True, not provisional) for n in parts}
        for n, fut in futures.items():
            try:
                fut.result()
                step(f"Planned part {n}")
            except Exception as e:  # noqa: BLE001 - reported together below
                errors.append(f"part {n}: {e}")
    if errors:
        raise StageError("Couldn't plan " + "; ".join(errors))


def extras(raw: dict[str, Any], cfg: dict, step: Step = print) -> dict[int, dict]:
    """Draw what each part's plan uses and is missing (sets and characters seen from low or high, prop sides), all at
    once, into the story's kit (s5_plan.plan_extras). Call it once the set angles the plan's low and high shots stand
    on are drawn (heights of an angle not drawn yet come back in `waiting`); call `restage` after it. Returns {part:
    report} (`fallback_shots`: shots that go back to eye level; `changed`: restage has something to do).

    Reads: the part's plan.json, plan_raw.json; the kit's bible.json and drawings. Writes: the kit's bible.json (under
    the design module's lock, so only safe beside other drawing steps in the same process), its sets/, characters/,
    props/ and llm/; the part's bible.json and the new drawings copied into its folder; plan_extras.json."""
    return _each_part(raw, "Draw the extras", lambda job: s5_plan.plan_extras(job, cfg), step)


def restage(raw: dict[str, Any], cfg: dict, step: Step = print) -> dict[int, dict]:
    """Stage every part's saved answer again on the drawings there are now, with no model call (s5_plan.restage):
    the part's copy of the kit is synced first. Returns {part: {"changed", "redo", "provisional", "problems",
    "extras_left"}}: `redo` lists the shots whose staging changed enough that animation written for them should be
    written again (s5_plan.RESTAGE_MOVE_PX), `provisional` what is still not drawn.

    Reads: the kit's bible.json and drawings; the part's plan_raw.json, plan_extras.json, plan.json, part.json,
    select.json, lines.json, words.json, envelope.json, bible.json. Writes, in the part's folder: bible.json and its
    copies of the kit's drawings (s4_bible.sync_kit, which may also write kit_geometry.json), plan.json."""
    return _each_part(raw, "Restage", lambda job: s5_plan.restage(job, cfg), step)


# ---------------------------------------------------------------------------------------------------- the view


def _file(job_id: str, rel: str | None, must_exist: bool = True) -> str | None:
    if not rel:
        return None
    return _url(jobmod.WORK / job_id / rel, must_exist)


def _actor_drawing(bc: dict | None, cid: str, pose: str, view: str) -> tuple[str, tuple[float, float], tuple[float, float]]:
    """(svg path in the job, (viewbox w, h), (ground x, y)): the drawing the composer picks for a pose and view."""
    bc = bc or {}
    # a turned view (three_quarter, side, back) is its own standing drawing, as the composer picks it
    tq = (bc.get("views") or {}).get(view) if (view != "front" and pose == "standing") else None
    if tq and tq.get("svg"):
        vb, gr = tq.get("viewbox") or [600, 900], tq.get("ground") or [300, 880]
        return tq["svg"], (float(vb[0]), float(vb[1])), (float(gr[0]), float(gr[1]))
    entry = ((bc.get("poses") or {}).get(pose)) or {}
    rel = entry.get("svg") if pose != "standing" else None
    rel = rel or bc.get("svg") or f"characters/{cid}.svg"
    vb, gr = entry.get("viewbox") or [600, 900], entry.get("ground") or [300, 880]
    return rel, (float(vb[0]), float(vb[1])), (float(gr[0]), float(gr[1]))


def _read_line_check(pdir: Path) -> dict[str, Any] | None:
    """The part's line_check.json (per-line picture check), or None when missing or malformed."""
    try:
        data = stories.read_json(pdir / "line_check.json")
    except Exception:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("lines"), list) else None


def _check_for(ln: dict[str, Any], checks: list[dict[str, Any]]) -> LineCheck | None:
    """The check of one line: matched on scene + line index, else on scene + text."""
    for c in checks:
        if not isinstance(c, dict) or c.get("scene") != ln.get("scene"):
            continue
        same = ("line" in c and c.get("line") == ln.get("i")) or (
            "line" not in c and c.get("text") and c.get("text") == ln.get("hinglish"))
        if same and c.get("verdict") in ("yes", "partly", "no"):
            return LineCheck(verdict=c["verdict"], shows=str(c.get("shows") or ""),
                             missing=str(c.get("missing") or ""), fix=str(c.get("fix") or "none"))
    return None


def _line_check_summary(data: dict[str, Any] | None) -> LineCheckSummary | None:
    if not data:
        return None
    sm = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    try:
        return LineCheckSummary(made_at=str(data.get("made_at") or ""), yes=int(sm.get("yes", 0)),
                                partly=int(sm.get("partly", 0)), no=int(sm.get("no", 0)),
                                key_no=int(sm.get("key_no", 0)))
    except (TypeError, ValueError):
        return None


def _shot_view(job_id: str, shot: dict[str, Any], bible: dict[str, Any], lines: list[dict[str, Any]],
               checks: list[dict[str, Any]] | None = None) -> StoryboardShot:
    chars = {c["id"]: c for c in bible.get("characters") or []}
    settings = {s["id"]: s for s in bible.get("settings") or []}
    lib = bible.get("props") or {}
    setting = settings.get(shot.get("setting")) or {}
    angle = shot.get("angle") or ""
    angle_entry = ((setting.get("angles") or {}).get(angle)) or {}
    svg = angle_entry.get("svg")
    h = camera_height.height_of(shot)
    n = camera_height.numbers({})
    if h != "eye":    # the place drawn from that height, when it was (decision 0041)
        he = camera_height.set_entry(angle_entry, h)
        if he and _file(job_id, he["svg"]):
            svg = he["svg"]

    subject = shot["subject"] if "subject" in shot else acting.main_subject(shot, lines)
    actors = []
    for ch in sorted(shot.get("characters") or [], key=lambda c: c.get("y", 0.8)):
        cid = ch["id"]
        pose, view = ch.get("pose") or "standing", ch.get("view") or "front"
        bc = chars.get(cid)
        rel, (vw, vh), (gx, gy) = _actor_drawing(bc, cid, pose, view)
        sc = float(ch.get("scale", 1.0))
        tilt = tilt_origin = None
        if h != "eye":
            he = camera_height.char_entry(bc, view, h) if pose == "standing" else None
            if he and _file(job_id, he["svg"]):    # drawn from that height: no tilt
                rel = he["svg"]
                vb, gr = he.get("viewbox") or [600, 900], he.get("ground") or [300, 880]
                vw, vh, gx, gy = float(vb[0]), float(vb[1]), float(gr[0]), float(gr[1])
            else:
                tilt = camera_height.tilt_css(h, n, sc)
                tilt_origin = f"{gx * sc:.1f}px {gy * sc:.1f}px"
        src = _file(job_id, rel, False)
        actors.append(StoryboardActor(
            id=cid, name=(bc or {}).get("name") or cid, src=src,
            left=ch.get("x", 0.5) * W - gx * sc, top=ch.get("y", 0.8) * H - gy * sc, width=vw * sc, height=vh * sc,
            flip=ch.get("facing") == "left", pose=pose, view=view, speaking=bool(ch.get("speaking")), subject=(cid == subject),
            tilt=tilt, tilt_origin=tilt_origin))

    props, held = [], []
    for p in shot.get("props") or []:
        entry = lib.get(p.get("id"))
        if not entry:
            continue
        if p.get("held_by"):
            who = (chars.get(p["held_by"]) or {}).get("name") or p["held_by"]
            held.append(f"{who} holds {p['id']}")
            continue
        # the side of it this shot's camera sees (decision 0034), as the composer picks it
        dv, mirror = prop_angles.pick(entry, p.get("view"), p.get("facing"))
        shown = entry["views"][dv] if dv else entry
        src = _file(job_id, shown.get("svg"), False)
        vb = shown.get("viewbox") or entry.get("viewbox") or [100, 100]
        gr = shown.get("ground") or entry.get("ground") or [vb[0] / 2, vb[1]]
        sc = float(p.get("scale", 1.0))
        tilt = camera_height.tilt_css(h, n, 1.0)
        props.append(StoryboardProp(
            id=p["id"], src=src, left=p.get("x", 0.5) * W - float(gr[0]) * sc, top=p.get("y", 0.8) * H - float(gr[1]) * sc,
            width=float(vb[0]) * sc, height=float(vb[1]) * sc, flip=mirror,
            tilt=tilt, tilt_origin=f"{float(gr[0]) * sc:.1f}px {float(gr[1]) * sc:.1f}px" if tilt else None))

    cam = shot.get("camera") or {}
    camera = ShotCamera(**{"type": cam.get("type", "static"), "from": cam.get("from", 1.0), "to": cam.get("to", 1.0),
                           "focus_x": cam.get("focus_x", 0.5), "focus_y": cam.get("focus_y", 0.5),
                           "shake": float(cam.get("shake") or 0.0),
                           "orbit_to": (shot.get("orbit") or {}).get("to_angle")})
    start, end = float(shot["start"]), float(shot["end"])
    return StoryboardShot(
        id=shot["id"], start=start, end=end, scene=shot.get("scene", ""), setting=shot.get("setting", ""),
        setting_name=setting.get("name", ""), angle=angle, framing=shot.get("framing", ""),
        transition_in=shot.get("transition_in", ""), camera=camera, set=_file(job_id, svg), actors=actors,
        props=props, held=held, beat=shot.get("beat", ""), subject=subject, camera_height=h,
        lines=[ShotLine(speaker=ln.get("speaker", "narrator"), hinglish=ln.get("hinglish", ""),
                         check=_check_for(ln, checks or []))
               for ln in lines if float(ln.get("start", 0)) < end and float(ln.get("end", 0)) > start])


def storyboard_view(story_id: str) -> StoryStoryboard:
    out = []
    for p in _script_parts(story_id):
        n = int(p["part"])
        pdir = _pdir(story_id, n)
        job_id = pdir.name
        env = stories.read_json(pdir / "envelope.json")
        estimated = story_audio.is_estimated(pdir)
        plan = stories.read_json(pdir / "plan.json")
        bible = stories.read_json(pdir / "bible.json")
        lines = stories.read_json(pdir / "lines.json")
        lines = lines if isinstance(lines, list) else []
        shots, version, checks = [], None, []
        lc = _read_line_check(pdir)
        if isinstance(plan, dict) and isinstance(bible, dict):
            shots = [_shot_view(job_id, s, bible, lines, lc["lines"] if lc else None) for s in plan.get("shots") or []]
            version = plan.get("rulebook_version")
            # measured against the rulebook version it was planned with; a part planned before any gets the newest
            checks = rule_checks.storyboard_checks(plan, plan.get("reel_kind"), version, lines=lines)
        out.append(StoryboardPart(
            part=n, title=p.get("title", ""),
            duration=float(env["duration"]) if isinstance(env, dict) and env.get("duration") is not None else None,
            audio=None if estimated else (_url(pdir / "audio.wav") or _url(pdir / "audio_voice.wav")),
            estimated=estimated, shots=shots, rulebook_version=version, checks=checks,
            line_check=_line_check_summary(lc)))
    return StoryStoryboard(parts=out)
