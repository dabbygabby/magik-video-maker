A new cast character has been built as a bust (head and shoulders) out of an illustrator's traced shapes. Code will now draw the rest of the figure, standing: a torso, two arms as tubes with a hand, two legs as tubes, shoes. All of it is plain flat shapes. You decide what the character wears below the neck, as colours and a few fixed words. You do not draw.

## The character

{{brief}}

## The busts

There are {{n}} candidate busts for this character. The attached pictures show them in this order:

{{pictures}}

{{candidates}}

## What to return for each candidate

```
{"id": "<the candidate's id>",
 "top": {"colour": "#rrggbb", "length": "waist | hip | thigh | knee | ankle", "sleeves": "none | short | long",
         "sleeve_colour": "", "cuff_colour": ""},
 "bottom": {"kind": "trousers | shorts | skirt | none", "colour": "#rrggbb"},
 "shoes": {"colour": "#rrggbb"},
 "keep": ["<clothing part of the bust>", ...]}
```

- `top`: the main garment on the torso. `colour` is the colour the bust already shows on the shoulders and upper chest, so the body joins the bust without a seam; take it from the picture and the part list, not from the brief, when the two differ. `length` is where its hem falls: a shirt or T-shirt `hip`, a short jacket `waist`, a kurta or tunic `knee`, a long dress or robe `ankle`. `sleeves`: `long` covers the arm to the wrist, `short` to the elbow, `none` leaves the arm bare.
- `sleeve_colour`: only when the sleeves differ from the body of the top (a waistcoat over a shirt: the sleeves are the shirt's colour). `""` = the top's colour.
- `cuff_colour`: a band at the wrist in another colour, only with long sleeves. `""` = none.
- `bottom`: what covers the legs. `trousers` reach the ankle (also pyjama or leggings under a kurta), `shorts` end above the knee, `skirt` ends at the knee, `none` only under a top of `knee` or `ankle` length with bare legs. Its colour must differ clearly from the top's, or the figure reads as one block.
- `shoes`: one colour, clearly different from the trousers (or from the skin for bare legs).
- `keep`: the bust's own clothing pieces that stay on the new torso, drawn over the top in the artist's shapes. Keep only small pieces that sit round the neck or hang down the middle of the chest: a collar, a ruff, a bib, a scarf, a shirt front, a necklace. Never keep a part that is the garment's whole body, its sleeves, or anything that spreads to the picture's sides: those are redrawn by code in `top.colour`. Use the part ids from the list, `[]` when nothing qualifies. The list says what code would keep by itself; follow it unless the picture shows it is wrong.

Colours: the outfit must say what the brief says (a mustard kurta, a brown waistcoat over a cream kurta, a red T-shirt) in the colours the bust already has, staying inside the look's range of lightness and saturation as the bust does. A generic, plain outfit: no logos, no lettering, no pattern.

The same character is behind every candidate, so the outfits should agree on what is worn; they may differ in colour where the busts differ.

Return JSON: `{"outfits": [ ... ]}` with one entry per candidate, every key present.
