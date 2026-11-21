import { useMemo, useState } from "react";
import { useRouter } from "next/router";
import { SearchX } from "lucide-react";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { LoadError } from "@/components/stories/load-error";
import { useStudyEntries } from "@/features/reel-study/hooks";
import { EntryBadge, EntryLink, count, dateOnly, signed } from "@/components/reel-study/format";
import type { StudyEntry } from "@/lib/api/types";

const STANDING = {
  active: "Active",
  rules: "Rules only",
  hypotheses: "Hypotheses",
  waiting: "Waiting",
  bench: "On the bench",
  common_sense: "Common sense",
  technique: "Techniques",
  retired: "Retired",
  all: "Everything",
} as const;
type Standing = keyof typeof STANDING;

const STANDING_ITEMS = Object.entries(STANDING).map(([value, label]) => ({ value, label }));
const ALL_KINDS = "all";

const MATCH: Record<Standing, (e: StudyEntry) => boolean> = {
  active: (e) => e.status === "active",
  rules: (e) => e.status === "active" && (e.rank === "rule" || e.rank === "core_rule"),
  hypotheses: (e) => e.status === "active" && e.rank === "hypothesis",
  waiting: (e) => !!e.waiting,
  bench: (e) => e.status === "bench",
  common_sense: (e) => e.status === "common_sense",
  technique: (e) => e.status === "technique",
  retired: (e) => e.status === "retired",
  all: () => true,
};

function Sub({ e }: { e: StudyEntry }) {
  const bits: React.ReactNode[] = [];
  if (e.technique) bits.push(<span key="t">{e.technique}</span>);
  if (e.family_of?.length)
    bits.push(
      <span key="f" className="inline-flex flex-wrap gap-1">
        family of {e.family_of.map((id) => <EntryLink key={id} id={id} />)}
      </span>,
    );
  if (e.merged_into) bits.push(<span key="m" className="inline-flex gap-1">folded into <EntryLink id={e.merged_into} /></span>);
  if (e.waiting) bits.push(<span key="w">waiting for a {e.applies_to} reel</span>);
  if (!bits.length) return null;
  return <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">{bits}</div>;
}

export function EntriesTable() {
  const q = useStudyEntries();
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [standing, setStanding] = useState<Standing>("active");
  const [kind, setKind] = useState(ALL_KINDS);

  const entries = q.data;
  const kinds = useMemo(() => [...new Set((entries ?? []).map((e) => e.applies_to))].sort(), [entries]);
  const kindItems = useMemo(
    () => [{ value: ALL_KINDS, label: "All kinds" }, ...kinds.map((k) => ({ value: k, label: k }))],
    [kinds],
  );
  const shown = useMemo(() => {
    const s = search.trim().toLowerCase();
    return (entries ?? []).filter(
      (e) =>
        MATCH[standing](e) &&
        (kind === ALL_KINDS || e.applies_to === kind) &&
        (!s || e.id.toLowerCase().includes(s) || e.statement.toLowerCase().includes(s)),
    );
  }, [entries, search, standing, kind]);

  if (q.isPending) return <Skeleton className="h-96 w-full rounded-xl" />;
  if (q.isError) return <LoadError what="the beliefs" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Input
          className="w-full sm:w-72"
          placeholder="Search by id or words"
          aria-label="Search beliefs"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select items={STANDING_ITEMS} value={standing} onValueChange={(v) => v && setStanding(v as Standing)}>
          <SelectTrigger className="w-44" aria-label="Standing"><SelectValue /></SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            {STANDING_ITEMS.map((s) => <SelectItem key={s.value} value={s.value}>{s.label}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select items={kindItems} value={kind} onValueChange={(v) => v && setKind(v)}>
          <SelectTrigger className="w-40" aria-label="Kind"><SelectValue /></SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            {kindItems.map((k) => <SelectItem key={k.value} value={k.value}>{k.label}</SelectItem>)}
          </SelectContent>
        </Select>
        <p className="text-sm text-muted-foreground">{shown.length} of {q.data.length} beliefs</p>
      </div>
      {shown.length === 0 ? (
        <Empty className="border">
          <EmptyHeader>
            <EmptyMedia variant="icon"><SearchX /></EmptyMedia>
            <EmptyTitle>No beliefs match</EmptyTitle>
            <EmptyDescription>Try another standing or clear the search.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Id</TableHead>
                <TableHead>Belief</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead>Standing</TableHead>
                <TableHead className="text-right">Wins</TableHead>
                <TableHead className="text-right">Losses</TableHead>
                <TableHead className="text-right">Net</TableHead>
                <TableHead className="text-right">Reels</TableHead>
                <TableHead className="text-right">Creators</TableHead>
                <TableHead>Added</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((e) => (
                <TableRow key={e.id} className="cursor-pointer" onClick={() => router.push(`/reel-study/rulebook/${encodeURIComponent(e.id)}`)}>
                  <TableCell className="align-top" onClick={(ev) => ev.stopPropagation()}><EntryLink id={e.id} /></TableCell>
                  <TableCell className="max-w-xl align-top whitespace-normal">
                    <div>{e.statement}</div>
                    <Sub e={e} />
                  </TableCell>
                  <TableCell className="align-top">{e.applies_to}</TableCell>
                  <TableCell className="align-top"><EntryBadge {...e} /></TableCell>
                  <TableCell className="text-right align-top tabular-nums">{count(e.wins)}</TableCell>
                  <TableCell className="text-right align-top tabular-nums">{count(e.losses)}</TableCell>
                  <TableCell className="text-right align-top tabular-nums">{signed(e.net, 0)}</TableCell>
                  <TableCell className="text-right align-top tabular-nums">{count(e.reels_count)}</TableCell>
                  <TableCell className="text-right align-top tabular-nums">
                    {e.win_creators.length ? (
                      <Tooltip>
                        <TooltipTrigger render={<span className="cursor-help underline decoration-dotted underline-offset-4" />}>
                          {e.win_creators.length}
                        </TooltipTrigger>
                        <TooltipContent>{e.win_creators.join(", ")}</TooltipContent>
                      </Tooltip>
                    ) : (
                      0
                    )}
                  </TableCell>
                  <TableCell className="align-top whitespace-nowrap text-muted-foreground">{dateOnly(e.added)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
