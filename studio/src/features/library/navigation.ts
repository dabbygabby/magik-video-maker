import { useRouter } from "next/router";
import type { LibraryKind } from "@/lib/api/types";

export const itemHref = (kind: LibraryKind, id: string) => `/library/${kind}?item=${encodeURIComponent(id)}`;

/** Open / close the detail sheet of a kind's page (selected item lives in `?item=`). */
export function useItemRouter(kind: LibraryKind) {
  const router = useRouter();
  const selectedId = typeof router.query.item === "string" ? router.query.item : null;
  return {
    selectedId,
    open: (id: string) => router.push(itemHref(kind, id), undefined, { shallow: router.query.kind === kind }),
    close: () => router.push(`/library/${kind}`, undefined, { shallow: true }),
  };
}
