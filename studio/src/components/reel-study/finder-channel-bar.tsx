import { Search } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Spinner } from "@/components/ui/spinner";
import { useFinderRun } from "@/features/reel-study/finder-hooks";
import type { FinderChannel } from "@/features/reel-study/finder-types";
import { relativeTime } from "@/lib/format";

export function FinderChannelBar({ ch }: { ch: FinderChannel }) {
  const run = useFinderRun(ch.id);
  const s = ch.settings;
  const running = ch.run?.state === "running";
  const noSetup = !s.search_words.length && !s.seed_instagram.length && !s.seed_youtube.length;
  const p = ch.run?.progress;
  const last = ch.last_run;
  const lastLog = ch.run?.log?.[ch.run.log.length - 1];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 text-sm">
          <p className="font-medium">{[ch.language, ch.genre, ch.production].filter(Boolean).join(" · ") || ch.name}</p>
          <p className="text-muted-foreground">
            {s.search_words.length} search words · {s.seed_youtube.length} YouTube seeds · {s.seed_instagram.length} Instagram seeds
          </p>
          <p className="tabular-nums">
            {ch.week.used} of {ch.week.cap} approved this week · {ch.week.left} left
            <span className="text-muted-foreground"> (week of {ch.week.start})</span>
          </p>
          {last && (
            <p className="text-muted-foreground tabular-nums">
              Last run {relativeTime(last.at)}: found {last.found}, checked {last.checked}, kept {last.kept}, screened out{" "}
              {last.screened_out} ({Math.round(last.seconds)} s)
            </p>
          )}
          {last && ch.research.ready && s.seed_instagram.length > 0 && (
            <p className="text-muted-foreground">Instagram: {last.instagram}</p>
          )}
        </div>
        <Button disabled={running || run.isPending || noSetup} onClick={() => run.mutate()}>
          {running || run.isPending ? <Spinner /> : <Search />} Find reels
        </Button>
      </div>
      {running && (
        <div className="space-y-1.5 rounded-lg border px-4 py-3 text-sm">
          <p className="font-medium">{ch.run?.stage ?? "Working"}</p>
          {p && p.total > 0 && (
            <Progress value={Math.round((100 * p.done) / p.total)} className="gap-1" />
          )}
          {lastLog && <p className="truncate text-xs text-muted-foreground">{lastLog}</p>}
        </div>
      )}
      {ch.run?.state === "failed" && ch.run.error && (
        <Alert variant="destructive">
          <AlertTitle>The last run failed</AlertTitle>
          <AlertDescription>{ch.run.error}</AlertDescription>
        </Alert>
      )}
      {!ch.research.ready && (
        <Alert>
          <AlertTitle>Instagram is skipped</AlertTitle>
          <AlertDescription>{ch.research.why}</AlertDescription>
        </Alert>
      )}
      {noSetup && (
        <Alert>
          <AlertTitle>Nothing to search for yet</AlertTitle>
          <AlertDescription>This channel has no search words and no seed creators. Set them on the Channels page.</AlertDescription>
        </Alert>
      )}
    </div>
  );
}
