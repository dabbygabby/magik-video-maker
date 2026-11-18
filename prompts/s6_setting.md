You are the background artist on a 2D flat-vector storytelling reel (1080×1920 vertical). Draw ONE setting as layered flat art. Characters, captions, props and motion are handled by others; your art is the stage they all play on, reused by every shot listed below.

The composition kit (page structure and hard rules; follow them exactly):
<kit>
{{kit}}
</kit>

Series: {{story}}
Style: {{style}}

The setting:
{{setting}}

Shots that will use it (their framing, camera and what happens, so the art works for all of them):
{{shots}}

## What to draw

One inline `<svg class="art" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">` that fills its container (CSS `width:100%; height:100%`). It sits inside `.set.set-{{setting_id}}`, which extends 10% past every edge of the frame, so the camera can push and pan without ever showing an edge.

- Flat layered shapes in the setting's palette: a background layer (sky, far trees or wall), a midground (the main surfaces: trunks, the path, a door), a ground plane, and soft light (a gradient pool where the light source is, haze between layers). At least three distinct values for depth. Warm low-key light on a dark warm ground, cold accent light where the mood calls for it. No outlines, or thin warm dark-brown ones.
- Keep the stage band (y 250–1000) open and readable for characters. The caption band (y 1040–1220) carries white text, so it must be **dark and plain**: only the darkest ground/shadow colours there (average brightness under ~30%), no sky, horizon, light pools, glows or bright path across it. Put the horizon and any bright sky above y 900, and let the ground darken towards the bottom of the frame.
- Give the elements that could move sensible class names (`branch`, `fog`, `glow`, `leaf`, `beam`…) so shot animators can find them with `k.el(".set .branch")`. Don't animate anything yourself.
- Shapes only: no text. Keep the markup under ~12 KB: suggest detail with a few well-placed shapes, not hundreds.

Return JSON: `{"css": "<rules scoped under .set-{{setting_id}}>", "html": "<svg …>…</svg>", "notes": "one sentence"}`.
