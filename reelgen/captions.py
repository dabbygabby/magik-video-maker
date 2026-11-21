"""Caption grouping: word timings -> short on-screen groups (1-4 words), one visible at a time."""
from __future__ import annotations

SENTENCE_END = (".", "?", "!", "।", "॥", "…")
_STRIP = ".,।॥"


def display_text(words: list[str]) -> str:
    """Join with spaces; drop trailing . , । ॥ from each word (keep ? and !)."""
    out = []
    for w in words:
        w = w.strip().rstrip(_STRIP).rstrip()
        if w:
            out.append(w)
    return " ".join(out)


def group_kwargs(cfg: dict | None) -> dict:
    """The rulebook's `caption_*` chunking settings (today's values when the config has none)."""
    from reelgen import kitsettings as ks
    return {"max_words": ks.get(cfg, "caption_max_words"), "max_chars": ks.get(cfg, "caption_max_chars"),
            "pause": ks.get(cfg, "caption_pause"), "hold": ks.get(cfg, "caption_hold"),
            "min_dur": ks.get(cfg, "caption_min_dur"), "comma_min_words": ks.get(cfg, "caption_comma_min_words")}


def group_captions(words: list[dict], max_words: int = 4, max_chars: int = 18, pause: float = 0.15,
                   hold: float = 0.25, min_dur: float = 0.35, comma_min_words: int = 2) -> list[dict]:
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur:
            prev = cur[-1]
            ptxt = prev["w"].rstrip()
            new_group = (
                len(cur) >= max_words
                or len(display_text([x["w"] for x in cur] + [w["w"]])) > max_chars
                or w["start"] - prev["end"] >= pause
                or ptxt.endswith(SENTENCE_END)
                or (ptxt.endswith(",") and len(cur) >= comma_min_words)
            )
            if new_group:
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)

    out = []
    for i, g in enumerate(groups):
        start = g[0]["start"]
        nxt = groups[i + 1][0]["start"] if i + 1 < len(groups) else None
        end = max(g[-1]["end"] + hold, start + min_dur)
        if nxt is not None:
            end = min(end, nxt)
        out.append({
            "id": f"cap-{i}",
            "text": display_text([x["w"] for x in g]),
            "words": g,
            "start": round(start, 3),
            "end": round(end, 3),
        })
    return out
