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
  const run = useMakeRun(story.id);
  const make = useMakeStory(story.id);
  const [open, setOpen] = useState(false);
  const [fromScratch, setFromScratch] = useState(false);
  const running = run.data?.status === "running";
  const active = running || make.isPending;
  const elapsed = useElapsedMs(run.data?.started_at, running);
  const scriptApproved = story.steps.find((s) => s.name === "script")?.status === "approved";
  const reason = active ? "Running" : !scriptApproved ? "Approve the script first" : undefined;

  const start = () => {
    setOpen(false);
    make.mutate({ from_scratch: fromScratch });
  };

  return (
    <>
      <Button size="sm" disabled={!!reason} title={reason} onClick={() => setOpen(true)}>
        {active ? <Spinner /> : <Clapperboard />}
        {active ? `Making… ${formatElapsed(elapsed)}` : "Make it"}
      </Button>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Make the whole reel?</AlertDialogTitle>
            <AlertDialogDescription>
              Runs every step from here to the rendered video, about 10 minutes. You can leave this page.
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
