import { useState } from "react";
import { Check, Loader2, Maximize2, Play, RefreshCw, TriangleAlert } from "lucide-react";
import { ImageDialog } from "@/components/library/image-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
  /** Draw the angles a character doesn't have yet; unset while the step cannot be changed. */
  onDrawAngles?: (character: DesignCharacter) => void;
  /** Mark (or re-mark) a character's floppy parts; unset while the step cannot be changed. */
  onMarkDrag?: (character: DesignCharacter) => void;
}

const ANGLES = [
  { view: "three_quarter", label: "Three-quarter" },
  { view: "side", label: "Side" },
  { view: "back", label: "Back" },
];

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

/** A character's turnaround: front, three-quarter, side and back, each opened big or redrawn on its own. */
function Turnaround({ c, onRedraw, onDrawAngles }: { c: DesignCharacter; onRedraw?: Props["onRedraw"]; onDrawAngles?: Props["onDrawAngles"] }) {
  const [open, setOpen] = useState(false);
  const tiles: { key: string; label: string; drawing: Drawing | null }[] = [
    { key: "front", label: "Front", drawing: c.front },
    ...ANGLES.map((a) => ({ key: a.view, label: a.label, drawing: c.extras.find((e) => e.ref.kind === "view" && e.ref.view === a.view) ?? null })),
  ];
  const drawn = tiles.filter((t) => t.drawing?.src);
  const srcs = drawn.map((t) => t.drawing!.src!);
  const missing = tiles.slice(1).some((t) => !t.drawing?.src);
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground">Turnaround</p>
      <div className="grid grid-cols-4 gap-1">
        {tiles.map((t) => {
          const d = t.drawing;
          return (
            <div key={t.key} className="min-w-0 space-y-1">
              <div className="relative aspect-[2/3] w-full overflow-hidden rounded-md border bg-muted">
                {d?.src ? (
                  <button type="button" onClick={() => setOpen(true)} className="block size-full cursor-pointer">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={d.src} alt={`${c.name}: ${t.label}`} className="size-full object-contain" />
                  </button>
                ) : (
                  <span className="flex size-full items-center justify-center p-1 text-center text-[11px] text-muted-foreground">Not drawn</span>
                )}
                {d?.src && t.key !== "front" && onRedraw && (
                  <Button variant="secondary" size="icon" className="absolute top-1 right-1 size-6" aria-label={`Redraw ${t.label}`} onClick={() => onRedraw({ ...d, label: `${c.name} · ${d.label}` })}>
                    <RefreshCw className="size-3" />
                  </Button>
                )}
              </div>
              <p className="text-[11px] text-muted-foreground">{t.label}</p>
              {d?.src && d.joints && (
                <p className="line-clamp-2 text-[10px] text-muted-foreground/80" title={d.joints}>{d.joints}</p>
              )}
            </div>
          );
        })}
      </div>
      {missing && c.front.src && onDrawAngles && (
        <Button variant="outline" size="sm" onClick={() => onDrawAngles(c)}>
          Draw the other angles
        </Button>
      )}
      <ImageDialog srcs={srcs} captions={drawn.map((t) => t.label)} title={`${c.name}: turnaround`} open={open} onOpenChange={setOpen} />
    </div>
  );
}

/** The parts of a character that swing on their own (hair, a dupatta, a strap), and the button that marks them. */
function FloppyParts({ c, onMarkDrag }: { c: DesignCharacter; onMarkDrag?: Props["onMarkDrag"] }) {
  const parts = c.drag_parts ?? [];
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        {parts.length ? `Floppy parts: ${parts.map((p) => p.replace(/[-_]/g, " ")).join(", ")}` : "No floppy parts marked"}
      </p>
      {c.drag_note && (
        <p className="line-clamp-2 text-[11px] text-muted-foreground/80" title={c.drag_note}>
          {c.drag_note}
        </p>
      )}
      {c.front.src && onMarkDrag && (
        <Button variant="outline" size="sm" onClick={() => onMarkDrag(c)}>
          {c.drag_checked ? "Mark them again" : "Mark floppy parts"}
        </Button>
      )}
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
export function CastView({ storyId, live, onRedraw, onPick, onDrawAngles, onMarkDrag }: Props) {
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

  const alike = design.data.alike ?? [];
  return (
    <div className="space-y-4">
      {alike.length > 0 && (
        <Alert>
          <TriangleAlert />
          <AlertTitle>Some characters look too much alike</AlertTitle>
          <AlertDescription>
            {alike.map((t) => (
              <p key={t}>{t}</p>
            ))}
          </AlertDescription>
        </Alert>
      )}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {design.data.characters.map((c) => (
          <div key={c.id} className="space-y-3">
            <DrawingCard drawing={c.front} title={c.name} subtitle={c.role} palette={c.palette} onRedraw={onRedraw && ((d) => onRedraw({ ...d, label: c.name }))} />
            <Turnaround c={c} onRedraw={onRedraw} onDrawAngles={onDrawAngles} />
            <FloppyParts c={c} onMarkDrag={onMarkDrag} />
            <Lineup c={c} onPick={onPick} />
            <CharacterTest storyId={storyId} c={c} />
          </div>
        ))}
      </div>
    </div>
  );
}
