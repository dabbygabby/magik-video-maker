"""Writers' room stage 7: the viewer judge and the next-to-the-winner judge, and what they tell the writer."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from statistics import mean

from reelgen import asks as reel_asks
from reelgen.room import common

VIEWER_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["lines", "swiped_at", "confusing", "not_spoken", "send", "remember", "score", "biggest_fix"],
    "properties": {
        "lines": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["tag", "note"],
            "properties": {"tag": {"type": "string", "enum": ["watching", "losing", "swiped"]},
                           "note": {"type": "string"}}}},
        "swiped_at": {"type": ["integer", "null"]},
        "confusing": {"type": "array", "items": {"type": "string"}},
        "not_spoken": {"type": "array", "items": {"type": "string"}},
        "send": {"type": "object", "additionalProperties": False, "required": ["yes", "to", "why"],
                 "properties": {"yes": {"type": "boolean"}, "to": {"type": "string"}, "why": {"type": "string"}}},
        "remember": {"type": "string"},
        "score": {"type": "integer"},
        "biggest_fix": {"type": "string"},
    },
}

_S = ["hook", "clarity", "laughs", "pace", "point", "ending"]
WINNER_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "hold_up", "beats", "drag", "missing", "scores", "fixes"],
    "properties": {
        "verdict": {"type": "string"},
        "hold_up": {"type": "string", "enum": ["yes", "almost", "no"]},
        "beats": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["winner", "draft", "compare"],
            "properties": {"winner": {"type": "string"}, "draft": {"type": "string"},
                           "compare": {"type": "string", "enum": ["weaker", "equal", "stronger"]}}}},
        "drag": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["line", "why"],
            "properties": {"line": {"type": "integer"}, "why": {"type": "string"}}}},
        "missing": {"type": "array", "items": {"type": "string"}},
        "scores": {"type": "object", "additionalProperties": False, "required": _S,
                   "properties": {k: {"type": "integer"} for k in _S}},
        "fixes": {"type": "array", "items": {"type": "string"}},
    },
}


TEMPLATE_WINNER_SCHEMA = {
    **WINNER_SCHEMA, "required": WINNER_SCHEMA["required"] + ["copied"],
    "properties": {**WINNER_SCHEMA["properties"], "copied": {"type": "array", "items": {"type": "string"}}}}


GUESS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["guess", "sure"],
                "properties": {"guess": {"type": "string"},
                               "sure": {"type": "string", "enum": ["sure", "maybe", "no idea"]}}}
MATCH_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["same", "why"],
                "properties": {"same": {"type": "boolean"}, "why": {"type": "string"}}}


def _rule_in_force(cfg: dict, rid: str) -> bool:
    from reelgen.scriptgen import strengths_of
    return rid in strengths_of(cfg)


def guess_ending(story: str, cfg: dict, inp: dict, words: dict) -> dict | None:
    """A teacher's check (craft.ending-not-obvious): a fresh viewer reads the first half and guesses the ending, then a
    second read says whether the real ending is that guess. None when the script is too short to split."""
    lines = words.get("lines") or []
    end = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].get("beat") == "punchline"), len(lines) - 1)
    if end < 3:
        return None
    upto = max(2, (end + 1) // 2)
    m, _ = common.model_for(cfg, "judge")
    llm = common.llm(cfg, story)
    g = llm.ask("room_guess", {"audience": common.audience(cfg, inp), "setting": common.setting_text(words),
                               "lines": common.lines_text({**words, "lines": lines[:upto]})},
                schema=GUESS_SCHEMA, model=m, effort="low", max_tokens=3000)
    r = llm.ask("room_guess_match", {"guess": g["guess"],
                                     "ending": common.lines_text({**words, "lines": lines[max(0, end - 1):end + 1]})},
                schema=MATCH_SCHEMA, model=m, effort="low", max_tokens=2000)
    return {"upto": upto, "guess": g["guess"], "sure": g["sure"], "same": bool(r["same"]), "why": r["why"]}


def _viewer_validator(words: dict):
    n = len(words.get("lines") or [])

    def v(d: dict) -> None:
        errs = []
        if len(d.get("lines") or []) != n:
            errs.append(f"give exactly one entry per script line ({n}), got {len(d.get('lines') or [])}")
        if not isinstance(d.get("score"), int) or not 1 <= d["score"] <= 10:
            errs.append("score must be 1 to 10")
        s = d.get("swiped_at")
        if s is not None and (not isinstance(s, int) or not 1 <= s <= n):
            errs.append(f"swiped_at must be null or a line from 1 to {n}")
        if errs:
            raise ValueError("\n".join(errs))
    return v


def _winner_validator(d: dict) -> None:
    bad = [k for k, v in (d.get("scores") or {}).items() if not isinstance(v, int) or not 1 <= v <= 5]
    if bad:
        raise ValueError(f"scores {bad} must be 1 to 5")


def viewer(story: str, cfg: dict, inp: dict, words: dict) -> dict:
    model, effort = common.model_for(cfg, "judge")
    return common.llm(cfg, story).ask(
        "room_viewer", {"audience": common.audience(cfg, inp), "setting": common.setting_text(words),
                        "card": words["openings"][0].get("card") or "(no card)", "lines": common.lines_text(words)},
        schema=VIEWER_SCHEMA, model=model, effort=effort, max_tokens=6000, validate=_viewer_validator(words))


def vs_winner(story: str, cfg: dict, inp: dict, words: dict, model: dict | None) -> dict:
    m, effort = common.model_for(cfg, "judge")
    if common.template_mode(inp):
        from reelgen import templates
        t = model if isinstance(model, dict) and "ask" in model else templates.load(model["id"] if isinstance(model, dict) else model)
        return common.llm(cfg, story).ask(
            "room_t_vs_template", {"audience": common.audience(cfg, inp), "setting": common.setting_text(words),
                                   "lines": common.lines_text(words), "template": templates.skeleton_text(t, words=True)},
            schema=TEMPLATE_WINNER_SCHEMA, model=m, effort=effort, max_tokens=8000, validate=_winner_validator)
    return common.llm(cfg, story).ask(
        "room_vs_winner", {"audience": common.audience(cfg, inp), "setting": common.setting_text(words),
                           "lines": common.lines_text(words), "winner": common.model_text(model)},
        schema=WINNER_SCHEMA, model=m, effort=effort, max_tokens=8000, validate=_winner_validator)


def _model_id(model) -> str | None:
    return model.get("id") if isinstance(model, dict) else model


def _analyst_grades(story: str, cfg: dict, inp: dict, words: dict, model, analyses: dict) -> dict:
    from reelgen import analysts, learnings  # noqa: F401
    from reelgen.room import analyst_room, writer
    t = model if isinstance(model, dict) and "ask" in model else None
    if t is None:
        from reelgen import templates
        t = templates.load(_model_id(model))
    d = analyst_room.draft_text(words, t)
    kinds = ("hook", "script", "cta")
    return analysts.grade_all(
        {k: d for k in kinds}, analyses, {k: analyst_room.learnings_for_grader(inp, t, k, cfg) for k in kinds},
        analyst_room.story_text(story, t.get("id")) + reel_asks.judge_note(reel_asks.of_input(inp)),
        writer.template_length_text(cfg, inp.get("length_s"), t), cfg,
        analyst_room.log_dir(story))


def judge_round(story: str, cfg: dict, inp: dict, words: dict, model: dict | None, round_no: int) -> dict:
    reads = int(cfg.get("room_viewer_reads", 2))
    guessing = _rule_in_force(cfg, "craft.ending-not-obvious")
    chain = _rule_in_force(cfg, "craft.story-question-chain")
    analyses: dict = {}
    if common.template_mode(inp):
        from reelgen.room import analyst_room
        analyses = analyst_room.analyses_of(_model_id(model), cfg)
    if analyses:
        from reelgen import analysts
        with ThreadPoolExecutor(max_workers=reads + 2) as ex:
            vf = [ex.submit(viewer, story, cfg, inp, words) for _ in range(reads)]
            af = ex.submit(_analyst_grades, story, cfg, inp, words, model, analyses)
            gf = ex.submit(guess_ending, story, cfg, inp, words) if guessing else None
            views = [f.result() for f in vf]
            grades = af.result()
            guess = gf.result() if gf else None
        m = round(mean(v["score"] for v in views), 2) if views else 0.0
        swiped = any(v.get("swiped_at") is not None for v in views)
        out = {"round": round_no, "viewer": views, "analysts": grades, "winner": {}, "mean": m,
               "analyst_mean": analysts.mean_score(grades), "swiped": swiped,
               "passed": m >= cfg.get("room_pass_score", 7) and not swiped and analysts.passed(grades, cfg)
               and not any((g or {}).get("copied") for g in grades.values())}
        _craft_reads(out, guess, chain)
        common.write(story, f"judged_r{round_no}.json", out)
        return out
    with ThreadPoolExecutor(max_workers=reads + 2) as ex:
        vf = [ex.submit(viewer, story, cfg, inp, words) for _ in range(reads)]
        wf = ex.submit(vs_winner, story, cfg, inp, words, model)
        gf = ex.submit(guess_ending, story, cfg, inp, words) if guessing else None
        views = [f.result() for f in vf]
        winner = wf.result()
        guess = gf.result() if gf else None
    m = round(mean(v["score"] for v in views), 2) if views else 0.0
    swiped = any(v.get("swiped_at") is not None for v in views)
    out = {"round": round_no, "viewer": views, "winner": winner, "mean": m, "swiped": swiped,
           "passed": m >= cfg.get("room_pass_score", 7) and not swiped and not winner.get("copied")}
    _craft_reads(out, guess, chain)
    common.write(story, f"judged_r{round_no}.json", out)
    return out


def _craft_reads(out: dict, guess: dict | None, chain: bool) -> None:
    """A teacher's reads, recorded next to the judges' (they never decide `passed`: ADR 0052): the guess at the
    ending, and whether the viewers' "losing" lines go into the notes (the question chain)."""
    if guess:
        out["guess"] = guess
    if chain:
        out["chain"] = True


def notes(judged: dict) -> str:
    out = ["Two judges read your script. Their notes:", ""]
    views = judged.get("viewer") or []
    out.append("Viewer scores: " + ", ".join(f"{v['score']}/10" for v in views) + f" (mean {judged.get('mean')}).")
    for i, v in enumerate(views, 1):
        s = v.get("swiped_at")
        if s is not None:
            note = (v.get("lines") or [{}])[s - 1].get("note", "") if 0 < s <= len(v.get("lines") or []) else ""
            out.append(f"Viewer {i} swiped away at line {s}: {note}")
    conf = [c for v in views for c in v.get("confusing") or []]
    if conf:
        out.append("What confused them:\n" + "\n".join(f"- {c}" for c in conf))
    ns = [c for v in views for c in v.get("not_spoken") or []]
    if ns:
        out.append("Lines that do not sound spoken:\n" + "\n".join(f"- {c}" for c in ns))
    for i, v in enumerate(views, 1):
        if v.get("biggest_fix"):
            out.append(f"Viewer {i}'s biggest fix: {v['biggest_fix']}")
    if judged.get("chain"):
        losing = [f"- line {n}: {ln.get('note', '')}" for v in views for n, ln in enumerate(v.get("lines") or [], 1)
                  if ln.get("tag") == "losing"]
        if losing:
            out.append("Lines where a viewer started losing interest:\n" + "\n".join(losing))
    g = judged.get("guess")
    if g and g.get("same"):
        out.append(f"A fresh viewer read only lines 1-{g['upto']} and guessed the ending: \"{g['guess']}\". That is "
                   "how it ends. Make the payoff something they would not predict that still follows from what came "
                   "before.")
    w = judged.get("winner") or {}
    grades = judged.get("analysts") or {}
    if grades:
        from reelgen import analysts
        out.append("The analysts, who took the winning reel apart, graded it:\n\n" + analysts.notes_text(grades))
        copied = [c for g in grades.values() for c in (g or {}).get("copied") or []]
        if copied:
            out.append("Copied from the winning reel (rewrite as your own):\n" + "\n".join(f"- {c}" for c in copied))
    if w:
        out.append(f"Next to the winning reel, it holds up: {w.get('hold_up')}. {w.get('verdict', '')}".strip())
    if w.get("missing"):
        out.append("It is missing:\n" + "\n".join(f"- {m}" for m in w["missing"]))
    if w.get("copied"):
        out.append("Copied from the template (must be rewritten as your own):\n" + "\n".join(f"- {c}" for c in w["copied"]))
    if w.get("drag"):
        out.append("Lines that drag:\n" + "\n".join(f"- line {d['line']}: {d['why']}" for d in w["drag"]))
    if w.get("fixes"):
        out.append("Fixes from the winner judge:\n" + "\n".join(f"{i}. {f}" for i, f in enumerate(w["fixes"], 1)))
    out.append("")
    out.append("Fix these. Keep the story, the cast and everything that works. "
               "Return the whole script in the same JSON shape.")
    return "\n".join(out)


def best(rounds: list[tuple[dict, dict]]) -> int:
    rank = {"yes": 2, "almost": 1, "no": 0}

    def key(j: dict) -> tuple:
        if j.get("analysts"):
            return (not j.get("swiped"), round((j.get("mean", 0) + (j.get("analyst_mean") or 0)) / 2, 2))
        return (not j.get("swiped"), j.get("mean", 0), rank.get((j.get("winner") or {}).get("hold_up"), 0))
    keys = [key(j) for _, j in rounds]
    return max(range(len(keys)), key=lambda i: (keys[i], -i))
