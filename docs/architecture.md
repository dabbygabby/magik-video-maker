# Architecture

ReelGen is a Python CLI (`reelgen/`) that turns a story into vertical animated reels (see CLAUDE.md). The **studio**
is a local web UI on top of it, built one slice at a time (decision 0004).

```
studio/            Next.js 16 Pages Router app (web :4100)
  src/pages/       routes; library/[kind].tsx serves all six library kinds
  src/components/  ui/ = shadcn primitives (base-nova, Base UI); app-shell, app-sidebar, library/*
  src/features/    per-feature hooks (TanStack Query), kind metadata, pure filters
  src/lib/api/     types.ts (the API contract) + client.ts; lib/query = query client + keys
  src/stores/      zustand (one global audio player)
reelgen/studio/    FastAPI backend (API :4101)
  schemas.py       Pydantic mirror of studio/src/lib/api/types.ts
  library.py       harvest work/ -> library/, read items (pure functions)
  server.py        thin routes + /files/library static mount
library/           the shared asset library (gitignored): <kind>/<id>/item.json + files, index.json
work/, out/        per-reel jobs and renders (unchanged; the CLI and the studio share them)
```

Run both servers with `reelgen studio`; `reelgen library harvest` re-scans every story into the library.
Next rewrites `/api/*` and `/files/*` to the API, so the browser only talks to :4100.
No database (decision 0002), no Docker, no login (decision 0001).
