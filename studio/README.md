# ReelGen studio

A web UI for the ReelGen pipeline. Slice 1 is the library browser: cast, sets, props, looks, voices and
sounds harvested from your stories, with search, filters and a detail sheet.

Next.js (Pages Router), Tailwind v4, shadcn/ui (Base UI), TanStack Query, zustand.

## Run

```bash
reelgen studio        # starts both servers: web on :4100, API on :4101
```

`pnpm dev --port 4100` on its own only starts the web app; it needs the API running on :4101
(override with `REELGEN_API`) or every page shows an error state.
