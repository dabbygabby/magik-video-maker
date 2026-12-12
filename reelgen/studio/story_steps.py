"""The story steps the worker runs: bible, script, hooks and polish (thin calls into the existing stages), and the
cast and kit drawing steps (story_design)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from reelgen import library_reuse, look_drawing, rulebook, story_length, styles
from reelgen.job import StageError
from reelgen.llm import LLM
from reelgen.scriptgen import make_script, polish_flow, punch_up
from reelgen.stages.s4_bible import BIBLE_SCHEMA, _mmss, _transcript_text, validate_bible
from reelgen.studio import (library, stories, story_animation, story_audio, story_design, story_outline, story_retention,
                            story_reuse, story_room, story_storyboard)
from reelgen.transcript import load_transcript

Step = Callable[[str], None]

FRESH_CHAIN = ("script_before_hooks.json", "hooks.json", "script_before_flow.json")
DRAWING_KEYS = ("svg", "rig", "poses", "views", "design_notes")   # what the cast and kit steps add to a character
PART_TEXT_WORDS = 150


def _one_line(exc: Exception) -> str:
    text = str(exc) if isinstance(exc, StageError) else f"{type(exc).__name__}: {exc}"
    return " ".join(text.split())


def _bible_path(raw: dict[str, Any]) -> Path:
    return stories.abs_path(raw["bible"])


def _source_path(raw: dict[str, Any]) -> Path:
    return stories.abs_path(raw["source"]["transcript"])


def _rel(path: Path) -> Path:
    """Repo-relative, so script.json records `input/x.srt` like the CLI does (workers run with cwd = repo root)."""
    return Path(stories.rel_path(path))


def _remove(story_id: str, names: tuple[str, ...]) -> None:
    for name in names:
        (stories.story_dir(story_id) / name).unlink(missing_ok=True)


def _read(story_id: str, name: str) -> Any:
    return stories.read_json(stories.story_dir(story_id) / name)


def _previous(raw: dict[str, Any], step: str) -> Any:
    """The version a redo-with-a-note changes: what this step itself last produced, with the creator's edits."""
    story_id = raw["id"]
    if step == "bible":   # the text Claude wrote, without the drawings added later
        bible = stories.read_json(_bible_path(raw))
        if isinstance(bible, dict):
            bible = {**{k: v for k, v in bible.items() if k not in ("props", "previews")},
                     "characters": [{k: v for k, v in c.items() if k not in ("library_id", *DRAWING_KEYS)}
                                    for c in bible.get("characters") or []],
                     "settings": [{k: v for k, v in st.items() if k != "angles"} for st in bible.get("settings") or []]}
        return bible
    if step == "script":
        return _read(story_id, "script_before_hooks.json") or _read(story_id, "script.json")
    if step == "hooks":
        return _read(story_id, "hooks.json")
    if step == "polish" and (stories.story_dir(story_id) / "script_before_flow.json").exists():
        script = _read(story_id, "script.json")   # the polished lines, in the shape the polish call returns
        return {"parts": [{"part": p["part"], "scenes": [
            {"id": sc["id"], "lines": [{k: ln.get(k, "") for k in ("hinglish", "devanagari", "delivery")}
                                       for ln in sc["lines"]]} for sc in p["scenes"]]}
            for p in script["parts"]]} if isinstance(script, dict) else None
    return None


def _carry_over(old: dict[str, Any] | None, new: dict[str, Any]) -> None:
    """After a redo with a note, what Claude kept as it was keeps its extras: a character with the same id, name and
    look keeps its library link and drawings, a place with the same description keeps its set angles."""
    if not old:
        return
    olds = {c.get("id"): c for c in old.get("characters") or []}
    for c in new.get("characters") or []:
        prev = olds.get(c.get("id"))
        if prev and prev.get("name") == c.get("name") and prev.get("look") == c.get("look"):
            c.update({k: prev[k] for k in ("library_id", *DRAWING_KEYS) if k in prev})
    old_sets = {st.get("id"): st for st in old.get("settings") or []}
    for st in new.get("settings") or []:
        prev = old_sets.get(st.get("id"))
        if prev and prev.get("angles") and prev.get("description") == st.get("description"):
            st["angles"] = prev["angles"]
    for key in ("props", "previews"):
        if old.get(key):
            new.setdefault(key, old[key])


def _run_bible(raw: dict[str, Any], cfg: dict, note: str | None) -> None:
    story_id = raw["id"]
    old = stories.read_json(_bible_path(raw)) if note else None
    segs = load_transcript(_source_path(raw))
    title = raw.get("title") or _source_path(raw).stem
    first_words = " ".join(" ".join(s["text"] for s in segs).split()[:PART_TEXT_WORDS])
    transcript = _transcript_text(segs)
    if story_room.is_room(raw):          # the cast comes from the take the creator chose (decision 0024)
        transcript = story_room.bible_source(story_id, transcript)
        first_words = story_room.chosen_take(story_id).get("story", first_words)
    if raw.get("cast_from"):             # an earlier story's cast and sets, drawings and all (decision 0025)
        story_reuse.reuse_bible(raw, cfg, transcript, note, _previous(raw, "bible") if note else None)
        _name_story(raw)
        return
    llm = LLM(look_drawing.apply(cfg, raw.get("look")), stories.story_dir(story_id) / "llm")
    bible = llm.ask("s4_bible", {
        "house_style": styles.section(raw["look"], "House style"), "title": title,
        "transcript": transcript, "part_label": "the whole story", "part_start": "00:00",
        "part_end": _mmss(segs[-1]["end"]), "part_text": first_words,
    }, schema=BIBLE_SCHEMA, model=cfg.get("model_bible", cfg["model_compose"]), effort="high", max_tokens=32000,
        validate=validate_bible, retries=1, note=note, previous=_previous(raw, "bible") if note else None)
    bible.setdefault("style", {})["direction"] = raw["look"]
    _carry_over(old if isinstance(old, dict) else None, bible)
    target = _bible_path(raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    stories.write_json(target, bible)
    redo = isinstance(old, dict) and any(c.get("svg") or c.get("library_id") for c in old.get("characters") or [])
    if not redo:        # a new cast: reuse library drawings that truly fit (never fails the step)
        library_reuse.reuse(story_id, cfg)
    _name_story(raw)


def _name_story(raw: dict[str, Any]) -> None:
    """A story made without a title is named by its bible."""
    if raw.get("title"):
        return
    bible = stories.read_json(_bible_path(raw)) or {}

    def name(fresh: dict[str, Any]) -> bool | None:
        if fresh.get("title"):        # named meanwhile: keep it
            return False
        fresh["title"] = (bible.get("story") or {}).get("title", "")
        return None
    stories.update_raw(raw["id"], name)


def _run_script(raw: dict[str, Any], cfg: dict, note: str | None) -> None:
    previous = _previous(raw, "script") if note else None   # read before the chain's files are cleared
    _remove(raw["id"], FRESH_CHAIN)
    source = _rel(_source_path(raw))
    text = story_outline.outline_text(raw["id"])         # a brief's chosen outline is the story to adapt
    if text:
        f = stories.story_dir(raw["id"]) / "outline_source.json"
        stories.write_json(f, {"segments": [{"start": 0.0, "duration": 60.0, "text": text}]})
        source = _rel(f)
    make_script(source, _rel(_bible_path(raw)), raw["id"], cfg, raw["parts"], note, previous=previous,
                language=raw.get("language") or "hinglish")


def _run_hooks(raw: dict[str, Any], cfg: dict, note: str | None) -> None:
    _remove(raw["id"], ("script_before_flow.json",))
    punch_up(raw["id"], _rel(_bible_path(raw)), cfg, note, previous=_previous(raw, "hooks") if note else None,
             language=raw.get("language") or "hinglish")


def _run_polish(raw: dict[str, Any], cfg: dict, note: str | None) -> None:
    polish_flow(raw["id"], _rel(_bible_path(raw)), cfg, note, previous=_previous(raw, "polish") if note else None)


RUNNERS = {"story_bible": _run_bible, "story_script": _run_script, "story_hooks": _run_hooks,
           "story_polish": _run_polish}
# (raw, cfg, note, item, step_cb): they report their own progress and can redo one piece (a picture, a scene, the mix)
PIECE_RUNNERS = {"story_outline": story_outline.run_outline, "story_cast": story_design.run_cast, "story_kit": story_design.run_kit,
                 "story_voices": story_audio.run_voices, "story_retention": story_retention.run_retention,
                 "story_sound": story_audio.run_sound, "story_storyboard": story_storyboard.run_storyboard,
                 "story_animate": story_animation.run_animation}
ACTIONS = (*RUNNERS, *PIECE_RUNNERS)


def _room_hooks(raw: dict[str, Any], cfg: dict, note: str | None, item: dict | None, step: Step) -> None:
    """A room story's openings come with its words: the Hooks step only lets the creator pick the main one."""
    if not (stories.story_dir(raw["id"]) / "hooks.json").is_file():
        raise ValueError("Write the script first: its five openings are the hooks")
    if note:
        step("A note on the hooks is a note on the words: redo the Script step with it")


ROOM_RUNNERS = {"story_outline": story_room.run_story, "story_script": story_room.run_script,
                "story_hooks": _room_hooks}


LENGTH_NOTE_ACTIONS = ("story_script", "story_hooks")


def _apply_note_length(raw: dict[str, Any], step: str, note: str | None) -> dict[str, Any]:
    """A redo note that names a length ("make it 60 seconds") sets the story's length first; the other steps made
    from the script go out of date, the step being run does not. Changed on the record as it is now (under the
    lock), not on the copy loaded when the step started; returns the record to go on with."""
    length = story_length.length_from_note(note)
    if length is None:
        return raw

    def change(fresh: dict[str, Any]) -> bool | None:
        if length == stories.story_length(fresh) and not fresh.get("length_auto"):
            return False
        fresh["length_s"], fresh["length_auto"] = length, False   # a length in the note is the creator's override
        stories.mark_stale(fresh, [s for s in stories.LANGUAGE_STEPS if s != step])
        return None
    return stories.update_raw(raw["id"], change)


def run_story_step(task: dict, cfg: dict, step_cb: Step) -> dict[str, Any]:
    """Run one step for the worker: set it to review on success, to failed (and re-raise) on error."""
    action = task["action"]
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    step = action.removeprefix("story_")
    params = task["params"]
    story_id, note, item = params["story"], params.get("note"), params.get("item")
    try:
        raw = stories.load_raw(story_id)
        if action in LENGTH_NOTE_ACTIONS:
            raw = _apply_note_length(raw, step, note)
        cfg = stories.story_cfg(cfg, raw)   # this story's rules and numbers, scaled to its length (decision 0022)
        if story_room.is_room(raw) and action in ROOM_RUNNERS:   # the writers' room (decision 0024)
            ROOM_RUNNERS[action](raw, cfg, note, item, step_cb)
        elif action in PIECE_RUNNERS:
            PIECE_RUNNERS[action](raw, cfg, note, item, step_cb)
        else:
            step_cb("Asking Claude")
            RUNNERS[action](raw, cfg, note)
    except Exception as exc:
        stories.set_step(story_id, step, "failed", error=_one_line(exc))
        raise
    stories.set_step(story_id, step, "review")
    if action in PIECE_RUNNERS:   # new drawings, voices and sounds show up in the library with this story's usage
        try:
            library.harvest()
        except Exception as exc:  # noqa: BLE001 - the drawings are made; a library refresh can be retried
            print(f"library harvest after {action} failed: {exc}", flush=True)
    return {"kind": "story", "id": story_id, "step": step}
