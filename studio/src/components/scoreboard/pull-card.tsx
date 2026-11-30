import Link from "next/link";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { XBadge } from "@/components/scoreboard/x-badge";
import { pullLabel } from "@/components/stories/pull-badge";
import type { Board } from "@/features/scoreboard/types";

const num = (v: number | null) => (v === null || v === undefined ? "–" : `${v.toFixed(1)}x`);

export function PullCard({ pull }: { pull: NonNullable<Board["pull"]> }) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">Who it&apos;s for, against how it did</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Who it&apos;s for</TableHead>
            <TableHead className="text-right">Takes</TableHead>
            <TableHead className="text-right">Average x usual</TableHead>
            <TableHead className="text-right">Median x usual</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {pull.levels.map((l) => (
            <TableRow key={l.level}>
              <TableCell>{pullLabel(l.level)}</TableCell>
              <TableCell className="text-right tabular-nums">{l.takes}</TableCell>
              <TableCell className="text-right tabular-nums">{num(l.mean_x)}</TableCell>
              <TableCell className="text-right tabular-nums">{num(l.median_x)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {pull.graded.length ? (
        <ul className="space-y-1 text-sm">
          {pull.graded.map((g) => (
            <li key={`${g.story}-${g.post}`} className="flex flex-wrap items-center gap-2" title={g.why}>
              <Link href={`/stories/${encodeURIComponent(g.story)}`} className="underline underline-offset-2">{g.title}</Link>
              <span className="text-muted-foreground">{pullLabel(g.level)}</span>
              <XBadge state={g.state} x={g.x} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No posted story with a pull is old enough yet.</p>
      )}
      <p className="text-xs text-muted-foreground">{pull.waiting} posted stories wait until they are {pull.after_days} days old.</p>
    </section>
  );
}
