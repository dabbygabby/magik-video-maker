import { useState } from "react";
import { ChartNoAxesColumn } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { LoadError } from "@/components/stories/load-error";
import { useStudyPerformance } from "@/features/reel-study/hooks";
import { EntryLink, Lead, ReelLink, count, handle, percent, signed } from "@/components/reel-study/format";
import type { StudyMetric, StudyPerformanceBelief } from "@/lib/api/types";

const METRICS: [StudyMetric, string][] = [
  ["share_rate", "Share rate"],
  ["views_per_day", "Views per day"],
  ["views_per_follower", "Views per follower"],
];

const VERDICT_VARIANT: Record<StudyPerformanceBelief["verdict"], "default" | "secondary" | "outline" | "destructive"> = {
  "goes with doing well": "default",
  "goes with doing worse": "destructive",
  "no difference": "secondary",
  "not enough data": "outline",
};

function Side({ s }: { s: StudyPerformanceBelief["better"] }) {
  if (!s.scored) return <span className="text-muted-foreground">—</span>;
  return (
    <div className="tabular-nums">
      {percent(s.held_rate)}
      <div className="text-xs text-muted-foreground">{s.held}/{s.scored} · {s.reels} {s.reels === 1 ? "reel" : "reels"}</div>
    </div>
  );
}

function pointDiff(d: number | null) {
  return d == null ? "—" : `${signed(100 * d, 0)} pts`;
}

export function PerformanceView() {
  const [metric, setMetric] = useState<StudyMetric>("share_rate");
  const q = useStudyPerformance(metric);

  let body: React.ReactNode;
  if (q.isPending) body = <Skeleton className="h-72 w-full rounded-xl" />;
  else if (q.isError) body = <LoadError what="the performance numbers" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  else if (!q.data.enough_reels) {
    const d = q.data;
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><ChartNoAxesColumn /></EmptyMedia>
          <EmptyTitle>Not enough reels with this number yet</EmptyTitle>
          <EmptyDescription>It needs 4 reels with {d.label.toLowerCase()}; there are {d.reels_with_metric}.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  } else {
    const d = q.data;
    body = (
      <div className="space-y-4">
        <div className="space-y-1 text-sm">
          <p>
            Split at the median ({d.median}) of {d.reels_with_metric} reels: the better half and the worse half. Higher is better for {d.label}.
          </p>
          <p className="text-muted-foreground">
            The rulebook&apos;s average lead over plain Claude: <Lead value={d.lead_by_side.better} /> on the better half,{" "}
            <Lead value={d.lead_by_side.worse} /> on the worse half.
          </p>
        </div>
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Belief</TableHead>
                <TableHead>Held on better reels</TableHead>
                <TableHead>Held on worse reels</TableHead>
                <TableHead className="text-right">Difference</TableHead>
                <TableHead>Verdict</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.beliefs.map((b) => (
                <TableRow key={b.id}>
                  <TableCell className="max-w-xl align-top whitespace-normal">
                    <EntryLink id={b.id} /> <span className="ml-1">{b.statement}</span>
                  </TableCell>
                  <TableCell className="align-top"><Side s={b.better} /></TableCell>
                  <TableCell className="align-top"><Side s={b.worse} /></TableCell>
                  <TableCell className="text-right align-top tabular-nums">{pointDiff(b.difference)}</TableCell>
                  <TableCell className="align-top"><Badge variant={VERDICT_VARIANT[b.verdict]}>{b.verdict}</Badge></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <Accordion>
          <AccordionItem value="reels">
            <AccordionTrigger>The {d.reels.length} reels used</AccordionTrigger>
            <AccordionContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Reel</TableHead>
                    <TableHead>Creator</TableHead>
                    <TableHead className="text-right">{d.label}</TableHead>
                    <TableHead>Half</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.reels.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell><ReelLink id={r.id} /></TableCell>
                      <TableCell>{handle(r.creator)}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(r.value)}</TableCell>
                      <TableCell>{r.side === "better" ? "Better" : r.side === "worse" ? "Worse" : "—"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <ToggleGroup
        variant="outline"
        value={[metric]}
        onValueChange={(v) => v[0] && setMetric(v[0] as StudyMetric)}
        aria-label="What counts as doing well"
      >
        {METRICS.map(([m, label]) => <ToggleGroupItem key={m} value={m}>{label}</ToggleGroupItem>)}
      </ToggleGroup>
      {body}
    </div>
  );
}
