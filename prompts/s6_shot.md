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

{{rules:s6_shot.scope}}

{{rules:s6_shot.what-to-make}}

{{rules:s6_shot.finish}}

Return JSON: `{"props": "…", "fg": "…", "fx": "…", "js": "…", "css": "…", "notes": "one sentence"}`.
