"""Studio stories: records in `work/<id>/story.json`, the step state machine, and terminal-made stories.

A story is made step by step (source, bible, script, hooks, the optional retention check, cast drawings, sets and
props, storyboard, voices, sound, animation); each step runs in a worker and waits for the creator's approval. Stories made with the CLI (a `work/<x>/script.json` without a story.json) are synthesized on
read and "adopted" (their story.json written) by the first write.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from reelgen import asks, camera_height, channels, camera_playbook, look_drawing, look_motion, rulebook, styles, voice_pace
from reelgen import story_length as sl
from reelgen.config import ROOT
from reelgen.studio import tasks
from reelgen.studio.schemas import (
    CreateStoryRequest,
    StepState,
    Story,
    StorySource,
    StorySummary,
    Task,
)
from reelgen.transcript import load_transcript

WORK = ROOT / "work"
INPUT = ROOT / "input"


def archive_dir() -> Path:
    """Where the words of stories removed from the studio are kept (`library/archive/stories/<folder>/`: story file,
    script, shot plan, bible and drawings). Their videos, frames and voices were deleted to free disk space
    (28 Nov 2026); a removed story is not listed and cannot be opened, but what was already told is still known."""
    return WORK.parent / "library" / "archive" / "stories"

# the retention check comes before Voices: its rewrites only edit text, so no voice is made twice
# the creator's order (2026-11-20): the script work and its retention check first, then the pictures, the storyboard
# (on estimated timing; re-timed when the voice exists), the voice, the sound and the animation. Polish left the
# flow (its code stays: reelgen polish).
STEPS = ["source", "bible", "outline", "script", "hooks", "retention", "cast", "kit", "storyboard", "voices", "sound", "animate"]
# The writers' room (decision 0024) writes the story first and makes the cast from it: Story (key "outline") before Bible
ROOM_STEPS = ["source", "outline", "bible", *STEPS[3:]]


def order(raw: dict[str, Any]) -> list[str]:
    """This story's steps in the order they run."""
    return ROOM_STEPS if raw.get("writer") == "room" else STEPS
STEP_LABELS = {"source": "Source", "bible": "Story bible", "outline": "Story", "script": "Script", "hooks": "Hooks and CTA",
               "cast": "Cast drawings", "kit": "Sets and props", "voices": "Voices",
               "retention": "Retention check", "sound": "Sound", "storyboard": "Storyboard",
               "animate": "Animation"}
NOT_USED = "Not used: the writers' room's judges read the script"   # approved, never stale, no gate
OPTIONAL_STEPS = ("retention",)   # can be skipped: marked approved without running
CHECK_ONLY = ("retention",)       # running it without an item only reads, so later steps stay as they are
# later steps a step's changes can't affect: retention rewrites change wording, never the drawings; a new storyboard
# never changes the voices (they are read from the script's words, and the storyboard is planned on their timing), so
# redoing shots leaves them approved (Do Maa, 29 Nov: every shot redo asked for the voices again). The sound mix does
# follow the cuts, so it still goes stale.
UNAFFECTED = {"retention": {"cast", "kit"}, "storyboard": {"voices"}}
# steps that can redo one piece (RunStepRequest.item): a picture, a scene's voice, the mix
ITEM_KINDS = {"cast": ("character",), "kit": ("view", "pose", "prop", "angle"), "voices": ("scene",),
              "retention": ("fixes",), "sound": ("mix",), "storyboard": ("shot", "part"),
              "animate": ("shot", "part")}
ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
MAX_ID = 40
BRIEF_MIN, BRIEF_MAX = 40, 20000
EXCERPT_CHARS = 1200
SEGMENT_WORDS = 25
WORDS_PER_SECOND = 2.5
DEFAULT_LOOK = "dark_storybook"


class Conflict(Exception):
    """The action isn't allowed in the story's current state (HTTP 409)."""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def abs_path(rel: str) -> Path:
    path = Path(rel)
    return path if path.is_absolute() else ROOT / path


def rel_path(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(ROOT).resolve()))
    except ValueError:
        return str(path)


def story_dir(story_id: str) -> Path:
    return WORK / check_id(story_id)


def check_id(story_id: str) -> str:
    if not ID_RE.match(story_id or ""):
        raise KeyError(story_id)
    return story_id


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # one temp file per writer: with one shared name two writers interleave their bytes and leave broken JSON
    # (the bug tasks._write fixed on 20 Nov)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


_LOCAL = threading.local()   # story ids whose lock this thread holds (update_raw may nest)


@contextmanager
def story_lock(story_id: str):
    """An exclusive lock on one story's record, across threads and processes (a `story.json.lock` file beside it,
    flock). Re-entrant within a thread."""
    held = _LOCAL.__dict__.setdefault("held", {})
    if held.get(story_id):
        held[story_id] += 1
        try:
            yield
        finally:
            held[story_id] -= 1
        return
    folder = story_dir(story_id)
    folder.mkdir(parents=True, exist_ok=True)
    # flock locks belong to the open file, so every holder opens its own: threads of one process exclude each other too
    with open(folder / "story.json.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        held[story_id] = 1
        try:
            yield
        finally:
            held.pop(story_id, None)
            fcntl.flock(f, fcntl.LOCK_UN)


RUN_LOCK = ".run.lock"     # held by the unattended run (make_run) for as long as it makes the story
RUN_BUSY = "The unattended run is making this story: wait for it to finish before running a step by hand"


@contextmanager
def run_lock(story_id: str):
    """Hold the story's run lock (flock, so it goes when the process dies); Conflict when a run holds it."""
    folder = story_dir(story_id)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / RUN_LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Conflict("The unattended run is already making this story") from None
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def run_active(story_id: str) -> bool:
    """An unattended run holds this story's lock (in any process, this one included)."""
    path = story_dir(story_id) / RUN_LOCK
    if not path.is_file():
        return False
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


CAST_LOCK = ".cast.lock"   # held while the cast is drawn in the background (make_run.run_cast_early)
CAST_BUSY = ("The cast is being drawn in the background since the story bible was approved: wait for it to finish "
             "before running the Story bible or Cast drawings step")


@contextmanager
def cast_lock(story_id: str):
    """Hold the story's cast lock (flock, so it goes when the process dies); Conflict when it is held."""
    folder = story_dir(story_id)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / CAST_LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Conflict(CAST_BUSY) from None
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def cast_active(story_id: str) -> bool:
    """The cast is being drawn in the background (in any process)."""
    path = story_dir(story_id) / CAST_LOCK
    if not path.is_file():
        return False
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


PREP_LOCK = ".prep.lock"   # held while a quick story's preparation runs (make_run.run_prep), beside the run lock


@contextmanager
def prep_lock(story_id: str):
    """Hold the story's preparation lock (flock, so it goes when the process dies); Conflict when it is held."""
    folder = story_dir(story_id)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / PREP_LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Conflict("The story is already being prepared") from None
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def prep_active(story_id: str) -> bool:
    """A quick story's preparation is running (in any process)."""
    path = story_dir(story_id) / PREP_LOCK
    if not path.is_file():
        return False
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def wait_prep(story_id: str, timeout: float, poll: float = 0.5) -> bool:
    """Wait until the preparation is finished (or its process died); False when it still runs after `timeout` s."""
    end = time.monotonic() + max(0.0, float(timeout))
    while prep_active(story_id):
        if time.monotonic() >= end:
            return False
        time.sleep(poll)
    return True


def wait_cast(story_id: str) -> None:
    """Wait until the cast drawn in the background is finished (or its process died)."""
    path = story_dir(story_id) / CAST_LOCK
    if not path.is_file():
        return
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        fcntl.flock(f, fcntl.LOCK_UN)


# ------------------------------------------------------------------------------------------------- ids and sources


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _taken(story_id: str) -> bool:
    return ((WORK / story_id).exists() or (WORK / f"{story_id}-design").exists()
            or story_id.endswith("-design") or bool(re.search(r"-p\d", story_id)))


def new_story_id(title: str, transcript: str | None, brief: str | None = None) -> str:
    """From the title, else the transcript's file name, else the brief's first words."""
    base = (slugify(title) or slugify(Path(transcript).stem if transcript else "")
            or slugify(" ".join((brief or "").split()[:5])) or "untitled-story")
    base = base[:MAX_ID].strip("-") or "untitled-story"
    cand, n = base, 2
    while _taken(cand):
        suffix = f"-{n}"
        cand = f"{base[:MAX_ID - len(suffix)].strip('-')}{suffix}"
        n += 1
    return cand


def brief_segments(brief: str) -> list[dict[str, Any]]:
    """The brief as transcript segments of about 25 words, timed at 2.5 words per second."""
    chunks: list[str] = []
    for sentence in re.split(r"(?<=[.!?।])\s+", brief.strip()):
        tokens = sentence.split()
        chunks += [" ".join(tokens[i:i + SEGMENT_WORDS]) for i in range(0, len(tokens), SEGMENT_WORDS)] \
            if len(tokens) > SEGMENT_WORDS * 1.6 else ([sentence] if tokens else [])
    groups: list[list[str]] = [[]]
    for chunk in chunks:
        if sum(len(c.split()) for c in groups[-1]) >= SEGMENT_WORDS:
            groups.append([])
        groups[-1].append(chunk)
    segments, clock = [], 0.0
    for group in groups:
        text = " ".join(group)
        n = len(text.split())
        if not n:
            continue
        segments.append({"start": round(clock, 2), "duration": round(n / WORDS_PER_SECOND, 2), "text": text})
        clock += n / WORDS_PER_SECOND
    return segments


def _validate_transcript(rel: str) -> Path:
    path = abs_path(rel).resolve()
    try:
        path.relative_to(Path(INPUT).resolve())
    except ValueError:
        raise ValueError("The transcript must be a file in input/") from None
    if not path.is_file():
        raise ValueError(f"Transcript not found: {rel}")
    try:
        load_transcript(path)
    except (ValueError, OSError) as exc:
        raise ValueError(f"That file isn't a transcript we can read: {exc}") from exc
    return path


def _check_production(production: str) -> None:
    if production != "animation":
        raise ValueError("ReelGen only makes animated reels so far")


def _check_cast_from(story_id: str | None, look: str) -> str | None:
    """A story to take the cast and sets from (decision 0025): same look, and its whole cast drawn."""
    if not story_id:
        return None
    try:
        src = load_raw(story_id)
    except (KeyError, FileNotFoundError, ValueError) as exc:
        raise ValueError(f"There is no story {story_id!r} to take the cast from") from exc
    if src["look"] != look:
        raise ValueError(f"{_title(src)} is drawn in the {src['look']} look; this story uses {look}")
    bible = read_json(abs_path(src["bible"])) if src.get("bible") else None
    chars = (bible or {}).get("characters") or []
    bdir = abs_path(src["bible"]).parent if src.get("bible") else None
    if not chars or not all(c.get("svg") and (bdir / c["svg"]).is_file() for c in chars):
        raise ValueError(f"Draw the cast of {_title(src)} first: a story takes a cast whose drawings exist")
    return story_id


def _preset_channel_narrator(story_id: str, channel: dict[str, Any]) -> None:
    narrator = (channel.get("defaults") or {}).get("narrator")
    if not narrator:
        return
    from reelgen.studio import story_audio   # lazily: story_audio imports this module
    if not (story_dir(story_id) / story_audio.VOICES_FILE).is_file() or not story_audio._vstate(story_id)["narrator"]:
        story_audio.preset_narrator(story_id, narrator)


def _template_choice(req: CreateStoryRequest, channel: dict[str, Any] | None, room: bool) -> tuple[bool, str | None]:
    """(from_templates, template) for a new story (docs/templates.md): only a room story can be written on templates;
    None means on when the channel (else the genre) has templates."""
    from reelgen import templates   # lazily: templates imports the room's helpers
    if not room:
        if req.template:
            raise ValueError("Only a writers'-room story can be written on a template")
        return False, None
    if req.template:
        try:
            templates.load(req.template)
        except (KeyError, FileNotFoundError, ValueError) as exc:
            raise ValueError(f"There is no template {req.template!r}") from exc
        return True, req.template
    if req.from_templates is not None:
        return bool(req.from_templates), None
    genre = (channel or {}).get("genre")
    try:
        found = templates.for_story((channel or {}).get("id"), genre)
    except Exception:
        found = []
    return bool(found), None


def create_story(req: CreateStoryRequest) -> Story:
    _check_production(req.production)
    channel = None
    if req.channel:
        try:
            channel = channels.get_channel(req.channel)
        except KeyError as exc:
            raise ValueError(f"There is no channel {req.channel!r}") from exc
    if req.look not in styles.names():
        raise ValueError(f"Unknown look {req.look!r}")
    title = req.title.strip()
    source = req.source
    brief = None
    if source.kind == "transcript":
        transcript = rel_path(_validate_transcript(source.transcript))
    else:
        brief = source.brief.strip()
        if not BRIEF_MIN <= len(brief) <= BRIEF_MAX:
            raise ValueError(f"The brief needs {BRIEF_MIN} to {BRIEF_MAX} characters, got {len(brief)}")
        transcript = None
    cast_from = _check_cast_from(req.cast_from, req.look)
    story_id = new_story_id(title, transcript, brief)
    if brief is not None:
        target = story_dir(story_id) / "source.json"
        write_json(target, {"segments": brief_segments(brief)})
        transcript = rel_path(target)
    stamp = now()
    steps = {name: _blank_step() for name in STEPS}
    steps["source"].update(status="approved", updated_at=stamp, approved_at=stamp)
    room = (req.writer or ("room" if req.parts == 1 else "classic")) == "room"   # one part: the writers' room (0024)
    if room and req.parts != 1:
        raise ValueError("The writers' room writes one-part reels for now; use the classic writer for a series")
    on_templates, forced_template = _template_choice(req, channel, room)
    if source.kind != "brief" and not room:   # the classic writer outlines only a brief
        steps["outline"].update(status="approved", note="Skipped", updated_at=stamp, approved_at=stamp)
    if room:                                   # the room's judges read the script: no retention rewrites
        steps["retention"].update(status="approved", note=NOT_USED, updated_at=stamp, approved_at=stamp)
    raw = {"id": story_id, "title": title, "look": req.look, "parts": req.parts, "language": req.language,
           "writer": "room" if room else "classic", "telling": req.telling.strip(),
           "length_s": req.length_s, "length_auto": req.length_s is None,   # None: Claude decides (decision 0023)
           "kind": {"format": req.format, "production": req.production}, "created_at": stamp,
           "updated_at": stamp, "origin": "studio", "bible": rel_path(WORK / f"{story_id}-design" / "bible.json"),
           "source": {"kind": source.kind, "transcript": transcript, "brief": brief}, "steps": steps}
    if cast_from:
        raw["cast_from"] = cast_from
        if load_raw(cast_from).get("world") is True:     # a ready world, all drawn: made the quick way
            raw["quick"] = True
    if channel:
        raw["channel"] = channel["id"]
        numbers = (channel.get("defaults") or {}).get("settings")
        if numbers:                          # the channel's own rule numbers: the story starts with them
            raw["settings"] = dict(numbers)
    if req.mechanic != "none":
        raw["mechanic"] = req.mechanic
    goal = req.goal or ((channel or {}).get("defaults") or {}).get("goal") or "story"
    chosen = asks.channel_defaults(channel, goal)["asks"] if req.asks is None else _asks_value(req.asks)
    raw["goal"], raw["asks"] = goal, _checked_asks(chosen, channel)
    if req.pace:
        raw["pace"] = req.pace
    raw["from_templates"], raw["template"] = on_templates, forced_template
    write_json(story_dir(story_id) / "story.json", raw)
    if channel:
        _preset_channel_narrator(story_id, channel)
    return get_story(story_id)


def _asks_value(value: Any) -> Any:
    """Asks from a request as plain data: "writer" or a list of dicts."""
    if isinstance(value, list):
        return [a.model_dump(exclude_none=True) if hasattr(a, "model_dump") else dict(a) for a in value]
    return value


def _checked_asks(value: Any, channel: dict | None) -> Any:
    offers = (channel or {}).get("offers") or []
    return asks.snapshot(asks.check_asks(value, offers), offers)


def set_reel_choices(story_id: str, req: Any) -> Story:
    """Change a story's goal, asks and pace (fields left None stay). Marks no step stale."""
    raw0 = load_raw(story_id)
    try:
        channel = channels.get_channel(raw0["channel"]) if raw0.get("channel") else None
    except KeyError:
        channel = None
    new_asks = _checked_asks(_asks_value(req.asks), channel) if req.asks is not None else None

    def change(raw: dict[str, Any]) -> None:
        if req.goal:
            raw["goal"] = req.goal
        if new_asks is not None:
            raw["asks"] = new_asks
        if req.pace == "default":
            raw.pop("pace", None)
        elif req.pace:
            raw["pace"] = req.pace
    update_raw(story_id, change)
    return get_story(story_id)


# ------------------------------------------------------------------------------------- terminal stories


def is_terminal_dir(folder: Path) -> bool:
    name = folder.name
    return (folder.is_dir() and (folder / "script.json").is_file() and not (folder / "story.json").exists()
            and not name.endswith("-design") and not re.search(r"-p\d", name))


def _synthesize(story_id: str) -> dict[str, Any]:
    folder = WORK / story_id
    script = read_json(folder / "script.json") or {}
    src = script.get("source") or {}
    bible_rel = src.get("bible") or rel_path(WORK / f"{story_id}-design" / "bible.json")
    bible = read_json(abs_path(bible_rel)) or {}
    parts = script.get("parts") or []
    bdir = abs_path(bible_rel).parent
    chars, sets = bible.get("characters") or [], bible.get("settings") or []
    done = {"source": True, "bible": abs_path(bible_rel).is_file(), "outline": True, "script": True,
            "hooks": (folder / "hooks.json").is_file() or any(p.get("cta_text") for p in parts),
            "cast": bool(chars) and all(c.get("svg") and (bdir / c["svg"]).is_file() for c in chars),
            "kit": bool(sets) and all(st.get("angles") for st in sets),
            "voices": bool(parts) and all((WORK / f"{story_id}-p{p['part']}" / "audio_voice.wav").is_file() for p in parts),
            "retention": (folder / "retention.json").is_file(),
            "sound": bool(parts) and all((WORK / f"{story_id}-p{p['part']}" / "audio.wav").is_file() for p in parts),
            "storyboard": bool(parts) and all((WORK / f"{story_id}-p{p['part']}" / "plan.json").is_file() for p in parts),
            "animate": bool(parts) and all((WORK / f"{story_id}-p{p['part']}" / "composition" / "index.html").is_file()
                                           for p in parts)}
    stamp = datetime.fromtimestamp((folder / "script.json").stat().st_mtime).isoformat(timespec="seconds")
    steps = {name: {"status": "approved" if done[name] else "not_started", "task_id": None, "error": None,
                    "note": "Skipped" if name == "outline" else None, "updated_at": stamp if done[name] else None,
                    "approved_at": stamp if done[name] else None} for name in STEPS}
    return {"id": story_id, "title": script.get("title") or "", "look": styles.direction(bible),
            "parts": len(parts), "created_at": stamp, "updated_at": stamp, "origin": "terminal",
            "bible": bible_rel, "source": {"kind": "transcript", "transcript": src.get("transcript"), "brief": None},
            "steps": steps}


# ------------------------------------------------------------------------------------------------- load / save


def _blank_step() -> dict[str, Any]:
    return {"status": "not_started", "task_id": None, "error": None, "note": None, "updated_at": None,
            "approved_at": None}


def _reconcile(raw: dict[str, Any]) -> bool:
    changed = False
    for name in STEPS:   # records written before a step existed
        if name not in raw["steps"]:
            raw["steps"][name] = _blank_step()
            if name == "outline" and ((raw.get("source") or {}).get("kind") != "brief"
                                      or raw["steps"].get("script", {}).get("status") not in (None, "not_started")):
                # a transcript has no outline; a brief story already past the script keeps going without one
                stamp = now()
                raw["steps"][name].update(status="approved", note="Skipped", updated_at=stamp, approved_at=stamp)
            changed = True
    for name, st in raw["steps"].items():
        if st["status"] != "running" or not st.get("task_id"):
            continue
        try:
            task = tasks.get(st["task_id"])
        except KeyError:
            st.update(status="failed", error="The task disappeared", updated_at=now())
            changed = True
            continue
        if task.status == "failed":
            st.update(status="failed", error=task.error or "The step failed", updated_at=now())
            changed = True
        elif task.status == "done":
            st.update(status="review", error=None, updated_at=now())
            changed = True
    return changed


def reel_kind(raw: dict[str, Any]) -> dict[str, str | None]:
    """The story's kind of reel (format, production, language; decision 0022): picks the rules its steps follow.
    Stories made before kinds existed are story / animation in their language."""
    k = raw.get("kind") or {}
    genre = raw.get("genre")
    if raw.get("channel"):
        try:
            genre = channels.get_channel(raw["channel"]).get("genre") or genre
        except KeyError:
            pass
    writer = "template" if raw.get("writer") == "room" and raw.get("from_templates") else raw.get("writer")
    return rulebook.kind_of(k.get("format"), k.get("production"), raw.get("language"), genre, writer,
                            asks.goal_of(raw))


def chosen_length(raw: dict[str, Any]) -> int | None:
    """The length the script writer chose (the longest part's `seconds`) for a story whose length Claude decides;
    None before the script is written or when the story has its own length."""
    if not raw.get("length_auto"):
        return None
    script = read_json(story_dir(raw["id"]) / "script.json")
    secs = [p.get("seconds") for p in (script or {}).get("parts") or [] if isinstance(p.get("seconds"), int)]
    return max(secs) if secs else None


def story_length(raw: dict[str, Any]) -> int | None:
    """The story's length in seconds: the creator's, else (Claude decides) the one the script chose, None before
    the script. Stories made before lengths existed use the rulebook's `part_seconds`."""
    if raw.get("length_s"):
        return int(raw["length_s"])
    if raw.get("length_auto"):
        return chosen_length(raw)
    try:
        return int(rulebook.settings(kind=reel_kind(raw)).get("part_seconds", sl.DEFAULT_S))
    except FileNotFoundError:
        return sl.DEFAULT_S


def narrator_voice_id(raw: dict[str, Any], cfg: dict) -> str | None:
    """The ElevenLabs id of the story's narrator: its choice in voices.json, else the config default."""
    default = (cfg.get("narrator_voice_by_language") or {}).get(raw.get("language") or "hinglish") \
        or cfg.get("narrator_voice_id") or None
    try:
        data = read_json(story_dir(raw["id"]) / "voices.json")
        lib_id = data.get("narrator") if isinstance(data, dict) else None
        if lib_id:
            from reelgen.studio import library, voices as voices_mod  # lazy: those modules import this one
            item = next((it for it in library.list_items("voices") if it.id == lib_id), None)
            vid = voices_mod.elevenlabs_id(item) if item else None
            if vid:
                return vid
    except Exception:
        pass
    return default


def story_cfg(cfg: dict, raw: dict[str, Any]) -> dict:
    """The config for one story: its kind's rule numbers, scaled to its length. When Claude decides the length
    (`length_auto`), the writer picks each part's `seconds` and the numbers follow the length it chose."""
    trial = (raw.get("settings") or {}).get("rules_draft") is True     # a story trying the rules draft (blind tests)
    cfg = rulebook.for_kind(cfg, reel_kind(raw), rulebook.draft() if trial else None)
    cfg = voice_pace.apply(cfg, narrator_voice_id(raw, cfg))
    cfg = look_motion.apply(cfg, raw.get("look"))    # a look learnt from reels sets the cut pace and camera (0029)
    cfg = camera_playbook.apply(cfg, raw.get("look"))   # ... and the size of its camera moves (0035)
    cfg = look_drawing.apply(cfg, raw.get("look"))      # ... and how richly it is drawn (0055)
    try:
        channel = channels.get_channel(raw["channel"]) if raw.get("channel") else None
    except KeyError:
        channel = None
    if raw.get("length_auto") and not raw.get("length_s"):
        chosen = chosen_length(raw)
        out = sl.scale(cfg, chosen) if chosen else dict(cfg)
        out["length_auto"] = True
        return own_settings(quick_settings(asks.apply_pace(out, raw, channel), raw), raw)
    scaled = sl.scale(cfg, raw.get("length_s") or int(cfg.get("part_seconds") or sl.DEFAULT_S))
    return own_settings(quick_settings(asks.apply_pace(scaled, raw, channel), raw), raw)


QUICK = {"shot_touches": "set", "run_quick": True}


def is_quick(raw: dict[str, Any]) -> bool:
    """A story made the quick way: it starts from a ready world (`cast_from` a story with `world: true`, so
    create_story set `quick: true`); its own `quick: false` switches it back."""
    return raw.get("quick") is True


def quick_settings(cfg: dict, raw: dict[str, Any]) -> dict:
    """A quick story's config: shots drawn from the touch set (no model call in the shot step) and the quick run
    (make_run: the storyboard on what is drawn, nothing drawn after it). Every other story's config is unchanged."""
    return {**cfg, **QUICK} if is_quick(raw) else cfg


def prep_state(raw: dict[str, Any]) -> str | None:
    """Where a quick story's preparation is (story.json `prep`, written by make_run): queued, running, done, failed
    or skipped; None when it never started. A queued or running one whose worker is gone is failed."""
    note = raw.get("prep") if is_quick(raw) else None
    if not isinstance(note, dict) or not note.get("status"):
        return None
    status = note["status"]
    if status in ("queued", "running"):
        try:
            alive = bool(note.get("task_id")) and tasks.get(note["task_id"]).status in ("queued", "running")
        except Exception:  # noqa: BLE001 - a task we can't read is gone
            alive = False
        if not alive:
            return "failed"
    return status


COMPARE_SWITCHES = ("analysts_on", "craft_on", "rules_draft")   # switches a story may flip for itself, to write it the old way next to the new


def own_settings(cfg: dict, raw: dict[str, Any]) -> dict:
    """The config with one story's own rule numbers (`settings` in story.json): a way to try a change on one reel
    before it becomes a rule. Only numbers the config already has are taken; the story records them as
    `own_settings` so a step's output says what it was made with."""
    own = raw.get("settings")
    if not isinstance(own, dict):
        return cfg
    ok = {k: v for k, v in own.items()
          if (isinstance(v, (int, float)) and not isinstance(v, bool)
              and isinstance(cfg.get(k), (int, float)) and not isinstance(cfg.get(k), bool))
          or (k in COMPARE_SWITCHES and isinstance(v, bool))}
    return {**cfg, **ok, "own_settings": ok} if ok else cfg


def load_raw(story_id: str) -> dict[str, Any]:
    """The story record (synthesized for a terminal story); KeyError when there is none."""
    folder = story_dir(story_id)
    raw = read_json(folder / "story.json")
    if not isinstance(raw, dict):
        if not is_terminal_dir(folder):
            raise KeyError(story_id)
        return _synthesize(story_id)
    if _reconcile(json.loads(json.dumps(raw))):   # a dry run on a copy: only take the lock when it changes
        # re-read under the lock: another writer may have saved since (GETs call this too)
        raw = update_raw(story_id, lambda r: False)   # update_raw reconciles and writes when that changed it
    return raw


def update_raw(story_id: str, fn) -> dict[str, Any]:
    """Read the story record, apply `fn(raw)` (it changes raw in place, or returns a new dict) and write it, all
    under the story's lock, so concurrent writers (studio workers, the server, threads) never lose each other's
    changes. The record is reconciled with its tasks first, as load_raw does. `fn` returning False means "nothing
    changed" (written only when reconciling changed it). An exception from `fn` writes nothing. A terminal story is
    adopted (its story.json written). Returns the record as saved."""
    folder = story_dir(story_id)
    if not (folder / "story.json").is_file() and not is_terminal_dir(folder):
        raise KeyError(story_id)
    with story_lock(story_id):
        raw = read_json(folder / "story.json")
        if isinstance(raw, dict):
            changed = _reconcile(raw)
        elif is_terminal_dir(folder):
            raw, changed = _synthesize(story_id), False
        else:
            raise KeyError(story_id)
        out = fn(raw)
        if out is False and not changed:
            return raw
        if isinstance(out, dict):
            raw = out
        raw["updated_at"] = now()
        write_json(folder / "story.json", raw)
        return raw


def save_raw(raw: dict[str, Any]) -> None:
    """Write a whole record loaded earlier. Prefer update_raw: a record held across a slow step overwrites what
    others saved meanwhile. The lock here only keeps the write from landing inside someone's update_raw."""
    with story_lock(raw["id"]):
        raw["updated_at"] = now()
        write_json(story_dir(raw["id"]) / "story.json", raw)


def set_step(story_id: str, step: str, status: str, *, error: str | None = None, **extra: Any) -> None:
    """Update one step's status and save (adopting a terminal story)."""
    update_raw(story_id, lambda raw: raw["steps"][step].update(status=status, error=error, updated_at=now(), **extra))


LANGUAGE_STEPS = ("script", "hooks", "retention", "voices", "sound", "storyboard", "animate")


def _change_and_stale(story_id: str, what: str, apply, unchanged: bool) -> Story:
    """Shared by language and kind changes: no-op when unchanged, 409 while a step runs, otherwise apply the change
    and mark the script and every step made from its words out of date (the drawings are not)."""
    if unchanged:
        return get_story(story_id)

    def change(raw: dict[str, Any]) -> None:
        if any(raw["steps"][s]["status"] == "running" for s in raw["steps"]):
            raise Conflict(f"Wait for the running step to finish before changing the {what}")
        apply(raw)
        mark_stale(raw, [s for s in LANGUAGE_STEPS if s in raw["steps"]])
    update_raw(story_id, change)
    return get_story(story_id)


def set_language(story_id: str, language: str) -> Story:
    """Change a story's language. Before the script is written it simply changes; afterwards the script and every
    step made from its words are marked out of date (the drawings are not)."""
    return _change_and_stale(story_id, "language", lambda raw: raw.__setitem__("language", language),
                             language == (load_raw(story_id).get("language") or "hinglish"))


def set_kind(story_id: str, format: str, production: str) -> Story:
    """Change a story's kind of reel (format, production); same staleness rules as the language."""
    _check_production(production)
    k = reel_kind(load_raw(story_id))
    return _change_and_stale(story_id, "kind of reel",
                             lambda raw: raw.__setitem__("kind", {"format": format, "production": production}),
                             (format, production) == (k["format"], k["production"]))


def set_mechanic(story_id: str, mechanic: str) -> Story:
    """Change a story's mechanic; same staleness rules as the kind (the script is written for it)."""
    def change(raw: dict[str, Any]) -> None:
        if mechanic == "none":
            raw.pop("mechanic", None)
        else:
            raw["mechanic"] = mechanic
    return _change_and_stale(story_id, "mechanic", change, mechanic == (load_raw(story_id).get("mechanic") or "none"))


def set_channel(story_id: str, channel: str | None) -> Story:
    """Put a story on a channel (None: take it off); same staleness rules as the kind, since the genre picks rules."""
    ch = None
    if channel:
        try:
            ch = channels.get_channel(channel)
        except KeyError as exc:
            raise ValueError(f"There is no channel {channel!r}") from exc

    def change(raw: dict[str, Any]) -> None:
        if channel:
            raw["channel"] = channel
        else:
            raw.pop("channel", None)
    out = _change_and_stale(story_id, "channel", change, (load_raw(story_id).get("channel") or None) == (channel or None))
    if ch:
        _preset_channel_narrator(story_id, ch)
    return get_story(story_id) if ch else out


def set_length(story_id: str, length_s: int | None) -> Story:
    """Change a story's length (None: Claude decides); same staleness rules as the language."""
    if length_s is not None and not sl.MIN_S <= length_s <= sl.MAX_S:
        raise ValueError(f"The length must be {sl.MIN_S} to {sl.MAX_S} seconds")
    raw = load_raw(story_id)
    same = (raw.get("length_auto") and not raw.get("length_s")) if length_s is None else raw.get("length_s") == length_s

    def change(r: dict[str, Any]) -> None:
        r["length_s"], r["length_auto"] = length_s, length_s is None
    return _change_and_stale(story_id, "length", change, bool(same))


def gate_step(raw: dict[str, Any], step: str) -> str:
    """The step that has to be approved before `step` can run: the one before it, looking past a skipped outline
    (a transcript story has none)."""
    steps = order(raw)
    i = steps.index(step) - 1
    while i > 0 and _passed_over(raw, steps[i]):
        i -= 1
    return steps[i]


def _passed_over(raw: dict[str, Any], name: str) -> bool:
    """A step this story doesn't use: an outline a transcript story skipped, or a step the writers' room replaces."""
    note = (raw["steps"].get(name) or {}).get("note")
    return (name == "outline" and note == "Skipped") or note == NOT_USED


def mark_stale(raw: dict[str, Any], steps: list[str]) -> None:
    for name in steps:
        st = raw["steps"].get(name)
        if st and _passed_over(raw, name):   # a skipped outline, a step the room doesn't use
            continue
        if st and st["status"] not in ("not_started", "running"):
            st["status"] = "stale"


# --------------------------------------------------------------------------------------------------- views


def _title(raw: dict[str, Any]) -> str:
    if raw.get("title"):
        return raw["title"]
    bible = read_json(abs_path(raw["bible"])) if raw.get("bible") else None
    if isinstance(bible, dict) and (bible.get("story") or {}).get("title"):
        return bible["story"]["title"]
    source = raw.get("source") or {}
    # a brief's transcript is the generated source.json, whose name says nothing
    if source.get("kind") != "brief" and source.get("transcript"):
        return Path(source["transcript"]).stem
    return "Untitled story"


def _step_states(raw: dict[str, Any]) -> list[StepState]:
    return [StepState(name=n, label=STEP_LABELS[n], **{k: raw["steps"][n].get(k) for k in
            ("status", "task_id", "error", "note", "updated_at", "approved_at", "approved_by")}) for n in order(raw)]


def current_step(raw: dict[str, Any]) -> str:
    return next((n for n in order(raw) if raw["steps"][n]["status"] != "approved"), STEPS[-1])


def _reel_fields(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        channel = channels.get_channel(raw["channel"]) if raw.get("channel") else None
    except KeyError:
        channel = None
    stored = raw.get("asks")
    return {"goal": asks.goal_of(raw), "asks": stored if isinstance(stored, list) else asks.WRITER,
            "pace": raw.get("pace") if raw.get("pace") in asks.PACES else None, "pace_now": asks.pace_of(raw, channel)}


def _summary_fields(raw: dict[str, Any]) -> dict[str, Any]:
    cur = current_step(raw)
    return {"id": raw["id"], "title": _title(raw), "look": raw["look"], "parts": raw["parts"],
            "language": raw.get("language") or "hinglish",
            "length_s": None if raw.get("length_auto") and not raw.get("length_s") else story_length(raw),
            "length_chosen": chosen_length(raw),
            "writer": "room" if raw.get("writer") == "room" else "classic", "telling": raw.get("telling") or "",
            "cast_from": raw.get("cast_from"), "format": reel_kind(raw)["format"], "production": reel_kind(raw)["production"],
            "channel": raw.get("channel"), "from_templates": bool(raw.get("from_templates")),
            "template": raw.get("template"), "quick": is_quick(raw), "prep_status": prep_state(raw), "mechanic": raw.get("mechanic") or "none", "genre": reel_kind(raw)["genre"], "origin": raw["origin"], "current": cur, "current_status": raw["steps"][cur]["status"],
            "updated_at": raw["updated_at"], "steps": _step_states(raw), **_reel_fields(raw)}


def _source_text(raw: dict[str, Any]) -> tuple[str, int]:
    transcript = (raw.get("source") or {}).get("transcript")
    try:
        text = " ".join(s["text"] for s in load_transcript(abs_path(transcript)))
    except (TypeError, ValueError, OSError):
        return "", 0
    return text[:EXCERPT_CHARS], len(text.split())


def get_story(story_id: str) -> Story:
    raw = load_raw(story_id)
    src = raw["source"]
    excerpt, words = _source_text(raw)
    return Story(**_summary_fields(raw), source=StorySource(
        kind=src["kind"], transcript=src.get("transcript"), brief=src.get("brief"), excerpt=excerpt, words=words))


def list_stories() -> list[StorySummary]:
    out: list[StorySummary] = []
    for folder in sorted(WORK.iterdir()) if WORK.exists() else []:
        if not folder.is_dir() or not ID_RE.match(folder.name):
            continue
        if not (folder / "story.json").is_file() and not is_terminal_dir(folder):
            continue
        try:
            out.append(StorySummary(**_summary_fields(load_raw(folder.name))))
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda s: s.updated_at, reverse=True)


# ------------------------------------------------------------------------------------------------- actions


def run_step(story_id: str, step: str, note: str | None = None, item: dict[str, Any] | None = None) -> Task:
    """Start a step in a worker. `item` (cast and kit steps, once they have run) redraws only that picture."""
    if step not in STEPS or step == "source":
        load_raw(story_id)                     # an unknown story is a KeyError first, as before
        raise Conflict("The source step doesn't run" if step == "source" else f"Unknown step {step!r}")
    note = (note or "").strip() or None

    def start(raw: dict[str, Any]) -> None:
        # checked and marked under one lock, so two quick requests can't both start a step
        if run_active(story_id):
            raise Conflict(RUN_BUSY)
        if step in ("bible", "cast") and cast_active(story_id):   # every other step goes on meanwhile
            raise Conflict(CAST_BUSY)
        if item is not None:
            if item.get("kind") not in ITEM_KINDS.get(step, ()):
                raise ValueError(f"{STEP_LABELS[step]} can't redo a {item.get('kind')}")
            if raw["steps"][step]["status"] in ("not_started", "running"):
                raise Conflict(f"Run {STEP_LABELS[step]} first")
        running = [n for n in STEPS if raw["steps"][n]["status"] == "running"]
        if running:
            raise Conflict(f"{STEP_LABELS[running[0]]} is still running")
        previous = gate_step(raw, step)
        if raw["steps"][previous]["status"] != "approved":
            raise Conflict(f"Approve {STEP_LABELS[previous]} first")
        raw["steps"][step].update(status="running", task_id=None, note=note, error=None, updated_at=now(),
                                  approved_at=None, approved_by=None)
        raw["steps"][step].pop("before_run", None)   # left by an unattended run that never settled it
        if not (step in CHECK_ONLY and item is None):
            steps = order(raw)
            mark_stale(raw, [n for n in steps[steps.index(step) + 1:] if n not in UNAFFECTED.get(step, set())])
    raw = update_raw(story_id, start)
    title = _title(raw)
    label = f"{item_label(item, step)} · {title}" if item else f"{STEP_LABELS[step]} · {title}"
    params: dict[str, Any] = {"story": story_id, "note": note}
    if item is not None:
        params["item"] = item
    try:
        task = tasks.create(f"story_{step}", label, params)
    except Exception as exc:
        set_step(story_id, step, "failed", error=f"Couldn't start the worker: {exc}")
        raise
    def link(raw: dict[str, Any]) -> bool | None:
        if raw["steps"][step]["status"] == "running" and not raw["steps"][step].get("task_id"):
            raw["steps"][step]["task_id"] = task.id
            return None
        return False
    update_raw(story_id, link)
    return task


def item_label(item: dict[str, Any], step: str | None = None) -> str:
    """How a one-piece redo is named in its task: "Redraw aarav sitting", "Revoice part 1 scene p1s2", "Remix"."""
    kind, iid = item.get("kind"), item.get("id", "")
    if kind == "scene":
        return f"Revoice part {item.get('part')} scene {iid}"
    if kind == "mix":
        return "Remix"
    verb = "Reanimate" if step == "animate" else "Replan"
    if kind == "shot":
        return f"{verb} part {item.get('part')} shot {iid}"
    if kind == "part":
        return f"{verb} part {item.get('part')}"
    if kind == "fixes":
        n = len(item.get("ids") or [])
        return f"Apply {n} retention fix{'' if n == 1 else 'es'}"
    if kind == "character" and item.get("pick"):
        return f"Switch {iid}'s drawing"
    if kind == "drag":
        return f"Mark {picture_label(item)}"
    return f"Redraw {picture_label(item)}"


def picture_label(item: dict[str, Any]) -> str:
    """A picture's name in messages: "aarav", "aarav sitting", "the verma_home wide angle", "prop phone"."""
    kind, iid = item.get("kind"), item.get("id", "")
    if kind == "pose":
        return f"{iid} {item.get('pose') or ''}".strip()
    if kind == "view":
        return f"{iid} three-quarter"
    if kind == "height":
        return f"{iid} {item.get('view') or 'front'} {camera_height.LABELS.get(item.get('height'), '').lower()}".strip()
    if kind == "angle":
        h = camera_height.LABELS.get(item.get("height"))
        return f"the {item.get('setting')} {iid} angle" + (f" {h.lower()}" if h else "")
    if kind == "prop":
        return f"prop {iid}"
    if kind == "drag":
        return "every character's floppy parts" if iid == "all" else f"{iid}'s floppy parts"
    return iid


def skip_step(story_id: str, step: str) -> Story:
    """Mark an optional step done without running it (the next step can then run)."""
    def skip(raw: dict[str, Any]) -> None:
        if step not in OPTIONAL_STEPS:
            raise ValueError(f"{STEP_LABELS.get(step, step)} can't be skipped")
        if any(raw["steps"][n]["status"] == "running" for n in STEPS):
            raise Conflict("A step is still running")
        previous = gate_step(raw, step)
        if raw["steps"][previous]["status"] != "approved":
            raise Conflict(f"Approve {STEP_LABELS[previous]} first")
        stamp = now()
        raw["steps"][step].update(status="approved", note="Skipped", error=None, updated_at=stamp, approved_at=stamp)
    update_raw(story_id, skip)
    return get_story(story_id)


def approve_step(story_id: str, step: str) -> Story:
    def approve(raw: dict[str, Any]) -> None:
        if step not in STEPS:
            raise ValueError(f"Unknown step {step!r}")
        if raw["steps"][step]["status"] != "review":
            raise Conflict(f"{STEP_LABELS[step]} isn't waiting for approval")
        stamp = now()
        raw["steps"][step].update(status="approved", approved_at=stamp, updated_at=stamp, approved_by=None)
        raw["steps"][step].pop("before_run", None)
    update_raw(story_id, approve)
    return get_story(story_id)
