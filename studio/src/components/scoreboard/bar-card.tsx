import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { int, per1k } from "@/components/scoreboard/format";
import { useSaveScoreSettings, useSetBar } from "@/features/scoreboard/hooks";
import type { Baseline, Board } from "@/features/scoreboard/types";
import { relativeDate } from "@/lib/format";

const tomorrow = () => {
  const d = new Date(Date.now() + 86_400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function BaselineText({ b }: { b: Baseline }) {
  const rows: [string, keyof Baseline["per_1k"]][] = [
    ["sends", "sends"],
    ["comments", "comments"],
    ["saves", "saves"],
    ["reposts", "reposts"],
  ];
  return (
    <p className="text-sm">
      {b.reels} reels, {int(b.viewers)} viewers. Per 1,000 viewers:{" "}
      {rows.map(([label, k], i) => (
        <span key={k}>
          {i > 0 && ", "}
          {label} <b className="tabular-nums">{per1k(b.per_1k[k])}</b>
          <span className="text-muted-foreground"> ({int(b.counts[k])})</span>
        </span>
      ))}
    </p>
  );
}

function Tuning({ board }: { board: Board }) {
  const cid = board.channel.id;
  const save = useSaveScoreSettings(cid);
  const [multiple, setMultiple] = useState(String(board.bar.multiple));
  const [floor, setFloor] = useState(String(board.bar.floor_per_1k));
  const m = Number(multiple);
  const f = Number(floor);
  const valid = m > 0 && f >= 0 && multiple !== "" && floor !== "";
  const changed = m !== board.bar.multiple || f !== board.bar.floor_per_1k;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="space-y-1">
        <Label htmlFor="bar-multiple">Times the baseline</Label>
        <Input id="bar-multiple" type="number" step="0.5" min="0" className="w-24" value={multiple} onChange={(e) => setMultiple(e.target.value)} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="bar-floor">At least, per 1,000</Label>
        <Input id="bar-floor" type="number" step="0.1" min="0" className="w-24" value={floor} onChange={(e) => setFloor(e.target.value)} />
      </div>
      <Button
        variant="outline"
        disabled={!valid || !changed || save.isPending}
        onClick={() => save.mutate({ bar: { multiple: m, floor_per_1k: f } })}
      >
        Save
      </Button>
    </div>
  );
}

export function BarCard({ board }: { board: Board | undefined }) {
  const [date, setDate] = useState(tomorrow);
  const setBar = useSetBar(board?.channel.id ?? "");
  if (!board) return <Skeleton className="h-40 w-full" />;
  const { bar, settings } = board;
  const t = bar.targets;
  const frozen = bar.set_at && bar.baseline;
  const shown = frozen ? bar.baseline : bar.live_baseline;
  return (
    <Card>
      <CardHeader>
        <CardTitle>The bar</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {frozen ? (
          <p className="text-sm text-muted-foreground">Set {relativeDate(bar.set_at as string)}. Before the test:</p>
        ) : (
          <p className="text-sm text-muted-foreground">Not set yet. Right now, from the reels posted before the test:</p>
        )}
        {shown ? <BaselineText b={shown} /> : <p className="text-sm text-muted-foreground">No reels with numbers yet.</p>}
        <p className="text-sm">
          A format counts when it reaches <b>{bar.multiple}×</b> that (at least <b>{per1k(bar.floor_per_1k)}</b> per 1,000): sends ≥{" "}
          <b className="tabular-nums">{per1k(t.sends)}</b>, comments ≥ <b className="tabular-nums">{per1k(t.comments)}</b>, saves ≥{" "}
          <b className="tabular-nums">{per1k(t.saves)}</b>, reposts ≥ <b className="tabular-nums">{per1k(t.reposts)}</b> per 1,000 viewers.
        </p>
        {frozen && settings.test.started && (
          <p className="text-sm text-muted-foreground">The test started {relativeDate(settings.test.started)} ({settings.test.started}).</p>
        )}
        <p className="text-sm">
          <b>Usual:</b> <b className="tabular-nums">{per1k(board.usual.per_1k)}</b> sends per 1,000 (median of {board.usual.posts} posts with{" "}
          {int(board.usual.min_viewers)}+ viewers). A post at {board.usual.remake_min_x}x is a winner.
        </p>
        <Tuning key={`${bar.multiple}|${bar.floor_per_1k}`} board={board} />
        {!frozen && (
          <div className="flex flex-wrap items-end gap-3 border-t pt-3">
            <div className="space-y-1">
              <Label htmlFor="bar-date">Test starts</Label>
              <Input id="bar-date" type="date" className="w-44" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
            <Button disabled={!date || setBar.isPending || !shown} onClick={() => setBar.mutate(date)}>
              Set the bar and start the test
            </Button>
            <p className="text-xs text-muted-foreground">This freezes the numbers above. Later reels are compared against them.</p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
