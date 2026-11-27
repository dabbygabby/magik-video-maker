"""Hook variants and MP4 rendering of a studio story.

A VARIANT is the same video with only the start changed: the opening lines, the hook card, the first shot or two that
cover the opening, their voice, captions and first sound hit. Everything after is reused and shifted in time to fit.
`hooks.json` carries the variants (`variants[]`, `main`); the part's top-level fields equal the main variant, so the
normal flow (storyboard, voices, sound, animation) already runs with the main hook. Variants are made one by one from
the Animation step, each in its own job folder `work/<story>-p<part>-h<index>/`:

1. the part's job is cloned (small files copied, drawings hard-linked, the voice and compose caches copied) and its
   `part.json` gets the variant's opening spliced into the first scene (the later lines are the main's, edits included);
2. the voice is made again by the normal per-scene voicing: a scene whose text and neighbours are unchanged comes from
   the voice cache (the cache key holds the neighbouring scenes' text, so the scene after the opening is voiced again);
3. the main plan is re-timed to the variant's line times (`reelgen.retime`) and only the shots that overlap the
   opening are re-planned (a planner call with a note); the later shots are the main's, shifted;
4. the variant is mixed from the story's sound plan (the line numbers of the first scene remapped);
5. the main's creative layer is reused for every shot that was not re-planned: its code runs in the main's time
   coordinates, shifted by the shot's new start minus its old one (`REEL.shift`, see `composer.assemble` and kit.js
   `shiftTl`); only the opening shots are written again (one `s6_shot` call each, plus fix rounds for them), then the
   picture is measured like the main's.

`render_video` renders the main video or a variant to `work/<job>/<job>.mp4` (the studio serves it from /files/work).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen import job as jobmod
from reelgen import channels, composer, pipeline, platform_cuts, render, retime
from reelgen.config import ROOT
from reelgen.job import Job, StageError
from reelgen.llm import LLM
from reelgen.stages import s6_compose, s7_qa
from reelgen.studio import stories, story_animation, story_audio, tasks
from reelgen.studio.schemas import (
    HookVariantView,
    MainVariant,
    RenderInfo,
    StoryVariants,
    Task,
    VariantsPart,
)
from reelgen.studio.story_storyboard import _pdir, _script_parts, _url

Step = Callable[[str], None]

HOOKS_FILE = "hooks.json"
SOUND_PLAN = "sound_plan.json"
MAKING_TIMEOUT = 3 * 3600      # a variant "making" for longer than this was left by a worker that died
# what a variant job does not inherit from the part's job (rebuilt, or about the main's own state)
SKIP = {"llm", "composition", "iterations", "qa", "picture_frames", "picture.json", "render.json", "variant.json",
        "compose_parts", "compose.json", "voice_measure.json", "sound_measure.json", "job.json",
        "compose_shots.json", "video.json"}
COPY_DIRS = {"voice", "sound"}  # written into by the voicing and the mix: real copies, never hard links


# ------------------------------------------------------------------------------------------------- hooks.json


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def variant_id(story_id: str, part: int, index: int) -> str:
    return f"{story_id}-p{part}-h{index}"


def _vdir(story_id: str, part: int, index: int) -> Path:
    return jobmod.WORK / variant_id(story_id, part, index)


def hooks_part(story_id: str, part: int) -> dict[str, Any] | None:
    data = stories.read_json(stories.story_dir(story_id) / HOOKS_FILE)
    if not isinstance(data, dict):
        return None
    return next((h for h in data.get("parts") or [] if h.get("part") == part), None)


def variants_of(hp: dict[str, Any] | None) -> tuple[list[dict[str, Any]], int]:
    """(the part's hook variants, the main's index). A hooks.json written before variants is one variant: the main."""
    if not hp:
        return [], 0
    vs = hp.get("variants")
    if isinstance(vs, list) and vs:
        main = hp.get("main", 0)
        return vs, main if isinstance(main, int) and 0 <= main < len(vs) else 0
    return [{"angle": hp.get("angle", ""), "replace_first": hp.get("replace_first", 0),
             "opening": hp.get("opening") or [], "hook_text": hp.get("hook_text", ""), "why": ""}], 0


def _signature(v: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps([v.get("opening"), v.get("hook_text"), v.get("replace_first")], sort_keys=True,
                                   ensure_ascii=False).encode()).hexdigest()[:12]


def _opening_text(v: dict[str, Any]) -> str:
    return " ".join((ln.get("hinglish") or "").strip() for ln in v.get("opening") or []).strip()


# ------------------------------------------------------------------------------------------ splicing the opening


def variant_head(main_v: dict[str, Any], variant: dict[str, Any],
                 original: list[dict[str, Any]] | None) -> tuple[int, list[dict[str, Any]]]:
    """(how many first-scene lines of the main's part.json differ from the variant, the variant's lines for them).
    Each hook replaces the first `replace_first` lines of the script as it was before the hooks (`original`: that
    script's first-scene lines). When the two hooks replace different numbers of lines, the lines in between are the
    main's to drop (the variant replaces more) or the original's to put back (the variant replaces fewer)."""
    m_rf, v_rf = int(main_v.get("replace_first") or 0), int(variant.get("replace_first") or 0)
    r = max(m_rf, v_rf)
    back = []
    if v_rf < r:
        if original is None or len(original) < r:
            raise StageError("The script from before the hooks is missing, so this hook's video can't be made")
        back = [dict(ln) for ln in original[v_rf:r]]
    return len(main_v.get("opening") or []) + (r - m_rf), [dict(ln) for ln in variant.get("opening") or []] + back


def _original_first_lines(story_id: str, part: int) -> list[dict[str, Any]] | None:
    before = stories.read_json(stories.story_dir(story_id) / "script_before_hooks.json")
    for p in (before or {}).get("parts") or []:
        if int(p.get("part", 0)) == part:
            return list(p["scenes"][0]["lines"])
    return None


def splice_opening(part: dict[str, Any], main_len: int, variant: dict[str, Any],
                   head: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """`part` (the main's part.json) with the main's `main_len` opening lines replaced by the variant's (`head`, by
    default its opening). The later lines are the main's (so the creator's edits stay) and the first scene's sfx line
    numbers follow them."""
    p = copy.deepcopy(part)
    sc = p["scenes"][0]
    new = [dict(ln) for ln in (variant.get("opening") or [] if head is None else head)]
    if new:
        new[0]["beat"] = "hook"
    sc["lines"] = new + sc["lines"][main_len:]
    fx: list[dict[str, Any]] = []
    for f in sc.get("sfx") or []:
        i = f["line"] - main_len + len(new) if f["line"] >= main_len else 0
        if not any(g["line"] == i for g in fx):
            fx.append(dict(f, line=i))
    sc["sfx"] = fx
    if new:
        p["hook"] = new[0]["hinglish"]
    p["hook_text"] = (variant.get("hook_text") or "").strip()
    return p


def _line_map(main_len: int, new_len: int) -> Callable[[int | None], int | None]:
    """A line number of the first scene in the main -> the same line in the variant (None: no such line)."""
    def f(i: int | None) -> int | None:
        if i is None:
            return None
        if i >= main_len:
            return i - main_len + new_len
        return i if i < new_len else None
    return f


def remap_old_lines(old_lines: list[dict[str, Any]], scene: str, main_len: int, new_len: int) -> list[dict[str, Any]]:
    """The main's lines.json numbered as the variant's lines, for `retime`: the opening lines pair up one to one."""
    f = _line_map(main_len, new_len)
    out = []
    for ln in old_lines:
        if ln.get("scene") == scene:
            j = f(int(ln["i"]))
            if j is None:
                continue
            ln = dict(ln, i=j)
        out.append(ln)
    return out


def remap_sound_part(pplan: dict[str, Any], scene: str, main_len: int, new_len: int) -> dict[str, Any]:
    """The part's sound plan (slots and turn hits, by scene and line) numbered as the variant's lines. A sound on an
    opening line the variant no longer has is dropped (-1 is a line the mix never finds)."""
    f = _line_map(main_len, new_len)
    out = copy.deepcopy(pplan)
    for slot in out.get("slots") or []:
        if slot.get("scene") == scene and slot.get("line") is not None:
            j = f(int(slot["line"]))
            slot["line"] = -1 if j is None else j
    hits = []
    for h in out.get("hits") or []:
        if h.get("scene") == scene:
            j = f(int(h["line"]))
            if j is None:
                continue
            h = dict(h, line=j)
        hits.append(h)
    out["hits"] = hits
    return out


# ---------------------------------------------------------------------------------------- re-planning the opening


def opening_end(lines: list[dict[str, Any]], scene: str, new_len: int) -> float:
    ends = [float(ln["end"]) for ln in lines if ln.get("scene") == scene and int(ln["i"]) < new_len]
    return max(ends, default=0.0)


def opening_shots(plan: dict[str, Any], t_end: float) -> list[dict[str, Any]]:
    """The shots that overlap the opening (start before it ends); always at least the first."""
    shots = plan.get("shots") or []
    out = [s for s in shots if float(s["start"]) < t_end - 0.05]
    return out or shots[:1]


def merge_opening(retimed: dict[str, Any], replanned: dict[str, Any], boundary: float, index: int) -> dict[str, Any]:
    """The re-planned plan's opening shots followed by the re-timed main's later shots, exactly as they were."""
    later = [copy.deepcopy(s) for s in retimed.get("shots") or [] if float(s["start"]) >= boundary - 0.05]
    opening = [copy.deepcopy(s) for s in replanned.get("shots") or [] if float(s["start"]) < boundary - 0.05]
    if not opening:
        opening = [copy.deepcopy(s) for s in retimed.get("shots") or [] if float(s["start"]) < boundary - 0.05]
    taken = {s["id"] for s in later}
    for s in opening:     # a new opening shot never takes the id of a later shot
        sid = s["id"]
        while sid in taken:
            sid = f"{sid}h{index}"
        s["id"] = sid
        taken.add(sid)
    opening[0]["start"] = 0.0
    opening[-1]["end"] = round(boundary, 3)
    if later:
        later[0]["start"] = round(boundary, 3)
    return dict(replanned, shots=opening + later)


def _replan(job: Job, cfg: dict, note: str) -> None:
    """The storyboard's own planner call with a note (reelgen.stages.s5_plan reads `plan_note` and the old plan)."""
    job.extra["plan_note"] = note
    job.save()
    try:
        pipeline.stage_module(job, "plan").run(job, cfg)
    finally:
        job.extra.pop("plan_note", None)
        job.save()


def _voice(job: Job, cfg: dict, part: dict[str, Any]) -> None:
    from reelgen import voice
    voice.synthesize_part(job, cfg, part)


DUR_TOL = 0.35    # a later shot whose length moved more than this (its scene was voiced differently) is re-asked too


def _brief(items: list[dict]) -> list[dict]:
    return s6_compose._brief(items)


def _compose(job: Job, main_job: Job, cfg: dict, reused: dict[str, float], note: str, step: Step) -> dict[str, Any]:
    """The variant's composition: the main's creative layer for every shot that was not re-planned (its code runs in
    the main's time coordinates, shifted by `reused[shot id]` seconds: REEL.shift), and the s6_shot call only for the
    opening shots, then the HyperFrames check with fix rounds for those shots only."""
    kit = (ROOT / "docs" / "compose-kit.md").read_text()
    plan, bible = job.read_json("plan.json"), job.read_json("bible.json")
    _, main_creative = s7_qa.latest_creative(main_job)
    by_main = {x["id"]: x for x in main_creative.get("shots", [])}
    reused = {sid: d for sid, d in reused.items() if sid in by_main}
    creative = copy.deepcopy(main_creative)
    creative["shots"] = [dict(by_main[s["id"]]) if s["id"] in reused else
                         {"id": s["id"], "props": "", "fg": "", "fx": "", "js": ""} for s in plan["shots"]]
    have = {x["id"] for x in creative.get("settings", [])}
    for s in plan["shots"]:
        if s.get("setting") not in have:
            creative.setdefault("settings", []).append({"id": s.get("setting"), "css": "", "html": ""})
            have.add(s.get("setting"))
    settings = {x["id"]: x for x in creative["settings"]}
    opening = [s["id"] for s in plan["shots"] if s["id"] not in reused]
    shot_ids = [s["id"] for s in plan["shots"]]

    from reelgen import styles
    base = {"kit": kit, "story": bible["story"], "style": bible["style"],
            "motion_rules": styles.section(styles.direction(bible), "Motion")}
    llm = LLM(cfg, job.llm_dir)
    shot_context = getattr(composer, "shot_context", lambda plan, settings, sid: {})

    def problems(kind, pid, part):
        ctx = shot_context(plan, settings, pid) if kind == "shot" else {}
        return composer.part_problems(kind, pid, part, **ctx)

    part_warnings: list[dict[str, Any]] = []

    def warn(key: str, fallback: str, reason: str) -> None:
        part_warnings.append({"part": key, "fallback": fallback, "reason": reason[:600], "rejected": None})
        step(f"{key}: {fallback}")

    def ask(sid):
        i = shot_ids.index(sid)
        v = s6_compose.shot_variables(base, plan, bible, i, (settings.get(plan["shots"][i].get("setting")) or {}).get("html", ""), cfg)
        try:
            res = s6_compose._ask_part(llm, "s6_shot", v, s6_compose.SHOT_SCHEMA, cfg, "shot", sid, problems, None,
                                       note=note)
            if res[1].get("mended"):
                warn(f"shot {sid}", s6_compose.MENDED, res[1]["mended"])
            return res
        except Exception as e:  # noqa: BLE001 - one bad shot plays salvaged or plain, as on the main path
            probs = getattr(e, "problems", []) or []
            data, how = s6_compose.salvage_part("shot", sid, getattr(e, "data", None), probs, problems)
            warn(f"shot {sid}", "played with empty stand-ins for the elements it looks up" if how == "stubbed"
                 else "played plain", "; ".join(probs) or str(e) or e.__class__.__name__)
            return data, {"seconds": 0, "attempts": 0, "fallback": how,
                          "answered": getattr(e, "data", None) is not None}

    step(f"Animating {len(opening)} opening shot(s), reusing {len(reused)}")
    from concurrent.futures import ThreadPoolExecutor
    calls = len(opening)
    with ThreadPoolExecutor(max_workers=max(1, min(int(cfg.get("compose_workers", 8)), len(opening) or 1))) as ex:
        answers = list(ex.map(ask, opening))
    if opening and all(m.get("fallback") and not m.get("answered") for _d, m in answers):
        # every call failed without an answer: that is the model (limit, backend, network), not one bad shot
        raise StageError("No opening shot could be asked: " + "; ".join(w["reason"] for w in part_warnings[:3]))

    def put(sid: str, data: dict[str, Any]) -> None:
        entry = next(x for x in creative["shots"] if x["id"] == sid)
        entry.update({k: data.get(k, "") for k in ("props", "fg", "fx", "js")})
        _old, rest = composer.css_of_shot(creative.get("css", ""), sid)
        creative["css"] = (rest + "\n" + (data.get("css") or "")).strip() if (data.get("css") or "").strip() else rest

    for sid, (data, _meta) in zip(opening, answers):
        if (data.get("css") or "").strip():
            creative["css"] = (creative.get("css", "") + "\n" + data["css"]).strip()
        entry = next(x for x in creative["shots"] if x["id"] == sid)
        entry.update({k: data.get(k, "") for k in ("props", "fg", "fx", "js")})

    def shot_part(sid: str) -> dict[str, Any]:
        entry = next(x for x in creative["shots"] if x["id"] == sid)
        css, _rest = composer.css_of_shot(creative.get("css", ""), sid)
        return {**{k: entry.get(k, "") for k in ("props", "fg", "fx", "js")}, "css": css}

    def blame(errs: list[dict]) -> tuple[dict[str, list[str]], list[str]]:
        all_parts = {f"shot {sid}": shot_part(sid) for sid in shot_ids}
        all_parts.update({f"setting {k}": v for k, v in settings.items()})
        return s6_compose._error_parts(errs, shot_ids, list(settings), parts=all_parts, plan=plan,
                                       page=project / "index.html")

    def opening_targets(by: dict[str, list[str]], glob: list[str]) -> dict[str, list[str]]:
        groups = {k: v for k, v in s6_compose.fix_targets(by, glob, shot_ids).items()
                  if k.startswith("shot ") and k[5:] in opening}
        if not groups and glob and not by:   # the main passed this check and only the opening is new: theirs
            groups = {f"shot {sid}": list(glob) for sid in opening}
        return groups

    project, dur = job.path("composition"), float(plan.get("duration") or 0)
    rounds, errors, warnings = 0, [], []
    by: dict[str, list[str]] = {}
    glob: list[str] = []
    max_rounds = int(cfg.get("compose_fix_rounds", 2))
    for rnd in range(max_rounds + 1):
        rounds = rnd
        composer.assemble(job, cfg, plan, bible, creative, project, shifts=reused)
        errors, warnings = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4)))
        if not errors:
            break
        by, glob = blame(errors)
        groups = opening_targets(by, glob)
        if not groups or rnd == max_rounds:
            break                      # nothing this variant wrote is blamed (re-asking cannot fix it), or no rounds left
        creative, _done, failed = s7_qa.redo_parts(llm, cfg, kit, creative, groups)
        calls += len(groups)
        for f in failed:               # a failed fix keeps the version it was asked to fix
            step(f"Couldn't fix {f['part']}, kept the version before: {str(f['reason'])[:160]}")
    if errors:
        # what the check still blames among the opening shots plays plain, then the page is checked once more
        blamed = [k for k in opening_targets(by, glob) if k in by]
        if blamed and not any(s6_compose._is_runtime(x) for x in glob):
            for key in blamed:
                put(key[5:], s6_compose.plain_part("shot", "; ".join(by[key])[:300]))
                warn(key, "played plain", "page check: " + "; ".join(by[key]))
            rounds += 1
            composer.assemble(job, cfg, plan, bible, creative, project, shifts=reused)
            errors, warnings = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4)))
    if errors:
        raise StageError("The variant's composition still has errors: " + "; ".join(s6_compose._problem_lines(errors)[:5]))
    job.write_json("creative_r0.json", creative)
    meta = {"variant": True, "rounds": rounds, "errors": _brief(errors),
            "warnings": [{"code": "part_fallback", "selector": w["part"], "message": f"{w['fallback']}: {w['reason']}"}
                         for w in part_warnings if w["fallback"] != s6_compose.MENDED] + _brief(warnings), "part_warnings": part_warnings,
            "asked": opening, "reused": reused, "calls": calls, "reel_kind": cfg.get("reel_kind")}
    job.write_json("compose.json", meta)
    return meta


# ----------------------------------------------------------------------------------------------------- making


def _link_or_copy(src: str, dst: str) -> str:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
    return dst


def clone_job(src: Path, dst: Path) -> None:
    """The variant job folder from the part's: small files copied, drawings hard-linked, the voice and sound takes
    copied (a changed take is rewritten in place and must never touch the main's). The compose cache is not needed: the
    variant takes the main's creative layer."""
    dst.mkdir(parents=True, exist_ok=False)
    for e in src.iterdir():
        name = e.name
        if name in SKIP or name.startswith(".") or name.endswith(".mp4") or name.startswith("creative_"):
            continue
        if e.is_dir():
            shutil.copytree(e, dst / name, copy_function=shutil.copy2 if name in COPY_DIRS else _link_or_copy)
        else:
            shutil.copy2(e, dst / name)


def _write_status(vdir: Path, **fields: Any) -> dict[str, Any]:
    """Merge fields into `variant.json` (atomic)."""
    path = vdir / "variant.json"
    data = stories.read_json(path)
    data = {**(data if isinstance(data, dict) else {}), **fields}
    stories.write_json(path, data)
    return data


def read_status(vdir: Path) -> dict[str, Any]:
    data = stories.read_json(vdir / "variant.json")
    return data if isinstance(data, dict) else {}


def _check_variant(story_id: str, part: int, index: int) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """(the part's hooks, its variants, the main's index) for a variant that can be made; KeyError / ValueError /
    Conflict otherwise."""
    if part not in {int(p["part"]) for p in _script_parts(story_id)}:
        raise KeyError(f"part {part}")
    hp = hooks_part(story_id, part)
    variants, main = variants_of(hp)
    if not hp or not 0 <= index < len(variants):
        raise KeyError(f"variant {index}")
    if index == main:
        raise ValueError("That hook is the main video: it is made by the Animation step")
    if not (_pdir(story_id, part) / "composition" / "index.html").is_file():
        raise stories.Conflict("Animate the story first: a variant reuses the animation of the main video")
    return hp, variants, main


def make_variant(story_id: str, part: int, index: int, cfg: dict, step: Step) -> None:
    raw = stories.load_raw(story_id)
    hp, variants, main = _check_variant(story_id, part, index)
    variant = variants[index]
    vdir, main_dir = _vdir(story_id, part, index), _pdir(story_id, part)
    shutil.rmtree(vdir, ignore_errors=True)
    step(f"Preparing hook {index + 1} of part {part}")
    clone_job(main_dir, vdir)
    base = {"index": index, "angle": variant.get("angle", ""), "hook_text": variant.get("hook_text", ""),
            "main": main, "signature": _signature(variant), "started_at": _now()}
    _write_status(vdir, **base, status="making", error=None, made_at=None, made_ts=None)
    try:
        _make(story_id, part, index, raw, hp, variants[main], variant, vdir, main_dir, cfg, step)
    except Exception as exc:
        _write_status(vdir, status="failed", error=" ".join(str(exc).split())[:600])
        raise
    _write_status(vdir, status="made", error=None, made_at=_now(), made_ts=time.time())
    step(f"Hook {index + 1} of part {part} is ready")


def _make(story_id: str, part: int, index: int, raw: dict[str, Any], hp: dict[str, Any], main_v: dict[str, Any],
          variant: dict[str, Any], vdir: Path, main_dir: Path, cfg: dict, step: Step) -> None:
    main_job = Job.load(main_dir.name)
    job = Job(id=vdir.name, bible=main_job.bible or raw.get("bible"),
              extra={**main_job.extra, "story": story_id, "part": part, "scenes": None, "variant": index})
    job.save()

    main_part = main_job.read_json("part.json")
    scene = main_part["scenes"][0]["id"]
    main_len, head = variant_head(main_v, variant, _original_first_lines(story_id, part))
    new_len = len(head)
    job.write_json("part.json", splice_opening(main_part, main_len, variant, head))
    select = job.read_json("select.json")
    select["hook"] = job.read_json("part.json").get("hook", select.get("hook", ""))
    job.write_json("select.json", select)
    old_lines = remap_old_lines(main_job.read_json("lines.json"), scene, main_len, new_len)

    step(f"Voicing the new opening of part {part}")
    _voice(job, cfg, job.read_json("part.json"))
    story_audio.measure_audio_file(job, "voice")

    step("Re-timing the storyboard to the new voice")
    if not retime.retime_job(job.dir, old_lines, cfg):
        raise StageError("The part has no storyboard to re-time")
    lines = job.read_json("lines.json")
    t_end = opening_end(lines, scene, new_len)
    retimed = job.read_json("plan.json")
    covered = opening_shots(retimed, t_end)
    boundary = float(covered[-1]["end"])
    job.write_json("plan_retimed.json", retimed)
    step(f"Re-planning the {len(covered)} shot(s) of the opening")
    lines_text = "\n".join(f"- {ln.get('hinglish', '')}" for ln in head)
    _replan(job, cfg, (
        f"This is a variant of the same video with only the start changed. The opening is now these lines:\n{lines_text}\n"
        f"and this hook card: {job.read_json('part.json').get('hook_text', '')!r}.\n"
        f"Re-plan ONLY the shots that cover the opening: {', '.join(s['id'] for s in covered)} (everything before "
        f"{boundary:.2f}s). Keep every other shot exactly as it is in the previous plan: same id, timing, framing, cast, "
        f"positions, camera and acting."))
    job.write_json("plan.json", merge_opening(retimed, job.read_json("plan.json"), boundary, index))

    step("Mixing the sound")
    _mix(story_id, part, job, cfg, scene, main_len, new_len)

    main_start = {x["id"]: (float(x["start"]), float(x["end"])) for x in main_job.read_json("plan.json")["shots"]}
    later_ids = {x["id"] for x in retimed["shots"] if float(x["start"]) >= boundary - 0.05}
    reused = {x["id"]: round(float(x["start"]) - main_start[x["id"]][0], 3) for x in job.read_json("plan.json")["shots"]
              if x["id"] in later_ids and x["id"] in main_start
              and abs((float(x["end"]) - float(x["start"])) - (main_start[x["id"]][1] - main_start[x["id"]][0])) <= DUR_TOL}
    step("Animating the new opening")
    _compose(job, main_job, cfg, reused, (
        "The creator asks for this video's start to change (the rest of the video is reused): the opening is now these "
        f"lines:\n{lines_text}\nand the hook card says {job.read_json('part.json').get('hook_text', '')!r}."), step)
    story_animation.measure_picture(job, cfg)


def _mix(story_id: str, part: int, job: Job, cfg: dict, scene: str, main_len: int, new_len: int) -> None:
    plan = stories.read_json(stories.story_dir(story_id) / SOUND_PLAN)
    pplan = ((plan or {}).get("parts") or {}).get(str(part)) if isinstance(plan, dict) else None
    if not isinstance(plan, dict) or pplan is None:        # no sound step: the voice alone is the audio
        shutil.copy2(job.path("audio_voice.wav"), job.path("audio.wav"))
        return
    story_audio._mix_job(job, cfg, plan, remap_sound_part(pplan, scene, main_len, new_len))


# ---------------------------------------------------------------------------------------------------- rendering


def _end_question(story_id: str, part: int, folder: Path) -> str:
    """The part's open question: the job's part.json first, else the story's script part ("" when neither has one)."""
    def from_script() -> dict[str, Any] | None:
        try:
            return next((p for p in _script_parts(story_id) if int(p["part"]) == part), None)
        except (KeyError, stories.Conflict):
            return None
    for src in (lambda: stories.read_json(folder / "part.json"), from_script):
        q = (src() or {}).get("end_question")
        if isinstance(q, str) and q.strip():
            return q.strip()
    return ""


def _platform_cuts(story_id: str, part: int, folder: Path, base: Path, cfg: dict, step: Step) -> dict[str, Any]:
    """The Instagram and YouTube cuts of a rendered video, as render.json fields (`cuts`, `cut_errors`); a story
    without a channel gets none, and a cut that fails never fails the render."""
    try:
        cid = stories.load_raw(story_id).get("channel")
        if not cid:
            return {}
        channel = channels.get_channel(cid)
        plan = stories.read_json(folder / "plan.json") or {}
        lines = stories.read_json(folder / "lines.json")
        step("Making the Instagram and YouTube cuts")
        cuts, errors = platform_cuts.make_cuts(folder, base, plan, lines if isinstance(lines, list) else None, channel,
                                               _end_question(story_id, part, folder), cfg)
    except Exception as exc:  # noqa: BLE001
        return {"cuts": {}, "cut_errors": {"all": " ".join(str(exc).split())[:400]}}
    out: dict[str, Any] = {"cuts": cuts}
    if errors:
        out["cut_errors"] = errors
    return out


def _rebuild_page(job: Job, cfg: dict) -> None:
    """Assemble the page again from the newest saved animation code with the current plan, bible, audio and drawings
    (no model call). One small seam so tests can stub it. A hook variant's code runs on the main's timeline, so it
    keeps its `reused` shifts."""
    meta = stories.read_json(job.path("compose.json")) or {}
    shifts = meta.get("reused") if meta.get("variant") else None
    fn = getattr(s6_compose, "rebuild_page", None)       # written by the animation step; until then assemble directly
    if fn is not None and not shifts:
        fn(job, cfg)
        return
    _, creative = s7_qa.latest_creative(job)
    plan, bible = job.read_json("plan.json"), job.read_json("bible.json")
    project = job.path("composition")
    composer.assemble(job, cfg, plan, bible, creative, project, shifts=shifts or None)
    errors, _warnings = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(
        300, float(plan.get("duration") or 0), 4)))
    if errors:
        raise StageError("The rebuilt page has errors: " + "; ".join(s6_compose._problem_lines(errors)[:5]))


def _page_inputs(job: Job) -> list[Path]:
    """Every file the page was built from, in the job folder: the plan, the bible, the mixed audio, the saved
    animation code and each drawing the bible points at."""
    from reelgen.stages import s4_bible
    files = [job.path(n) for n in ("plan.json", "bible.json", "audio.wav")]
    files += list(job.dir.glob("creative_r*.json")) + list(job.dir.glob("creative_qa*.json"))
    if job.path("bible.json").is_file():
        files += [job.path(r) for r in set(s4_bible._svg_refs(job.read_json("bible.json")))]
    return [f for f in files if f.is_file()]


def ensure_page_current(folder: Path, cfg: dict, step: Step) -> bool:
    """Before a render: bring the job's drawings up to date with the story's kit and rebuild the page when any of its
    inputs is newer than it. Returns True when the page was rebuilt. A drawing whose size or ground changed after the
    storyboard was staged is refused (the staging is wrong for it) instead of rendered silently."""
    from reelgen.stages import s4_bible
    job = Job.load(folder.name)
    page = folder / "composition" / "index.html"
    changed = s4_bible.sync_kit(job)
    bad = s4_bible.geometry_block(job)
    if bad:
        raise stories.Conflict(
            "These drawings changed size or ground line since the storyboard was staged: " + ", ".join(bad[:6])
            + (f" and {len(bad) - 6} more" if len(bad) > 6 else "") + ". Stage the storyboard again, then animate.")
    born = page.stat().st_mtime_ns
    if not (any(changed[k] for k in ("sets", "props", "characters")) or changed["bible"]
            or any(f.stat().st_mtime_ns > born for f in _page_inputs(job))):
        return False
    step("The drawings, sound or plan changed since the page was built: rebuilding it")
    _rebuild_page(job, cfg)
    return True


def render_video(story_id: str, part: int, index: int | None, cfg: dict, step: Step) -> Path:
    """Render the main video (index None) or a variant to `work/<job>/<job>.mp4`; `render.json` records it."""
    if part not in {int(p["part"]) for p in _script_parts(story_id)}:
        raise KeyError(f"part {part}")
    folder = _pdir(story_id, part) if index is None else _vdir(story_id, part, index)
    if not (folder / "composition" / "index.html").is_file():
        raise stories.Conflict("Animate first" if index is None else "Make this hook's video first")
    out = folder / f"{folder.name}.mp4"
    env = stories.read_json(folder / "envelope.json")
    dur = float((env or {}).get("duration") or 0)
    step(f"Rendering {folder.name}")
    stories.write_json(folder / "render.json", {"status": "rendering", "started_at": _now()})
    try:
        ensure_page_current(folder, cfg, step)
        # the animation step renders the page alongside its check: that MP4 is used while the page is unchanged
        made = s6_compose.video_current(Job.load(folder.name), out) if hasattr(s6_compose, "video_current") else None
        if made and made.get("verify"):
            step("The video made with the animation shows this page: using it")
            res, verify = {"path": out, "seconds": 0.0, "reused": True}, made["verify"]
        else:
            res = render.render(cfg, folder / "composition", out, timeout=render.scaled_timeout(900, dur, 10))
            verify = render.verify_output(res["path"], dur, cfg)
    except Exception as exc:
        stories.write_json(folder / "render.json", {"status": "failed", "error": " ".join(str(exc).split())[:600],
                                                    "made_at": _now()})
        raise
    record = {"status": "done", "made_at": _now(), "made_ts": time.time(), "path": f"{folder.name}/{out.name}",
              "output": f"{folder.name}/{out.name}", "seconds": round(float(res["seconds"]), 1), "verify": verify}
    if res.get("reused"):
        record["reused_video"] = True
    # the video is ready before its platform cuts (the cuts are re-encodes): show it, then add the cuts
    stories.write_json(folder / "render.json", record)
    record.update(_platform_cuts(story_id, part, folder, out, cfg, step))
    stories.write_json(folder / "render.json", record)
    step("Rendered")
    return out


# --------------------------------------------------------------------------------------------------------- tasks


def _guard(raw: dict[str, Any]) -> None:
    running = [n for n in stories.STEPS if raw["steps"][n]["status"] == "running"]
    if running:
        raise stories.Conflict(f"{stories.STEP_LABELS[running[0]]} is still running")


def _fresh_making(vdir: Path) -> bool:
    st = read_status(vdir)
    return st.get("status") == "making" and time.time() - (vdir / "variant.json").stat().st_mtime < MAKING_TIMEOUT


def start_variant(story_id: str, part: int, index: int) -> Task:
    raw = stories.load_raw(story_id)
    _hp, variants, _main = _check_variant(story_id, part, index)
    _guard(raw)
    vdir = _vdir(story_id, part, index)
    if _fresh_making(vdir):
        raise stories.Conflict("This hook is already being made")
    _write_status(vdir, index=index, angle=variants[index].get("angle", ""), hook_text=variants[index].get("hook_text", ""),
                  status="making", error=None)
    try:
        return tasks.create("story_variant", f"Hook {index + 1} of part {part} · {story_id}",
                            {"story": story_id, "part": part, "index": index})
    except Exception as exc:
        _write_status(vdir, status="failed", error=f"Couldn't start the worker: {exc}")
        raise


def start_render(story_id: str, part: int, index: int | None) -> Task:
    stories.load_raw(story_id)
    if part not in {int(p["part"]) for p in _script_parts(story_id)}:
        raise KeyError(f"part {part}")
    folder = _pdir(story_id, part) if index is None else _vdir(story_id, part, index)
    if index is not None:
        vs, main = variants_of(hooks_part(story_id, part))
        if not 0 <= index < len(vs):
            raise KeyError(f"variant {index}")
        if index == main:
            raise ValueError("The main video is rendered with variant null")
        if read_status(folder).get("status") != "made":
            raise stories.Conflict("Make this hook's video first")
    if not (folder / "composition" / "index.html").is_file():
        raise stories.Conflict("Animate first")
    if (stories.read_json(folder / "render.json") or {}).get("status") == "rendering" \
            and time.time() - (folder / "render.json").stat().st_mtime < MAKING_TIMEOUT:
        raise stories.Conflict("This video is already being rendered")
    stories.write_json(folder / "render.json", {"status": "rendering", "started_at": _now()})
    label = "Render the main video" if index is None else f"Render hook {index + 1}"
    try:
        return tasks.create("story_render", f"{label} of part {part} · {story_id}",
                            {"story": story_id, "part": part, "index": index})
    except Exception as exc:
        stories.write_json(folder / "render.json", {"status": "failed", "error": f"Couldn't start the worker: {exc}"})
        raise


def run_variant_task(task: dict, cfg: dict, step: Step) -> dict[str, Any]:
    p = task["params"]
    cfg = stories.story_cfg(cfg, stories.load_raw(p["story"]))
    make_variant(p["story"], int(p["part"]), int(p["index"]), cfg, step)
    return {"kind": "variant", "id": p["story"], "part": int(p["part"]), "variant": int(p["index"])}


def run_render_task(task: dict, cfg: dict, step: Step) -> dict[str, Any]:
    p = task["params"]
    cfg = stories.story_cfg(cfg, stories.load_raw(p["story"]))
    index = p.get("index")
    render_video(p["story"], int(p["part"]), None if index is None else int(index), cfg, step)
    return {"kind": "render", "id": p["story"], "part": int(p["part"]), "variant": None if index is None else int(index)}


# -------------------------------------------------------------------------------------------------------- the view


def _render_info(folder: Path) -> RenderInfo | None:
    r = stories.read_json(folder / "render.json")
    if not isinstance(r, dict):
        return None
    status = r.get("status") or "done"
    if status == "rendering" and time.time() - (folder / "render.json").stat().st_mtime > MAKING_TIMEOUT:
        status, r = "failed", dict(r, error="The render was interrupted")
    if status not in ("rendering", "done", "failed"):
        status = "done"
    mp4 = folder / f"{folder.name}.mp4"
    cuts = {k: _url(mp4.parent / Path(str(v)).name) for k, v in (r.get("cuts") or {}).items()
            if k in platform_cuts.PLATFORMS and isinstance(v, str)} if status == "done" else {}
    return RenderInfo(status=status, url=_url(mp4) if status == "done" else None, made_at=r.get("made_at"),
                      seconds=r.get("seconds"), error=r.get("error"),
                      cuts={k: v for k, v in cuts.items() if v}, cut_errors=r.get("cut_errors") or {})


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _stale(vdir: Path, main_dir: Path, status: dict[str, Any], variant: dict[str, Any], main: int) -> bool:
    """A made variant is out of date when the main video was redone after it, or its hook or the main changed."""
    made = status.get("made_ts")
    if not isinstance(made, (int, float)):
        return False
    return (made < max(_mtime(main_dir / "compose.json"), _mtime(main_dir / "audio.wav"))
            or status.get("signature") != _signature(variant) or status.get("main") != main)


def variants_view(story_id: str) -> StoryVariants:
    out = []
    for p in _script_parts(story_id):
        n = int(p["part"])
        main_dir = _pdir(story_id, n)
        variants, main = variants_of(hooks_part(story_id, n))
        mv = variants[main] if variants else {}
        item = MainVariant(index=main, angle=mv.get("angle", ""),
                           hook_text=mv.get("hook_text") or p.get("hook_text", ""), render=_render_info(main_dir))
        pj = stories.read_json(main_dir / "part.json") or {}
        item_caption = str(p.get("caption") or pj.get("caption") or "")
        item_pinned = str(p.get("pinned_comment") or pj.get("pinned_comment") or "")
        views = []
        for i, v in enumerate(variants):
            if i == main:
                continue
            vdir = _vdir(story_id, n, i)
            st = read_status(vdir)
            status = st.get("status") if st.get("status") in ("making", "made", "failed") else "not_made"
            error = st.get("error")
            if status == "making" and not _fresh_making(vdir):
                status, error = "failed", "The worker stopped before the video was made"
            made = status == "made"
            views.append(HookVariantView(
                index=i, angle=v.get("angle", ""), hook_text=v.get("hook_text", ""), opening_text=_opening_text(v),
                why=v.get("why", ""), status=status, stale=made and _stale(vdir, main_dir, st, v, main), error=error,
                made_at=st.get("made_at") if made else None,
                src=_url(vdir / "composition" / "index.html") if made else None,
                audio=(_url(vdir / "audio.wav") or _url(vdir / "audio_voice.wav")) if made else None,
                render=_render_info(vdir) if made else None))
        out.append(VariantsPart(part=n, main=item, variants=views, caption=item_caption, pinned_comment=item_pinned))
    return StoryVariants(parts=out)
