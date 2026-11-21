You are preparing a reference picture for an animation studio that learns a drawing style by tracing it. The attached picture is one frame of an illustrator's work, {{width}} x {{height}} px. A phone app's interface has already been painted out of it; ignore any smudge or stray icon that is left.

List what is drawn in the picture, so that each thing can be cut out and traced as a drawing of its own, and say which parts each thing is made of.

## Subjects

A subject is one thing worth keeping as a separate drawing. Its `kind` is one of {{subject_kinds}}:

- `character`: each person, animal or creature, together with what it wears.
- `prop`: each object, device, card, sticker or mock-up. Something a character holds is its own subject when it is bigger than the character's head; a small held or worn thing (a pen, a badge, an earring) is a part of the character instead. Never list the same thing twice.
- `type`: each designed block of lettering that belongs to the artwork: a headline, a small label, a caption. Lettering printed on a prop (the words on a card, the text on a screen) is a part of that prop, not a subject.
- `background`: the surface everything sits on, with its texture, glow or big flat shapes. List it once.
- `photo`: each photograph or video frame of the real world, and each inset, window or frame that shows one (a person filmed by a camera, real footage inside a rounded box). A photo is kept as a picture and never traced: give it an empty `parts` list, and do not list what is in it as subjects of their own. A drawing of a person is a `character`, not a photo.

At most {{max_subjects}} subjects; when there are more, keep the ones that carry the look.

For each subject give:

- `name`: a short label for what it is, 1 to 3 words in sentence case (`Presenter`, `Phone`, `Note card`, `Headline`, `Backdrop`, `Video inset`). People read it on a card, and an id is made from it, so two subjects must not share a name (`Section label`, `Corner label`).
- `describe`: a phrase of 3 to 9 words that picks this thing out in this picture by what it looks like, starting with "the" (`the man in a cream cap and green jacket`, `the white note card held by orange tape`). A detector will be asked to find exactly this phrase, so describe one thing, not two.
- `kind`.
- `box`: `x0`, `y0`, `x1`, `y1` as fractions of the picture's width and height (0 to 1, `x0` left, `y0` top), tight around everything that belongs to the subject, including a shadow drawn with it. A subject cut by the frame ends at the frame.
- `parts`: see below.

`name` and `describe` say what a thing is, never who it is or which brand: no person's name, no company or product name, no word that is written in the picture. That holds for a photo too: `Video inset`, `the rounded video frame of a man talking`.

## Parts

The parts of a subject, listed back to front (the first is drawn first, the last lies on top). A part is something with pixels of its own that an animator would move or restyle separately. Its `kind` is one of {{part_kinds}}.

- For a character: the cast shadow drawn with it (if any), neck, each piece of clothing, ears, the skin of the head, facial hair, mouth, nose, eyes, brows, glasses, hair or headwear and its pieces (a cap's crown, brim and badge are three parts), hands, small things it holds or wears.
- For a prop: its main surfaces as a maker would name them (a phone: body, screen, the lettering on the screen, the icons and buttons, its shadow), usually 2 to 8 parts.
- For type: one part for each piece that looks different (the plain words, an accent word in another colour or script, an underline).
- For the background: the surface, and any glow or large shape on it.

Rules for parts:

- List only what is visible in this picture. Do not list a part that is hidden or that you would have to imagine.
- A left and a right of the same thing are one part (`eyes`, `brows`, `ears`, `hands`), unless they look different.
- Shading, highlights and folds on a part are not parts. A pattern or picture printed on a part belongs to that part.
- At most {{max_parts}} parts per subject.

For each part give:

- `name`: a short label, 1 to 3 words in sentence case, unique inside the subject (`Jacket`, `Beard`, `Cap badge`, `Dotted shadow`, `Screen`).
- `describe`: a phrase of 2 to 8 words starting with "the" that a detector can find in a close-up of this subject (`the black glasses frame`, `the dark green cap brim`).
- `kind`.
- `thin`: true when the part is small or line-like and its exact pixels matter (eyes, brows, mouths, glasses frames, small badges, earrings, lines, straps, underlines), false for everything with real area.

Return JSON: `{"subjects": [{"name", "describe", "kind", "box": {"x0", "y0", "x1", "y1"}, "parts": [{"name", "describe", "kind", "thin"}]}]}`.
