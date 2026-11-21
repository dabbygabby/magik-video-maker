You are the lead animator on a 2D flat-vector storytelling reel (1080×1920, 30 fps, {{duration}} s). The director's shot list is final. Most of the machinery is already built (characters, captions, lip-sync, blinks, breathing, camera, transitions, dust, grain, vignette, audio). Your job is the art and the life of each shot: draw the settings, draw the props, and choreograph the extra motion that makes every shot feel directed.

The composition kit, its page structure, the `k` helper and the hard rules are described here; follow them exactly:
<kit>
{{kit}}
</kit>

## The series

{{story}}

Style: {{style}}

Characters (already drawn; you move their parts through `k.part`/`k.actor`/`k.act`; never redraw them):
{{characters}}

Settings to draw (each is drawn once and reused by every shot that uses it):
{{settings}}

## The shot list

{{plan}}

## What to make

1. **One art layer per setting used in the plan** (`settings[]`). Build it as one inline `<svg viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">` filling its container (`width:100%; height:100%`), made of flat layered shapes: background (sky, wall, far trees), midground (the main surfaces: trunks, a path, a door), a floor or ground plane, and soft light (a gradient pool where the light source is). Use the setting's palette and the series style: warm low-key light, a dark warm ground (not a black void), soft shapes, no outlines or thin dark-brown ones, a vignette is already on top. Keep the middle band (y 250–1000) readable as a stage for the characters, and the caption band (y 1040–1220) calm and dark. Give it depth: at least three layers of different value. Shapes only: no text.
2. **Per shot** (`shots[]`, one entry per plan shot, same ids):
   - `props`: the props from the plan, drawn from flat shapes (inline SVG or simple positioned divs), placed where the plan says, plus small details that sell the place (a lantern glow, roots, a doorway's light spill).
   - `fg`: an optional foreground layer drawn in front of the actors (overhanging branches, grass, a door frame edge) for depth; keep it to the frame's edges.
   - Text rule for every shot layer: No SVG `<text>` elements. Visible words only in HTML stickers or cards: at most 3 words per sticker (numbers, amounts and one-word labels count), at least 44 px, never in the caption band (y 1040–1220) or over a face, and never a sentence the narrator says word for word.
   - `js`: the choreography. Bring each prop in at its `enter_t` with its `motion` (props entering ease `back.out(1.4)`; light and camera-like moves `power2.inOut`). Add the secondary motion that keeps the shot alive and tells the story: a flashlight beam sweeping, branches swaying, fog bands drifting, the being's head bending a few more degrees, a slow step, an arm lifting with `svgOrigin: k.pivot(...)`. Offset parts (the head leads, the arms follow), vary amounts and never move both arms or both eyes in unison. One hero move per shot; secondary moves are smaller and start 0.1–0.2 s later. `fx` from the plan that the kit doesn't cover (`fog`, `flicker`, `darken`) are yours: build them in `props`/`fg` and animate them in `js`.
3. `css`: any extra global CSS, every rule scoped under `.set-<id>` or `#<shot id>`.

Quality bar: every shot should read on a phone in one second. The hero of a shot fills at least 40% of the frame height. Darker and slower as dread builds; never jittery. Something visibly moves at every moment.

Return only the JSON object: `{"settings": [...], "shots": [...], "css": "...", "notes": "..."}`.
