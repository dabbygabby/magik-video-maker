"""Character turnarounds (decision 0030): besides the front drawing, every character is drawn three-quarter (about
45°), side (90°, a profile) and back (180°), each turned towards the viewer's RIGHT; the kit mirrors a drawing for
the other side. Claude draws each from the approved front drawing (`prompts/s4_view_svg.md`, `design.ensure_views`)
and code checks it is the same character before it is kept: the same height, head size and ground line, a width that
fits the turn, and the front's colours.

Every view keeps the cast contract's groups so the kit can animate it (blinks, mouths, arms, legs). Parts a turn
hides may be empty: the far eye in a profile, the whole face from behind.
"""
from __future__ import annotations

import re

VIEWS = ("three_quarter", "side", "back")
LABELS = {"front": "Front", "three_quarter": "Three-quarter", "side": "Side", "back": "Back"}

_STRUCTURE = """```
<g id="body" data-pivot="300 880">
  <g id="leg-l" data-pivot="X Y">…</g> <g id="leg-r" data-pivot="X Y">…</g>   ← hips{legs}
  … torso, clothing …
  <g id="arm-l" data-pivot="X Y" data-hand="X Y">…</g>                      ← {arm_l}
  <g id="arm-r" data-pivot="X Y" data-hand="X Y">…</g>                      ← {arm_r}
  <g id="head" data-pivot="X Y"> … <g id="brows"/> <g id="eyes"><g id="eye-l"/><g id="eye-r"/></g>
     <g id="mouth-closed"/> <g id="mouth-half" opacity="0"/> <g id="mouth-open" opacity="0"/> … accessories … </g>
</g>
```"""

SPECS: dict[str, dict] = {
    "three_quarter": {
        "label": "three-quarter view",
        "brief": ("body and face turned about 40° towards the viewer's right, so we see the front of the face "
                  "and a bit of its left side, the far eye slightly smaller, the nose pointing right"),
        "structure": _STRUCTURE.format(legs="", arm_l="far arm, partly behind the torso", arm_r="near arm"),
        "faces": "All the face groups are drawn: both eyes (the far one smaller), brows and the three mouths.",
        "width": (0.6, 1.15),
        "empty": (),
    },
    "side": {
        "label": "side view (a profile)",
        "brief": ("a true side profile, the whole character turned 90° to face the viewer's RIGHT: one side of "
                  "the face with the nose, lips and chin in silhouette, one ear, the near eye only, the hair's side "
                  "shape; the body is narrower than from the front (shoulders and hips seen edge-on); the near arm "
                  "hangs in front of the torso and the far arm is mostly hidden behind it; the near leg is in front "
                  "of the far leg"),
        "structure": _STRUCTURE.format(legs=" (leg-l = the far leg, drawn first; leg-r = the near leg)",
                                       arm_l="far arm, drawn BEFORE the torso so the torso covers most of it",
                                       arm_r="near arm, drawn after the torso"),
        "faces": ("Face groups: `eye-r` is the near eye; `eye-l` is the far eye, hidden behind the face, so leave "
                  "`<g id=\"eye-l\"/>` empty. The brows and the three mouths sit on the profile's edge (a mouth seen "
                  "from the side: closed = a short line, half = a small notch, open = a wedge)."),
        "width": (0.35, 1.0),
        "empty": ("eye-l",),
    },
    "back": {
        "label": "back view",
        "brief": ("seen from behind (turned 180°): the back of the head (hair covers it; no face is visible), the back "
                  "of the outfit, the arms hanging at the sides and the legs as from the front, heels towards us"),
        "structure": _STRUCTURE.format(legs="", arm_l="the arm on the viewer's left",
                                       arm_r="the arm on the viewer's right"),
        "faces": ("No face shows from behind: keep the face groups as EMPTY groups (`<g id=\"brows\"/>`, "
                  "`<g id=\"eyes\"><g id=\"eye-l\"/><g id=\"eye-r\"/></g>`, `<g id=\"mouth-closed\"/>`, "
                  "`<g id=\"mouth-half\" opacity=\"0\"/>`, `<g id=\"mouth-open\" opacity=\"0\"/>`) so the animation "
                  "finds them; the head group holds the back of the head and the hair."),
        "width": (0.75, 1.25),
        "empty": ("brows", "eyes", "eye-l", "eye-r", "mouth-closed", "mouth-half", "mouth-open"),
    },
}

HEIGHT_TOL = 0.10      # a view's height may differ from the front's by at most 10%
HEAD_TOL = 0.22        # ... its head height by at most 22% (a profile head is a different shape)
GROUND_TOL = 15        # ... and its feet may sit at most 15 units off the front's ground line
COLOUR_NEAR = 48.0     # RGB distance under which a colour counts as one of the front's
COLOUR_SHARE = 0.7     # at least 70% of the view's colour uses must be the front's colours

_HEX = re.compile(r"""(?:fill|stroke|stop-color)\s*=\s*["'](#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)["']""")


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def colours(svg: str) -> list[tuple[int, int, int]]:
    """Every fill / stroke / gradient-stop colour use in the drawing (repeats count)."""
    return [_rgb(m.group(1)) for m in _HEX.finditer(svg or "")]


def colour_share(front_svg: str, view_svg: str) -> float:
    """The share of the view's colour uses that are (close to) one of the front's colours."""
    front, view = set(colours(front_svg)), colours(view_svg)
    if not view or not front:
        return 1.0
    near = sum(1 for c in view if min(sum((a - b) ** 2 for a, b in zip(c, f)) ** 0.5 for f in front) <= COLOUR_NEAR)
    return near / len(view)


def match_problems(view: str, front_m: dict, view_m: dict, front_svg: str, view_svg: str) -> list[str]:
    """Why this view is not the same character as the front drawing ([] = it is)."""
    probs: list[str] = []
    fb, vb = front_m.get("bbox"), view_m.get("bbox")
    if not fb or not vb:
        return probs
    fh, vh = float(fb[3]), float(vb[3])
    if fh > 0 and abs(vh / fh - 1) > HEIGHT_TOL:
        probs.append(f"the figure is {vh:.0f} units tall but the front view is {fh:.0f}: keep the same height "
                     f"(within {HEIGHT_TOL:.0%})")
    lo, hi = SPECS[view]["width"]
    fw, vw = float(fb[2]), float(vb[2])
    if fw > 0 and not lo <= vw / fw <= hi:
        probs.append(f"the figure is {vw:.0f} units wide, {vw / fw:.0%} of the front view's {fw:.0f}; a "
                     f"{SPECS[view]['label']} should be {lo:.0%}-{hi:.0%} of it")
    fbot, vbot = float(fb[1]) + fh, float(vb[1]) + vh
    if abs(vbot - fbot) > GROUND_TOL:
        probs.append(f"the feet end at y={vbot:.0f} but the front view's at y={fbot:.0f}: "
                     "stand on the same ground line")
    fhead, vhead = (front_m.get("parts") or {}).get("head"), (view_m.get("parts") or {}).get("head")
    if fhead and vhead and fhead[3] > 0 and abs(vhead[3] / fhead[3] - 1) > HEAD_TOL:
        probs.append(f"the head is {vhead[3]:.0f} units tall but the front view's is {fhead[3]:.0f}: keep the head the "
                     "same size")
    share = colour_share(front_svg, view_svg)
    if share < COLOUR_SHARE:
        probs.append(f"only {share:.0%} of the colours are the front view's: reuse the front drawing's exact palette "
                     "(skin, hair, outfit, accents)")
    return probs


def prompt_variables(view: str) -> dict[str, str]:
    s = SPECS[view]
    return {"view_label": s["label"], "view_brief": s["brief"], "structure": s["structure"], "faces": s["faces"]}
