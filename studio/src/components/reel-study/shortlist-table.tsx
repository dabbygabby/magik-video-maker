import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { JobLink, clock, count, fixed, handle } from "@/components/reel-study/format";
import { ShortlistCommentsCell } from "@/components/reel-study/shortlist-comments-cell";
import { useFinderReject } from "@/features/reel-study/finder-hooks";
import type { FinderCandidate, FinderScreenedOut } from "@/features/reel-study/finder-types";
import { relativeDate, relativeTime } from "@/lib/format";

const LOOK: Record<string, string> = { animated: "Animated", filmed: "Filmed", mixed: "Mixed", slides: "Slides", unclear: "?" };
const TEACHES: Record<string, string> = { words: "Words", story: "Story", sharing: "Sharing", picture: "Picture", motion: "Motion" };
const rate = (v: number | null | undefined) => (typeof v === "number" ? fixed(v, 1) : "—");

function Thumb({ cand }: { cand: FinderCandidate }) {
  return cand.thumb_url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={cand.thumb_url} alt={cand.title} loading="lazy" className="aspect-[9/16] w-16 rounded object-cover" />
  ) : (
    <div className="aspect-[9/16] w-16 rounded bg-muted" />
  );
}

function Why({ items }: { items: string[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, 3);
  return (
    <div className="space-y-0.5">
      {shown.map((w, i) => <p key={i} className="text-xs text-muted-foreground">{w}</p>)}
      {items.length > 3 && !all && (
        <button type="button" className="text-xs underline underline-offset-4" onClick={() => setAll(true)}>
          +{items.length - 3} more
        </button>
      )}
    </div>
  );
}

function Fit({ cand }: { cand: FinderCandidate }) {
  const fit = cand.fits_channel === "yes" ? " ✓" : cand.fits_channel === "partly" ? " (partly)" : cand.fits_channel === "no" ? " ✗" : "";
  return (
    <div className="flex max-w-48 flex-wrap gap-1">
      <Badge variant="secondary">{LOOK[cand.look ?? "unclear"] ?? "?"}</Badge>
      {cand.language && <Badge variant="outline">{cand.language}</Badge>}
      {cand.genre && (
        <Tooltip>
          <TooltipTrigger render={<Badge variant="outline" />}>{cand.genre}{fit}</TooltipTrigger>
          {cand.check_why && <TooltipContent className="max-w-xs">{cand.check_why}</TooltipContent>}
        </Tooltip>
      )}
      {cand.teaches.map((t) => <Badge key={t} variant="outline" className="text-muted-foreground">{TEACHES[t] ?? t}</Badge>)}
    </div>
  );
}

interface Props {
  cid: string;
  view: "new" | "approved" | "rejected";
  rows: FinderCandidate[];
  selected: Set<string>;
  onSelected: (s: Set<string>) => void;
}

export function ShortlistTable({ cid, view, rows, selected, onSelected }: Props) {
  const reject = useFinderReject(cid);
  const pickable = view === "new";
  const allOn = useMemo(() => rows.length > 0 && rows.every((r) => selected.has(r.id)), [rows, selected]);

  if (!rows.length) {
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyTitle>Nothing here</EmptyTitle>
          <EmptyDescription>
            {view === "new" ? "Press Find reels to look for winning reels in this genre." : view === "approved" ? "No approved reels yet." : "Nothing was marked as not for us."}
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  const toggle = (id: string, on: boolean) => {
    const s = new Set(selected);
    if (on) s.add(id); else s.delete(id);
    onSelected(s);
  };

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-8">
            {pickable && (
              <input type="checkbox" className="size-4 accent-primary" aria-label="Select all" checked={allOn}
                onChange={(e) => onSelected(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())} />
            )}
          </TableHead>
          <TableHead>Reel</TableHead>
          <TableHead className="text-right">Views</TableHead>
          <TableHead className="text-right">Likes /1k</TableHead>
          <TableHead className="text-right">Comments /1k</TableHead>
          <TableHead className="text-right">Shares /1k</TableHead>
          <TableHead>Length</TableHead>
          <TableHead>Kind</TableHead>
          <TableHead>Score</TableHead>
          <TableHead>Comments</TableHead>
          {view === "approved" && <TableHead>Approved</TableHead>}
          {view === "rejected" && <TableHead />}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((c) => (
          <TableRow key={c.id} className="align-top">
            <TableCell>
              {pickable && (
                <input type="checkbox" className="size-4 accent-primary" aria-label={`Select ${c.title}`}
                  checked={selected.has(c.id)} onChange={(e) => toggle(c.id, e.target.checked)} />
              )}
            </TableCell>
            <TableCell>
              <div className="flex max-w-96 gap-3">
                <Thumb cand={c} />
                <div className="min-w-0 space-y-1 whitespace-normal">
                  <a href={c.url} target="_blank" rel="noreferrer" className="line-clamp-2 font-medium underline-offset-4 hover:underline">{c.title}</a>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge variant="outline">{c.platform === "youtube" ? "YouTube" : "Instagram"}</Badge>
                    <span>{c.creator ? handle(c.creator) : "—"}</span>
                    {c.subscribers != null && <span>· {count(c.subscribers)} subscribers</span>}
                  </div>
                  <p className="text-xs text-muted-foreground">{c.posted ? `Posted ${relativeDate(c.posted)}` : ""}</p>
                </div>
              </div>
            </TableCell>
            <TableCell className="text-right tabular-nums">
              <div>{count(c.views)}</div>
              {c.views_vs_usual != null && (
                <Tooltip>
                  <TooltipTrigger className="text-xs text-muted-foreground underline decoration-dotted underline-offset-4">
                    {c.views_vs_usual.toFixed(1)}×
                  </TooltipTrigger>
                  <TooltipContent>the creator&apos;s usual: {count(c.usual_views)} (median of {c.usual_n ?? "—"})</TooltipContent>
                </Tooltip>
              )}
            </TableCell>
            <TableCell className="text-right tabular-nums">{rate(c.like_rate)}</TableCell>
            <TableCell className="text-right tabular-nums">{rate(c.comment_rate)}</TableCell>
            <TableCell className="text-right tabular-nums">{rate(c.share_rate)}</TableCell>
            <TableCell className="tabular-nums">{clock(c.duration)}</TableCell>
            <TableCell><Fit cand={c} /></TableCell>
            <TableCell className="whitespace-normal">
              <div className="font-bold tabular-nums">{fixed(c.score, 1)}</div>
              <Why items={c.why} />
            </TableCell>
            <TableCell className="whitespace-normal"><ShortlistCommentsCell cid={cid} cand={c} /></TableCell>
            {view === "approved" && (
              <TableCell className="text-xs">
                {c.approved_at ? relativeTime(c.approved_at) : "—"}
                {c.job_id && <div><JobLink id={c.job_id}>Study job</JobLink></div>}
              </TableCell>
            )}
            {view === "rejected" && (
              <TableCell>
                <Button variant="outline" size="xs" disabled={reject.isPending} onClick={() => reject.mutate({ ids: [c.id], undo: true })}>Undo</Button>
              </TableCell>
            )}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function ScreenedOutTable({ rows }: { rows: FinderScreenedOut[] }) {
  if (!rows.length) {
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyTitle>Nothing screened out</EmptyTitle>
          <EmptyDescription>Reels that fail the cheap checks (too long, wrong language, too few views) are listed here.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return (
    <Table>
      <TableHeader>
        <TableRow><TableHead>Reel</TableHead><TableHead>Why</TableHead><TableHead>When</TableHead></TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.id}>
            <TableCell className="max-w-96 whitespace-normal">
              <a href={r.url} target="_blank" rel="noreferrer" className="underline-offset-4 hover:underline">{r.title || r.id}</a>
            </TableCell>
            <TableCell className="whitespace-normal text-muted-foreground">{r.why.join("; ")}</TableCell>
            <TableCell className="text-muted-foreground">{r.at ? relativeTime(r.at) : "—"}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
