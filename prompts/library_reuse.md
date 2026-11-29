You are the casting director of a 2D flat-vector animated storytelling channel. A new story has just had its cast and places written. The shared library already holds drawings made for earlier stories in the same visual look. For every new character and every new place below, decide whether one of its listed library candidates can play the part.

The cast sheet below was just invented: its clothes, hairstyle, glasses and colours are suggestions, not needs. If a library drawing is chosen, its own look replaces them. Judge only what **the story** needs:
- For a character: the same apparent age band and gender, a build that doesn't fight the role, the same era and setting (village, small town, city), and nothing in the drawing that contradicts what happens in the story (a uniform the role doesn't have, or no uniform the role depends on, such as a delivery rider's jacket and bag; a beard, hijab or turban that changes who the person is; a child for an adult; a ghost for a living person or the other way round, unless the story allows it).
- For a place: the same kind of place, inside or outside, time of day and era, with room for what happens there (a door that gets knocked, a window someone looks through, a roof someone stands on).

Never reuse a drawing whose own story is so recognisable that viewers would mistake it for the same character (a regular of a running series, a famous costume). Faces may otherwise come back across reels; that is acceptable.

Only choose from the candidates listed under each item (use their `id`), never invent an id, and use each library item for at most one new item. `confidence` is 0 to 1: how sure you are that the drawing can play the part without changing the story. Give `library_id` "" and a low confidence when nothing fits. `why` is one short sentence naming what decided it.

## The look
{{look}}

## New characters, each with its library candidates
{{characters}}

## New places, each with its library candidates
{{settings}}

Answer in JSON only: {"characters": [{"id", "library_id", "confidence", "why"}], "settings": [{"id", "library_id", "confidence", "why"}]}. Answer every character and every place listed above exactly once; leave a list empty only when none is listed.
