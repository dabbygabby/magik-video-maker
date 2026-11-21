# Low-poly look computed from geometry: report (20 Nov 2026)

![reference | final](compare.png)

Reference left, computed right. Run: `.venv/bin/python experiments/looks_v3/lowpoly/scene.py`.

## What was built

- `render.py` (336 lines, numpy): camera, z-buffer, one flat colour per facet (warm point light, cool directional
  light, ambient, glow, cheap contact darkening); writes a PNG and an SVG of painter-sorted polygons.
- `scene.py` + `prims.py`: every object from primitives, seeded jitter. `post.py`: finishing layers.

## Numbers

- 11,366 triangles in 151 meshes; 2,647 facets are visible, so the SVG is 2,647 polygons, 214 KB.
- Python, one frame: build 12 ms, light + project + sort 4.7 ms, z-buffer 0.43 s, SVG text 8 ms, finishing 1.5 s.
- The browser's drawing of the SVG differs from the z-buffer picture on 1.6 % of pixels (painter-sort slips).
- In the page (headless Chrome, 2D canvas, 7,421 facets, timed on iteration 4): 27 ms per frame; 25 ms is drawing,
  under 2 ms is geometry and lighting.
- Difference to the reference: 0.122 → 0.088 over 7 iterations (`iterations.md`). Jev picked the later iteration
  in all 5 pairs, both orders.
- Jev on the final: same scene 0.95, same style 0.89, "same artist and polish" 0.44.

## What matches

Framing; palette (every colour share within 4 points); warm fire light against the blue night; faceted hair, jacket,
log and snow; glasses and small round mouth; the creature (closest element); moon, glowing tent, conifers, blur,
falling snow.

## What is clearly different, and why

1. **The character's charm.** The reference boy is sculpted: soft bevels, a real jaw and ear, hair in curling
   clumps, a jacket with folds. Mine is assembled from primitives and reads as a simpler cousin. That is modelling
   skill, owed again for every new character.
2. **Light.** The reference has bounce light, soft shadows and a slight sheen. Mine has no cast shadows; the face
   needed softened normals to stop looking chiselled.
3. **Fire and facet scale.** Their fire is a bright soft volume, mine blurred yellow diamonds; they mix very fine
   facets with almost smooth skin, which I match only roughly.

## Finishing layers and their CSS

Depth of field: `filter: blur()` on each layer's `<g>`. Glow: a blurred copy of the glowing polygons with
`mix-blend-mode: screen`. Fire wash, moon halo, vignette: `radial-gradient`. Snow: seeded round divs with blur and
opacity, moved by GSAP. Grade: `filter: contrast() saturate()`.

## Why compute it

`turns.png`: the same builders turn the boy and the creature 25° either way with correct re-lighting, and move the
fire light. `styles.png`: facets, wireframe and isometric three-tone from one geometry.

## Animation

Blink: squash the eye meshes. Mouth: three disc shapes, swapped. Typing: move the hand meshes. Head turn: rotate the
head parts about the neck and re-light. Flicker: scale the light and the flames. All fit in 27 ms per frame;
HyperFrames does not need real time. Pre-rendered SVG states play cheaper but give only fixed poses. Practical split:
static SVG set, characters and fire on canvas. The in-page painter sort slips (`canvas_bench.png`: snow
cap, blush), so it needs a draw order per part or a small z-buffer.

A geometry kit per look: primitives; part builders (head, hair, glasses, eyes, mouths, jacket, limbs); set
builders; materials; light rigs; camera and finishing presets; poses.

## Judgement

The creator is right: this does not replicate the reference. Same genre and palette, not the same artist.
For new scenes, with nothing beside it, sets, props, simple creatures and light would pass as "this look". The
human hero would not, until one character is modelled with far more care and then reused.
