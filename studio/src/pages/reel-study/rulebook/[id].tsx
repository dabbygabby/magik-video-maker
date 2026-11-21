import { useMemo, useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { BookMarked, ChevronLeft } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { EntryBadge, EntryLink, RANK_LABEL, RESULT_LABEL, ReelLink, ResultBadge, count, dateOnly, signed, text } from "@/components/reel-study/format";
import { useStudyEntry } from "@/features/reel-study/hooks";
import type { StudyEntry, StudyEntryDetail } from "@/lib/api/types";

const ALL = "all";
const RESULT_ITEMS = [
  { value: ALL, label: "All results" },
  ...(["win", "loss", "shared_miss", "obvious", "cannot_tell", "not_counted"] as const).map((r) => ({
    value: r,
    label: RESULT_LABEL[r],
  })),
];

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function Links({ ids }: { ids: string[] }) {
  return <span className="inline-flex flex-wrap gap-2">{ids.map((id) => <EntryLink key={id} id={id} />)}</span>;
}

function Facts({ e }: { e: StudyEntry }) {
  return (
    <Card>
      <CardHeader><CardTitle>Facts</CardTitle></CardHeader>
      <CardContent>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Source">{text(e.source)}</Fact>
          <Fact label="Born from">{e.born_from ? (/^reel-/.test(e.born_from) ? <ReelLink id={e.born_from} /> : e.born_from) : "—"}</Fact>
          <Fact label="Added">{dateOnly(e.added)}</Fact>
          {e.from_advice && <Fact label="From creator advice">{e.from_advice}</Fact>}
          {e.technique && <Fact label="Technique">{e.technique}</Fact>}
          {e.family_of?.length ? <Fact label="Family of"><Links ids={e.family_of} /></Fact> : null}
          {e.merged_into && <Fact label="Folded into"><EntryLink id={e.merged_into} /></Fact>}
          <Fact label="Note"><span className="whitespace-pre-wrap">{text(e.note)}</span></Fact>
        </dl>
      </CardContent>
    </Card>
  );
}

function Tally({ e }: { e: StudyEntry }) {
  const cells: [string, React.ReactNode][] = [
    ["Wins", count(e.wins)],
    ["Obvious", count(e.obvious)],
    ["Losses", count(e.losses)],
    ["Shared misses", count(e.shared_misses)],
    ["Can't tell", count(e.cannot_tell)],
    ["Net", signed(e.net, 0)],
    ["Reels", count(e.reels_count)],
    ["Creators with wins", e.win_creators.length],
  ];
  return (
    <Card>
      <CardHeader><CardTitle>Tally</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-8">
          {cells.map(([label, v]) => (
            <div key={label}>
              <div className="text-xs text-muted-foreground">{label}</div>
              <div className="text-xl font-semibold tabular-nums">{v}</div>
            </div>
          ))}
        </div>
        {e.win_creators.length > 0 && <p className="text-sm">Wins came from {e.win_creators.join(", ")}.</p>}
        <p className="text-xs text-muted-foreground">
          Wins: the rulebook&apos;s guess came true and plain Claude&apos;s didn&apos;t. Losses: the other way round. Shared misses and obvious hits don&apos;t count.
        </p>
      </CardContent>
    </Card>
  );
}

function History({ rows }: { rows: StudyEntryDetail["history"] }) {
  return (
    <Card>
      <CardHeader><CardTitle>History</CardTitle></CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No moves yet.</p>
        ) : (
          <ol className="space-y-3 border-l pl-4">
            {rows.map((h, i) => (
              <li key={i} className="text-sm">
                <div className="flex flex-wrap items-center gap-x-3">
                  <span className="text-muted-foreground">{dateOnly(h.date)}</span>
                  <span className="font-medium">{RANK_LABEL[h.from_state ?? ""] ?? text(h.from_state)} → {RANK_LABEL[h.to_state ?? ""] ?? text(h.to_state)}</span>
                  {h.reel && <ReelLink id={h.reel} />}
                </div>
                {h.why && <p className="text-xs text-muted-foreground">{h.why}</p>}
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}

function Log({ log }: { log: StudyEntryDetail["log"] }) {
  const [result, setResult] = useState(ALL);
  const rows = useMemo(
    () =>
      log
        .filter((l) => result === ALL || l.result === result)
        .map((l, i) => ({ l, i }))
        .sort((a, b) => b.l.reel.localeCompare(a.l.reel) || a.l.round - b.l.round || a.i - b.i)
        .map((x) => x.l),
    [log, result],
  );
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <CardTitle>Every check ({rows.length} of {log.length})</CardTitle>
        <Select items={RESULT_ITEMS} value={result} onValueChange={(v) => v && setResult(v)}>
          <SelectTrigger className="w-44" aria-label="Filter by result"><SelectValue /></SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            {RESULT_ITEMS.map((r) => <SelectItem key={r.value} value={r.value}>{r.label}</SelectItem>)}
          </SelectContent>
        </Select>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No checks with this result.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Reel</TableHead>
                <TableHead>Round</TableHead>
                <TableHead>Time</TableHead>
                <TableHead>Claim</TableHead>
                <TableHead>Result</TableHead>
                <TableHead>Why</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((l, i) => (
                <TableRow key={i}>
                  <TableCell className="align-top"><ReelLink id={l.reel} /></TableCell>
                  <TableCell className="align-top">{l.round}</TableCell>
                  <TableCell className="align-top">{text(l.t)}</TableCell>
                  <TableCell className="max-w-md align-top whitespace-normal">{l.claim}</TableCell>
                  <TableCell className="align-top"><ResultBadge result={l.result} /></TableCell>
                  <TableCell className="max-w-md align-top text-xs whitespace-normal text-muted-foreground">{text(l.why)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

export default function BeliefPage() {
  const { query, isReady } = useRouter();
  const id = isReady && typeof query.id === "string" ? query.id : null;
  const q = useStudyEntry(id);

  let body: React.ReactNode;
  if (!id || q.isPending) {
    body = (
      <div className="space-y-4">
        <Skeleton className="h-10 w-96" />
        <Skeleton className="h-32 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  } else if (q.isError) {
    body = <LoadError what={`belief ${id}`} error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  } else {
    const { entry: e, log, history } = q.data;
    body = (
      <>
        <PageHeader icon={BookMarked} title={e.id} description={e.statement} />
        <div className="flex flex-wrap gap-2">
          <EntryBadge {...e} />
          <Badge variant="outline">{e.applies_to}</Badge>
          {e.waiting && <Badge variant="outline">waiting</Badge>}
        </div>
        <Facts e={e} />
        <Tally e={e} />
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
          <History rows={history} />
          <Log log={log} />
        </div>
      </>
    );
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>{id ?? "Belief"} · ReelGen studio</title>
      </Head>
      <Link href="/reel-study/rulebook" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ChevronLeft className="size-4" /> Rulebook
      </Link>
      {body}
    </div>
  );
}
