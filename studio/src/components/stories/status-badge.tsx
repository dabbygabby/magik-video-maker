import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { STATUSES } from "@/features/stories/steps";
import type { StepStatus } from "@/lib/api/types";
import { cn } from "cn";

/** Icon for a step status (a spinner while it runs). */
export function StatusIcon({ status, className }: { status: StepStatus; className?: string }) {
  if (status === "running") return <Spinner className={cn("size-4", className)} />;
  const Icon = STATUSES[status].icon;
  return <Icon className={cn("size-4", className)} />;
}

export function StatusBadge({ status }: { status: StepStatus }) {
  const { label, variant, className } = STATUSES[status];
  return (
    <Badge variant={variant} className={className}>
      <StatusIcon status={status} />
      {label}
    </Badge>
  );
}
