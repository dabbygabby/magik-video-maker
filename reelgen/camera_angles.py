"""Camera angles pick the drawing (decision 0031, phase 2 of the angles work).

Each set angle knows where its camera stands around the place: `front` (0°), `three_quarter` (45° round to the
place's right), `side` (90°), `reverse` (180°), or `three_quarter_left` / `side_left` (the other side). The
storyboard says where each character FACES in the place, as seen from the front camera (`heading`: `camera`,
`camera_right`, `right`, `away_right`, `away`, `away_left`, `left`, `camera_left`). Code turns the two into the
drawing and its mirroring (reelgen/views.py: front, three_quarter, side, back; the turned views face the viewer's right,
`facing: left` mirrors them):

    relative = heading - camera;  |relative| < 22.5° front, < 67.5° three-quarter, < 112.5° side, else back;
    relative > 0 faces the viewer's right, < 0 the left.

So the same blocking reads right from every camera: two people facing each other are seen face-on at 45° as
three-quarters, from the side as profiles, and from behind one of them over the shoulder. A character without the
drawing an angle needs gets the nearest it has (back -> side -> three-quarter -> front). A shot without headings
keeps the planner's own view and facing.
"""
from __future__ import annotations

CAMERAS = {"front": 0, "three_quarter": 45, "side": 90, "reverse": 180, "three_quarter_left": -45, "side_left": -90}
HEADINGS = {"camera": 0, "camera_right": 45, "right": 90, "away_right": 135, "away": 180, "away_left": -135,
            "left": -90, "camera_left": -45}
CAMERA_LABELS = {"front": "front", "three_quarter": "45° from the right", "side": "side, from the right",
                 "reverse": "reverse (from behind the place)", "three_quarter_left": "45° from the left",
                 "side_left": "side, from the left"}
FALLBACK = {"front": ("front",), "three_quarter": ("three_quarter", "front"),
            "side": ("side", "three_quarter", "front"), "back": ("back", "side", "three_quarter", "front")}


def camera_of(name: str, angle: dict | None) -> str:
    """A set angle's camera: its own `camera`, else read from its name (`reverse`, `side`, `45` / `three_quarter`)."""
    cam = (angle or {}).get("camera")
    if cam in CAMERAS:
        return cam
    n = (name or "").lower()
    left = "left" in n
    if "reverse" in n or "behind" in n:
        return "reverse"
    if "side" in n or "profile" in n:
        return "side_left" if left else "side"
    if "three_quarter" in n or "45" in n or "quarter" in n:
        return "three_quarter_left" if left else "three_quarter"
    return "front"


def _norm(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def view_for(heading: str, camera: str) -> tuple[str, str | None]:
    """(view, facing) of a character facing `heading` in the place, seen from `camera`. facing None: either way."""
    r = _norm(HEADINGS[heading] - CAMERAS[camera])
    a = abs(r)
    view = "front" if a < 22.5 else "three_quarter" if a < 67.5 else "side" if a < 112.5 else "back"
    facing = None if view in ("front", "back") else ("right" if r > 0 else "left")
    return view, facing


def drawn(view: str, have: list[str] | set[str]) -> str:
    """The nearest view the character has."""
    return next((v for v in FALLBACK[view] if v in have), "front")


def apply(shots: list[dict], cameras: dict[tuple[str, str], str], views_of: dict[str, list[str]]) -> list[dict]:
    """Set every character's `view` / `facing` (and a turn's) from its `heading` and the shot's camera. `cameras`:
    {(setting, angle): camera}; `views_of`: {character: the views it has}. Shots are changed in place and returned."""
    for s in shots:
        cam = cameras.get((s.get("setting"), s.get("angle")), "front")
        s["camera_angle"] = cam
        for c in s.get("characters", []):
            have = views_of.get(c["id"], ["front"])
            if c.get("heading") in HEADINGS:
                v, f = view_for(c["heading"], cam)
                c["view"] = drawn(v, have) if c.get("pose", "standing") == "standing" else "front"
                if f:
                    c["facing"] = f
            for ac in c.get("actions", []):
                if ac.get("kind") == "turn" and ac.get("heading") in HEADINGS:
                    v, f = view_for(ac["heading"], cam)
                    ac["view"] = drawn(v, have)
                    if f:
                        ac["facing"] = f
    return shots


def angle_lines(settings: list[dict]) -> dict[tuple[str, str], str]:
    """{(setting, angle): camera} for every drawn set angle of the bible's settings."""
    return {(st["id"], name): camera_of(name, a) for st in settings for name, a in (st.get("angles") or {}).items()}
