import { TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useNow } from "@/hooks/use-now";
import { formatElapsed } from "@/lib/format";
import type { Task } from "@/lib/api/types";
import { MediaFrame } from "./media-frame";

interface Props {
  task: Task;
  aspect: React.ComponentProps<typeof MediaFrame>["aspect"];
  onDismiss: (id: string) => void;
}

/** A drawing in progress (or failed), shaped like an ItemCard. */
export function TaskCard({ task, aspect, onDismiss }: Props) {
  const failed = task.status === "failed";
  const now = useNow(!failed);
  const end = task.finished_at ? new Date(task.finished_at).getTime() : now;
  const elapsed = end - new Date(task.created_at).getTime();

  return (
    <Card className="gap-3 p-3">
      <MediaFrame src={null} alt={task.label} aspect={aspect}>
        <div className="flex flex-col items-center gap-2 px-4 text-center text-sm text-muted-foreground">
          {failed ? <TriangleAlert className="size-5 text-destructive/70" /> : <Spinner className="size-5" />}
          <span>{failed ? "Drawing failed" : task.step || "Queued"}</span>
        </div>
      </MediaFrame>
      <div className="min-w-0 space-y-0.5">
        <div className="flex items-baseline justify-between gap-2">
          <span className="truncate font-medium">{task.label}</span>
          <span className="text-xs text-muted-foreground tabular-nums">{formatElapsed(elapsed)}</span>
        </div>
        {failed && task.error && <p className="line-clamp-3 text-xs text-destructive/80">{task.error}</p>}
      </div>
      {failed && (
        <Button variant="outline" size="xs" onClick={() => onDismiss(task.id)}>
          Dismiss
        </Button>
      )}
    </Card>
  );
}
