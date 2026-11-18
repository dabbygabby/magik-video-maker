"""Style directions (bang-motion style families mapped onto our pipeline).

Each direction has prose for the prompts in `prompts/styles/<name>.md` ("## House style" goes into the bible prompt,
"## Sets" into the set-angle prompt) and render tokens here that the composer applies (grain, vignette, dust,
caption treatment). A story picks its direction when its bible is made (`scripts/new_story_bible.py --style`);
the bible records it as `style.direction`.
"""
from __future__ import annotations

import re

from reelgen.config import ROOT

DEFAULT = "dark_storybook"

RENDER = {
    # the original look: low-key, grain, vignette, dust motes, white captions on a dark scrim
    "dark_storybook": {"grain": True, "vignette": True, "dust": True, "caption": "scrim", "caption_band_dark": True},
    # bang-motion cartoon stage: clean flat bright worlds, no texture or vignette, captions on white cards
    "cartoon_stage": {"grain": False, "vignette": False, "dust": False, "caption": "card", "caption_band_dark": False},
}


def names() -> list[str]:
    return sorted(p.stem for p in (ROOT / "prompts" / "styles").glob("*.md"))


def section(name: str, title: str) -> str:
    """The text under '## <title>' in prompts/styles/<name>.md."""
    path = ROOT / "prompts" / "styles" / f"{name}.md"
    if not path.exists():
        raise ValueError(f"unknown style direction {name!r}; choose from {', '.join(names())}")
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(title)}\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        raise ValueError(f"prompts/styles/{name}.md has no '## {title}' section")
    return m.group(1).strip()


def direction(bible: dict | None) -> str:
    return ((bible or {}).get("style") or {}).get("direction") or DEFAULT


def render_tokens(bible: dict | None) -> dict:
    return dict(RENDER.get(direction(bible), RENDER[DEFAULT]))
