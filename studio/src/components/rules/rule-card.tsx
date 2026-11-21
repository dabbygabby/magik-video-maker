import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ClampedText } from "@/components/stories/clamped-text";
import { useRetireRule, useRestoreRule } from "@/features/rules/hooks";
import { cn } from "cn";
import type { RuleCheck, RuleSetting, RuleSource, RuleView } from "@/lib/api/types";

export const SOURCE_LABELS: Record<RuleSource, string> = {
  creator: "Your decision",
  channel_data: "Your channel’s numbers",
  research: "Research report",
  reel_study: "Reel study",
};

const settingValue = (s: RuleSetting) =>
  `${typeof s.value === "boolean" ? (s.value ? "Yes" : "No") : s.value}${s.unit ? ` ${s.unit}` : ""}`;

function checkLine(c: RuleCheck) {
  const params = Object.entries(c.params)
    .filter(([, v]) => typeof v === "number")
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`);
  return [
    `Check ${c.id}: ${c.kind}`,
    c.broken === "fail" ? "fails" : "warns",
    `${c.confidence} confidence`,
    ...params,
  ].join(" · ");
}

interface Props {
  rule: RuleView;
  onEdit: (rule: RuleView) => void;
  /** Show only the placement text of this section (a rule can sit in several). */
  section?: string;
}

/** One rule, wherever it is listed: what it says, its numbers, its check, and edit / retire. */
export function RuleCard({ rule, onEdit, section }: Props) {
  const retire = useRetireRule();
  const restore = useRestoreRule();
  const retired = rule.status === "retired";
  const placements = section ? rule.placements.filter((p) => p.section === section) : rule.placements;
  return (
    <Card size="sm" className={cn(retired && "opacity-60")}>
      <CardContent className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold">{rule.title}</span>
          <Badge variant="outline">{SOURCE_LABELS[rule.source]}</Badge>
          {(rule.state === "new" || rule.state === "edited") && (
            <Badge variant="secondary">{rule.state === "new" ? "New" : "Edited"}</Badge>
          )}
          {retired && <Badge variant="secondary">Retired</Badge>}
          <div className="ml-auto flex gap-2">
            <Button variant="outline" size="sm" onClick={() => onEdit(rule)}>Edit</Button>
            {retired ? (
              <Button size="sm" disabled={restore.isPending} onClick={() => restore.mutate(rule.id)}>Restore</Button>
            ) : (
              <Button variant="outline" size="sm" disabled={retire.isPending} onClick={() => retire.mutate(rule.id)}>Retire</Button>
            )}
          </div>
        </div>
        {placements.map((p) => (
          <ClampedText key={p.section + p.order} text={p.text} lines={4} className="text-sm whitespace-pre-wrap" />
        ))}
        {rule.settings.length > 0 && (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {rule.settings.map((s) => (
              <li key={s.key}>
                <span className="text-muted-foreground">{s.label}:</span> {settingValue(s)}
              </li>
            ))}
          </ul>
        )}
        {rule.check && (
          <div className="space-y-0.5 text-sm">
            <p className="text-muted-foreground">{checkLine(rule.check)}</p>
            {rule.check.fix && <p>{rule.check.fix}</p>}
          </div>
        )}
        {rule.evidence && <ClampedText text={rule.evidence} lines={2} className="text-xs text-muted-foreground" />}
      </CardContent>
    </Card>
  );
}
