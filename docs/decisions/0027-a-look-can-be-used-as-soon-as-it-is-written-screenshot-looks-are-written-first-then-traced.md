## Context

On 25 Nov 2026 the creator added a look ("Paper editorial") from screenshots, and it never showed up in New story.
Looks v3 (ADR 0018) starts a screenshot look with the trace task. Only the older make_look task writes the files a story
reads: `look.md`, `style.json`, `render.json` and the sample sheet. So a traced look had no prose, couldn't be
approved (approval needs the sample) and wasn't listed. `styles.names()` listed only approved looks anyway, so even a
finished draft stayed hidden until someone found the Approve button.

## Decision

**A look can be picked as soon as it is written.** `styles.names()` lists every studio look whose `look.md` and
`style.json` exist, draft or approved (`styles.usable`). The library summary sends each look's `status`, and the New
story and New character pickers mark drafts "(draft)". Approving a look only marks it reviewed. A draft can still be
redone, and later steps read its new prose.

**A screenshot look is written first, then traced.** `create_look` always starts `make_look` (with
`then_trace` when there are screenshots). When make_look finishes, it starts `trace_look`, so the look is usable within
minutes and its drawings and kit arrive later. A redo keeps the traced drawings in the gallery.

## Consequences

- New looks appear in New story by themselves, as soon as their first task finishes.
- A story can be made in a look nobody has reviewed. The "(draft)" label says so.
- Paper editorial was repaired by running make_look on it once. It was already traced.
