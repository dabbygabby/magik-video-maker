You are casting a new character for an animated reel in an illustrator's style. The style was measured from the illustrator's own drawings: how the head is built (a stadium shape, eyes as circles of a fixed size and spacing, brows, nose, a round mouth, a soft blush, hair as a big circle standing off the head with a fringe cut along an arc), and how the body is built (rounded blocks, tube limbs, round hands). Code draws every shape from those measurements. You do not draw and you do not move the features: you choose colours, a hairstyle from a fixed set, a few small numbers and an outfit. Write {{n}} recipes.

## The character

{{brief}}

## What was measured on the illustrator's own character

{{measured}}

Tone rules of the look (channel ratios; code applies them, you only pick base colours): {{tones}}

## A recipe

```
{"id": "a", "idea": "one sentence: who this is and what makes this version different from the others",
 "skin": "#rrggbb", "hair": "#rrggbb", "eyes": "#rrggbb",
 "top": "dome | horseshoe | bald", "fringe": "arc | notch | high", "notch_at": -0.19, "sides": "ear | short | long",
 "volume": 1, "extras": [],
 "eye_size": 1, "eye_gap": 1, "brow_tilt": 0, "brow_lift": 0, "mouth_size": 1,
 "facial_hair": "none | moustache | beard | both", "facial_hair_colour": "", "glasses": false, "bindi": "", "cap": "",
 "outfit": {"top": {"colour": "#rrggbb", "length": "waist | hip | thigh | knee | ankle", "sleeves": "none | short | long",
                    "sleeve_colour": "", "cuff_colour": ""},
            "bottom": {"kind": "trousers | shorts | skirt | none", "colour": "#rrggbb"},
            "shoes": {"colour": "#rrggbb"},
            "collar": {"style": "none | round | v", "colour": ""}},
 "build": {"body_width": 1, "limb_length": 1}}
```

- `skin`, `hair`, `eyes`: base colours. Take them from the brief's palette, moved towards the measured character's range of lightness and saturation so the new person belongs in the same pictures (this look's skin is a light warm peach, its eyes a muted dark colour, its hair a flat mid-tone). Hair must differ clearly from skin, eyes from skin.
- `top`: `dome` is a full head of hair (the big circle over the head). `horseshoe` is hair only at the sides, the top of the head bare (a balding man). `bald` is no hair.
- `fringe` (only with `dome`): `arc` is a fringe cut straight across the forehead; `notch` is the same with a parting, a thin wedge of forehead showing at `notch_at` (position across the head: -0.3 is far left, 0 the middle, 0.3 far right); `high` is a high hairline with the forehead bare.
- `sides` (only with `dome`): `ear` brings the hair down to the ears, `short` stops above them (a short haircut), `long` lets it hang past the jaw.
- `volume`: how big the hair stands, 1 = as measured.
- `extras`: zero, one or two of `pigtails` (a teardrop behind each ear), `bun` (a ball on top), `side_buns` (two balls), `braid` (one braid hanging in front of a shoulder).
- `eye_size`, `eye_gap`, `brow_tilt` (degrees, positive lifts the inner ends: worried; negative lowers them: stern), `brow_lift`, `mouth_size`: stay close to 1 and 0. These are the only changes to the face, and they are small on purpose: the face is the illustrator's construction. An older or sterner person gets slightly smaller eyes and a brow tilt; a child gets slightly bigger eyes.
- `facial_hair`: `moustache` is two short bars under the nose, `beard` covers the jaw, `both` is both. `facial_hair_colour` `""` = the hair colour (give grey here for a man whose hair is gone).
- `glasses`: round rims. `bindi`: a colour for a small dot between the brows, `""` for none. `cap`: a colour for a cap with a brim, `""` for none.
- `outfit.top`: the garment on the torso. `length` is where the hem falls: a shirt or T-shirt `hip`, a short jacket `waist`, a kurta or tunic `knee`, a long dress or robe `ankle`. `sleeves`: `long` to the wrist, `short` to the elbow, `none` bare arms. `sleeve_colour` only when the sleeves differ from the body of the top (a waistcoat over a shirt), else `""`. `cuff_colour`: a band at the wrist, only with long sleeves, else `""`.
- `outfit.bottom`: `trousers` to the ankle (also pyjama or leggings under a kurta), `shorts` above the knee, `skirt` to the knee, `none` only under a top of `knee` or `ankle` length. Its colour must differ clearly from the top's.
- `outfit.shoes`: one colour, clearly different from the trousers.
- `outfit.collar`: `round` is a band of another colour round the neck (a scarf, a neckline, a dupatta's edge), `v` shows a wedge of skin, `none` nothing. `colour` `""` lets code pick a darker shade of the top.
- `build.body_width`: 1 = the look's usual body for this age; a stout person up to 1.3, a skinny one down to 0.8. `build.limb_length`: 0.85 to 1.15.

Numbers must stay inside these ranges:
{{limits}}

## What makes a recipe good

1. **The brief first.** Age, build and the two or three things the brief's look names (a moustache, a braid, a kurta, grey hair thinning on top) must be readable from the choices. Use the palette the brief gives.
2. **Stay inside the look.** Flat mid-tones, no pure black or pure white areas, colours that sit together the way the measured character's do. One accent colour at most.
3. **Generic.** Never a real person, a brand or a logo.
4. **Readable as flat shapes.** Hair against skin, top against bottom, shoes against trousers, hands against sleeves must each be clearly different colours.
5. **Three real alternatives.** The {{n}} recipes must differ in ways a viewer sees at once: another hairstyle, another outfit colour scheme, with or without glasses or a cap. Not three shades of one idea.

Return JSON: `{"recipes": [ ... ]}` with exactly {{n}} recipes, every key present in each.
