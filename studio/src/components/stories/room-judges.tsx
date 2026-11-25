import { useState } from "react";
import { Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useRateScript, useStoryRoom } from "@/features/stories/hooks";
import type { RoomRatingEntry, ScriptRating } from "@/lib/api/types";

const RATINGS: { value: ScriptRating; label: string }[] = [
  { value: "keep", label: "Keep" },
  { value: "meh", label: "Meh" },
  { value: "bad", label: "Bad" },
];

const when = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
};

function Rating({ storyId, ratings }: { storyId: string; ratings: RoomRatingEntry[] }) {
  const rate = useRateScript(storyId);
  const [why, setWhy] = useState("");
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-medium text-muted-foreground">Your rating</h4>
      <div className="flex flex-wrap items-center gap-2">
        {RATINGS.map((r) => (
          <Button
            key={r.value}
            size="sm"
            variant="outline"
            disabled={rate.isPending}
            onClick={() => rate.mutate({ rating: r.value, why: why.trim() || undefined }, { onSuccess: () => setWhy("") })}
          >
            {rate.isPending && rate.variables?.rating === r.value && <Spinner />} {r.label}
          </Button>
        ))}
        <Input
          aria-label="Why (optional)"
          className="min-w-48 flex-1"
          placeholder="Why? (optional, one line)"
          value={why}
          onChange={(e) => setWhy(e.target.value)}
        />
      </div>
      {ratings.length > 0 && (
        <ul className="space-y-1">
          {[...ratings].reverse().map((r, i) => (
            <li key={i} className="text-sm">
              <Badge variant={r.rating === "bad" ? "destructive" : r.rating === "keep" ? "secondary" : "outline"}>{r.rating}</Badge>
              {r.why && <span> {r.why}</span>}
              <span className="text-xs text-muted-foreground">
                {" "}· {when(r.at)}
                {r.round != null && ` · round ${r.round}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** How the writers' room's judges scored the script, next to the winning reel, plus your own rating. */
export function RoomJudges({ storyId }: { storyId: string }) {
  const room = useStoryRoom(storyId);
  if (!room.data) return null;
  const { rounds, best, viewers, vs_winner, hold_up, fixes, ratings } = room.data;
  return (
    <section aria-label="Judges" className="mb-4 space-y-3 rounded-xl border p-4">
      <h3 className="text-sm font-semibold">Judges</h3>
      {rounds.length > 0 && (
        <ul className="space-y-1.5">
          {rounds.map((r) => (
            <li key={r.round} className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">Round {r.round}</span>
              <Badge variant="outline">viewers {r.mean}/10</Badge>
              {r.swiped && <Badge variant="destructive">a swipe</Badge>}
              <span className="flex items-center gap-1 text-muted-foreground">
                {r.passed && <Check className="size-3.5 text-foreground" aria-label="Passed" />}
                {r.hold_up}
              </span>
              {r.round === best && <Badge variant="secondary">kept</Badge>}
            </li>
          ))}
        </ul>
      )}
      {viewers.length > 0 && (
        <ul className="space-y-2">
          {viewers.map((v, i) => (
            <li key={i} className="text-sm">
              <span className="font-medium">Viewer {i + 1}: {v.score}/10</span>
              {v.swiped_at != null && <span className="text-destructive"> · swiped at {v.swiped_at} s</span>}
              <p>Remembers: {v.remember}</p>
              <p>Would send to: {v.send_to}</p>
              <p className="text-muted-foreground">Biggest fix: {v.biggest_fix}</p>
            </li>
          ))}
        </ul>
      )}
      {(vs_winner || hold_up || fixes.length > 0) && (
        <div className="space-y-1">
          <h4 className="text-xs font-medium text-muted-foreground">Next to the winning reel</h4>
          {vs_winner && <p className="text-sm">{vs_winner}</p>}
          {hold_up && <p className="text-sm text-muted-foreground">{hold_up}</p>}
          {fixes.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-4 text-sm">
              {fixes.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      <Rating storyId={storyId} ratings={ratings} />
    </section>
  );
}
