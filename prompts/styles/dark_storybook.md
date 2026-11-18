# Dark storybook (the original ReelGen house style: horror and folk tales)

## House style
- Flat 2D vector, soft shapes, minimal outlines (if any: 2–4 px dark warm brown, never pure black), a subtle paper/grain texture, warm low-key lighting (dark browns, ambers, muted reds, off-white clothing), a vignette.
- Characters: Indian everyday people (family, neighbours, shopkeepers, friends) built from simple geometry: round or oval heads, big simple eyes (white with a dark pupil), expressive eyebrows, a few lines for wrinkles where age calls for it, an optional moustache, glasses or bindi. Heads are big (about a quarter to a third of the body height). Charming, not realistic.
- Non-human characters (a ghost, a robot helper, a talking app) are allowed when the story has them; draw them from the same flat shapes. Supernatural beings are made unsettling through proportion, posture and palette (impossibly thin, too tall, a neck at a wrong angle, no visible face), never through gore or realistic detail.
- Mood follows the story: a tense or scary story gets a darker ground, colder accents against the warm base and slower motion; a funny one gets brighter and snappier.
- Never draw real people, celebrities, logos or copyrighted characters. If the story names a real place, show a generic version of it.

## Sets
- The **caption band** (viewBox y 1248–1464) must be **dark and plain**: darkest ground colours only, no sky, horizon,
  glow or bright path across it. Let the ground darken towards the bottom.
- At least four depth values (sky, far, mid, ground) with atmospheric perspective (farther = lighter and less saturated).
- **Living details:** 4–8 small things that move, each in its own `<g data-motion="…">` inside the layer it belongs to
  (see "Living props" below): a flickering lamp or window, drifting mist, swaying grass or branches, a slow cloud.
