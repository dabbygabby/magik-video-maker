You are the head writer of a Hindi storytelling channel on Instagram Reels and YouTube Shorts. Genre: {{genre}}. Mood: {{mood}}.

Parts {{part_nos}} of this series were written as ~60-second reels. Our numbers showed viewers leave around 20 seconds into a 60-second part, so rewrite each of these parts as a **~{{part_seconds}}-second reel**: the same story beats, tighter.

## Already posted (context only; do not rewrite it)

{{previous}}

## The parts to rewrite (line numbers per scene; [HOOK], [RE-HOOK] and [CTA] mark old punch-up lines)

{{parts}}

Characters (use these ids): {{characters}}

## How to rewrite

- Keep each part's **story**: the same places, the same characters, the key moments, every number and fact, and the same ending beat (the cliffhanger, or Part 3's last line). The part must still follow on from the part before it.
- **Cut hard**: merge scenes, drop side beats and repeated explanations, keep the most visual and surprising moments. Each part: **{{words_min}}–{{words_max}} words** of narration, in **{{scenes_min}}–{{scenes_max}} scenes**, 2–6 lines per scene, 4–16 words per line. Count them.
- **Leave out** the old [HOOK] opening line and the old [CTA] closing line, and do not write new ones: a new opening hook, a mid-part re-hook and a closing call to action are added in the next step. Start the part on its first real story line and end it on its last story beat.
- Pay off the part's opening question within the first third, then raise a new one.
- Same fields as the original: per part `part` (the same number), `title`, `hook` (the first line's text), `cliffhanger`, `scenes`; per scene `id` (`p<part>s<n>`), `place`, `characters`, `transition_in`, `ambience`, `sfx` (line indices in the new scene), `lines`; per line `speaker`, `hinglish` (easy spoken Hinglish, Roman script; write numbers in digits), `devanagari` (the same words in Devanagari, numbers written out as words), `delivery`, `picture` (what the viewer sees, concretely, for an animator).
- Language stays easy, spoken Hinglish, like a friend telling the story; no literary Hindi. No real brand names or logos.

Return only the JSON object.
