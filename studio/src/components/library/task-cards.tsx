import { isActiveTask, isDrawingTask, useTasks } from "@/features/tasks/hooks";
import { kindConfig } from "@/features/library/kinds";
import { useDismissedTasks } from "@/stores/tasks";
import { TaskCard } from "./task-card";

/** Drawings that are queued, running, or failed (and not dismissed); the start of the cast grid. */
export function useVisibleTasks() {
  const { data } = useTasks();
  const dismissed = useDismissedTasks((s) => s.dismissed);
  return (data ?? []).filter((t) => isDrawingTask(t) && (isActiveTask(t) || (t.status === "failed" && !dismissed.includes(t.id))));
}

export function TaskCards({ tasks }: { tasks: ReturnType<typeof useVisibleTasks> }) {
  const dismiss = useDismissedTasks((s) => s.dismiss);
  const aspect = kindConfig("cast").previewAspect;
  return (
    <>
      {tasks.map((t) => (
        <TaskCard key={t.id} task={t} aspect={aspect} onDismiss={dismiss} />
      ))}
    </>
  );
}
