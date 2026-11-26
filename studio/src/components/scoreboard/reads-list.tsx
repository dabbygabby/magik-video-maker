import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { OptionSelect } from "@/components/library/option-select";
import { int } from "@/components/scoreboard/format";
import { useAssignReel, useIgRead } from "@/features/scoreboard/hooks";
import type { Board, IgReadRow } from "@/features/scoreboard/types";
import { relativeTime } from "@/lib/format";

const NONE = "__none";

function ReadReels({ cid, rid, board }: { cid: string; rid: string; board: Board }) {
  const q = useIgRead(cid, rid);
  const assign = useAssignReel(cid, rid);
  if (q.isError) return <p className="p-3 text-sm text-destructive">{q.error.message}</p>;
  if (!q.data) return <Skeleton className="m-3 h-20" />;
  const items = [{ value: NONE, label: "Not linked" }, ...board.posts.map((p) => ({ value: p.id, label: p.title }))];
  return (
    <ul className="divide-y">
      {q.data.reels.map((r) => (
        <li key={r.key} className="flex flex-wrap items-center gap-3 px-3 py-2">
          {r.cover_frame ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={`/api/scoreboard/${encodeURIComponent(cid)}/instagram/${encodeURIComponent(rid)}/files/${r.cover_frame}`}
              alt={r.cover ?? r.key}
              loading="lazy"
              className="aspect-[9/16] w-10 rounded object-cover"
            />
          ) : (
            <div className="aspect-[9/16] w-10 rounded bg-muted" />
          )}
          <div className="min-w-48 flex-1 text-sm">
            <div className="font-medium">{r.cover ?? r.caption ?? r.key}</div>
            <div className="text-xs text-muted-foreground tabular-nums">
              {int(r.views)} views · {int(r.viewers)} viewers · {int(r.shares)} shares
            </div>
          </div>
          <OptionSelect
            className="w-56"
            value={r.post ?? NONE}
            items={items}
            disabled={assign.isPending}
            onValueChange={(v) => assign.mutate({ key: r.key, post: v === NONE ? null : v })}
          />
        </li>
      ))}
    </ul>
  );
}

function IgRow({ cid, row, board }: { cid: string; row: IgReadRow; board: Board }) {
  const [open, setOpen] = useState(false);
  return (
    <li>
      <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left text-sm hover:bg-muted/50" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        <span title={row.recorded_at}>{relativeTime(row.recorded_at)}</span>
        <span className="min-w-0 flex-1 truncate text-muted-foreground">{row.source?.name ?? row.via}</span>
        <span className="text-xs tabular-nums">{row.reels} reels</span>
        {row.failed_checks > 0 && <Badge variant="outline" className="border-amber-500 text-amber-700 dark:text-amber-400">{row.failed_checks} checks failed</Badge>}
        {row.unlinked > 0 && <Badge variant="secondary">{row.unlinked} not linked</Badge>}
      </button>
      {open && <ReadReels cid={cid} rid={row.id} board={board} />}
    </li>
  );
}

export function ReadsList({ board }: { board: Board }) {
  const { instagram, youtube } = board.reads;
  const cid = board.channel.id;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="space-y-2">
        <h3 className="font-medium">Instagram reads</h3>
        {instagram.length ? (
          <ul className="divide-y rounded-lg border">{instagram.map((r) => <IgRow key={r.id} cid={cid} row={r} board={board} />)}</ul>
        ) : (
          <p className="text-sm text-muted-foreground">None yet.</p>
        )}
      </section>
      <section className="space-y-2">
        <h3 className="font-medium">YouTube reads</h3>
        {youtube.length ? (
          <ul className="divide-y rounded-lg border">
            {youtube.map((r) => (
              <li key={r.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <span title={r.read_at}>{relativeTime(r.read_at)}</span>
                <span className="flex-1 text-muted-foreground">{r.via}</span>
                <span className="text-xs tabular-nums">{r.videos} videos</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">None yet.</p>
        )}
      </section>
    </div>
  );
}
