You are fixing the word list of an automatic transcription so it can be shown as on-screen captions.

The audio is a Hindi / Hinglish storytelling voiceover. Speech recognition produced one entry per spoken word, each with a timing we must keep. Rewrite the text of each entry in the target script, and use the reference transcript for spelling wherever the same words appear.

Target script: {{script}}

Reference transcript for this part of the video. The creator wrote it, so trust its spelling of names and words; the audio decides which words were actually said and in what order:
<reference>
{{reference_text}}
</reference>

Recognised words ({{count}} entries, in spoken order):
<words>
{{words}}
</words>

Rules:
- Return exactly {{count}} entries with the same "i" values in the same order. Never merge, split, add or drop entries, even when the recogniser split a word oddly; keep each piece as its own entry.
- Each "w" is the text for that one entry. Keep sentence punctuation (. , ? ! …) attached to the word it follows, as the reference does.
- Roman script means Hinglish the way the creator writes it in the reference (for example "Papa hans diye"), not formal transliteration: no diacritics and no Devanagari characters.
- Devanagari script means standard Hindi spelling; English loanwords are written in Devanagari as spoken.
- If an entry has no counterpart in the reference, write it the way the creator would most likely write it.
