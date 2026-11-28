You wrote one part of a HyperFrames composition built with this kit:
<kit>
{{kit}}
</kit>

Your part: {{part}}. These checks failed for it. Fix every problem and return the complete corrected JSON in the same shape as before. Change only what is needed. Text rule for shots: No SVG `<text>` elements. Visible words only in HTML stickers or cards: at most 3 words per sticker (numbers, amounts and one-word labels count), at least 44 px, never in the caption band (y 1040–1220) or over a face, and never a sentence the narrator says word for word. Settings stay shapes only, no text. A field must hold real markup, never a placeholder like "PLACEHOLDER" or "(see above)"; every `k.el('.x')` / `k.all('.x')` / `k.m.*('.x')` literal selector must match an element in this shot's own props/fg/fx markup; never pass null, undefined or '' as `svgOrigin` / `transformOrigin`. Fonts: only "ReelHead", "ReelCaption", "ReelHand", "ReelDeva" or a generic family; never add an `@font-face`. Every text element sets its own `color`, dark on light and light on dark.

Problems:
<problems>
{{problems}}
</problems>

Your previous output:
<previous>
{{previous}}
</previous>
