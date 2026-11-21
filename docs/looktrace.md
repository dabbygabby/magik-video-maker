# Looks by tracing: the contract (looks v3)

Decided 20 Nov 2026 (docs/studio-changes.md, "Looks v3"; experiments in `experiments/looks_v3/`, each with a
REPORT.md). A look's reference screenshots are cleaned, traced and cut into parts whose shapes are the artist's own;
new drawings adapt those shapes. **No image-generation model anywhere.** Allowed tools: `vtracer` (classical tracer),
Jev image through TypeSafe (`reelgen/looktrace/jev.py`: boxes and judgements only) and the pipeline's Claude calls
(`reelgen.llm.LLM.ask`, with pictures) for naming and labelling. Project rule: never reproduce a real person's
likeness, a logo or a brand name in a NEW drawing; the traced reference itself is kept as study material.

## Files per look: `library/looks/<id>/trace/`

```
refs/<n>_clean.png        the art area of screenshot n with the phone app's interface repainted
refs/<n>_ui_mask.png      what was repainted (white = repainted)
refs/<n>_ui.json          {"art_box": [x0,y0,x1,y1] px in the screenshot, "boxes": [...], "repainted": 0-1}
subjects.json             [{id, ref, name, kind, box, confidence, parts: [{id, name, kind, thin}]}]   (see segment.py)
<subject>/crop.png        the subject cut from refs/<n>_clean.png with a margin, enlarged by `scale`
<subject>/labels.png      uint8, same size as crop.png: 0 = not this subject, i + 1 = parts[i]
<subject>/figure.png      white = the subject (all its parts), same size
<subject>/labels.json     {"origin": [x, y] of the crop in clean px, "scale": 2, "parts": [...], "unlabelled": 0-1}
<subject>/sheet.png       the numbered-regions picture that was labelled (for debugging)
<subject>/model.json      the tidy model (see tidy.py)
<subject>/tidy.svg|png    the model drawn
<subject>/compare.png     crop | tidy side by side
<subject>/parts_sheet.png each part alone
```

Ids are kebab-case. A subject's `parts` are listed back to front (the first is drawn first).
Subject kinds: `character` and `prop` are cut into parts and traced; `type` (set in fonts later), `background` and
`photo` (a photograph or video frame: never traced) are kept as a crop only. `name` is a short label for people to
read; `describe` is the phrase used when asking Jev or Claude about it.

## Module functions (signatures are the contract; keep them)

```python
# reelgen/looktrace/svgpath.py
parse_d(d) -> list[np.ndarray]            # sub-paths as arrays of cubic segments, as in experiments/.../svgpath.py
to_d(subs, precision=1) -> str
read_shapes(svg_text) -> list[dict]       # {"d", "fill", "subs", ...}
flatten(sub, steps=4) -> np.ndarray       # points along a sub-path
measure(shape) -> dict                    # bbox, area, centre, points
move(shape, fn) -> dict                   # apply fn(points) -> points to every control point
affine(a, b, c, d, e, f), about(cx, cy, sx=1, sy=1, deg=0, dx=0, dy=0)     # point functions for move()
raster(shape, size, scale=1.0) -> np.ndarray[bool]
hex_rgb(h), rgb_hex(c)

# reelgen/looktrace/clean.py
clean_reference(src: Path, out_dir: Path, *, name: str, ask=jev.ask) -> dict
#   writes <name>_clean.png, <name>_ui_mask.png, <name>_ui.json into out_dir; returns
#   {"clean": Path, "mask": Path, "art_box": [x0,y0,x1,y1], "repainted": float, "boxes": [...], "requests": int, "tokens": int}

# reelgen/looktrace/trace.py
LEVELS: dict[str, dict]                   # "fine" | "medium" | "coarse" -> vtracer settings (color_precision 8)
trace_image(png: Path, svg: Path, *, level="medium", mode="cutout", scale=1) -> dict   # {"paths", "bytes", "seconds"}

# reelgen/looktrace/segment.py
find_subjects(clean: Path, *, llm, model: str, ask=jev.ask) -> list[dict]
#   [{"id", "name", "kind": one of SUBJECT_KINDS, "ref": None, "box": [x0,y0,x1,y1] px in the clean picture,
#     "confidence": 0-1, "parts": [{"id", "name", "kind": one of PART_KINDS, "thin": bool}]}]
label_parts(clean: Path, subject: dict, out_dir: Path, *, llm, model: str, ask=jev.ask, scale: int = 2) -> dict
#   writes crop.png, labels.png, figure.png, labels.json, sheet.png into out_dir; returns labels.json's content plus
#   {"crop": Path, "labels": Path, "figure": Path}

# reelgen/looktrace/tidy.py
build_model(crop: Path, labels: Path, figure: Path, parts: list[dict], *, paper: str | None = None) -> dict
#   {"viewBox": [0, 0, w, h] (crop px), "paper": "#rrggbb", "parts": [{"id", "name", "kind", "z"}],
#    "shapes": [{"part": id, "role": "base" | "tone" | "feature", "side": "l" | "r" | None, "d": str,
#                "fill": "#rrggbb" | "url(#id)", "area": float}],          # in drawing order
#    "gradients": {id: {"x1","y1","x2","y2","stops": ["#rrggbb", "#rrggbb"]}},
#    "dots": {"period", "r_near", "r_far", "x", "y", "fill"} | None,
#    "stats": {"paths": int, "points": int}}
compose_svg(model: dict, *, only: list[str] | None = None, paper: bool = True) -> str
#   one <g id="part-<id>"> per part in z order; a part whose shapes carry sides gets <g id="part-<id>-l"> / "-r" inside
parts_sheet(model: dict, dest: Path) -> None
```

`llm` is a `reelgen.llm.LLM`; prompts live in `prompts/` (`studio_trace_subjects.md`, `studio_trace_labels.md`).
`ask` is injectable so tests never reach the network. A `base` shape is a part's whole silhouette, including what
hides under the parts drawn over it, so a part can move without leaving a hole.

## Settings the experiments settled on

`vtracer`: `color_precision=8` (6 turns dark pictures to mud and merges a beard into skin), medium detail
(`filter_speckle=8`, `layer_difference=24`), **cutout** mode for anything that will be split into parts (stacked
shapes nest by colour, not by part), `path_precision=1`. Jev: boxes are pointers, good for whole parts (twelve in one
request cost what one does), unreliable for tiny or overlapping things; ask for one small thing per question on a
close crop when it matters. Tracing cannot keep: soft glow (bands), halftone (regenerate as a `<pattern>`), text under
about 25 px (re-set in a font), anything hidden behind another part (complete it in `tidy`).

## Added 20 Nov: lettering, hidden areas, new characters

Three more modules. The first two run inside the studio step (`reelgen/studio/look_trace.py`); the third is built and
tested but not used by the studio yet (see its verdict).

```python
# reelgen/looktrace/text.py   (prompt studio_trace_type.md; experiments/looks_v3/text/REPORT.md)
find_ink(picture, subject, *, pad=None) -> dict | None            # the letters of one `type` subject, by code alone
text_mask(picture, type_subjects, *, ask=None, report=None) -> bool array   # letters, outline, soft edge
remove_text(clean, mask, dest, *, fill=None) -> {"picture": Path, "repainted": float}
read_type(clean, subject, out_dir, *, llm, model, install=None, reading=None, more_fonts=None, ...) -> dict
#   writes type.json + compare.png: words, colours, outline, sizes, and a Google Font PICKED by setting each of
#   Claude's candidates in the same words (font.match: good | fair | poor). `reading` + `more_fonts` = a second pass
#   without a model call that also tries the fonts picked elsewhere in the look.

# reelgen/looktrace/complete.py   (prompt studio_trace_overlaps.md; experiments/looks_v3/complete/REPORT.md)
find_overlaps(clean, subjects, *, llm, model) -> [{"front", "behind", "see_through", "held_by", "front_parts", "why"}]
relate(subjects, overlaps) -> {id: {"in_front_of", "behind", "held_by", "held_with", "holds"}}
complete_subject(subject_id, subjects, folders, overlaps, out_dir, *, paper=None) -> dict
#   {"model" (tidy's shape, hidden pieces carry "guessed": true), "hidden", "covered", "seen_through", "open",
#    "filled", "by", "line" ("28% was behind the balloon"), "flag" (why to pick another screenshot, or None),
#    "files": {"hidden", "front", ...}}; front.png marks pixels to leave out when comparing with the crop.

# reelgen/looktrace/adapt.py   (prompt studio_trace_recipe.md; experiments/looks_v3/adapt/REPORT.md)
donors(look_dir) -> list[dict]                       # the look's traced characters
write_recipes(brief, donors, *, llm, model, n=3) -> list[dict]     # Claude writes edit recipes (JSON)
run_recipe(recipe, donors, *, max_bytes=...) -> dict   # code runs one: a kit-valid layered SVG
check_character(svg, *, changes=None) -> list[str]
acting_sheet(svg, dest, ...) / lineup(candidates, donor_crop, dest, *, ask=jev.ask, ...)
```

Order in the studio step: clean → find subjects → repaint lettering away (`refs/<n>_textfree.png`; characters and
props are cut and traced from it) → label parts and trace → complete what was hidden (`before.png` keeps the trace with
its hole; the difference leaves out `front.png`) → record each block of lettering as type (`look_trace_types`).

Verdicts from the reports: lettering is found in 16 of 16 blocks and repainted (fonts 7 good, 10 fair, 3 poor; a
display face Google Fonts lacks stays poor). Holes close on every tested subject; one that was more than about a
third hidden is flagged "pick another screenshot". New characters: **a look can only cast the kinds of people it has
drawn** (9 of 24 candidates pass by eye; a look whose only person is a bearded man cannot give a woman or a child;
no donor had usable arms or legs), so `adapt.py` waits for more people per look before Cast uses it.

