"""The voices and sound steps of a studio story: per-character voices (ElevenLabs Voice Design), voicing every part,
and planning, picking and mixing the sound (music bed, turn hits, ambience, effects).

Files (in `work/<story>/`): `voices.json` (the creator's voice choices and design previews) and `sound_plan.json`
(every sound slot with its candidates and pick). The voicing itself is `reelgen.voice`, the mix `reelgen.sound`: the
steps write what those read (`script.json`'s `voice_id` / `voices` / `voice_note` / `voice_take`) and call them.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from reelgen import channels
from reelgen import job as jobmod
from reelgen import language as lang
from reelgen import retime, rule_checks, rulebook, sound, sound_match, sound_profile, voice, voice_pace
from reelgen.config import load_config
from reelgen.job import Job, StageError
from reelgen.llm import LLM
from reelgen.stages import series_part
from reelgen.studio import library, sound_family, stories, tasks, voices
from reelgen.studio.schemas import (
    CharacterVoice,
    HitLine,
    SoundCandidate,
    LookApplied,
    SoundMatchRow,
    SoundPart,
    SoundReference,
    SoundReferenceReel,
    SoundSlot,
    SoundTrack,
    StorySound,
    StoryVoices,
    Task,
    VoicedLine,
    VoicedPart,
    VoicedScene,
    VoiceDesign,
    VoicePreview,
    VoiceRef,
)

Step = Callable[[str], None]

ELEVEN_API = "https://api.elevenlabs.io"
DESIGN_PATH = "/v1/text-to-voice/design"
CREATE_PATH = "/v1/text-to-voice"
VOICES_FILE, PLAN_FILE = "voices.json", "sound_plan.json"
DESCRIPTION_MAX = 600
SAMPLE_MIN, SAMPLE_MAX = 100, 1000
MIX_FILES = ("audio.wav", "sound.json", "mix_plan.json", "credits.txt", "sound_misses.json")
HIT_BEATS = ("turn", "reveal")
TAIL = 0.6
SLOT_CANDIDATES = 3
SEARCH_WORKERS = 6       # `sound_search_workers`
DOWNLOAD_WORKERS = 6     # `sound_download_workers`

# the Freesound search for each hit type, and what it is for (the plan prompt's {{types}})
HIT_TYPES = {"whoosh": "whoosh transition short", "pop": "cartoon pop", "riser": "short riser",
             "ding": "notification ding", "glitch": "digital glitch short", "impact": "cinematic impact hit"}
HIT_MEANING = {
    "whoosh": "a jump in place or time, or something sliding in",
    "pop": "a light, funny or surprising beat; a card or sticker popping up",
    "riser": "tension building right before a turn lands",
    "ding": "money, a phone, a notification, an answer arriving",
    "glitch": "anything digital, fake or AI going wrong",
    "impact": "the biggest beats: a reveal, a shock, the line people screenshot",
}


# ---------------------------------------------------------------------------------------------- small helpers


def _script(story_id: str) -> dict[str, Any]:
    script = stories.read_json(stories.story_dir(story_id) / "script.json")
    if not isinstance(script, dict) or not script.get("parts"):
        raise KeyError("Write the script first")
    return script


def _bible(raw: dict[str, Any]) -> dict[str, Any]:
    bible = stories.read_json(stories.abs_path(raw["bible"])) if raw.get("bible") else None
    return bible if isinstance(bible, dict) else {}


def _pdir(story_id: str, part: int) -> Path:
    return jobmod.WORK / f"{story_id}-p{part}"


def _url(path: Path, root: Path) -> str | None:
    """`/files/work/<path under work>?v=<mtime>`, or None when the file isn't there."""
    if not path.is_file():
        return None
    return f"/files/work/{path.relative_to(root).as_posix()}?v={int(path.stat().st_mtime)}"


def _vstate(story_id: str) -> dict[str, Any]:
    data = stories.read_json(stories.story_dir(story_id) / VOICES_FILE)
    data = data if isinstance(data, dict) else {}
    return {"narrator": data.get("narrator"), "characters": dict(data.get("characters") or {}),
            "designs": dict(data.get("designs") or {}), "scenes": dict(data.get("scenes") or {})}


def _save_vstate(story_id: str, state: dict[str, Any]) -> None:
    stories.write_json(stories.story_dir(story_id) / VOICES_FILE, state)


def _library_voices() -> list[tuple[str, Any]]:
    """[(voice id, item)] for every non-retired library voice that can speak (ElevenLabs or Chatterbox)."""
    out = []
    for item in library.list_items("voices"):
        vid = voices.voice_id_of(item)
        if vid:
            out.append((vid, item))
    return out


def _ref(vid: str, item) -> VoiceRef:
    return VoiceRef(library_id=item.id, voice_id=vid, name=item.name, sample=item.audio)


def _library_ref(library_id: str) -> VoiceRef | None:
    try:
        item = library.get_item("voices", library_id)
    except KeyError:
        return None
    vid = voices.voice_id_of(item)
    return _ref(vid, item) if vid else None


def _speakers(script: dict[str, Any]) -> dict[str, int]:
    """Speaking characters (everyone but the narrator) in order of first appearance, with their line counts."""
    out: dict[str, int] = {}
    for part in script.get("parts") or []:
        for sc in part.get("scenes") or []:
            for ln in sc.get("lines") or []:
                who = ln.get("speaker") or "narrator"
                if who != "narrator":
                    out[who] = out.get(who, 0) + 1
    return out


def _sentence(text: Any) -> str:
    text = " ".join(str(text or "").split()).rstrip(" ;:,")
    return f"{text[0].upper()}{text[1:]}." if text and text[-1] not in ".!?" else (text[:1].upper() + text[1:])


def _describe(c: dict[str, Any], cid: str, language: str = "hinglish") -> str:
    """A Voice Design starting point from the bible: who they are and how they come across, then the language."""
    name = c.get("name") or library.humanize(cid)
    age = str(c.get("age") or "")
    head = f"{name}, {age if age.startswith('about') else 'about ' + age}" if re.search(r"\d", age) else name
    text = " ".join(filter(None, [_sentence(head), _sentence(c.get("role")), _sentence(c.get("personality")),
                                  lang.spec(language)["voice_note"]]))
    return text[:DESCRIPTION_MAX]


def _narrator_ref(state: dict[str, Any], cfg: dict, language: str = "hinglish") -> VoiceRef:
    ref = _library_ref(state["narrator"]) if state.get("narrator") else None
    if ref:
        return ref
    # config narrator_voice_by_language: {english: <voice id>} picks a default narrator per language
    default = (cfg.get("narrator_voice_by_language") or {}).get(language) or cfg.get("narrator_voice_id") or ""
    for vid, item in _library_voices():
        if vid == default:
            return _ref(vid, item)
    return VoiceRef(library_id="", voice_id=default, name="Narrator", sample=None)


def _character(story_id: str, cid: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """(raw story, script, the character's bible entry) for a speaking character; KeyError otherwise."""
    raw = stories.load_raw(story_id)
    script = _script(story_id)
    if cid not in _speakers(script):
        raise KeyError(cid)
    bible = {c.get("id"): c for c in _bible(raw).get("characters") or []}
    return raw, script, bible.get(cid) or {}


def _guard(raw: dict[str, Any]) -> None:
    for name in ("voices", "sound"):
        if raw["steps"][name]["status"] == "running":
            raise stories.Conflict(f"{stories.STEP_LABELS[name]} is still running")


def _touch(raw: dict[str, Any]) -> None:
    """A voice choice changed: when the voices step already ran, it and the sound step need a redo."""
    def mark(r: dict[str, Any]) -> Any:
        if r["steps"]["voices"]["status"] == "not_started":
            return False
        stories.mark_stale(r, ["voices", "sound"])

    raw["steps"] = stories.update_raw(raw["id"], mark)["steps"]


# --------------------------------------------------------------------------------------------------- voices view


def voices_view(story_id: str) -> StoryVoices:
    raw = stories.load_raw(story_id)
    script = _script(story_id)
    cfg = load_config()
    state = _vstate(story_id)
    bible = {c.get("id"): c for c in _bible(raw).get("characters") or []}
    chars = []
    for cid, count in _speakers(script).items():
        b = bible.get(cid) or {}
        ref = _library_ref(state["characters"][cid]) if state["characters"].get(cid) else None
        design = state["designs"].get(cid)
        chars.append(CharacterVoice(
            id=cid, name=b.get("name") or library.humanize(cid), role=b.get("role") or "", lines=count, voice=ref,
            suggested_description=_describe(b, cid, raw.get("language") or "hinglish"),
            design=VoiceDesign(description=design.get("description", ""), previews=[
                VoicePreview(generated_voice_id=p["generated_voice_id"],
                             audio=_url(stories.story_dir(story_id) / p["file"], stories.WORK) or "")
                for p in design.get("previews") or []]) if design else None))
    parts = []
    for p in script["parts"]:
        n = p["part"]
        pdir = _pdir(story_id, n)
        voiced = voiced_lines(pdir)
        scenes = []
        for sc in p.get("scenes") or []:
            entry = state["scenes"].get(f"{n}:{sc['id']}") or {}
            if voiced is not None:
                rows = [ln for ln in voiced if ln.get("scene") == sc["id"]]
                lines = [VoicedLine(speaker=ln.get("speaker", "narrator"), hinglish=ln.get("hinglish", ""),
                                    start=float(ln["start"]), end=float(ln["end"])) for ln in rows]
            else:
                lines = [VoicedLine(speaker=ln.get("speaker") or "narrator", hinglish=ln.get("hinglish", ""),
                                    start=0.0, end=0.0) for ln in sc.get("lines") or []]
            timed = [ln for ln in lines if ln.end > 0]
            scenes.append(VoicedScene(
                id=sc["id"], place=sc.get("place", ""), note=entry.get("note"), takes=int(entry.get("take") or 0),
                start=min((ln.start for ln in timed), default=0.0), end=max((ln.end for ln in timed), default=0.0),
                lines=lines))
        parts.append(VoicedPart(
            part=n, title=p.get("title", ""), audio=_url(pdir / "audio_voice.wav", jobmod.WORK),
            duration=max((float(ln["end"]) for ln in voiced or []), default=None), scenes=scenes,
            checks=rule_checks.voice_checks(_measured(pdir, "voice_measure.json", "audio_voice.wav"),
                                            *_kind_version(raw, pdir)) if voiced is not None else []))
    return StoryVoices(narrator=_narrator_ref(state, cfg, raw.get("language") or "hinglish"), characters=chars, parts=parts,
                       library=[_ref(vid, item) for vid, item in _library_voices()])


def preset_narrator(story_id: str, library_id: str) -> None:
    """Choose the story's narrator without needing a script (a channel's voice, set when the story is made)."""
    state = _vstate(story_id)
    state["narrator"] = library_id
    _save_vstate(story_id, state)


def set_narrator(story_id: str, library_id: str | None) -> StoryVoices:
    raw = stories.load_raw(story_id)
    _script(story_id)
    _guard(raw)
    if library_id is not None and _library_ref(library_id) is None:
        raise ValueError("Pick a voice from the library that has an ElevenLabs voice ID or a Chatterbox voice")
    state = _vstate(story_id)
    state["narrator"] = library_id
    _save_vstate(story_id, state)
    _touch(raw)
    return voices_view(story_id)


def set_character_voice(story_id: str, cid: str, library_id: str | None) -> StoryVoices:
    raw, _, _ = _character(story_id, cid)
    _guard(raw)
    if library_id is not None and _library_ref(library_id) is None:
        raise ValueError("Pick a voice from the library that has an ElevenLabs voice ID or a Chatterbox voice")
    state = _vstate(story_id)
    state["characters"][cid] = library_id
    _save_vstate(story_id, state)
    _touch(raw)
    return voices_view(story_id)


# ------------------------------------------------------------------------------------------------ voice design


def _eleven_post(path: str, body: dict[str, Any], attempts: int = 4) -> dict[str, Any]:
    """POST JSON to ElevenLabs; retries 409 / 429 / 5xx with a short backoff."""
    req = urllib.request.Request(ELEVEN_API + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"xi-api-key": voice._api_key(), "Content-Type": "application/json"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if (e.code in (409, 429) or e.code >= 500) and attempt < attempts - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            try:
                detail = " ".join(e.read().decode("utf-8", "replace").split())[:200]
            except Exception:  # noqa: BLE001
                detail = ""
            if "blocked_generation" in detail or "safety guidelines" in detail:
                raise StageError("ElevenLabs blocked this voice description under its safety rules. Describe how the "
                                 "voice sounds (age, tone, pace, mood) for an original character.") from e
            hint = " (check ELEVENLABS_API_KEY)" if e.code == 401 else ""
            raise StageError(f"ElevenLabs request failed: HTTP {e.code}{hint} {detail}".strip()) from e
        except urllib.error.URLError as e:
            if attempt < attempts - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise StageError(f"can't reach ElevenLabs: {e.reason}") from e
    raise StageError("ElevenLabs request failed")


def start_design(story_id: str, cid: str, description: str) -> Task:
    raw, _, b = _character(story_id, cid)
    description = (description or "").strip()
    if not description:
        raise ValueError("Describe the voice first")
    name = b.get("name") or library.humanize(cid)
    return tasks.create("design_voice", f"Voice for {name} · {stories._title(raw)}",
                        {"story": story_id, "character": cid, "description": description})


def _sample_text(script: dict[str, Any], cid: str) -> str:
    said = [ln.get("devanagari") or "" for p in script["parts"] for sc in p.get("scenes") or []
            for ln in sc.get("lines") or [] if ln.get("speaker") == cid]
    text = " ".join(t.strip() for t in said if t.strip())
    while len(text) < SAMPLE_MIN:
        text = f"{text} {voices.DEFAULT_SAMPLE}".strip()
    return text[:SAMPLE_MAX]


def design_voice(task: dict, cfg: dict, step: Step) -> dict:
    p = task["params"]
    story_id, cid, description = p["story"], p["character"], p["description"]
    _, script, b = _character(story_id, cid)
    name = b.get("name") or library.humanize(cid)
    step(f"Designing a voice for {name}")
    body = {"voice_description": description, "text": _sample_text(script, cid)}
    model = cfg.get("voice_design_model", "eleven_ttv_v3")
    try:
        res = _eleven_post(DESIGN_PATH, {**body, "model_id": model})
    except StageError as exc:   # v3 design may not be open to every account yet: fall back to the multilingual model
        if model == "eleven_multilingual_ttv_v2" or not re.search(r"HTTP (400|422)", str(exc)):
            raise
        step(f"Designing a voice for {name} (multilingual model)")
        res = _eleven_post(DESIGN_PATH, {**body, "model_id": "eleven_multilingual_ttv_v2"})
    folder = stories.story_dir(story_id) / "voice_design" / cid
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.mp3"):
        old.unlink()
    previews = []
    for pv in res.get("previews") or []:
        gid = pv["generated_voice_id"]
        fname = re.sub(r"[^A-Za-z0-9_-]", "_", gid) + ".mp3"
        (folder / fname).write_bytes(base64.b64decode(pv["audio_base_64"]))
        previews.append({"generated_voice_id": gid, "file": f"voice_design/{cid}/{fname}"})
    if not previews:
        raise StageError("ElevenLabs returned no voice previews")
    state = _vstate(story_id)
    state["designs"][cid] = {"description": description, "previews": previews}
    _save_vstate(story_id, state)
    return {"kind": "story", "id": story_id, "step": "voices"}


def keep_voice(story_id: str, cid: str, generated_voice_id: str, name: str | None = None) -> StoryVoices:
    raw, _, b = _character(story_id, cid)
    _guard(raw)
    state = _vstate(story_id)
    design = state["designs"].get(cid) or {}
    preview = next((p for p in design.get("previews") or [] if p["generated_voice_id"] == generated_voice_id), None)
    if preview is None:
        raise ValueError("That voice isn't one of the previews")
    title = stories._title(raw)
    name = (name or "").strip() or f"{b.get('name') or library.humanize(cid)} ({title})"
    res = _eleven_post(CREATE_PATH, {"voice_name": name, "voice_description": design.get("description", ""),
                                     "generated_voice_id": generated_voice_id,
                                     "labels": {"story": story_id, "character": cid}})
    vid = res["voice_id"]
    item_id = library.new_item_id("voices", name)
    w = library.Writer(library.LIB, "voices", item_id)
    sample = w.copy(stories.story_dir(story_id) / preview["file"], "sample.mp3")
    library.write_studio_item("voices", {
        "id": item_id, "name": name, "look": None, "summary": library.truncate(design.get("description", "")),
        "tags": ["designed"], "preview": None, "audio": f"{sample}?v={int(time.time())}" if sample else None,
        "gallery": [], "palette": [],
        "facts": library._facts([(voices.ID_LABEL, vid), ("Made with", "ElevenLabs Voice Design"),
                                 ("Description", design.get("description", "")), ("Story", title)]),
        "origin": "studio",
    })
    state["characters"][cid] = item_id
    state["designs"].pop(cid, None)
    _save_vstate(story_id, state)
    _touch(raw)
    return voices_view(story_id)


# ------------------------------------------------------------------------------------------------- voices step


def is_estimated(pdir: Path) -> bool:
    """True when the part's line times are the storyboard's estimate from the script, not a voice."""
    env = stories.read_json(pdir / "envelope.json")
    return isinstance(env, dict) and str(env.get("method", "")).startswith("estimated")


def voiced_lines(pdir: Path) -> list[dict[str, Any]] | None:
    """The part's voiced line times; None before it is voiced (the storyboard's estimate doesn't count)."""
    lines = stories.read_json(pdir / "lines.json")
    if not isinstance(lines, list) or not (pdir / "audio_voice.wav").is_file() or is_estimated(pdir):
        return None
    return lines


def voice_matches(job: Job) -> bool:
    """True when the part's voice speaks the script's current lines (same scenes, order and wording)."""
    voiced = voiced_lines(job.dir)
    if voiced is None:
        return False
    part = job.read_json("part.json")
    want = [(sc["id"], i, ln.get("hinglish", "")) for sc in part.get("scenes") or []
            for i, ln in enumerate(sc.get("lines") or [])]
    return want == [(ln.get("scene"), int(ln.get("i", -1)), ln.get("hinglish", "")) for ln in voiced]


def _job_for(story_id: str, part: int, bible: str | None) -> Job:
    job_id = f"{story_id}-p{part}"
    extra = {"story": story_id, "part": part, "scenes": None}
    if Job.exists(job_id):
        job = Job.load(job_id)
        merged = {**job.extra, **extra}
        if merged != job.extra or job.bible != bible:
            job.extra, job.bible = merged, bible
            job.save()
        return job
    job = Job(id=job_id, bible=bible, extra=extra)
    job.save()
    return job


def measure_audio_file(job: Job, which: str) -> dict | None:
    """Measure the part's voice (audio_voice.wav, saved as voice_measure.json) or final mix (audio.wav, saved as
    sound_measure.json) with the reel study's measures, stamped with the audio file's mtime. Advice only: a
    failure is logged and never fails the step."""
    src, out = ("audio_voice.wav", "voice_measure.json") if which == "voice" else ("audio.wav", "sound_measure.json")
    wav = job.path(src)
    job.path(out).unlink(missing_ok=True)
    try:
        if not wav.is_file() or not job.path("words.json").is_file():
            return None
        part = job.read_json("part.json") if job.path("part.json").is_file() else {}
        lines = job.read_json("lines.json") if job.path("lines.json").is_file() else []
        m = rule_checks.measure_audio(wav, job.read_json("words.json"), rule_checks.anatomy_of(part, lines), which)
    except Exception as e:  # noqa: BLE001 - advice only
        print(f"[{which}] couldn't measure {job.id}: {e}")
        return None
    if not m:
        return None
    m.pop("per_word", None)
    m["audio_mtime"] = wav.stat().st_mtime
    job.write_json(out, m)
    return m


def _measured(pdir: Path, name: str, src: str) -> dict | None:
    """The saved measure when it was made on the current audio file, else None."""
    m = stories.read_json(pdir / name)
    f = pdir / src
    if not isinstance(m, dict) or not f.is_file() or m.get("audio_mtime") != f.stat().st_mtime:
        return None
    return m


def _kind_version(raw: dict[str, Any], pdir: Path) -> tuple[dict | None, int | None]:
    plan = stories.read_json(pdir / "plan.json")
    plan = plan if isinstance(plan, dict) else {}
    return plan.get("reel_kind") or stories.reel_kind(raw), plan.get("rulebook_version")


def run_voices(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    story_id = raw["id"]
    script = _script(story_id)
    state = _vstate(story_id)
    narrator = _narrator_ref(state, cfg, raw.get("language") or "hinglish").voice_id
    cast = {}
    for cid, lib_id in state["characters"].items():
        ref = _library_ref(lib_id) if lib_id else None
        if ref:
            cast[cid] = ref.voice_id
    script["voice_id"], script["voices"] = narrator, cast

    numbers = [p["part"] for p in script["parts"]]
    note = (note or "").strip() or None
    if item and item.get("kind") == "scene":
        part = next((p for p in script["parts"] if p["part"] == item.get("part")), None)
        if part is None or not any(sc["id"] == item.get("id") for sc in part.get("scenes") or []):
            raise KeyError(f"part {item.get('part')} scene {item.get('id')}")
        key = f"{part['part']}:{item['id']}"
        state["scenes"][key] = {"note": note, "take": int((state["scenes"].get(key) or {}).get("take") or 0) + 1}
        numbers = [part["part"]]
    elif note:
        for p in script["parts"]:
            for sc in p.get("scenes") or []:
                key = f"{p['part']}:{sc['id']}"
                state["scenes"][key] = {"note": note, "take": int((state["scenes"].get(key) or {}).get("take") or 0) + 1}
    for p in script["parts"]:
        for sc in p.get("scenes") or []:
            entry = state["scenes"].get(f"{p['part']}:{sc['id']}")
            if entry:
                sc["voice_take"] = int(entry.get("take") or 0)
                if entry.get("note"):
                    sc["voice_note"] = entry["note"]
                else:
                    sc.pop("voice_note", None)
            else:
                sc.pop("voice_note", None)
                sc.pop("voice_take", None)
    _save_vstate(story_id, state)
    stories.write_json(stories.story_dir(story_id) / "script.json", script)

    for n in numbers:
        job = _job_for(story_id, n, raw.get("bible"))
        series_part.run(job, cfg)
        step(f"Voicing part {n}")
        planned_on = job.read_json("lines.json") if job.path("lines.json").exists() else None
        voice.synthesize_part(job, cfg, job.read_json("part.json"))
        try:  # advice only: the narrator's measured pace feeds later word budgets
            voice_pace.record(narrator, job.id, job.read_json("lines.json"))
        except Exception:
            pass
        if isinstance(planned_on, list) and retime.retime_job(job.dir, planned_on, cfg):
            step(f"Storyboard of part {n} re-timed to the voice")
        for name in MIX_FILES + ("sound_measure.json",):
            job.path(name).unlink(missing_ok=True)
        measure_audio_file(job, "voice")
    _update_plan(story_id, lambda plan: plan.update(mix_stale=True))


# --------------------------------------------------------------------------------------------------- sound step


def _hit_lines(script: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for p in script["parts"]:
        for sc in p.get("scenes") or []:
            for i, ln in enumerate(sc.get("lines") or []):
                if isinstance(ln, dict) and ln.get("beat") in HIT_BEATS:
                    out.append({"key": f"p{p['part']}:{sc['id']}:{i}", "part": p["part"], "scene": sc["id"], "line": i,
                                "beat": ln["beat"], "text": ln.get("hinglish", ""), "picture": ln.get("picture", "")})
    return out


def _plan_schema() -> dict[str, Any]:
    def obj(props: dict) -> dict:
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    return obj({
        "hits": {"type": "array", "items": obj({"key": {"type": "string"},
                                                "type": {"type": "string", "enum": list(HIT_TYPES)}})},
        "music": obj({"queries": {"type": "array", "items": {"type": "string"}}, "why": {"type": "string"}}),
    })


def _plan_validator(keys: list[str]) -> Callable[[dict], None]:
    def validate(plan: dict) -> None:
        errs = []
        got = [h["key"] for h in plan["hits"]]
        for k in keys:
            if got.count(k) != 1:
                errs.append(f"hits must contain key {k!r} exactly once (found {got.count(k)})")
        for k in sorted(set(got) - set(keys)):
            errs.append(f"hits has an unknown key {k!r}")
        if len(plan["music"]["queries"]) != 3:
            errs.append(f"music.queries must hold exactly 3 queries, not {len(plan['music']['queries'])}")
        if errs:
            raise ValueError("\n".join(errs))

    return validate


def _candidate(c: dict[str, Any]) -> dict[str, Any]:
    return {"freesound_id": c["id"], "name": c.get("name", ""), "username": c.get("username", ""),
            "license": sound.license_label(c.get("license")), "duration": float(c.get("duration") or 0),
            "preview": (c.get("previews") or {}).get("preview-hq-mp3", ""), "license_url": c.get("license", "")}


def _slot(slot_id: str, role: str, label: str, scene: str | None, line: int | None, query: str,
          cands: list[dict[str, Any]], pick: dict[str, Any] | None) -> dict[str, Any]:
    ordered = ([pick] if pick else []) + [c for c in cands if not pick or c["id"] != pick["id"]]
    return {"id": slot_id, "role": role, "label": label, "scene": scene, "line": line, "query": query,
            "candidates": [_candidate(c) for c in ordered[:SLOT_CANDIDATES]], "chosen": pick["id"] if pick else None}


def _cap(text: str, limit: int = 60) -> str:
    text = " ".join((text or "").split())
    return (text[:1].upper() + text[1:])[:limit]


def run_sound(raw: dict[str, Any], cfg: dict, note: str | None, item: dict[str, Any] | None, step: Step) -> None:
    """The Sound step: `prepare_sound` (needs the script) then `mix_sound` (needs the voice and the picture cuts).
    The studio's own run does both here; an unattended run starts each as soon as its inputs exist."""
    story_id = raw["id"]
    script = _script(story_id)
    for p in script["parts"]:
        if voiced_lines(_pdir(story_id, p["part"])) is None:
            raise ValueError("Voice the story first")
    if not (item and item.get("kind") == "mix"):
        prepare_sound(raw, cfg, step, note=note)
    mix_sound(raw, cfg, step)


def _update_plan(story_id: str, fn: Callable[[dict[str, Any]], Any]) -> dict[str, Any] | None:
    """Change sound_plan.json under the story's lock (voices, prepare and mix all write it, possibly at once).
    `fn(plan)` changes it in place; nothing happens when the plan doesn't exist yet."""
    with stories.story_lock(story_id):
        path = stories.story_dir(story_id) / PLAN_FILE
        plan = stories.read_json(path)
        if not isinstance(plan, dict):
            return None
        fn(plan)
        stories.write_json(path, plan)
        return plan


def _part_lines(story_id: str, n: int) -> list[dict[str, Any]] | None:
    """The part's line times (the voice's, or the storyboard's estimate); None before either exists."""
    lines = stories.read_json(_pdir(story_id, n) / "lines.json")
    return lines if isinstance(lines, list) and lines else None


def _scene_needs(story_id: str, script: dict[str, Any], cfg: dict) -> list[dict[str, Any]]:
    """The ambience and effect slots the script asks for, one per scene or sfx line. They need no hit planning, so
    their searches can start at once. Without line times yet (nothing voiced or estimated) every scene counts and an
    ambience may be any length (it loops); the mix keeps only the scenes and lines that exist."""
    needs: list[dict[str, Any]] = []
    for p in script["parts"]:
        n = p["part"]
        lines = _part_lines(story_id, n)
        by_line = {(ln["scene"], ln["i"]): ln for ln in lines} if lines else None
        wins = {w["scene"]: w for w in sound.scene_windows(lines)} if lines else None
        for sc in p.get("scenes") or []:
            amb = (sc.get("ambience") or "").strip()
            if amb and (wins is None or sc["id"] in wins):
                cap = sound.mixv(cfg, "mix_amb_min_cap")
                w = wins[sc["id"]] if wins else None
                needs.append({"key": f"p{n}:{sc['id']}:amb", "role": "ambience", "scene": sc["id"], "line": None,
                              "label": "Ambience", "query": amb, "variants": sound.query_variants(amb), "desc": amb,
                              "min": min(w["end"] - w["start"], cap) if w else cap, "max": sound.mixv(cfg, "mix_amb_max"),
                              "slot_role": "ambience", "part": n, "place": sc.get("place")})
            seen_lines: set[int] = set()
            for fx in sc.get("sfx") or []:
                text = (fx.get("sound") or "").strip()
                li = fx.get("line")
                known = ((sc["id"], li) in by_line) if by_line is not None else (
                    isinstance(li, int) and 0 <= li < len(sc.get("lines") or []))
                if not text or not known or li in seen_lines or sound.is_voice_like(text):
                    continue
                seen_lines.add(li)
                needs.append({"key": f"p{n}:{sc['id']}:fx{li}", "role": "sfx", "scene": sc["id"], "line": li,
                              "label": _cap(text), "query": text, "variants": sound.query_variants(text),
                              "desc": text, "min": sound.mixv(cfg, "mix_sfx_min"), "max": sound.mixv(cfg, "mix_sfx_max"),
                              "slot_role": "sfx", "part": n})
    return needs


def _setting(cfg: dict, key: str, default: int) -> int:
    try:
        return max(1, int(cfg.get(key, default)))
    except (TypeError, ValueError):
        return default


def prepare_sound(raw: dict[str, Any], cfg: dict, step: Step, note: str | None = None) -> dict[str, Any]:
    """The first half of the Sound step: everything that needs only the script. The plan call (hit types and music),
    every Freesound search (started at once, in parallel, answers kept per machine), the judge's picks and the
    downloads (into the machine's cache, in parallel). Reads script.json, the bible's mood, the look's reference
    sound, the channel, the earlier plan (the creator's bed pick), each part's lines.json when it exists, and (with a
    reference and every part voiced) the picture cuts. Writes only `sound_plan.json`: the slots, their candidates and
    picks, `mix_stale: true` and `hits_on`. Returns the plan.

    `hits_on` says where the hits were planned: "voice" (on the voiced line times; today's way) or "script" (a
    reference wants hits on cuts, and the voice and storyboard weren't there yet: the plan call saw the script's
    turn and reveal lines, and `mix_sound` places the rest)."""
    story_id = raw["id"]
    folder = stories.story_dir(story_id)
    script = _script(story_id)
    bible = _bible(raw)
    story_info = bible.get("story") or {}
    mood = story_info.get("mood", "")
    ref = _reference(raw, cfg, step)          # the reference reels' measured sound, or None (decision 0036)
    channel = _channel(raw)
    style = sound_match.bed_style(stories.reel_kind(raw).get("genre"), mood, ref,
                                  ((channel or {}).get("sound") or {}).get("bed_words"))
    settings = sound_match.settings(ref, cfg) if ref else {}
    cfg = {**cfg, **settings}
    sound.configure(cfg)
    voiced = all(voiced_lines(_pdir(story_id, p["part"])) is not None for p in script["parts"])
    pending = ref is not None and not voiced
    hit_lines = _hit_lines(script) if ref is None or pending else _reference_moments(story_id, script, ref, cfg)

    empty = sound.EmptyLog()            # queries that found nothing: what holds all their words isn't searched
    counts: dict[str, int] = {}

    def search(need: dict[str, Any]) -> list[dict[str, Any]]:
        stats: dict[str, int] = {}
        out = sound.candidates_for(need["variants"], need["min"], need["max"], set(), limit=12, empty=empty, stats=stats)
        for k, v in stats.items():
            counts[k] = counts.get(k, 0) + v
        return out

    members = sound_family.family(raw) if cfg.get("sound_family_reuse", True) else []
    scene_needs = _scene_needs(story_id, script, cfg)
    reused = _reuse_room_tones(scene_needs, members, float(cfg.get("sound_family_match", 0.5)))
    pool = ThreadPoolExecutor(max_workers=_setting(cfg, "sound_search_workers", SEARCH_WORKERS))
    try:
        # the scene searches don't wait for the plan call; a room tone the family already chose isn't searched
        found = {n["key"]: pool.submit(search, n) for n in scene_needs if n["key"] not in reused}
        step("Planning the hits and music")
        lines_text = "\n".join(_moment_line(h) for h in hit_lines)
        types_text = "\n".join(f"- {t}: {HIT_MEANING[t]}" for t in HIT_TYPES)
        llm = LLM(cfg, folder / "llm")
        chosen_plan = llm.ask(
            "studio_sound_plan", {"genre": story_info.get("genre", ""), "mood": mood, "lines": lines_text,
                                  "types": types_text, "reference": sound_match.reference_text(ref) if ref else "",
                                  "bed_style": sound_match.style_text(style)},
            schema=_plan_schema(), model=cfg["model_default"], effort="low", max_tokens=8000,
            validate=_plan_validator([h["key"] for h in hit_lines]), retries=2, note=note)
        type_of = {h["key"]: h["type"] for h in chosen_plan["hits"]}
        used_types = [t for t in HIT_TYPES if t in type_of.values() or (pending and t in PENDING_TYPES)]

        step("Finding sounds on Freesound")
        music_desc = f"instrumental music bed under narration: {mood}"
        if sound_match.style_words(style):
            music_desc += f" (style: {sound_match.style_words(style)})"
        if ref and _bed_words(ref):
            music_desc += f" (like the reference reels: {_bed_words(ref)})"
        needs: list[dict[str, Any]] = [{
            "key": "music", "role": "music", "scene": "all", "line": None, "label": "Music bed",
            "query": ", ".join(chosen_plan["music"]["queries"]), "variants": chosen_plan["music"]["queries"],
            "desc": music_desc, "min": 20.0, "max": 600.0, "slot_role": "music",
            "part": None}]
        for t in used_types:
            needs.append({"key": f"hit:{t}", "role": "sfx", "scene": "all", "line": None, "label": t.capitalize(),
                          "query": HIT_TYPES[t], "variants": sound.query_variants(HIT_TYPES[t]), "desc": HIT_TYPES[t],
                          "min": sound.mixv(cfg, "mix_sfx_min"), "max": sound.mixv(cfg, "mix_hit_search_max"),
                          "slot_role": "hit", "part": None})
        found.update({n["key"]: pool.submit(search, n) for n in needs})
        needs += scene_needs
        for need in needs:
            need["cands"] = reused[need["key"]]["cands"] if need["key"] in reused else found[need["key"]].result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if ref or style.get("words") or style.get("tone"):
        # the music candidates that suit the story's kind of music and mood first, then tempo, key and loops
        needs[0]["cands"] = sound_match.rank(needs[0]["cands"], ref, style)
    old_plan = stories.read_json(folder / PLAN_FILE)
    seeds = _known_beds(raw, old_plan if isinstance(old_plan, dict) else None, channel, members)
    if seeds:        # the creator's pick, an earlier story's bed, the channel's bed: kept first, then the search
        ids = {c["id"] for _, c in seeds}
        needs[0]["cands"] = [c for _, c in seeds] + [c for c in needs[0]["cands"] if c["id"] not in ids]
    picks = sound.judge(cfg, SimpleNamespace(llm_dir=folder / "llm"), [n for n in needs if n["key"] not in reused])
    picks.update({k: r["pick"] for k, r in reused.items()})
    if seeds:
        picks["music"] = seeds[0][1]
    elif ref and not sound_match.use_music(ref):
        picks["music"] = None        # nothing plays under the reference reels' voices: no bed unless the creator picks one
    files = [(c["id"], (c.get("previews") or {}).get("preview-hq-mp3")) for c in picks.values() if c]
    if cfg.get("sound_prefetch_background"):
        # only the picks are fetched (alternates when the creator chooses one); nothing waits for them before the mix,
        # which asks for the same files and waits for one still downloading (`sound.cached_preview` fetches each once)
        threading.Thread(target=_prefetch, args=(files, cfg), name=f"sound-prefetch-{story_id}").start()
    else:
        _prefetch(files, cfg)

    slots = {n["key"]: _slot(n["key"], n["slot_role"], n["label"], n["scene"] if n["slot_role"] in ("ambience", "sfx")
                             else None, n["line"] if n["slot_role"] == "sfx" else None, n["query"], n["cands"],
                             picks.get(n["key"])) for n in needs}
    for k, r in reused.items():
        slots[k]["reused_from"] = r["from"]
    plan: dict[str, Any] = {"music": slots["music"], "hits": {t: slots[f"hit:{t}"] for t in used_types},
                            "parts": {}, "mix_stale": True, "hits_on": "script" if pending else "voice",
                            "rulebook_version": rulebook.version(), "reel_kind": cfg.get("reel_kind"),
                            "music_source": seeds[0][0] if seeds else "search"}
    if seeds and seeds[0][0] == "creator":
        plan["music_pick"] = old_plan["music_pick"]
    plan["searches"] = {"searched": counts.get("searched", 0), "skipped": counts.get("skipped", 0),
                        "room_tones_reused": len(reused)}
    if ref:
        plan["reference"] = _plan_reference(ref, settings)
    for p in script["parts"]:
        n = p["part"]
        plan["parts"][str(n)] = {
            "slots": [slots[need["key"]] for need in needs if need["part"] == n],
            "hits": [_plan_hit(h, type_of[h["key"]]) for h in hit_lines if h["part"] == n and h["key"] in type_of]}
    with stories.story_lock(story_id):
        stories.write_json(folder / PLAN_FILE, plan)
    return plan


PENDING_TYPES = ("whoosh", "impact")        # always searched when the cuts aren't known yet: a cut or the end needs one
# the hit type a moment gets when the plan call didn't see it (it saw only the script's turn and reveal lines)
_MOMENT_TYPE = {"reveal": "impact", "end": "impact", "turn": "whoosh", "cut": "whoosh"}


def _prefetch(files: list[tuple[int, str | None]], cfg: dict) -> None:
    """Download sounds (Freesound id, preview url) into the machine's cache, side by side, each once. A failure
    here is left for the mix, which asks again and reports it."""
    unique = {fid: url for fid, url in files if url}

    def get(item: tuple[int, str]) -> None:
        try:
            sound.cached_preview(item[0], item[1])
        except Exception as exc:  # noqa: BLE001
            print(f"[sound] couldn't fetch {item[0]} yet: {exc}")

    if not unique:
        return
    with ThreadPoolExecutor(max_workers=min(len(unique), _setting(cfg, "sound_download_workers", DOWNLOAD_WORKERS))) as pool:
        list(pool.map(get, unique.items()))


def mix_sound(raw: dict[str, Any], cfg: dict, step: Step) -> None:
    """The second half of the Sound step: everything that needs the voice and the picture. With a reference and hits
    still planned on the script (`hits_on: "script"`) it places them on the voiced lines and the storyboard's cuts, then
    mixes every part and measures it. Reads sound_plan.json (made by `prepare_sound`), the script, each part's
    voice (`audio_voice.wav`, `lines.json`, `part.json`), `plan.json` (the cuts) and the machine's sound cache.
    Writes, per part, `audio.wav`, `sound.json`, `mix_plan.json`, `credits.txt`, `sound_misses.json`,
    `sound_measure.json`, `sound_design.json` and `sound/`; in sound_plan.json only the hits (when placed) and
    `mix_stale: false`."""
    story_id = raw["id"]
    script = _script(story_id)
    for p in script["parts"]:
        if voiced_lines(_pdir(story_id, p["part"])) is None:
            raise ValueError("Voice the story first")
    plan = stories.read_json(stories.story_dir(story_id) / PLAN_FILE)
    if not isinstance(plan, dict):
        raise ValueError("Run Sound first")
    sound.configure(cfg)
    ref = plan.get("reference")
    if ref:
        cfg = {**cfg, **(ref.get("settings") or {})}
    if ref and plan.get("hits_on") == "script":
        _place_hits(story_id, script, plan, cfg)
    _mix_all(story_id, cfg, script, plan, step)


def _place_hits(story_id: str, script: dict[str, Any], plan: dict[str, Any], cfg: dict) -> None:
    """Hits planned on the script only: place them like the reference does (on the voiced lines and the cuts) and give
    each a type, the plan call's where it saw the line, else the usual one for that kind of moment (a cut or a turn a
    whoosh, a reveal or the end an impact), else any type that has a sound."""
    moments = _reference_moments(story_id, script, {"pooled": plan["reference"]["pooled"]}, cfg)
    have = [t for t in HIT_TYPES if _chosen((plan.get("hits") or {}).get(t))]
    planned: dict[str, str] = {}
    for n, pp in (plan.get("parts") or {}).items():
        for h in pp.get("hits") or []:
            if h.get("scene") is not None and h.get("line") is not None:
                planned[f"p{n}:{h['scene']}:{h['line']}"] = h["type"]
    for p in script["parts"]:
        n = p["part"]
        hits = []
        for m in (m for m in moments if m["part"] == n):
            kind = planned.get(m["key"]) or next((t for t in (_MOMENT_TYPE.get(m["beat"]), *have) if t in have), None)
            if kind:
                hits.append(_plan_hit(m, kind))
        plan["parts"].setdefault(str(n), {"slots": [], "hits": []})["hits"] = hits
    plan["hits_on"] = "voice"

    def save(p: dict[str, Any]) -> None:
        p["parts"], p["hits_on"] = plan["parts"], "voice"

    _update_plan(story_id, save)


# ------------------------------------------------------------------------------- the reference reels (decision 0036)


def _reference(raw: dict[str, Any], cfg: dict, step: Step) -> dict[str, Any] | None:
    """The story's reference sound: its look's reels, else the reel study's best reels of its format. A reference that
    can't be found or measured never stops the step: the sound is then planned as before."""
    try:
        return sound_profile.for_story(raw, cfg, step)
    except Exception as exc:  # noqa: BLE001
        print(f"[sound] no reference sound for {raw['id']}: {exc}")
        return None


def _channel(raw: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return channels.get_channel(raw["channel"]) if raw.get("channel") else None
    except KeyError:
        return None


def _as_search_result(c: dict[str, Any], why: str) -> dict[str, Any]:
    """A kept bed (the shape the plan stores a candidate in) as a Freesound search result, for the pick and the mix."""
    return {"id": c["freesound_id"], "name": c.get("name", ""), "username": c.get("username", ""),
            "license": c.get("license_url") or c.get("license") or "", "duration": float(c.get("duration") or 0),
            "previews": {"preview-hq-mp3": c.get("preview") or ""}, "tags": [], "description": "",
            "_fit": 1.0, "_fit_reason": why}


def _known_beds(raw: dict[str, Any], old_plan: dict[str, Any] | None,
                channel: dict[str, Any] | None, members: list[str] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """Music beds to offer before any search, best first: the creator's pick for this story (kept from the last Sound
    run), the bed of the nearest story of its family (the story whose cast this one uses, else the one before it, else
    another story made from the same world: a series keeps its bed), the channel's own bed."""
    out: list[tuple[str, dict[str, Any]]] = []
    pick = (old_plan or {}).get("music_pick")
    if isinstance(pick, dict) and pick.get("freesound_id"):
        out.append(("creator", _as_search_result(pick, "your pick for this story")))
    if raw.get("cast_from"):
        found = sound_family.bed(members or [raw["cast_from"]])
        if found:
            why = ("the bed of the story this cast comes from" if found[0] == raw["cast_from"]
                   else "the bed of an earlier story with this cast")
            out.append(("series", _as_search_result(found[1], why)))
    bed = ((channel or {}).get("sound") or {}).get("bed")
    if isinstance(bed, dict) and bed.get("freesound_id"):
        out.append(("channel", _as_search_result(bed, "the channel's bed")))
    seen: set[int] = set()
    return [(k, c) for k, c in out if not (c["id"] in seen or seen.add(c["id"]))]


def _reuse_room_tones(needs: list[dict[str, Any]], members: list[str],
                      least: float = 0.5) -> dict[str, dict[str, Any]]:
    """The scenes whose place an earlier story of the family gave a room tone in a scene that reads alike (`least`:
    the share of this scene's words the earlier description must hold): {need key: {pick, cands, from}}. The pick is
    that story's room tone and the alternates its other candidates (the creator can still change it)."""
    if not members:
        return {}
    tones = sound_family.room_tones(members)
    out: dict[str, dict[str, Any]] = {}
    for n in needs:
        if n["role"] != "ambience":
            continue
        t = sound_family.tone_for(n.get("place"), n["desc"], n["min"], tones, least)
        if not t:
            continue
        why = f"the room tone {t['story']} used here"
        pick = _as_search_result(sound_family.chosen(t["slot"]), why)
        others = [_as_search_result(c, why) for c in t["slot"].get("candidates") or [] if c["freesound_id"] != pick["id"]]
        out[n["key"]] = {"pick": pick, "cands": [pick, *others],
                         "from": {"story": t["story"], "scene": t["scene"], "place": n.get("place")}}
    return out


def _plan_reference(ref: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """What the sound plan keeps of the reference: enough to mix and show it again without measuring anything."""
    return {"source": ref["source"], "reels": ref.get("reels") or [], "tracks": ref.get("tracks") or [],
            "notes": ref.get("notes") or [], "pooled": ref["pooled"], "settings": settings,
            "describe": sound_match.describe(ref)}


def _bed_words(ref: dict[str, Any]) -> str:
    bed = (ref.get("pooled") or {}).get("bed") or {}
    words = [m["label"].lower().replace(" music", "") for m in bed.get("moods") or []][:2]
    words += [g.lower() for g in bed.get("genres") or []][:2]
    if bed.get("steady_beat") and bed.get("tempo_bpm"):
        words.append(f"about {round(bed['tempo_bpm'])} BPM")
    elif bed.get("kind") == "music" and bed.get("steady_beat") is False:
        words.append("no steady beat")
    return ", ".join(words) or (str(bed["kind"]) if bed.get("kind") else "")


def _part_total(pdir: Path, lines: list[dict[str, Any]]) -> float:
    """The part's length: its voice file (it carries the outro's silence), else the last line plus the tail."""
    try:
        return sound._wav_nframes(pdir / "audio_voice.wav") / voice.SR
    except Exception:  # noqa: BLE001
        return max(float(ln["end"]) for ln in lines) + TAIL


def _shots(pdir: Path) -> list[dict[str, Any]] | None:
    plan = stories.read_json(pdir / "plan.json")
    return plan.get("shots") if isinstance(plan, dict) and plan.get("shots") else None


def _reference_moments(story_id: str, script: dict[str, Any], ref: dict[str, Any], cfg: dict) -> list[dict[str, Any]]:
    """The moments that get a hit, placed like the reference's hits (on its beats, cuts and lines, as often); a part
    the reference can't place (no hit rate measured) keeps the classic turn and reveal lines."""
    classic = _hit_lines(script)
    out: list[dict[str, Any]] = []
    for p in script["parts"]:
        n = p["part"]
        pdir = _pdir(story_id, n)
        lines = stories.read_json(pdir / "lines.json") or []
        placed = sound_match.place_hits(ref, p, lines, _shots(pdir), _part_total(pdir, lines), cfg) if lines else None
        if placed is None:
            out += [h for h in classic if h["part"] == n]
            continue
        for m in placed:
            beat = m.get("beat") or ""
            at = "cut" if beat == "cut" else "end" if beat == "end" else "line"
            out.append({"key": m["key"], "part": n, "scene": m.get("scene"), "line": m.get("line"),
                        "beat": beat if at != "line" else (beat or "line"), "at": at, "t": round(float(m["t"]), 3),
                        "shot": m.get("shot"), "text": m.get("text") or "", "picture": m.get("picture") or ""})
    return out


def _moment_line(h: dict[str, Any]) -> str:
    if h.get("at") == "cut":
        return f"{h['key']} · picture cut at {h['t']:.1f} s · {h['text'] or '(between lines)'} — a new shot"
    if h.get("at") == "end":
        return f"{h['key']} · end · after the last line — the reel's last moment (a sting)"
    return f"{h['key']} · {h['beat']} · {h['text']} — {h['picture']}"


def _plan_hit(h: dict[str, Any], kind: str) -> dict[str, Any]:
    if h.get("at") in ("cut", "end"):
        return {"scene": None, "line": None, "type": kind, "beat": h["beat"], "at": h["at"], "t": h["t"],
                "shot": h.get("shot"), "text": h.get("text") or ""}
    return {"scene": h["scene"], "line": h["line"], "type": kind, "beat": h["beat"]}


def _chosen(slot: dict[str, Any] | None) -> dict[str, Any] | None:
    if not slot or slot.get("chosen") is None:
        return None
    return next((c for c in slot.get("candidates") or [] if c["freesound_id"] == slot["chosen"]), None)


def _as_pick(c: dict[str, Any]) -> dict[str, Any]:
    return {"id": c["freesound_id"], "name": c["name"], "username": c["username"],
            "license": c.get("license_url") or c["license"], "duration": c["duration"]}


def _mix_all(story_id: str, cfg: dict, script: dict[str, Any], plan: dict[str, Any], step: Step) -> None:
    """Every part mixed at the same time: each is its own job folder, and a mix is mostly waiting on ffmpeg."""
    numbers = [p["part"] for p in script["parts"]]
    step(f"Mixing {len(numbers)} part{'' if len(numbers) == 1 else 's'}")
    with ThreadPoolExecutor(max_workers=max(1, len(numbers))) as pool:
        futures = [pool.submit(_mix_part, story_id, n, cfg, plan, (plan.get("parts") or {}).get(str(n)) or {})
                   for n in numbers]
        for f in futures:
            f.result()
    plan["mix_stale"] = False
    _update_plan(story_id, lambda p: p.update(mix_stale=False))


def _mix_part(story_id: str, n: int, cfg: dict, plan: dict[str, Any], pplan: dict[str, Any]) -> None:
    _mix_job(Job.load(f"{story_id}-p{n}"), cfg, plan, pplan)


def _mix_job(job: Job, cfg: dict, plan: dict[str, Any], pplan: dict[str, Any]) -> None:
    """Mix one job folder (a part, or a hook variant of it) from the story's sound plan. With reference reels
    (decision 0036) the bed follows their moves, the mix is measured like them and its levels corrected toward theirs."""
    part = job.read_json("part.json")
    lines = job.read_json("lines.json")
    ref = plan.get("reference")
    if ref:
        cfg = {**cfg, **(ref.get("settings") or {})}
    sounds = _sounds_for(job, cfg, plan, pplan, part, lines)
    job.write_json("sound.json", sounds)
    job.path("credits.txt").write_text(sound.credits_text(sounds))
    job.write_json("sound_misses.json", [])
    if not ref:
        sound.mix(job, cfg, part, lines, sounds)
        measure_audio_file(job, "sound")
        return
    moves = sound_match.bed_moves({"pooled": ref["pooled"]}, _beat_lines(part, lines), _part_total(job.dir, lines), cfg)
    sound.mix(job, cfg, part, lines, sounds, moves=moves)
    passes = [{"settings": {k: _level(cfg, k) for k in MATCH_KEYS}}]
    ours = measure_design(job)
    for _ in range(int(sound_match.num(cfg, "match_correct_passes"))):
        fix = sound_match.corrections(ref["pooled"], ours, cfg) if ours else {}
        roles = {s["role"] for s in sounds}
        if not roles & {"music", "ambience"}:    # no bed to turn up or down
            fix.pop("mix_music_db", None)
        if "sfx" not in roles:
            fix.pop("mix_hit_db", None)
        if not fix:
            break
        cfg = {**cfg, **_corrected(cfg, fix)}
        passes[-1]["corrections"] = fix
        sounds = _sounds_for(job, cfg, plan, pplan, part, lines)
        job.write_json("sound.json", sounds)
        sound.mix(job, cfg, part, lines, sounds, moves=moves)
        passes.append({"settings": {k: _level(cfg, k) for k in MATCH_KEYS}})
        ours = measure_design(job)
    mp = job.read_json("mix_plan.json") if job.path("mix_plan.json").is_file() else {}
    mp["match"] = {"source": ref["source"], "passes": passes,
                   "compare": sound_match.compare(ref["pooled"], ours) if ours else []}
    job.write_json("mix_plan.json", mp)
    measure_audio_file(job, "sound")


MATCH_KEYS = ("mix_music_db", "mix_ambience_db", "mix_duck_db", "mix_hit_db")
# the range a correction may move each level in (the rulebook's match_* numbers)
_RANGE = {"mix_music_db": ("match_music_db_min", "match_music_db_max"), "mix_hit_db": ("match_sfx_db_min", "match_sfx_db_max"),
          "mix_duck_db": (None, "match_duck_db_max"), "mix_ambience_db": ("match_music_db_min", "match_music_db_max")}


def _corrected(cfg: dict, fix: dict[str, float]) -> dict[str, float]:
    """The levels moved by a correction, inside the rulebook's ranges. The bed between lines is the music and the
    ambience together, so a bed correction moves both."""
    out = {}
    if "mix_music_db" in fix:
        fix = {**fix, "mix_ambience_db": fix["mix_music_db"]}
    for key, delta in fix.items():
        if key not in _RANGE:
            continue
        lo_key, hi_key = _RANGE[key]
        lo = sound_match.num(cfg, lo_key) if lo_key else 0.0
        out[key] = round(max(lo, min(sound_match.num(cfg, hi_key), _level(cfg, key) + float(delta))), 1)
    return out


def _level(cfg: dict, key: str) -> float:
    """A mix level; the hits' own level (set by reference reels) falls back to the sound effects' level."""
    if key == "mix_hit_db":
        return float(cfg.get("mix_hit_db", sound.mixv(cfg, "mix_sfx_db")))
    return float(sound.mixv(cfg, key))


def _beat_lines(part: dict[str, Any], lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """lines.json rows with each line's beat from part.json."""
    beats = {(sc["id"], i): (ln.get("beat") or "") for sc in part.get("scenes") or []
             for i, ln in enumerate(sc.get("lines") or []) if isinstance(ln, dict)}
    return [{**ln, "beat": beats.get((ln["scene"], ln["i"]), "")} for ln in lines]


def design_anatomy(part: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Our part's beats in the reel study's anatomy shape, so our mix is measured exactly like a reference reel."""
    rows = _beat_lines(part, lines)
    hook = next((ln for ln in rows if ln["beat"] == "hook"), None)
    reveal = next((ln for ln in rows if ln["beat"] == "reveal"), None)
    return {"read": {
        "hook": {"t": float(hook["start"])} if hook else {},
        "turns": [{"t": float(ln["start"]), "kind": "turn"} for ln in rows if ln["beat"] == "turn"],
        "payoff": {"t": float(reveal["start"])} if reveal else {},
        "beats": [{"t0": float(ln["start"]), "t1": float(ln["end"]), "role": ln["beat"]} for ln in rows
                  if ln["beat"] in ("hook", "cta", "rehook", "proof", "item")]}}


def measure_design(job: Job) -> dict[str, Any] | None:
    """Our final mix measured with the reference reels' sound measure (saved as sound_design.json, stamped with the
    audio's mtime). Advice and correction only: a failure is logged and never fails the step."""
    wav = job.path("audio.wav")
    try:
        part = job.read_json("part.json")
        lines = job.read_json("lines.json")
        words = job.read_json("words.json").get("words") if job.path("words.json").is_file() else None
        cuts = [float(s["start"]) for s in _shots(job.dir) or [] if float(s["start"]) > 0.05]
        m = sound_profile._game("sound_design").measure_file(wav, words=words, anatomy=design_anatomy(part, lines),
                                                             cuts=cuts or None)
    except Exception as e:  # noqa: BLE001 - advice only
        print(f"[sound] couldn't measure the mix of {job.id} like the reference: {e}")
        return None
    if not m:
        return None
    m["audio_mtime"] = wav.stat().st_mtime
    job.write_json("sound_design.json", m)
    return m


def _sounds_for(job: Job, cfg: dict, plan: dict[str, Any], pplan: dict[str, Any], part: dict[str, Any],
                lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """sound.json for one job: the plan's picks placed on this job's own line times and cuts, at the config's levels."""
    by_line = {(ln["scene"], ln["i"]): ln for ln in lines}
    sdir = job.path("sound")
    sdir.mkdir(parents=True, exist_ok=True)

    def fetch(c: dict[str, Any]) -> str:
        dest = sdir / f"{c['freesound_id']}.mp3"
        sound.fetch_preview(c["freesound_id"], c["preview"], dest)
        return f"sound/{dest.name}"

    chosen = [_chosen(plan.get("music")), *(_chosen(s) for s in pplan.get("slots") or []),
              *(_chosen((plan.get("hits") or {}).get(h["type"])) for h in pplan.get("hits") or [])]
    # the files this mix will use that aren't in the folder yet, fetched side by side
    _prefetch([(c["freesound_id"], c.get("preview")) for c in chosen
               if c and not (sdir / f"{c['freesound_id']}.mp3").is_file()], cfg)

    sounds: list[dict[str, Any]] = []
    total = max(ln["end"] for ln in lines) + TAIL
    music = _chosen(plan.get("music"))
    if music:
        sounds.append(sound._record("music", None, None, plan["music"]["query"], _as_pick(music), fetch(music),
                                    0.0, total, sound.mixv(cfg, "mix_music_db")))
    wins = {w["scene"]: w for w in sound.scene_windows(lines)}
    sfx_on: set[tuple[str, int]] = set()
    for slot in pplan.get("slots") or []:
        c = _chosen(slot)
        if not c:
            continue
        if slot["role"] == "ambience" and slot["scene"] in wins:
            w = wins[slot["scene"]]
            sounds.append(sound._record("ambience", slot["scene"], None, slot["query"], _as_pick(c), fetch(c),
                                        w["start"], w["end"], sound.mixv(cfg, "mix_ambience_db")))
        elif slot["role"] == "sfx" and (slot["scene"], slot["line"]) in by_line:
            start = by_line[(slot["scene"], slot["line"])]["start"]
            sounds.append(sound._record("sfx", slot["scene"], slot["line"], slot["query"], _as_pick(c), fetch(c),
                                        start, start + min(c["duration"], sound.mixv(cfg, "mix_sfx_max")), sound.mixv(cfg, "mix_sfx_db")))
            sfx_on.add((slot["scene"], slot["line"]))
    ref = plan.get("reference")
    lead_risers = bool(ref) and sound_match.bed_moves({"pooled": ref["pooled"]}, [], 1.0, cfg).get("riser_lead")
    shots = {s["id"]: s for s in _shots(job.dir) or []} if ref else {}
    for h in pplan.get("hits") or []:
        slot = (plan.get("hits") or {}).get(h["type"])
        c = _chosen(slot)
        if not c:
            continue
        at = h.get("at") or "line"
        if at == "line":
            ln = by_line.get((h["scene"], h["line"]))
            if ln is None or (h["scene"], h["line"]) in sfx_on:
                continue
            t = float(ln["start"])
        elif at == "cut":           # the cut's time in this job's own (re-timed) storyboard; a cut it lacks gets nothing
            shot = shots.get(h.get("shot"))
            if shot is None:
                continue
            t = float(shot["start"])
        else:                       # the sting: right after the last word, as the bed stops
            t = max(float(ln["end"]) for ln in lines) + sound_match.num(cfg, "match_end_cut_after_s")
        if lead_risers and h["type"] == "riser":      # a riser builds into its moment and ends on it
            dur = min(float(c["duration"]), sound_match.num(cfg, "match_riser_max_s"))
            start, end = max(0.0, t - dur), t
        else:
            start = max(0.0, t - (0.0 if at == "end" else sound.mixv(cfg, "mix_hit_lead")))
            end = start + min(c["duration"], sound.mixv(cfg, "mix_hit_play_max"))
        sounds.append(sound._record("sfx", h.get("scene"), h.get("line"), slot["query"], _as_pick(c), fetch(c), start,
                                    end, _level(cfg, "mix_hit_db")
                                    + (sound.mixv(cfg, "mix_reveal_boost_db") if h.get("beat") == "reveal" else 0)))
    return sounds


# --------------------------------------------------------------------------------------------------- sound view


def _slot_model(slot: dict[str, Any]) -> SoundSlot:
    return SoundSlot(**{**slot, "candidates": [SoundCandidate(**c) for c in slot.get("candidates") or []]})


def sound_view(story_id: str) -> StorySound:
    raw = stories.load_raw(story_id)
    script = _script(story_id)
    plan = stories.read_json(stories.story_dir(story_id) / PLAN_FILE)
    plan = plan if isinstance(plan, dict) else None
    lines_of: dict[int, list] = {}
    parts = []
    for p in script["parts"]:
        n = p["part"]
        audio = _url(_pdir(story_id, n) / "audio.wav", jobmod.WORK)
        if plan is None:
            parts.append(SoundPart(part=n, title=p.get("title", ""), audio=audio))
            continue
        if n not in lines_of:
            lines_of[n] = stories.read_json(_pdir(story_id, n) / "lines.json") or []
        text = {(ln["scene"], ln["i"]): ln.get("hinglish", "") for ln in lines_of[n]}
        pp = (plan.get("parts") or {}).get(str(n)) or {}
        ref = plan.get("reference")
        ours = _measured(_pdir(story_id, n), "sound_design.json", "audio.wav") if ref else None
        parts.append(SoundPart(
            part=n, title=p.get("title", ""), audio=audio, slots=[_slot_model(s) for s in pp.get("slots") or []],
            checks=rule_checks.sound_checks(_measured(_pdir(story_id, n), "sound_measure.json", "audio.wav"),
                                            *_kind_version(raw, _pdir(story_id, n))),
            hits=[HitLine(scene=h.get("scene"), line=h.get("line"), type=h["type"], at=h.get("at") or "line",
                          t=h.get("t"), text=(h.get("text") or "") if h.get("at") in ("cut", "end")
                          else text.get((h["scene"], h["line"]), ""))
                  for h in pp.get("hits") or []],
            match=[SoundMatchRow(**r) for r in sound_match.compare(ref["pooled"], ours)] if ours else []))
    if plan is None:
        return StorySound(planned=False, parts=parts)
    return StorySound(
        planned=True, music=_slot_model(plan["music"]) if plan.get("music") else None,
        hits=[_slot_model(plan["hits"][t]) for t in HIT_TYPES if t in (plan.get("hits") or {})], parts=parts,
        mix_stale=bool(plan.get("mix_stale")), reference=_reference_model(plan.get("reference")))


def _reference_model(ref: dict[str, Any] | None) -> SoundReference | None:
    if not ref:
        return None
    src = ref.get("source") or {}
    return SoundReference(
        source=src.get("kind") or "study", label=src.get("label") or "",
        reels=[SoundReferenceReel(**{k: r.get(k) for k in SoundReferenceReel.model_fields}) for r in ref.get("reels") or []],
        applied=[LookApplied(**a) for a in ref.get("describe") or [] if a.get("label") != "Learnt from"],
        tracks=[SoundTrack(**{k: t.get(k) for k in SoundTrack.model_fields}) for t in ref.get("tracks") or []],
        notes=list(ref.get("notes") or []))


def choose_sound(story_id: str, slot_id: str, freesound_id: int | None) -> StorySound:
    raw = stories.load_raw(story_id)
    if raw["steps"]["sound"]["status"] == "running":
        raise stories.Conflict("Sound is still running")
    plan = stories.read_json(stories.story_dir(story_id) / PLAN_FILE)
    if not isinstance(plan, dict):
        raise KeyError(slot_id)
    everything = [plan.get("music"), *(plan.get("hits") or {}).values(),
                  *(s for pp in (plan.get("parts") or {}).values() for s in pp.get("slots") or [])]
    slot = next((s for s in everything if s and s["id"] == slot_id), None)
    if slot is None:
        raise KeyError(slot_id)
    if freesound_id is not None and freesound_id not in [c["freesound_id"] for c in slot["candidates"]]:
        raise ValueError("That sound isn't one of this slot's candidates")
    slot["chosen"] = freesound_id
    if slot["id"] == "music":      # the creator's pick: the next Sound run keeps it first
        pick = _chosen(slot)
        if pick:
            plan["music_pick"], plan["music_source"] = pick, "creator"
        else:
            plan.pop("music_pick", None)
    plan["mix_stale"] = True
    stories.write_json(stories.story_dir(story_id) / PLAN_FILE, plan)
    if raw["steps"]["sound"]["status"] == "approved":
        stories.set_step(story_id, "sound", "review")
    return sound_view(story_id)
