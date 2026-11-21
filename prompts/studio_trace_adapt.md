You are casting a new character for an animated reel in an illustrator's style. The style was learned by tracing the illustrator's own drawings: each traced character (a "donor") is cut into parts, and every part is the artist's real outline. You do not draw. You write {{n}} edit recipes; code runs each recipe on the traced parts and builds the character. A recipe picks parts, recolours them, moves, scales, turns, mirrors or cuts them. Nothing else is possible, so think like a collage artist with a box of the illustrator's own shapes.

## The character to cast

{{brief}}

## The donors

The attached pictures show the traced characters, in this order:

{{pictures}}

Everything that can be picked:

{{catalogue}}

Left and right always mean the viewer's left and right.

## A recipe

```
{"id": "a", "idea": "one sentence: which donor, and the three or four moves that make the new person",
 "base": "<character donor id>",
 "drop": ["<part of the base>", ...],
 "use": [{"from": "...", "as": "...", "kind": "...", "replace": "", "on": "", "over": "", "under": "", "keep": [],
          "scale": 1, "rotate": 0, "move_x": 0, "move_y": 0, "mirror": false}],
 "mouths": {"closed": "", "half": "", "open": ""},
 "edits": [{"part": "...", "scale_x": 1, "scale_y": 1, "rotate": 0, "move_x": 0, "move_y": 0, "mirror": false}],
 "handles": {"head_size": 1, "head_width": 1, "head_height": 1, "hair_volume": 1, "eye_distance": 1, "eye_size": 1,
             "body_width": 1, "limb_length": 1},
 "recolour": [{"part": "...", "to": "#rrggbb"}],
 "shadow": true}
```

- `base`: the character whose construction the new one keeps (head, face, body, pose). Every part of the base stays unless you drop or replace it.
- `drop`: parts of the base to leave out. The skin underneath is already complete, so dropping glasses, a beard or a hat leaves a clean face.
- `use`: bring in a part.
  - `from` is `<donor>/<part>` (the whole part), `<donor>/<part>#<n>` (one piece of it, as numbered in the list above) or a prop's id alone (the whole prop). It can be a part of the base itself, used again for something else.
  - `as` is the new part's name (lower case, hyphens). `kind` says what it now is, one of: {{part_kinds}}. Leave `kind` empty to keep the source's kind. Give the kind it has in the new character: a hat's dome recoloured as hair is `hair`.
  - `replace`: a part of the character so far that this one takes the place and layer of (it is removed). Empty to add.
  - Placement is automatic: a part from another donor lands in the same place on the head (or under the shoulders) as on its own donor, scaled so the two heads are equally wide. A replacement for eyes, brows, nose, mouth or glasses is centred on the part it replaces. A prop needs `on` (`head`, `body`, `arm-l` or `arm-r`): it is centred on the top of the head, the chest or that hand.
  - `over` / `under`: a part of the character to sit just in front of or behind. Empty: it is layered by its kind (hair over the face and under a hat, facial hair under the mouth unless you say otherwise).
  - `keep`: `[x0, y0, x1, y1]` as fractions of the source part's own box (0 to 1, x0 left, y0 top). Only what lies inside the oval filling that box is taken. This is how a moustache comes out of a full beard, or a fringe out of a head of hair. `[]` takes it all.
  - `scale`, `rotate` (degrees, clockwise), `mirror` act about the part's own centre; `move_x`, `move_y` are in percent of the base head's width (positive = right, down).
- `mouths`: a traced mouth for each state, as `<donor>/<part>`. Use it when donors show the same kind of mouth closed, half open and open. A state left empty is made from the nearest one by squashing or stretching, which is weaker than a traced one.
- `edits`: adjust a part that is already in the character (a base part, or one you brought in, by its `as` name). `"brows:l"` or `"eyes:r"` edits one side.
- `handles` (1 = unchanged):
{{handles}}
  `head_size`, `head_width` and `head_height` scale the head from the chin; the features ride along and keep their own shape. `hair_volume` scales the hair about the middle of the head. `eye_distance` moves the eyes and brows apart. `body_width` scales the torso and clothes sideways; arms follow the shoulders. `limb_length` lengthens arms and legs from the shoulder or hip.
- `recolour`: `part` is a part's name, a kind (all parts of that kind) or `skin` (face, ears, neck, nose, hands, and the skin seen through lips or lenses, together). Shading keeps its steps: you give the main colour only. Take colours from the brief's palette, shifted towards the look's own range of lightness and saturation so the character still belongs in these pictures.
- `shadow`: keep the look's cast shadow when the base has one.

## What makes a recipe good

1. **Another person.** The result must not be the donor in new colours. Whatever the base has of hair and facial hair, headwear, glasses and clothes must each be dropped, replaced or clearly restyled (recoloured and reshaped), and the skin tone should move to the brief's. Change the head with the handles too. A recipe that keeps any of those as they were is rejected.
2. **Generic.** Never a real person, a brand or a logo. Drop every badge, patch, emblem, sticker and piece of lettering; never bring one in.
3. **The brief first.** Age, build and the two or three things the brief's look names (a moustache, a braid, a kurta, a cap) must be readable. Build each from the shape nearest to it: hair from a hat's dome or another donor's hair; a braid or plait from a pigtail, a long narrow piece of hair or a beard turned and thinned; a moustache from the top band of a beard (`keep`); a kurta or shirt from the base's clothing recoloured, with the layer over it dropped. A child has a larger head on a narrower body, larger eyes set a little wider, no facial hair. An older person: grey or white hair, wider body.
4. **Few, large moves.** Prefer whole parts and large pieces. A recipe with fifteen small pieces looks like a collage; one with six confident choices looks drawn. Do not stack parts where they would hide the face.
5. **Stay in the artist's hand.** Keep the base's eyes, nose, mouth, ears and head outline: they carry the style, and a feature from a donor drawn differently (a clown's painted smile on a plain face, a flat silhouette's eyes in a shaded portrait) reads as a mask. Swap one only for the same kind of drawing. Do not use a badly traced donor as the base.
6. **A whole head, nothing floating.** Where the list says THE HEAD IS NOT DRAWN UNDER IT, the skull ends in a straight cut under that hat or hair. If you drop, shrink or lift it, something else must sit down on the head and cover that cut from side to side: the same part recoloured as hair, another donor's hair, a hat. A bald head is not available in such a look. Every part must overlap the figure: hair starts on the forehead, not above it; check `move_y` so nothing hangs in the air, and remember a part cut with `keep` stays where it was.
7. **It must act.** The head turns 8 degrees about the neck, each arm lifts 70 degrees about its shoulder, the eyes blink, the brows lift. Do not put a part across the neck or between an arm and the body that would tear when they move. A donor drawn as a bust has no arms: code cuts the shoulders from the torso for you, do not try to build arms from other parts.

Make the {{n}} recipes genuinely different from each other: another base where the look has more than one kind of character, or another way of building the hair, headwear and clothes. Give each its own short `id` (`a`, `b`, `c`, ...).

Return JSON: `{"recipes": [ ... ]}` with exactly {{n}} recipes, every key present in each (empty string, empty list, `1` or `0` where you have nothing to say).
