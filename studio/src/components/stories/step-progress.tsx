import { Spinner } from "@/components/ui/spinner";
import { useTasks } from "@/features/tasks/hooks";
import { useNow } from "@/hooks/use-now";
import { formatElapsed } from "@/lib/format";
import type { StepState } from "@/lib/api/types";

/** The running step: what it is doing now and for how long. */
export function StepProgress({ step }: { step: StepState }) {
  const { data } = useTasks();
  const task = step.task_id ? data?.find((t) => t.id === step.task_id) : undefined;
  const now = useNow(true);
  const since = task?.created_at ?? step.updated_at;
  const elapsed = since ? now - new Date(since).getTime() : 0;

  return (
    <div className="flex items-start gap-4 rounded-xl border bg-muted/40 p-4">
      <Spinner className="mt-0.5 size-5" />
      <div className="min-w-0 space-y-1">
        <p className="font-medium">{task?.step || "Starting…"}</p>
        <p className="text-sm text-muted-foreground tabular-nums">Running for {formatElapsed(elapsed)}</p>
        <p className="text-sm text-muted-foreground">You can leave this page; we’ll let you know when it’s done.</p>
      </div>
    </div>
  );
}
