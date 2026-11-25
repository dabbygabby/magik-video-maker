import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { OptionSelect } from "@/components/library/option-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Lead, ReelLink, count, dateOnly, fixed, handle, text } from "@/components/reel-study/format";
import type { StudyReelWithGenre as StudyReel } from "@/features/reel-study/finder-types";

const SORTS = {
  newest: "Newest",
  lead: "Lead, high to low",
  share_rate: "Share rate, high to low",
  views: "Views, high to low",
} as const;
type Sort = keyof typeof SORTS;

const num = (v: number | null | undefined) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const KEY: Record<Exclude<Sort, "newest">, (r: StudyReel) => number | null> = {
  lead: (r) => num(r.lead),
  share_rate: (r) => num(r.share_rate),
  views: (r) => num(r.views),
};

/** Newest first (as the API lists them); rows with no value for the chosen sort go last. */
function sortReels(reels: StudyReel[], sort: Sort): StudyReel[] {
  const newest = [...reels];
  if (sort === "newest") return newest;
  const key = KEY[sort];
  return newest.sort((a, b) => {
    const x = key(a), y = key(b);
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return y - x;
  });
}

const STATUS_LABEL: Record<string, string> = { in_play: "Being played", dealt: "Dealt" };

export function ReelsTable({ reels }: { reels: StudyReel[] }) {
  const [type, setType] = useState("all");
  const [sort, setSort] = useState<Sort>("newest");

  const types = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of reels) if (r.format) m.set(r.format, (m.get(r.format) ?? 0) + 1);
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [reels]);

  const rows = useMemo(
    () => sortReels(type === "all" ? reels : reels.filter((r) => r.format === type), sort),
    [reels, type, sort],
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <OptionSelect
          className="w-48"
          value={type}
          onValueChange={setType}
          items={[{ value: "all", label: `All types (${reels.length})` }, ...types.map(([f, n]) => ({ value: f, label: `${f} (${n})` }))]}
        />
        <OptionSelect
          className="w-56"
          value={sort}
          onValueChange={(v) => setSort(v as Sort)}
          items={(Object.keys(SORTS) as Sort[]).map((k) => ({ value: k, label: SORTS[k] }))}
        />
      </div>
      {rows.length === 0 ? (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>No reels to show</EmptyTitle>
            <EmptyDescription>{reels.length ? "No reel matches this type." : "Add an Instagram link to play the first one."}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Reel</TableHead>
              <TableHead>Creator</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Genre</TableHead>
              <TableHead className="text-right">Views</TableHead>
              <TableHead className="text-right">Share rate</TableHead>
              <TableHead>Played</TableHead>
              <TableHead className="text-right">
                <Tooltip>
                  <TooltipTrigger className="underline decoration-dotted underline-offset-4">Lead</TooltipTrigger>
                  <TooltipContent className="max-w-xs">
                    The book guesser&apos;s score minus plain Claude&apos;s, per round; above 0 means the rulebook helped
                  </TooltipContent>
                </Tooltip>
              </TableHead>
              <TableHead className="text-right">Hook lead</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id}>
                <TableCell className="font-medium"><ReelLink id={r.id} /></TableCell>
                <TableCell>{r.creator ? handle(r.creator) : text(null)}</TableCell>
                <TableCell>{text(r.format)}</TableCell>
                <TableCell>{text(r.genre)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(r.views)}</TableCell>
                <TableCell className="text-right tabular-nums" title="shares per 1,000 views">{fixed(r.share_rate, 1)}</TableCell>
                <TableCell>{dateOnly(r.played)}</TableCell>
                <TableCell className="text-right"><Lead value={r.lead} /></TableCell>
                <TableCell className="text-right"><Lead value={r.hook_lead} /></TableCell>
                <TableCell>
                  {STATUS_LABEL[r.status] && <Badge variant="secondary">{STATUS_LABEL[r.status]}</Badge>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
