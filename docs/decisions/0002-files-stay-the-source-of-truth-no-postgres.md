**Decision:** `work/<job>/` stays the record for each reel and `library/<kind>/<id>/item.json` for library items; approvals and notes (later slices) go in a `review.json` beside the job files.
**Why:** single user, local; the CLI and the studio must see the same state, and a database would duplicate it.
**Rejected:** Postgres from the skill's default stack. Revisit only if the studio ever becomes multi-user.
