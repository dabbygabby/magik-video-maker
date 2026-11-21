"""Looks learned by tracing (looks v3): clean a reference screenshot, trace it, cut it into parts, tidy the parts.

Why: a model hand-writing SVG from a screenshot stays in its own generic cartoon idiom (see docs/studio-changes.md,
"Looks v3", and experiments/looks_v3/*/REPORT.md). Tracing keeps the artist's real shapes; new drawings are made by
adapting those shapes. No image-generation model is used anywhere: `vtracer` is a classical tracer and Jev
(`jev.py`, TypeSafe) only analyses pictures (boxes and yes/no/choice judgements).

The contract between the modules and the files they write is docs/looktrace.md. Modules:

    jev.py      Jev image over HTTP: ask(state, questions), box / noul / choice / score, IMG, pixels
    render.py   svg_to_png(svg, out, width, height): headless Chrome, local fonts
    svgpath.py  parse, measure, move, rasterise and write SVG path data
    clean.py    clean_reference(): find the phone app's interface over the art and repaint it
    trace.py    trace_image(): vtracer with the settings the experiments settled on
    segment.py  find_subjects(), label_parts(): what is in the picture, and which pixels belong to which part
    tidy.py     build_model(), compose_svg(), parts_sheet(): each part as a base shape plus a few tone shapes
"""

PART_KINDS = ("head", "skin", "hair", "headwear", "eyes", "brows", "nose", "mouth", "facial-hair", "ears", "glasses",
              "neck", "torso", "arm", "hand", "legs", "feet", "clothing", "accessory", "prop", "text", "surface",
              "shadow", "other")
SUBJECT_KINDS = ("character", "prop", "type", "background", "photo")   # a photo or video frame is kept as a picture, never traced
