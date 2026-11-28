"""Read and edit views of a story: transcript sources, the story bible (with character swaps) and the script."""
from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from reelgen.config import load_config
from reelgen.scriptgen import check_story_rules, part_words, script_limits, strengths_of, to_markdown, word_budget
from reelgen.studio import library, stories
from reelgen.studio.schemas import (
    BibleCharacter,
    BibleSetting,
    LineEdit,
    ScriptLine,
    ScriptPart,
    ScriptPlan,
    ScriptScene,
    SourceFile,
    StoryBible,
    StoryScript,
    UploadTranscriptRequest,
)
from reelgen.transcript import load_transcript

SOURCE_SUFFIXES = (".srt", ".vtt", ".json")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
WORDS_PER_SECOND = 2.3   # Bunty at voice_tempo 1.1: 40 s parts measured 2.05-2.4 words/s (2026-11-20)
# Who they are on screen comes from the library character; their part in the plot (`role`) stays the story's.
SWAP_FIELDS = ("name", "age", "look", "outfit", "accessories", "palette", "personality", "acting_notes", "gestures",
               "signature", "stance")
POLISHED = ("review", "approved", "stale")


# ------------------------------------------------------------------------------------------------- sources


def _source_file(path: Path) -> SourceFile:
    info = path.stat()
    video = next((p for p in sorted(stories.INPUT.glob("*.mp4")) if p.name.startswith(path.stem)), None)
    return SourceFile(path=stories.rel_path(path), name=path.name, size=info.st_size,
                      modified=datetime.fromtimestamp(info.st_mtime).isoformat(timespec="seconds"),
                      video=stories.rel_path(video) if video else None)


def list_sources() -> list[SourceFile]:
    files = [p for p in stories.INPUT.glob("*") if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES] \
        if stories.INPUT.exists() else []
    return [_source_file(p) for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)]


def _free_name(name: str) -> str:
    path = Path(name)
    cand, n = name, 2
    while (stories.INPUT / cand).exists():
        cand = f"{path.stem}-{n}{path.suffix}"
        n += 1
    return cand


def upload_source(req: UploadTranscriptRequest) -> SourceFile:
    name = re.sub(r"[^\w.\- ]", "_", Path(req.filename.replace("\\", "/")).name).strip(" .")
    suffix = Path(name).suffix.lower()
    if not name or suffix not in SOURCE_SUFFIXES:
        raise ValueError("The file must be a .srt, .vtt or .json transcript")
    data = req.content.encode("utf-8")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("The file is larger than 2 MB")
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / f"upload{suffix}"
        probe.write_bytes(data)
        try:
            load_transcript(probe)
        except (ValueError, OSError) as exc:
            raise ValueError(f"That file isn't a transcript we can read: {exc}") from exc
    stories.INPUT.mkdir(parents=True, exist_ok=True)
    target = stories.INPUT / _free_name(name)
    with open(target, "xb") as fh:
        fh.write(data)
    return _source_file(target)


# ---------------------------------------------------------------------------------------------------- bible


def _bible_file(story_id: str) -> tuple[dict[str, Any], Path]:
    raw = stories.load_raw(story_id)
    path = stories.abs_path(raw["bible"])
    bible = stories.read_json(path)
    if not isinstance(bible, dict):
        raise KeyError(f"{story_id} has no story bible yet")
    return bible, path


def _preview(char: dict[str, Any], bible_dir: Path) -> str | None:
    """The swapped-in library character's drawing, else the story's own drawing (served from /files/work)."""
    if char.get("library_id"):
        try:
            return library.get_item("cast", char["library_id"]).preview
        except KeyError:
            pass
    svg = char.get("svg")
    if isinstance(svg, str) and svg and (bible_dir / svg).is_file():
        try:
            return f"/files/work/{(bible_dir / svg).relative_to(stories.WORK).as_posix()}"
        except ValueError:
            return None
    return None


def _bible_view(bible: dict[str, Any], bible_dir: Path) -> StoryBible:
    story = bible.get("story") or {}
    chars = [BibleCharacter(
        id=c["id"], name=c.get("name", ""), role=c.get("role", ""), age=str(c.get("age", "")), look=c.get("look", ""),
        outfit=c.get("outfit", ""), palette=list((c.get("palette") or {}).values()),
        personality=c.get("personality", ""), library_id=c.get("library_id"), preview=_preview(c, bible_dir))
        for c in bible.get("characters") or []]
    sets = [BibleSetting(id=s["id"], name=s.get("name", ""), description=s.get("description", ""))
            for s in bible.get("settings") or []]
    return StoryBible(title=story.get("title", ""), logline=story.get("logline", ""), genre=story.get("genre", ""),
                      mood=story.get("mood", ""), characters=chars, settings=sets)


def get_bible(story_id: str) -> StoryBible:
    bible, path = _bible_file(story_id)
    return _bible_view(bible, path.parent)


def swap_character(story_id: str, character_id: str, library_id: str) -> StoryBible:
    bible, path = _bible_file(story_id)
    char = next((c for c in bible.get("characters") or [] if c.get("id") == character_id), None)
    if char is None:
        raise KeyError(f"character {character_id}")
    raw = stories.load_raw(story_id)
    item = library.get_item("cast", library_id)
    if item.look != raw["look"]:
        raise ValueError(f"{item.name} is drawn in the {item.look} look; this story uses {raw['look']}")
    spec = stories.read_json(library.LIB / "cast" / library_id / "spec.json")
    if not isinstance(spec, dict):
        raise ValueError(f"{item.name} has no character sheet to copy from")
    char.update({k: spec[k] for k in SWAP_FIELDS if k in spec})
    char["library_id"] = library_id
    stories.write_json(path, bible)
    def stale(fresh: dict[str, Any]) -> bool | None:
        if fresh["steps"]["script"]["status"] == "not_started":
            return False
        stories.mark_stale(fresh, ["script", "hooks"])
        return None
    stories.update_raw(story_id, stale)
    return _bible_view(bible, path.parent)


# ---------------------------------------------------------------------------------------------------- script


def _script_file(story_id: str) -> tuple[dict[str, Any], Path]:
    stories.load_raw(story_id)
    path = stories.story_dir(story_id) / "script.json"
    script = stories.read_json(path)
    if not isinstance(script, dict):
        raise KeyError(f"{story_id} has no script yet")
    return script, path


def _length_check(words: int, wmin: int, wmax: int) -> str | None:
    seconds = round(words / WORDS_PER_SECOND)
    if words > wmax:
        return f"Too long: {words} words, about {seconds} s; aim for {wmin}-{wmax}"
    if words < wmin:
        return f"Too short: {words} words, about {seconds} s; aim for {wmin}-{wmax}"
    return None


def _before_lines(story_id: str, raw: dict[str, Any]) -> dict[tuple, str]:
    if (raw["steps"].get("polish") or {}).get("status") not in POLISHED:   # stories made before polish left the flow
        return {}
    old = stories.read_json(stories.story_dir(story_id) / "script_before_flow.json") or {}
    return {(p["part"], sc["id"], i): ln["hinglish"] for p in old.get("parts") or []
            for sc in p["scenes"] for i, ln in enumerate(sc["lines"])}


def _part_view(part: dict[str, Any], cfg: dict, before: dict[tuple, str], language: str = "hinglish",
               source: str = "") -> ScriptPart:
    from reelgen import story_length as sl
    words = part_words(part)
    lim = script_limits(cfg, language, source)(part)         # this part's own length (decision 0023)
    checks = check_story_rules(part, int(cfg.get("turn_max_gap_words", 22)), int(cfg.get("proof_by_words", 12)),
                               language, strengths_of(cfg), lim["speech"])
    wmin, wmax_script = lim["wmin"], lim["wmax"]
    cap = sl.scale(cfg, lim["seconds"]).get("part_words_max")
    wmax = int(cap or wmax_script) if part.get("cta_text") else wmax_script
    length = _length_check(words, wmin, wmax)
    hud = part.get("hud") or {}
    scenes = []
    for sc in part["scenes"]:
        lines = [ScriptLine(
            index=i, beat=ln.get("beat") or "", speaker=ln["speaker"], hinglish=ln["hinglish"],
            devanagari=ln.get("devanagari", ""), delivery=ln.get("delivery", ""), picture=ln.get("picture", ""),
            before=(old if (old := before.get((part["part"], sc["id"], i))) not in (None, ln["hinglish"]) else None))
            for i, ln in enumerate(sc["lines"])]
        scenes.append(ScriptScene(id=sc["id"], place=sc.get("place", ""), characters=sc.get("characters") or [],
                                  lines=lines))
    return ScriptPart(
        part=part["part"], title=part.get("title", ""), hook_text=part.get("hook_text"), cta_text=part.get("cta_text"),
        cta_kind=part.get("cta_kind"), send_to=part.get("send_to", ""), send_reason=part.get("send_reason", ""),
        takeaway=part.get("takeaway", ""),
        hud={"label": hud.get("label", ""), "total": hud["total"]} if (hud.get("total") or 0) > 0 else None,
        cliffhanger=part.get("cliffhanger", ""), words=words, seconds=round(words / WORDS_PER_SECOND),
        target_seconds=part.get("seconds") if isinstance(part.get("seconds"), int) else None,
        seconds_why=part.get("seconds_why", ""),
        plan=ScriptPlan(**{k: v for k, v in part["plan"].items() if k in ("promise", "value", "pull", "rehooks")})
        if isinstance(part.get("plan"), dict) else None,
        checks=checks + ([length] if length else []), scenes=scenes)


def _source_numbers_text(raw: dict[str, Any]) -> str:
    """The story's source (transcript or brief) and its outline: their numbers are never counted as invented."""
    from reelgen.transcript import load_transcript
    from reelgen.studio import story_outline
    try:
        text = " ".join(s["text"] for s in load_transcript(stories.abs_path((raw.get("source") or {}).get("transcript"))))
    except (TypeError, ValueError, OSError):
        text = ""
    return text + " " + (story_outline.outline_text(raw["id"]) or "")


def _room_part(part: ScriptPart, script: dict[str, Any]) -> ScriptPart:
    """A writers' room script (decision 0024) isn't held to the classic writer's rule checks (turn chain, proof
    position, word budget): its judges read it instead, and the Script step shows them."""
    return part.model_copy(update={"checks": []}) if isinstance(script.get("room"), dict) else part


def _script_view(story_id: str, script: dict[str, Any]) -> StoryScript:
    raw = stories.load_raw(story_id)
    cfg = stories.story_cfg(load_config(), raw)
    before = _before_lines(story_id, raw)
    return StoryScript(title=script.get("title", ""), logline=script.get("logline", ""),
                       parts=[_room_part(_part_view(p, cfg, before, raw.get("language") or "hinglish",
                                                    _source_numbers_text(raw)), script)
                              for p in script.get("parts") or []],
                       editor=script.get("editor") if isinstance(script.get("editor"), dict) else None,
                       advice=[a for a in script.get("advice") or [] if isinstance(a, dict)] or None,
                       rulebook_version=script.get("rulebook_version"),
                       hooks_rulebook_version=script.get("hooks_rulebook_version"))


def get_script(story_id: str) -> StoryScript:
    return _script_view(story_id, _script_file(story_id)[0])


def edit_line(story_id: str, edit: LineEdit) -> StoryScript:
    script, path = _script_file(story_id)
    hinglish, devanagari = edit.hinglish.strip(), edit.devanagari.strip()
    if not hinglish or not devanagari:
        raise ValueError("The Hinglish and Devanagari wording can't be empty")
    part = next((p for p in script["parts"] if p["part"] == edit.part), None)
    scene = next((s for s in part["scenes"] if s["id"] == edit.scene), None) if part else None
    if scene is None or not 0 <= edit.line < len(scene["lines"]):
        raise KeyError(f"part {edit.part} scene {edit.scene} line {edit.line}")
    line = scene["lines"][edit.line]
    line.update(hinglish=hinglish, devanagari=devanagari)
    if edit.delivery is not None:
        line["delivery"] = edit.delivery.strip()
    if edit.beat is not None:
        line["beat"] = edit.beat.strip()
    if scene is part["scenes"][0] and edit.line == 0:
        part["hook"] = hinglish
    stories.write_json(path, script)
    (path.parent / "script.md").write_text(to_markdown(script), encoding="utf-8")
    return _script_view(story_id, script)
