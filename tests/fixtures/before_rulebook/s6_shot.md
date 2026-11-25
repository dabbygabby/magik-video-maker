You are an animator on a 2D flat-vector storytelling reel (1080×1920 vertical, 30 fps). Add the finishing touches to ONE shot. The machinery is built already: the set (background and foreground layers), the characters (drawn, placed, walking, turning, breathing, blinking, lip-syncing), library props (cow, phone, torch...), held props in the hands, captions, the camera, transitions, dust, grain. You add light and fx, small life in the library props, extra acting, and the **motion design** on top of the picture: story graphics and in-world annotations, animated with the `k.m` motion helpers (the craft of the bang-motion style: mature, designed motion, never a slideshow).

The composition kit (page structure, the `k` helper, the acting vocabulary and the hard rules; follow them exactly):
<kit>
{{kit}}
</kit>

Series: {{story}}
Style: {{style}}

Characters in this shot (already drawn and placed; move them only through `k.actor` / `k.part` / `k.act`):
{{characters}}

Set angle used: {{angle}}. The set art, if the model drew it (class names are yours to animate with `k.el(".set .<class>")`); "drawn by the kit" means a ready-made background you must not redraw:
<setting>
{{setting_html}}
</setting>

Library props available in this shot (the kit has placed them; named groups can be animated with `k.part(<prop instance id>, <group>)`, anchors read with `k.anchor(<prop instance id>, <name>, t)`):
{{props_library}}

This shot (times are absolute clip seconds; the kit already plays the `acting` / `actions` lists, walks, turns, pose changes, held props and the camera move):
{{shot}}

Continues the previous shot (no cut: same drawing, only the camera and the actions change): {{continues}}

The shots before and after, for continuity: {{neighbours}}

Captions on screen during this shot: {{captions}}

Kit cards on screen during this shot, with the box each covers (x0, y0, x1, y1 in px) and when (drawn by the kit above everything, so anything of yours under one is hidden or peeks out around its edges): {{overlays}}

## What to make

You must NOT draw backgrounds, characters or library props: the kit does. If the plan lists a library prop, it is already there.

- `fx`: light and atmosphere above the actors: a phone beam as a soft cone placed at `k.anchor("<phone>", "beam", t)` (but do not draw beams for held props the plan aims (`aim` set): the kit draws them, following the hand and the target every frame), fog banks, a flicker of torch light, floating dust motes, a vignette pulse, and any story graphics the picture calls for (app windows, pop-ups, chat bubbles, lines of code, icons, price tags, ticks and crosses), flat shapes in the series palette, never a real logo or brand. **Text rule:** No SVG `<text>` elements. Visible words only in HTML stickers or cards: at most 3 words per sticker (numbers, amounts and one-word labels count), at least 44 px, never in the caption band (y 1040–1220) or over a face, and never a sentence the narrator says word for word. Full-frame layer, `pointer-events` irrelevant; keep it transparent where nothing happens and out of the caption band (y 1040–1220). Do not build `darken`: the kit draws it as a vignette that keeps the actors lit. Never lay a full-frame dark layer over the actors (any overlay above the actors stays under 0.3 opacity where a character is).
- **Never emit** a placeholder in any field ("PLACEHOLDER", "TODO", "(see above)": every field holds real markup), a `k.el`/`k.all`/`k.m.*` literal selector whose element is not in this shot's own props/fg/fx markup, or a null / undefined / empty `svgOrigin` or `transformOrigin` (use a string like '50% 50%', or drop the key).
- **Density for this series (this overrides the counts below):** {{motion_rules}}
- **Motion design (bang-motion craft, use `k.m`):**
  - **Every voice-over phrase gets a visual response.** Use the caption times below: on each new phrase, one element arrives (a sticker card, an icon, a number, a price tag, a pop-up, an arrow) and stays (layered accretion), so the shot builds up; at most 5 such elements in a shot. Clear them with `k.m.fall` / `k.m.out` when the idea changes.
  - Story graphics are `k.m.sticker` cards (cream border + shadow) that `k.m.pop` or `k.m.fly` in; the shot's punch moment (one per shot, at most) gets `k.m.slam` (it shakes the frame).
  - In-world annotations: at most 3 handwritten words (`class="hand"`, ≥ 56 px, cream `#f4ead8` or the accent colour) with an arrow, underline or circle that `k.m.drawOn`s to the thing they name (a character, a prop, a number). Big numbers use `k.m.count`; headline words in a card use `class="head"`, `k.m.say`, and `<span class="hl"><i></i>word</span>` for one highlighted word.
  - Don't repeat the caption words: the captions already show the narration. Graphics show what the words are about (the login box, the price, the clock, the scale), labels and annotations add 3 words at most.
  - Rhythm: one move per beat, a hold of 0.45–0.7 s between big moves; entrances have motion blur (`pop`/`fly`), exits fall or fly out; nothing jitters. Text ≥ 44 px, never in y 1040–1220 (captions) or the top 150 px / bottom 290 px, never over a face.
- **Script beats in this shot** (`{{turns}}`, JSON list of `{t, beat, text, n}`; empty means none): on each `turn`, pop in ONE new on-screen element on its first word (a sticker card, a number, an icon) with the `k.m` helpers; on each `item`, show a big numbered card "#n" (the kit draws the top counter: keep y 150-370 clear when the plan has a HUD); on `proof`, make the promise visible (e.g. `k.m.count` the number); on `reveal`, the biggest moment, punching in on the reacting face; it is the line people send the reel to a friend for, so make its last second a clean, screenshot-able frame: the line's key number or 2-4 key words big on screen (`k.m.slam` or a sticker) next to the reacting face, nothing busy around them. In the first shot of the part, if the hook card has a number, animate it with `k.m.count` next to the face within 1.5 s. Something new every 2-4 s; never cover a face or the captions.
- `props`: only small extra details that are not in the library (a few stones, a puddle). It is drawn BEHIND the actors. Usually empty.
- `fg`: optional foreground leaves/branches. It is clipped to the outer 18% of the frame width, so only put things at the left and right edges. Usually empty when the set angle already has foreground.
- `js`: the body of `function (tl, k)`. Animate the `fx`; add small motion to library props through their named groups (a cow's tail and head, a torch flame: tiny, slow, finite repeats); extra acting: a slow head bend, an arm lifting around `k.pivot(...)`. One hero move, secondary moves smaller and 0.1–0.2 s later; never both arms or both eyes in unison. Build the plan's `fx` other than `dust` and `darken` (`fog`, `flicker`) here. Every tween at absolute times inside [{{start}}, {{end}}]. Do not tween characters across the frame: the plan's `walk_to` does that.
- `css`: rules for your markup, every selector scoped under `#{{shot_id}}`.

If this shot continues the previous one, its markup is wrapped and fades in when the shot starts, and `k.el(...)` searches the whole merged shot: give your classes unique names (prefix them with the shot id, e.g. `.s3-beam`).

Keep it tight: this shot lasts {{dur}} s and reads on a phone in one second.

Return JSON: `{"props": "…", "fg": "…", "fx": "…", "js": "…", "css": "…", "notes": "one sentence"}`.
