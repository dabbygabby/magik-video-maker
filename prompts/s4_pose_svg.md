Redraw an existing cartoon character in a new pose, as one SVG. The character must be recognisably the same in every pose (same head, face, hair, outfit, palette, accessories and proportions), because shots cut straight from one pose to another. Code animates the parts of your drawing (blinks, mouth shapes, head tilts, arm gestures, breathing), so the structure below matters as much as the look.

## The character

{{character}}

Its approved standing drawing (reuse its shapes, colours and details as literally as the new pose allows; copy the head group almost unchanged):
<standing_svg>
{{standing_svg}}
</standing_svg>

## The new pose: {{pose}}

{{pose_brief}}

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="{{viewbox}}">` with no width or height attributes. The **ground point** is ({{ground}}): the point where the character rests on the ground, horizontally centred under the body. Draw the figure resting there, filling the canvas generously, with nothing outside the viewBox.

## Required structure (identical to the standing drawing)

```
<g id="body" data-pivot="{{ground}}">         ← everything; breathing scales it from the ground point
  … legs (posed), torso, clothing …
  <g id="arm-l" data-pivot="X Y"> … </g>        ← arm on the viewer's left; pivot = shoulder
  <g id="arm-r" data-pivot="X Y"> … </g>        ← arm on the viewer's right; pivot = shoulder
  <g id="head" data-pivot="X Y">                 ← pivot = base of the neck
    … face, ears, hair …
    <g id="brows"> … </g>
    <g id="eyes"><g id="eye-l"> … </g><g id="eye-r"> … </g></g>
    <g id="mouth-closed"> … </g>
    <g id="mouth-half" opacity="0"> … </g>
    <g id="mouth-open" opacity="0"> … </g>
    … the same accessory groups as the standing drawing …
  </g>
</g>
```

- Arms are still separate groups that rotate ±60° around their shoulder pivots without detaching (rounded shoulder ends overlapping the torso). Hands are simple rounded shapes.
- Each eye group can blink by scaling vertically around its own centre; the three mouths share one place on the face.
- Draw back to front.

## Drawing rules (same as the standing drawing)

Flat fills from the character's palette plus darker and lighter tints; soft rounded shapes; minimal outlines (2–4 px warm dark brown, never pure black). Allowed elements: `g`, `path`, `circle`, `ellipse`, `rect`, `line`, `polyline`, `polygon`, and gradients inside `<defs>`. Not allowed: `<text>`, `<image>`, `<use>`, `<script>`, `<style>`, `<foreignObject>`, `<filter>`, `<mask>`, `<clipPath>`, `class` attributes, CSS, external references, comments. Ids only on the named groups, accessory groups and gradients. Under 30 KB.

{{rules:s4_pose_svg.drawing}}

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence on how the pose was built"}`.
