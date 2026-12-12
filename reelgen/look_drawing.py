"""A look's drawing level: flat (every look so far) or rich (decision 0055).

A look whose style.json says `"drawing": "rich"` (the first is `ink_horror`) is drawn as a semi-realistic illustration:
real proportions and faces, inked outlines of varying width, cel shading lit by one named light, detailed places,
fog, glow and grain. Its drawings may use SVG filters, clip paths, masks and patterns and may be bigger; every other
look is drawn exactly as before.

How it reaches the drawing calls, without touching the prompt files a running job reads:

- `apply(cfg, look)` (in `stories.story_cfg`, after the look's motion) puts `drawing_variant: "rich"`, the look's
  reference frames (`drawing_refs`) and its rig switch (`hose_rig`) into the story's config;
- `LLM.render_prompt` swaps the lines `prompts/variants/rich.yaml` names in each drawing prompt before filling it
  (`patch_prompt`); a line that no longer matches is skipped and the variant's rules are appended instead;
- `LLM.ask` adds the look's reference frames to a drawing call's images (for the level of finish only) and gives the
  call room to answer (`call_overrides`: at least high effort and 64k tokens);
- the SVG checks take `svgkit.Limits` from `limits(cfg)`: the extra elements and the bigger byte caps, and a rich
  drawing's effects are moved into one root <defs> before it is checked (`svgkit.hoist_defs`, in `design._draw`);
- `rig_convert.convert` gives no rubber-hose rig when the look says `"hose": false`.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

from reelgen.config import ROOT

log = logging.getLogger(__name__)

VARIANTS = ROOT / "prompts" / "variants"
KEY = "drawing_variant"
REFS_KEY = "drawing_refs"
HOSE_KEY = "hose_rig"
RICH = "rich"
# the prompts that draw (or regroup) a picture: these get the look's reference frames and the bigger budget
DRAWING_PROMPTS = frozenset({"s4_character_svg", "s4_view_svg", "s4_height_svg", "s4_pose_svg", "s4_rig_upgrade",
                             "s4_drag_parts", "s4_prop_svg", "s4_prop_view_svg", "s4_set_angle", "s4_set_height"})
# the ones that draw from a brief (not from an approved drawing of the same thing): only these see the references;
# a view, pose or height is drawn from the character's own drawing, whose finish it must keep
REF_PROMPTS = frozenset({"s4_character_svg", "s4_prop_svg", "s4_set_angle"})
MIN_TOKENS = 64000
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MIN_EFFORT = "high"
MAX_REFS = 6
# real proportions put a face at about half the share of the figure a flat look's big head has, so a close-up needs
# about twice the zoom to reach the same face size (rule storyboard.framing-sizes); a look may set its own
RICH_ZOOM_MAX = 6.0


def _look_style(look: str) -> dict:
    from reelgen import styles
    try:
        data = json.loads((styles.LIB_LOOKS / look / "style.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    st = data.get("style") if isinstance(data, dict) else None
    return st if isinstance(st, dict) else {}


def variant_of(look: str | None) -> str | None:
    """"rich" for a look drawn as a rich illustration, else None (flat, as every look before)."""
    if not look:
        return None
    v = _look_style(look).get("drawing")
    return v if v == RICH else None


def refs_of(look: str) -> list[str]:
    """The look's reference frames (look.json `refs`, relative to the look's folder), as absolute paths."""
    from reelgen import styles
    folder = styles.LIB_LOOKS / look
    try:
        meta = json.loads((folder / "look.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    refs = meta.get("refs") if isinstance(meta, dict) else None
    out = [str(folder / r) for r in refs or [] if isinstance(r, str) and (folder / r).is_file()]
    return out[:MAX_REFS]


def apply(cfg: dict, look: str | None) -> dict:
    """The story's config with its look's drawing level (unchanged for a flat look)."""
    v = variant_of(look)
    if not v:
        return cfg
    style = _look_style(look)
    out = {**cfg, KEY: v, REFS_KEY: refs_of(look)}
    if style.get("hose") is False:
        out[HOSE_KEY] = False
    zoom = float(style.get("framing_zoom_max") or RICH_ZOOM_MAX)
    out["framing_zoom_max"] = max(float(cfg.get("framing_zoom_max") or 0), zoom)
    return out


def apply_bible(cfg: dict, bible: dict | None) -> dict:
    """Same, from a bible's style direction (paths that have a bible but no story config)."""
    style = (bible or {}).get("style") if isinstance(bible, dict) else None
    look = style.get("direction") if isinstance(style, dict) else None
    return apply(cfg, look) if isinstance(look, str) and look and not (cfg or {}).get(KEY) else cfg


def variant(cfg: dict | None) -> str | None:
    v = (cfg or {}).get(KEY)
    return v if v == RICH else None


def hose_allowed(cfg: dict | None) -> bool:
    """False when the look says its characters keep their drawn limbs (no rubber-hose rig)."""
    return (cfg or {}).get(HOSE_KEY) is not False


# ------------------------------------------------------------------------------------------------ prompts
@lru_cache(maxsize=4)
def _load(name: str, mtime: float) -> dict:
    import yaml
    data = yaml.safe_load((VARIANTS / f"{name}.yaml").read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def patches(var: str) -> dict:
    path = VARIANTS / f"{var}.yaml"
    try:
        return _load(var, path.stat().st_mtime).get("prompts") or {}
    except (OSError, ValueError) as e:
        log.warning("drawing variant %s unreadable: %s", var, e)
        return {}


def patch_prompt(cfg: dict | None, name: str, text: str) -> str:
    """The prompt file's text with the variant's replacements (unchanged for a flat look or a prompt it doesn't
    name). A replacement whose line is gone is appended at the end, under a heading that says it wins."""
    var = variant(cfg)
    if not var:
        return text
    missed = []
    for p in patches(var).get(name) or []:
        find, repl = p.get("find") or "", p.get("replace") or ""
        if find and text.count(find) == 1:
            text = text.replace(find, repl)
        elif find:
            log.warning("drawing variant %s: %s no longer has %r", var, name, find[:60])
            missed.append(repl)
    if missed:
        text = text.rstrip() + "\n\n## This look's drawing rules (they win over any rule above)\n\n" + "\n".join(missed) + "\n"
    return text


def ref_images(cfg: dict | None, name: str) -> list[Path]:
    if not variant(cfg) or name not in REF_PROMPTS:
        return []
    return [Path(p) for p in (cfg or {}).get(REFS_KEY) or [] if Path(p).is_file()]


def call_overrides(cfg: dict | None, name: str, effort: str | None, max_tokens: int) -> tuple[str | None, int]:
    """A rich drawing needs more room: at least high effort and 64k tokens (the probe's drawings took 6-10 min)."""
    if not variant(cfg) or name not in DRAWING_PROMPTS:
        return effort, max_tokens
    if effort is None or (effort in EFFORTS and EFFORTS.index(effort) < EFFORTS.index(MIN_EFFORT)):
        effort = MIN_EFFORT
    return effort, max(max_tokens, MIN_TOKENS)


def limits(cfg: dict | None):
    """The SVG checks' limits for the story's look."""
    from reelgen import svgkit
    return svgkit.RICH if variant(cfg) else svgkit.FLAT
