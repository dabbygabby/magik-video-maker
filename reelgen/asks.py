"""A reel's goal, its asks and its pace, chosen per reel (ADR 0054).

- **Goal** (`story` | `educate` | `sell`): a reel kind (rulebook dimension `goal`), so a rule can apply to one goal.
  Any channel can make any goal; a channel only gives a default goal and, per goal, default asks and pace.
- **Asks**: what the reel asks the viewer for, chosen by the creator: `"writer"` (as before this existed: the writer's
  rules or the template decide) or a list of at most two asks, each `{"kind": "send" | "keyword", "at": "middle" |
  "end"}`, never two at one place. A keyword ask carries the channel offer it uses (`offer`, `keyword`, `gives`):
  "comment PHYSICS and I'll send you the formula sheet". The writer never adds an ask the reel didn't choose.
- **Pace**: `fast` (a new picture at least every 2.5 s through the whole reel, shots 1-2.5 s) or `measured` (the look's and the rulebook's
  numbers). A story's own `pace` wins; without one, its goal's default, except that a story written on a template
  keeps its template's pace.

A story records `goal`, `asks` (a snapshot: a channel's later edit never changes a written reel) and `pace` (only when
the creator chose one). Stories made before this are `story`, `"writer"`, no pace.
"""
from __future__ import annotations

import re
from typing import Any

GOALS = ("story", "educate", "sell")
KINDS = ("send", "keyword")
PLACES = ("middle", "end")
PACES = ("fast", "measured")
WRITER = "writer"                 # the asks are the writer's rules' or the template's, as before

# A channel's goals without its own defaults get these. Sell asks for a comment at the end when the channel has an offer.
BUILTIN: dict[str, dict[str, Any]] = {
    "story": {"asks": WRITER, "pace": "measured"},
    "educate": {"asks": WRITER, "pace": "fast"},
    "sell": {"asks": [{"kind": "keyword", "at": "end"}], "pace": "fast"},
}
FAST = {"fast_shot_min": 1.0, "fast_shot_max": 2.5, "fast_picture_max": 2.5}   # config keys and their defaults

KEYWORD_RE = re.compile(r"^[A-Za-z0-9]{2,20}$")
OFFER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
SEND_WORDS = (5, 16)               # a spoken send ask
KEYWORD_WORDS = (5, 18)            # a spoken keyword ask, the keyword and what they get included


# ------------------------------------------------------------------------------------------------ choices


def check_offer(o: Any) -> dict[str, str]:
    """One channel offer, cleaned: {"id", "keyword" (capitals), "gives"}; ValueError with a plain message."""
    if not isinstance(o, dict):
        raise ValueError("An offer needs an id, a keyword and what the viewer gets")
    oid, kw, gives = str(o.get("id") or "").strip(), str(o.get("keyword") or "").strip(), str(o.get("gives") or "").strip()
    if not OFFER_ID_RE.match(oid):
        raise ValueError(f"Offer id {oid!r}: use lowercase letters, digits and dashes")
    if not KEYWORD_RE.match(kw):
        raise ValueError(f"Offer {oid}: the keyword is one word of 2-20 letters or digits (got {kw!r})")
    if not 2 <= len(gives) <= 80:
        raise ValueError(f"Offer {oid}: say what the viewer gets in 2-80 characters")
    return {"id": oid, "keyword": kw.upper(), "gives": gives}


def check_offers(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 10:
        raise ValueError("Offers are a list of at most 10")
    out = [check_offer(o) for o in value]
    ids = [o["id"] for o in out]
    if len(set(ids)) != len(ids):
        raise ValueError("Two offers have the same id")
    return out


def check_asks(value: Any, offers: list[dict] | None = None) -> str | list[dict[str, str]]:
    """Asks as chosen: "writer" or at most two {kind, at[, offer]}, never two at one place; a keyword ask names one of
    `offers` (the first when it names none). With `offers` None the offer ids aren't checked (a channel's defaults
    are checked against its own offers by the channel). ValueError with a plain message."""
    if value is None or value == WRITER:
        return WRITER
    if not isinstance(value, list) or len(value) > 2:
        raise ValueError('Asks are "writer" or a list of at most two asks')
    out, places = [], set()
    for a in value:
        if not isinstance(a, dict) or a.get("kind") not in KINDS or a.get("at") not in PLACES:
            raise ValueError("Each ask has a kind (send or keyword) and a place (middle or end)")
        if a["at"] in places:
            raise ValueError(f"Two asks at the {a['at']}: put one in the middle and one at the end")
        places.add(a["at"])
        item = {"kind": a["kind"], "at": a["at"]}
        if a["kind"] == "keyword":
            oid = str(a.get("offer") or "").strip() or None
            if offers is not None:
                if not offers:
                    raise ValueError("A keyword ask needs an offer: add one to the channel first")
                if oid is None:
                    oid = offers[0]["id"]
                if oid not in {o["id"] for o in offers}:
                    raise ValueError(f"There is no offer {oid!r} on this channel")
            if oid:
                item["offer"] = oid
        out.append(item)
    return sorted(out, key=lambda a: PLACES.index(a["at"]))


def check_goals(value: Any, offers: list[dict]) -> dict[str, dict[str, Any]]:
    """A channel's per-goal defaults, cleaned: {goal: {"asks", "pace"}} for the goals it sets."""
    if value is None:
        return {}
    if not isinstance(value, dict) or any(g not in GOALS for g in value):
        raise ValueError(f"Goal defaults are keyed by {', '.join(GOALS)}")
    out = {}
    for g, d in value.items():
        if not isinstance(d, dict):
            raise ValueError(f"The {g} defaults need asks and a pace")
        pace = d.get("pace") or BUILTIN[g]["pace"]
        if pace not in PACES:
            raise ValueError(f"The {g} pace is fast or measured")
        out[g] = {"asks": check_asks(d.get("asks", BUILTIN[g]["asks"]), offers), "pace": pace}
    return out


def channel_defaults(channel: dict | None, goal: str) -> dict[str, Any]:
    """The asks and pace a new reel of this goal starts with on this channel: its own defaults, else the built-in ones
    (a built-in keyword ask is dropped when the channel has no offer, and then the writer decides)."""
    goal = goal if goal in GOALS else "story"
    own = ((channel or {}).get("goals") or {}).get(goal)
    if own:
        return {"asks": own["asks"], "pace": own["pace"]}
    d = BUILTIN[goal]
    asks = d["asks"]
    if isinstance(asks, list):
        has_offer = bool((channel or {}).get("offers"))
        asks = [a for a in asks if a["kind"] != "keyword" or has_offer] or WRITER   # nothing left: as before
    return {"asks": asks, "pace": d["pace"]}


def snapshot(asks: str | list[dict], offers: list[dict] | None) -> str | list[dict]:
    """The asks as a story keeps them: each keyword ask with its offer's keyword and what they get copied in."""
    if not isinstance(asks, list):
        return WRITER
    by_id = {o["id"]: o for o in offers or []}
    out = []
    for a in asks:
        a = dict(a)
        if a["kind"] == "keyword":
            o = by_id.get(a.get("offer")) or (offers or [None])[0]
            if not o:
                raise ValueError("A keyword ask needs an offer: add one to the channel first")
            a.update(offer=o["id"], keyword=o["keyword"], gives=o["gives"])
        out.append(a)
    return out


def goal_of(raw: dict | None) -> str:
    g = (raw or {}).get("goal")
    return g if g in GOALS else "story"


def of_story(raw: dict | None) -> list[dict] | None:
    """The asks a story chose, or None when the writer's rules or the template decide (older stories too)."""
    a = (raw or {}).get("asks")
    return [dict(x) for x in a] if isinstance(a, list) else None


def of_input(inp: dict | None) -> list[dict] | None:
    """The asks in the writers' room's input (`room_input(asks=...)`), None when the writer decides."""
    a = (inp or {}).get("asks")
    return [dict(x) for x in a] if isinstance(a, list) else None


def pace_of(raw: dict | None, channel: dict | None = None) -> str:
    """The story's pace: its own, else its goal's default on its channel; a template story keeps the template's."""
    r = raw or {}
    if r.get("pace") in PACES:
        return r["pace"]
    if r.get("from_templates") or r.get("template"):
        return "measured"
    return channel_defaults(channel, goal_of(r))["pace"]


def fast_numbers(cfg: dict) -> dict[str, float]:
    """The rule numbers a fast reel plans with: every shot `fast_shot_min`-`fast_shot_max` s, and the opening's picture
    rule (storyboard.opening-pace) stretched over the whole reel, a picture at most `fast_picture_max` s; and long
    lines may be cut mid-line (`mid_line_min_s`, `mid_line_edge_s`), so the storyboard can split them in code."""
    lo = float(cfg.get("fast_shot_min", FAST["fast_shot_min"]))
    hi = float(cfg.get("fast_shot_max", FAST["fast_shot_max"]))
    pic = float(cfg.get("fast_picture_max", FAST["fast_picture_max"]))
    # lines of 2.4 s or more may be cut mid-line, 0.6 s from their ends: else a 2 s shot can't fit a 4 s line
    return {"series_shot_min": lo, "series_shot_max": hi, "shot_min": lo, "shot_max": hi,
            "opening_seconds": 999.0, "opening_picture_max": pic,
            "mid_line_min_s": round(2 * lo, 3), "mid_line_edge_s": round(lo / 2, 3)}


def apply_pace(cfg: dict, raw: dict | None, channel: dict | None = None) -> dict:
    """`cfg` with the fast numbers on top when the story's pace is fast; unchanged otherwise."""
    return {**cfg, **fast_numbers(cfg)} if pace_of(raw, channel) == "fast" else cfg


# ------------------------------------------------------------------------------------------------ the writer


def _ask_line(a: dict) -> str:
    where = ("**In the middle** (a third to half of the way in, before the punchline, right after a moment people "
             "recognise themselves in)") if a["at"] == "middle" else \
            "**At the end** (the very last line, right after the punchline)"
    if a["kind"] == "send":
        what = ("a send line: it asks the viewer to send this reel to one specific person and names that person "
                f"({SEND_WORDS[0]}-{SEND_WORDS[1]} words)")
    else:
        what = (f"a comment ask: the viewer comments the word **{a['keyword']}** and gets {a['gives']} "
                f"(by DM). Say the keyword exactly as written, as one word, and what they get "
                f"({KEYWORD_WORDS[0]}-{KEYWORD_WORDS[1]} words)")
    return f"- {where}: {what}."


def writer_text(asks: list[dict] | None) -> str:
    """What the writer is told when the creator chose the asks ("" when the writer's rules decide). It replaces every
    rule above about asks, send lines and ending on the story."""
    if asks is None:
        return ""
    head = ("\n## The asks (chosen by the creator for this reel)\n"
            "These replace every rule above about asks, send lines, end cards and ending on the story. ")
    if not asks:
        return head + "This reel asks for nothing: no line has beat \"ask\".\n"
    body = "\n".join(_ask_line(a) for a in asks)
    return (head + f"Write exactly {len(asks)} ask line{'s' if len(asks) > 1 else ''}, each said by the narrator "
            "straight to the viewer, with beat \"ask\", warm and in the story's own spoken voice; no other line asks "
            "for anything:\n" + body + "\n"
            + ("The punchline is the line just before the end ask.\n" if any(a["at"] == "end" for a in asks) else ""))


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", text or "", re.IGNORECASE) is not None


def line_problems(lines: list[dict], asks: list[dict]) -> list[str]:
    """The words' problems against the chosen asks: as many ask lines as asks, each the narrator's, in its place (the
    end one last, right after the punchline; the middle one between a fifth and three quarters of the way, before the
    punchline), the keyword said, each the right length. Replaces the writer's own ending and ask checks."""
    errs: list[str] = []
    at = [i for i, ln in enumerate(lines) if ln.get("beat") == "ask"]
    if len(at) != len(asks):
        errs.append(f"write exactly {len(asks)} line(s) with beat 'ask' (found {len(at)})")
        return errs
    n = len(lines)
    punch = [i for i, ln in enumerate(lines) if ln.get("beat") == "punchline"]
    for a, i in zip(asks, at):
        ln = lines[i]
        label = f"the {a['at']} ask (line {i + 1})"
        if ln.get("speaker") != "narrator":
            errs.append(f"{label} must be said by the narrator")
        if a["at"] == "end":
            if i != n - 1:
                errs.append(f"{label} must be the last line")
            if i == 0 or lines[i - 1].get("beat") != "punchline":
                errs.append(f"the line before {label} must have beat 'punchline'")
        else:
            if punch and i > punch[-1]:
                errs.append(f"{label} must come before the punchline")
            if i < 2:
                errs.append(f"{label} must come after the first two lines")
            elif not 0.2 <= i / max(1, n - 1) <= 0.75:
                errs.append(f"{label} must come between a fifth and three quarters of the way in (it is at "
                            f"{i / max(1, n - 1):.0%})")
        words = len((ln.get("text") or "").split())
        lo, hi = SEND_WORDS if a["kind"] == "send" else KEYWORD_WORDS
        if not lo <= words <= hi:
            errs.append(f"{label} has {words} words; it needs {lo} to {hi}")
        if a["kind"] == "keyword" and not _has_word(ln.get("text") or "", a["keyword"]):
            errs.append(f"{label} must say the keyword {a['keyword']} exactly")
    if not any(a["at"] == "end" for a in asks) and lines and lines[-1].get("beat") != "punchline":
        errs.append("the last line's beat must be 'punchline'")
    return errs


def judge_note(asks: list[dict] | None) -> str:
    """For the graders: the asks are the creator's choice, never something to fix."""
    if asks is None:
        return ""
    if not asks:
        return "\n\nThe creator chose no ask for this reel; don't ask for one.\n"
    said = "; ".join(f"{a['kind']} ask {'in the middle' if a['at'] == 'middle' else 'at the end'}"
                     + (f" (comment {a['keyword']})" if a["kind"] == "keyword" else "") for a in asks)
    return (f"\n\nThe creator chose this reel's asks: {said}. They are a choice, not a fault: judge only how well each "
            "is said, never remove, move or add one, and don't count them against the reel's own ask.\n")


# ------------------------------------------------------------------------------------------------ the picture


KEYWORD_CARD = {"english": "Comment {kw}", "hinglish": "Comment karo {kw}", "hindi": "कमेंट करें {kw}"}
SEND_CARD = {"english": "Send this to a friend", "hinglish": "Dost ko bhejo", "hindi": "दोस्त को भेजें"}  # no card given
ICONS = {"send": "➤", "keyword": "💬"}
MID_CARD_MAX_S = 3.5


def keyword_card(keyword: str, language: str | None) -> str:
    return KEYWORD_CARD.get(language or "", KEYWORD_CARD["english"]).format(kw=keyword)


def card_texts(asks: list[dict], send_card: str, language: str | None) -> list[dict]:
    """Each ask with its on-screen card text: a keyword ask's "Comment PHYSICS", a send ask's send card (the writer's,
    else a plain one in the reel's language)."""
    plain = SEND_CARD.get(language or "", SEND_CARD["english"])
    return [{**a, "card": keyword_card(a["keyword"], language) if a["kind"] == "keyword" else ((send_card or "").strip() or plain)}
            for a in asks]


def cards(part: dict, ordered: list[dict], duration: float, beat_of, read_seconds=None,
          until: float | None = None) -> list[dict]:
    """The asks' cards (`part["asks"]`, each with its `card` text): over its own line, a middle ask's for the line
    and long enough to read (at most MID_CARD_MAX_S s), an end ask's from its line to `until` (the outro) or the end.
    The ask lines are the part's lines with beat "cta", in order. `beat_of(part, scene, i)` reads a line's beat."""
    asks = [a for a in part.get("asks") or [] if a.get("card")]
    said = [ln for ln in ordered if beat_of(part, ln.get("scene"), ln.get("i")) == "cta"]
    end = until if until is not None else duration
    out = []
    for a, ln in zip(sorted(part.get("asks") or [], key=lambda a: PLACES.index(a["at"])), said):
        if not a.get("card") or a not in asks:
            continue
        start = float(ln["start"])
        if a["at"] == "end":
            stop = end
        else:
            need = read_seconds(a["card"]) if read_seconds else 2.0
            stop = min(max(float(ln["end"]), start + need), start + MID_CARD_MAX_S, end)
        if stop - start >= 0.5:
            out.append({"kind": "cta", "text": a["card"], "start": round(start, 3), "end": round(stop, 3),
                        "icon": ICONS[a["kind"]], "ask": a["kind"]})
    return out


def caption_line(asks: list[dict] | None) -> str:
    """The line a keyword ask adds to the Instagram caption and the pinned comment ("" without one)."""
    kw = [a for a in asks or [] if a.get("kind") == "keyword" and a.get("keyword")]
    return "" if not kw else f"💬 Comment {kw[0]['keyword']} → {kw[0]['gives']}"


def with_caption(text: str, asks: list[dict] | None, limit: int) -> str:
    """`text` with the keyword ask's line first (the caption's first line is what shows), cut to `limit`."""
    line = caption_line(asks)
    if not line or line in (text or ""):
        return text or ""
    rest = (text or "").strip()
    out = f"{line}\n{rest}" if rest else line
    return out[:limit]
