import Head from "next/head";
import { BookMarked } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { EntriesTable } from "@/components/reel-study/entries-table";
import { PerformanceView } from "@/components/reel-study/performance-view";
import { EntryLink, RANK_LABEL, ReelLink, dateOnly, text } from "@/components/reel-study/format";
import { useStudyEntries, useStudyOverview } from "@/features/reel-study/hooks";
import type { StudyMovement } from "@/lib/api/types";

export function MovesTable({ moves }: { moves: StudyMovement[] }) {
  if (!moves.length)
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><BookMarked /></EmptyMedia>
          <EmptyTitle>No moves yet</EmptyTitle>
          <EmptyDescription>Beliefs move up or down when a reel is played.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  return (
    <div className="rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Date</TableHead>
            <TableHead>Belief</TableHead>
            <TableHead>Move</TableHead>
            <TableHead>Reel</TableHead>
            <TableHead>Why</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {moves.map((m, i) => (
            <TableRow key={`${m.entry_id}-${m.date}-${i}`}>
              <TableCell className="align-top whitespace-nowrap text-muted-foreground">{dateOnly(m.date)}</TableCell>
              <TableCell className="max-w-md align-top whitespace-normal"><EntryLink id={m.entry_id} /> <span className="ml-1">{m.statement}</span></TableCell>
              <TableCell className="align-top whitespace-nowrap">
                {RANK_LABEL[m.from_state ?? ""] ?? text(m.from_state)} → {RANK_LABEL[m.to_state ?? ""] ?? text(m.to_state)}
              </TableCell>
              <TableCell className="align-top">{m.reel ? <ReelLink id={m.reel} /> : "—"}</TableCell>
              <TableCell className="max-w-md align-top text-xs whitespace-normal text-muted-foreground">{text(m.why)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function Counts() {
  const o = useStudyOverview();
  const e = useStudyEntries();
  if (o.isPending || e.isPending) return <Skeleton className="h-6 w-96" />;
  if (o.isError || e.isError) return null;
  const c = o.data.counts;
  const waiting = e.data.filter((x) => x.waiting && x.status === "active").length;
  const techniques = e.data.filter((x) => x.status === "technique").length;
  return (
    <div className="flex flex-wrap gap-2">
      <Badge>{c.core_rule} core rules</Badge>
      <Badge>{c.rule} rules</Badge>
      <Badge variant="secondary">{c.hypothesis} hypotheses ({waiting} waiting)</Badge>
      <Badge variant="secondary">{c.bench} on the bench</Badge>
      <Badge variant="secondary">{c.common_sense} common sense</Badge>
      <Badge variant="secondary">{techniques} techniques</Badge>
      <Badge variant="outline">{c.retired} retired</Badge>
    </div>
  );
}

export default function RulebookPage() {
  const o = useStudyOverview();
  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>Rulebook · ReelGen studio</title>
      </Head>
      <PageHeader
        icon={BookMarked}
        title="Rulebook"
        description="The beliefs the book guesser plays with. A belief earns its rank by beating plain Claude on real reels: wins minus losses, from more than one creator."
      />
      <Counts />
      <p className="text-sm text-muted-foreground">
        A hypothesis becomes a rule after 3 wins (net +3) on at least 2 creators, and a core rule after 8 wins on 4 creators.
        It is retired when it keeps losing on several reels, or when it never applies to the reels of its kind.
      </p>
      <Tabs defaultValue="beliefs" className="gap-4">
        <TabsList>
          <TabsTrigger value="beliefs">Beliefs</TabsTrigger>
          <TabsTrigger value="moves">Recent moves</TabsTrigger>
          <TabsTrigger value="performance">What goes with doing well</TabsTrigger>
        </TabsList>
        <TabsContent value="beliefs"><EntriesTable /></TabsContent>
        <TabsContent value="moves">
          {o.isPending ? (
            <Skeleton className="h-64 w-full rounded-xl" />
          ) : o.isError ? (
            <LoadError what="the moves" error={o.error} onRetry={() => o.refetch()} retrying={o.isFetching} />
          ) : (
            <MovesTable moves={o.data.movements} />
          )}
        </TabsContent>
        <TabsContent value="performance"><PerformanceView /></TabsContent>
      </Tabs>
    </div>
  );
}
