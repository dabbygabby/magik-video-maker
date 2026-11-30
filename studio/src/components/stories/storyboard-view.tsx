import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PlayButton } from "@/components/library/play-button";
import { useStoryStoryboard } from "@/features/stories/hooks";
import { cn } from "@/lib/utils";
import { formatDuration } from "@/lib/format";
import type { LineCheckSummary, PartRef, ShotRef, StoryboardShot } from "@/lib/api/types";
import { CheckSection } from "./check-list";
import { ClampedText } from "./clamped-text";
import { LoadError } from "./load-error";
import { ShotFrame } from "./shot-frame";

interface Props {
  storyId: string;
  live: boolean;
  onRedoShot?: (item: { ref: ShotRef; label: string }) => void;
  onReplanPart?: (item: { ref: PartRef; label: string }) => void;
}

const words = (s: string) => s.replace(/_/g, " ");

function ShotCard({ part, shot, audio, onRedo }: { part: number; shot: StoryboardShot; audio: string | null; onRedo?: Props["onRedoShot"] }) {
  const { camera } = shot;
  return (
    <Card className="gap-3 p-3">
      <ShotFrame shot={shot} />
      <div className="flex items-center gap-2">
        {audio && <PlayButton src={`${audio}#t=${shot.start},${shot.end}`} />}
        <span className="text-sm font-medium">
          {shot.start.toFixed(1)}–{shot.end.toFixed(1)} s
        </span>
        <span className="text-xs text-muted-foreground">{shot.id}</span>
      </div>
      <div className="flex flex-wrap gap-1">
        <Badge variant="secondary">{words(shot.framing)}</Badge>
        {shot.camera_height && shot.camera_height !== "eye" && (
          <Badge variant="outline" title={`Camera height: seen from ${shot.camera_height === "low" ? "below" : "above"}`}>
            {shot.camera_height === "low" ? "Low angle" : "High angle"}
          </Badge>
        )}
        <Badge variant="outline">
          {words(camera.type)}
          {camera.from !== camera.to && ` ${camera.from}→${camera.to}`}
          {camera.orbit_to && ` to ${words(camera.orbit_to)}`}
        </Badge>
        {camera.shake > 0 && <Badge variant="outline">handheld {Math.round(camera.shake * 100)}%</Badge>}
        {shot.transition_in !== "cut" && <Badge variant="outline">{words(shot.transition_in)}</Badge>}
      </div>
      <div className="space-y-1 text-sm">
        <div className="text-xs text-muted-foreground">
          {shot.setting_name} · {words(shot.angle)}
        </div>
        {shot.actors.length > 0 && <div>{shot.actors.map((a) => a.name).join(", ")}</div>}
        {shot.subject && (
          <div className="text-xs text-muted-foreground">
            Main subject: {shot.actors.find((a) => a.id === shot.subject)?.name ?? shot.subject}
          </div>
        )}
        {shot.held.map((h) => (
          <div key={h} className="text-xs text-muted-foreground">{h}</div>
        ))}
        <ClampedText text={shot.beat} lines={2} />
        {shot.lines.map((l, i) => (
          <div key={i}>
            {l.check && l.check.verdict !== "yes" && (
              <Badge
                variant={l.check.verdict === "no" ? "destructive" : "secondary"}
                className={cn("mb-0.5", l.check.verdict === "partly" && "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200")}
              >
                Picture: {l.check.verdict}
              </Badge>
            )}
            <ClampedText lines={2} text={`${l.speaker}: ${l.hinglish}`} className="text-xs text-muted-foreground" />
            {l.check && l.check.verdict !== "yes" && (l.check.missing || l.check.shows) && (
              <p className="text-xs text-muted-foreground">
                {l.check.missing}
                {l.check.shows && ` (the frame shows: ${l.check.shows})`}
              </p>
            )}
          </div>
        ))}
      </div>
      {onRedo && (
        <Button size="sm" variant="outline" className="mt-auto" onClick={() => onRedo({ ref: { kind: "shot", part, id: shot.id }, label: `part ${part} · shot ${shot.id}` })}>
          Redo shot
        </Button>
      )}
    </Card>
  );
}

function pictureCheckText(c: LineCheckSummary): string {
  const parts = [`${c.yes} ${c.yes === 1 ? "line shows" : "lines show"} what they say`, `${c.partly} partly`, `${c.no} ${c.no === 1 ? "doesn't" : "don't"}`];
  return `Picture check: ${parts.join(", ")}${c.key_no > 0 ? ` (${c.key_no} key ${c.key_no === 1 ? "line" : "lines"})` : ""}`;
}

/** The storyboard step's content: every part as a grid of shot frames with their staging notes. */
export function StoryboardView({ storyId, live, onRedoShot, onReplanPart }: Props) {
  const board = useStoryStoryboard(storyId, true, live);

  if (board.isPending) {
    return (
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="aspect-[9/16] w-full rounded-xl" />
        ))}
      </div>
    );
  }
  if (board.isError) {
    return <LoadError what="the storyboard" error={board.error} onRetry={() => board.refetch()} retrying={board.isFetching} />;
  }

  const { parts } = board.data;
  return (
    <Tabs defaultValue={String(parts[0]?.part ?? 1)}>
      <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
        {parts.map((p) => (
          <TabsTrigger key={p.part} value={String(p.part)}>Part {p.part}</TabsTrigger>
        ))}
      </TabsList>
      {parts.map((p) => (
        <TabsContent key={p.part} value={String(p.part)} className="space-y-4 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            {p.audio && <PlayButton src={p.audio} />}
            <span className="text-sm">
              {p.title || `Part ${p.part}`}
              {p.duration != null && (
                <span className="text-muted-foreground"> · {p.estimated && "about "}{formatDuration(p.duration)}</span>
              )}
            </span>
            {p.estimated && (
              <Badge variant="outline" title="Line times are estimated from the script. Voices re-times every shot to the real voice.">
                Estimated timing
              </Badge>
            )}
            {p.rulebook_version != null && (
              <Badge variant="outline" title="The planner was given the rulebook (Rules page).">
                Planned with rulebook v{p.rulebook_version}
              </Badge>
            )}
            {onReplanPart && (
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => onReplanPart({ ref: { kind: "part", part: p.part }, label: `part ${p.part}` })}>
                Replan this part
              </Button>
            )}
          </div>
          {p.shots.length === 0 ? (
            <p className="text-sm text-muted-foreground">Run the step to plan this part.</p>
          ) : (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">
              {p.shots.map((s) => (
                <ShotCard key={s.id} part={p.part} shot={s} audio={p.audio} onRedo={onRedoShot} />
              ))}
            </div>
          )}
          {p.line_check && <p className="text-sm text-muted-foreground">{pictureCheckText(p.line_check)}</p>}
          <CheckSection
            title={`Reel study: faces (advice${p.rulebook_version == null ? ", planned without the rulebook" : ""}; picture changes are measured in Animation)`}
            checks={p.checks}
          />
        </TabsContent>
      ))}
    </Tabs>
  );
}
