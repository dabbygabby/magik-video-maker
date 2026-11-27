"""The Hooks step's five hooks per part: show them, choose the main one, edit one.

`hooks.json` keeps `variants` (five openings, one per angle) and `main` per part; the part's top-level hook fields
always equal the main variant, so the script, `apply_hooks` and every later step are unchanged. Choosing another main
or editing the main one re-applies the hooks to `script_before_hooks.json` and marks the later steps out of date.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from reelgen import language as lang
from reelgen.config import load_config
from reelgen.scriptgen import VARIANT_KEYS, hooks_check, variants_of, write_hooks
from reelgen.studio import stories
from reelgen.studio.schemas import HookLine, HookPart, HookVariant, HookVariantEdit, StoryHooks

STEP = "hooks"


def _files(story_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], Path]:
    raw = stories.load_raw(story_id)
    folder = stories.story_dir(story_id)
    hooks = stories.read_json(folder / "hooks.json")
    before = stories.read_json(folder / "script_before_hooks.json")
    if not isinstance(hooks, dict) or not isinstance(before, dict):
        raise ValueError("Write the hooks first")
    return raw, hooks, before, folder


def _part(hooks: dict[str, Any], part: int) -> dict[str, Any]:
    h = next((p for p in hooks["parts"] if p["part"] == part), None)
    if h is None:
        raise KeyError(f"part {part}")
    return h


def hooks_view(story_id: str) -> StoryHooks:
    raw, hooks, _, folder = _files(story_id)
    script = stories.read_json(folder / "script.json") or {}
    advice = [a for a in script.get("hooks_advice") or [] if isinstance(a, dict)]
    parts = []
    for h in hooks["parts"]:
        main = h.get("main", 0)
        variants = [HookVariant(
            index=i, angle=v.get("angle") or "", hook_text=v.get("hook_text", ""), why=v.get("why", ""),
            opening=[HookLine(speaker=ln["speaker"], hinglish=ln["hinglish"]) for ln in v.get("opening") or []],
            advice=[a["problem"] for a in advice if a.get("part") == h["part"] and a.get("variant", i if main == i else None) == i])
            for i, v in enumerate(variants_of(h))]
        parts.append(HookPart(part=h["part"], main=main, claude_main=h.get("claude_main", main), variants=variants))
    return StoryHooks(parts=parts)


def _reapply(raw: dict[str, Any], hooks: dict[str, Any], before: dict[str, Any], folder: Path) -> None:
    """Write the hooks as they now stand and mark the steps after Hooks out of date."""
    cfg = stories.story_cfg(load_config(), raw)
    bible = stories.read_json(stories.abs_path(raw["bible"])) or {}
    check = hooks_check(before, {c["id"] for c in bible.get("characters") or []}, cfg, lang.normalise(raw.get("language")))
    check(hooks)   # every variant still obeys the rules (raises ValueError with the problems)
    write_hooks(folder, before, hooks, check.advice, cfg)
    later = stories.STEPS[stories.STEPS.index(STEP) + 1:]
    stories.update_raw(raw["id"], lambda fresh: stories.mark_stale(fresh, later))


def _guard(raw: dict[str, Any]) -> None:
    running = [n for n in stories.STEPS if raw["steps"][n]["status"] == "running"]
    if running:
        raise stories.Conflict(f"{stories.STEP_LABELS[running[0]]} is still running")


def set_main(story_id: str, part: int, index: int) -> StoryHooks:
    raw, hooks, before, folder = _files(story_id)
    _guard(raw)
    h = _part(hooks, part)
    if not 0 <= index < len(variants_of(h)):
        raise ValueError(f"Part {part} has no hook {index}")
    if h.get("variants"):
        h["main"] = index
        _reapply(raw, hooks, before, folder)
    return hooks_view(story_id)


def edit_variant(story_id: str, part: int, index: int, edit: HookVariantEdit) -> StoryHooks:
    raw, hooks, before, folder = _files(story_id)
    _guard(raw)
    h = _part(hooks, part)
    vs = variants_of(h)
    if not 0 <= index < len(vs):
        raise ValueError(f"Part {part} has no hook {index}")
    v = vs[index]
    if edit.opening is not None:
        old = v.get("opening") or []
        if not edit.opening:
            raise ValueError("The opening needs at least one line")
        v["opening"] = [dict(old[i] if i < len(old) else old[-1] if old else {"speaker": "narrator", "devanagari": "क", "delivery": "", "picture": ""},
                             hinglish=ln.hinglish.strip(), **({"devanagari": ln.devanagari.strip()} if ln.devanagari else {}))
                        for i, ln in enumerate(edit.opening)]
    if edit.hook_text is not None:
        v["hook_text"] = edit.hook_text.strip()
    if not h.get("variants"):   # an old hooks.json: the one hook is the part's top-level fields
        h.update({k: v[k] for k in VARIANT_KEYS})
    elif index == h.get("main", 0):
        h.update({k: v[k] for k in VARIANT_KEYS})
    if index == h.get("main", 0):
        _reapply(raw, hooks, before, folder)
    else:   # a hook that isn't posted yet: validate it against the same rules, then save it
        cfg = stories.story_cfg(load_config(), raw)
        bible = stories.read_json(stories.abs_path(raw["bible"])) or {}
        check = hooks_check(before, {c["id"] for c in bible.get("characters") or []}, cfg, lang.normalise(raw.get("language")))
        check(hooks)
        script = stories.read_json(folder / "script.json") or {}
        script["hooks_advice"] = list(check.advice)
        stories.write_json(folder / "script.json", script)
        stories.write_json(folder / "hooks.json", hooks)
    return hooks_view(story_id)
