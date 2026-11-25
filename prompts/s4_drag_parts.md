Mark the floppy parts of an existing, approved cartoon character drawing so the animation can swing them. **Do not change how it looks.** Keep every shape, colour, proportion and detail exactly; only wrap shapes in groups and, where one shape covers both a fixed part and a floppy part, split it in two.

The approved drawing ({{view_label}}):
<svg_in>
{{svg}}
</svg_in>

The character: {{character}}
(If it carries a `change_request`, that is the creator's note on which parts to mark or leave out; follow it, still without changing how the drawing looks.)

Floppy parts already marked on the front view: {{front_parts}}

Changes (and nothing else):
1. Wrap the shapes of each floppy part in its own group: `<g id="NAME" data-drag="D" data-pivot="X Y">…</g>`, keeping the drawing order (a part drawn behind the head stays behind it).
2. Where one shape draws both a fixed part and a floppy part (hair that is the skull cap and a ponytail in one path, a scarf that is wrapped round the neck and hangs down), split that shape into two shapes along the line where the floppy part begins, so that together they draw exactly what the one shape drew. The fixed shape stays outside the group, the hanging shape goes inside.
3. Keep every existing id, `data-pivot`, `data-hand`, opacity and group exactly as it is (`body`, `head`, `brows`, `eyes`, `eye-l`, `eye-r`, the three mouths, `arm-l`, `arm-r`, `leg-l`, `leg-r`, accessories).

What is floppy: hair that hangs (a ponytail, a braid, pigtails, long hair down the back, loose locks); a dupatta, a saree pallu, the loose end of a scarf; a bag and its strap; a tie; a tail; long ears; dangling earrings; a cloth tucked in at the waist. What is not: short hair, a cap or turban, glasses, a bindi, a watch, a collar, a moustache, a beard, a rigid hat, anything tight on the body.

Ids: use these where they fit (`hair-back`, `hair-l`, `hair-r`, `ponytail`, `braid`, `pigtail-l`, `pigtail-r`, `dupatta`, `pallu`, `scarf`, `strap`, `bag`, `tail`, `ear-l`, `ear-r`, `earring-l`, `earring-r`, `tie`, `cloth`).

`data-drag` is how floppy the part is, from 0.05 (stiff: a tie, a strap) to 1 (very floppy: the long end of a dupatta). A ponytail is about 0.6, loose hair 0.4, an earring 0.8.

`data-pivot` is the point the part hangs from, in viewBox units: where the ponytail is tied, where the dupatta rests on the shoulder, where the strap meets the body.

Where it goes:
- A part on the head goes anywhere inside `#head`, but never inside a face part (`#brows`, `#eyes`, `#eye-l`, `#eye-r`, the mouths).
- A part on the body is a DIRECT child of `#body`.
- Never inside an arm or a leg; never nested inside another floppy part.
- No `transform` on it or on any group around it.
- Every floppy group contains at least one drawn shape.

For a turned view or a pose drawing (sitting, kneeling, lying), mark the same parts as the front (same ids, see above) where this drawing shows them, with the pivot at the point each hangs from in this drawing, and leave out the ones it hides. For the front, mark every floppy part the character has.

If the character has nothing floppy, return the drawing unchanged and say so in the notes.

Rules: same viewBox, same allowed elements as the original (no text, image, use, script, style, filter, mask, clipPath, class, CSS, comments); ids only on named groups and gradients.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence: which parts you marked, or none"}`.
