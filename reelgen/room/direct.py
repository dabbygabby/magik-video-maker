"""Writers' room, direction pass (docs/writers-room.md, stage 9): the words are final; the director groups the lines
into scenes and gives every line its voice text, delivery and picture. Output: script.json, hooks.json,
script_before_hooks.json and script.md, shaped so scriptgen.apply_hooks(before, hooks) rebuilds the script."""
from __future__ import annotations

import copy
import json
import re

from reelgen import asks as reel_asks
from reelgen import language as lang
from reelgen import scriptgen
from reelgen.room import common
from reelgen.scriptgen import SEND_REASONS, TRANSITIONS

BEAT_MAP = {"": "", "hook": "hook", "turn": "turn", "rehook": "rehook", "item": "item", "point": "",
            "punchline": "reveal", "ask": "cta",
            "intensify": "turn"}   # the storyboard and the sound treat a teacher's intensifier like a turn (room_beat keeps it)
_DEVANAGARI = re.compile("[ऀ-ॿ]")

_LINE = {"type": "object", "additionalProperties": False, "required": ["i", "devanagari", "delivery", "picture"],
         "properties": {"i": {"type": "integer"}, "devanagari": {"type": "string"}, "delivery": {"type": "string"},
                        "picture": {"type": "string"}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["scenes", "openings", "send_reason", "takeaway", "promise", "pull", "hud", "disguises"],
          "properties": {
              "scenes": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False,
                  "required": ["id", "place", "characters", "transition_in", "ambience", "sfx", "lines"],
                  "properties": {
                      "id": {"type": "string"}, "place": {"type": "string"},
                      "characters": {"type": "array", "items": {"type": "string"}},
                      "transition_in": {"type": "string", "enum": TRANSITIONS},
                      "ambience": {"type": "string"},
                      "sfx": {"type": "array", "items": {
                          "type": "object", "additionalProperties": False, "required": ["line", "sound"],
                          "properties": {"line": {"type": "integer"}, "sound": {"type": "string"}}}},
                      "lines": {"type": "array", "items": _LINE}}}},
              "openings": {"type": "array", "items": _LINE},
              "send_reason": {"type": "string", "enum": SEND_REASONS},
              "takeaway": {"type": "string"}, "promise": {"type": "string"}, "pull": {"type": "string"},
              "hud": {"type": "object", "additionalProperties": False, "required": ["label", "total"],
                      "properties": {"label": {"type": "string"}, "total": {"type": "integer"}}},
              # a character who passes as someone else until a line shows its true self (decision 2026-11-25)
              "disguises": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["character", "looks_like", "until_line"],
                  "properties": {"character": {"type": "string"}, "looks_like": {"type": "string"},
                                 "until_line": {"type": "integer"}}}}}}


def _voice_ok(text: str, language: str) -> bool:
    return bool(str(text or "").strip()) and (language == "english" or bool(_DEVANAGARI.search(text)))


def repair(answer: dict, words: dict) -> dict:
    """Numbers counted from 0 instead of 1 (the lines, the openings, a disguise's line) are put right in place: the
    mistake needs no decision, and asking again made the model write its whole answer a second time (42 s, jhaadu-2)."""
    lines = [ln for sc in answer.get("scenes") or [] if isinstance(sc, dict)
             for ln in sc.get("lines") or [] if isinstance(ln, dict)]
    n = len(words.get("lines") or [])
    if n and [ln.get("i") for ln in lines] == list(range(n)):
        for ln in lines:
            ln["i"] += 1
        for d in answer.get("disguises") or []:
            if isinstance(d, dict) and isinstance(d.get("until_line"), int):
                d["until_line"] += 1
    opens = [o for o in answer.get("openings") or [] if isinstance(o, dict)]
    want = len(words.get("openings") or [])
    if want and [o.get("i") for o in opens] == list(range(want)):
        for o in opens:
            o["i"] += 1
    return answer


def validate(answer: dict, words: dict, cast_ids: set[str], language: str) -> None:
    problems: list[str] = []
    scenes = answer.get("scenes") or []
    n = len(words.get("lines") or [])
    nums = [ln.get("i") for sc in scenes for ln in sc.get("lines") or []]
    if nums != list(range(1, n + 1)):
        problems.append(f"the scenes' line numbers must be exactly 1..{n}, in order, each once (got {nums})")
    ids = [sc.get("id") for sc in scenes]
    if len(set(ids)) != len(ids):
        problems.append("scene ids must be unique")
    for k, sc in enumerate(scenes, 1):
        if not sc.get("lines"):
            problems.append(f"scene {k} has no lines")
        bad = [c for c in sc.get("characters") or [] if c not in cast_ids]
        if bad:
            problems.append(f"scene {k}: characters {bad} are not in the cast {sorted(cast_ids)}")
        sfx = sc.get("sfx") or []
        if len(sfx) > 3:
            problems.append(f"scene {k}: at most 3 sfx")
        for f in sfx:
            if not isinstance(f.get("line"), int) or not 0 <= f["line"] < len(sc.get("lines") or []):
                problems.append(f"scene {k}: sfx line {f.get('line')} is not a line position inside the scene (from 0)")
    opens = answer.get("openings") or []
    want = len(words.get("openings") or [])
    if [o.get("i") for o in opens] != list(range(1, want + 1)):
        problems.append(f"openings must be numbered exactly 1..{want}")
    for ln in [ln for sc in scenes for ln in sc.get("lines") or []] + list(opens):
        if not _voice_ok(ln.get("devanagari"), language):
            problems.append(f"line/opening {ln.get('i')}: the voice text is empty or has no Devanagari")
        if not str(ln.get("delivery") or "").strip() or not str(ln.get("picture") or "").strip():
            problems.append(f"line/opening {ln.get('i')}: delivery and picture are required")
    items = sum(1 for ln in words.get("lines") or [] if ln.get("beat") == "item")
    total = int((answer.get("hud") or {}).get("total") or 0)
    if total != items:
        problems.append(f"hud.total must be {items} (the number of item lines), got {total}")
    for d in answer.get("disguises") or []:
        c, like = d.get("character"), d.get("looks_like")
        if c not in cast_ids or like not in cast_ids or c == like:
            problems.append(f"disguises: {c!r} and {like!r} must be two different characters of the cast {sorted(cast_ids)}")
        if not isinstance(d.get("until_line"), int) or not 2 <= d["until_line"] <= n:
            problems.append(f"disguises: until_line {d.get('until_line')} must be a line number from 2 to {n}")
    if problems:
        raise ValueError("; ".join(problems))


def _script_line(w: dict, a: dict) -> dict:
    return {"speaker": w["speaker"], "hinglish": w["text"], "devanagari": a["devanagari"],
            "delivery": a["delivery"], "picture": a["picture"], "beat": BEAT_MAP.get(w.get("beat", ""), ""),
            "room_beat": w.get("beat", "")}


def _before(script: dict, ask_at: int | None) -> tuple[dict, dict | None]:
    """The script without its first line and its ask line; returns it and the cta_after position."""
    b = copy.deepcopy(script)
    part = b["parts"][0]
    for k in ("hook_text", "cta_text", "cta_kind"):
        part.pop(k, None)
    kept, pos, flat = [], None, 0
    for sc in part["scenes"]:
        lines, sfx_map = [], {}
        for j, ln in enumerate(sc["lines"]):
            if flat == 0 or flat == ask_at:
                flat += 1
                continue
            sfx_map[j] = len(lines)
            lines.append(ln)
            if ask_at is None or flat < ask_at:      # the ask goes back after the line just before it
                pos = (len(kept), len(lines) - 1)
            flat += 1
        sc["sfx"] = [dict(f, line=sfx_map[f["line"]]) for f in sc["sfx"] if f["line"] in sfx_map]
        sc["lines"] = lines
        if lines:
            kept.append(sc)
    part["scenes"] = kept
    return b, None if pos is None else {"scene": pos[0], "line": pos[1]}


def _share(part: dict, words: dict, where: list[tuple[str, int]], inp: dict) -> None:
    """The share moments (rule room.share-moments): the twist card on its line, the Instagram cut's end question, the
    caption and the pinned comment. Only what the writer gave."""
    at = words.get("twist_at")
    if words.get("twist_card") and isinstance(at, int) and 1 <= at <= len(where):
        part["twist"] = {"scene": where[at - 1][0], "line": where[at - 1][1], "text": words["twist_card"]}
    for k in ("end_question", "caption", "pinned_comment"):
        if words.get(k):
            part[k] = words[k]
    mech = str((inp or {}).get("mechanic") or "none")
    part["mechanic"] = mech


def template_text(t: dict | None) -> str:
    """The `{{template}}` slot of room_direct: the template's pictures and on-screen devices ("" for the classic room)."""
    if not t:
        return ""
    def ours(text: str) -> bool:      # its series furniture (part labels, follow cards, its own title) never travels
        return not SERIES_RE.search(text or "") and not (t.get("name") and _title_words(t["name"]) in (text or "").lower())
    beats = "\n".join(f"- {float(b.get('t0', 0)):g}-{float(b.get('t1', 0)):g} s [{b.get('role', '')}] {b.get('on_screen', '')}"
                      for b in t.get("beats") or [] if ours(b.get("on_screen", "")))
    devices = "; ".join(f"{d.get('device', '')}: {d.get('use', '')}" for d in t.get("on_screen") or []
                        if ours(f"{d.get('device', '')} {d.get('use', '')}"))
    return ("\n## The reel whose skeleton this follows\n"
            f"Its first picture: {(t.get('hook') or {}).get('first_picture', '')}\n"
            f"What it puts on screen, beat by beat:\n{beats}\n"
            f"Devices: {devices}\n"
            "Use the same kinds of pictures and on-screen devices where they fit this story; our look and characters "
            "stay ours. This is one complete reel: never its title or series name, no part numbers, no follow or "
            "subscribe cards or pop-ups.\n")


SERIES_RE = re.compile(r"\bpart\s*\d|\bpart\s+(one|two|1/\d|do|ek)\b|\bfollow|\bsubscribe|\bepisode\s*\d|\bseason\s*\d|"
                       r"\bnext part|\bagla part|\bpart dekh", re.IGNORECASE)


def _title_words(name: str) -> str:
    """The template's own title before any ' – Part' / ',' / ':' tail, lowercased (e.g. "laal choodiyan")."""
    return re.split(r"\s+[–-]\s+|,|:|\(", name)[0].strip().lower()


def _template_part(part: dict, words: dict, t: dict) -> str:
    from reelgen.room.writer import effective_ask
    ask = effective_ask(t)
    send, vote = (words.get("send_line") or "").strip(), words.get("vote") or None
    is_vote = ask in ("spoken_vote", "text_vote")
    part["template"] = t["id"]
    part["ask"] = {"kind": ask, "text": send, "vote": vote}
    part["hook_text"] = (words["openings"][0].get("card") or "")
    part["cta_text"] = send if ask == "send_text_after" else ((vote or {}).get("question", "") if is_vote else "")
    part["cta_kind"] = "vote" if is_vote else "send"
    part["cta_silent"] = ask != "spoken_vote"
    part["send_to"] = ""
    if words.get("caption"):
        part["caption"] = words["caption"]
    for k in ("twist", "end_question", "pinned_comment"):
        part.pop(k, None)
    return ask


def build(words: dict, answer: dict, take: dict, inp: dict, language: str,
          template: dict | None = None) -> tuple[dict, dict, dict]:
    wl = words["lines"]
    scenes = []
    for k, sc in enumerate(answer["scenes"], 1):
        scenes.append({"id": f"p1s{k}", "place": sc["place"], "characters": list(sc["characters"]),
                       "transition_in": sc["transition_in"], "ambience": sc["ambience"],
                       "sfx": [dict(f) for f in sc["sfx"]],
                       "lines": [_script_line(wl[ln["i"] - 1], ln) for ln in sc["lines"]]})
    openings = words["openings"]
    part = {"part": 1, "title": words["title"], "seconds": words["seconds"], "seconds_why": words.get("seconds_why", ""),
            "plan": {"promise": answer["promise"], "value": take.get("value", ""), "pull": answer["pull"],
                     "rehooks": [w["text"] for w in wl if w.get("beat") == "rehook"]},
            "hook": wl[0]["text"], "cliffhanger": "", "send_to": words.get("send_to", ""),
            "send_reason": answer["send_reason"], "takeaway": answer["takeaway"], "hud": answer["hud"],
            "hook_text": openings[0].get("card") or "", "cta_text": words.get("end_card", ""), "cta_kind": "send",
            "scenes": scenes}
    where = [(sc["id"], j) for sc in scenes for j in range(len(sc["lines"]))]
    disguises = [{"id": d["character"], "as": d["looks_like"],
                  "until": {"scene": where[d["until_line"] - 1][0], "line": where[d["until_line"] - 1][1]}}
                 for d in answer.get("disguises") or [] if 1 <= d.get("until_line", 0) <= len(where)]
    if disguises:
        part["disguises"] = disguises
    if template:
        _template_part(part, words, template)
        part["mechanic"] = str((inp or {}).get("mechanic") or "none")
    else:
        _share(part, words, where, inp)
    chosen = reel_asks.of_input(inp)
    if chosen is not None:               # the creator's asks (reelgen/asks.py): their cards, and a keyword in the caption
        part["asks"] = reel_asks.card_texts(chosen, "" if template else words.get("end_card", ""), language)
        part["cta_text"] = ""
        if reel_asks.caption_line(chosen):
            part["caption"] = reel_asks.with_caption(part.get("caption", ""), chosen, 300)
            part["pinned_comment"] = reel_asks.caption_line(chosen)[:150]
    script = {"title": words["title"], "logline": take.get("point", ""), "language": language,
              "reel_kind": inp.get("kind"), "room": {"take": take.get("title", "")}, "parts": [part]}

    ask_at = next((i for i, w in enumerate(wl) if w.get("beat") == "ask"), None)
    flat = [ln for sc in scenes for ln in sc["lines"]]
    before, cta_after = _before(script, ask_at)
    cta = None
    if ask_at is not None:
        cta = {k: v for k, v in flat[ask_at].items() if k not in ("beat", "room_beat")}
    else:
        cta_after = None
    ans_open = {o["i"]: o for o in answer["openings"]}
    variants = []
    for n, o in enumerate(openings, 1):
        a = ans_open[n]
        variants.append({"angle": o["angle"], "replace_first": 0, "opening": [
            {"speaker": wl[0]["speaker"], "hinglish": o["line"], "devanagari": a["devanagari"],
             "delivery": a["delivery"], "picture": a["picture"]}], "hook_text": o.get("card") or "", "why": ""})
    hooks = {"parts": [{"part": 1, "variants": variants, "main": 0, "claude_main": 0, "replace_first": 0,
                        "opening": variants[0]["opening"], "hook_text": variants[0]["hook_text"], "why": "",
                        "cta": cta, "cta_after": cta_after, "cta_kind": part["cta_kind"] if template else "send",
                        "cta_text": part["cta_text"] if template or chosen is not None else words.get("end_card", "")}]}
    return script, hooks, before


def save(story: str, built: tuple[dict, dict, dict] | dict) -> None:
    script, hooks, before = (built["script"], built["hooks"], built["before"]) if isinstance(built, dict) else built
    d = common.WORK / story
    d.mkdir(parents=True, exist_ok=True)
    for name, data in (("script.json", script), ("hooks.json", hooks), ("script_before_hooks.json", before)):
        (d / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "script.md").write_text(scriptgen.to_markdown(script), encoding="utf-8")


def _bible_text(bible: dict | None) -> str:
    b = bible or {}
    out = [f"- {c['id']}: {c.get('name', '')}, {c.get('role', '')}. {c.get('look', '')}" for c in b.get("characters") or []]
    out += [f"- {s['id']}: {s.get('name', '')}, {s.get('description', '')}" for s in b.get("settings") or []]
    return "\n".join(out) or "(none)"


def run(story: str, cfg: dict, inp: dict, words: dict, bible: dict | None, take: dict, note: str | None = None,
        previous=None, keep: dict | None = None) -> dict:
    language = lang.normalise((inp.get("kind") or {}).get("language"))
    names = common.speaker_names(words)
    first = names.get(words["lines"][0]["speaker"], words["lines"][0]["speaker"]).upper()
    openings = "\n".join(f"{n}. {first}: {o['line']} ({o['angle']})" for n, o in enumerate(words["openings"], 1))
    cast = {c["id"] for c in (bible or {}).get("characters") or []}
    template, picture = None, ""
    if common.template_mode(inp):
        from reelgen import templates
        from reelgen.room.writer import wave_template
        template = wave_template(templates.load(take["template"]), inp)
        from reelgen.room import analyst_room
        picture = analyst_room.picture_note(take["template"], cfg)
    variables = {"lines": common.lines_text(words, beats=True), "openings": openings, "bible": _bible_text(bible),
                 "kind": common.kind_text(inp.get("kind")), "point": take.get("point", ""),
                 "transitions": ", ".join(TRANSITIONS), "template": template_text(template),
                 "mechanic": common.mechanic_text(cfg, inp, "room_direct.mechanic"), "line_fields": lang.prompt_vars(language)["line_fields"],
                 "picture": picture}
    model, effort = common.model_for(cfg, "write")
    answer = common.llm(cfg, story).ask(
        "room_direct", variables, schema=SCHEMA, model=model, effort=effort, max_tokens=24000, retries=2,
        validate=lambda a: validate(repair(a, words), words, cast, language), note=note, previous=previous)
    script, hooks, before = build(words, answer, take, inp, language, template)
    save(story, (script, hooks, before))
    if keep is not None:
        keep["answer"] = answer                      # the raw answer, for a second direction
    return {"script": script, "hooks": hooks, "before": before}
