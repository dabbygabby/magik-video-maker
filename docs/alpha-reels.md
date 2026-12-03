# Alpha Physics reels: the shape (D2 of the sales plan)

Every Alpha Physics reel is a short problem-first story with the same cast, made in the marker kit
(`docs/marker-kit.md`). Decided with the creator on 2-3 Dec 2026 (the "Alpha Physics sales plan" doc).

## Cast and voices
- **Didi** (17, class 12, preparing for JEE) is the channel's voice. She tells the story herself ("Bittu ko laga...") and
  explains the physics. Kit: `mkFig(p,{kind:'didi'})`.
- **Bittu** (10) gets stuck. He has 2-4 short lines of his own, in a kid's voice. Kit: `mkFig(p,{kind:'bittu'})`.
- No narrator, no teacher, no real people. Mummy and Papa are drawn only when a story needs them.
- Both voices are picked once and written in `voices` of every script (still to pick: D4).

## The beats (40-75 s, as long as the story needs)
| Beat | When | What |
|---|---|---|
| `problem` | 0-3 s | Bittu stuck on something everyday (a hose, a ball, a kite). The picture moves from frame 0; a hook card of 3-7 words, no numbers. |
| `try` | to ~15 s | Bittu acts on the wrong belief and it gets worse. A red ✗ on each try; old tries stay faint so they can be compared. |
| `send` | ~15-20 s | One line: "Ye us dost ko bhejo jo sochta hai <wrong belief>." `sendCard(line)` pops over it. |
| `fix` | middle | Didi sees the physics: picture first, then words; English physics terms (velocity, range, component, torque). |
| `formula` | ≤ 10 s in all | One formula, written in red, after the picture made it obvious. |
| `payoff` | near the end | Bittu tries again and wins (his short happy line). |
| `sheet` | last line | Didi says "<Topic> ki free sheet, link bio mein." `sheetCard('<Topic>', line)` holds to the end. |

Rules carried over from the reads of earlier reels: something new on screen every 1-2 s in the first 10 s; never an empty
frame; draw 0.25-0.4 s before the word; spoken whole sentences in easy Hinglish; JEE syllabus only.

## The asks
- Mid-reel: the spoken send line naming the wrong belief (`send`). No comment keyword, no auto-DM.
- End: the spoken sheet line with `sheetCard`. The same words are the `caption` and the `pinned_comment`.
- The card names the topic and draws a marker paper plane; Didi points up while she says it. The sheet line gets no
  caption pill, since the card shows its words.
- The bio link goes straight to the site (alphaphysics.online/this-week), where the sheet is open without sign-in and the
  ₹99 pack sits under it. Telegram is not a step on the way: it is the "Join Telegram" button under the sheet, the list
  we use to reach people again (next sheet, new packs, exam reminders). Decided 3 Dec 2026.

## Starting a reel
```
python3 scripts/marker_reel.py alpha work/<name> "Projectile"   # script.json from assets/marker-kit/alpha-script.json
```
Fill every `<...>`, then voice it, make `lines.json` / `words.json`, and write `scenes.js` with `sheetCard` last.
Test of the card: `work/alpha-endcard-test/`.

## Worked example (projectile, ~50 s)
- problem (Didi): "Bittu ko gamlon tak paani pahunchaana tha, par pipe ka paani beech mein hi gir raha tha."
- try (Bittu): "Aur upar karta hoon, aur door jaayega!"
- try (Didi): "Usne pipe seedha upar kar diya. Paani upar gaya, aur uske hi pairon pe gira."
- send (Didi): "Ye us dost ko bhejo jo sochta hai jitna upar phenko, utna door jaayega."
- fix (Didi): "Paani ki speed do hisson mein batti hai: ek upar, ek aage. ..."
- formula (Didi): "Range barabar u square sin 2 theta by g, aur sin 2 theta sabse bada hai 45 degree pe."
- payoff (Bittu): "Didi, paani gamle tak pahunch gaya!"
- sheet (Didi): "Projectile ki free sheet, link bio mein."
