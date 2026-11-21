import { useEffect, useRef, useState } from "react";
import { Check, Circle, X } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Spinner } from "@/components/ui/spinner";
import { Lead, fixed, span } from "@/components/reel-study/format";
import { formatDuration } from "@/lib/format";
import type { StudyJob, StudyJobRound, StudyStage } from "@/lib/api/types";

function StatusIcon({ status }: { status: string }) {
  if (status === "done") return <Check className="size-4 text-emerald-600" />;
  if (status === "running") return <Spinner className="size-4" />;
  if (status === "failed") return <X className="size-4 text-destructive" />;
  return <Circle className="size-4 text-muted-foreground/50" />;
}

function took(s: StudyStage): string | null {
  if (!s.started || !s.ended) return null;
  const sec = (new Date(s.ended).getTime() - new Date(s.started).getTime()) / 1000;
  return sec >= 0 ? formatDuration(sec) : null;
}

const DOT: Record<string, string> = {
  done: "bg-emerald-500",
  running: "bg-amber-500 animate-pulse",
  failed: "bg-destructive",
  pending: "bg-muted-foreground/30",
};

function Dots({ r }: { r: StudyJobRound }) {
  return (
    <span className="flex gap-1" aria-label={`book ${r.book}, plain Claude ${r.twin}, judge ${r.judge}`}>
      {[r.book, r.twin, r.judge].map((s, i) => <span key={i} className={`size-2 rounded-full ${DOT[s] ?? DOT.pending}`} />)}
    </span>
  );
}

function RoundsGrid({ rounds }: { rounds: StudyJobRound[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const picked = rounds.find((r) => r.round === open);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        {rounds.map((r) => {
          const judged = r.judge === "done";
          return (
            <button
              key={r.round}
              type="button"
              disabled={!judged}
              onClick={() => setOpen(open === r.round ? null : r.round)}
              className="space-y-1 rounded-lg border p-2 text-left text-xs enabled:hover:bg-muted disabled:cursor-default data-[on=true]:bg-muted"
              data-on={open === r.round}
            >
              <div className="flex items-center justify-between">
                <span className="font-medium">{r.hook ? "Hook" : `Round ${r.round}`}</span>
                <Dots r={r} />
              </div>
              {judged ? (
                <div className="tabular-nums">{fixed(r.book_total, 1)} vs {fixed(r.twin_total, 1)} · <Lead value={r.lead} /></div>
              ) : (
                <div className="text-muted-foreground">{span(r.t0, r.t1)}</div>
              )}
            </button>
          );
        })}
      </div>
      <p className="text-xs text-muted-foreground">Dots: book guesser, plain Claude, judge.</p>
      {picked && (
        <div className="space-y-1 rounded-lg border p-3 text-sm">
          <p><span className="text-muted-foreground">Really said: </span>{picked.actual_said ?? "—"}</p>
          <p><span className="text-muted-foreground">Book guessed: </span>{picked.book_said ?? "—"}</p>
          <p><span className="text-muted-foreground">Plain Claude guessed: </span>{picked.twin_said ?? "—"}</p>
        </div>
      )}
    </div>
  );
}

function Log({ lines }: { lines: StudyJob["log"] }) {
  const end = useRef<HTMLDivElement>(null);
  const shown = lines.slice(-200);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [shown.length]);
  return (
    <ScrollArea className="h-80 rounded-lg border">
      <div className="space-y-0.5 p-3 font-mono text-xs">
        {shown.length === 0 && <p className="text-muted-foreground">Nothing logged yet.</p>}
        {shown.map((l, i) => (
          <div key={i} className="flex gap-2">
            <span className="shrink-0 text-muted-foreground">{l.t.slice(11, 19)}</span>
            <span className="break-words whitespace-pre-wrap">{l.text}</span>
          </div>
        ))}
        <div ref={end} />
      </div>
    </ScrollArea>
  );
}

/** Where a job is: state messages, stages, rounds, cost and the log. */
export function JobProgress({ job }: { job: StudyJob }) {
  const stages = job.stages ?? [];
  const done = stages.filter((s) => s.status === "done" || s.status === "skipped").length;
  const e = job.estimate;
  return (
    <div className="space-y-4">
      {job.status === "failed" && job.error && (
        <Alert variant="destructive">
          <AlertDescription>{job.error}</AlertDescription>
        </Alert>
      )}
      {job.status === "waiting" && (
        <Alert><AlertDescription>Waiting its turn: reels play one at a time, in the order added.</AlertDescription></Alert>
      )}
      {job.status === "queued" && (
        <Alert><AlertDescription>Downloading the reel and its stats…</AlertDescription></Alert>
      )}
      {stages.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Progress</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <Progress value={Math.round((100 * done) / stages.length)} />
            <ul className="space-y-2">
              {stages.map((s) => (
                <li key={s.key} className="flex items-center gap-2 text-sm">
                  <StatusIcon status={s.status} />
                  <span className={s.status === "pending" ? "text-muted-foreground" : ""}>{s.label}</span>
                  {s.total > 1 && <span className="text-xs text-muted-foreground tabular-nums">{s.done}/{s.total}</span>}
                  <span className="ml-auto text-xs text-muted-foreground">{took(s)}</span>
                </li>
              ))}
            </ul>
            {job.rounds.length > 0 && <RoundsGrid rounds={job.rounds} />}
            <p className="text-xs text-muted-foreground">
              {e && <>About {e.rounds} rounds, {e.calls} Claude calls, ~{e.minutes} min. </>}
              {job.calls_made} calls · ${fixed(job.cost_usd)} · Jev {job.jev_requests ?? 0} requests
            </p>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader><CardTitle>Log</CardTitle></CardHeader>
        <CardContent><Log lines={job.log ?? []} /></CardContent>
      </Card>
    </div>
  );
}
