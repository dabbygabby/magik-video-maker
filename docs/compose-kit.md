# Compose kit: how S6 compositions are built

S6 is split into a **deterministic shell** (Python + `assets/kit/kit.js`) and a **creative layer** written by
Claude (Opus). The shell guarantees what must never drift between runs or shots: characters (inlined from
the bible's SVGs), captions (exact word timings), mouth sync (from the loudness envelope, only while a
character is quoted), blinks and breathing, camera defaults, transitions, dust, grain, vignette, the part
label and the audio. Claude writes what makes each clip unique: the art for each setting, the props, and
the extra motion and acting in each shot.

All times are **absolute seconds on the clip timeline** (0 = first audio sample), never shot-relative.

## Page structure (built by `reelgen/composer.py`)

```
#root                           1080×1920, data-composition-id="main", data-duration = audio length
  <audio id="voice" class="clip">
  #shots
    #<sid>.shot.clip            one per plan shot, data-start/data-duration from the plan
      #<sid>-in.shot-in         transitions animate its opacity
        #<sid>-cam.cam          the camera: kit animates scale / x / y; everything below moves with it
          .set.set-<setting>    the setting's art (from the creative layer), inset -10% so pans never show an edge
          .actors
            #<sid>-<cid>.actor          positioned by the kit from the plan (feet at x,y; height 900·scale px)
              .flip                     static CSS scaleX(-1) when facing left; never animate it
                <svg>                   the character, ids prefixed "<sid>-<cid>-" (e.g. #s2-mohit-arm-l)
          .props                <sid>'s props markup (from the creative layer)
          .fg                   <sid>'s foreground markup (from the creative layer), drawn above the actors
  #dust                         global seeded dust motes (kit)
  #grain  #vignette  #dip       static paper grain, vignette, black overlay for dip_to_black
  #label                        part label ("THE VOICE IN THE FOREST · PART 1")
  #captions.clip                caption groups (exact timings, emphasis word in the accent colour)
```

## What the kit does by itself (don't re-implement it in the creative layer)

- **Camera** per shot from `plan.camera` (`static` still gets a 1% drift, so no frame is ever frozen;
  `push_in`, `pull_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `drift`), eased `power2.inOut`,
  origin at `focus_x/focus_y`.
- **Transitions** from `plan.transition_out` (`cut`, `fade` ≈ 0.3 s cross-dissolve, `dip_to_black` ≈ 0.5 s).
- **Per actor:** breathing (`#body` scaleY from the feet), seeded blinks every 2–5 s, mouth shapes
  following the voice **only inside the plan's `speaking` intervals** (closed otherwise), and every
  `acting` entry from the plan, through `k.act`.
- **Captions, label, dust, grain, vignette, audio.**

## The creative layer (what S6's model returns)

```json
{
  "settings": [{"id": "<setting id>", "css": "…", "html": "…"}],
  "shots": [{"id": "s1", "props": "…html…", "fg": "…html…", "js": "…body of function (tl, k)…"}],
  "css": "…extra global CSS…",
  "notes": "…"
}
```

- `settings[].html` is drawn into `.set.set-<id>` of every shot that uses that setting, so it may appear
  several times on the page: style it with classes scoped under `.set-<id>`. Any `id` you use (e.g. SVG
  gradients) is prefixed per shot by the composer automatically; reference them only through `url(#id)` /
  `href="#id"` inside the same markup.
- `shots[].props` / `shots[].fg` are drawn into that shot's `.props` / `.fg`. Same id rule. Find your
  elements from JS with `k.el(".my-class")` (scoped to the shot).
- `shots[].js` is the body of `function (tl, k) { … }`, called once while the timeline is built. Add tweens
  to `tl` at absolute times between `k.start` and `k.end`.

### `k`: the per-shot helper passed to your JS

| Member | What it is |
|---|---|
| `k.id`, `k.start`, `k.end`, `k.dur` | shot id and its window in clip seconds |
| `k.el(sel)`, `k.all(sel)` | `querySelector` / `querySelectorAll` scoped to this shot |
| `k.cam`, `k.set`, `k.props`, `k.fg` | this shot's camera, setting, props and foreground elements |
| `k.actor(cid)` | the actor wrapper: animate `x`, `y`, `scale`, `rotation` (transformOrigin "50% 100%" = feet) |
| `k.part(cid, part)` | a character group: `body`, `head`, `brows`, `eyes`, `eye-l`, `eye-r`, `mouth-closed`, `mouth-half`, `mouth-open`, `arm-l`, `arm-r`, or an accessory id |
| `k.pivot(cid, part)` | that part's pivot as an `svgOrigin` string, e.g. `"238 312"`: rotate arms and heads around it: `tl.to(k.part("mohit","arm-r"), {rotation: -40, svgOrigin: k.pivot("mohit","arm-r"), duration: .5}, t)` |
| `k.act(cid, action, t, dur)` | play a vocabulary action (below) at time `t` |
| `k.rand()` | seeded random number in [0, 1) for this shot (never use `Math.random`) |
| `k.W`, `k.H` | 1080, 1920 |
| `k.palette` | the series style colours: `ground`, `ink`, `accent`, `shadow` |

### Acting vocabulary (`k.act` and the plan's `acting[].do`)

Pulses hold for `dur` (default 0.8 s) then ease back; moves persist until the shot ends.

| Action | Kind | Effect |
|---|---|---|
| `brows_raise` / `brows_furrow` | pulse | brows up / down-and-in |
| `eyes_wide` / `eyes_narrow` | pulse | `#eyes` scale up / squash |
| `look_left` / `look_right` / `look_up` / `look_down` | pulse | pupils shift (the whole `#eyes` group moves a little) |
| `head_tilt_left` / `head_tilt_right` | pulse | head rotates ±8° around the neck pivot |
| `nod` / `head_shake` | pulse | two small nods / three small shakes |
| `flinch` | pulse | quick shrink + duck, then recover |
| `shiver` | pulse | small fast seeded jitter of the actor for `dur` |
| `arm_raise_l` / `arm_raise_r` | pulse | arm up ~70° around the shoulder |
| `point_l` / `point_r` | pulse | arm out ~85°, held |
| `lean_in` | pulse | actor leans ~5° forward from the feet |
| `step_back` / `step_forward` | move | actor slides 40·scale px away from / towards the way it faces |
| `freeze` | move | no idle breathing from `t` to the shot end (dread) |

### Hard rules for the creative layer (checked before rendering)

- No `Math.random`, `Date`, `setTimeout`, `setInterval`, `requestAnimationFrame`, `fetch`,
  `XMLHttpRequest`, `import`, `eval`, `new Function`, `repeat: -1`, `yoyo` without a finite `repeat`.
- No network: no `http(s)://`, no `@import`, no `url(` except `url(#…)`, no `<img>`, `<script>`,
  `<iframe>`, `<video>`, `<audio>`, no `on*=` attributes, no `<text>` or visible text of any kind.
- No CSS `transform` on anything you animate with GSAP (set start states with `fromTo`); never animate
  `display`/`visibility`; never touch `.flip`, `.shot`, `.shot-in`, `.cam`, `#captions`, `#label`.
- Don't animate what the kit animates: actor `#body` scaleY, `#eye-l`/`#eye-r` scaleY, the three mouth
  groups' opacity, the camera.
- Only `tl` tweens at absolute times inside the shot window; finite repeats only
  (`repeat: Math.max(0, Math.floor(k.dur / cycle) - 1)`).
- Keep the caption band (y 1040–1220 px) free of anything bright or busy, and keep faces out of it.
