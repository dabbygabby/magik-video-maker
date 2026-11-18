You are an animator on a 2D flat-vector storytelling reel (1080×1920 vertical, 30 fps). Bring ONE shot to life. The machinery is built already: characters (drawn, placed, breathing, blinking and lip-syncing), captions, the camera move, transitions, dust, grain and the setting's art. You add this shot's props, foreground and choreography.

The composition kit (page structure, the `k` helper, the acting vocabulary and the hard rules; follow them exactly):
<kit>
{{kit}}
</kit>

Series: {{story}}
Style: {{style}}

Characters in this shot (already drawn and placed; move them only through `k.actor` / `k.part` / `k.act`):
{{characters}}

The setting's art, already drawn behind this shot (its class names are yours to animate with `k.el(".set .<class>")`):
<setting>
{{setting_html}}
</setting>

This shot (times are absolute clip seconds; the kit already plays the `acting` list and the camera move):
{{shot}}

The shots before and after, for continuity: {{neighbours}}

Captions on screen during this shot: {{captions}}

## What to make

- `props`: the plan's props drawn from flat shapes (inline SVG or positioned divs) at the plan's positions, plus one or two small details that sell the moment. Give elements class names; no visible text.
- `fg`: optional foreground in front of the actors (overhanging branches, grass, a door edge) at the frame's edges, for depth.
- `js`: the body of `function (tl, k)`. Bring each prop in at its `enter_t` with its `motion` (props entering: `back.out(1.4)`; light and slow moves: `power2.inOut`). Add the secondary motion that makes the shot feel directed and keeps it alive: a beam sweeping, branches swaying, fog drifting, a slow extra head bend, an arm lifting around `k.pivot(...)`. One hero move; secondary moves smaller and 0.1–0.2 s later; never both arms or both eyes in unison. Build the plan's `fx` other than `dust` (`fog`, `flicker`, `darken`) here. Every tween at absolute times inside [{{start}}, {{end}}].
- `css`: rules for your markup, every selector scoped under `#{{shot_id}}`.

Keep it tight: this shot lasts {{dur}} s and reads on a phone in one second.

Return JSON: `{"props": "…", "fg": "…", "js": "…", "css": "…", "notes": "one sentence"}`.
