"""Library voices: ElevenLabs voices (added by voice id) and Chatterbox voices (local; reelgen/chatterbox.py, listed by
the harvest from assets/voices/chatterbox/voices.json); regenerate a voice's sample line."""
from __future__ import annotations

import base64
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from reelgen import chatterbox, voice
from reelgen.config import load_config
from reelgen.job import StageError
from reelgen.studio import library
from reelgen.studio.library import Writer, _facts, new_item_id
from reelgen.studio.schemas import LibraryItem

DEFAULT_SAMPLE = "नमस्ते! आज मैं आपको एक ऐसी कहानी सुनाने वाला हूँ, जो आपने पहले कभी नहीं सुनी।"
VOICE_URL = "https://api.elevenlabs.io/v1/voices/{voice_id}"
SHARED_URL = "https://api.elevenlabs.io/v1/shared-voices?page_size=20&search={voice_id}"
ADD_SHARED_URL = "https://api.elevenlabs.io/v1/voices/add/{owner}/{voice_id}"
ID_LABEL = "ElevenLabs voice ID"
CHATTERBOX_LABEL = "Chatterbox voice"


def elevenlabs_id(item: LibraryItem) -> str | None:
    return next((f.value for f in item.facts if f.label == ID_LABEL), None)


def voice_id_of(item: LibraryItem) -> str | None:
    """The id a story speaks with: the item's ElevenLabs voice id, or its `chatterbox:<name>`."""
    return elevenlabs_id(item) or next((f.value for f in item.facts if f.label == CHATTERBOX_LABEL), None)


def _fetch_voice(voice_id: str) -> dict:
    req = urllib.request.Request(VOICE_URL.format(voice_id=voice_id), headers={"xi-api-key": voice._api_key()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            raise ValueError("ElevenLabs has no voice with that ID") from e
        hint = " (check ELEVENLABS_API_KEY)" if e.code in (401, 403) else ""
        raise StageError(f"ElevenLabs voice lookup failed: HTTP {e.code}{hint}") from e
    except urllib.error.URLError as e:
        raise StageError(f"can't reach ElevenLabs: {e.reason}") from e


def _eleven_json(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                 headers={"xi-api-key": voice._api_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = " ".join(e.read().decode("utf-8", "replace").split())[:200]
        raise StageError(f"ElevenLabs request failed: HTTP {e.code} {detail}".strip()) from e
    except urllib.error.URLError as e:
        raise StageError(f"can't reach ElevenLabs: {e.reason}") from e


def _shared_voice(voice_id: str) -> dict | None:
    """The voice in ElevenLabs' shared Voice Library, when the id is one of those."""
    found = _eleven_json(SHARED_URL.format(voice_id=urllib.parse.quote(voice_id)))
    return next((v for v in found.get("voices") or [] if v.get("voice_id") == voice_id), None)


def _find_voice(voice_id: str) -> tuple[str, dict]:
    """(the id to speak with, its details). A shared Voice Library voice is added to the account first: ElevenLabs
    only speaks with voices in the account, and a pasted library id isn't one until it is added."""
    try:
        return voice_id, _fetch_voice(voice_id)
    except ValueError:
        shared = _shared_voice(voice_id)
        if not shared:
            raise
    added = _eleven_json(ADD_SHARED_URL.format(owner=shared["public_owner_id"], voice_id=voice_id),
                         {"new_name": shared.get("name") or voice_id})
    vid = added.get("voice_id") or voice_id
    return vid, _fetch_voice(vid)


def _sample(voice_id: str, text: str, model: str, dest) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if chatterbox.is_voice(voice_id):
        wav = dest.with_name(dest.stem + ".tmp.wav")
        try:
            chatterbox.speak_file(voice_id, text, wav, load_config())
            p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", str(wav), "-ac", "1",
                                "-c:a", "libmp3lame", "-b:a", "96k", str(dest)], capture_output=True, text=True)
            if p.returncode != 0:
                raise StageError(f"ffmpeg could not encode the sample: {p.stderr[-300:]}")
        finally:
            wav.unlink(missing_ok=True)
        return
    data = voice._tts_request(voice_id, model, text, "", "")
    dest.write_bytes(base64.b64decode(data["audio_base64"]))


def add_voice(voice_id: str, text: str | None = None) -> LibraryItem:
    """Look the voice up on ElevenLabs, render a sample line and add it as a studio voice item."""
    for item in library.list_items("voices", include_retired=True):
        if elevenlabs_id(item) == voice_id:
            raise ValueError(f"Already in the library as {item.name}")
    voice_id, info = _find_voice(voice_id)
    name = info.get("name") or f"Voice {voice_id[:6]}"
    labels = {k: str(v) for k, v in (info.get("labels") or {}).items() if v}
    cfg = load_config()
    text = text or DEFAULT_SAMPLE
    item_id = new_item_id("voices", name)
    w = Writer(library.LIB, "voices", item_id)
    _sample(voice_id, text, cfg["tts_model"], w.dir / "sample.mp3")
    summary = info.get("description") or " · ".join(labels.values())
    return library.write_studio_item("voices", {
        "id": item_id, "name": name, "look": None, "summary": library.truncate(summary), "tags": list(labels.values()),
        "preview": None, "audio": f"{w.url('sample.mp3')}?v={int(time.time())}", "gallery": [], "palette": [],
        "facts": _facts([(ID_LABEL, voice_id), ("Model", cfg["tts_model"]),
                         ("Labels", ", ".join(f"{k}: {v}" for k, v in labels.items())), ("Sample line", text)]),
        "origin": "studio",
    })


def voice_sample(item_id: str, text: str) -> LibraryItem:
    """Render `text` in this voice and make it the item's sample (kept across re-harvests)."""
    item = library.get_item("voices", item_id)
    voice_id = voice_id_of(item)
    if not voice_id:
        raise ValueError("This voice has no ElevenLabs ID or Chatterbox voice")
    w = Writer(library.LIB, "voices", item.id)
    _sample(voice_id, text, load_config()["tts_model"], w.dir / "sample-studio.mp3")
    return library.set_override("voices", item.id, audio=f"{w.url('sample-studio.mp3')}?v={int(time.time())}")
