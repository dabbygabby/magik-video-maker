# Cartoon stage (bang-motion "kartun panggung": bright flat explainer worlds for tech, business and idea stories)

## House style
- **Flat, bright, clean cartoon.** Solid flat fills, soft rounded geometry, **no outlines**, no paper texture, no grain,
  no stains, no vignette. Light comes from the palette itself: a pale sky gradient or a clean light wall, saturated
  but friendly colours. Shadows are only soft contact ellipses under people and objects and the darker side faces of
  buildings and furniture (0.86–0.9× the base colour).
- **Palette family:** pale sky blue `#cfe8f5`→`#eef7fb`, cream `#f6efe0`, warm terracotta `#d8794f`, navy ink `#1f2a44`,
  teal `#2f9c95`, mint `#9fd8c4`, sunflower gold `#f2b632`, coral `#ef6f5e`, off-white `#fbf8f2`. Pick 5–7 of these per
  story (plus skin tones); one accent (gold or coral) is reserved for highlights and the punch word.
- **Characters:** Indian everyday people (founders, engineers, office staff, family) as charming flat cartoons: oval or
  rounded heads about a third of the body, big simple eyes (white with a dark pupil, or solid dark dots), expressive
  eyebrows, a small mouth line, simple hair silhouettes, clothes as clean colour blocks. Readable at phone size,
  never realistic. Non-human characters (robots, AI agents, a talking app) are built from the same simple shapes.
- **Worlds are stages:** each setting is one full stage that fills the frame (an office floor, a server room, a city
  street, a boardroom) drawn wide with lots of specific objects, so the camera can push in to 1.1–1.9× and still find
  detail. Every stage is **alive**: at least 10 small things move (fans spin, screens flicker, server lights blink,
  plants sway, steam rises from chai, papers flutter, a clock ticks, birds drift past the window).
- **Motion:** gentle, snappy and readable: holds of half a second between moves, `back.out` pops for things that
  appear, smooth `power2.inOut` camera. Mood follows the story: tense moments get cooler colours and slower pushes,
  wins get the gold accent and quick pops.
- **Text in the world:** signs, labels, numbers on screens and whiteboards are part of the art only where the scene
  needs them (short, in Roman letters); no real logos or brand names, generic names only.
- Never draw real people, celebrities, logos or copyrighted characters. If the original is an interview or a talk by a
  real person, the story follows invented characters; the real person never appears.

## Sets
- **Bright and full:** a complete, specific place seen from this camera position, wall to wall, with foreground,
  middle and back layers; no empty void and no dark vignette. Flat fills and simple gradients only, no outlines.
- The **caption band** (viewBox y 1248–1464) must be **calm**: one or two large flat areas (a floor, a desk front, a
  rug) with no small detail, text or high contrast inside it (the captions sit there on their own white cards).
- **Living props (at least 10):** every moving object is its own `<g data-motion="…" data-pivot="x y">` inside the
  layer it belongs to: `spin` (fan blades, clock hands, a loading wheel; pivot = the hub), `sway` (plants, a hanging
  lamp, curtains; pivot = where it is attached), `bob` (a floating robot, a balloon), `blink` (server LEDs, a
  notification dot, a cursor), `pulse` (a glowing screen, a status light), `flicker` (a screen, a neon sign),
  `drift` (clouds, birds, a paper plane crossing the window), `rise` (chai steam, bubbles, sparks). Optional
  `data-amp` (degrees for spin/sway, pixels for bob/drift/rise) and `data-period` (seconds per cycle). Keep each living
  group small and self-contained (its own shapes only) so it can move without tearing the drawing.
- Contact shadows under furniture and objects; atmospheric depth by lightening and desaturating far layers.

## Motion
- **Lively but readable:** each new phrase can add one element (a sticker card, an icon, a number, a label) and keep it;
  at most 4 such elements on screen in a shot, and fewer when the characters are acting something out. A clear empty
  area around faces and the caption card; when in doubt, leave it out.
