import { Skeleton } from "@/components/ui/skeleton";
import { ItemCard } from "@/components/library/item-card";
import { LibraryDialog } from "@/components/library/library-dialog";
import { useLibraryItems } from "@/features/library/hooks";
import { kindConfig } from "@/features/library/kinds";
import { useSwapCharacter } from "@/features/stories/hooks";
import { humanize } from "@/lib/format";
import type { BibleCharacter } from "@/lib/api/types";

interface Props {
  storyId: string;
  look: string;
  character: BibleCharacter | null;
  onClose: () => void;
}

/** Choose a library character (in the story's look) to play this role. */
export function SwapDialog({ storyId, look, character, onClose }: Props) {
  const cast = useLibraryItems("cast");
  const swap = useSwapCharacter(storyId);
  const config = kindConfig("cast");
  const options = (cast.data ?? []).filter((c) => c.look === look && !c.retired);

  return (
    <LibraryDialog
      open={character !== null}
      onOpenChange={(open) => !open && onClose()}
      title={character ? `Who should play ${character.name}?` : "Use a library character"}
      description={`Characters in the ${humanize(look)} look. The story keeps ${character?.name ?? "the role"}’s place in the plot.`}
      className="sm:max-w-3xl"
    >
      {cast.isPending ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="aspect-[2/3] w-full rounded-xl" />
          ))}
        </div>
      ) : cast.isError ? (
        <p className="text-sm text-destructive">{cast.error.message}</p>
      ) : options.length === 0 ? (
        <p className="text-sm text-muted-foreground">No characters in this look yet. Draw one from the Cast page.</p>
      ) : (
        // the wrapper scrolls, so the grid's rows keep each card's full height
        <div className="max-h-[60vh] overflow-y-auto p-1">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
            {options.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                config={config}
                onOpen={(it) => character && swap.mutate({ characterId: character.id, libraryId: it.id }, { onSuccess: onClose })}
              />
            ))}
          </div>
        </div>
      )}
    </LibraryDialog>
  );
}
