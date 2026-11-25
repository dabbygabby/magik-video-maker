Draw one character for a 2D flat-vector animated reel as a single SVG. Code will animate the parts of your drawing (blinks, mouth shapes, head tilts, arm gestures, breathing), so the structure below matters as much as the look.

## The character

{{character}}

## Series style

{{style}}

Story mood: {{mood}}

## Canvas and framing

- Root element: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">` with no width or height attributes.
- Full body, standing, facing the viewer (a slight three-quarter turn is fine), centred on x = 300, feet resting on y ≈ 880. The figure fills 75–95% of the canvas height whatever its `scale` (scale is applied later, in the scene). Nothing may extend outside the viewBox, including raised arms' resting positions.
- Simple geometric construction with a big head (a quarter to a third of the body height). Charming, readable at phone size, not realistic.

## Required structure (exact ids, all `<g>` elements)

```
<g id="body" data-pivot="300 880">              ← everything; breathing scales it from the feet
  … legs, feet, torso, clothing …
  <g id="arm-l" data-pivot="X Y"> … </g>         ← the arm on the viewer's left; pivot = shoulder
  <g id="arm-r" data-pivot="X Y"> … </g>         ← the arm on the viewer's right; pivot = shoulder
  <g id="head" data-pivot="X Y">                  ← pivot = base of the neck
    … face, ears, hair, wrinkles …
    <g id="brows"> … both eyebrows … </g>
    <g id="eyes">
      <g id="eye-l"> … </g>                       ← blinks by scaling vertically around its own centre
      <g id="eye-r"> … </g>
    </g>
    <g id="mouth-closed"> … </g>                 ← visible by default
    <g id="mouth-half" opacity="0"> … </g>       ← slightly open
    <g id="mouth-open" opacity="0"> … </g>       ← clearly open, dark interior
    … optional accessory groups, e.g. <g id="moustache">, <g id="glasses">, <g id="bindi"> …
  </g>
</g>
```

- `data-pivot` is "x y" in viewBox units. Put the arm pivots exactly at the shoulder joints and the head pivot at the base of the neck.
- Each arm must rotate ±60° around its pivot without detaching or showing a gap: give it a rounded shoulder end that overlaps the torso. Arms hang relaxed by default. Hands are simple rounded shapes.
- Each eye group holds that eye's white, pupil and any lid shape, so scaling it to 10% height reads as a blink.
- The three mouths occupy the same place on the face. The moustache, if any, sits above them so it is never hidden.
- A character with no visible face (a being, a figure in shadow) still needs every group: make the eyes small and subtle and the mouths barely visible, but present.
- Draw the order back to front: an arm behind the torso goes before the torso shapes, an arm in front goes after them.

## Drawing rules

- Flat fills from the character's palette plus darker and lighter tints of it; soft rounded shapes; minimal or no outlines (2–4 px warm dark brown when used, never pure black). One soft shadow shape under the feet is fine.
- Allowed elements: `g`, `path`, `circle`, `ellipse`, `rect`, `line`, `polyline`, `polygon`, and `linearGradient`/`radialGradient` inside `<defs>` (sparingly; referenced with `url(#id)`).
- Not allowed: `<text>`, `<image>`, `<use>`, `<script>`, `<style>`, `<foreignObject>`, `<filter>`, `<mask>`, `<clipPath>`, `class` attributes, CSS, external references, comments.
- Use `id` only on the named groups above, optional accessory groups and gradients.
- Keep the file under 30 KB.

{{rules:s4_character_svg.drawing}}
Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence on the key design choices"}`.
