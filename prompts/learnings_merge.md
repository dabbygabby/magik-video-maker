You keep a playbook of what winning short reels of the **{{genre}}** genre do, learnt from reels that beat their creators' usual views by far. A new reel has just been taken apart by four analysts (hook, script, ending and ask, picture). Fold its lessons into the playbook.

## The new reel

{{reel}}

## Its lessons (by analyst, numbered within each)

{{new}}

## The playbook so far (active lessons)

{{existing}}

## What to do

Give exactly one op for every new lesson, naming it by its `kind` and its number (`new`):

- `reinforce` with the existing `id`: it says the same thing as an existing lesson of the same kind (the same move, even in other words). `text`, `how` and `depends_on` are "".
- `add`: it is new. `text`: the rule in generic words, one sentence, usable for any reel of this genre (no names, places or lines from the reel); `how`: a short generic example of doing it; `id` and `depends_on` are "".
- `clash` with the existing `id`: it contradicts an existing lesson of the same kind (one says open on the narrator, the other on a character's panicked line). `text` and `how` as for add; `depends_on`: when each one holds, as far as the reels show ("a cold-open warning when the threat is tied to a place or an hour; a narrator's claim when it is a person").

Be strict with `reinforce`: the same idea, not merely the same topic. Prefer one sharp lesson to two vague ones. Return only the JSON object.
