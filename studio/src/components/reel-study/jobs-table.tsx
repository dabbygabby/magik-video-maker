import { useState } from "react";
import { Button } from "@/components/ui/button";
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
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { JobLink, JobStatusBadge, DASH, handle } from "@/components/reel-study/format";
import { useStudyJobAction } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyJobAction, StudyJobRow } from "@/lib/api/types";

/** What to call a reel: its creator, else the uploaded file's name, else the shortcode or link. */
export function reelName(j: StudyJobRow): string {
  if (j.meta?.creator) return handle(j.meta.creator);
  return j.video?.original_name || j.source?.shortcode || j.source?.url || "Reel";
}

/** The stage label while it is going, otherwise rounds done out of rounds. */
export function jobProgress(j: StudyJobRow): string {
  const total = j.estimate ? j.estimate.rounds + 1 : null;
  const rounds = total == null ? null : `round ${j.rounds_done ?? 0} of ${total}`;
  if (j.status === "running") {
    const label = j.stages?.find((s) => s.key === j.stage)?.label ?? j.stage;
    return [label, rounds].filter(Boolean).join(" · ") || DASH;
  }
  if (j.status === "ready" || j.status === "queued") return DASH;
  return rounds && (j.rounds_done ?? 0) > 0 ? rounds : DASH;
}

export function JobsTable({ jobs }: { jobs: StudyJobRow[] }) {
  const act = useStudyJobAction();
  const [discard, setDiscard] = useState<StudyJobRow | null>(null);
  const run = (id: string, action: StudyJobAction) => act.mutate({ id, action });
  const busy = act.isPending;

  return (
    <>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Reel</TableHead>
            <TableHead>Source</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Progress</TableHead>
            <TableHead>Added</TableHead>
            <TableHead className="text-right">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {jobs.map((j) => (
            <TableRow key={j.id}>
              <TableCell className="font-medium">
                <JobLink id={j.id}>{reelName(j)}</JobLink>
              </TableCell>
              <TableCell>{j.source?.kind === "link" ? "Instagram link" : "Uploaded"}</TableCell>
              <TableCell className="max-w-xs whitespace-normal">
                <JobStatusBadge status={j.status} />
                {j.status === "failed" && j.error && (
                  <Tooltip>
                    <TooltipTrigger render={<p className="mt-1 line-clamp-2 text-xs text-muted-foreground" />}>
                      {j.error}
                    </TooltipTrigger>
                    <TooltipContent className="max-w-md">{j.error}</TooltipContent>
                  </Tooltip>
                )}
              </TableCell>
              <TableCell className="whitespace-normal text-muted-foreground">{jobProgress(j)}</TableCell>
              <TableCell className="text-muted-foreground">{relativeTime(j.created)}</TableCell>
              <TableCell>
                <div className="flex justify-end gap-2">
                  {j.status === "ready" && (
                    <>
                      <Button size="sm" disabled={busy} onClick={() => run(j.id, "start")}>Start</Button>
                      <Button size="sm" variant="outline" disabled={busy} onClick={() => setDiscard(j)}>Discard</Button>
                    </>
                  )}
                  {(j.status === "failed" || j.status === "cancelled") && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => run(j.id, "start")}>Try again</Button>
                  )}
                  {(j.status === "running" || j.status === "waiting" || j.status === "queued") && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => run(j.id, "cancel")}>Stop</Button>
                  )}
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <AlertDialog open={!!discard} onOpenChange={(o) => !o && setDiscard(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard this reel?</AlertDialogTitle>
            <AlertDialogDescription>Its uploaded video is deleted.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (discard) run(discard.id, "discard");
                setDiscard(null);
              }}
            >
              Discard
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
