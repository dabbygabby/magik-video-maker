import { useState } from "react";
import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useStoryRetention } from "@/features/stories/hooks";
import type { CheckStatus, RetentionCheck, RetentionPart } from "@/lib/api/types";
import { ClampedText } from "./clamped-text";
import { LoadError } from "./load-error";

interface Props {
  storyId: string;
  live: boolean;
  canEdit: boolean;
  onApply?: (ids: string[]) => void;
}

const STATUS_ICON: Record<CheckStatus, React.ReactNode> = {
  pass: <CircleCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Passes" />,
  warn: <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-500" aria-label="Close to the limit" />,
  fail: <CircleX className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Fails" />,
};

const isPlaybook = (c: RetentionCheck) => c.id.startsWith("playbook-");

function CheckList({ checks }: { checks: RetentionCheck[] }) {
  return (
    <ul className="divide-y rounded-xl border">
      {checks.map((c) => (
        <li key={c.id} className="flex items-start gap-3 p-3">
          {STATUS_ICON[c.status]}
          <div className="min-w-0 flex-1 space-y-0.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline">{c.id}</Badge>
              <span className="text-sm font-medium">{c.title}</span>
            </div>
            <p className="text-sm text-muted-foreground">{c.detail}</p>
            <ClampedText text={c.why} lines={2} className="text-xs text-muted-foreground" />
          </div>
        </li>
      ))}
    </ul>
  );
}

function PartChecks({
  part,
  estimated,
  selected,
  toggle,
  canEdit,
}: {
  part: RetentionPart;
  estimated: boolean;
  selected: Set<string>;
  toggle: (id: string) => void;
  canEdit: boolean;
}) {
  const playbookChecks = part.checks.filter(isPlaybook);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="text-base font-medium">{part.title}</h3>
        {part.duration != null && (
          <Badge variant="secondary">
            {estimated ? "≈" : ""}
            {part.duration.toFixed(1)} s{estimated ? " estimated" : ""}
          </Badge>
        )}
      </div>

      <CheckList checks={part.checks.filter((c) => !isPlaybook(c))} />
      {playbookChecks.length > 0 && (
        <section className="space-y-2">
          <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Playbook numbers (advice)</h4>
          <CheckList checks={playbookChecks} />
        </section>
      )}

      <section className="space-y-2">
        <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Suggested rewrites</h4>
        {part.fixes.length === 0 ? (
          <p className="text-sm text-muted-foreground">No rewrites needed</p>
        ) : (
          <ul className="divide-y rounded-xl border">
            {part.fixes.map((f) => (
              <li key={f.id} className="flex items-start gap-3 p-3">
                <Switch
                  size="sm"
                  className="mt-1"
                  aria-label={`Include the ${f.check} rewrite in ${f.scene}`}
                  checked={selected.has(f.id)}
                  disabled={!canEdit}
                  onCheckedChange={() => toggle(f.id)}
                />
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{f.check}</Badge>
                    <span className="text-xs text-muted-foreground">{f.scene} · line {f.line + 1}</span>
                  </div>
                  <p className="text-sm text-muted-foreground line-through">{f.before}</p>
                  <p className="text-sm">{f.hinglish}</p>
                  <ClampedText text={f.why} lines={2} className="text-xs text-muted-foreground" />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

/** The rules version line: which data judged these parts, so a verdict can be traced when the rules change. */
function RulesLine({ version, updated, source, estimated }: { version: number; updated: string; source: string; estimated: boolean }) {
  return (
    <p className="text-xs text-muted-foreground">
      Rules v{version} · updated {updated} · {source}
      {estimated && ". Line times are estimated from the script until the voice exists."}
    </p>
  );
}

/** The retention step's content: each part against the rules, and rewrites you can apply to the script. */
export function RetentionView({ storyId, live, canEdit, onApply }: Props) {
  const retention = useStoryRetention(storyId, true, live);
  const [selected, setSelected] = useState<Set<string>>(new Set()); // fix ids across all parts

  if (retention.isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-48 w-full rounded-xl" />
      </div>
    );
  }
  if (retention.isError) {
    return <LoadError what="the retention check" error={retention.error} onRetry={() => retention.refetch()} retrying={retention.isFetching} />;
  }
  const { checked, parts, estimated, rules_version, rules_updated, rules_source } = retention.data;
  const rules = <RulesLine version={rules_version} updated={rules_updated} source={rules_source} estimated={estimated} />;
  if (!checked || parts.length === 0) {
    return (
      <div className="space-y-1">
        <p className="text-sm text-muted-foreground">Run the check to see how each part does against your retention rules.</p>
        {rules}
      </div>
    );
  }

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const valid = new Set(parts.flatMap((p) => p.fixes.map((f) => f.id)));
  const ids = [...selected].filter((id) => valid.has(id));

  return (
    <Tabs defaultValue={String(parts[0].part)} className="gap-3">
      {rules}
      <TabsList className="h-auto flex-wrap">
        {parts.map((p) => (
          <TabsTrigger key={p.part} value={String(p.part)}>
            {p.checks.some((c) => c.status === "fail") && <TriangleAlert className="text-destructive" aria-label="Has failing checks" />}
            Part {p.part}
          </TabsTrigger>
        ))}
      </TabsList>
      {parts.map((p) => (
        <TabsContent key={p.part} value={String(p.part)} className="pt-3">
          <PartChecks part={p} estimated={estimated} selected={selected} toggle={toggle} canEdit={canEdit} />
        </TabsContent>
      ))}
      <div className="sticky bottom-0 mt-4 flex items-center gap-3 border-t bg-background py-3">
        <Button disabled={ids.length === 0 || !onApply} onClick={() => onApply?.(ids)}>
          Apply {ids.length} rewrite{ids.length === 1 ? "" : "s"} to the script
        </Button>
      </div>
    </Tabs>
  );
}
