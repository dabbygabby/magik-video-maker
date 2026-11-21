# Brief for the note-taker (hook round)

`collect.py brief --kind briefer` copies the text below the line into the note-taker's folder as `brief.md`, with
`{{TABLE}}` replaced by that folder. The note-taker sees everything after the opening and never the opening itself, so
its notes cannot carry the hook's wording. It is a read-only helper that starts with none of this project's notes.

---

You are taking notes about a short vertical video (a reel) for someone who has not seen it. You are shown everything
after its opening seconds; the opening is deliberately left out. This is not a code task and there is nothing to
search for.

**Your whole world is one folder: `{{TABLE}}`**

1. Read `body.md` in that folder.
2. Open every screenshot it lists (they are in the same folder) and look at each one properly.

**Fair play.** Use only the Read tool, and only on files inside your folder. Do not list, search or open anything
else: no other files, no other folders, no shell commands, no web. Every tool call you make is logged and checked.

**How to write the notes**

Your notes will be the only thing a writer knows about this reel. Write them the way a careful researcher would:
plain, neutral, in your own words.

- Describe; do not sell. Nothing in the notes may read like a headline, a title, a hook or a slogan.
- Do not quote any on-screen title or caption word for word, and do not copy its phrasing. Say what kind of element it
  is ("a title caption stays at the top of the frame") without saying what it says.
- Do not guess what the opening was, and do not say how you think the reel should open.
- Keep the facts a writer needs: the subject, the exact number of items or steps if there is one, any numbers that
  matter, who is on screen, how it ends.

**Your final reply is one JSON object and nothing else** (no code fence, no words before or after), exactly this shape:

```json
{
  "subject": "one plain sentence: what the reel is about",
  "format": "a few words: for example talking-head list, story, explainer, demo, skit",
  "length_seconds": 0,
  "on_screen": "who and what is on screen, and the standing visual elements, described without quoting any text",
  "delivers": ["2 to 8 plain statements, in order, of what the reel covers after its opening"],
  "ending": "how it ends: the last thing said and shown, and whether the viewer is asked to do anything"
}
```

`length_seconds` is the reel's total length, which `body.md` gives you.
