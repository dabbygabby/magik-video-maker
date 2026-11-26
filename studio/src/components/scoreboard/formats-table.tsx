import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Counted, DASH, VerdictBadge, int, pct, per1k, secs } from "@/components/scoreboard/format";
import type { FormatRow } from "@/features/scoreboard/types";
import { cn } from "cn";

function Rate({ row, k, verdict = false }: { row: FormatRow; k: "sends" | "comments" | "saves" | "reposts"; verdict?: boolean }) {
  return (
    <div className="space-y-1">
      <Counted value={row.per_1k[k]} count={row.counts[k]} />
      {verdict && (
        <div>
          <VerdictBadge verdict={row.verdicts[k]} />
        </div>
      )}
    </div>
  );
}

export function FormatsTable({ rows }: { rows: FormatRow[] }) {
  return (
    <div className="grid grid-cols-1 gap-2">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Format</TableHead>
            <TableHead className="text-right">Reels</TableHead>
            <TableHead className="text-right">Viewers</TableHead>
            <TableHead className="text-right">Sends /1k</TableHead>
            <TableHead className="text-right">Comments /1k</TableHead>
            <TableHead className="text-right">Saves /1k</TableHead>
            <TableHead className="text-right">Reposts /1k</TableHead>
            <TableHead className="text-right">Follows /1k</TableHead>
            <TableHead className="text-right">Skip</TableHead>
            <TableHead className="text-right">At the end</TableHead>
            <TableHead className="text-right">Avg watch</TableHead>
            <TableHead className="text-right">YouTube</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.key} className={cn("align-top", r.before_test && "bg-muted/40 text-muted-foreground")}>
              <TableCell className="font-medium">
                {r.label}
                {r.before_test && <Badge variant="secondary" className="ml-2">Baseline</Badge>}
              </TableCell>
              <TableCell className="text-right tabular-nums">{r.reels}</TableCell>
              <TableCell className="text-right tabular-nums">{int(r.viewers)}</TableCell>
              <TableCell className="text-right"><div className="flex justify-end"><Rate row={r} k="sends" verdict /></div></TableCell>
              <TableCell className="text-right"><div className="flex justify-end"><Rate row={r} k="comments" verdict /></div></TableCell>
              <TableCell className="text-right"><Rate row={r} k="saves" /></TableCell>
              <TableCell className="text-right"><Rate row={r} k="reposts" /></TableCell>
              <TableCell className="text-right tabular-nums">{per1k(r.per_1k.follows)}</TableCell>
              <TableCell className="text-right tabular-nums">{pct(r.skip_pct)}</TableCell>
              <TableCell className="text-right tabular-nums">{pct(r.end_pct)}</TableCell>
              <TableCell className="text-right tabular-nums">
                {secs(r.avg_watch_s)}
                {typeof r.watched_pct === "number" && <div className="text-xs text-muted-foreground">{pct(r.watched_pct)}</div>}
              </TableCell>
              <TableCell className="text-right text-xs tabular-nums">
                {r.yt.videos ? (
                  <>
                    <div>stayed {pct(r.yt.stayed_pct)}</div>
                    <div className="text-muted-foreground">shares {per1k(r.yt.shares_per_1k)} /1k</div>
                  </>
                ) : (
                  DASH
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="text-xs text-muted-foreground">
        At ~2,000 viewers a reel, one or two sends is noise: compare formats, not single reels. Counts are in brackets.
      </p>
    </div>
  );
}
