"""Writers' room stages 5-6: the script writer (one call, whole script + 5 openings) and the key-moment punch-up."""
from __future__ import annotations

import re
from typing import Any

from reelgen import asks as reel_asks
from reelgen import language
from reelgen import voice_examples as ve
from reelgen.room import common
from reelgen.scriptgen import _card_tokens, digit_groups, rule_on, strengths_of, words as _words
from reelgen.story_length import scale

BEATS = ["", "hook", "turn", "rehook", "item", "point", "punchline", "ask", "intensify"]   # intensify: craft.story-intensifier
ANGLES = ["pain", "number", "question", "surprise", "claim"]
CAPTION_SCRIPT = {   # what `text` is written in (it is the caption): language.py's `hinglish` field
    "hinglish": "Roman letters, the way people type Hinglish on WhatsApp (\"Bhai, ye kisne likha?\"), never Devanagari, "
                "even when the winning reel above is in Devanagari",
    "english": "English",
    "hindi": "Devanagari (English words people really use may stay in Roman letters)",
}
WORDS_SLACK = 0.15     # how far the words may fall short of the chosen length's word range (seconds are an estimate)
# ... and how far past it: little, since the narrator reads about part_words_max words in the length (2.5 words a
# second); a 60 s script that ran 15% over (171 words, the judges' rewrite added 19) was voiced in 69 s (2026-11-25)
WORDS_OVER = 0.05

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "seconds", "seconds_why", "speakers", "lines", "openings", "end_card", "send_to"],
    "properties": {
        "title": {"type": "string"},
        "seconds": {"type": "integer"},
        "seconds_why": {"type": "string"},
        "speakers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name", "who"],
            "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "who": {"type": "string"}}}},
        "lines": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["speaker", "text", "beat"],
            "properties": {"speaker": {"type": "string"}, "text": {"type": "string"},
                           "beat": {"type": "string", "enum": BEATS}}}},
        "openings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["angle", "line", "card"],
            "properties": {"angle": {"type": "string", "enum": ANGLES}, "line": {"type": "string"},
                           "card": {"type": "string"}}}},
        "end_card": {"type": "string"},
        "send_to": {"type": "string"},
    },
}

SHARE_RULE = "room.share-moments"
SHARE_FIELDS = {"twist_card": {"type": "string"}, "twist_at": {"type": "integer"}, "end_question": {"type": "string"},
                "caption": {"type": "string"}, "pinned_comment": {"type": "string"}}


def schema_for(strengths: dict | None) -> dict:
    """The writer's answer shape; the share-moment fields are required only while their rule is published."""
    if not rule_on(strengths, SHARE_RULE):
        return SCHEMA
    return {**SCHEMA, "required": SCHEMA["required"] + list(SHARE_FIELDS),
            "properties": {**SCHEMA["properties"], **SHARE_FIELDS}}


def share_problems(words: dict) -> list[str]:
    errs: list[str] = []
    n_lines = len(words.get("lines") or [])
    tc = (words.get("twist_card") or "").strip()
    n = len(_card_tokens(tc))
    if not 5 <= n <= 9:
        errs.append(f"twist_card '{tc}' has {n} words; it needs 5 to 9 (a question or send line shown at the twist)")
    at = words.get("twist_at")
    if not isinstance(at, int) or isinstance(at, bool) or not 2 <= at <= n_lines:
        errs.append(f"twist_at {at!r} must be a line number from 2 to {n_lines} (the line the twist card appears on)")
    eq = (words.get("end_question") or "").strip()
    n = len(eq.split())
    if not 4 <= n <= 12:
        errs.append(f"end_question has {n} words; it needs 4 to 12 (the open question the Instagram cut ends on)")
    cap = (words.get("caption") or "").strip()
    rows = [r.strip() for r in cap.splitlines() if r.strip()]
    if len(cap) > 300:
        errs.append(f"caption is {len(cap)} characters; at most 300")
    if len(rows) < 2:
        errs.append("caption needs two lines: the question or send line, then 3 to 5 plain search words separated by commas")
    else:
        kws = [k.strip() for k in rows[1].split(",") if k.strip()]
        if "#" in rows[1] or not 3 <= len(kws) <= 5:
            errs.append(f"caption's second line needs 3 to 5 plain search words separated by commas, no hashtags "
                        f"(got {len(kws)}: '{rows[1]}'); hashtags go on an optional third line")
    if cap.count("#") > 2:
        errs.append(f"caption has {cap.count('#')} hashtags; at most 2")
    pc = (words.get("pinned_comment") or "").strip()
    if not pc or len(pc) > 150:
        errs.append(f"pinned_comment is {len(pc)} characters; it needs 1 to 150 (the debate question to pin first)")
    return errs


def _collapse(s: str) -> str:
    return " ".join((s or "").split())


def script_problems(words: dict, language: str | None) -> list[str]:
    """The words must be in the story's caption script: Roman letters for Hinglish and English, Devanagari for Hindi
    (a model reel in another script must not pull the writer into it)."""
    lang_ = language and language.lower()
    texts = [ln.get("text") or "" for ln in words.get("lines") or []] + [o.get("line") or "" for o in words.get("openings") or []]
    extra = " ".join(words.get(k) or "" for k in ("twist_card", "end_question", "caption", "pinned_comment"))
    if lang_ in ("hinglish", "english") and re.search(r"[\u0900-\u097F]", extra):
        return ["twist_card, end_question, caption and pinned_comment must be in Roman letters, not Devanagari."]
    texts.append(extra)
    text = " ".join(texts)
    dev, lat = len(re.findall(r"[\u0900-\u097F]", text)), len(re.findall(r"[A-Za-z]", text))
    share = dev / max(1, dev + lat)
    if lang_ in ("hinglish", "english") and share > 0.05:
        return [f"{share:.0%} of the letters are Devanagari; write every line and opening in Roman letters "
                f"({'Hinglish as people type it on WhatsApp' if lang_ == 'hinglish' else 'English'})."]
    if lang_ == "hindi" and share < 0.6:
        return [f"only {share:.0%} of the letters are Devanagari; write the lines in Devanagari (English words people "
                "use may stay in Roman letters)."]
    return []


# said with every word-count problem, so a cut doesn't break the fragment limit and bounce back (29 Nov 2026: three
# attempts went cut words -> too many fragments -> too many words)
_WHOLE_SENTENCES = (" Cut or add whole lines or clauses, and keep every narration sentence whole: at most a fifth of "
                    "the narration may be short fragments.")


def template_seconds_range(cfg: dict, t: dict) -> tuple[int, int]:
    """The seconds a template story may choose: 0.6x to 1.4x the template's length, inside the auto range."""
    dur = float(t.get("duration_s") or 30)
    return (max(min(cfg.get("length_auto_min_s", 20), 8 if dur < 20 else 20), round(0.6 * dur)),
            min(cfg.get("length_auto_max_s", 120), round(1.4 * dur)))


def template_words_range(sec: int, t: dict) -> tuple[int, int]:
    """The words `sec` seconds hold at the template's pace (-20 % to +10 %)."""
    pace = float(t.get("pace_wps") or 2.0)
    return round(sec * pace * 0.8), round(sec * pace * 1.10)


def room_words_range(cfg: dict, sec: int) -> tuple[int, int] | None:
    """The words `sec` seconds hold for a writers'-room story (None when the config has no word numbers)."""
    sc = scale(cfg, sec)
    if "script_words_min" not in sc or "part_words_max" not in sc:
        return None
    return round(sc["script_words_min"] * (1 - WORDS_SLACK)), round(sc["part_words_max"] * (1 + WORDS_OVER))


def fit_seconds(words: dict, lo: int, hi: int, words_for) -> str | None:
    """When Claude sets the length (the creator didn't), a script whose words don't fit its `seconds` gets, in code,
    the length nearest to the one it chose that its words fit (30 Nov 2026: three asks in a row kept both the seconds
    and the words, and the story failed). `words_for(sec)` is the (low, high) word range of a length. Returns the
    repair it made, or None."""
    if not isinstance(words, dict):
        return None
    total = sum(len(_words(ln.get("text") or "")) for ln in words.get("lines") or [])

    def fits(sec: int) -> bool:
        r = words_for(sec)
        return r is None or r[0] <= total <= r[1]
    cur = words.get("seconds")
    if isinstance(cur, int) and lo <= cur <= hi and fits(cur):
        return None
    ok = [sec for sec in range(int(lo), int(hi) + 1) if fits(sec)]
    if not ok:
        return None
    ref = cur if isinstance(cur, (int, float)) else (lo + hi) / 2
    best = min(ok, key=lambda sec: (abs(sec - ref), sec))
    words["seconds"] = best
    why = str(words.get("seconds_why") or "").rstrip()
    words["seconds_why"] = f"{why} (Set to {best} s in code so the length fits its {total} words.)".strip()
    return f"seconds {cur} -> {best} to fit {total} words"


def intensify_problems(lines: list[dict]) -> list[str]:
    """A teacher's intensifier (craft.story-intensifier): one line at most, never the first or the last."""
    at = [i for i, ln in enumerate(lines or []) if ln.get("beat") == "intensify"]
    out = []
    if len(at) > 1:
        out.append(f"at most one line with beat 'intensify' (found {len(at)})")
    if at and (at[0] == 0 or at[-1] == len(lines) - 1):
        out.append("the 'intensify' line can't be the first or the last line")
    return out


def card_number_problems(openings: list[dict]) -> list[str]:
    """A teacher's card rule (craft.hook-card): a number on an opening's card is said, as digits, in that opening's
    line, so the card and the voice make one claim."""
    out = []
    for o in openings or []:
        said = set(digit_groups(o.get("line") or ""))
        unsaid = [n for n in digit_groups(o.get("card") or "") if n not in said]
        if unsaid:
            out.append(f"opening '{o.get('angle')}': its card says {unsaid[0]} but its line doesn't; write the number "
                       "as digits in the line, or drop it from the card")
    return out


def validate_words(words: dict, cast_ids: set[str], cfg: dict, length_s: int | None, known_text: str,
                   strengths: dict, language: str | None = None, chosen: list[dict] | None = None) -> None:
    """`chosen`: the asks the creator chose (reelgen/asks.py); None when the ask rules decide."""
    if not length_s:
        fit_seconds(words, cfg.get("length_auto_min_s", 20), cfg.get("length_auto_max_s", 120),
                    lambda sec: room_words_range(cfg, sec))
    errs: list[str] = script_problems(words, language)
    lines = words.get("lines") or []
    ok_ids = set(cast_ids) | {"narrator"}
    for s in words.get("speakers") or []:
        if s.get("id") not in ok_ids:
            errs.append(f"speakers: '{s.get('id')}' is not in the cast; use only {sorted(ok_ids)}")
    for n, ln in enumerate(lines, 1):
        if ln.get("speaker") not in ok_ids:
            errs.append(f"line {n}: speaker '{ln.get('speaker')}' is not in the cast; use only {sorted(ok_ids)}")
        if not (ln.get("text") or "").strip():
            errs.append(f"line {n}: the text is empty")
    if len(lines) < 4:
        errs.append(f"the script has {len(lines)} lines; it needs at least 4")
    if lines:
        if lines[0].get("beat") != "hook":
            errs.append("the first line's beat must be 'hook'")
        if chosen is None and lines[-1].get("beat") != "punchline":
            errs.append("the last line's beat must be 'punchline'")
    points = sum(1 for ln in lines if ln.get("beat") == "point")
    if points != 1:
        errs.append(f"there must be exactly one line with beat 'point' (found {points})")
    errs += intensify_problems(lines)
    if chosen is not None:              # the creator chose the asks (reelgen/asks.py): they replace the ask rules
        errs += reel_asks.line_problems(lines, chosen)
    else:
        asks = [ln for ln in lines if ln.get("beat") == "ask"]
        if len(asks) > 1:
            errs.append("at most one 'ask' line")
        if rule_on(strengths, "room.ask-outside-scenes") and any(a.get("speaker") != "narrator" for a in asks):
            errs.append("the 'ask' line must be said by the narrator, outside the scenes")

    ops = words.get("openings") or []
    if len(ops) != 5 or sorted(o.get("angle") for o in ops) != sorted(ANGLES):
        errs.append(f"openings: exactly 5, one for each angle {ANGLES} (got {[o.get('angle') for o in ops]})")
    if ops and lines and _collapse(ops[0].get("line")) != _collapse(lines[0].get("text")):
        errs.append("openings[0].line must be exactly the first line of the script")
    for o in ops:
        n = len(_card_tokens(o.get("card") or ""))
        if not 3 <= n <= 7:
            errs.append(f"opening card '{o.get('card')}' has {n} words; it needs 3 to 7")
    if rule_on(strengths, "craft.hook-card"):
        errs += card_number_problems(ops)
    n = len(_card_tokens(words.get("end_card") or ""))
    if not 2 <= n <= 5:
        errs.append(f"end_card has {n} words; it needs 2 to 5")
    if not (words.get("send_to") or "").strip():
        errs.append("send_to is empty")
    if rule_on(strengths, SHARE_RULE):
        errs += share_problems(words)

    seconds = words.get("seconds")
    sec = length_s or seconds
    if not length_s:
        lo, hi = cfg.get("length_auto_min_s", 20), cfg.get("length_auto_max_s", 120)
        if not isinstance(seconds, int) or not lo <= seconds <= hi:
            errs.append(f"seconds {seconds} must be between {lo} and {hi}")
    if isinstance(sec, int) and sec > 0:
        sc = scale(cfg, sec)
        total = sum(len(_words(ln.get("text") or "")) for ln in lines)
        if "script_words_min" in sc and "part_words_max" in sc:
            lo_w, hi_w = round(sc["script_words_min"] * (1 - WORDS_SLACK)), round(sc["part_words_max"] * (1 + WORDS_OVER))
            if not lo_w <= total <= hi_w:      # the words must roughly fit the length; a word or two over is fine
                need = f"the script has {total} words; for {sec} seconds it needs about {sc['script_words_min']} to {sc['part_words_max']}."
                if not length_s:
                    errs.append(f"{need} Change `seconds` to fit the story, or the lines.")
                elif total > hi_w:             # the creator set the length: only the lines can change
                    errs.append(f"{need} The creator set the length, so cut at least {total - sc['part_words_max']} "
                                "words: drop lines that set the scene (time, place, names) or say what the picture "
                                "already shows, and tighten the rest; keep the quoted lines and the ending."
                                + _WHOLE_SENTENCES)
                else:
                    errs.append(f"{need} The creator set the length, so add at least {sc['script_words_min'] - total} "
                                "words of story.")
        if sec > 0:
            nums = [t for ln in lines for t in re.findall(r"\S*\d\S*", ln.get("text") or "")]
            known = set(digit_groups(known_text or ""))
            bad = [t for t in nums if not all(g in known for g in digit_groups(t))]
            lim = cfg.get("speech_invented_numbers_per_min_max", 4)
            if bad and ve.numbers_per_min(len(bad), sec) > lim:
                errs.append(f"{len(bad)} numbers ({', '.join(bad[:6])}) are not in the story or the research; at most "
                            f"{lim} a minute may be invented. Use only numbers from the source.")
    nar = [ln.get("text") or "" for ln in lines if ln.get("speaker") == "narrator"]
    if len(nar) >= 3:
        share = ve.speech(nar)["fragment_share"]
        lim = cfg.get("speech_fragment_max", 0.2)
        if share > lim:
            errs.append(f"{share:.0%} of the narration is sentence fragments (max {lim:.0%}); "
                        "write whole spoken sentences")
    if errs:
        raise ValueError("\n".join(errs))


# ------------------------------------------------------------------------------------------ on templates

ASK_TEXT = {
    "none": "The reel has no ask: no line asks anything; `send_line` is \"\" and `vote` is null.",
    "send_text_after": "No spoken ask. Write `send_line`: one short send line (5-12 words) shown as text over the last frame after the story ends, naming the kind of person to send it to, the way the template does. `vote` is null.",
    "spoken_vote": "After the last story line, the narrator asks one yes/no question that the next part will follow: it is the last line, beat \"ask\", at most 25 words (the question, the two answers, comment, and that the answer most people pick becomes the next part). Write `vote`: the question and the two options as the split card shows them (1-6 words each). `send_line` is \"\".",
    "text_vote": "No spoken ask. Write `vote`: a yes/no question and its two options (1-6 words each), shown on a split card after the last line. `send_line` is \"\".",
}
ASK_CHOSEN = ("The creator chose this reel's asks; they are set at the end of this prompt (\"The asks\") and replace the "
              "template's own ask. `send_line` is \"\" and `vote` is null.")
T_ANGLES = ["skeleton", "sharper", "stranger"]
TEMPLATE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "seconds", "seconds_why", "speakers", "lines", "openings", "send_line", "vote", "caption"],
    "properties": {
        "title": {"type": "string"}, "seconds": {"type": "integer"}, "seconds_why": {"type": "string"},
        "speakers": SCHEMA["properties"]["speakers"],
        "lines": SCHEMA["properties"]["lines"],
        "openings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["angle", "line", "card"],
            "properties": {"angle": {"type": "string", "enum": T_ANGLES}, "line": {"type": "string"},
                           "card": {"type": "string"}}}},
        "send_line": {"type": "string"},
        "vote": {"anyOf": [{"type": "null"}, {
            "type": "object", "additionalProperties": False, "required": ["question", "yes", "no"],
            "properties": {k: {"type": "string"} for k in ("question", "yes", "no")}}]},
        "caption": {"type": "string"},
    },
}


def effective_ask(t: dict | None) -> str:
    kind = ((t or {}).get("ask") or {}).get("kind")
    kind = {"spoken_follow": "none", "spoken_send": "send_text_after"}.get(kind, kind)
    return kind if kind in ASK_TEXT else "none"


RULE_LIST_RE = re.compile(r"(^\s*(pehla|doosra|dusra|teesra|chautha|first|second|third|rule\s*\d)\b\s*[.:,!-])"
                          r"|\b(pehla|doosra|dusra|teesra|chautha)\s+(rule|niyam|usool)\b|\brule\s+(number|no\.?)\s*\d",
                          re.IGNORECASE)


def wave_template(t: dict, inp: dict | None) -> dict:
    """A wave's reels each stand alone (later parts get far fewer views), so a template's vote that decides the next
    part becomes no ask for them; every other story keeps its template's ask. When the creator chose the reel's asks
    (reelgen/asks.py) they replace the template's: its own ask becomes none."""
    if reel_asks.of_input(inp) is not None:
        return {**t, "ask": {**(t.get("ask") or {}), "kind": "none"}}
    if (inp or {}).get("wave") and effective_ask(t) in ("spoken_vote", "text_vote"):
        return {**t, "ask": {**(t.get("ask") or {}), "kind": "none"}}
    return t


def template_length_text(cfg: dict, length_s: int | None, t: dict) -> str:
    if length_s:
        return common.length_text(cfg, length_s)
    d = float(t.get("duration_s") or 30)
    return (f"about {round(d)} seconds, like the template (you may go from {round(0.6 * d)} to {round(1.4 * d)} "
            "seconds if the story needs it)")


def validate_template_words(words: dict, cast_ids: set[str], cfg: dict, length_s: int | None, t: dict,
                            language: str | None = None, known_text: str = "", chosen: list[dict] | None = None) -> None:
    """`chosen`: the asks the creator chose (reelgen/asks.py), which replace the template's ask; None keeps it."""
    if not length_s:
        fit_seconds(words, *template_seconds_range(cfg, t), lambda sec: template_words_range(sec, t))
    errs: list[str] = script_problems(words, language)
    lines = words.get("lines") or []
    ok_ids = set(cast_ids) | {"narrator"}
    for s in words.get("speakers") or []:
        if s.get("id") not in ok_ids:
            errs.append(f"speakers: '{s.get('id')}' is not in the cast; use only {sorted(ok_ids)}")
    for n, ln in enumerate(lines, 1):
        if ln.get("speaker") not in ok_ids:
            errs.append(f"line {n}: speaker '{ln.get('speaker')}' is not in the cast; use only {sorted(ok_ids)}")
        if not (ln.get("text") or "").strip():
            errs.append(f"line {n}: the text is empty")
    if len(lines) < 4:
        errs.append(f"the script has {len(lines)} lines; it needs at least 4")
    ask = "none" if chosen is not None else effective_ask(t)
    spoken = ask == "spoken_vote"
    if lines:
        if lines[0].get("beat") != "hook":
            errs.append("the first line's beat must be 'hook'")
        if chosen is not None:
            pass                         # the chosen asks' own checks below say how the reel ends
        elif spoken:
            if lines[-1].get("beat") != "ask" or lines[-1].get("speaker") != "narrator":
                errs.append("the last line must be the narrator's 'ask' (the vote question)")
            if len(lines) < 2 or lines[-2].get("beat") != "punchline":
                errs.append("the line before the ask must have beat 'punchline'")
        elif lines[-1].get("beat") != "punchline":
            errs.append("the last line's beat must be 'punchline'")
    asks = [i for i, ln in enumerate(lines) if ln.get("beat") == "ask"]
    if chosen is not None:
        errs += reel_asks.line_problems(lines, chosen)
    elif not spoken and asks:
        errs.append("no line may have beat 'ask' unless the template's ask is spoken")
    if chosen is None and spoken and any(i != len(lines) - 1 for i in asks):
        errs.append("only the last line may have beat 'ask'")
    points = sum(1 for ln in lines if ln.get("beat") == "point")
    if points > 1:
        errs.append(f"at most one line with beat 'point' (found {points})")
    errs += intensify_problems(lines)

    ops = words.get("openings") or []
    if [o.get("angle") for o in ops] != T_ANGLES:
        errs.append(f"openings: exactly 3, with the angles {T_ANGLES} in that order (got {[o.get('angle') for o in ops]})")
    if ops and lines and _collapse(ops[0].get("line")) != _collapse(lines[0].get("text")):
        errs.append("openings[0].line must be exactly the first line of the script")
    for o in ops:
        card = (o.get("card") or "").strip()
        n = len(_card_tokens(card))
        if card and not 3 <= n <= 7:
            errs.append(f"opening card '{card}' has {n} words; it needs 3 to 7 (or \"\" for no card)")
        if not card and (t.get("hook") or {}).get("card"):
            errs.append("the template's hook has a card; every opening needs a card of 3 to 7 words")
    if rule_on(strengths_of(cfg), "craft.hook-card"):
        errs += card_number_problems(ops)
    send = (words.get("send_line") or "").strip()
    if ask == "send_text_after":
        n = len(send.split())
        if not 5 <= n <= 12:
            errs.append(f"send_line has {n} words; it needs 5 to 12")
    elif send:
        errs.append("send_line must be \"\" for this template's ask")
    vote = words.get("vote")
    if ask in ("spoken_vote", "text_vote"):
        if not isinstance(vote, dict):
            errs.append("vote is required: {question, yes, no}")
        else:
            for k in ("question", "yes", "no"):
                n = len((vote.get(k) or "").split())
                if not 1 <= n <= 6:
                    errs.append(f"vote.{k} has {n} words; it needs 1 to 6")
    elif vote:
        errs.append("vote must be null for this template's ask")
    cap = (words.get("caption") or "").strip()
    if not cap or len(cap) > 300:
        errs.append(f"caption is {len(cap)} characters; it needs 1 to 300 (a title hook, then 3-5 search words)")
    if cap.count("#") > 2:
        errs.append(f"caption has {cap.count('#')} hashtags; at most 2")

    dur = float(t.get("duration_s") or 30)
    seconds = words.get("seconds")
    sec = length_s or seconds
    if not length_s:
        lo, hi = template_seconds_range(cfg, t)
        if not isinstance(seconds, int) or not lo <= seconds <= hi:
            errs.append(f"seconds {seconds} must be between {lo} and {hi} (0.6x to 1.4x the template's {dur:.0f} s)")
    if isinstance(sec, int) and sec > 0:
        pace = float(t.get("pace_wps") or 2.0)
        total = sum(len(_words(ln.get("text") or "")) for ln in lines)
        lo_w, hi_w = template_words_range(sec, t)
        if not lo_w <= total <= hi_w:
            errs.append(f"the script has {total} words; for {sec} seconds at the template's pace of {pace:.2f} words a "
                        f"second it needs {lo_w} to {hi_w}. " + (f"Add at least {lo_w - total} words." if total < lo_w
                                                                  else f"Cut at least {total - hi_w} words.")
                        + _WHOLE_SENTENCES)
        nums = [x for ln in lines for x in re.findall(r"\S*\d\S*", ln.get("text") or "")]
        known = set(digit_groups(known_text or ""))
        bad = [x for x in nums if not all(g in known for g in digit_groups(x))]
        lim = cfg.get("speech_invented_numbers_per_min_max", 4)
        if bad and ve.numbers_per_min(len(bad), sec) > lim:
            errs.append(f"{len(bad)} numbers ({', '.join(bad[:6])}) are not in the story or the research; at most "
                        f"{lim} a minute may be invented. Use only numbers from the source.")
    listed = [n for n, ln in enumerate(lines, 1) if RULE_LIST_RE.search(ln.get("text") or "")]
    if listed:                 # creator, 28 Nov 2026: no rule lists, even when the skeleton has one
        errs.append(f"lines {listed} read out a numbered list of rules; tell at most one belief, once, in a normal "
                    "sentence, and let the story test it")
    nar = [ln.get("text") or "" for ln in lines if ln.get("speaker") == "narrator"]
    if len(nar) >= 3:          # the narration is told like to a friend; dialogue may answer in short replies
        share = ve.speech(nar)["fragment_share"]
        lim = cfg.get("speech_fragment_max", 0.2)
        if share > lim:
            errs.append(f"{share:.0%} of the narration is sentence fragments or notes (max {lim:.0%}); write whole "
                        "spoken sentences that say who did what, the way a person tells it to a friend")
    if errs:
        raise ValueError("\n".join(errs))


def _speakers_text(cast: list[dict]) -> str:
    return "\n".join(f"- {c['id']}: {c.get('name', c['id'])}, {c.get('role', '')}. {c.get('look', '')}".strip()
                     for c in cast) or "- (none; the narrator tells it)"


def _known_text(inp: dict, research: dict | None) -> str:
    parts = [str(inp.get("source") or ""), str(inp.get("telling") or "")]
    r = research or {}
    for f in r.get("facts") or []:
        parts.append(str(f.get("fact", "")))
    for s in r.get("situations") or []:
        parts.append(str(s.get("situation", "")))
    return "\n".join(parts)


def write(story: str, cfg: dict, inp: dict, take: dict, research: dict | None, model: dict | None, cast: list[dict],
          note: str | None = None, previous: Any = None, round_no: int = 0) -> dict:
    length_s = inp.get("length_s")
    model_name, effort = common.model_for(cfg, "write")
    cast_ids = {c["id"] for c in cast}
    known = _known_text(inp, research)
    strengths = strengths_of(cfg)
    chosen = reel_asks.of_input(inp)
    if common.template_mode(inp):
        return _write_template(story, cfg, inp, take, research, model, cast, note, previous, round_no, known)
    variables = {
        "take": common.take_text(take), "speakers": _speakers_text(cast),
        "research": common.research_text(research), "model": common.model_text(model),
        "audience": common.audience(cfg, inp), "kind": common.kind_text(inp.get("kind")),
        "length": common.length_text(cfg, length_s),
        **language.prompt_vars((inp.get("kind") or {}).get("language")),
        "mechanic": common.mechanic_text(cfg, inp, "room_write.mechanic"),
        "caption_script": CAPTION_SCRIPT[language.normalise((inp.get("kind") or {}).get("language"))],
        "asks": reel_asks.writer_text(chosen),
    }
    out = common.llm(cfg, story).ask(
        "room_write", variables, schema=schema_for(strengths), model=model_name, effort=effort, max_tokens=16000, retries=2,
        validate=lambda w: validate_words(w, cast_ids, cfg, length_s, known, strengths,
                                          (inp.get("kind") or {}).get("language"), chosen),
        note=note, previous=previous)
    if length_s:
        out["seconds"] = length_s
    common.write(story, f"words_r{round_no}.json", out)
    return out


def _write_template(story, cfg, inp, take, research, t, cast, note, previous, round_no, known) -> dict:
    from reelgen import templates
    from reelgen.room import analyst_room
    if not isinstance(t, dict) or "ask" not in t:
        t = templates.load(take["template"])
    t = wave_template(t, inp)
    chosen = reel_asks.of_input(inp)
    length_s = inp.get("length_s")
    model_name, effort = common.model_for(cfg, "write")
    cast_ids = {c["id"] for c in cast}
    lg = (inp.get("kind") or {}).get("language")
    variables = {
        "take": common.take_text(take), "speakers": _speakers_text(cast), "research": common.research_text(research),
        "template": templates.skeleton_text(t), "audience": common.audience(cfg, inp),
        "kind": common.kind_text(inp.get("kind")), "length": template_length_text(cfg, length_s, t),
        **language.prompt_vars(lg), "caption_script": CAPTION_SCRIPT[language.normalise(lg)],
        "ask": ASK_CHOSEN if chosen is not None else ASK_TEXT[effective_ask(t)],
        "mechanic": common.mechanic_text(cfg, inp, "room_write.mechanic"),
        "wave": common.wave_text(inp, False), "asks": reel_asks.writer_text(chosen),
        **analyst_room.writer_vars(inp, t, cfg),
    }
    out = common.llm(cfg, story).ask(
        "room_t_write", variables, schema=TEMPLATE_SCHEMA, model=model_name, effort=effort, max_tokens=16000, retries=2,
        validate=lambda w: validate_template_words(w, cast_ids, cfg, length_s, t, lg, known, chosen),
        note=note, previous=previous)
    if length_s:
        out["seconds"] = length_s
    common.write(story, f"words_r{round_no}.json", out)
    return out


def moments(words: dict) -> list[int]:
    lines = words.get("lines") or []
    if not lines:
        return []
    last = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].get("beat") != "ask"), len(lines) - 1)
    idx = [0] + [i for i, ln in enumerate(lines) if ln.get("beat") == "point"] + [last]
    seen: list[int] = []
    for i in idx:
        if i not in seen:
            seen.append(i)
    return seen


def _moment_lines(words: dict, idx: list[int]) -> str:
    lines = words["lines"]
    return "\n".join(f"Line {i + 1} ({lines[i].get('beat') or 'line'}): {lines[i]['text']}" for i in idx)


def _plain(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (s or "").lower()).split())


def creators_line(text: str, telling: str) -> bool:
    """A line the creator wrote word for word in their telling (4 words or more). Punch-up never replaces it: on
    25 Nov 2026 it swapped a creator's closing line for its own alternative after the writer had kept it."""
    t = _plain(text)
    return len(t.split()) >= 4 and t in _plain(telling)


def punch_up(story: str, cfg: dict, inp: dict, words: dict, take: dict, round_no: int = 0) -> tuple[dict, dict]:
    locked = [i for i in moments(words) if creators_line(words["lines"][i].get("text", ""), inp.get("telling") or "")]
    idx = [i for i in moments(words) if i not in locked]
    if not idx:
        record = {"moments": [], "picks": [], "locked": [i + 1 for i in locked]}
        common.write(story, f"punchup_r{round_no}.json", record)
        common.write(story, f"words_r{round_no}.json", words)
        return words, record
    wanted = [i + 1 for i in idx]
    n_opt = int(cfg.get("room_punchup_options", 6))
    aud = common.audience(cfg, inp)
    llm = common.llm(cfg, story)
    lines = words["lines"]

    def v_options(d: dict) -> None:
        errs = []
        got = [m.get("line") for m in d.get("moments") or []]
        if sorted(got) != sorted(wanted):
            errs.append(f"answer exactly the lines {wanted}, once each (got {got})")
        for m in d.get("moments") or []:
            ln = m.get("line")
            opts = m.get("options") or []
            if len(opts) != n_opt or any(not (o or "").strip() for o in opts):
                errs.append(f"line {ln}: exactly {n_opt} non-empty options (got {len(opts)})")
            if isinstance(ln, int) and 1 <= ln <= len(lines) and any(
                    _collapse(o) == _collapse(lines[ln - 1]["text"]) for o in opts):
                errs.append(f"line {ln}: an option equals the original line")
        if errs:
            raise ValueError("\n".join(errs))

    schema1 = {"type": "object", "additionalProperties": False, "required": ["moments"], "properties": {
        "moments": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["line", "options"],
            "properties": {"line": {"type": "integer"}, "options": {"type": "array", "items": {"type": "string"}}}}}}}
    wmodel, weff = common.model_for(cfg, "write")
    opts = llm.ask("room_punchup", {"options": str(n_opt), "audience": aud, "point": take.get("point", ""),
                                    "lines": common.lines_text(words, beats=True),
                                    "moments": _moment_lines(words, idx)},
                   schema=schema1, model=wmodel, effort=weff, max_tokens=8000, validate=v_options)
    by_line = {m["line"]: m["options"] for m in opts["moments"]}

    shown = []
    for i in idx:
        o = by_line[i + 1]
        shown.append(f"Line {i + 1} ({lines[i].get('beat') or 'line'}): {lines[i]['text']}\n"
                     + "\n".join(f"  {k}. {t}" for k, t in enumerate(o)))

    def v_pick(d: dict) -> None:
        errs = []
        got = [p.get("line") for p in d.get("picks") or []]
        if sorted(got) != sorted(wanted):
            errs.append(f"answer exactly the lines {wanted}, once each (got {got})")
        for p in d.get("picks") or []:
            n = len(by_line.get(p.get("line"), []))
            c = p.get("choice")
            if not isinstance(c, int) or not -1 <= c < n:
                errs.append(f"line {p.get('line')}: choice {c} must be -1 or 0 to {n - 1}")
        if errs:
            raise ValueError("\n".join(errs))

    schema2 = {"type": "object", "additionalProperties": False, "required": ["picks"], "properties": {
        "picks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["line", "choice", "why"],
            "properties": {"line": {"type": "integer"}, "choice": {"type": "integer"}, "why": {"type": "string"}}}}}}
    jmodel, jeff = common.model_for(cfg, "judge")
    picks = llm.ask("room_pick", {"audience": aud, "lines": common.lines_text(words, beats=True),
                                  "moments": "\n\n".join(shown)},
                    schema=schema2, model=jmodel, effort=jeff, max_tokens=4000, validate=v_pick)

    new = {**words, "lines": [dict(ln) for ln in lines], "openings": [dict(o) for o in words.get("openings") or []]}
    for p in picks["picks"]:
        if p["choice"] >= 0:
            new["lines"][p["line"] - 1]["text"] = by_line[p["line"]][p["choice"]]
    if new["openings"] and new["lines"][0]["text"] != lines[0]["text"]:
        new["openings"][0]["line"] = new["lines"][0]["text"]
    record = {"moments": opts["moments"], "picks": picks["picks"], "locked": [i + 1 for i in locked]}
    common.write(story, f"punchup_r{round_no}.json", record)
    common.write(story, f"words_r{round_no}.json", new)
    return new, record
