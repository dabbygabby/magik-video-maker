# Compose kit: how S6 compositions are built

S6 is split into a **deterministic shell** (Python + `assets/kit/kit.js`) and a **creative layer** written by
Claude (Opus). The shell guarantees what must never drift between runs or shots: characters (inlined from
the bible's SVGs), captions (exact word timings), mouth sync (from the loudness envelope, only while a
character is quoted), blinks and breathing, camera defaults, transitions, dust, grain, vignette, the part
label and the audio. **Kit v2** also draws the set from the bible's set-angle SVGs, places library props
(cow, phone, torch...), puts held props in the actors' hands, walks / turns / re-poses actors and overlaps
shots during transitions. Claude writes only what makes each shot unique: light and fx, small life in the
library props, and extra acting. Claude does **not** draw backgrounds, characters or library props.

All times are **absolute seconds on the clip timeline** (0 = first audio sample), never shot-relative.

## Page structure (built by `reelgen/composer.py`)

```
#root                           1080×1920, data-composition-id="main", data-duration = audio length
  <audio id="voice" class="clip">
  #shots
    #<sid>.shot.clip            one per GROUP of shots (see "Continuous shots"), data-start = the host shot's start,
                                data-duration = the group's length + the overlap of the transition into the next group;
                                data-track-index alternates 1 / 2 when clips overlap
      #<sid>-in.shot-in         transitions animate its opacity / x / scale / filter
        #<sid>-shake.cam-shake  (only a group with `camera.shake` > 0 or a crash zoom) the handheld jitter / crash kick
        #<sid>-cam.cam          the camera: kit animates scale / x / y; everything below moves with it
          .set.set-<setting>    set art. v2 angle shots: .set-angle, 1296×2304 centred on the frame (sky, far, mid,
                                ground); otherwise the creative setting art, inset -10 %
          .props                (v2 angle shots) the creative `props`, BEHIND the actors
          .actors               actors and ground library props, depth-sorted by ground y (farther first)
            #<sid>-<cid>.actor          positioned by the kit (ground point at x,y; 1 viewBox unit = scale px)
              .var#<sid>-<cid>-var      only when the actor changes view / pose: one .var per drawing, the kit swaps them
                .flip                   static CSS scaleX(-1) when facing left; never animate it
                  <svg>                 ids prefixed "<sid>-<cid>-" (e.g. #s2-mohit-arm-l); drawings after the first
                                        use "<sid>-<cid>-v1-", "…-v2-"
            #<sid>-prop-<inst>.prop     a ground library prop (ids prefixed "<sid>-prop-<inst>-", e.g. …-tail)
          .props                (non-angle shots) creative props, in front of the actors as before
          .fx                   the creative `fx` (beams, fog, flicker): full frame, above actors, below the set's fg
          .fg-set               the set angle's #fg-left / #fg-right (front copy of the angle SVG)
          .fg(.fg-edge)         the creative `fg`; on angle shots clipped to the outer 18 % of the width
        #<sid>-screen.screen    fixed to the screen, outside the camera (after -cam / -shake): never zoomed or moved by
                                the camera; `k.toScreen(selector)` moves the shot's cards, labels and stickers here
  #dust  #grain  #vignette  #dip  #flash   global seeded dust motes, paper grain, vignette, black / white overlays
  #label                        part label ("THE VOICE IN THE FOREST · PART 1")
  #captions.clip                caption groups (exact timings, emphasis word in the accent colour)
```

A held library prop lives inside the holder's arm group (`#<sid>-<cid>-arm-r`) as `<g id="<sid>-prop-<inst>">`, at
the arm's `data-hand` point with the prop's `grip` on it, so it moves with the arm.

## Set angles, library props, views (plan v2)

- A shot with `angle` renders the bible's `settings[i].angles[angle].svg` (1296×2304, groups `sky far mid ground` behind
  the actors, `fg-left fg-right` in front of actors and props). Nothing else draws the background, and the S6 model
  is not asked for a setting when every used angle exists.
- `shot.props[]` entries whose `id` is in `bible.props`: `{id, inst?, x, y, scale, facing?, held_by?, hand?, enter_t?,
  motion?}`. Ground props are placed like actors (ground point at x,y) and depth-sorted with them. With `held_by` +
  `hand` ("l" | "r") the prop sits in that actor's hand. `enter_t` (absolute) later than the shot start hides it until
  then (`motion`: `fade`, `slide_in`, `pop`). The instance id is `inst`, else `id` (`cow`, `cow_2`...).
- Anchors: the library SVG's `data-<name>="x y"` (e.g. `data-beam`) or the bible entry's `grip`, `beam_origin`,
  `flame` become measurable points. `k.anchor("phone", "beam", t)` gives `{x, y}` where that point is at time t,
  in the shot's stage space (the 1080×1920 layout space of `.fx`, before the camera moves), i.e. the numbers
  to use for elements inside `.fx` / `.props`.
- Characters with `view: "three_quarter"` use the bible's `views.three_quarter` drawing (front otherwise).

## Kit light: aimed beam, darken, caption scrim

- **Aimed beam.** A held library prop with a `beam` anchor marker and `"aim": "<character id>"` in the plan gets a beam drawn by the kit
  (`kitBeams` in `kit.js`): an `<svg class="kit-light">` at the top of the group's `.fx` layer (screen blend) with a cone, a glow at the
  beam anchor and a pool on the target's head. It is recomputed every rendered frame from the visible variant's `-anchor-beam` marker
  and the aim character's visible `-head`, so it follows the hand and the target. The creative layer must not draw its own beam for it.
  `REEL.props[host][inst]` carries `aim`, `end` and `beam`.
- **Darken.** A shot with `"darken"` in `fx` gets a kit vignette (`kitDarken`), the bottom of `.fx`: a radial gradient whose centre tracks the mean
  head centre of the current shot's characters (540,820 if none), fading in 0.4 s and out 0.3 s. It keeps the actors lit; the creative
  layer does not build `darken`, and never lays a full-frame dark layer over the actors (overlays above them stay under 0.3 opacity).
- **Caption scrim.** `.slot .cap::before` is a soft dark radial backdrop behind each caption (it pops in with the caption).
- `.fx` layer order: kit darken, the model's fx, kit beams.

## Continuous shots, transitions, actions

- `transition_in` of a shot: `cut`, `match_cut`, `cross_dissolve` (0.6 s), `whip_pan` (0.35 s), `zoom_through`
  (0.5 s), `flash` (0.15 s), `dip_to_black` (0.6 s), `continuous`. The incoming shot starts at the boundary T and the
  outgoing clip is extended by the overlap, so both are on screen during [T, T + dur]: a dissolve fades the
  incoming shot in over the outgoing one, a whip pan slides both sideways with a blur peaking mid-way, a zoom-through
  scales the outgoing shot up into its focus while the incoming settles down from 1.15, a flash is a white overlay
  (0.05 s up before T, 0.1 s down after), a dip fades black in and out around T. `match_cut` is a hard cut; the plan
  keeps the matched object at the same x, y, scale.
- `continuous`: no new shot element. A shot with `transition_in: "continuous"` and the same setting and angle as the
  shot before it is merged into that shot's DOM (same actors, props and set; its characters that are new fade in).
  The camera eases to the new shot's framing over 0.5 s at the boundary, then runs that shot's own move. The merged
  shot still gets its own `k` (its own `start`/`end`, `k.id`), but `k.el`, `k.all` search the whole merged shot and
  its fx/fg markup is wrapped (`#<id>-fxw`) and fades in at its start. Different setting or angle = a normal cut.
- Actor `actions` (absolute times, besides the acting vocabulary): `walk_to {x, y, t, dur, mood}` (the ground point travels
  to x, y with eased ends; legs `#leg-l`/`#leg-r` swing ±18° around their hip pivots at ~2 steps/s in alternation, a 6 px
  body bob; a rig without legs only bobs; a `mood` (angry, scared, tired, happy, sneaky) changes the swing, the stride,
  the bob, the lean and the head, and a scared walk glances round, decision 0038), `turn {view, facing, t}` (0.12 s squash-swap between pre-rendered
  drawings), `pose_to {pose, t}` (0.15 s squash-swap). Acting after a swap works on the drawing that is visible.
  A later shot of the same group whose character entry has another pose / view / facing is an implicit swap at the
  shot's start.

## Poses

Each character can have several drawings that share the same group structure: `standing` (the original,
viewBox 600×900, ground point 300,880), `sitting` and `kneeling` (600×900, ground 300,880) and `lying`
(900×600, ground 450,560, head towards the viewer's left). The bible lists them per character:
`"poses": {"lying": {"svg": "characters/kavita_lying.svg", "viewbox": [900, 600], "ground": [450, 560],
"rig": {"pivots", "bbox", "head_bbox"}}, …}` (a character without `poses` only has `standing`). The plan gives each
character in a shot a `pose`; the composer inlines that drawing and places its ground point at the plan's
`x`,`y` (1 viewBox unit = `scale` px). Pivots, blinks, mouths and acting work the same in every pose. Pose
changes happen on cuts, or live with `pose_to`.

## Rigged actors

A variant with `rig: true` is not a static drawing: its markup is an empty `<g id="<variant id>-rigmount">` and the kit mounts a
rubber-hose rig (`assets/kit/hose.js`, data in `REEL.rigs` / `REEL.rig_poses`) into it. The rig draws the limbs from pose numbers; the
actor's `track` (pose keys at absolute seconds) is evaluated on every frame by one dummy tween, so seeking in any order is exact.
Poses come from the plan (`pose_to`, `gesture`, `reach`), which the composer turns into track keys; `arm_raise_*` and `point_*` do
nothing on a rigged actor. Shot code must not set limb angles or any transform on the rig's inner groups (the rig rewrites them each frame).

Part ids that exist on a rigged actor and are safe to animate from shot code (they are prefixed like any variant, `s1-arjun-head`):
`body`, `head`, `eyes`, `eye-l`, `eye-r`, `brows`, `mouth-closed`, `mouth-half`, `mouth-open`, `arm-l`, `arm-r`, `leg-l`, `leg-r`.
Blinks, mouths, face acting, `head_*`, breathing and the walk's leg swing work as for any actor. A prop the actor holds (`held` on the
variant) is drawn inside its hand, and `k.anchor(inst, name, t)` returns its anchor point at time t, redrawing the rig at t first.

## What the kit does by itself (don't re-implement it in the creative layer)

- **Camera** per shot from `plan.camera` (`static` still gets a 1% drift, so no frame is ever frozen;
  `push_in`, `pull_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `drift`), eased `power2.inOut`,
  origin at `focus_x/focus_y`. Decision 0035 adds: `crash_zoom` (a punch-in in `motion_crash_dur` with `expo.out`, a
  small overshoot, a settle and a kick on landing), `whip_pan` (a continuous shot's reframe becomes a fast `expo.inOut`
  swing; a cut-in lands from the side; both with a sideways smear: the page's `#whip-smear` SVG filter when
  `REEL.smear`), `orbit_left` / `orbit_right` (the camera circles the subject: the set's layers slide with parallax,
  far ones with the camera and foreground ones against it, and with `REEL.set2` the set crossfades to the place's
  drawing that far round; characters and free props swap drawings through the `turn` actions and prop `swaps`
  `reelgen/orbit.py` / `prop_angles.py` add), and `camera.shake` (0-1, seeded jitter on `#<sid>-shake`, on top of any
  move). Whip-pan transitions use the same smear when the page has it.
- **Transitions** from `transition_in` with real overlap (above); plans without `transition_in` keep the old
  `transition_out` (`cut`, `fade`, `dip_to_black`).
- **Per actor:** breathing (`#body` scaleY from the feet), seeded blinks every 2–5 s, mouth shapes
  following the voice **only inside the plan's `speaking` intervals** (closed otherwise), and every
  `acting` entry from the plan, through `k.act`. Floppy parts (decision 0040: a drawing's
  `<g data-drag data-pivot>` groups, hair, a dupatta, a strap, a tail) swing on their own, worked out once from how the
  character moves: never tween a `[data-drag]` group or its contents. Idle arms sway, never as a mirror image. When
  their rules are published (decision 0042) the kit also draws smears behind fast hands, arms and bodies (copies in a
  `[data-smear]` container, never tween one), and idle characters fidget (small weight shifts, glances, a hand to the
  hair: extra `acting` entries marked `fidget`), so don't add idle fiddling of your own.
- **Captions, label, dust, grain, vignette, audio.**

## The creative layer (what S6's model returns)

```json
{
  "settings": [{"id": "<setting id>", "css": "…", "html": "…"}],
  "shots": [{"id": "s1", "props": "…html…", "fg": "…html…", "fx": "…html…", "js": "…body of function (tl, k)…"}],
  "css": "…extra global CSS…",
  "notes": "…"
}
```

- `settings[].html` is only for settings without set angles (v2 skips them): drawn into `.set.set-<id>`; scope CSS
  under `.set-<id>`. Any `id` you use (e.g. SVG gradients) is prefixed per shot by the composer automatically.
- `shots[].fx` is drawn into the shot's `.fx` (above the actors): light and atmosphere. `shots[].props` goes into
  `.props` (BEHIND the actors on angle shots) and is only for small extras that are not library props.
  `shots[].fg` goes into `.fg`; on angle shots it is **clipped to the outer 18 % of the width**. Same id rule. Find your
  elements from JS with `k.el(".my-class")`.
- `shots[].js` is the body of `function (tl, k) { … }`, called once while the timeline is built. Add tweens
  to `tl` at absolute times between `k.start` and `k.end`.
- **Do not draw backgrounds, characters or library props**; do not move actors across the frame (the plan's `walk_to`
  does that). Allowed: light/fx (beams placed with `k.anchor`, fog, flicker, dust motes), small motion of library props'
  named groups (cow tail / head, torch flame), extra acting.

### `k`: the per-shot helper passed to your JS

| Member | What it is |
|---|---|
| `k.id`, `k.host`, `k.start`, `k.end`, `k.dur` | shot id, the id of the DOM shot it lives in (differs for continuous shots) and its window in clip seconds |
| `k.el(sel)`, `k.all(sel)` | `querySelector` / `querySelectorAll` scoped to this shot |
| `k.cam`, `k.set`, `k.props`, `k.fx`, `k.fg` | this shot's camera, set, props, fx and foreground elements |
| `k.screen`, `k.toScreen(selector)` | the layer fixed to the screen (outside the camera), and a build-time move of the shot's elements matching `selector` into it: a card, label or sticker there keeps its size and place whatever the camera does (coordinates are frame px) |
| `k.actor(cid)` | the actor wrapper: animate `x`, `y`, `scale`, `rotation` (transformOrigin "50% 100%" = feet) |
| `k.prop(inst)` | a library prop instance's element (wrapper div, or the `<g>` in the holder's arm) |
| `k.anchor(inst, name, t)` | `{x, y}` of the prop's anchor (`beam`, `flame`, `grip`...) at absolute time t, in stage space (see above); null if unknown |
| `k.part(cid, part, t?)` | a character group (the drawing visible at t, default the shot start), or a named group of a library prop (`k.part("cow","tail")`): `body`, `head`, `brows`, `eyes`, `eye-l`, `eye-r`, `mouth-closed`, `mouth-half`, `mouth-open`, `arm-l`, `arm-r`, or an accessory id |
| `k.pivot(cid, part, t?)` | that part's (or the prop group's) pivot as an `svgOrigin` string, e.g. `"238 312"`: rotate arms and heads around it: `tl.to(k.part("mohit","arm-r"), {rotation: -40, svgOrigin: k.pivot("mohit","arm-r"), duration: .5}, t)` |
| `k.act(cid, action, t, dur, {speed, size})` | play a vocabulary action (below) at time `t`, at a speed and size (optional) |
| `k.rand()` | seeded random number in [0, 1) for this shot (never use `Math.random`) |
| `k.W`, `k.H` | 1080, 1920 |
| `k.palette` | the series style colours: `ground`, `ink`, `accent`, `shadow` |

### Acting vocabulary (`k.act` and the plan's `acting[].do`)

Pulses hold for `dur` (default 0.8 s) then ease back; moves persist until the shot ends. Every one follows the
motion grammar (decision 0037) on its own: it winds up first, arrives past its pose and settles, the head trails body
moves, squashes keep volume and steps arc. Don't add your own wind-ups or settles to these.

Each acting entry has a `speed` and a `size` (decision 0038): `snap` arrives in about 0.1 s, `quick`, `normal`, `slow`
in about 0.7 s (the release, wind-up and settle scale by the square root); `small` goes 0.6× as far, `big` 1.5×, `huge`
2× (a snap or quick move a little further; every part has a limit, so faces never break), and big and huge moves hit
past their pose and hold that extreme 2-4 frames before settling (an accent). The amounts below are `normal`. A look
may animate characters on twos (a new pose every other frame) while the camera stays smooth.

| Action | Kind | Effect |
|---|---|---|

| `brows_raise` / `brows_furrow` | pulse | brows up / down-and-in |
| `eyes_wide` / `eyes_narrow` | pulse | `#eyes` scale up / squash |
| `look_left` / `look_right` / `look_up` / `look_down` | pulse | pupils shift (the whole `#eyes` group moves a little) |
| `head_tilt_left` / `head_tilt_right` | pulse | head rotates ±8° around the neck pivot |
| `nod` / `head_shake` | pulse | two small nods / three small shakes |
| `flinch` | pulse | an impact: squash (volume kept) + duck at full speed, then recover past rest |
| `shiver` | pulse | small fast seeded jitter of the actor for `dur` |
| `arm_raise_l` / `arm_raise_r` | pulse | arm up ~70° around the shoulder |
| `point_l` / `point_r` | pulse | arm out ~85°, held |
| `lean_in` | pulse | actor leans ~5° forward from the feet |
| `step_back` / `step_forward` | move | actor steps 40·scale px away from / towards the way it faces, on a shallow arc, and settles |
| `freeze` | move | no idle breathing from `t` to the shot end (dread) |
| `hold` | move | the character keeps still for `dur`: a move it is in keeps its pose until the hold ends; breathing, sway and blinks pause |

### Hard rules for the creative layer (checked before rendering)

- No `Math.random`, `Date`, `setTimeout`, `setInterval`, `requestAnimationFrame`, `fetch`,
  `XMLHttpRequest`, `import`, `eval`, `new Function`, `repeat: -1`, `yoyo` without a finite `repeat`.
- No network: no `http(s)://`, no `@import`, no `url(` except `url(#…)`, no `<img>`, `<script>`,
  `<iframe>`, `<video>`, `<audio>`, no `on*=` attributes.
- Visible text (shots): No SVG `<text>` elements. Visible words only in HTML stickers or cards: at most 3 words per sticker (numbers, amounts and one-word labels count), at least 44 px, never in the caption band (y 1040–1220) or over a face, and never a sentence the narrator says word for word. Settings (set art) stay shapes only, no text.
- Don't redraw the set, characters or library props; the kit's `.var`, `.prop`, `.fg-set`, `.set-angle` elements are off limits.
- No CSS `transform` on anything you animate with GSAP (set start states with `fromTo`); never animate
  `display`/`visibility`; never touch `.flip`, `.shot`, `.shot-in`, `.cam`, `#captions`, `#label`.
- Don't animate what the kit animates: actor `#body` scaleY (and y while walking), `#leg-l`/`#leg-r` rotation, the actor's x/y for `walk_to`, `#eye-l`/`#eye-r` scaleY, the three mouth
  groups' opacity, the camera.
- Only `tl` tweens at absolute times inside the shot window; finite repeats only
  (`repeat: Math.max(0, Math.floor(k.dur / cycle) - 1)`).
- Keep the caption band (y 1040–1220 px) free of anything bright or busy, and keep faces out of it.
- Fonts: only "ReelHead" (titles, numbers), "ReelCaption" (labels), "ReelHand" (handwriting), "ReelDeva"
  (Devanagari) or a generic family (sans-serif). Never name any other font, not even as a fallback or inside the
  `font:` shorthand (no Arial Rounded, Baloo, Impact, Noto Sans Devanagari). Other names are removed from the page.
- Every text element sets its own `color`: dark on light cards and light on dark ones (a `sticker` defaults to dark
  ink, #1b130d), so text never lands on a background of its own shade; nothing light in the caption band.
- A shot's CSS selectors start with `#<shot id>` (a selector without it is prefixed for you); never style `html`,
  `body`, `:root`, `*` or another shot.

## Motion helpers (`k.m`, bang-motion craft)

`k.m = window.kitMotion(tl, k)` (from `assets/kit/kit_motion.js`). Every time is absolute seconds; every tween has explicit
from values, so seeking is exact. `target` is an element or a selector (resolved with `k.el`); a missing element is a silent no-op.

- `k.m.say(target, t, {dur, stagger})` - kinetic words: splits text into `span.w` words that rise in; `.hl > i` pills then wipe in. Returns the time the text is fully in. Use for every headline or phrase.
- `k.m.pop(target, t, {from, rot, dur, ease})` - soft entrance (scale + tilt + unblur). Use for stickers, icons, cards.
- `k.m.slam(target, t, {from, dur, amp})` - punch entrance with a frame shake. Use for the one punch word of a phrase.
- `k.m.shake(t, {amp, dur})` - short decaying frame shake of the whole shot (xPercent/yPercent only). Use on impacts.
- `k.m.fly(target, t, {from: "left|right|top|bottom", dist, dur, blur})` - directional entrance with motion blur.
- `k.m.out(target, t, {to, dist, dur, blur})` - the mirrored exit; ends at opacity 0.
- `k.m.fall(target, t, {fromX, fromY, fromRot, dx, rot, dur})` - gravity exit off the bottom; pass the element's resting x/y/rotation as from values.
- `k.m.drawOn(target, t, {dur})` - draws an SVG stroke (shape or group) on; hidden before `t`. Use for arrows, underlines, circles.
- `k.m.count(target, from, to, t, dur, {prefix, suffix, decimals, steps})` - seek-safe number counter (tabular figures).
- `k.m.sway(target, t0, t1, {amp, per, origin})` - idle sway between `t0` and `t1` (finite repeat). Use on held props and signs.
- `k.m.sticker(target)` - adds the `sticker` class (cream border + drop shadow, dark ink unless the element sets its own `color`). Build-time only.

Usage rules:
- Layered accretion: every voice-over phrase adds one element that stays; at most 5 elements on screen per scene.
- A punch word gets `slam` (which includes a `shake`).
- Story graphics (cards, icons, pop-ups, price tags) are `sticker`s that `pop`/`fly` in and `fall`/`out` when cleared.
- In-world annotations are handwritten (`font-family: "ReelHand"`) with a `drawOn` arrow, underline or circle pointing at the thing they name.
- Numbers use `count`.
- Hold 0.45-0.7 s between big moves; nothing jittery.
- Never more than two text levels in a shot; text at least 44 px.
- Keep text out of y 1040-1220 (captions) and out of the top 8% and bottom 15% of the frame.

## Shots framed by their subject's size (rule storyboard.framing-sizes)

While the rule is published, staging sets the zoom and aim of close-ups and medium shots from the main subject's
face size (`reelgen/staging.py`, `_frame_sizes`), up to 3x. Such a shot carries `framed` (its settled zoom) and, when
a target was not met, `framing_note`. Its shot prompt gets `camera_view` inside the shot: the stage area on screen once
the camera settles and the zoom everything inside the camera is magnified by. Cards, labels and stickers in those shots
go on the screen layer (`k.toScreen`), off the caption band (y 1040-1220), so the zoom neither magnifies them nor
pushes them onto the captions.
