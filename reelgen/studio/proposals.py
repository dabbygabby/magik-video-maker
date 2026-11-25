"""The reel study proposes changes to the rulebook (decision 0022, stage 3).

After each research pass of the reel study (examples/reel-study, its `playbook.json` version goes up), or when the
creator asks, one Claude call (`prompts/studio_rule_proposals.md`) judges the study's lessons that passed its evidence
bar (proven rules, patterns, confirmed beliefs, measured numbers) against the rulebook draft and writes each change in
full: add a rule, change one (text, numbers, check) or retire one, tied to the kinds of reel the lesson was seen in,
with a recommendation where the stronger evidence wins. A lesson the rulebook already covers, or one no step does,
is noted instead.

Approving a proposal applies it to the rulebook DRAFT (the creator still publishes a version). Every decision is
remembered per lesson with the evidence it had; a rejected lesson comes back only when its evidence has clearly grown,
and an approved one only when the study rewrites it. "Try on a story" writes one part twice, with the published rules
and with the ticked proposals applied, and checks both.

State (decisions are durable, so they live in git): rules/rulebook/proposals.json. Trials: library/.rulebook/trials/.
"""
from __future__ import annotations

import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from reelgen import playbook, retention, rulebook, story_length
from reelgen.llm import LLM
from reelgen.studio import library, stories, tasks

Step = Callable[[str], None]

ELIGIBLE = ("proven", "pattern", "confirmed", "number")
ACTIONS = ("add", "change", "retire", "covered", "no_step")
AUTO = True                    # start a refresh by itself after a research pass (tests switch it off)
GROWN_RATIO, GROWN_MIN = 1.5, 5   # a rejected lesson comes back at >= 1.5x its support and >= 5 more


def state_path() -> Path:
    return rulebook.FOLDER / "proposals.json"


def trials_dir() -> Path:
    return library.LIB / ".rulebook" / "trials"


def _blank() -> dict:
    return {"last_version": None, "made_at": "", "failed_version": None, "proposals": [], "covered": [],
            "no_step": [], "decisions": {}}


def load() -> dict:
    f = state_path()
    if not f.exists():
        return _blank()
    return {**_blank(), **json.loads(f.read_text(encoding="utf-8"))}


def save(st: dict) -> None:
    rulebook._write(state_path(), st)


def study_version() -> int | None:
    """The reel study's playbook version: it goes up by one with every research pass."""
    f = playbook.SOURCE / "playbook.json"
    try:
        return int(json.loads(f.read_text(encoding="utf-8")).get("version"))
    except (OSError, ValueError, TypeError):
        return None


# ------------------------------------------------------------------------------------------ lessons

def support(evidence: str) -> int:
    """How many reels or checks back a lesson, read from its evidence ("34 of 36 reels", "19 wins against 15
    losses on 10 creators", "held in 86% of 7 checks", "median 3.55 on 38 reels")."""
    e = evidence or ""
    m = re.search(r"(\d+)\s+wins? against\s+(\d+)\s+loss", e)
    if m:
        return int(m.group(1)) + int(m.group(2))
    nums = [int(x) for x in re.findall(r"\b(\d+)\s+(?:reels|checks|creators)\b", e)]
    m = re.search(r"\b(\d+)\s+of\s+(\d+)\b", e)
    if m:
        nums.append(int(m.group(1)))
    return max(nums, default=0)


def lessons(export: dict) -> list[dict]:
    out = []
    for i in export.get("items") or []:
        if i.get("kind") not in ELIGIBLE:
            continue
        out.append({"id": i["id"], "kind": i["kind"], "aspect": i.get("aspect") or "",
                    "applies_to": i.get("applies_to") or "all", "text": i.get("text") or "",
                    "target": i.get("target") or "", "evidence": i.get("evidence") or "",
                    "support": support(i.get("evidence") or ""),
                    "rows": {k: i[k] for k in ("all", "by_format", "by_language") if i.get(k)},
                    "unit": i.get("unit", "")})
    return out


def _grown(old: int, new: int) -> bool:
    return new >= old * GROWN_RATIO and new - old >= GROWN_MIN


def pending(st: dict, all_lessons: list[dict]) -> list[dict]:
    """Lessons that need judging: new ones, ones the study rewrote, and rejected ones whose evidence has grown."""
    open_text = {p["lesson"]["id"]: p["lesson"]["text"] for p in st["proposals"] if p["status"] == "open"}
    noted = {n["lesson"]["id"]: n["lesson"]["text"] for n in st["covered"] + st["no_step"]}
    out = []
    for le in all_lessons:
        if open_text.get(le["id"]) == le["text"] or noted.get(le["id"]) == le["text"]:
            continue
        d = st["decisions"].get(le["id"])
        if d and d.get("text") == le["text"]:
            if d["decision"] == "approved" or not _grown(int(d.get("support") or 0), le["support"]):
                continue
        out.append(le)
    return out


# ------------------------------------------------------------------------------------------ the call

def _neutral(text: str) -> str:
    """Text quoted inside this prompt: its own {{placeholders}} would otherwise look unfilled."""
    return re.sub(r"\{\{\s*([A-Za-z_][A-Za-z0-9_:.\-]*)\s*\}\}", r"[\1]", text)


def _kinds_text(r: dict) -> str:
    k = {d: v for d, v in (r.get("kinds") or {}).items() if v}
    return "every reel" if not k else "; ".join(f"{d}: {', '.join(v)}" for d, v in k.items())


def rules_text(book: dict) -> str:
    rows = []
    for r in rulebook.active(book):
        head = (f"### {r['id']} · {r['source']} · {_kinds_text(r)} · {', '.join(rulebook.steps_of(r, book))}\n"
                f"{r['title']}")
        body = [f"[{p['section']}] {p['text']}" for p in r.get("placements") or []]
        body += [f"(number {s['key']} = {s['value']} {s.get('unit', '')})".replace(" )", ")")
                 for s in r.get("settings") or []]
        c = r.get("check") or {}
        if c.get("engine") == "retention":
            body.append(f"(check {c['id']}: {c['kind']} {json.dumps(c.get('params') or {})}; {r.get('evidence', '')})")
        elif c.get("engine") == "measure":
            body.append(f"(check {c['id']}: {c['measure']} {c['pass']} {json.dumps(c.get('row') or {})})")
        if r.get("evidence") and c.get("engine") != "retention":
            body.append(f"Evidence: {r['evidence']}")
        rows.append(head + "\n" + "\n".join(body))
    return _neutral("\n\n".join(rows))


def _lessons_text(ls: list[dict]) -> str:
    rows = []
    for le in ls:
        rows.append(f"### {le['id']} · {le['kind']} · seen in {le['applies_to']} reels · {le['evidence']}\n{le['text']}"
                    + (f" Target: {le['target']}." if le["target"] else "")
                    + (f"\nMeasured: {json.dumps(le['rows'])} (unit {le['unit'] or 'none'})" if le["rows"] else ""))
    return _neutral("\n\n".join(rows))


def _schema(ids: list[str]) -> dict:
    def obj(props: dict) -> dict:
        return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    s = {"type": "string"}
    strs = {"type": "array", "items": s}
    item = obj({"lesson": {"type": "string", "enum": ids}, "action": {"type": "string", "enum": list(ACTIONS)},
                "target": s, "title": s, "section": s, "text": s,
                "kinds": obj({"format": strs, "production": strs, "language": strs}),
                "settings": {"type": "array", "items": obj({"key": s, "value": s})},
                "check": obj({"measure": s, "pass": s, "low": {"type": "number"}, "high": {"type": "number"},
                              "median": {"type": "number"}, "n": {"type": "number"}}),
                "recommendation": {"type": "string", "enum": ["approve", "reject"]}, "why": s})
    return obj({"items": {"type": "array", "items": item}})


def _value(raw: str) -> Any:
    t = str(raw).strip()
    if t.lower() in ("true", "false"):
        return t.lower() == "true"
    try:
        f = float(t)
        return int(f) if f.is_integer() and "." not in t else f
    except ValueError:
        return t


def _validator(book: dict, ids: list[str]) -> Callable[[Any], None]:
    rules = {r["id"]: r for r in book.get("rules") or []}
    keys = {s["key"] for r in book.get("rules") or [] for s in r.get("settings") or []}

    def validate(data: Any) -> None:
        got = [it["lesson"] for it in data["items"]]
        missing, twice = [i for i in ids if i not in got], {i for i in got if got.count(i) > 1}
        problems = []
        extra = sorted({i for i in got if i not in ids})
        if missing or twice or extra:
            problems.append(f"one item per lesson: missing {missing}, twice {sorted(twice)}, not asked {extra}")
        for it in data["items"]:
            a, lid = it["action"], it["lesson"]
            if a in ("change", "retire", "covered") and it["target"] not in rules:
                problems.append(f"{lid}: target {it['target']!r} is not a rule id")
            if a in ("add", "change"):
                if it["section"] not in book.get("sections", {}):
                    problems.append(f"{lid}: section {it['section']!r} is not a section id")
                if not it["text"].strip() and not it["settings"] and not it["check"]["measure"]:
                    problems.append(f"{lid}: {a} needs text, numbers or a check")
            if a == "add" and not it["title"].strip():
                problems.append(f"{lid}: a new rule needs a title")
            for s in it["settings"]:
                if s["key"] not in keys:
                    problems.append(f"{lid}: {s['key']!r} is not a number the code reads")
            for d, vals in it["kinds"].items():
                bad = [v for v in vals if v not in rulebook.vocab()[d]]
                if bad:
                    problems.append(f"{lid}: unknown {d} {bad}")
            m = it["check"]["measure"]
            if m and (m not in rulebook.MEASURES or it["check"]["pass"] not in rulebook.PASSES):
                problems.append(f"{lid}: unknown measure or pass ({m}, {it['check']['pass']})")
            if not it["why"].strip():
                problems.append(f"{lid}: say why")
        if problems:
            raise ValueError("; ".join(problems[:15]))
    return validate


# ------------------------------------------------------------------------------------------ proposals

def _setting_meta(book: dict, key: str) -> dict:
    for r in book.get("rules") or []:
        for s in r.get("settings") or []:
            if s["key"] == key:
                return s
    raise KeyError(key)


def _check(it: dict, lesson: dict) -> dict | None:
    c = it["check"]
    if not c["measure"]:
        return None
    row = {"n": int(c["n"])} if c["pass"] == "is_true" else \
        {"low": c["low"], "high": c["high"], "median": c["median"], "n": int(c["n"])}
    return {"engine": "measure", "step": rulebook.MEASURES[c["measure"]], "id": lesson["id"],
            "measure": c["measure"], "unit": lesson.get("unit", ""), "pass": c["pass"], "row": row}


def _make(it: dict, lesson: dict, book: dict, st: dict) -> dict:
    rules = {r["id"]: r for r in book.get("rules") or []}
    target = rules.get(it["target"]) if it["target"] else None
    settings = []
    for s in it["settings"]:
        meta = _setting_meta(book, s["key"])
        before = next((x["value"] for x in (target or {}).get("settings") or [] if x["key"] == s["key"]), None)
        settings.append({"key": s["key"], "value": _value(s["value"]), "before": before, "label": meta.get("label", ""),
                         "unit": meta.get("unit", ""), "step": meta["step"]})
    kinds = {d: v for d, v in it["kinds"].items() if v}
    prev = st["decisions"].get(lesson["id"])
    came_back = ""
    if prev and prev["decision"] == "rejected":
        came_back = (f"You rejected this on {prev.get('at', '')[:10]} when {prev.get('support', 0)} reels or checks "
                     f"backed it; now {lesson['support']}.")
    p = {"id": f"{lesson['id'].lower()}-{rulebook._now()[:19].replace(':', '').replace('-', '')}",
         "lesson": {k: lesson[k] for k in ("id", "kind", "aspect", "applies_to", "text", "target", "evidence",
                                           "support")},
         "action": it["action"], "target": it["target"] or None, "target_title": (target or {}).get("title", ""),
         "before": [{"section": x["section"], "text": x["text"]} for x in (target or {}).get("placements") or []],
         "title": it["title"].strip(), "section": it["section"] or None, "text": it["text"].strip("\n"),
         "kinds": kinds, "settings": settings, "check": _check(it, lesson),
         "recommendation": it["recommendation"], "why": it["why"].strip(),
         "overturns_your_decision": bool(target and target.get("source") == "creator"
                                         and it["action"] in ("change", "retire")),
         "status": "open", "made_at": rulebook._now(), "came_back": came_back}
    p["steps"] = _steps(p, book)
    return p


def _steps(p: dict, book: dict) -> list[str]:
    secs = book.get("sections") or {}
    steps = [secs[p["section"]]["step"]] if p.get("section") in secs else []
    steps += [s["step"] for s in p.get("settings") or []]
    if p.get("check"):
        steps.append(p["check"]["step"])
    if p.get("target"):
        try:
            steps += rulebook.steps_of(rulebook.rule(book, p["target"]), book)
        except KeyError:
            pass
    return [s for s in rulebook.STEPS if s in steps]


def run_refresh(task: dict, cfg: dict, step: Step) -> dict:
    """Judge the study's pending lessons against the rulebook draft; record proposals and notes. A failure is
    remembered so the automatic start waits for the next research pass (the button still retries)."""
    try:
        return _refresh(cfg, step)
    except Exception:
        st = load()
        st["failed_version"] = study_version()
        save(st)
        raise


def _refresh(cfg: dict, step: Step) -> dict:
    step("Reading the reel study's lessons")
    export = playbook.fetch()
    st = load()
    todo = pending(st, lessons(export))
    version = study_version()
    if todo:
        book = rulebook.draft()
        ids = [le["id"] for le in todo]
        step(f"Judging {len(ids)} lessons against the rulebook")
        keys = sorted({s["key"] for r in book.get("rules") or [] for s in r.get("settings") or []})
        secs = "\n".join(f"- {k} · {s['step']} · {s['prompt']} · {s.get('title', '')}"
                         for k, s in (book.get("sections") or {}).items())
        data = LLM(cfg, library.LIB / ".rulebook" / "llm").ask(
            "studio_rule_proposals",
            {"sections": secs, "rules": rules_text(book), "setting_keys": ", ".join(keys),
             "measures": ", ".join(f"{m} → {s}" for m, s in rulebook.MEASURES.items()),
             "reels": str(export.get("reels", "?")), "formats": json.dumps(export.get("formats") or {}),
             "languages": json.dumps(export.get("languages") or {}), "lessons": _lessons_text(todo)},
            schema=_schema(ids), model=cfg.get("model_rules", cfg.get("model_compose", cfg["model_default"])),
            effort=cfg.get("rules_effort", "medium"), max_tokens=48000, validate=_validator(book, ids), retries=2)
        by_id = {le["id"]: le for le in todo}
        st = load()          # the creator may have decided something while Claude read
        for it in data["items"]:
            le = by_id[it["lesson"]]
            st["proposals"] = [p for p in st["proposals"] if not (p["status"] == "open" and p["lesson"]["id"] == le["id"])]
            st["covered"] = [n for n in st["covered"] if n["lesson"]["id"] != le["id"]]
            st["no_step"] = [n for n in st["no_step"] if n["lesson"]["id"] != le["id"]]
            if it["action"] in ("covered", "no_step"):
                rule = rulebook.rule(book, it["target"]) if it["action"] == "covered" else None
                st[it["action"]].append({"lesson": _make(it, le, book, st)["lesson"],
                                         "rule": it["target"] or None, "rule_title": (rule or {}).get("title", ""),
                                         "note": it["why"].strip()})
            else:
                st["proposals"].append(_make(it, le, book, st))
    st["last_version"], st["made_at"], st["failed_version"] = version, rulebook._now(), None
    save(st)
    return {"kind": "rules", "id": "proposals", "judged": len(todo)}


def running() -> tasks.Task | None:
    return next((t for t in tasks.list_tasks(limit=40)
                 if t.action == "rules_proposals" and t.status in ("queued", "running")), None)


def start_refresh() -> tasks.Task:
    t = running()
    return t or tasks.create("rules_proposals", "Checking the reel study for new rule proposals", {})


def maybe_refresh() -> None:
    """After a research pass (the study's version went up), start a refresh by itself."""
    if not AUTO:
        return
    v = study_version()
    if v is None or rulebook.version() is None:
        return
    st = load()
    if v != st["last_version"] and v != st.get("failed_version") and running() is None:
        start_refresh()


# ------------------------------------------------------------------------------------------ deciding

def apply(book: dict, p: dict, edits: dict | None = None) -> dict:
    """The rulebook with one proposal applied (the creator's edits to title, text and kinds first)."""
    book = copy.deepcopy(book)
    e = {k: v for k, v in (edits or {}).items() if v is not None}
    title, text = e.get("title", p["title"]), e.get("text", p["text"])
    kinds = {d: v for d, v in (e.get("kinds", p["kinds"]) or {}).items() if v}
    note = f"Reel study lesson {p['lesson']['id']} ({p['lesson']['evidence']}): {p['why']}"
    settings = [{k: s[k] for k in ("key", "value", "step", "label", "unit")} for s in p.get("settings") or []]
    if p["action"] == "add":
        ids = {r["id"] for r in book["rules"]}
        rid, n = f"study.{p['lesson']['id'].lower()}", 2
        while rid in ids:
            rid, n = f"study.{p['lesson']['id'].lower()}-{n}", n + 1
        order = max((pl.get("order", 0) for r in book["rules"] for pl in r.get("placements") or []
                     if pl["section"] == p["section"]), default=0) + 10
        book["rules"].append({"id": rid, "title": title, "source": "reel_study", "evidence": note, "kinds": kinds,
                              "status": "active",
                              "placements": [{"section": p["section"], "order": order, "text": text}] if text else [],
                              "settings": settings, "check": p.get("check"), "history": []})
    else:
        r = rulebook.rule(book, p["target"])
        if p["action"] == "retire":
            r["status"] = "retired"
            r["evidence"] = (r.get("evidence", "") + f" Retired: {note}").strip()
        else:
            if text and p.get("section"):
                place = next((pl for pl in r.get("placements") or [] if pl["section"] == p["section"]), None)
                if place:
                    place["text"] = text
                else:
                    order = max((pl.get("order", 0) for x in book["rules"] for pl in x.get("placements") or []
                                 if pl["section"] == p["section"]), default=0) + 10
                    r.setdefault("placements", []).append({"section": p["section"], "order": order, "text": text})
            for s in settings:
                cur = next((x for x in r.setdefault("settings", []) if x["key"] == s["key"]), None)
                if cur:
                    cur["value"] = s["value"]
                else:
                    r["settings"].append(s)
            if p.get("check"):
                r["check"] = p["check"]
            if title:
                r["title"] = title
            if "kinds" in e or kinds:
                r["kinds"] = kinds
            if r.get("source") != "reel_study":
                r["evidence"] = f"Was {r.get('source')}: {r.get('evidence', '')} Changed: {note}".strip()
                r["source"] = "reel_study"
            else:
                r["evidence"] = note
    rulebook.validate(book)
    return book


def _find(st: dict, proposal_id: str) -> dict:
    for p in st["proposals"]:
        if p["id"] == proposal_id:
            return p
    raise KeyError(f"proposal {proposal_id}")


def _decide(st: dict, p: dict, decision: str) -> None:
    p["status"], p["decided_at"] = decision, rulebook._now()
    st["decisions"][p["lesson"]["id"]] = {"decision": decision, "support": p["lesson"]["support"],
                                         "text": p["lesson"]["text"], "at": p["decided_at"], "proposal": p["id"]}


def approve(proposal_id: str, edits: dict | None = None) -> None:
    st = load()
    p = _find(st, proposal_id)
    if p["status"] != "open":
        raise ValueError("This proposal is already decided")
    rulebook.save_draft(apply(rulebook.draft(), p, edits))
    if edits:
        p["edited"] = {k: v for k, v in edits.items() if v is not None}
    _decide(st, p, "approved")
    save(st)


def reject(proposal_id: str) -> None:
    st = load()
    p = _find(st, proposal_id)
    if p["status"] != "open":
        raise ValueError("This proposal is already decided")
    _decide(st, p, "rejected")
    save(st)


def reopen(proposal_id: str) -> None:
    st = load()
    p = _find(st, proposal_id)
    if p["status"] != "rejected":
        raise ValueError("Only a rejected proposal can come back")
    p["status"] = "open"
    p.pop("decided_at", None)
    st["decisions"].pop(p["lesson"]["id"], None)
    save(st)


# ------------------------------------------------------------------------------------------ trying on a story

def start_trial(story_id: str, proposal_ids: list[str]) -> tasks.Task:
    st = load()
    for pid in proposal_ids:
        _find(st, pid)
    if not proposal_ids:
        raise ValueError("Tick at least one proposal to try")
    raw = stories.load_raw(story_id)
    if not (stories.story_dir(story_id) / "bible.json").exists():
        raise ValueError("The story needs its bible first")
    if (raw.get("source") or {}).get("kind", "transcript") != "transcript" or not (raw.get("source") or {}).get("transcript"):
        raise ValueError("Trials need a story made from a transcript")
    return tasks.create("rules_trial", f"Trying {len(proposal_ids)} proposal(s) on {raw.get('title') or story_id}",
                        {"story": story_id, "proposals": proposal_ids})


def _side(part: dict, cfg: dict, book: dict, kind: dict) -> dict:
    from reelgen import rule_checks
    lines, dur = retention.estimate_timing(part, cfg)
    checks = retention.check_part(rulebook.retention(book, kind), lines, dur)
    checks += rule_checks.script_checks(lines, dur, kind, book=book)
    out = [{"scene": sc.get("id", ""), "speaker": ln.get("speaker", ""), "text": ln.get("hinglish", ""),
            "beat": ln.get("beat", "")} for sc in part.get("scenes") or [] for ln in sc.get("lines") or []]
    return {"lines": out, "duration": round(dur, 2), "checks": checks}


def run_trial(task: dict, cfg: dict, step: Step) -> dict:
    from reelgen.scriptgen import draft_script
    prm = task["params"]
    story_id = prm["story"]
    raw = stories.load_raw(story_id)
    kind = stories.reel_kind(raw)
    st = load()
    now = rulebook.current()
    tried = now
    for pid in prm["proposals"]:
        tried = apply(tried, _find(st, pid))
    tried = {**tried, "version": now["version"]}
    transcript = stories.abs_path(raw["source"]["transcript"])
    bible = stories.story_dir(story_id) / "bible.json"
    out = trials_dir()
    step("Writing the part with the current rules and with the proposals")

    def one(book: dict, name: str) -> dict:
        c = story_length.scale(rulebook.for_kind(cfg, kind, book), stories.story_length(raw) or story_length.DEFAULT_S)
        data = draft_script(transcript, bible, c, 1, out / task["id"] / "llm" / name, language=kind["language"])
        return _side(data["parts"][0], c, book, kind)
    with ThreadPoolExecutor(2) as pool:
        current, with_p = pool.map(lambda a: one(*a), ((now, "current"), (tried, "with_proposals")))
    trial = {"id": task["id"], "story_id": story_id, "story_title": raw.get("title") or story_id, "part": 1,
             "proposals": prm["proposals"], "made_at": rulebook._now(), "rulebook_version": now["version"],
             "current": current, "with_proposals": with_p}
    rulebook._write(out / f"{task['id']}.json", trial)
    return {"kind": "rules", "id": task["id"]}


def _trial_summary(t: tasks.Task) -> dict:
    f = trials_dir() / f"{t.id}.json"
    done = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    prm = getattr(t, "params", None) or tasks.read_raw(t.id).get("params") or {}
    status = "done" if done else ("failed" if t.status == "failed" else "running")
    raw_title = done.get("story_title")
    if not raw_title:
        try:
            raw_title = stories.load_raw(prm.get("story", "")).get("title") or prm.get("story", "")
        except (KeyError, OSError):
            raw_title = prm.get("story", "")
    return {"id": t.id, "story_id": prm.get("story", ""), "story_title": raw_title, "part": 1,
            "proposals": prm.get("proposals") or [], "status": status, "made_at": t.created_at, "error": t.error}


def trials() -> list[dict]:
    return [_trial_summary(t) for t in tasks.list_tasks(limit=200) if t.action == "rules_trial"][:20]


def trial(trial_id: str) -> dict:
    t = tasks.get(trial_id)
    if t.action != "rules_trial":
        raise KeyError(trial_id)
    s = _trial_summary(t)
    f = trials_dir() / f"{trial_id}.json"
    done = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return {**s, "current": done.get("current"), "with_proposals": done.get("with_proposals")}


# ------------------------------------------------------------------------------------------ the view

def view() -> dict:
    st = load()
    t = running()
    decided = sorted((p for p in st["proposals"] if p["status"] != "open"),
                     key=lambda p: p.get("decided_at", ""), reverse=True)[:30]
    return {"running": {"id": t.id, "step": t.step} if t else None, "study_version": study_version(),
            "last_version": st["last_version"], "made_at": st["made_at"],
            "open": [p for p in st["proposals"] if p["status"] == "open"], "decided": decided,
            "covered": st["covered"], "no_step": st["no_step"], "trials": trials()}


def open_count() -> int:
    return sum(1 for p in load()["proposals"] if p["status"] == "open")
