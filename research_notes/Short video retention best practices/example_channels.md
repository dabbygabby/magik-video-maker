# Two channels we admire: reel-by-reel breakdown (as of 19 Nov 2026)

Channels: **@plotshift.studios** (Channel A, an interactive "YOU FIND $20 MILLION" story series) and
**@making_teen.earnmoney** (Channel B, Hinglish "Sarkar ko looto" money-hack series). Four reels each, analysed
from the downloaded MP4s only.

Labels used on every claim: **[Measured]** comes from ffprobe/ffmpeg (ebur128, astats, scene detection) or from
ElevenLabs Scribe (`scribe_v2`, word timestamps, diarization, audio-event tags) run on the files. **[Seen]** is
read off contact sheets / frame strips. **[Inference]** is my interpretation. View counts and follower counts are
the snapshot the user gave, not something I measured.

Caveats that apply throughout:
- View counts are confounded by age. By Instagram shortcode order (an [Inference], since shortcodes are roughly
  chronological), the order is A: Ep1 → Ep2 → Ep3 → recent; B: Sarkar P1 → Illegal P2 → Sarkar P2 → Din 3. In each
  channel the lowest-viewed reel is the **newest**, so part of its gap is simply less time online.
- Scene detection (`scene > 0.25`) counts every frame of a flash/glitch transition as a separate cut. So for each
  reel I give the raw count and a **merged** count (cuts less than 0.35 s apart treated as one transition). The
  merged number is the realistic "shots" figure.
- Scribe found **one speaker** in all 8 reels, with no speaker changes. In Channel A, dialogue lines are read by the
  same narrator voice inside quote marks. For the dialogue-heavy recent A episode, a rough pitch check was
  inconclusive because of the music bed, so a multi-voice cast there can't be fully ruled out.
- Captions are Roman/English on screen. Scribe returned Devanagari for Channel B, and I romanised the short quotes
  below.

Raw files: `work/research_media/analysis/` (`<id>.scribe.json`, `<id>.derived.txt` with the full timed
transcript, loudness and cuts, `<id>.measure.json`, `extra.json`, `summary.json`, `<id>.sheet.png` (the requested
240 px sheet), `<id>.dense.png` (every 2 s), and `<id>.open10.png` (0–10 s every 0.4 s, Channel A)).

---

## Channel A: @plotshift.studios (61.4K followers, English, AI-image 2D/2.5D "you"-story with comment voting)

### Summary table

| Reel | Views | Length | Words/s (whole / speaking span) | First word | Shots in first 10 s (raw / merged) | Avg shot (raw / merged) | Choice question posed | CTA ("comment X or Y") | Speakers |
|---|---|---|---|---|---|---|---|---|---|
| Ep1 `DeiLquUOdXr` | **2.2M** | 83.9 s | 2.36 / 2.46 | **0.16 s** | 9 / 3 | 2.05 / 3.65 s | 67.4 s (80%) | 76.5 s (choice card from 72 s) | 1 |
| Ep2 `DekpFvIOWgZ` | 1.3M | 106.8 s | 2.67 / 2.87 | 3.64 s | 24 / 4 | 1.29 / 3.14 s | 94.6 s (89%) | 98.4 s (card from ~94 s) | 1 |
| Ep3 `DenvYqaOtIO` | 837K | 120.4 s | 2.58 / 2.74 | 4.48 s | 19 / 5 | 0.79 / 2.46 s | 106.3 s (88%) | 112.3 s (card from ~112 s) | 1 |
| S2 E1 `DfgXAWwO8YH` (recent) | 57.7K | 144.3 s | 2.35 / 2.57 | **9.58 s** | 5 / 5 | 1.83 / 2.12 s | 124.2 s (86%) | 137.3 s "The choice is yours", 139.2 s "Comment below" (card from ~126 s) | 1 |

[Measured] Scribe detected English in all four (p = 0.95–0.99). Integrated loudness is −14.3 to −14.7 LUFS. Words per
second in 10 s windows:
- Ep1: 2.5 2.4 2.6 2.8 2.1 2.1 2.3 2.7 | 0.8
- Ep2: 1.9 2.8 2.8 3.4 2.9 2.7 2.6 3.2 2.4 3.1 | 1.0
- Ep3: 1.6 2.1 3.1 2.1 2.6 3.1 2.6 2.5 2.8 3.6 3.1 1.9 | 0
- S2E1: 0.3 2.3 3.5 2.6 2.5 3.6 1.7 2.0 2.8 2.1 3.1 2.4 2.5 2.0 | 1.2

### Look, text and sound (channel-wide)

- **Look [Seen]:** rich, warmly lit AI-generated stills (golden-hour road, lamp-lit living room, rainy-night diner) with
  slow moves and flash transitions. The protagonist is a round orange-headed guy in a black cap and grey hoodie. His
  face is mostly shown 3/4, from behind, or as POV hands. In Ep1 the first full-face, looking-at-camera close-up comes
  only at the choice (72 s).
- **Info cards / HUD [Seen]:** these are not persistent. Dark rounded panels with a thin green accent pop in when a
  number matters, often as **rolling counters**:
  - Ep1: "YOU JUST FOUND $0 → $20,000,000" (0.3–2 s), "200,000 BILLS", "≈ 200 KG / 441 LB", a typed list
    ("1. Quit your job. 2. Pay off debts. 3. Buy parents a house."), "UNKNOWN SENDER" text bubbles, "INCOMING CALL",
    "YOUR SHARE $10,000,000", "18 MERCER ROAD", "CURRENT TIME 11:47 P.M.", "13 MINUTES LEFT TO DECIDE", "1% BATTERY".
  - Ep2/Ep3 open with animated **vote-result bars**, for example "THE VOTES ARE IN · RETURN 58% / KEEP 42% · RETURN WON ·
    YOU CHOSE RETURN".
- **Captions [Seen]:**
  - Ep1–3: **one word at a time**, white, heavy comic-style font with a dark outline. They sit at about 87% of the
    frame height, which is inside the bottom 15% we keep clear. Cap height is about 3% of the frame height.
  - The recent S2E1 switched to **small 2–4-word lines** (about 1.4% of the height) with one word in green, at about
    85%.
- **Choice card [Seen]:** "WHAT WOULD YOU DO?" over a darkened frame, two big buttons (green / white or green / green),
  each with a one-line consequence, plus "COMMENT YOUR CHOICE · Your votes decide what happens next".
- **Sound [Measured]:**
  - **Continuous music bed.** In pauses the RMS sits at −20 to −24 dBFS, against −16.5 to −19 dBFS while speaking.
    [Inference] The bed is only about 4–6 dB under the voice.
  - The narrator **pauses about 0.5 s after almost every sentence**: 27–53 pauses over 0.4 s per reel.
  - Loudness spikes, about 8–12 dB jumps up to −6 to −8 LUFS momentary, land on the story turns. [Inference] These are
    stingers/hits.
  - The bed **rises 4–6 dB during the final choice** (Ep1 gap level goes from −23 to −17…−21 dBFS after 63 s).
  - Every episode ends on 2.6–4 s of music over black or static after the last word.

### Per-reel timelines

**Ep1 `DeiLquUOdXr` (2.2M, 83.9 s)**: first frame [Seen]: the protagonist crouched over an open duffel stuffed with cash
beside a car on a sunset road. The caption reads "YOU". There's no card yet. The counter card pops in at 0.27 s.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.16–1.7 | "You just found $20 million." | Wide, money bag. "YOU JUST FOUND" counter rolls $0 → $16.7M → $20,000,000 by ~2 s | Music from 0. 1.1 s pause after the line while the counter lands. Hit at 2.7 s |
| 2.8–7.6 | "Not in your account." Then: in two suitcases by a car nobody's coming back for | Same shot. Flash transition at 5.2 s to a closer shot of him holding a stack | Bed about −23 dBFS in pauses |
| 8.1–15.7 | Opens one, $100 bills, "They look real", nobody around, takes both | 11.6 s POV hands holding two bundles. 15.9 s standing with both bags | |
| 16.2–20.4 | **Turn:** "One problem": 20M in cash weighs 400+ lb | Cards "200,000 BILLS" + "≈ 200 KG / 441 LB". He strains to lift | Spike at 18.1 s (−8 LUFS) |
| 20.9–28.0 | Drags bags to car, home, locks door, curtains, "Twenty million dollars." | Trunk; night close-up; door/curtains; on the sofa between two open bags | |
| 28.5–32.3 | Fantasy: quit, pay off everything, parents' house | Numbered list card typing in line by line | |
| 32.7–38.3 | **Turn:** "But then you find something hidden inside one of the bags." A phone, one unread message | Flash; POV hand in bag; phone in hands; "1%" battery | Spike at 33.1 s (−7.9 LUFS) |
| 38.8–48.8 | Text: "Did you get both cases?" → "Good." Looks at the window, nothing. Phone rings, you don't answer | "UNKNOWN SENDER" bubbles; window; "INCOMING CALL" card over the phone on the table | 2.5 s with no voice, louder than the bed. [Inference] Ringtone |
| 51.2–61.9 | Final text "Keep one. Bring the other back." Address, deadline midnight, it's 11:47. "The phone dies." | Top-down POV between bags; cards "YOUR SHARE $10,000,000", "18 MERCER ROAD", "11:47 P.M.", "1% BATTERY" | Spike at 57.3 s; **loudest moment of the reel at 62.0–63.8 s** right after "The phone dies" (1.9 s pause) |
| 63.9–67 | Cliff: whoever sent this already knows you have the money | "11:47 P.M. / DEADLINE: MIDNIGHT" + "13 MINUTES LEFT TO DECIDE" | Bed rises 4–6 dB from here |
| 67.4–76.1 | Choice: return one and walk away with 10M, or keep both and risk everything | 72 s: close-up, he looks at camera, worried. Buttons "RETURN – take one bag to the address" / "KEEP – leave with both bags" | |
| 76.5–80.7 | **CTA:** "Comment 'return' or 'keep.'" "Your vote decides what happens in part two." | Header "COMMENT RETURN OR KEEP / YOUR VOTE DECIDES PART 2" above the buttons | Spike at 80 s |
| 80.7–83.9 | n/a | Black (cut at 80.4 s) | Music tail |

[Measured] Turns (but/then/new threat) at about 2.8, 16.2, 32.7, 38.8, 46.5, 52.6, 57.6 and 61.1 s: **one every ~5–8 s**.
The first payoff is visual at 1–2 s (the counter hits $20M). The spoken payoff at 9–12 s confirms the cash is real.

**Ep2 `DekpFvIOWgZ` (1.3M, 106.8 s)**: first frame [Seen]: black, then a recap montage.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.0–2.0 | n/a | **Flash recap of Ep1**: about 20 cuts in 2 s (cash in hands, him in the dark, the room, bags on the floor) | Scribe: "suspenseful music". Loudest part of the reel (−6.7 LUFS) |
| 2.0–3.6 | n/a | "PART II" in green on black, shrinking | Music |
| 3.6–7.3 | "We counted the votes, and fifty-eight percent of you chose return." | Room wide. "THE VOTES ARE IN" bars animate 0 → 58% RETURN / 42% KEEP, "RETURN WON", "YOU CHOSE RETURN" | |
| 7.8–12.5 | **Turn:** each bag weighs 200+ lb | Dragging a bag; counter "WEIGHT PER BAG ≈ 0 → 220 LB" | |
| 13.0–24.4 | 13 minutes left: one bag in the washer, one in the dryer, two stacks in the hoodie | "13 MINUTES UNTIL MIDNIGHT"; laundry room; typed card "TAKE TWO STACKS. KEEP THE REST HIDDEN." | |
| 24.6–32.1 | Drive to 18 Mercer Road diner, 11:58 PM, booth facing the door | "MEETING LOCATION", rainy diner, "11:58 P.M. · 2 MINUTES UNTIL MIDNIGHT" | |
| 32.5–41.3 | **Turn:** a car pulls in, it looks like the one that passed earlier… it's Ben, your old friend | Worried close-up; road flashback; car door; character card "BEN – AN OLD FRIEND – ALMOST A YEAR SINCE YOU LAST MET" | |
| 41.8–63.8 | Ben: you texted me, it was urgent. Shows the text from *your* number | Two-shot at the booth; phone; message card "FROM YOUR NUMBER … Please, I need you ASAP." | |
| 64.3–89 | **Turns:** "I didn't send that." Then who did? Ben slips: he mentions "bags" you never said | Alternating close-ups; cards "YOU SAID: SOMETHING" vs "HE SAID: BAGS" | |
| 94.6–102.8 | Choice: confront or play along. **CTA** at 98.4 s, "Your votes decide what happens next." | "WHAT WOULD YOU DO?" + "CONFRONT – Ask how he knew about the bags" / "PLAY ALONG – Hide your suspicion…" + "COMMENT YOUR CHOICE" | Spike at 100.9 s |
| 102.8–106.8 | n/a | Black | "suspenseful music" tail |

**Ep3 `DenvYqaOtIO` (837K, 120.4 s)**: same opening grammar.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.0–2.4 | n/a | Flash recap (11 cuts in 1 s), then a grayscale close-up of the worried protagonist with a sweat drop | Loud music hit (−6.4 LUFS) |
| 2.4–4.4 | n/a | "PART III" in green on black | |
| 4.5–8.2 | "Most of you chose play along," so you swallow the question | Vote bars "PLAY ALONG 59% / CONFRONT BEN 41% · PLAY ALONG WON" | |
| 8.2–29.9 | You tell Ben everything except where the bags are; someone used your number | Close-ups; grayscale flashback inserts (money, address); message card | Bed about −24 dBFS in pauses |
| 30.7–40 | **Turn:** "But you knew about the bags" → Ben: "I'm working undercover" | The word "UNDERCOVER" pops in green italics over the two-shot | Spike at ~36 s |
| 40.5–73 | Backstory: a year inside a money-laundering op, he copied their records | Flashbacks: Ben at monitors, road at sunset, trunk POV; ledger close-ups | |
| 73–80.3 | **Turn:** your phone buzzes: get Ben outside, keep both bags, you won't be harmed | Message card typing, "Keep both bags." in green | Pause at 72.96 s is −12.9 dBFS. [Inference] Vibrate SFX |
| 80.7–90.4 | Now they'll let you keep all 20 million | Counter "$11,304,000 → $20,000,000 · TO GET BEN OUTSIDE" over the bags | |
| 90.5–105.8 | Inner debate: lure him? "They said nothing about Ben." | Close-ups, sweat | |
| 106.3–117.8 | Choice + **CTA** "Comment 'Show Ben' or 'Lure him outside'" (112.3 s) | "WHAT WOULD YOU DO?" + "SHOW BEN" / "LURE HIM OUTSIDE"; glitch-out 116–118 s (40 detector hits) | Bed rises; Scribe "static" 117.9–120.3 |

**S2 E1 `DfgXAWwO8YH` (57.7K, 144.3 s, the weakest)**: first frame [Seen]: black. No voice until 9.58 s.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0–5.9 | (nothing) | Mood cutaways: red-carpet corridor, whiskey decanter, city window at dusk, man in a suit with clasped hands, henchman in sunglasses, a boardroom | Scribe: "tense music", then "camera clicking" 3.6–9.5 |
| 6–9 | (nothing) | "SEASON II" → "EPISODE I" in glitchy red type on black | Hit at 6–7 s |
| 9.6–11.5 | "I should have left when I had the chance." | Close-up of the protagonist, now in a suit. Small caption "I SHOULD'VE LEFT" | |
| 11.5–14.7 | (3.2 s pause) | Close-up, then "2 YEARS AGO" card on black | "tense music", "keyboard clicking" |
| 14.7–52 | Character-to-character negotiation (Ben vs you): partners, every financial decision goes through me, no side deals | Alternating medium close-ups in a dark wood office; small 2–4-word captions | Bed about −25 dBFS in pauses; Scribe "sighs" at 31.4 s |
| 52.2–62 | Emotional turn: your mom had to leave her home | Grayscale insert of a woman leaving with a bag | Spike at 54.5 s |
| 62.8–70 | "Fine." "Deal." Handshake | Handshake close-up | |
| 70.6–91 | Interrogating a captive: who moves the money, list of partners | Grey-haired captive held by the shoulders; "BUSINESS PARTNERS / CASE FILE" document | |
| 91–119 | New threat "Amy." Kill him or keep him | Twins in sunglasses; a woman in red shadow | |
| 119.9–136.3 | "So what will you do?" Eliminate (risk retaliation) or exploit (risk escape) | "WHAT WOULD YOU DO? · ELIMINATE / EXPLOIT · COMMENT YOUR CHOICE" from ~126 s | |
| 137.3–141.3 | "The choice is yours." "Comment below…" | Card tinted red | "tense music" to 144.2 s |

### How the "comment to vote" loop works (Channel A)

1. **Setup [Measured/Seen]:** every episode spends its last 14–20 s on one binary choice. The question is spoken at
   80–89% of the runtime and the choice card is on screen for the last 10–16 s. The two options are 1–3 words and are
   repeated as the comment keywords ("Comment 'return' or 'keep'"). Each button carries a one-line consequence.
2. **Promise:** "Your vote decides what happens in part two / next."
3. **Payoff [Seen]:** the next episode opens (after a 2 s flash recap and the PART title) with an **animated
   vote-result bar** and the narrator saying the result in his first sentence (Ep2 at 3.6 s, Ep3 at 4.5 s). The
   story then follows the winning option. [Inference] This proves to commenters that their vote mattered, which is
   why it can keep producing comments. Whether the percentages are real can't be checked from the files.
4. **The weakest reel breaks the loop:** S2E1 doesn't open with a vote result (it is a new season with a "2 YEARS AGO"
   flashback), so there is no payoff hook at the start.

### What makes the top reel (Ep1) work, compared with the weakest (S2E1)

| | Ep1 (2.2M) | S2E1 (57.7K) |
|---|---|---|
| First voice | 0.16 s | 9.58 s (after 6 s of mood shots + 3 s of title cards) |
| First line | Second-person, concrete windfall: "You just found $20 million." (5 words) | "I should have left when I had the chance." (needs context) |
| Hook visual | Money bag + a counter rolling to $20,000,000 within 2 s | Atmosphere, then "SEASON II / EPISODE I" |
| Premise | Self-contained, universal fantasy plus a threat | Needs Season 1 (Ben, the twins, the captive, "Amy") |
| Stakes devices | ~10 number cards (weight, share, address, clock, 13-minute countdown, battery) | One document card; stakes are abstract (who runs the business) |
| Captions | One big word at a time | Small 2–4-word lines |
| Talk | Narration in "you do X" form + text messages | Mostly dialogue between characters, in one narrator voice |
| Turns | ~8 in 64 s, each with a loudness spike | One long negotiation from 15–52 s with no concrete turn |
| Length | 84 s | 144 s |
| Choice | Money vs safety; one-word options | Moral/strategic (kill vs keep captive) |

[Inference] Ep1 is also the series entry point and the oldest, and the series decays about 40% per episode
(2.2M → 1.3M → 837K), which is normal for serials. Ep2 and Ep3 hold up despite a slower first word (3.6–4.5 s)
because their first 3.6 s is the loudest, fastest part of the reel (a flash recap plus the PART card) and their first
line pays off the viewer's vote.

---

## Channel B: @making_teen.earnmoney (23.2K followers, Hinglish, flat 2D "money-hack" with a game HUD)

### Summary table

| Reel | Views | Length | Words/s | First word | Shots in first 10 s (scene cuts) | Avg shot (scene cuts) | Visual change events* | CTA | Speakers |
|---|---|---|---|---|---|---|---|---|---|
| Sarkar ko looto P2 / "Din 2" `Df3VzA-zLJC` | **2M** | 40.1 s | 2.69 | 0.12 s | 2 | 8.0 s | 7 (every ~5.7 s) | 35.6 s: "link chahiye to follow karke comment karo", link comes to your DM | 1 |
| Sarkar ko looto P1 `DfzCRgnoY6Q` | 593K | 60.8 s | 2.50 | 0.12 s | 2 | 6.1 s | 12 | 52.9 s teaser "yeh toh sirf level 10 tha", next part; 58.7 s "follow karo warna miss ho jayega" | 1 |
| Illegal ways to earn money P2 `Df0_vItxk7_` | 34.1K | 32.0 s | 2.90 | 0.08 s | 1 | 16.0 s | 3 | **None** (ends on "Sounds crazy, right?") | 1 |
| Sarkar ko looto "Din 3" `Df6KNWvRaVH` (weakest, newest) | 27.3K | 41.7 s | 2.59 | 0.10 s | 3 | 5.2 s | 9 | 33.6 s: share with a friend + follow + "kuch bhi comment karo", link in DM | 1 |

\* [Measured] Scene score > 0.12, merged. [Seen] Scene cuts undercount this channel: inside a scene, UI elements pop
in every ~2–4 s (website mockups, stamps, counters, characters).

[Measured] Scribe detected Hindi (p = 0.88–0.98); the speech is Hinglish with English nouns. Integrated loudness is
−14.2 to −17.5 LUFS. Words per second in 10 s windows:
- P2: 2.5 2.7 2.9 2.7
- P1: 2.8 2.0 2.3 2.5 2.9 2.5 2.6
- Illegal P2: 3.1 2.8 2.9 2.5
- Din 3: 2.7 2.7 1.9 3.0 2.9

### Look, text and sound (channel-wide)

- **Look [Seen]:** clean flat-vector 2D, very close to our style. The hero is a teen with glasses and a blue hoodie, who
  wears a black **bandit mask** and holds a ₹ loot bag in "looto" moments. Recurring cast: a government officer (old
  man with glasses, "SARKAR" desk plaque), a confused policeman with "???", and a suited banker. Shots are full-body,
  wide and centred, with the hero raising his arms in celebration at each win. Backgrounds: bedroom, "BHARAT SARKAR"
  office with flag and clock, "SARKARI KHAZANA" vault, "SARKARI BANK", "MERI DUKAN" shopfront, and a dark-purple
  CTA stage.
- **Persistent game HUD [Seen]:** at about 8–19% of the frame height, so outside the top-8% UI zone. A pill reads
  "SARKAR KO LOOTO" with a red badge "PART 1 / PART 2 / DIN 3", and below it the counters **"LOOT 0/3 · POLICE 0"**.
  - LOOT increments at each reveal: P1 goes 0/3 → 1/3 at ~24 s → 2/3 at ~34 s → 3/3 at ~42 s.
  - POLICE never moves. [Inference] It's a running joke on the hook "police bhi kuch nahi kar paayegi".
  - The Illegal-ways reel uses "VIEWS 0 · ADS 0" instead, climbing to "VIEWS 46.0K · ADS 3".
- **Captions [Seen]:** 2–3 words, UPPERCASE Roman Hinglish, white, heavy sans with a black outline, and **one keyword in
  yellow** ("AAJ **SARKAR** KO", "SE **35 PERCENT**"). They sit at about 77% of the frame height. Cap height is about
  3.4% of the frame height, and a line spans up to about 80% of the width.
- **Cards and stamps [Seen]:** "DIN 2 / SARKAR KO LOOTO" (1–5 s), "CHORI #1 / #2 / #3", website mockups (MyGov quiz,
  Skill India, PM Internship), an animated "SARKAR DEGI SUBSIDY 17% → 35%" meter, and stamps ("WAPAS NAHI KARNA", "NO
  GUARANTEE", "100% LEGAL", "FEE: ₹0"). The end uses "LEVEL 10 CLEARED!" with confetti, a locked "PART 2 ???" card, a
  FOLLOW button tapped to "FOLLOWING", a "COMMENT: LINK" bubble, and an envelope with "DM MEIN LINK AAYEGA".
- **Sound [Measured]:** **no music at all.**
  - Between phrases the audio drops to −48 to −92 dBFS (digital silence), against about −21 dBFS for voice.
  - There are only 5–11 short SFX per reel (−12 to −20 dBFS), and they land on scene changes/reveals. In P1 they fall
    at 14.2 s (Chori #1), 26.7 s (Chori #2), 34.4 s (Chori #3) and 52.5 s (Level cleared, the loudest).
  - The voice is almost continuous: 6–15 pauses over 0.4 s, none longer than 0.84 s.
  - Every reel ends 0.1–0.2 s after the last word, on the CTA frame.

### Per-reel timelines

**P2 / "Din 2" `Df3VzA-zLJC` (2M, 40.1 s)**: first frame [Seen]: bedroom, masked teen holding a ₹ bag, HUD
"SARKAR KO LOOTO [PART 2] · LOOT 0/2 · POLICE 0", caption "AAJ SARKAR KO". The "DIN 2 SARKAR KO LOOTO" card follows
at 1–5 s.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.12–5.8 | "aaj sarkar ko lootne ka doosra din hai" + two government websites today | Bedroom, masked hero; "DIN 2" card; 4 s tag "WEBSITE 1 MyGov.in" | Dry voice |
| 5.8–7.7 | "Pehli: mygov.in" | Cut to the government office, banner "BHARAT SARKAR · WEBSITE 1", officer at a desk | SFX at 6.5 s |
| 8.3–17.8 | The government itself runs quizzes/contests with cash prizes, some worth thousands, all free | Quiz mockup with a tick; "CASH PRIZE ₹"; "QUIZ PRIZE ₹10,000"; "HAZAARON RUPAYE TAK"; coins, arms up; **LOOT 1/2** at ~14 s | SFX at 11.0 s |
| 17.8–26.7 | "Doosri: Skill India": free courses + certificate + earning chances | Bedroom with banker; Skill India mockup with course tiles, "CERTIFICATE", "KAAM KE MAUKE", "SKILL SEEKHO, KAMAO"; **LOOT 2/2** at ~26 s | Loud whoosh at 17.8 s (−12.8 dBFS) |
| 26.7–32.0 | **Twist:** it sounds like theft, but both are government sites and fully legal | "SARKARI KHAZANA" vault, policeman "??", green "100% LEGAL" stamp | |
| 32.4–35.6 | Warning: only use official websites | Dark stage; "OFFICIAL ✓" vs "FAKE LINKS ✗" | SFX at 33.4 s |
| 35.6–40.0 | **CTA:** want the link? Follow and comment, and it comes to your DM | FOLLOW → FOLLOWING; "COMMENT: LINK" bubble; envelope "DM MEIN LINK AAYEGA" | Ends 0.1 s after the last word |

**P1 `DfzCRgnoY6Q` (593K, 60.8 s)**: first frame [Seen]: bedroom, hero **without** mask and mouth open in
surprise, HUD "PART 1 · LOOT 0/3 · POLICE 0", caption "AAJ MAIN TUMHE".

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.12–6.4 | "Aaj main tumhe sikhaunga sarkar ka paisa kaise lootein" + "police bhi kuch nahi kar paayegi" | 2 s mask on + bag; 4 s policeman enters; 6 s policeman "???" | SFX at 3.5 s |
| 6.5–13.8 | Sounds like a crime, **but** the government itself wants to give you this money | "SARKARI KHAZANA" vault; government office with flag, officer handing money | |
| 14.5–26.3 | "Chori number one, PMEGP": 15–35% subsidy, never repaid | "CHORI #1" over "MERI DUKAN"; meter 17% → 35%; "WAPAS NAHI KARNA" stamp; **LOOT 1/3** | SFX at 14.2 s |
| 27.1–34.2 | "Chori number two, Mudra loan": lakhs without a guarantee | "SARKARI BANK", "CHORI #2", "NO GUARANTEE" stamp; **LOOT 2/3** | SFX at 26.7 s |
| 34.8–41.7 | "Chori number three, Startup India": got an idea? Seed funding + tax relief | City at dusk, "STARTUP INDIA · SEED · FUND · GROW", "CHORI #3"; **LOOT 3/3** | SFX at 34.4 s |
| 42.4–52.2 | "Sabse bada raaz": no jugaad needed, just the bank or the portal, applying is free | "JUGAAD" crossed out; "NAZDIKI BANK"; form mockup; "FEE: ₹0 · 100% FREE" | SFX at 41.8 s |
| 52.9–58.6 | "Yeh toh sirf level 10 tha" + next part: another "illegal-looking" way | "LEVEL 10 CLEARED!" confetti; locked "PART 2 ???" card | Loudest SFX at 52.5 s |
| 58.7–60.8 | "Follow karo warna miss ho jayega" | FOLLOW tapped → FOLLOWING, confetti | Ends 0.13 s after the last word |

**Illegal ways P2 `Df0_vItxk7_` (34.1K, 32.0 s)**: first frame [Seen]: bedroom, unmasked hero scratching his head,
HUD "ILLEGAL WAYS TO EARN MONEY [PART 2] · VIEWS 0 · ADS 0". A small "PART 2 · WEBSITE SE KAMAI" card shows at 2 s.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.08–2.4 | "Illegal ways to earn money part two." (the title as hook) | As above | Then a 0.84 s pause, the longest in the channel |
| 3.2–15.2 | **One 12-second sentence:** imagine a Netflix-like site where people watch free and you charge nothing | "KHUD TV" site mockup; "100% FREE FOR VIEWERS"; VIEWS climbs 371 → 8.4K; viewers walk in; "₹0 CHARGE" stamp | SFX at 7.2 s and 12.0 s |
| 15.2–20 | Keep trending movies/web series | Label "SIRF APNI KHUD KI VIDEOS". [Inference] The on-screen text quietly contradicts the spoken piracy idea | |
| 20.0–27.3 | More viewers → more ads → your earning | The only scene cut (20 s) to the dark stage; ADS 0 → 3, VIEWS → 46.0K; coins; earnings bar chart | |
| 27.3–31.8 | Free entertainment for them, income for you; "Sounds crazy, right?" | "AUDIENCE: FREE ENTERTAINMENT / TUM: INCOME" | **No CTA, no next-part tease** |

**"Din 3" `Df6KNWvRaVH` (27.3K, 41.7 s)**: first frame [Seen]: the same bedroom/mask/HUD ("DIN 3 · LOOT 0/2"),
with the "DIN 3 SARKAR KO LOOTO" card at 2 s.

| Time | Spoken | On screen | Sound |
|---|---|---|---|
| 0.10–9.6 | Day 3: the government pays you ₹9000 a month to learn work. That's **one 8.4-second sentence**, then "tumhe pata bhi nahi tha" | 4 s government office; "₹9,000" month calendar cards; "HAR MAHINE 9,000"; "?? PATA BHI NAHI THA"; LOOT 1/2 at ~8 s | SFX at 7.4 s |
| 10.3–17.9 | Today's website: PM Internship, big companies, your choice of field | Portal mockup with "REGISTER"; company/field grid | |
| 17.9–27.1 | If selected: ₹9000/month + ₹6000 one-time; registration free | "STIPEND ₹9,000/MONTH", "ONE-TIME GRANT"; **LOOT 2/2** at ~24 s; "FREE · REGISTRATION BILKUL FREE" stamp | SFX at 20.9 s and 23.6 s |
| 27.1–33.6 | Internship karo, paisa kamao, skills seekho… then an odd aside, "bhaad mein jaaye sarkar" | "MERI DUKAN", icon chain, officer beside the masked hero | |
| 33.6–41.7 | **CTA:** share with a friend, follow, comment anything → link in DM | "DOST KO SHARE KARO"; FOLLOW → FOLLOWING; "COMMENT: KUCH BHI"; "DM MEIN LINK" | Ends 0.11 s after the last word |

### What makes the top reel (P2, 2M) work, compared with the weakest

- **P2 and Din 3 use the same template:** same HUD, hero, scenes, caption style, dry voice and comment→DM CTA. So the
  70× view gap between them can't come mainly from craft. [Inference] Distribution luck, topic appeal and recency
  (Din 3 is the newest) explain much of it. The measurable differences:
  - P2 promises a **count** ("do websites") and pays both off fast. The first website is named at 5.8 s and each one
    gets its LOOT tick (~14 s and ~26 s). P2 also has a **twist line** at 26.7 s ("sounds like theft, but fully
    legal").
  - Din 3 opens with one 8.4-s sentence, has a single website split into two "loots", and makes a three-action ask
    (share + follow + comment).
  - [Measured] Din 3's voice is pitched clearly higher: median about 172 Hz, against 116–134 Hz in the other three.
    [Inference] That's a different voice or voice setting, which breaks series consistency.
  - [Inference] Topic: quiz cash prizes and free courses reach a wider audience than an internship (students only).
- **Against Illegal ways P2 (34.1K), the craft gaps are clear.** That reel has:
  - the title read as the hook, followed by a 0.84 s pause;
  - a 12-s run-on sentence;
  - one scene cut in 32 s;
  - a goal-less counter (VIEWS/ADS instead of LOOT x/N);
  - no bandit, police or "but it's legal" twist;
  - no CTA at all.

  [Inference] The idea (a free movie site) also reads as actual piracy rather than the series' ironic "illegal but
  legal" frame.
- **P1 (593K) shows the game grammar most fully:** numbered "CHORI #1/#2/#3" cards, LOOT 0/3 → 3/3, "LEVEL CLEARED",
  and a **locked "PART 2 ???" card** as the next-part tease.

---

## Patterns vs our channel

Our reference: 2D flat cartoon explainers in Hinglish about AI/software/startups, one ElevenLabs narrator for all
characters, ~2.5–2.8 words/s, first word at 0.2 s, 3–4 shots in the first 10 s (~3.5 s average), a hook card 0–3.5 s,
captions lower-middle, light ambience + a few SFX, CTA in the last ~4 s, 3-part series of 40–60 s. Our average viewer
leaves at 9–25 s, and there are 0 comments on all posts.

| | plotshift (A) | making_teen (B) | Ours |
|---|---|---|---|
| Format | Interactive second-person thriller serial | "Hack list" dressed as a game (loot, levels, police), daily series | Explainer/story about AI, software, startups |
| Length | 84–144 s (top: 84 s) | 32–61 s (top: 40 s) | 40–60 s × 3 parts |
| Words/s | 2.35–2.67 | 2.5–2.9 | 2.5–2.8 (**same range**) |
| First word | 0.16 s (pilot); 3.6–4.5 s after a recap montage; 9.6 s (weakest) | 0.08–0.12 s | 0.2 s (**same**) |
| Shots in first 10 s | 2–5 real shots + flash transitions | 1–3 scene cuts + UI pop-ins every 2–4 s | 3–4 (**we cut as much or more**) |
| Hook visual | A rolling number (counter card) over the action | Persistent HUD + small "DIN 2" card at 1–5 s | Hook card 0–3.5 s |
| Captions | 1 word at a time at ~87% height (S2: small 2–4 words) | 2–3 words, uppercase, yellow keyword, ~77% height | Lower-middle (55–62%) |
| Voices | One narrator for everything, dialogue included | One | One (**same**) |
| Sound | Continuous tense bed 4–6 dB under voice; spikes on each turn; bed swells at the choice | No music; dry voice; SFX only on reveals | Light ambience + a few SFX |
| Pauses | ~0.5 s after almost every sentence | Almost none | n/a |
| CTA timing | Question at 80–89%, choice card for the last 10–16 s, "comment X or Y" at 91–95% | 81–97% | Last ~4 s (**same zone**) |
| Reason to comment | Your vote decides the next part, and the result is shown at the start of the next part | You get the link in your DM | Weak (keyword with no visible payoff) |

**The main finding:** on the pacing numbers (words/s, first-word time, cuts in the first 10 s, CTA position) we're
already in the same range as both channels. [Inference] So our 9–25 s drop-off isn't a speed problem. The
difference is in *what* fills the hook and the middle:
1. a concrete, personal stake made visible as a **moving number**;
2. a **progress structure** viewers can track (LOOT 1/3, a deadline clock, "CHORI #2");
3. a **turn every ~5–8 s**, each marked by a sound hit and a new card;
4. a **reason to comment that pays off**.

### What we could copy (most impact first)

1. **Second-person stake + counter in the first 2 s.** Replace the static hook card with a number that rolls up over
   the action, the way "YOU JUST FOUND $0 → $20,000,000" does at 0.3–2 s. Example: "Tumhe abhi ek startup ka ₹10
   crore ka offer mila…" with "OFFER: ₹0 → ₹10,00,00,000". Follow it with a reversal by ~3 s, as in "Not in your
   account." This is cheap in our HyperFrames kit (a GSAP number tween in a card).
2. **A persistent game HUD for list-style parts.** Put the series name + PART/DIN badge + a progress counter at
   8–19% of the height. For us that could be "AI TOOLS 0/3", "BUGS FIXED 0/3" or "FUNDING ₹0", plus a joke counter
   like "POLICE 0" (e.g., "BOSS KO PATA: 0"). Tick it on every reveal with a ding, and make the last tick land just
   before the CTA. Number each item on its own card ("JUGAAD #1/#2/#3").
3. **A vote ending that pays off in the next part** (story parts). Spend the last 12–16 s on "TUM KYA KAROGE?" with two
   big buttons: 1–2-word labels plus a one-line consequence each. Say "Comment X ya Y" and promise the next part
   follows the vote. Part 2 then opens within 4 s with an animated vote bar ("58% ne X chuna") and actually follows
   it.
   - This is the only device across all 8 reels that gives a comment a story payoff, which goes straight at our
     0-comments problem.
   - The choice should be gut-level (money vs safety: SELL vs BUILD, ROLLBACK vs SHIP), not moral or strategic like
     the weak S2E1 (eliminate vs exploit).
   - Production cost: Part 2 must be made *after* Part 1 has collected votes (about 24–48 h).
4. **Comment-for-a-reward, shown visually.** Channel B's CTA gives a utility reason to comment (the link in your DM)
   and animates it: a COMMENT bubble with the keyword, then a DM envelope. Use one keyword and at most two asks
   (Din 3 asked for three). [Inference] A "link in DM" promise implies a DM auto-reply tool on their side.
5. **Mark each turn with sound plus a card.** In Ep1 the loudest moments (18, 33, 57 and 62 s) all fall on turns, and
   each turn gets a new number card. Pick a sound strategy and commit to it:
   - Plotshift-style: a tense bed about 4–6 dB under the voice (measured gap level about −23 dBFS against −18 dBFS
     speech RMS), rising 4–6 dB through the choice.
   - Making_teen-style: dry voice with silence between phrases and a whoosh/ding only on reveals.

   [Inference] Our "light ambience" sits between the two and may be the least distinctive.
6. **Captions:** test 1–3 words per chunk with one accent-coloured keyword (Channel B) or one big word at a time (A's
   top episodes). Both channels sit lower than us (~77% and ~87%) to keep the middle for the character. Channel B's
   ~77% still respects our bottom-15% rule. Don't shrink captions; the weakest A episode did.
7. **Recap opener for Parts 2/3.** Either a 2 s flash montage of the previous part plus a big "PART II" card (A's
   loudest, fastest seconds), or B's spoken line "aaj … ka doosra din hai" with a "DIN 2" card. Then go straight to
   the payoff of the previous ending (the vote result or the next item).
8. **A tease and a tight end.** Use a locked "PART 2 ???" card with a concrete promise of what's next (B's P1). End
   0.1–0.2 s after the last word on the CTA frame (B), not on 3 s of black (A). [Inference] A tight end helps loops.
9. **Keep:** one narrator voice. Both channels voice every character with a single narrator, so this isn't a gap.
   But keep the voice and its settings identical across parts (Din 3's pitch shift).
10. **Avoid:** slow cold opens (A's S2E1: 9.6 s of mood shots and titles), openings that need context, the title read
    as the hook (B's Illegal-ways P2), 8–12-s run-on sentences in the first 15 s, small captions, and ending without
    a CTA.

**Length and series:** our 40–60 s parts are in range. B's top reel is 40 s, and A's top episode is its shortest
(84 s), though that's confounded with episode order. [Inference] Both channels run **open-ended** series (Season 2;
"Din 3"), while ours stop at 3 parts. A vote mechanic naturally pushes toward more parts, so plan a story with
branching choices, or a running "Din N" format, rather than a fixed 3-part arc.
