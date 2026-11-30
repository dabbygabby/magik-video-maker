"""The writers' room end to end (decision 0024, docs/writers-room.md) for the command line and the test set; the studio
runs the same stages as steps.

    plan_story:   research -> the model reel -> three takes            (then the creator picks a take)
    write_script: cast -> words -> punch-up -> judges (-> rewrite) ... -> the best round -> direction
"""
from __future__ import annotations

import time
from typing import Any, Callable

from reelgen import language as lang, rulebook
from reelgen.room import common

Step = Callable[[str], None]

CAST_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["characters"], "properties": {
    "characters": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "name", "role", "look"],
        "properties": {k: {"type": "string"} for k in ("id", "name", "role", "look")}}}}}


def room_input(story: str, source: str, source_kind: str, kind: dict, telling: str = "", audience: str | None = None,
               length_s: int | None = None, exclude_reels: list[str] | tuple = (), cast: str = "", mechanic: str = "none",
               templates: list[str] | tuple = (), template: str | None = None, wave: dict | None = None,
               channel: str | None = None, asks: list[dict] | None = None) -> dict:
    """`cast`: the characters and places the story must use (an earlier story's, decision 0025), or '' when the cast
    is made from the chosen take. `mechanic`: the story's interactive device (none | spot_it | pov_choice |
    comments_decide | guess). `asks`: the asks the creator chose (reelgen/asks.py), None when the rules decide."""
    return {"story": story, "source": source, "source_kind": source_kind, "telling": telling or "",
            "kind": dict(kind), "audience": audience, "length_s": length_s, "exclude_reels": list(exclude_reels),
            "cast": cast or "", "mechanic": mechanic if mechanic in common.MECHANICS else "none",
            "templates": list(templates or ()), "template": template or None,
            "wave": dict(wave) if wave else None, "channel": channel or None,
            "asks": [dict(a) for a in asks] if isinstance(asks, list) else None}


def _validate_cast(data: Any) -> None:
    chars = (data or {}).get("characters") or []
    ids = [c.get("id", "") for c in chars]
    problems = []
    if not 1 <= len(chars) <= 4:
        problems.append(f"name 1-4 characters, not {len(chars)}")
    if len(set(ids)) != len(ids) or any(not i or i == "narrator" or not i.replace("_", "").isalnum() or i != i.lower()
                                         for i in ids):
        problems.append("ids must be unique, lowercase letters, digits and underscores, and never 'narrator'")
    if problems:
        raise ValueError("\n".join(problems))


def cast(story: str, cfg: dict, inp: dict, take: dict) -> dict:
    """The characters the chosen take needs (the command line's stand-in for the studio's bible step): room/cast.json,
    shaped like a bible (`characters`, `settings`, `story`)."""
    model, effort = common.model_for(cfg, "pick")
    data = common.llm(cfg, story).ask(
        "room_cast", {"take": common.take_text(take), "kind": common.kind_text(inp["kind"]),
                      "audience": common.audience(cfg, inp)},
        schema=CAST_SCHEMA, model=model, effort=effort, max_tokens=3000, validate=_validate_cast, retries=2)
    bible = {"story": {"title": take.get("title", "")}, "characters": data["characters"], "settings": []}
    common.write(story, "cast.json", bible)
    return bible


def plan_story(story: str, cfg: dict, inp: dict, step: Step = print) -> dict:
    """Research, the model reel and three takes; the creator then picks a take (`takes.choose`)."""
    from reelgen.room import model_reel, research, takes
    common.write(story, "input.json", inp)
    step("Researching the topic on the web")
    res = research.run(story, cfg, inp)
    step(f"Found {len(res.get('facts') or [])} facts; picking the winning reel to model on")
    model = model_reel.run(story, cfg, inp, res)
    step(f"Templates: {', '.join(model['templates'])}; writing three takes" if model.get("mode") == "template"
         else f"Model reel: {model['reel']}; writing three takes")
    tk = takes.run(story, cfg, inp, res, model)
    step(f"Three takes written; recommended: {tk['takes'][tk['recommended']]['title']}")
    return {"research": res, "model": model, "takes": tk}


def write_script(story: str, cfg: dict, inp: dict, bible: dict | None = None, step: Step = print,
                 note: str | None = None) -> dict:
    """From the chosen take to a directed script: words by one writer, punched up, judged and rewritten at most
    `room_rounds` times, the best round kept, then directed without changing a word. `note`: the creator's redo note,
    applied to the words they last saw."""
    from reelgen.room import direct, judges, writer
    research, model, tk = (common.read(story, n) for n in ("research.json", "model.json", "takes.json"))
    if not (research and model and tk):
        raise ValueError("plan the story first (research, model reel, takes)")
    take = common.chosen_take(tk)
    if common.template_mode(inp):
        from reelgen import templates
        model = templates.load(take["template"])      # the model passed round is the chosen take's template
    if bible is None:
        step("Naming the cast from the chosen take")
        bible = cast(story, cfg, inp, take)
    cast_list = bible.get("characters") or []
    rounds: list[tuple[dict, dict]] = []
    words, judged = None, None
    for r in range(int(cfg.get("room_rounds", 2)) + 1):
        t0 = time.time()
        if r == 0:
            step("Rewriting the words from your note" if note else "Writing the words")
            words = writer.write(story, cfg, inp, take, research, model, cast_list, note=note,
                                 previous=common.read(story, "words.json") if note else None, round_no=0)
        else:
            step(f"Rewriting from the judges' notes (round {r})")
            words = writer.write(story, cfg, inp, take, research, model, cast_list, note=judges.notes(judged),
                                 previous=words, round_no=r)
        step("Writers' room: alternatives for the key moments")
        words, _ = writer.punch_up(story, cfg, inp, words, take, round_no=r)
        step("The judges are reading it")
        judged = judges.judge_round(story, cfg, inp, words, model, r)
        rounds.append((words, judged))
        step(f"Round {r}: viewers {judged['mean']}/10{', a swipe' if judged['swiped'] else ''}, "
             f"{_verdict(judged)} ({time.time() - t0:.0f} s)")
        if judged["passed"]:
            break
    best = judges.best(rounds)
    words, judged = rounds[best]
    common.write(story, "words.json", words)
    summary = {"best": best, "rounds": [_round_summary(j) for _, j in rounds]}
    common.write(story, "room.json", summary)
    step(f"Directing round {best} (words locked)")
    built = direct_locked(story, cfg, inp, words, bible, take, model, summary)
    step("Script ready")
    return {"words": words, "judged": judged, "summary": summary, **built}


def _scores(judged: dict) -> dict:
    return {k: g["score"] for k, g in (judged.get("analysts") or {}).items() if g}


def _verdict(judged: dict) -> str:
    if judged.get("analysts"):
        return ", ".join(f"{k} {s:g}" for k, s in _scores(judged).items())
    return f"next to the winner: {(judged.get('winner') or {}).get('hold_up', '')}"


def _round_summary(j: dict) -> dict:
    row = {"round": j["round"], "mean": j["mean"], "swiped": j["swiped"], "passed": j["passed"],
           "hold_up": (j.get("winner") or {}).get("hold_up", "")}
    if j.get("analysts"):
        row["analysts"] = _scores(j)
    return row


def direct_locked(story: str, cfg: dict, inp: dict, words: dict, bible: dict, take: dict, model: dict,
                  summary: dict) -> dict:
    """Direct finished words (not a word changes) for this cast and save script.json, hooks.json and the rest; also
    used to re-direct a script whose words were written before its cast existed."""
    from reelgen.room import direct
    kept: dict = {}
    built = direct.run(story, cfg, inp, words, bible, take, keep=kept)
    picture_score = None
    if common.template_mode(inp) and take.get("template"):
        built, picture_score = _grade_picture(story, cfg, inp, words, bible, take, model, built, kept)
    script, hooks = built["script"], built["hooks"]
    part = script["parts"][0]
    if not common.template_mode(inp) and not hooks["parts"][0].get("cta"):
        part["cta_silent"] = True                      # the ask is the silent end card (plan_cards)
    tid = take.get("template") if common.template_mode(inp) else None
    script["room"] = {**script.get("room", {}), "model": tid or (model or {}).get("reel"),
                      **({"template": tid} if tid else {}), "take": take.get("title", ""),
                      **({"pull": take["pull"]} if isinstance(take.get("pull"), dict) else {}),
                      "rounds": summary.get("rounds") or [], "best": summary.get("best", 0)}
    if picture_score is not None:
        script["room"]["picture_score"] = picture_score
    script["rulebook_version"] = (cfg.get("rulebook") or {}).get("version") or rulebook.version()
    script["language"] = lang.normalise(inp["kind"].get("language"))
    direct.save(story, built)
    return built


def _grade_picture(story: str, cfg: dict, inp: dict, words: dict, bible: dict, take: dict, model: dict, built: dict,
                   kept: dict):
    """The picture analyst grades the direction against the template's composition; a direction that falls short is
    asked once more with its notes and the better one is kept (both grades in picture_graded.json). Returns
    (built, score) or (built, None) when there is nothing to grade against."""
    from reelgen import analysts
    from reelgen.room import analyst_room, direct
    tid = take["template"]
    analyses = analyst_room.analyses_of(tid, cfg)
    if "composition" not in analyses:
        return built, None
    t = model if isinstance(model, dict) and "ask" in model else None
    if t is None:
        from reelgen import templates
        t = templates.load(tid)
    from reelgen.room import writer
    story_t, length_t = analyst_room.story_text(story, tid), writer.template_length_text(cfg, inp.get("length_s"), t)
    ldir = analyst_room.log_dir(story)

    def grade(b: dict) -> dict:
        return analysts.grade("composition", analyst_room.picture_text(b["script"]), analyses,
                              analyst_room.learnings_for_grader(inp, t, "composition", cfg), story_t, length_t, cfg, ldir)

    g1 = grade(built)
    record = {"first": g1}
    best, best_g = built, g1
    if g1 and not analysts.passed({"composition": g1}, cfg):
        second = direct.run(story, cfg, inp, words, bible, take, note=analysts.notes_text({"composition": g1}),
                            previous=kept.get("answer"))
        g2 = grade(second)
        record["second"] = g2
        if (g2 or {}).get("score", 0) > (g1 or {}).get("score", 0):
            best, best_g = second, g2
        else:
            direct.save(story, built)                  # the first direction was better: put it back
        record["kept"] = "second" if best is second else "first"
    common.write(story, "picture_graded.json", record)
    return best, (best_g or {}).get("score")
