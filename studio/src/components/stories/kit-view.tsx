import { Skeleton } from "@/components/ui/skeleton";
import { useStoryDesign } from "@/features/stories/hooks";
import type { Drawing } from "@/lib/api/types";
import { DrawingCard } from "./drawing-card";
import { LoadError } from "./load-error";

const GRID_ANGLES = "grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4";
const GRID_SMALL = "grid grid-cols-2 gap-4 sm:grid-cols-4 xl:grid-cols-6";

interface Props {
  storyId: string;
  live: boolean;
  onRedraw?: (drawing: Drawing) => void;
}

/** A picture with the place or character it belongs to as its title. */
interface Entry {
  drawing: Drawing;
  owner?: string;
}

/** One grid per section (a place or character with a single picture would otherwise take a whole row). */
function Cards({ entries, className, onRedraw }: { entries: Entry[]; className: string; onRedraw?: Props["onRedraw"] }) {
  return (
    <div className={className}>
      {entries.map(({ drawing, owner }) => (
        <DrawingCard
          key={JSON.stringify(drawing.ref)}
          drawing={drawing}
          title={owner}
          subtitle={owner ? drawing.label : undefined}
          onRedraw={onRedraw && ((d) => onRedraw(owner ? { ...d, label: `${owner} · ${d.label}` } : d))}
        />
      ))}
    </div>
  );
}

/** The kit step's content: set angles, props, and the extra poses and views of each character. */
export function KitView({ storyId, live, onRedraw }: Props) {
  const design = useStoryDesign(storyId, true, live);

  if (design.isPending) {
    return (
      <div className={GRID_ANGLES}>
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="aspect-[9/16] w-full rounded-xl" />
        ))}
      </div>
    );
  }
  if (design.isError) {
    return <LoadError what="the kit" error={design.error} onRetry={() => design.refetch()} retrying={design.isFetching} />;
  }

  const { sets, props, characters, planned } = design.data;
  const withExtras = characters.filter((c) => c.extras.length > 0);
  const drawn = sets.some((s) => s.angles.some((a) => a.src)) || props.some((p) => p.src) || withExtras.length > 0;
  if (!planned && !drawn) return <p className="text-sm text-muted-foreground">The plan appears here once the step runs.</p>;

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h3 className="text-sm font-medium">Sets</h3>
        <Cards
          entries={sets.flatMap((s) => s.angles.map((drawing) => ({ drawing, owner: s.name })))}
          className={GRID_ANGLES}
          onRedraw={onRedraw}
        />
      </section>

      <section className="space-y-3">
        <h3 className="text-sm font-medium">Props</h3>
        {props.length > 0 ? (
          <Cards entries={props.map((drawing) => ({ drawing }))} className={GRID_SMALL} onRedraw={onRedraw} />
        ) : (
          <p className="text-sm text-muted-foreground">No props in the plan</p>
        )}
      </section>

      {withExtras.length > 0 && (
        <section className="space-y-3">
          <h3 className="text-sm font-medium">Poses and views</h3>
          <Cards
            entries={withExtras.flatMap((c) => c.extras.map((drawing) => ({ drawing, owner: c.name })))}
            className={GRID_SMALL}
            onRedraw={onRedraw}
          />
        </section>
      )}
    </div>
  );
}
