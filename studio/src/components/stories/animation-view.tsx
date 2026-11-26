import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useStoryAnimation } from "@/features/stories/hooks";
import { useRenderVideo, useVariants } from "@/features/variants/hooks";
import type { PartRef, ShotRef } from "@/lib/api/types";
import { AnimationPlayer } from "./animation-player";
import { CheckSection } from "./check-list";
import { LoadError } from "./load-error";
import { CopyBox, HookVariants, RenderControl, angleLabel } from "./variants-panel";

interface Props {
  storyId: string;
  live: boolean;
  onRedoShot?: (item: { ref: ShotRef; label: string }) => void;
  onReanimatePart?: (item: { ref: PartRef; label: string }) => void;
}

const count = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;

/** The animation step's content: each part's composition, playable with its sound. */
export function AnimationView({ storyId, live, onRedoShot, onReanimatePart }: Props) {
  const anim = useStoryAnimation(storyId, true, live);
  const variants = useVariants(storyId);
  const render = useRenderVideo(storyId);
  const [viewing, setViewing] = useState<Record<number, number | null>>({});

  if (anim.isPending) return <Skeleton className="aspect-[9/16] max-h-[70vh] rounded-xl" />;
  if (anim.isError) return <LoadError what="the animation" error={anim.error} onRetry={() => anim.refetch()} retrying={anim.isFetching} />;

  const { parts } = anim.data;
  const forPart = (n: number) => variants.data?.parts.find((x) => x.part === n);
  return (
    <Tabs defaultValue={String(parts[0]?.part ?? 1)}>
      <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
        {parts.map((p) => (
          <TabsTrigger key={p.part} value={String(p.part)}>Part {p.part}</TabsTrigger>
        ))}
      </TabsList>
      {parts.map((p) => {
        const vd = forPart(p.part);
        const shown = vd?.variants.find((v) => v.index === viewing[p.part] && v.status === "made");
        return (
        <TabsContent key={p.part} value={String(p.part)} className="space-y-4 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm">{p.title || `Part ${p.part}`}</span>
            {p.src && (
              <>
                <Badge variant="outline">Checked by HyperFrames</Badge>
                {p.errors > 0 && <Badge variant="destructive">{count(p.errors, "error")}</Badge>}
                {p.warnings > 0 && <Badge variant="secondary">{count(p.warnings, "warning")}</Badge>}
                {p.rounds > 0 && <Badge variant="outline">{count(p.rounds, "fix round")}</Badge>}
              </>
            )}
            {onReanimatePart && (
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => onReanimatePart({ ref: { kind: "part", part: p.part }, label: `part ${p.part}` })}>
                Reanimate this part
              </Button>
            )}
          </div>
          {p.src && (
            <RenderControl
              render={forPart(p.part)?.main.render ?? null}
              pending={render.isPending && render.variables?.part === p.part && render.variables.variant === null}
              onRender={() => render.mutate({ part: p.part, variant: null })}
            />
          )}
          {p.src && (vd?.caption || vd?.pinned_comment) && (
            <div className="grid gap-3 md:grid-cols-2">
              {vd.caption && <CopyBox label="Instagram caption" text={vd.caption} />}
              {vd.pinned_comment && <CopyBox label="Pinned comment" text={vd.pinned_comment} />}
            </div>
          )}
          {shown && (
            <p className="text-sm text-muted-foreground">
              Playing the {angleLabel(shown.angle)} version: {shown.hook_text}
            </p>
          )}
          <AnimationPlayer
            key={`${p.part}:${shown?.index ?? "main"}:${shown?.src ?? p.src}`}
            part={shown ? { ...p, src: shown.src, audio: shown.audio } : p}
            onRedoShot={onRedoShot && ((s) => onRedoShot({ ref: { kind: "shot", part: p.part, id: s.id }, label: `part ${p.part} · shot ${s.id}` }))}
          />
          {p.src && vd && <HookVariants storyId={storyId} data={vd} viewing={shown?.index ?? null} onView={(i) => setViewing((m) => ({ ...m, [p.part]: i }))} />}
          {p.src && <CheckSection title="Reel study picture numbers (advice)" checks={p.checks} />}
        </TabsContent>
        );
      })}
    </Tabs>
  );
}
