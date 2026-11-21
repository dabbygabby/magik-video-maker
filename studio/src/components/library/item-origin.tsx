import Link from "next/link";
import { useLibraryItems } from "@/features/library/hooks";
import { itemHref } from "@/features/library/navigation";
import type { LibraryItem } from "@/lib/api/types";

function DerivedFrom({ item }: { item: LibraryItem }) {
  const { data } = useLibraryItems(item.kind, true);
  const id = item.derived_from as string;
  const name = data?.find((i) => i.id === id)?.name ?? id;
  return (
    <>
      Redrawn from{" "}
      <Link href={itemHref(item.kind, id)} shallow className="underline underline-offset-2 hover:text-foreground">
        {name}
      </Link>
    </>
  );
}

/** Where an item came from: a story, a redraw, or the studio. */
export function ItemOrigin({ item }: { item: LibraryItem }) {
  return (
    <p className="text-xs text-muted-foreground">
      {item.derived_from ? <DerivedFrom item={item} /> : item.source === "studio" ? "Made in the studio" : `First made for ${item.origin}`}
    </p>
  );
}
