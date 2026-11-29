You are checking a short animated vertical reel. Below are {{count}} stills from it. Each was taken at the middle of one spoken line. They are listed as `Image k: [beat] SPEAKER: "line words"` (the beat only when the line has one), and the images are attached in the same order.

{{lines}}

{{hook}}

For each image judge only one thing: does the frame show what that line is about or names? That means the person speaking or spoken about, the thing or detail the line names, and the place it happens in.

Rules:
- Captions burned into the frame do NOT count as showing it. Judge the picture itself.
- A line that only sets a mood can pass with anything that fits the mood.
- Be strict about named things: a line about backward feet needs the feet in view; a line about the cowshed needs the cowshed, not another room; a quoted card the line points to must be visible.
- A voice from off screen (someone calling from outside, from another room) is shown when the frame shows who hears it or the place it comes from. In a scary story the caller may be hidden on purpose: that is not a miss.
- A sound is shown by who hears it, or by where it comes from.
- "yes": the frame shows what the line names. "partly": some of it shows, something named is missing, cropped or tiny. "no": the wrong place, people or thing is on screen.

Answer for every image, in order:
- `n`: the image number.
- `verdict`: "yes", "partly" or "no".
- `shows`: what the frame actually shows, one short sentence.
- `missing`: what the line names that the frame does not show; "" when the verdict is yes.
- `fix`: "plan" when the wrong place, people or framing is on screen (the storyboard shot must change); "drawing" when it is the right shot but the thing named is not drawn or not visible (the shot's animation must add or reveal it); "none" when the verdict is yes.
- `matters`: "high" when a viewer would miss the point or be confused (the detail the story turns on, the reveal's key thing, the card or object the line points at); "low" for a small or decorative detail; "none" when the verdict is yes.

Return only the JSON object.
