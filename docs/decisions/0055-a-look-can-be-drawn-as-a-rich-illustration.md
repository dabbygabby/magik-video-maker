# 0055: A look can be drawn as a rich illustration

Date: 2026-12-12. Follows the design study in `reports/reel-breakdowns/design-2026-12-12/`.

## Context

On 12 Dec we put TheRedRiverr's last 8 Shorts next to the 8 most-watched animated Hindi horror Shorts since September (2.3-14.7M views):
- **All 8 winners** are detailed, semi-realistic illustrations: readable Indian places and genuinely scary faces.
- **Every reel of ours** uses the flat-vector `dark_storybook`: round heads, dot eyes, near-empty dark sets.
- **No difference** in brightness or cut counts.

The creator ruled out two routes:
- **Paid image APIs:** too expensive.
- **Downloaded local models.**

They asked for higher quality inside our own pipeline.

A probe drew a Kuldhara lane, a cart driver and a chudail with our own drawing call. It used:
- Opus at high effort;
- a richer brief;
- the winners' frames as references;
- SVG filters, clip paths and masks allowed.

The creator judged its level **acceptable**. The probe's prompts and drawings are in `design-2026-12-12/probe/`.

Every drawing prompt said "2D flat-vector", banned `filter`, `mask` and `clipPath`, and capped the file at 25-30 KB. The checks enforced the same: `svgkit.ALLOWED_TAGS`, `MAX_BYTES` 40,000, props 32,000, sets 40,000.

## Decision

1. **A look says how it is drawn.**
   - `style.json` `style.drawing: "rich"` marks a look drawn as a rich illustration. The first such look is `ink_horror`.
   - Without the key a look is flat, as every look so far, and nothing about it changes.
   - `style.hose: false` keeps the look's characters on their drawn limbs: no rubber-hose rig.
   - `reelgen/look_drawing.py` reads both.
     - `apply(cfg, look)` runs in `stories.story_cfg`, after the camera playbook. It puts `drawing_variant`, the look's reference frames (`drawing_refs`, from `look.json` `refs`) and `hose_rig` into the story's config.
     - Paths that have a bible but no story config use `apply_bible` (`design._look_cfg` at each drawing entry, `poses`, `s4_bible`, the studio's library drawing).

2. **The prompt files stay as they are.**
   - `prompts/variants/rich.yaml` lists, per drawing prompt, the exact lines to replace for a rich look:
     - the "flat-vector" openings;
     - "simple geometric construction" and "simple rounded hands";
     - the flat drawing rules and the allowed / not-allowed lists;
     - the size limits;
     - `s4_bible`'s, `studio_character_spec`'s, `studio_design_plan`'s and `s6_shot`'s "flat-vector".
   - `LLM.render_prompt` swaps them before the variables are filled. Every other rule (groups, pivots, canvases, angles, rulebook slots) stays shared with the flat looks.
   - A rich look's drawing rules:
     - real proportions and faces;
     - inked outlines of varying width;
     - cel shading lit by the story's one named light;
     - effects (filters, clip paths, masks, patterns) only in the root `<defs>`, never on a named group;
     - no full-canvas shape.
   - A line that no longer matches is skipped and its replacement is appended under a heading that says it wins, so a running job never breaks. `tests/test_look_drawing.py` fails until the `find` is updated.
   - No new `{{variable}}` was added to any prompt, so prompts read live by running jobs are safe.

3. **Drawing calls get the references and more room.**
   - Only for a rich look, `LLM.ask` gives the look's reference frames (up to 6) to the drawings made from a brief: character fronts, props and set angles. They are shown for the level of finish only, never to copy.
   - Views, poses, heights and regroupings are drawn from the character's own drawing and get none.
   - Every drawing call gets at least high effort and 64k tokens (`call_overrides`).

4. **The checks follow the look.**
   - `svgkit.Limits` (`FLAT`, `RICH`) is passed as `limits=` to `validate_svg`, `validate_prop_svg` and `validate_set_svg` at every drawing check.
   - `RICH` adds `pattern`, `clipPath`, `mask`, `filter` and 17 filter primitives (no `feImage`, which could load a file). Its caps are characters 96,000, props 72,000 and sets 128,000 bytes.
   - `svgkit.hoist_defs` moves every gradient, pattern, clip path, mask and filter into one root `<defs>` before a rich drawing is checked. The kit shows a set's layers in separate copies with the others hidden, and a def inside a hidden group may not resolve. Where a def sits doesn't change how it draws.

5. **No rubber-hose rig for a look that says so.**
   - `rig_convert.convert` returns "this look keeps its characters' drawn limbs" when `hose_rig` is false.
   - Every place that rigs a drawing already treats that as "stays a drawing": shoulder-pivot arms, hip-pivot legs, the walk's leg swing, breathing, head moves.
   - The planner never sees a rig, so it plans no rig-only gestures.

6. **New-character rig text** (`design.extra_rig_text(cfg)`): a rich look's new characters are asked for the look's full face detail, instead of "big simple eyes, a few lines only".

7. **Closer close-ups.** Real proportions give a face about half the share of the figure that a flat look's big head has. At the rulebook's 3x zoom cap (`framing_zoom_max`), the demo's close-ups reached a face 0.10 of the frame height against the 0.20 aim (rule `storyboard.framing-sizes`).
   - A rich look raises the cap to 6x (`look_drawing.RICH_ZOOM_MAX`, or the look's own `style.framing_zoom_max`).
   - A story's own `settings` still win.

## Measured

The demo is `scripts/look_demo.py`, run on 12 Dec.
- It drew Hukma, a chudail, a Kuldhara lane and Hukma's three-quarter view through the pipeline's own steps (`story_design._draw_character`, `design.ensure_set_angles`, `design.ensure_views`).
- Each drawing passed its checks on the first attempt.
- It rendered one 12 s plan (a wide push-in with a gesture and a spoken line, then two close-ups) with each look's drawings, staged like a storyboard with measured faces.

| | flat (`dark_storybook`) | rich (`ink_horror`) |
|---|---|---|
| character front | median 136 s (95 past drawings, p90 195 s) | 356 s, 504 s |
| set angle | median 96 s (147, p90 214 s) | 891 s |
| three-quarter view | median 69 s (124, p90 101 s) | 368 s |
| drawing size | ~8-11 KB | 25-33 KB |
| render, s per s of reel (same 12 s plan) | 0.89 | 1.08 (+21 %) |
| mp4 size, 12 s | 4.7 MB | 15.8 MB |

- Drawings take 3-9x longer. The drawing calls run side by side, so a story's wait is roughly its longest chain: a set angle (~15 min), or a front and then its views and poses (~6 min each).
- Rendering is about a fifth slower: filters, grain and fog on every frame. Rasterising the static set layers was not needed.
- The file is about 3x bigger: grain and texture compress worse.
- The flat numbers come from the `llm/` logs of every story drawn so far. The rich ones are single drawings, so they are not medians.

## Not done

- One whole story so far, made unattended on 12 Dec: Bhangarh, "Barahvaan Haath", 66 s. It was made in both looks from the same words and voice (`work/bhangarh-ka-shraap`, `-flat`).
  - From locked words to the file it took 27.7 min in the rich look, including one storyboard failure (the zoom check, now fixed). The fronts were drawn earlier, while the script was written.
  - The flat look took 14.8 min, and the two ran at the same time.
  - Rendering took 43 s against 34 s; the files are 43.5 MB against 25.6 MB.
  - The real-post test (one posted normally, one as an Instagram trial reel) has not been run yet.
- Pose, height, prop-side and set-height drawings in the rich look are wired the same way, but only fronts, a set angle and a view were drawn in the demo.
- Checks that measure drawings with `getBBox` (geometry, framing, the fg-confinement check) ignore what a blur or glow adds around a shape.
- The look-alike check (`appeal.py`) may flag rich silhouettes with glow more often.
