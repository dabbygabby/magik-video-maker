"""Where the analysts (docs/analysts.md) and the learnings pool meet the writers' room: the text the writer, the takes
and the director get, and the drafts the analysts grade. Every helper is safe to call without analyses (they return
"" or {}), and `analysts_on: false` switches all of it off."""
from __future__ import annotations

from pathlib import Path

from reelgen.room import common

WRITER_HEAD = "## How the template works, part by part (four analysts read it)\n\n"
LEARN_HEAD = "## What winning reels of this genre do (pooled, strongest first)\n\n"
PICTURE_HEAD = "## How the template's picture works (the picture analyst)\n\n"


def on(cfg: dict) -> bool:
    return bool((cfg or {}).get("analysts_on", True))


def genre_channel(inp: dict, t: dict | None = None) -> tuple[str, str | None]:
    kind = (inp or {}).get("kind") or {}
    genre = kind.get("genre") or (t or {}).get("genre") or ""
    channel = (inp or {}).get("channel") or kind.get("channel") or None
    return str(genre), channel


def analyses_of(tid: str | None, cfg: dict) -> dict:
    """The template's analyses ({} when off, unknown or never analysed)."""
    if not tid or not on(cfg):
        return {}
    try:
        from reelgen import analysts
        return analysts.load(tid) or {}
    except Exception:  # noqa: BLE001  (a template with no folder is simply not analysed)
        return {}


def analysis_text(tid: str | None, cfg: dict) -> str:
    a = analyses_of(tid, cfg)
    if not a:
        return ""
    from reelgen import analysts
    return analysts.writer_text(a)


def learnings_text(inp: dict, t: dict | None, cfg: dict) -> str:
    if not on(cfg):
        return ""
    genre, channel = genre_channel(inp, t)
    if not genre:
        return ""
    try:
        from reelgen import learnings
        return learnings.for_writer(genre, channel, cfg) or ""
    except Exception:  # noqa: BLE001
        return ""


def learnings_for_grader(inp: dict, t: dict | None, kind: str, cfg: dict) -> str:
    if not on(cfg):
        return ""
    genre, channel = genre_channel(inp, t)
    if not genre:
        return ""
    try:
        from reelgen import learnings
        return learnings.for_grader(genre, kind, channel, cfg) or ""
    except Exception:  # noqa: BLE001
        return ""


def writer_vars(inp: dict, t: dict, cfg: dict) -> dict:
    a, lr = analysis_text(t.get("id"), cfg), learnings_text(inp, t, cfg)
    return {"analysis": WRITER_HEAD + a if a else "", "learnings": LEARN_HEAD + lr if lr else ""}


def picture_note(tid: str | None, cfg: dict) -> str:
    comp = analyses_of(tid, cfg).get("composition")
    if not comp:
        return ""
    from reelgen import analysts
    return PICTURE_HEAD + analysts.writer_text({"composition": comp})


def story_text(story: str, tid: str | None) -> str:
    try:
        return common.take_text(common.chosen_take(common.read(story, "takes.json")))
    except Exception:  # noqa: BLE001
        return f"(template {tid})" if tid else "(no take)"


def draft_text(words: dict, t: dict | None) -> str:
    """The script as the analysts grade it: numbered lines with their beat and an estimated start second, then the
    openings, the hook card, the ask and the caption."""
    names = common.speaker_names(words)
    pace = float((t or {}).get("pace_wps") or 2.5) or 2.5
    out, seen = [], 0
    for n, ln in enumerate(words.get("lines") or [], 1):
        tag = f"[{ln['beat']}] " if ln.get("beat") else ""
        out.append(f"{n}. {tag}(~{seen / pace:.1f} s) {names.get(ln['speaker'], ln['speaker']).upper()}: {ln['text']}")
        seen += len(str(ln.get("text") or "").split())
    ops = words.get("openings") or []
    if ops:
        out += ["", "Openings:"] + [f"{i}. ({o.get('angle', '')}) {o.get('line', '')}" for i, o in enumerate(ops, 1)]
        out.append(f"Hook card: {ops[0].get('card') or '(none)'}")
    if words.get("send_line"):
        out.append(f"Send line: {words['send_line']}")
    if words.get("vote"):
        v = words["vote"]
        out.append("Vote: " + (v.get("question", "") if isinstance(v, dict) else str(v)))
    if words.get("caption"):
        out.append(f"Caption: {words['caption']}")
    return "\n".join(out)


def picture_text(script: dict) -> str:
    """What each line is shown over, from the built script: per scene its place, entry transition, who is on screen
    and sound; per line the speaker, the text and its delivery and picture."""
    out = []
    for part in script.get("parts") or []:
        if part.get("hook_text"):
            out.append(f"Hook card (on screen from frame 0): {part['hook_text']}")
        for k, sc in enumerate(part.get("scenes") or [], 1):
            sfx = "; ".join(f"line {f.get('line', 0) + 1}: {f.get('sound')}" for f in sc.get("sfx") or [])
            out.append(f"Scene {k}: {sc.get('place')} (in by {sc.get('transition_in')}); on screen: "
                       f"{', '.join(sc.get('characters') or []) or 'nobody'}; ambience: {sc.get('ambience') or '-'}; "
                       f"sounds: {sfx or '-'}")
            for j, ln in enumerate(sc.get("lines") or [], 1):
                out.append(f"  {j}. {str(ln.get('speaker', '')).upper()}: {ln.get('hinglish', '')} | delivery: "
                           f"{ln.get('delivery', '')} | picture: {ln.get('picture', '')}")
    return "\n".join(out)


def log_dir(story: str) -> Path:
    return common.room_dir(story) / "llm"
