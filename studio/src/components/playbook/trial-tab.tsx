import { useState } from "react";
import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { LoadError } from "@/components/stories/load-error";
import { useStartTrial, useTrial } from "@/features/playbook/hooks";
import { useStories } from "@/features/stories/hooks";
import { formatDuration, relativeTime } from "@/lib/format";
import type { CheckStatus, PlaybookTrialSummary, RetentionCheck, Task, TrialSide } from "@/lib/api/types";

const ICON: Record<CheckStatus, React.ReactNode> = {
  pass: <CircleCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Passes" />,
  warn: <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-500" aria-label="Close to the limit" />,
  fail: <CircleX className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Fails" />,
};

function Checks({ title, checks }: { title: string; checks: RetentionCheck[] }) {
  return (
    <section className="space-y-1">
      <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h4>
      {checks.length === 0 ? (
        <p className="text-sm text-muted-foreground">None</p>
      ) : (
        <ul className="divide-y rounded-xl border">
          {checks.map((c) => (
            <li key={c.id} className="flex items-start gap-2 p-2">
              {ICON[c.status]}
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{c.title}</p>
                <p className="text-xs text-muted-foreground">{c.detail}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Side({ heading, side }: { heading: string; side: TrialSide }) {
  const { part } = side;
  return (
    <div className="min-w-0 space-y-4 rounded-xl border p-4">
      <h3 className="text-base font-medium">{heading}</h3>
      <div>
        <p className="font-medium">{part.title}</p>
        {part.hook_text && <p className="text-sm text-muted-foreground">Hook: {part.hook_text}</p>}
      </div>
      <div className="space-y-3">
        {part.scenes.map((s) => (
          <ul key={s.id} className="space-y-1.5">
            {s.lines.map((l) => (
              <li key={l.index} className="text-sm">
                <span className="mr-2 text-[10px] tracking-wide text-muted-foreground uppercase">{l.speaker}</span>
                {l.hinglish}
                {l.beat && <Badge variant="outline" className="ml-2">{l.beat}</Badge>}
              </li>
            ))}
          </ul>
        ))}
      </div>
      <p className="text-xs text-muted-foreground">Estimated {formatDuration(side.duration)}</p>
      <Checks title="Our retention rules" checks={side.checks} />
      <Checks title="Playbook numbers" checks={side.playbook_checks} />
    </div>
  );
}

function TrialCompare({ id }: { id: string }) {
  const q = useTrial(id);
  if (q.isPending) return <Skeleton className="h-64 w-full rounded-xl" />;
  if (q.isError) return <LoadError what="this trial" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  const t = q.data;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Side heading={`With playbook v${t.playbook_version ?? "?"}`} side={t.with_playbook} />
      <Side heading="Without" side={t.without_playbook} />
    </div>
  );
}

export function TrialTab({ trials, running }: { trials: PlaybookTrialSummary[]; running: Task | null | undefined }) {
  const stories = useStories();
  const start = useStartTrial();
  const [story, setStory] = useState<string>("");
  const [selected, setSelected] = useState<string | null>(null);
  const trialRunning = running?.action === "playbook_trial";
  const items = (stories.data ?? []).map((s) => ({ value: s.id, label: s.title || s.id }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <Select items={items} value={story || null} onValueChange={(v) => v && setStory(v)}>
          <SelectTrigger className="w-full sm:w-72" aria-label="Story">
            <SelectValue placeholder={stories.isPending ? "Loading stories…" : "Choose a story"} />
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            {items.map((s) => (
              <SelectItem key={s.value} value={s.value}>{s.label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button disabled={!story || trialRunning || start.isPending} onClick={() => start.mutate({ story_id: story, part: 1 })}>
          {trialRunning || start.isPending ? <Spinner /> : null} Write one part with and without
        </Button>
        {trialRunning && running && <span className="text-sm text-muted-foreground">{running.step}</span>}
      </div>

      {trials.length === 0 ? (
        <p className="text-sm text-muted-foreground">No trials yet.</p>
      ) : (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Title</TableHead>
                <TableHead>Language</TableHead>
                <TableHead>Playbook version</TableHead>
                <TableHead>Created</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {trials.map((t) => (
                <TableRow
                  key={t.id}
                  className="cursor-pointer"
                  data-state={t.id === selected ? "selected" : undefined}
                  onClick={() => setSelected(t.id)}
                >
                  <TableCell className="font-medium">{t.title}</TableCell>
                  <TableCell>{t.language}</TableCell>
                  <TableCell>{t.playbook_version != null ? `v${t.playbook_version}` : "none"}</TableCell>
                  <TableCell>{t.created_at ? relativeTime(t.created_at) : ""}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {selected && <TrialCompare id={selected} />}
    </div>
  );
}
