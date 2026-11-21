import { useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useStoryBible } from "@/features/stories/hooks";
import type { BibleCharacter } from "@/lib/api/types";
import { LoadError } from "./load-error";
import { CharacterCard } from "./character-card";
import { SwapDialog } from "./swap-dialog";

const GRID = "grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3";

export function BibleView({ storyId, look }: { storyId: string; look: string }) {
  const bible = useStoryBible(storyId, true);
  const [swapping, setSwapping] = useState<BibleCharacter | null>(null);

  if (bible.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-32 w-full rounded-xl" />
        <div className={GRID}>
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="aspect-[2/3] w-full rounded-xl" />
          ))}
        </div>
      </div>
    );
  }
  if (bible.isError) {
    return <LoadError what="the story bible" error={bible.error} onRetry={() => bible.refetch()} retrying={bible.isFetching} />;
  }

  const b = bible.data;
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">{b.title}</CardTitle>
          <CardDescription>{b.logline}</CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-2 text-sm sm:grid-cols-[auto_1fr] sm:gap-x-4">
            <dt className="text-muted-foreground">Genre</dt>
            <dd>{b.genre}</dd>
            <dt className="text-muted-foreground">Mood</dt>
            <dd>{b.mood}</dd>
          </dl>
        </CardContent>
      </Card>

      <section className="space-y-3">
        <h3 className="text-sm font-medium">Cast</h3>
        <div className={GRID}>
          {b.characters.map((c) => (
            <CharacterCard key={c.id} character={c} onSwap={setSwapping} />
          ))}
        </div>
      </section>

      <section className="space-y-3">
        <h3 className="text-sm font-medium">Places</h3>
        <ul className="divide-y rounded-xl border">
          {b.settings.map((s) => (
            <li key={s.id} className="px-4 py-3">
              <p className="text-sm font-medium">{s.name}</p>
              <p className="text-sm text-muted-foreground">{s.description}</p>
            </li>
          ))}
        </ul>
      </section>

      <SwapDialog storyId={storyId} look={look} character={swapping} onClose={() => setSwapping(null)} />
    </div>
  );
}
