"""Shared pieces of the writers' room (decision 0024, docs/writers-room.md): where its files live, which model each
role uses, and how research, the model reel, takes and scripts are shown to Claude."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from reelgen.job import WORK
from reelgen.llm import LLM

DEFAULT_AUDIENCE = ("a 21-year-old engineering student in India who codes with AI tools (Claude, ChatGPT, Cursor), "
                    "scrolls Instagram Reels late at night and talks in Hinglish.")
ROLES = {   # role -> (model key, default model key, effort key, default effort)
    "research": ("room_model_research", "model_default", "room_research_effort", "medium"),
    "pick": ("room_model_pick", "model_default", "room_pick_effort", "low"),
    "write": ("room_model_write", "model_compose", "room_write_effort", "high"),
    "judge": ("room_model_judge", "model_compose", "room_judge_effort", "medium"),
}


def room_dir(story: str) -> Path:
    """work/<story>/room/ (a story id may be a nested path, e.g. the test set's `_bench/<run>/<input>`)."""
    d = WORK / story / "room"
    d.mkdir(parents=True, exist_ok=True)
    return d


def read(story: str, name: str) -> Any:
    p = room_dir(story) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def write(story: str, name: str, data: Any) -> Path:
    p = room_dir(story) / name
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def llm(cfg: dict, story: str) -> LLM:
    return LLM(cfg, room_dir(story) / "llm")


def model_for(cfg: dict, role: str) -> tuple[str, str]:
    """(model, effort) for a role: research | pick | write | judge."""
    mk, default_mk, ek, default_e = ROLES[role]
    model = cfg.get(mk) or (cfg.get("model_script") if role == "write" else None) or cfg[default_mk]
    return model, cfg.get(ek) or default_e


def audience(cfg: dict, inp: dict | None = None) -> str:
    return str((inp or {}).get("audience") or cfg.get("audience") or DEFAULT_AUDIENCE).strip()


def wave_text(inp: dict, takes: bool) -> str:
    """The note for a story that is one angle of a wave: how its opening is set (a test across the wave's reels) and
    the viewer's role it is built on. '' for every other story."""
    w = (inp or {}).get("wave")
    if not w:
        return ""
    kind = "a line of dialogue spoken inside the scene" if w.get("opening") == "dialogue" else "the narrator"
    where = ("all three takes open on" if takes
             else "the first line (`openings[0]` and the hook) opens on")
    role = (w.get("role") or "").strip()
    role_s = (f" It is built on a role many viewers have: {role}. Make that role matter to what happens." if role else "")
    return (f"\n**This story is one of a wave of stand-alone reels on one topic, and its opening is set as a test:** "
            f"{where} {kind}. The planned first line is: \"{w.get('opening_line', '')}\" (keep it, or write a better "
            f"line of the same kind, still in the skeleton's hook shape).{role_s}\n")


def template_mode(inp: dict | None) -> bool:
    """A story written on winning reels' skeletons (docs/templates.md): its input names templates or one template."""
    i = inp or {}
    return bool(i.get("templates") or i.get("template"))


def kind_text(kind: dict | None) -> str:
    k = kind or {}
    return f"{k.get('format', 'story')} ({k.get('production', 'animation')}, {k.get('language', 'hinglish')})"


def length_text(cfg: dict, length_s: int | None) -> str:
    if length_s:
        return f"{length_s} seconds (set by the creator)"
    return (f"as long as the story needs, from {cfg.get('length_auto_min_s', 20)} to "
            f"{cfg.get('length_auto_max_s', 120)} seconds; never padded, never squeezed")


MECHANICS = ("none", "spot_it", "pov_choice", "comments_decide", "guess")


def mechanic_text(cfg: dict, inp: dict | None, section: str) -> str:
    """The guidance of the story's mechanic (an interactive device, `inp["mechanic"]`) for a prompt: the placement in
    `section` (room_write.mechanic | room_direct.mechanic) of the active rule tied to that mechanic in the rulebook;
    "" for "none", an unknown mechanic, or a rulebook without it."""
    name = str((inp or {}).get("mechanic") or "none")
    if name == "none":
        return ""
    from reelgen import rulebook
    try:
        book = (cfg or {}).get("rulebook") or rulebook.current()
    except FileNotFoundError:
        return ""
    for r in rulebook.active(book, (cfg or {}).get("reel_kind")):
        if r.get("mechanic") == name:
            for p in r.get("placements") or []:
                if p.get("section") == section:
                    return str(p.get("text") or "").strip() + "\n\n"
    return ""


def research_text(r: dict | None) -> str:
    if not r:
        return "(no research)"
    out = []
    for title, key, fmt in (("Facts", "facts", lambda x: f"{x['fact']} (use: {x.get('use', '')}) [{x.get('source', '')}]"),
                            ("Real situations", "situations", lambda x: x["situation"]),
                            ("The audience's own words and in-jokes", "terms", lambda x: f"{x['term']}: {x['meaning']}"),
                            ("Risks to avoid", "risks", lambda x: x["risk"])):
        items = r.get(key) or []
        if items:
            out.append(f"{title}:\n" + "\n".join(f"- {fmt(x)}" for x in items))
    return "\n\n".join(out) or "(no research)"


def model_text(m: dict | None, words: bool = True) -> str:
    """The model reel as Claude reads it: what it is, its words (optional), its beats, how it is built, its payoff."""
    if not m:
        return "(no model reel)"
    head = (f"A {m.get('format', '')} reel in {m.get('language', '')}, {int(m.get('views') or 0):,} views, about "
            f"{float(m.get('duration') or 0):.0f} s. Why it is the model: {m.get('why', '')}")
    parts = [head]
    if words and m.get("transcript"):
        parts.append("Every word it says:\n" + m["transcript"])
    if m.get("beats"):
        parts.append("Its beats (seconds, role, what happens):\n" + "\n".join(
            f"- {float(b.get('t0', 0)):.1f}-{float(b.get('t1', 0)):.1f} {b.get('role', '')}: {b.get('what', '')}"
            for b in m["beats"]))
    if m.get("structure"):
        parts.append("How it is built: " + m["structure"])
    if m.get("payoff"):
        parts.append("Its payoff: " + m["payoff"])
    if m.get("notable"):
        parts.append("What makes it work:\n" + "\n".join(f"- {n}" for n in m["notable"]))
    return "\n\n".join(parts)


def chosen_take(takes: dict | None) -> dict:
    """The creator's chosen take (with their edit as its story), else the recommended one."""
    if not takes or not takes.get("takes"):
        raise ValueError("there are no takes yet")
    i = takes.get("chosen")
    i = i if isinstance(i, int) and 0 <= i < len(takes["takes"]) else int(takes.get("recommended") or 0)
    t = dict(takes["takes"][i])
    if (takes.get("edited") or "").strip():
        t["story"] = takes["edited"].strip()
    return t


def take_text(t: dict) -> str:
    out = (f"{t.get('title', '')}\n\n{t.get('story', '')}\n\nThe point: {t.get('point', '')}\n"
           f"What the viewer leaves with: {t.get('value', '')}\nWho they send it to: {t.get('send_to', '')}")
    if t.get("map"):
        out += f"\nThe skeleton it follows: {t['map']}"
    return out


def speaker_names(words: dict) -> dict[str, str]:
    names = {s["id"]: s.get("name") or s["id"] for s in words.get("speakers") or []}
    names.setdefault("narrator", "Narrator")
    return names


def lines_text(words: dict, beats: bool = False) -> str:
    """The script's lines, numbered from 1, as 'NAME: text' (with the beat in brackets when asked)."""
    names = speaker_names(words)
    out = []
    for n, ln in enumerate(words.get("lines") or [], 1):
        tag = f" [{ln['beat']}]" if beats and ln.get("beat") else ""
        out.append(f"{n}.{tag} {names.get(ln['speaker'], ln['speaker']).upper()}: {ln['text']}")
    return "\n".join(out)


def setting_text(words: dict) -> str:
    """'What you see' for the judges: an animated reel and who is in it."""
    who = "; ".join(f"{s.get('name') or s['id']}, {s.get('who', '')}".rstrip(", ") for s in words.get("speakers") or [])
    return f"an animated vertical reel. Who is in it: {who or 'a narrator'}."
