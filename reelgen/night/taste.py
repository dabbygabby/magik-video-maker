"""A channel's night settings and taste list, and the judge that checks ideas, takes, words and the finished reel
against it (docs/night-runs.md).

The taste list is the creator's own rules (`library/night/<cid>/settings.json` › taste; the first copy comes from
`reelgen/night/seeds/<cid>.json`). Each rule says where it is checked (`at`: idea, take, words, frames), whether it
vetoes, and whether code checks it (`check: "code"`: the template's views, variety against the latest posts, who
voices the quotes). Claude judges the rest. A veto rule that fails throws the item out; every other rule that
passes (or is unsure) adds a point, the bonus half a point, so the ranking can be read back from the verdicts."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from reelgen.config import ROOT

CHECKPOINTS = ("idea", "take", "words", "frames")
VERDICTS = ("pass", "fail", "unsure")
WHAT = {"idea": "tonight's story ideas, before anything is written",
        "take": "the writers' room's three takes (each a way to tell the story), before any words are written",
        "words": "the finished words of one reel, before it is drawn and voiced"}


# ------------------------------------------------------------------------------------------------- settings

def night_dir(cid: str, root: Path | None = None) -> Path:
    return (root or ROOT) / "library" / "night" / cid


def settings_path(cid: str, root: Path | None = None) -> Path:
    return night_dir(cid, root) / "settings.json"


def load_settings(cid: str, root: Path | None = None) -> dict[str, Any]:
    """The channel's night settings; the seed is copied in the first time."""
    path = settings_path(cid, root)
    if not path.is_file():
        seed = Path(__file__).parent / "seeds" / f"{cid}.json"
        if not seed.is_file():
            raise FileNotFoundError(f"No night settings for {cid}: write {path} (see reelgen/night/seeds/)")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(seed, path)
    return json.loads(path.read_text(encoding="utf-8"))


def rules_at(taste: dict[str, Any], at: str) -> list[dict[str, Any]]:
    return [r for r in taste.get("rules") or [] if at in (r.get("at") or [])]


def bonus_at(taste: dict[str, Any], at: str) -> list[dict[str, Any]]:
    return [b for b in taste.get("bonus") or [] if at in (b.get("at") or [])]


# ------------------------------------------------------------------------------------------------- templates, posts

def template_info(tid: str | None, root: Path | None = None) -> dict[str, Any] | None:
    if not tid:
        return None
    path = (root or ROOT) / "library" / "templates" / tid / "template.json"
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    hook = d.get("hook") if isinstance(d.get("hook"), dict) else {}
    stats = d.get("stats") if isinstance(d.get("stats"), dict) else {}
    return {"id": tid, "name": d.get("name") or tid, "views": stats.get("views"), "hook_type": hook.get("type")}


def story_template(sid: str, root: Path | None = None) -> str | None:
    """The template a story was written on: story.json, else the script's part, else the chosen take."""
    w = (root or ROOT) / "work" / sid

    def read(p: Path) -> Any:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    raw = read(w / "story.json") or {}
    if raw.get("template"):
        return raw["template"]
    script = read(w / "script.json") or {}
    for part in script.get("parts") or []:
        if part.get("template"):
            return part["template"]
    takes = read(w / "room" / "takes.json") or {}
    ch = takes.get("chosen")
    if isinstance(ch, int) and 0 <= ch < len(takes.get("takes") or []):
        return (takes["takes"][ch] or {}).get("template")
    return None


def recent_posts(cid: str, n: int = 5, root: Path | None = None) -> list[dict[str, Any]]:
    """The channel's latest posts, newest first, with the template and hook type each was written on."""
    path = (root or ROOT) / "performance" / cid / "posts.json"
    try:
        posts = json.loads(path.read_text(encoding="utf-8")).get("posts") or []
    except (OSError, ValueError, AttributeError):
        posts = []
    dated = [p for p in posts if p.get("posted_at")]
    dated.sort(key=lambda p: str(p["posted_at"]), reverse=True)
    out = []
    for p in dated[:n]:
        tid = story_template(p["story"], root) if p.get("story") else None
        info = template_info(tid, root) or {}
        out.append({"story": p.get("story"), "title": p.get("title"), "posted_at": str(p["posted_at"])[:10],
                    "template": tid, "template_name": info.get("name"), "hook_type": info.get("hook_type")})
    return out


def recent_text(posts: list[dict[str, Any]]) -> str:
    if not posts:
        return "(none known)"
    return "\n".join(f"- {p['posted_at']}: \"{p['title']}\" (template {p.get('template_name') or 'none'}, "
                     f"hook type {p.get('hook_type') or 'unknown'})" for p in posts)


# ------------------------------------------------------------------------------------------------- code checks

def code_verdict(rule: dict[str, Any], *, taste: dict[str, Any], template: str | None, posts: list[dict[str, Any]],
                 taken: list[dict[str, Any]] = (), cfg: dict[str, Any] | None = None,
                 root: Path | None = None) -> dict[str, str]:
    """The verdict of a rule code checks, for one item written on `template`. `taken`: tonight's items already
    chosen ({"template", "hook_type"}), which the item must differ from."""
    var = taste.get("variety") or {}
    info = template_info(template, root)
    rid = rule["id"]
    if rid == "strong_template":
        need = int(var.get("min_template_views") or 2_000_000)
        if not info or not isinstance(info.get("views"), (int, float)):
            return {"verdict": "unsure", "why": "no template, or its views are unknown"}
        ok = info["views"] >= need
        return {"verdict": "pass" if ok else "fail",
                "why": f"template {info['name']} has {int(info['views']):,} views (needs {need:,})"}
    if rid == "variety":
        if not template:
            return {"verdict": "unsure", "why": "no template"}
        hook = (info or {}).get("hook_type")
        used_t = [p for p in posts[:int(var.get("template_posts") or 5)] if p.get("template") == template]
        used_h = [p for p in posts[:int(var.get("hook_type_posts") or 2)] if hook and p.get("hook_type") == hook]
        same = [t for t in taken if t.get("template") == template or (hook and t.get("hook_type") == hook)]
        why = []
        if used_t:
            why.append(f"template {(info or {}).get('name', template)} was used by \"{used_t[0]['title']}\"")
        if used_h:
            why.append(f"hook type {hook} was used by \"{used_h[0]['title']}\"")
        if same:
            why.append("tonight's other reel has the same template or hook type")
        return {"verdict": "fail", "why": "; ".join(why)} if why else \
            {"verdict": "pass", "why": f"template and hook type ({hook}) not used lately"}
    if rid == "narrator_reads_quotes":
        n = int((cfg or {}).get("character_voice_lines", 1) or 0)
        return {"verdict": "pass" if n <= 1 else "fail",
                "why": f"the voice step gives characters their own voice on at most {n} line(s)"}
    return {"verdict": "unsure", "why": f"no code check for {rid}"}


def template_veto(rule: dict[str, Any], template: str | None, root: Path | None = None) -> dict[str, str] | None:
    """A rule that bans templates of some hook types (rule 4: a template that opens on a rule)."""
    banned = rule.get("template_hook_types") or []
    info = template_info(template, root)
    if banned and info and info.get("hook_type") in banned:
        return {"verdict": "fail", "why": f"template {info['name']} opens on a {info['hook_type']} hook"}
    return None


# ------------------------------------------------------------------------------------------------- outcome

def outcome(verdicts: dict[str, dict[str, str]], rules: list[dict[str, Any]], bonus: bool = False) -> dict[str, Any]:
    """vetoed: veto rules that failed; score: other rules passed or unsure, + 0.5 for the bonus."""
    vetoed = [r["id"] for r in rules if r.get("veto") and (verdicts.get(r["id"]) or {}).get("verdict") == "fail"]
    score = sum(1.0 for r in rules if not r.get("veto")
                and (verdicts.get(r["id"]) or {}).get("verdict", "unsure") != "fail")
    failed = [r["id"] for r in rules if (verdicts.get(r["id"]) or {}).get("verdict") == "fail"]
    return {"vetoed": vetoed, "failed": failed, "score": score + (0.5 if bonus else 0.0)}


def fix_notes(verdicts: dict[str, dict[str, str]], rules: list[dict[str, Any]]) -> list[str]:
    out = []
    for r in rules:
        v = verdicts.get(r["id"]) or {}
        if v.get("verdict") == "fail":
            out.append(f"Rule {r['n']} ({r['text'].split('.')[0]}): {v.get('fix') or v.get('why') or 'fix it'}")
    return out


# ------------------------------------------------------------------------------------------------- the judge

def _rules_text(rules: list[dict[str, Any]]) -> str:
    return "\n".join(f"- `{r['id']}` (rule {r['n']}{', VETO' if r.get('veto') else ''}): {r['text']}" for r in rules)


def _schema(rule_ids: list[str]) -> dict[str, Any]:
    verdict = {"type": "object", "additionalProperties": False, "required": ["rule", "verdict", "why", "fix"],
               "properties": {"rule": {"type": "string", "enum": rule_ids},
                              "verdict": {"type": "string", "enum": list(VERDICTS)},
                              "why": {"type": "string"}, "fix": {"type": "string"}}}
    item = {"type": "object", "additionalProperties": False, "required": ["index", "verdicts", "bonus", "summary"],
            "properties": {"index": {"type": "integer"}, "verdicts": {"type": "array", "items": verdict},
                           "bonus": {"type": "boolean"}, "summary": {"type": "string"}}}
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": item}}}


def judge(at: str, items: list[dict[str, Any]], *, material: Callable[[int, dict[str, Any]], str],
          template_of: Callable[[dict[str, Any]], str | None], taste: dict[str, Any], channel: dict[str, Any],
          posts: list[dict[str, Any]], llm: Any, cfg: dict[str, Any], taken: list[dict[str, Any]] = (),
          root: Path | None = None) -> list[dict[str, Any]]:
    """Judge `items` at checkpoint `at` (idea | take | words). Returns one record per item, in order:
    {verdicts: {rule_id: {verdict, why, fix}}, bonus, summary, vetoed, failed, score}."""
    rules = rules_at(taste, at)
    asked = [r for r in rules if r.get("check") != "code"]
    bonus = bonus_at(taste, at)
    answers: dict[int, dict[str, Any]] = {}
    if asked or bonus:
        ids = [r["id"] for r in asked] or ["none"]

        def check(d: dict[str, Any]) -> None:
            got = {int(i["index"]) for i in d.get("items") or []}
            missing = [k for k in range(len(items)) if k not in got]
            if missing:
                raise ValueError(f"give a verdict for every item; missing items {missing}")
            for i in d["items"]:
                have = {v["rule"] for v in i["verdicts"]}
                left = [r for r in ids if r != "none" and r not in have]
                if left:
                    raise ValueError(f"item {i['index']}: give a verdict on every rule; missing {left}")

        variables = {
            "channel_name": channel.get("name") or channel.get("id") or "", "genre": channel.get("genre") or "",
            "language": channel.get("language") or "", "what": WHAT.get(at, at),
            "rules": _rules_text(asked) or "(none: only the bonus)",
            "bonus": "\n".join(f"- `{b['id']}`: {b['text']}" for b in bonus) or "(none)",
            "recent": recent_text(posts),
            "material": "\n\n".join(f"### Item {k}\n\n{material(k, it)}" for k, it in enumerate(items))}
        data = llm.ask("taste_judge", variables, schema=_schema(ids),
                       model=cfg.get("taste_model") or cfg.get("model_compose") or cfg["model_default"],
                       effort=cfg.get("taste_effort") or "medium", max_tokens=12000, retries=2, validate=check)
        answers = {int(i["index"]): i for i in data["items"]}
    out = []
    for k, it in enumerate(items):
        a = answers.get(k) or {}
        verdicts = {v["rule"]: {"verdict": v["verdict"], "why": v.get("why", ""), "fix": v.get("fix", "")}
                    for v in a.get("verdicts") or [] if v.get("rule") != "none"}
        tid = template_of(it)
        for r in rules:
            if r.get("check") == "code":
                verdicts[r["id"]] = {**code_verdict(r, taste=taste, template=tid, posts=posts, taken=taken, cfg=cfg,
                                                    root=root), "fix": ""}
            veto = template_veto(r, tid, root)
            if veto:
                verdicts[r["id"]] = {**veto, "fix": "write it on a template that doesn't open on a rule"}
        rec = {"verdicts": verdicts, "bonus": bool(a.get("bonus")) if bonus else False,
               "summary": a.get("summary", "")}
        rec.update(outcome(verdicts, rules, rec["bonus"]))
        out.append(rec)
    return out


# ------------------------------------------------------------------------------------------------- the picture

def frame_times(plan: dict[str, Any], limit: int = 24) -> list[dict[str, Any]]:
    """One still per shot (its middle), at most `limit`, spread evenly."""
    shots = [s for s in plan.get("shots") or [] if s.get("end") is not None and s.get("start") is not None]
    if len(shots) > limit:
        step = len(shots) / limit
        shots = [shots[int(i * step)] for i in range(limit)]
    caps = plan.get("captions") or []
    out = []
    for s in shots:
        t = round((float(s["start"]) + float(s["end"])) / 2, 2)
        words = " ".join(c.get("text", "") for c in caps
                         if float(c.get("start", 0)) < float(s["end"]) and float(c.get("end", 0)) > float(s["start"]))
        out.append({"shot": s["id"], "t": t, "start": s["start"], "end": s["end"], "words": words.strip()})
    return out


def grab(video: Path, times: list[dict[str, Any]], folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in times:
        p = folder / f"{f['shot']}_{f['t']:06.2f}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(f["t"]), "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=432:-2", "-q:v", "4", str(p)], check=True, timeout=120)
        paths.append(p)
    return paths


def judge_frames(video: Path, plan: dict[str, Any], *, title: str, title_picture: str, taste: dict[str, Any],
                 channel: dict[str, Any], llm: Any, cfg: dict[str, Any], folder: Path) -> dict[str, Any]:
    """Stills of the finished reel judged on the frames rules. Returns {verdicts, problems, frames, vetoed,
    failed, score}."""
    rules = rules_at(taste, "frames")
    times = frame_times(plan)
    if not rules or not times:
        return {"verdicts": {}, "problems": [], "frames": [], **outcome({}, rules)}
    paths = grab(video, times, folder)
    ids = [r["id"] for r in rules]
    shot_ids = [f["shot"] for f in times]
    schema = {"type": "object", "additionalProperties": False, "required": ["verdicts", "problems"], "properties": {
        "verdicts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["rule", "verdict", "why"],
            "properties": {"rule": {"type": "string", "enum": ids}, "verdict": {"type": "string", "enum": list(VERDICTS)},
                           "why": {"type": "string"}}}},
        "problems": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["rule", "shot", "t", "what", "fix"],
            "properties": {"rule": {"type": "string", "enum": ids}, "shot": {"type": "string", "enum": shot_ids},
                           "t": {"type": "number"}, "what": {"type": "string"}, "fix": {"type": "string"}}}}}}

    def check(d: dict[str, Any]) -> None:
        have = {v["rule"] for v in d.get("verdicts") or []}
        left = [r for r in ids if r not in have]
        if left:
            raise ValueError(f"give a verdict on every rule; missing {left}")

    variables = {
        "channel_name": channel.get("name") or channel.get("id") or "", "genre": channel.get("genre") or "",
        "title": title, "title_picture": title_picture or title, "duration": str(plan.get("duration") or ""),
        "frames": "\n".join(f"- Still {k + 1}: shot {f['shot']}, {f['t']} s (shot {f['start']}-{f['end']} s), "
                            f"words: \"{f['words'] or '(none)'}\"" for k, f in enumerate(times)),
        "rules": _rules_text(rules)}
    data = llm.ask("taste_frames", variables, schema=schema, images=paths,
                   model=cfg.get("taste_model") or cfg.get("model_compose") or cfg["model_default"],
                   effort=cfg.get("taste_effort") or "medium", max_tokens=12000, retries=2, validate=check)
    verdicts = {v["rule"]: {"verdict": v["verdict"], "why": v.get("why", ""), "fix": ""} for v in data["verdicts"]}
    by = {f["shot"]: p for f, p in zip(times, paths)}
    problems = [{**p, "frame": str(by.get(p["shot"], ""))} for p in data.get("problems") or []]
    return {"verdicts": verdicts, "problems": problems, "frames": [str(p) for p in paths],
            **outcome(verdicts, rules)}
