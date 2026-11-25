import { useState } from "react";
import { Check, Loader2, Maximize2, Play, RefreshCw } from "lucide-react";
import { ImageDialog } from "@/components/library/image-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCharacterTest, useStoryDesign } from "@/features/stories/hooks";
import type { DesignCharacter, Drawing } from "@/lib/api/types";
import { useCharacterTestTask } from "@/features/tasks/hooks";
import { cn } from "@/lib/utils";
import { DrawingCard } from "./drawing-card";
import { LoadError } from "./load-error";

interface Props {
  storyId: string;
  live: boolean;
  onRedraw?: (drawing: Drawing) => void;
  /** Switch a character to another candidate version; unset while the step cannot be changed. */
  onPick?: (character: DesignCharacter, candidateId: string) => void;
}

/** A character's animation test: every move the reels can make with it, labelled, as a video. */
function CharacterTest({ storyId, c }: { storyId: string; c: DesignCharacter }) {
  const test = useCharacterTest(storyId);
  const task = useCharacterTestTask(c.name);
  const running = test.isPending || !!task;
  return (
    <div className="space-y-2">
      {c.test_video && (
        <video key={c.test_video} src={c.test_video} controls loop muted playsInline preload="metadata" className="aspect-[9/16] w-full rounded-md border bg-black object-contain" />
      )}
      {running ? (
        <Button variant="outline" size="sm" disabled>
          <Loader2 className="animate-spin" /> Making the animation test…
        </Button>
      ) : (
        <Button variant="outline" size="sm" disabled={!c.front.src} onClick={() => test.mutate(c.id)}>
          {c.test_video ? <RefreshCw /> : <Play />} {c.test_video ? "Make it again" : "Watch it move"}
        </Button>
      )}
      <p className="text-xs text-muted-foreground">Every move the reels can make with this character, labelled.</p>
    </div>
  );
}

/** Under a character built from traced drawings: every candidate version, the picked one marked. */
function Lineup({ c, onPick }: { c: DesignCharacter; onPick?: Props["onPick"] }) {
  const [big, setBig] = useState(false);
  const lineup = c.lineup;
  if (!lineup) return null;
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground">Choose a version</p>
      <div className="grid grid-cols-3 gap-2">
        {lineup.candidates.map((k) => {
          const picked = k.id === lineup.picked;
          return (
            <div key={k.id} className="min-w-0 space-y-1">
              <button
                type="button"
                disabled={picked || !k.src || !onPick}
                onClick={() => onPick?.(c, k.id)}
                aria-pressed={picked}
                className={cn("relative block aspect-[2/3] w-full overflow-hidden rounded-md border bg-muted", picked ? "ring-2 ring-primary" : "enabled:cursor-pointer enabled:hover:ring-2 enabled:hover:ring-ring/50", !picked && "disabled:opacity-60")}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {k.src && <img src={k.src} alt={k.built_from ? `Version built from ${k.built_from}` : `Version ${k.id}`} className="size-full object-contain" />}
                {picked && (
                  <span className="absolute top-1 right-1 rounded-full bg-primary p-0.5 text-primary-foreground">
                    <Check className="size-3" />
                  </span>
                )}
              </button>
              {k.built_from ? (
                <p className="text-xs text-muted-foreground">Built from {k.built_from}</p>
              ) : (
                k.fit && k.note && (
                  <p className="line-clamp-2 text-xs text-muted-foreground" title={k.note}>
                    {k.note}
                  </p>
                )
              )}
              {!k.fit && k.note && (
                <p className="line-clamp-2 text-xs text-destructive" title={k.note}>
                  {k.note}
                </p>
              )}
            </div>
          );
        })}
      </div>
      {lineup.picture && (
        <>
          <Button variant="link" size="sm" className="h-auto p-0" onClick={() => setBig(true)}>
            <Maximize2 /> See all versions gesturing
          </Button>
          <ImageDialog srcs={[lineup.picture]} title={`${c.name}: all versions gesturing`} open={big} onOpenChange={setBig} />
        </>
      )}
    </div>
  );
}

/** The cast step's content: one front drawing per character. */
export function CastView({ storyId, live, onRedraw, onPick }: Props) {
  const design = useStoryDesign(storyId, true, live);

  if (design.isPending) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="aspect-[2/3] w-full rounded-xl" />
        ))}
      </div>
    );
  }
  if (design.isError) {
    return <LoadError what="the cast" error={design.error} onRetry={() => design.refetch()} retrying={design.isFetching} />;
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {design.data.characters.map((c) => (
        <div key={c.id} className="space-y-3">
          <DrawingCard drawing={c.front} title={c.name} subtitle={c.role} palette={c.palette} onRedraw={onRedraw && ((d) => onRedraw({ ...d, label: c.name }))} />
          <Lineup c={c} onPick={onPick} />
          <CharacterTest storyId={storyId} c={c} />
        </div>
      ))}
    </div>
  );
}
