import { useState } from "react";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { AdviceItem } from "@/components/reel-study/advice-item";
import { ReelLink, percent } from "@/components/reel-study/format";
import { EmptyNote } from "@/components/reel-study/playbook-sections";
import type { StudyPlaybook } from "@/lib/api/types";

const GROUPS: [string, string][] = [
  ["new", "New leads"],
  ["clashes", "Clashes"],
  ["backs", "Backs what we have"],
  ["off_screen", "Off-screen"],
];

export function PlaybookAdvice({ advice }: { advice: StudyPlaybook["advice"] }) {
  const [only, setOnly] = useState<string>("all");
  const items = advice.items.filter((i) => only === "all" || i.status === only);
  if (advice.checked === 0)
    return <EmptyNote title="No creator advice checked yet">Press “Check creator advice” to read what creators teach in the reels.</EmptyNote>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {advice.checked} reels checked · {advice.teaching.length} teach making content · {advice.leads_waiting.length} leads waiting for the next research pass
      </p>
      {advice.teaching.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="text-muted-foreground">Reels that teach:</span>
          {advice.teaching.map((t) => (
            <span key={t.reel}><ReelLink id={t.reel} /> <span className="text-muted-foreground">({percent(t.teaches_p)})</span></span>
          ))}
        </p>
      )}
      <ToggleGroup
        variant="outline"
        value={[only]}
        onValueChange={(v) => setOnly(v[0] ?? "all")}
      >
        <ToggleGroupItem value="all">All ({advice.items.length})</ToggleGroupItem>
        {GROUPS.map(([k, label]) => (
          <ToggleGroupItem key={k} value={k}>
            {label} ({advice.items.filter((i) => i.status === k).length})
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      {GROUPS.filter(([k]) => only === "all" || only === k).map(([k, label]) => {
        const rows = items.filter((i) => i.status === k);
        if (rows.length === 0) return null;
        return (
          <section key={k} className="space-y-2">
            <h2 className="text-base font-semibold">{label}</h2>
            {rows.map((i) => <AdviceItem key={`${i.reel}-${i.id}`} item={i} showReel showVerdict />)}
          </section>
        );
      })}
    </div>
  );
}
