"""Read time for on-screen cards (decision 0039, principle 3: staging).

Every card but the hook stays up long enough to be read three times: `card_reads` readings of its words at
`card_read_wps` words a second, never less than `card_read_min_s` (rule storyboard.card-read-time; the rulebook's
settings override the defaults here). The hook card stays fast on purpose: the reel study's winning reels open fast.

Where it acts:
- `s5_plan.plan_cards`: a silent CTA card starts early enough to be read (at most from the last line's start);
- `voice`: the silence after the last line is long enough to read the "Follow for Part N" outro;
- `card_problems` lists the CTA, outro and HUD cards that are still too short (the storyboard shows them as advice:
  a spoken CTA card lasts as long as its line, and a HUD's numbers change on the script's item lines).
"""
from __future__ import annotations

import re

DEFAULTS: dict = {
    "card_read_wps": 4.0,       # words a second a viewer reads a short card (about 240 a minute)
    "card_reads": 3,            # how many times a card should be readable while it is up
    "card_read_min_s": 1.0,     # no card but the hook is up for less than this
}
SPLIT = re.compile(r"[\s/|·•,;:]+")


def _num(cfg: dict | None, key: str) -> float:
    return float((cfg or {}).get(key, DEFAULTS[key]))


def words(text: str) -> int:
    """The words of a card's text (any script: a word is a run with a letter or a digit, so Devanagari vowel signs
    stay inside their word; icons, arrows and punctuation don't count; "1/3" is two)."""
    return sum(1 for tok in SPLIT.split(str(text or "")) if any(ch.isalnum() for ch in tok))


def read_seconds(text: str, cfg: dict | None = None) -> float:
    """Seconds a card with this text should stay up: read `card_reads` times, at least `card_read_min_s`."""
    need = _num(cfg, "card_reads") * words(text) / max(0.1, _num(cfg, "card_read_wps"))
    return round(max(_num(cfg, "card_read_min_s"), need), 3)


def card_problems(cards: list[dict] | None, hud: dict | None = None, cfg: dict | None = None) -> list[dict]:
    """The CTA and outro cards, and the HUD's numbers, that are up for less than their read time:
    [{"kind", "text", "shown", "need"}] (seconds). The hook card is never listed."""
    out = []
    for c in cards or []:
        if c.get("kind") not in ("cta", "outro"):
            continue
        shown = float(c["end"]) - float(c["start"])
        need = read_seconds(c.get("text", ""), cfg)
        if shown + 0.05 < need:
            out.append({"kind": c["kind"], "text": c.get("text", ""), "shown": round(shown, 2), "need": need})
    if hud and hud.get("ticks"):
        # the counter is read whole when it first shows; after that only its number changes
        label = str(hud.get("label") or "")
        total = hud.get("total")
        ticks = [float(t) for t in hud["ticks"]]
        starts = [float(hud.get("start", 0.0))] + ticks
        stops = ticks + [float(hud.get("end", ticks[-1]))]
        for k, (t, nxt) in enumerate(zip(starts, stops)):
            text = f"{label} {k}/{total}".strip() if k == 0 else f"{k}/{total}"
            need = read_seconds(text, cfg)
            if nxt - t + 0.05 < need:
                out.append({"kind": "hud", "text": text, "shown": round(nxt - t, 2), "need": need})
    return out
