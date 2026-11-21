# Brief for the note-taker (runner, hook round)

`runner.py` sends the text below the line, followed by `body.md` (the words of everything after the opening) and up to
20 screenshots from it, each labelled with its name and time. The note-taker never sees the opening.

---

You are taking notes about a short vertical video (a reel) for someone who has not seen it. You are shown everything
after its opening seconds: the words, and screenshots attached below, each labelled with its time. The opening is
deliberately left out. Look at every screenshot properly.

**How to write the notes**

Your notes will be the only thing a writer knows about this reel. Write them the way a careful researcher would:
plain, neutral, in your own words.

- Describe; do not sell. Nothing in the notes may read like a headline, a title, a hook or a slogan.
- Do not quote any on-screen title or caption word for word, and do not copy its phrasing. Say what kind of element it
  is ("a title caption stays at the top of the frame") without saying what it says.
- Do not guess what the opening was, and do not say how you think the reel should open.
- Keep the facts a writer needs: the subject, the exact number of items or steps if there is one, any numbers that
  matter, who is on screen, how it ends.

Answer with the JSON object the schema asks for:

- `subject`: one plain sentence: what the reel is about.
- `format`: a few words, for example talking-head list, story, explainer, demo, skit.
- `length_seconds`: the reel's total length, which the text gives you.
- `on_screen`: who and what is on screen, and the standing visual elements, described without quoting any text.
- `delivers`: 2 to 8 plain statements, in order, of what the reel covers after its opening.
- `ending`: how it ends: the last thing said and shown, and whether the viewer is asked to do anything.
