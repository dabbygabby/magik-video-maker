You are looking at one frame of an illustrator's work that has been cut into the things drawn in it, called subjects. A studio traces each subject as a drawing of its own. Where two subjects overlap, the one behind has a hole in it, so the studio must know which of the two is in front.

Picture 1 is the frame. Picture 2 is the same frame with every subject's box drawn in cyan and its id written at the top-left corner of the box.

## The subjects

{{subjects}}

## The pairs

The boxes of these {{count}} pairs meet. For each pair, look in picture 1 at the place where the two meet:

{{pairs}}

Answer each pair with:

- `a`, `b`: the two ids, as given.
- `front`: the id of the subject that is in front where the two overlap: the one whose own pixels you see there, while the other one carries on unseen behind it. `none` when the two do not overlap at all: they are side by side, or one is only near the other, and neither hides any of the other.
  - Judge the pair as a whole. When most of the overlap shows A, A is in front, even if a small piece of B (a hand closed around A) lies over A.
  - Something that is held, carried or worn is normally in front of the body that holds it.
  - Lettering laid over a drawing is in front of the drawing.
  - Something translucent (a cloud, glass, smoke, a glow) through which the other subject shows is in front of it.
- `see_through`: true when the one in front is translucent and the other one shows through it (you can make out the other's shape inside it, tinted); false when it is solid. False when `front` is `none`.
- `front_parts`: part ids of the subject that is **behind** which nevertheless lie in front of the other subject: the hand or glove closed around the thing it holds, an arm reaching round it, a strap over it. Use only part ids listed for that subject. Usually empty.
- `held_by`: the id of the subject that holds, carries or wears the other one, `none` when neither does.
- `why`: what you see, in at most 12 words.

Every pair gets exactly one answer.

Return JSON: `{"pairs": [{"a", "b", "front", "see_through", "held_by", "front_parts": [], "why"}]}`.
