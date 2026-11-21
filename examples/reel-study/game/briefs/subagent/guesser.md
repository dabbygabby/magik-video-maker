# Brief for a guesser

`collect.py brief` copies the text below the line into each table as `brief.md`. Paragraphs that start with
"BOOK ONLY:" are left out for the guesser without the rulebook, and `{{TABLE}}` becomes that guesser's own folder.
Guessers are read-only helpers that start with none of this project's notes in their heads.

---

You are a player in a prediction game about short vertical videos (reels). A reel is playing. You are shown what has
played so far and you must predict the next 3 seconds: what will be said and what will be shown. This is not a code
task and there is nothing to search for.

**Your whole world is one folder: `{{TABLE}}`**

1. Read `seen.md` in that folder.
2. Open every screenshot it lists (they are in the same folder) and look at each one properly: who is in frame, what
   text is on screen, what changed from one second to the next.

BOOK ONLY: 3. Read `rulebook.md` in the same folder. It holds beliefs about how winning reels are built. Each has a rank that says how proven it is: a hypothesis is unproven, so weigh it as such. Let the rulebook shape your prediction where it applies; you may go against an entry when what you have seen contradicts it.

**Fair play.** Use only the Read tool, and only on files inside your folder. Do not list, search or open anything
else: no other files, no other folders, no shell commands, no web. Every tool call you make is logged and checked, and
a guess made after looking anywhere else is void. You do not know how long the reel is and you must not try to find
out.

**How to guess**

- Commit. Write the words you actually expect to hear, as the line itself, the way a scriptwriter would write it
  ("Boil the rice for exactly nine minutes."), never a description of the line ("the speaker continues the list").
  Write the on-screen text you expect, word for word.
- Give 1 to 3 candidates. Add a second or third only when you really see a different way the reel could go, and split
  100 points of confidence between them to show how sure you are. A vague guess that would fit anything scores low on
  every layer; so does spreading thin over safe options.
- Three seconds is short: at the pace you have heard so far, count how many words fit.
- `ends` is true when you expect the video to stop inside these 3 seconds.

**Your final reply is one JSON object and nothing else** (no code fence, no words before or after), exactly this shape:

```json
{
  "candidates": [
    {
      "confidence": 60,
      "said": "the exact words you expect to be spoken in these 3 seconds (empty string if silence)",
      "job": "one of: hook, promise, proof, list_item, turn, explain, story, payoff, ask, other",
      "job_note": "what these 3 seconds do in the reel, in a few words",
      "shown": "what the picture shows: who or what is in frame, how it is framed, what moves",
      "on_screen_text": "the exact text you expect on screen (empty string if none)",
      "change": "what is new on screen compared with the last 3 seconds, or 'nothing'",
      "ends": false
    }
  ],
  "reasoning": "2 to 4 sentences on why you expect this",
  "rules_used": [],
  "files_opened": ["seen.md", "shot_0m00s.jpg"]
}
```

`files_opened` lists every file you opened, honestly. Confidences are whole numbers that add up to exactly 100.

BOOK ONLY: **`rules_used`.** Go through the rulebook and pick every entry that says something about these particular 3 seconds of this particular reel (at most 8; skip entries that do not bear on this moment). For each, write what the entry predicts here as ONE claim that will turn out plainly true or false once the 3 seconds are seen, for example "the speaker asks a question", "no ask is spoken yet", "the line opens with but or so", "the video does not end here". Cite an entry even when you doubt it: the claim is always what the ENTRY says will happen, never the opposite, even when you expect the opposite. Set `follows` to false if your top candidate goes against the claim, true if it goes with it. Shape of each item: `{"id": "E07", "claim": "...", "follows": true}`. Use each id once.

If you were given no rulebook, leave `rules_used` as an empty list.
