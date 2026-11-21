import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { OptionSelect } from "@/components/library/option-select";
import { CheckList } from "@/components/stories/check-list";
import { LoadError } from "@/components/stories/load-error";
import { useStartTrial, useTrial } from "@/features/rules/hooks";
import { useStories } from "@/features/stories/hooks";
import { relativeTime, formatDuration } from "@/lib/format";
import type { TrialSide, TrialSummary } from "@/lib/api/types";

/** Pick a story and a part; the ticked proposals are written into that part next to the current rules. */
export function TryDialog({ open, onClose, proposals }: { open: boolean; onClose: () => void; proposals: string[] }) {
  const stories = useStories();
  const start = useStartTrial();
  const [storyId, setStoryId] = useState<string | null>(null);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Try on a story</DialogTitle>
          <DialogDescription>
            The story is written twice, as one short part,, with your current rules and with the {proposals.length} ticked {proposals.length === 1 ? "proposal" : "proposals"}, so you can compare them.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label>Story</Label>
            <OptionSelect
              className="w-full"
              placeholder="Pick a story"
              value={storyId}
              items={(stories.data ?? []).map((s) => ({ value: s.id, label: s.title || s.id }))}
              onValueChange={setStoryId}
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!storyId || start.isPending}
            onClick={() => storyId && start.mutate({ story_id: storyId, part: 1, proposals }, { onSuccess: onClose })}
          >
            {start.isPending && <Spinner />} Start the try
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const STATUS_LABEL = { running: "Writing…", done: "Ready", failed: "Failed" } as const;

/** Past tries: click a finished one to compare. */
export function TrialList({ trials, onOpen }: { trials: TrialSummary[]; onOpen: (id: string) => void }) {
  if (!trials.length) return null;
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-semibold">Tries on a story</h3>
      <ul className="divide-y rounded-xl border">
        {trials.map((t) => (
          <li key={t.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 p-3 text-sm">
            <span className="font-medium">{t.story_title}</span>
            <span className="text-muted-foreground">{t.proposals.length} {t.proposals.length === 1 ? "proposal" : "proposals"} · {relativeTime(t.made_at)}</span>
            <Badge variant={t.status === "failed" ? "destructive" : "secondary"}>
              {t.status === "running" && <Spinner />} {STATUS_LABEL[t.status]}
            </Badge>
            {t.error && <span className="text-xs text-destructive">{t.error}</span>}
            <Button variant="outline" size="sm" className="ml-auto" disabled={t.status !== "done"} onClick={() => onOpen(t.id)}>Compare</Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Side({ title, side }: { title: string; side: TrialSide | null }) {
  return (
    <section className="min-w-0 space-y-3">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="font-semibold">{title}</h3>
        {side && <span className="text-xs text-muted-foreground">About {formatDuration(side.duration)}</span>}
      </div>
      {side ? (
        <>
          <ul className="space-y-2">
            {side.lines.map((l, i) => (
              <li key={i} className="text-sm">
                <span className="font-medium">{l.speaker}:</span> {l.text}{" "}
                {l.beat && <Badge variant="outline">{l.beat}</Badge>}
              </li>
            ))}
          </ul>
          <CheckList checks={side.checks} />
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Nothing was written for this side.</p>
      )}
    </section>
  );
}

/** Both versions of one part side by side. */
export function TrialDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useTrial(id);
  return (
    <Dialog open={!!id} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-6xl">
        <DialogHeader>
          <DialogTitle>{q.data ? q.data.story_title : "Try on a story"}</DialogTitle>
          <DialogDescription>The same story written with your current rules and with the proposals you ticked.</DialogDescription>
        </DialogHeader>
        <ScrollArea className="h-[70vh]">
          {q.isPending ? (
            <Skeleton className="h-64 w-full" />
          ) : q.isError ? (
            <LoadError what="this try" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />
          ) : (
            <div className="grid gap-6 pr-3 lg:grid-cols-2">
              <Side title="Current rules" side={q.data.current} />
              <Side title="With the proposals" side={q.data.with_proposals} />
            </div>
          )}
        </ScrollArea>
      </DialogContent>
    </Dialog>
  );
}
