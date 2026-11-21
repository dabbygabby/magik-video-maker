# Trace experiment: what `vtracer` + Jev give on two reference pictures

Scripts, in order: `s1_ui.py`, `s2_trace.py`, `s3_parts.py`, `measure.py`.

## 1. Removing the app interface (Jev)

- Jev finds the icons. On the whole picture its boxes move in 1% steps and composite things fail: "icon with its number" returned the icon only (0 of 8), the status bar the clock alone.
- One small thing per question on close crops worked better: 41 of 50 passed, all but one on the right thing. Only 16 of 25 icon boxes held the whole icon; the rest clipped 15–41%.
- One hard failure: the faint second tab word (box on the neighbouring word, confidence 0.09). That box is **hand-made**.
- So boxes are pointers: white pixels inside a box are followed outward, then holes are filled from their surroundings. Two layout rules (status bar, account row) cover the misses. About 11% of each picture is repainted.
- Smears remain where icons sat on halftone or the phone edge.

Pictures: `<name>_ui_boxes.png`, `<name>_clean.png`.

## 2. Tracing

`color_precision` must be 8. At the default 6 the dark scene collapses into mud (11.5% error).

| level | paths | KB | pixel diff | `diff_map` |
|---|---|---|---|---|
| low-poly fine | 11,036 | 5,083 | 1.5% | 0.012 |
| low-poly medium | 1,518 | 1,698 | 2.1% | 0.016 |
| low-poly coarse | 314 | 720 | 3.0% | 0.025 |
| editorial fine | 8,238 | 3,437 | 2.3% | 0.012 |
| editorial medium | 1,344 | 1,231 | 2.7% | 0.016 |
| editorial coarse | 306 | 510 | 3.8% | 0.026 |

Levels: `filter_speckle` 4, 8, 16 with `layer_difference` 8, 24, 48.

**Faithful:** flat hard-edged shapes (presenter, phone, note card, large text) and colour shares (low-poly within 2 points at medium).

**Not faithful:**
- Soft glow becomes 3–5 hard bands (`lowpoly_scene_art_zoom_moon_glow.png`).
- Shaded 3D surfaces become wobbly tone bands, not facets (`lowpoly_scene_art_zoom_face.png`).
- Halftone becomes a ragged grey strip; text under about 25 px is garbled (`paper_editorial_1_zoom_text_halftone.png`).
- Paper dither becomes pale blotches: the lightest paper tone falls from 20% to 0.2%.

**Settings I would use:** medium, cutout mode, `simplify=1.0, path_precision=1` (same error, 60% smaller).

Pictures: `<name>_trace_compare.png`.

## 3. Parts

- Jev part boxes were mostly right (confidence 0.56–0.93). The log scored 0.31 and was wrong.
- Twelve parts in one request gave the same boxes as twelve requests, for 3,700 tokens instead of 42,500.
- **Stacked traces do not split:** drawing group by group changes 7.4% of the low-poly picture (`<name>_parts_sheet.png`).
- **Cutout traces do:** 0.02% changed (`<name>_parts_cutout_sheet.png`).

Clean in cutout: moon, hair, laptop, fire, tent, creature, note card, phone, cap badge, jacket, t-shirt, beard.

Contaminated: glasses include the face; head, face, boy and presenter end up almost empty (smaller boxes claim their shapes); legs take log pieces.

## 4. Style profile (`measure.py`, `out_measure.txt`)

- **Useful:** palette shares; tones (low-poly 15, editorial 9); straight outline (32% against 55%).
- **Not useful:** facets. Near-triangles and quads are 0.1% of the low-poly area, at most 2% on faceted crops.

## 5. Cost and time per picture

Jev: 7 requests, about 20,000 input tokens, 3.5 s. Trace 2–3 s, render under 1.5 s. The experiment used 34 requests, 93,846 input tokens.

## What this means

- For flat looks, traced cutout parts are a usable base once text is re-set in fonts and halftone is regenerated as a pattern.
- Overlapping parts need masks, not boxes.
- For the low-poly render, tracing gives silhouettes and palette only. Facets have to be computed.
