"""ElevenLabs voices in the library: add by voice id, regenerate the sample line."""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request

from reelgen import voice
from reelgen.config import load_config
from reelgen.job import StageError
from reelgen.studio import library
from reelgen.studio.library import Writer, _facts, new_item_id
from reelgen.studio.schemas import LibraryItem

DEFAULT_SAMPLE = "नमस्ते! आज मैं आपको एक ऐसी कहानी सुनाने वाला हूँ, जो आपने पहले कभी नहीं सुनी।"
VOICE_URL = "https://api.elevenlabs.io/v1/voices/{voice_id}"
ID_LABEL = "ElevenLabs voice ID"


def elevenlabs_id(item: LibraryItem) -> str | None:
    return next((f.value for f in item.facts if f.label == ID_LABEL), None)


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


def _sample(voice_id: str, text: str, model: str, dest) -> None:
    data = voice._tts_request(voice_id, model, text, "", "")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(base64.b64decode(data["audio_base64"]))


def add_voice(voice_id: str, text: str | None = None) -> LibraryItem:
    """Look the voice up on ElevenLabs, render a sample line and add it as a studio voice item."""
    for item in library.list_items("voices", include_retired=True):
        if elevenlabs_id(item) == voice_id:
            raise ValueError(f"Already in the library as {item.name}")
    info = _fetch_voice(voice_id)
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
    voice_id = elevenlabs_id(item)
    if not voice_id:
        raise ValueError("This voice has no ElevenLabs ID")
    w = Writer(library.LIB, "voices", item.id)
    _sample(voice_id, text, load_config()["tts_model"], w.dir / "sample-studio.mp3")
    return library.set_override("voices", item.id, audio=f"{w.url('sample-studio.mp3')}?v={int(time.time())}")
