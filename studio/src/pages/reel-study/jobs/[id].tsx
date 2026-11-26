import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { ArrowLeft, Film, Play, Square, Trash2 } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { EntryLink, JobStatusBadge, Lead, fixed, handle } from "@/components/reel-study/format";
import { JobProgress } from "@/components/reel-study/job-progress";
import { ReelStats } from "@/components/reel-study/reel-stats";
import { ReelVideo } from "@/components/reel-study/reel-video";
import { useStudyJob, useStudyJobAction } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyJob } from "@/lib/api/types";

const jobName = (j: StudyJob) => (j.meta.creator ? handle(j.meta.creator) : (j.video?.original_name ?? j.source?.shortcode ?? j.id));

function Result({ job }: { job: StudyJob }) {
  const r = job.result;
  if (!r) return null;
  return (
    <Card>
      <CardHeader><CardTitle>Result</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {([["Lead", <Lead key="l" value={r.lead} />], ["Hook lead", <Lead key="h" value={r.hook_lead} />], ["Book total", fixed(r.book_total)], ["Plain Claude total", fixed(r.twin_total)]] as [string, React.ReactNode][]).map(([k, v]) => (
            <div key={k}>
              <div className="text-xs text-muted-foreground">{k}</div>
              <div className="text-sm font-medium tabular-nums">{v}</div>
            </div>
          ))}
        </div>
        {r.movements.length > 0 && (
          <div className="space-y-1">
            <h4 className="text-sm font-medium">Beliefs that moved</h4>
            <ul className="space-y-1 text-sm">
              {r.movements.map((m, i) => (
                <li key={i}>
                  <EntryLink id={m.entry_id} /> {m.from_state ?? "new"} → {m.to_state ?? "—"}
                  {m.why && <span className="text-muted-foreground"> · {m.why}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {r.new_entries.length > 0 && (
          <div className="space-y-1">
            <h4 className="text-sm font-medium">New hypotheses</h4>
            <ul className="space-y-1 text-sm">
              {r.new_entries.map((n) => (
                <li key={n.id}><EntryLink id={n.id} /> {n.statement}</li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Actions({ job }: { job: StudyJob }) {
  const router = useRouter();
  const act = useStudyJobAction();
  const busy = act.isPending;
  const s = job.status;
  return (
    <div className="flex flex-wrap gap-2">
      {["ready", "failed", "cancelled"].includes(s) && (
        <Button disabled={busy} onClick={() => act.mutate({ id: job.id, action: "start" })}>
          {busy ? <Spinner /> : <Play />} {s === "ready" ? "Start" : "Try again"}
        </Button>
      )}
      {["running", "waiting", "queued"].includes(s) && (
        <Button variant="outline" disabled={busy} onClick={() => act.mutate({ id: job.id, action: "cancel" })}>
          <Square /> Stop
        </Button>
      )}
      {s === "ready" && (
        <AlertDialog>
          <AlertDialogTrigger render={<Button variant="outline" />}><Trash2 /> Discard</AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Discard this reel?</AlertDialogTitle>
              <AlertDialogDescription>It is removed from the list and never played.</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction
                onClick={() => act.mutate({ id: job.id, action: "discard" }, { onSuccess: () => router.push("/reel-study/reels") })}
              >
                Discard
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
      {job.reel && s === "done" && (
        <Button variant="outline" nativeButton={false} render={<Link href={`/reel-study/reels/${encodeURIComponent(job.reel)}`} />}>
          <Film /> Open the reel
        </Button>
      )}
    </div>
  );
}

export default function JobPage() {
  const { query, isReady } = useRouter();
  const id = isReady && typeof query.id === "string" ? query.id : null;
  const q = useStudyJob(id);
  const job = q.data;
  const active = !!job && ["queued", "waiting", "running"].includes(job.status);

  return (
    <>
      <Head><title>{`${job ? jobName(job) : "Job"} · ReelGen studio`}</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link href="/reel-study/reels" />}>
          <ArrowLeft /> All reels
        </Button>
        {!id || q.isPending ? (
          <Skeleton className="h-96 w-full rounded-xl" />
        ) : q.isError ? (
          <LoadError what="this job" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />
        ) : (
          job && (
            <>
              <PageHeader
                icon={Film}
                title={active ? `Playing ${jobName(job)}` : jobName(job)}
                description={
                  <span className="inline-flex flex-wrap items-center gap-2">
                    <JobStatusBadge status={job.status} />
                    {job.source?.kind === "link" ? "Instagram link" : "Uploaded file"} · added {relativeTime(job.created)}
                  </span>
                }
                actions={<Actions job={job} />}
              />
              <JobProgress job={job} />
              {job.status === "done" && <Result job={job} />}
              <ReelStats jobId={job.id} />
              {!active && job.video && (
                <ReelVideo jobId={job.id} />
              )}
            </>
          )
        )}
      </div>
    </>
  );
}
