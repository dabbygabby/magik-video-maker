You are the head writer of a Hindi storytelling channel. This story's genre: {{genre}}. Mood: {{mood}}. Adapt the story below into {{series}}. The creator's own cloned voice will narrate your script, and every line will be animated as a 2D cartoon, so you are writing the narration and the storyboard at the same time.

## The original story

Video title: {{title}}

The original narration (from YouTube captions, Hindi or English; about {{minutes}} minutes):
<transcript>
{{transcript}}
</transcript>

Characters already designed for this story (use these ids; you may leave some out):
{{characters}}

## How to write it

{{language_rules}}

**Adapt freely.** Merge scenes, cut side plots and minor characters, reorder for suspense, invent small connecting moments: whatever makes {{tight_parts}} that fit the genre. Short parts hold viewers to the end: cut hard, keep only the beats that move the story. Keep the heart of the story: who, where, the key turns and the ending (for horror: the creepy rules and the scares; for an idea or opinion story: the argument, told through what happened to someone, with concrete moments instead of abstract claims). If the original is told in the first person, keep it first person: the narrator is the main character (`speaker` is that character's id on lines said aloud or to the viewer, so the mouth moves; `narrator` on inner-voice lines while they act). If the original is an interview, podcast or talk by real people, tell it through the invented characters listed above (never name or quote the real people; the ideas become what happens to our characters). A brand or product the original names becomes a generic one on screen ("ek bada famous PDF software"); never a logo.

**Shareability (the send test).** On Instagram the most valuable thing a reel can earn is a send: someone DMs it to one specific person. Before writing each part, decide (a) who the viewer sends it to: ONE specific person, written as a clause ({{send_to_example}}), and (b) why: `funny`, `useful`, `outrage`, `awe` or `so_you` ("this is so you"). Then make the `reveal` line the one they would send it for: quotable and screenshot-able. Every part must carry a high-arousal feeling: an injustice ("they charge ₹5,000 a month for this"), a jaw-drop number, or comedy; calm explanation alone is never shared. When the story has something usable (a free alternative, a ₹ saving, a 30-second trick), put it at the reveal and also write it in `takeaway`. Indian specifics (₹ prices, familiar app types, college and office situations, jugaad) make a reel worth passing on. The audience is mostly 18-24 (students, young developers and professionals): retell a company's or a CFO's problem as the viewer's own problem. Each part stands alone and can be sent to someone who never saw the others: never mention "Part N" (or "next part") in the narration.

**Structure (every part is built the same way):**
- **Hook line.** The first line of each part is a hook; a growth step rewrites it later, so just write a strong one (one claim, a pain or a number).
- **Proof within ~5 seconds.** Right after the hook, show that the promise is true: the first `proof` line must start within the first 12 words of the part.
- **A chain of turns, one every 5-8 seconds (12-20 words).** Every `turn` line opens with **{{turn_words}}** and raises a new problem or a consequence of the last beat. Never chain beats with {{banned_openers}} (those are banned as line openers). Each turn must change something: a new obstacle, a cost, a surprise.
- **Reveal last.** The biggest number or twist is the LAST line of the part (beat `reveal`). {{ending}}
- **No CTA.** A call to action is added later; leave room for it.
- **Context only inside a conflict.** Give who/where as one clause inside a turn sentence ({{context_example}}). No self-introductions, no flashbacks, no {{recap_words}} recaps: the pictures tell the viewer who the characters are, and each part must stand alone for someone who never saw the others.
- **Lists are tracked payoff lists, or they become chains.** A list is only allowed as 2-5 escalating wins or numbers the viewer wants (the last biggest), each line tagged `item`; the part's `hud` then names an on-screen counter: `label` a short uppercase name like "LOOT" or "BACHAT" (at most 14 characters) and `total` the number of items. A list of reasons must instead become a cause-and-effect chain of turns.
- **Beat tags.** Each line's `beat` is one of: `turn` (opens with a turn word), `proof` (shows the promise is true), `item` (one entry of the tracked list), `reveal` (the final line), or `""` for any other line. Set `hud` to `{"label": "", "total": 0}` when the part has no list.
- Each part: **{{words_min}}-{{words_max}} words** of narration (about {{part_seconds}} s at the voice's pace of ~2.5 words a second including pauses, once the call to action is added). Count them.

**Lines and scenes (this is the storyboard):**
- Split each part into **{{scenes_min}}–{{scenes_max}} scenes**: a scene is one place and one continuous moment (it will be animated with camera moves inside it, not cut to pieces). Change scene only when the place or time changes.
- Each scene has 2–6 **lines**. A line is one breath of narration, 4–16 words.
- For each line give: who is speaking (`narrator`, or a character id when the narrator is quoting that character's words; the same cloned voice reads everything), {{line_fields}}, the **delivery** (e.g. "whisper", "slow, tense", "sudden, loud", "normal storytelling"), and the **beat** tag, and the **picture**: what the viewer sees during this line, concretely (who is where, doing what, which prop, what moves), written so an animator can stage it.
- Plan the **transition into each scene**: `cut`, `match_cut` (an object or shape carries over), `whip_pan`, `zoom_through` (push into an object and out into the next scene), `cross_dissolve` (time passing), `flash` (a scare), or `dip_to_black` (a big jump in time or place).
- List the **sound** for each scene: one ambience bed (e.g. "night forest crickets, light wind") and up to 3 sound effects tied to lines ("dry leaves crunch under feet" on line 2). Plain English descriptions; they will be searched in a sound library.

Per part, also fill these fields: `send_to` (3-18 words, one specific person, containing {{relative_words}}, e.g. {{send_to_example}}), `send_reason` (one of funny / useful / outrage / awe / so_you), and `takeaway` (the usable thing in at most 25 words: the free alternative, the saving, the trick; required when `send_reason` is `useful`, otherwise a short line or an empty string).

{{playbook}}

Return only the JSON object.
