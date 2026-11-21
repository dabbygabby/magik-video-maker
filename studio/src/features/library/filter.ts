import type { LibraryItem } from "@/lib/api/types";

export type SortKey = "recent" | "used" | "name";

export interface ItemFilter {
  query: string;
  look: string; // "all" or a look id
  sort: SortKey;
}

export function filterItems(items: LibraryItem[], { query, look, sort }: ItemFilter): LibraryItem[] {
  const q = query.trim().toLowerCase();
  const out = items.filter((it) => {
    if (look !== "all" && it.look !== look) return false;
    if (!q) return true;
    return [it.name, it.summary, it.origin, ...it.tags].some((s) => s.toLowerCase().includes(q));
  });
  if (sort === "used") out.sort((a, b) => b.uses - a.uses);
  else if (sort === "name") out.sort((a, b) => a.name.localeCompare(b.name));
  return out;
}
