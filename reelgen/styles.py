"""Style directions (looks): the built-in ones and the ones made in the studio.

A built-in direction has prose for the prompts in `prompts/styles/<name>.md` ("## House style" goes into the bible
prompt, "## Sets" into the set-angle prompt, "## Motion" into the compose prompt) and render tokens in `RENDER` that the
composer applies (grain, vignette, dust, caption treatment, texture). A look made in the studio (Library → Looks →
New look) lives in `library/looks/<id>/`: `look.md` (the same three sections), `render.json` (render tokens, merged over
the defaults), `look.json` (`{"status": "draft" | "ready", ...}`) and `style.json` (the bible style block the drawing
prompts read). A studio look can be picked for a story as soon as its `look.md` and `style.json` exist, draft or
approved (decision 0027): approving it only marks it reviewed. A look still being written can't be picked.
A story picks its direction when its bible is made; the bible records it as `style.direction`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from reelgen.config import ROOT

LIB_LOOKS = ROOT / "library" / "looks"   # studio-made looks (tests point this at a temp folder)

# code-made textures the composer can lay over the frame (see composer.texture_layer)
TEXTURES = ("none", "paper", "halftone", "hatch", "riso")
TEXTURE_BLENDS = ("multiply", "overlay", "soft-light", "screen")
DEFAULT_TEXTURE = {"kind": "none", "strength": 0.0, "scale": 1.0, "blend": "multiply"}
CAPTIONS = ("scrim", "card")

DEFAULT = "dark_storybook"

RENDER = {
    # the original look: low-key, grain, vignette, dust motes, white captions on a dark scrim
    "dark_storybook": {"grain": True, "vignette": True, "dust": True, "caption": "scrim", "caption_band_dark": True,
                       "hook_style": "pill"},
    # bang-motion cartoon stage: clean flat bright worlds, no texture or vignette, captions on white cards
    "cartoon_stage": {"grain": False, "vignette": False, "dust": False, "caption": "card", "caption_band_dark": False,
                      "hook_style": "pill"},
}
# hook_style: "pill" (the accent card that settles and leaves) | "meme" (a full-width white band with the premise in black
# at the top, up for the whole reel, like the meme reels that open on their premise as text)
HOOK_STYLES = ("pill", "meme")


def _builtin() -> list[str]:
    return sorted(p.stem for p in (ROOT / "prompts" / "styles").glob("*.md"))


def studio_status(name: str) -> str | None:
    """"draft" or "ready" for a look made in the studio; None for a built-in or unknown look."""
    if not (LIB_LOOKS / name / "look.md").is_file():
        return None
    try:
        meta = json.loads((LIB_LOOKS / name / "look.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "draft"
    return "ready" if isinstance(meta, dict) and meta.get("status") == "ready" else "draft"


def usable(name: str) -> bool:
    """A studio look whose files are written (look.md and style.json), whether it is a draft or approved."""
    return (LIB_LOOKS / name / "look.md").is_file() and (LIB_LOOKS / name / "style.json").is_file()


def names(include_drafts: bool = False) -> list[str]:
    """Looks a story can use: the built-ins plus every studio look whose files are written (draft or ready).
    `include_drafts` also lists studio looks that have prose but no style block yet."""
    built = _builtin()
    folders = [md.parent.name for md in LIB_LOOKS.glob("*/look.md")]
    studio = [n for n in folders if n not in built and (include_drafts or usable(n))]
    return built + sorted(studio)


def _prose(name: str) -> Path:
    path = ROOT / "prompts" / "styles" / f"{name}.md"
    return path if path.exists() else LIB_LOOKS / name / "look.md"


def section(name: str, title: str) -> str:
    """The text under '## <title>' in the look's prose (prompts/styles/<name>.md, or a studio look's look.md)."""
    path = _prose(name)
    if not path.exists():
        raise ValueError(f"unknown style direction {name!r}; choose from {', '.join(names())}")
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(title)}\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        raise ValueError(f"the {name} look has no '## {title}' section")
    return m.group(1).strip()


def direction(bible: dict | None) -> str:
    return ((bible or {}).get("style") or {}).get("direction") or DEFAULT


def render_tokens(bible: dict | None) -> dict:
    """The composer's switches for the bible's look: grain, vignette, dust, caption ("scrim" | "card"),
    caption_band_dark and texture ({kind, strength, scale, blend}; kind "none" adds nothing)."""
    return look_tokens(direction(bible))


def look_tokens(name: str) -> dict:
    out = dict(RENDER.get(name, RENDER[DEFAULT]))
    out["texture"] = dict(DEFAULT_TEXTURE)
    try:
        own = json.loads((LIB_LOOKS / name / "render.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        own = None
    if isinstance(own, dict):
        tex = own.get("texture") if isinstance(own.get("texture"), dict) else {}
        out.update({k: v for k, v in own.items() if k in out and k != "texture"})
        out["texture"].update({k: v for k, v in tex.items() if k in DEFAULT_TEXTURE})
    return out
