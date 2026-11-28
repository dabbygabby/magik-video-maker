import { useEffect, useState } from "react";
import { Clapperboard } from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useMakeRun, useMakeStory } from "@/features/stories/hooks";
import { formatElapsed } from "@/lib/format";
import type { Story } from "@/lib/api/types";

/** Milliseconds since a run started (re-rendered every second while `active`). */
export function useElapsedMs(startedAt: string | null | undefined, active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const first = setTimeout(() => setNow(Date.now()), 0);
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      clearTimeout(first);
      clearInterval(t);
    };
  }, [active]);
  const start = startedAt ? new Date(startedAt).getTime() : NaN;
  return Number.isNaN(start) ? 0 : Math.max(0, now - start);
}

/** "Make it": runs every step from the approved script to the rendered video. */
export function MakeItButton({ story }: { story: Story }) {
  // a quick story (from a ready world) is prepared when its script is approved: that run is not "Making…"
  const prepQueued = story.quick && (story.prep_status === "queued" || story.prep_status === "running");
  const run = useMakeRun(story.id, prepQueued);
  const make = useMakeStory(story.id);
  const [open, setOpen] = useState(false);
  const [fromScratch, setFromScratch] = useState(false);
  const prep = run.data?.kind === "prep" ? run.data : null;
  const queued = run.data?.queued ?? null;
  const running = run.data?.status === "running" && !prep;
  const active = running || !!queued || make.isPending;
  const elapsed = useElapsedMs(queued ? queued.queued_at : run.data?.started_at, running || !!queued);
  const scriptApproved = story.steps.find((s) => s.name === "script")?.status === "approved";
  const reason = active ? "Running" : !scriptApproved ? "Approve the script first" : undefined;
  const ready = !story.quick || !scriptApproved
    ? null
    : prep?.status === "running" || (!prep && prepQueued)
      ? "Getting ready…"
      : prep?.status === "done"
        ? "Ready"
        : prep
          ? "Not ready: Make it makes what is missing"
          : null;

  const start = () => {
    setOpen(false);
    make.mutate({ from_scratch: fromScratch });
  };

  const button = (
    <Button size="sm" disabled={!!reason} title={reason} onClick={() => setOpen(true)}>
      {active ? <Spinner /> : <Clapperboard />}
      {queued ? `Getting ready… ${formatElapsed(elapsed)}` : active ? `Making… ${formatElapsed(elapsed)}` : "Make it"}
    </Button>
  );

  return (
    <>
      {story.quick ? (
        <div className="flex flex-col items-end gap-0.5">
          {button}
          {ready && !queued && <span className="text-xs text-muted-foreground">{ready}</span>}
        </div>
      ) : (
        button
      )}
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Make the whole reel?</AlertDialogTitle>
            <AlertDialogDescription>
              {story.quick
                ? "Plans the storyboard on the world's drawings and renders the video, about a minute once the story is ready (it waits if it is still getting ready). You can leave this page."
                : "Runs every step from here to the rendered video, about 10 minutes. You can leave this page."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4" checked={fromScratch} onChange={(e) => setFromScratch(e.target.checked)} />
            Start again from scratch (ignore what is already made)
          </label>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={start}>Make it</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
