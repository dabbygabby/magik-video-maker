import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { CheckStatus, RetentionCheck } from "@/lib/api/types";
import { ClampedText } from "./clamped-text";

const STATUS_ICON: Record<CheckStatus, React.ReactNode> = {
  pass: <CircleCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Passes" />,
  warn: <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-500" aria-label="Close to the limit" />,
  fail: <CircleX className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Fails" />,
};

export const isPlaybookCheck = (c: RetentionCheck) => c.id.startsWith("playbook-");

/** A titled block of checks, hidden when there are none (the playbook's numbers on Retention, Storyboard, Animation). */
export function CheckSection({ title, checks }: { title: string; checks: RetentionCheck[] }) {
  if (checks.length === 0) return null;
  return (
    <section className="space-y-2">
      <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h4>
      <CheckList checks={checks} />
    </section>
  );
}

/** A list of checks (the Retention step's rules, the playbook's numbers) with a status icon each. */
export function CheckList({ checks }: { checks: RetentionCheck[] }) {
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
