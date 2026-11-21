import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { Film, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { AddReelsDialog } from "@/components/reel-study/add-reels-dialog";
import { JobsTable, reelName } from "@/components/reel-study/jobs-table";
import { ReelsTable } from "@/components/reel-study/reels-table";
import { dateOnly } from "@/components/reel-study/format";
import { useStudyJobs, useStudyOverview, useStudyQueue, useStudySync } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyJobRow, StudyQueue } from "@/lib/api/types";

function QueueLine({ queue, jobs }: { queue: StudyQueue | undefined; jobs: StudyJobRow[] | undefined }) {
  if (!queue) return <Skeleton className="h-6 w-80" />;
  const playing = queue.playing ? jobs?.find((j) => j.id === queue.playing) : undefined;
  const total = playing?.estimate ? playing.estimate.rounds + 1 : null;
  const stage = playing?.stages?.find((s) => s.key === playing.stage)?.label;
  const rest = [
    queue.waiting ? `${queue.waiting} waiting` : null,
    queue.queued ? `${queue.queued} queued (being downloaded: ${queue.fetching.length})` : null,
  ].filter(Boolean);

  if (!queue.playing && !rest.length) {
    return <p className="text-sm text-muted-foreground">Nothing is playing. Added reels start by themselves.</p>;
  }
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-4 py-2 text-sm">
      {queue.playing && (
        <span className="flex items-center gap-2">
          <Spinner />
          <span>Playing{" "}
            <Link href={`/reel-study/jobs/${encodeURIComponent(queue.playing)}`} className="font-medium underline-offset-4 hover:underline">
              {playing ? reelName(playing) : "a reel"}
            </Link>
          </span>
          {playing && (
            <span className="text-muted-foreground">
              {[stage, total != null ? `round ${playing.rounds_done ?? 0} of ${total}` : null].filter(Boolean).join(" · ")}
            </span>
          )}
        </span>
      )}
      {rest.length > 0 && <span className="text-muted-foreground">{rest.join(" · ")}</span>}
    </div>
  );
}

export default function ReelsPage() {
  const overview = useStudyOverview();
  const queue = useStudyQueue();
  const jobs = useStudyJobs();
  const sync = useStudySync();
  const [adding, setAdding] = useState(false);

  const open = (jobs.data ?? []).filter((j) => j.status !== "done").sort((a, b) => b.created.localeCompare(a.created));
  const data = overview.data;

  return (
    <>
      <Head><title>Reels · ReelGen studio</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <PageHeader
          icon={Film}
          title="Reels"
          description="Reels played through the prediction game. Add Instagram links and they play one at a time, in the order added, each against the rulebook the last one left. Open a reel for its rounds, anatomy, creator advice and stats."
          actions={
            <div className="flex gap-2">
              <Button variant="outline" disabled={sync.isPending} onClick={() => sync.mutate()}>
                {sync.isPending ? <Spinner /> : <RefreshCw />} Refresh data
              </Button>
              <Button onClick={() => setAdding(true)}>Add reels</Button>
            </div>
          }
        />
        <AddReelsDialog open={adding} onOpenChange={setAdding} />

        {overview.isError ? (
          <LoadError what="the reels" error={overview.error} onRetry={() => overview.refetch()} retrying={overview.isFetching} />
        ) : !data ? (
          <div className="space-y-4">
            <Skeleton className="h-5 w-96" />
            <Skeleton className="h-64 w-full" />
          </div>
        ) : (
          <>
            <p className="text-sm">
              Rulebook v{data.meta.rulebook_version} · updated {dateOnly(data.meta.rulebook_updated)} · {data.counts.reels_scored} reels played · {data.counts.active} active beliefs
              <span className="text-muted-foreground"> · data from {relativeTime(data.meta.built_at)}</span>
            </p>
            <QueueLine queue={queue.data} jobs={jobs.data} />
            {open.length > 0 && (
              <section className="space-y-2">
                <h2 className="text-base font-semibold">To do and in progress</h2>
                <JobsTable jobs={open} />
              </section>
            )}
            <section className="space-y-2">
              <h2 className="text-base font-semibold">Played reels</h2>
              <ReelsTable reels={data.reels} />
            </section>
          </>
        )}
      </div>
    </>
  );
}
