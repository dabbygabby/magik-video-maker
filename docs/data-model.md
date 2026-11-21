# Data model

Entities, relationships, schema notes.

## Studio looks

A look made in Library > Looks > New look lives in `library/looks/<id>/` (`styles.LIB_LOOKS`); harvest never rewrites it.

- `look.json`: `{status: "draft" | "ready", name, description, created_at, approved_at, refs, notes}`. Only ready looks appear in `styles.names()` (story and character pickers); drafts are reviewable in the Looks list (`LibraryItem.status`).
- `look.md`: `# name`, `## House style`, `## Sets`, `## Motion` (read by `styles.section`, written by the `studio_look` prompt).
- `render.json`: grain, vignette, dust, caption (`scrim` | `card`), caption_band_dark, texture `{kind, strength, scale, blend}` (merged by `styles.look_tokens`).
- `style.json`: `{style: {ground, ink, accent, shadow, lighting, texture, motion, mood_rules, direction}, mood}` (read by `drawing.look_context`).
- `refs/ref_N.png|jpg`: the uploaded screenshots (WebP is stored as PNG).
- `sample/`: `sample.json` (the sample brief), `bible.json`, `characters/sample.svg` (never in the cast library), `sets/`, `frame.png`, `sheet.png`.
- `analysis.json` (looks v2, `"v": 2`): the `studio_look_analyse` answer `{summary, layers: [{name, findings}] x 10 (framing, characters, line, attitude, shading, colour, light, backgrounds, titles, motion), absent, palette, pick: {index, why, art_box, ignore, must_capture}}` plus `canvas_h` (1080 x canvas_h is the SVG viewBox and the size of the fitted reference) and the `studio_look_regions` answer: `overlays` (app-interface boxes ignored when comparing), `measurements`, `regions: [{id, what, box, parts}]` (canvas units). A file without `"v": 2` is old: the next run moves `recreation/` to `recreation_v1/` and starts over.
- `recreation/` (looks v2, `reelgen/studio/look_recreate.py`, `look_measure.py`): `reference.png` (the picked screenshot cropped to `art_box`), `reference_fit.png` (1080 x canvas_h), `reference_grid.png` (with a 100-unit measuring grid); per round `round_<n>.svg` (every region is a `<g id="r-<id>">`, optionally `r-<id>-b`) / `.png` (1080 x canvas_h) / `_compare.png` (reference | recreation) / `_diff.png` (our render with a red difference heat map) / `.json` (`{n, kind: "whole" | "detail", notes, note, critique: {checklist, scores, overall, differences, keep, verdict} | null, regions: [{id, what, before, score, checklist, differences}]}`; `regions` only in detail rounds); detail rounds also `round_<n>_<region>_ref.png` / `_ours.png` (close-ups with the grid); `state.json` (`{approved_round}`). The item's preview and gallery show the rounds best first ("Round 2 · 7.5/10"), then the references; v1 files above are not rewritten until phase 2.
- `item.json`: the LibraryItem (`source: studio`, preview = sample frame, gallery = frame, sheet, references, then story frames added by harvest).

## Traced looks (looks v3)

A look with screenshots is learned by tracing them (`reelgen/studio/look_trace.py`, task `trace_look`): `library/looks/<id>/trace/` holds the cleaned screenshots (`refs/`), `subjects.json` (every subject with kind, box, parts, `paths`, `diff`, `error`, `traced`), `state.json` (`{traced_at, approved, ref_errors}`) and one folder per subject. File shapes: docs/looktrace.md.
