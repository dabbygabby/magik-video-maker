"""Suggest a story's format (the kind of reel) from the start of its source."""
from __future__ import annotations

from typing import Any

from reelgen import rulebook, story_length
from reelgen.llm import LLM
from reelgen.studio import library, stories
from reelgen.studio.schemas import KindSuggestion

SOURCE_CHARS = 6000
FORMAT_HELP = {
    "list": "a numbered set of tips or items",
    "story": "a narrative with characters and turns",
    "explainer": "explains how or why something works",
    "demo": "shows a product or tool being used",
    "skit": "an acted dialogue scene",
    "opinion": "argues a take",
    "news": "reports something that happened",
    "other": "none of the above",
}


def _source_text(source: Any) -> str:
    if source.kind == "brief":
        return source.brief.strip()[:SOURCE_CHARS]
    path = stories._validate_transcript(source.transcript)
    return " ".join(s["text"] for s in stories.load_transcript(path))[:SOURCE_CHARS].strip()


def suggest_kind(source: Any, cfg: dict) -> KindSuggestion:
    text = _source_text(source)
    if not text:
        raise ValueError("There is no text in that source to read")
    schema = {"type": "object", "additionalProperties": False, "required": ["format", "length_s", "why"],
              "properties": {"format": {"type": "string", "enum": list(rulebook.FORMATS)},
                             "length_s": {"type": "integer", "enum": list(story_length.PRESETS)},
                             "why": {"type": "string"}}}
    formats = "\n".join(f"- {f}: {FORMAT_HELP[f]}" for f in rulebook.FORMATS)
    data = LLM(cfg, library.LIB / ".kind" / "llm").ask(
        "studio_kind_suggest", {"source": text, "formats": formats}, schema=schema,
        model=cfg["model_default"], effort="low", max_tokens=2000)
    return KindSuggestion(format=data["format"], length_s=data["length_s"], why=data["why"])
