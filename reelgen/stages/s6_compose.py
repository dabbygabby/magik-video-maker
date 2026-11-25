"""S6: the creative layer (settings art, props, per-shot choreography) written by the model,
assembled with the deterministic kit shell (reelgen.composer) and checked with HyperFrames."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console

from reelgen import render, rulebook
from reelgen.config import ROOT
from reelgen.job import Job, StageError, rel
from reelgen.llm import LLM

NAME = "compose"
OUTPUTS = ["composition/index.html", "compose.json"]


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": list(props), "properties": props}


_S = {"type": "string"}

SETTING_SCHEMA = _obj({"css": _S, "html": _S, "notes": _S})
SHOT_SCHEMA = _obj({"props": _S, "fg": _S, "fx": _S, "js": _S, "css": _S, "notes": _S})
# kept for reference: the combined creative layer that composer.assemble consumes
CREATIVE_SCHEMA = _obj({
    "settings": {"type": "array", "items": _obj({"id": _S, "css": _S, "html": _S})},
    "shots": {"type": "array", "items": _obj({"id": _S, "props": _S, "fg": _S, "fx": _S, "js": _S})},
    "css": _S,
    "notes": _S,
})

_CHAR_KEYS = ("id", "name", "role", "look", "outfit", "accessories", "palette",
              "acting_notes", "gestures", "scale")
_SHOT_KEYS = ("props", "fg", "fx", "js", "css", "notes")
_PROP_KEYS = ("name", "description", "parts", "grip", "beam_origin", "flame")


# console errors raised by kit.js itself while building the plan's actions (not by a creative part's code)
KIT_ERROR = re.compile(r"unknown acting action|\swalk_to: |\sacting [a-z_]+: ")


def part_cache_key(cfg: dict, prompt: str) -> str:
    return hashlib.sha1("\n".join([cfg["model_compose"], str(cfg.get("compose_effort", "medium")),
                                    prompt]).encode()).hexdigest()


MARKUP_FIELDS = ("props", "fg", "fx", "html")


def _keep_markup(new: dict, previous: dict | None) -> None:
    """A fix call that answers a markup field with a placeholder ("See the fx markup above.", "\\") instead of the
    markup loses every element in it (seen twice in a row on one shot, although the prompt forbids it). A non-empty
    markup field with no tag in it is a placeholder: keep the previous markup there. An empty field stays empty."""
    if not previous:
        return
    for k in MARKUP_FIELDS:
        old, cur = previous.get(k), new.get(k)
        if isinstance(old, str) and "<" in old and isinstance(cur, str) and cur.strip() and "<" not in cur:
            new[k] = old


def _ask_part(llm: LLM, name: str, variables: dict, schema: dict, cfg: dict, kind: str,
              part_id: str, part_problems, cache_dir: Path | None = None, note: str | None = None) -> tuple[dict, dict]:
    """One part call. Returns (data, {"seconds", "attempts"}). With `cache_dir`, a part already answered for
    the exact same prompt in an unfinished compose run is reused (see run: crash-resume only)."""
    cfile = key = None
    if cache_dir is not None:
        key = part_cache_key(cfg, llm.render_prompt(name, variables) + (f"\n\nNOTE: {note}" if note else ""))
        cfile = cache_dir / f"{kind}_{re.sub(r'[^A-Za-z0-9_.-]', '_', part_id)}.json"
        try:
            hit = json.loads(cfile.read_text())
        except (OSError, ValueError):
            hit = None
        if hit and hit.get("key") == key and not part_problems(kind, part_id, hit["data"]):
            return hit["data"], {"seconds": 0, "attempts": 0, "cached": True}
    attempts = [0]
    previous = variables.get("previous") if isinstance(variables.get("previous"), dict) else None

    def validate(d):
        attempts[0] += 1
        _keep_markup(d, previous)
        probs = part_problems(kind, part_id, d)
        if probs:
            raise ValueError("\n".join(probs))

    t0 = time.time()
    data = llm.ask(name, variables, schema=schema, model=cfg["model_compose"],
                   effort=cfg.get("compose_effort", "medium"), max_tokens=64000,
                   validate=validate, retries=1, note=note)
    if cfile is not None:
        cfile.write_text(json.dumps({"key": key, "data": data}, ensure_ascii=False))
    return data, {"seconds": round(time.time() - t0, 1), "attempts": max(attempts[0], 1)}


def _parallel(jobs: list, fn, say, label, workers: int = 8) -> list:
    """Run fn(job) in threads; print a line per finished call; re-raise the first failure."""
    if not jobs:
        return []
    def one(j):
        res = fn(j)
        say(f"✓ {label(j)} " + ("cached (unfinished run)" if res[1].get("cached") else f"{res[1]['seconds']:.0f} s"))
        return res
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as ex:
        return list(ex.map(one, jobs))


def _problem_lines(errors: list[dict]) -> list[str]:
    out = []
    for f in errors:
        sel = f.get("selector") or ""
        at = f" @ t={f['time']:.2f}s" if isinstance(f.get("time"), (int, float)) else ""
        out.append(f"[{f.get('code', '')}] {sel}{at}: {f.get('message', '')}".replace("  ", " "))
    return out


def _brief(items: list[dict], n: int = 30) -> list[dict]:
    return [{k: f.get(k) for k in ("code", "selector", "message") if f.get(k) is not None}
            for f in items[:n]]


def _keep_iteration(job: Job, cfg: dict, project, rnd: int, times: list[float],
                    errors: list[dict], warnings: list[dict], dur: float = 0.0) -> None:
    """Keep each round's check result and shot-midpoint stills in iterations/r<n>/, because assemble()
    wipes composition/ every round. Stills are best-effort: a broken round may not snapshot."""
    out = job.path(f"iterations/r{rnd}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "check.json").write_text(json.dumps(
        {"round": rnd, "errors": _brief(errors), "warnings": _brief(warnings)}, ensure_ascii=False, indent=2))
    try:
        render.snapshot(cfg, project, times, out, timeout=render.scaled_timeout(300, dur, 2))
    except StageError as e:
        (out / "snapshot_error.txt").write_text(str(e))


def _error_parts(errors: list[dict], shot_ids: list[str], set_ids: list[str]) -> tuple[dict, list[str]]:
    """Attribute check errors to parts. Returns ({part key: [problem lines]}, global problem lines)."""
    by: dict[str, list[str]] = {}
    glob: list[str] = []
    for f in errors:
        line = _problem_lines([f])[0]
        text = f"{f.get('selector') or ''} {f.get('message') or ''}"
        keys = []
        for sid in shot_ids:
            n = re.escape(sid)
            if re.search(rf"#{n}(?![A-Za-z0-9_])|(?<![A-Za-z0-9_]){n}-|shot {n}:", text):
                keys.append(f"shot {sid}")
        for st in set_ids:
            if re.search(rf"\.set-{re.escape(st)}(?![\w-])", text):
                keys.append(f"setting {st}")
        if keys:
            for k in keys:
                by.setdefault(k, []).append(line)
        else:
            glob.append(line)
    return by, glob


def _combine(settings: dict, shots: dict, plan: dict) -> dict:
    sh = [{"id": s["id"], **{k: shots[s["id"]].get(k, "") for k in ("props", "fg", "fx", "js")}}
          for s in plan["shots"]]
    css = "\n".join(shots[s["id"]].get("css", "") or "" for s in plan["shots"]).strip()
    notes = " | ".join([f"setting {k}: {v.get('notes', '')}" for k, v in settings.items()]
                       + [f"shot {k}: {v.get('notes', '')}" for k, v in shots.items()])
    return {"settings": [{"id": k, "css": v.get("css", ""), "html": v.get("html", "")}
                         for k, v in settings.items()],
            "shots": sh, "css": css, "notes": notes}


def continues_of(shots_plan: list[dict], i: int) -> str | None:
    """Id of the shot this one is merged into (a `continuous` shot with the same setting and angle), else None."""
    if i == 0 or shots_plan[i].get("transition_in") != "continuous":
        return None
    a, b = shots_plan[i - 1], shots_plan[i]
    return a["id"] if (a.get("setting") == b.get("setting") and a.get("angle") == b.get("angle")) else None


def _neighbour(s):
    return {"id": s["id"], "framing": s.get("framing"), "beat": s.get("beat")} if s else None


def kit_overlays(plan: dict, shot: dict, cfg: dict | None = None) -> str:
    """The kit's cards and counter on screen during `shot`, with the box they cover (px, the 1080×1920 frame) and when,
    so the shot's stickers stay out from under them (the hook card is the cover frame: it covers the top of the
    first seconds)."""
    cfg = cfg or {}
    card_y, hud_y = int(cfg.get("card_y", 210)), int(cfg.get("hud_y", 190))
    a, b = float(shot["start"]), float(shot["end"])
    out = []
    for c in plan.get("cards") or []:
        if float(c["start"]) < b and float(c["end"]) > a:
            h = 270 if c["kind"] == "hook" else 160                      # two lines of 84 px / one 62 px pill, tilted
            box = [0, 0, 1080, 1920] if c["kind"] == "outro" else [40, card_y - 20, 1040, card_y + h]
            out.append({"what": f"{c['kind']} card", "text": c.get("text", ""), "start": c["start"], "end": c["end"],
                        "box": box})
    hud = plan.get("hud")
    if hud and float(hud.get("start", 0)) < b and float(hud.get("end", plan.get("duration", b))) > a:
        out.append({"what": "counter", "start": hud.get("start"), "end": hud.get("end"),
                    "box": [240, hud_y - 10, 840, hud_y + 100]})
    return json.dumps(out, ensure_ascii=False) if out else "none"


def shot_variables(base: dict, plan: dict, bible: dict, i: int, setting_html: str, cfg: dict | None = None) -> dict:
    """The s6_shot prompt variables of plan shot `i` (`base` = kit, story, style, motion_rules)."""
    shots_plan = plan["shots"]
    bchars = {c["id"]: c for c in bible["characters"]}
    bprops = bible.get("props") or {}
    caps = [{"text": c["text"], "start": c["start"], "end": c["end"]} for c in plan.get("captions", [])]
    s = shots_plan[i]
    ids = [c["id"] for c in s.get("characters", [])]
    return dict(base,
                characters=[{k: bchars[c].get(k) for k in _CHAR_KEYS} for c in ids if c in bchars],
                setting_html=setting_html or "(drawn by the kit from the set angle; you do not draw it)",
                angle=s.get("angle") or "none",
                props_library=json.dumps({p["id"]: {k: bprops[p["id"]].get(k) for k in _PROP_KEYS if bprops[p["id"]].get(k) is not None}
                                          for p in s.get("props", []) if p.get("id") in bprops}, ensure_ascii=False),
                continues=continues_of(shots_plan, i) or "no",
                shot=s,
                neighbours={"previous": _neighbour(shots_plan[i - 1] if i > 0 else None),
                            "next": _neighbour(shots_plan[i + 1] if i + 1 < len(shots_plan) else None)},
                captions=[c for c in caps if c["start"] < s["end"] and c["end"] > s["start"]],
                overlays=kit_overlays(plan, s, cfg),
                turns=json.dumps([{"t": b["start"], "beat": b["beat"], "text": b.get("text", ""), "n": b.get("n", 0)}
                                  for b in plan.get("beats", []) if b["start"] < s["end"] and b["end"] > s["start"]],
                                 ensure_ascii=False),
                start=s["start"], end=s["end"], dur=f"{s['end'] - s['start']:.2f}", shot_id=s["id"])


def run(job: Job, cfg: dict) -> None:
    import reelgen.composer as _composer  # lazy: written separately
    from reelgen.composer import assemble, part_problems as _part_problems
    shot_context = getattr(_composer, "shot_context", lambda plan, settings, sid: {})

    console = Console()
    say = console.print
    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    kit = (ROOT / "docs" / "compose-kit.md").read_text()

    shots_plan = plan["shots"]
    workers = max(1, int(cfg.get("compose_workers", 8)))
    shot_ids = [s["id"] for s in shots_plan]
    used_sets = []
    for s in shots_plan:
        if s.get("setting") not in used_sets:
            used_sets.append(s.get("setting"))
    bchars = {c["id"]: c for c in bible["characters"]}
    bsets = {s["id"]: s for s in bible["settings"]}
    bprops = bible.get("props") or {}
    from reelgen import styles
    base = {"kit": kit, "story": bible["story"], "style": bible["style"],
            "motion_rules": styles.section(styles.direction(bible), "Motion")}

    llm = LLM(cfg, job.llm_dir)
    compose_note = (job.extra.get("compose_note") or "").strip() or None   # the studio's "redo with a note"
    parts: dict[str, dict] = {}
    settings: dict[str, dict] = {}
    shots: dict[str, dict] = {}

    def part_problems(kind, pid, part):
        # a shot's literal k.el lookups may also target its set art (and merged shots share a DOM): see shot_context
        ctx = shot_context(plan, settings, pid) if kind == "shot" else {}
        return _part_problems(kind, pid, part, **ctx)

    # Crash-resume: the first-pass setting/shot parts are cached by prompt while compose runs. A compose that
    # finished marks the cache complete, and the next run starts clean, so `--from-stage compose` still
    # regenerates the visuals; only a run that died part-way (render error, missing file...) reuses them.
    cache_dir = job.path("compose_parts")
    if (cache_dir / "_complete").exists():
        shutil.rmtree(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # 1. settings, in parallel. A setting whose used angles all exist in the bible is drawn by the kit from the
    # angle SVGs (kit v2), so the model is not asked for its art.
    def drawn_by_angles(sid):
        angles = (bsets.get(sid) or {}).get("angles") or {}
        used = [s for s in shots_plan if s.get("setting") == sid]
        return bool(used) and all(s.get("angle") in angles for s in used)

    def ask_setting(sid):
        used = [s for s in shots_plan if s.get("setting") == sid]
        v = dict(base, setting=bsets.get(sid, {"id": sid}), setting_id=sid, shots=[
            {"id": s["id"], "start": s["start"], "end": s["end"], "framing": s.get("framing"),
             "camera": s.get("camera"), "beat": s.get("beat"),
             "props": [p.get("description") or p.get("id") for p in s.get("props", [])],
             "fx": s.get("fx", [])} for s in used])
        return _ask_part(llm, "s6_setting", v, SETTING_SCHEMA, cfg, "setting", sid, part_problems, cache_dir)

    skipped = [sid for sid in used_sets if drawn_by_angles(sid)]
    for sid in skipped:
        settings[sid] = {"css": "", "html": "", "notes": "drawn from the bible's set angles"}
        parts[f"setting {sid}"] = {"seconds": 0, "attempts": 0, "skipped": True}
        say(f"setting {sid}: drawn from set angles, no model call")
    asked = [sid for sid in used_sets if sid not in skipped]
    for sid, (data, meta) in zip(asked, _parallel(
            asked, ask_setting, say, lambda sid: f"setting {sid}", workers)):
        settings[sid] = data
        parts[f"setting {sid}"] = meta

    # 2. shots, in parallel
    def ask_shot(i):
        v = shot_variables(base, plan, bible, i, settings[shots_plan[i].get("setting")].get("html", ""), cfg)
        return _ask_part(llm, "s6_shot", v, SHOT_SCHEMA, cfg, "shot", shots_plan[i]["id"], part_problems, cache_dir,
                         note=compose_note)

    idx = list(range(len(shots_plan)))
    for i, (data, meta) in zip(idx, _parallel(idx, ask_shot, say, lambda i: f"shot {shot_ids[i]}", workers)):
        shots[shot_ids[i]] = data
        parts[f"shot {shot_ids[i]}"] = meta

    creative = _combine(settings, shots, plan)
    job.write_json("creative_r0.json", creative)

    max_rounds = int(cfg.get("compose_fix_rounds", 2))
    project = job.path("composition")
    rounds = 0
    errors: list[dict] = []
    warnings: list[dict] = []
    times = [round((s["start"] + s["end"]) / 2, 3) for s in shots_plan]
    dur = float(plan.get("duration") or 0)
    for rnd in range(max_rounds + 1):
        rounds = rnd
        assemble(job, cfg, plan, bible, creative, project)
        report = render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4))
        errors, warnings = render.findings(report)
        _keep_iteration(job, cfg, project, rnd, times, errors, warnings, dur)
        if not errors:
            break
        say(f"[yellow]compose round {rnd}: {len(errors)} errors[/yellow]")
        kit_errs = [e for e in errors if KIT_ERROR.search(e.get("message") or "")]
        if kit_errs:
            # the shell (kit.js / composer) failed on the plan: no model can fix that by rewriting its part
            raise StageError("the kit failed on the plan (a code or plan bug, so no fix round was spent):\n"
                             + "\n".join(_problem_lines(kit_errs)))
        if rnd == max_rounds:
            break
        by, glob = _error_parts(errors, shot_ids, list(settings))
        by = {k: v for k, v in by.items() if not (k.startswith("setting ") and k[8:] in skipped)}
        if not by:
            by = {f"shot {sid}": [] for sid in shot_ids}  # all errors global: every shot
        for k in by:
            by[k] = by[k] + glob

        def fix(key):
            kind, pid = key.split(" ", 1)
            prev = settings[pid] if kind == "setting" else shots[pid]
            schema = SETTING_SCHEMA if kind == "setting" else SHOT_SCHEMA
            v = {"kit": kit, "part": key, "problems": "\n".join(by[key]), "previous": prev}
            data, meta = _ask_part(llm, "s6_fix_part", v, schema, cfg, kind, pid, part_problems)
            return (key, data), meta

        keys = list(by)
        for (key, data), meta in _parallel(keys, fix, say, lambda k: f"fix {k}", workers):
            kind, pid = key.split(" ", 1)
            (settings if kind == "setting" else shots)[pid] = data
            m = parts.setdefault(key, {"seconds": 0, "attempts": 0})
            m["seconds"] = round(m["seconds"] + meta["seconds"], 1)
            m["attempts"] += meta["attempts"]
        creative = _combine(settings, shots, plan)
        job.write_json(f"creative_r{rnd + 1}.json", creative)

    if errors:
        lines = _problem_lines(errors)
        raise StageError(f"composition still has {len(errors)} errors after {rounds} fix round(s) "
                         f"(left in {rel(project)}):\n- " + "\n- ".join(lines[:20]))

    snaps = render.snapshot(cfg, project, times, project / "qa", timeout=render.scaled_timeout(300, dur, 2))
    for p in snaps:
        say(f"snapshot {rel(p)}")

    job.write_json("compose.json", {
        "model": cfg["model_compose"],
        "effort": cfg.get("compose_effort", "medium"),
        "rounds": rounds,
        "parts": parts,
        "errors": _brief(errors),
        "warnings": _brief(warnings),
        "snapshots": [str(p.relative_to(job.dir)) if p.is_relative_to(job.dir) else str(p) for p in snaps],
        "notes": creative.get("notes", ""),
        "rulebook_version": rulebook.version(),   # the rules it was animated with (decision 0022)
        "reel_kind": cfg.get("reel_kind"),
    })
    (cache_dir / "_complete").write_text("")
    say(f"compose: {rounds} fix round(s), {len(errors)} errors, {len(warnings)} warnings")
