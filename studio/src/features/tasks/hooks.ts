import { useEffect, useRef } from "react";
import { useRouter } from "next/router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { itemHref } from "@/features/library/navigation";
import { storyHref } from "@/features/stories/steps";
import { api } from "@/lib/api/client";
import type { Task, TaskStatus } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

const isActiveStatus = (s: TaskStatus) => s === "queued" || s === "running";
export const isActiveTask = (t: Task) => isActiveStatus(t.status);
/** Character drawings (the cast page and sidebar show only these; story steps live in the story). */
export const isDrawingTask = (t: Task) => t.action === "draw_character" || t.action === "redraw_character";

export const isLookTask = (t: Task) => t.action === "make_look" || t.action === "recreate_look" || t.action === "trace_look";

/** "Drawing Riya" -> "Riya" */
const subject = (t: Task) => t.label.replace(/^(re)?drawing\s+/i, "");

/** The running task of one look (every look task's label carries the look's name; another look's run is not ours). */
export function useLookTask(name: string): Task | undefined {
  const { data } = useTasks();
  return data?.find((t) => isLookTask(t) && isActiveTask(t) && t.label.toLowerCase().includes(name.toLowerCase()));
}

/** All tasks, newest first; polls every 2 s while any is queued/running. */
export function useTasks() {
  return useQuery({
    queryKey: queryKeys.tasks.all,
    queryFn: api.tasks,
    refetchInterval: (q) => (q.state.data?.some(isActiveTask) ? 2000 : false),
  });
}

export function useActiveTaskCount(): number {
  const { data } = useTasks();
  return data?.filter((t) => isDrawingTask(t) && isActiveTask(t)).length ?? 0;
}

// a finished task took minutes; its toast waits until the creator closes it (or clicks Open)
const STICKY = { duration: Infinity, closeButton: true } as const;

/** Mount once (app shell): toasts when a task finishes or fails, and refreshes the library. */
export function useTaskNotifications() {
  const { data } = useTasks();
  const qc = useQueryClient();
  const router = useRouter();
  const seen = useRef<Map<string, TaskStatus> | null>(null);

  useEffect(() => {
    if (!data) return;
    const before = seen.current;
    seen.current = new Map(data.map((t) => [t.id, t.status]));
    if (!before) return; // first load: don't announce old tasks
    for (const t of data) {
      if (!isActiveStatus(before.get(t.id) ?? "queued")) continue;
      const result = t.result;
      if (t.status === "done" && result?.kind === "story") {
        qc.invalidateQueries({ queryKey: queryKeys.stories.all });
        // the drawing steps add the story's drawings to the library (and record where library items are used)
        if (result.step === "cast" || result.step === "kit") qc.invalidateQueries({ queryKey: queryKeys.library.all });
        toast.success(`${t.label} is ready`, {
          ...STICKY,
          action: { label: "Open", onClick: () => router.push(storyHref(result.id, result.step)) },
        });
      } else if (t.status === "done" && result?.kind === "playbook") {
        qc.invalidateQueries({ queryKey: queryKeys.playbook.all });
        toast.success(`${t.label} is ready`, {
          ...STICKY,
          action: { label: "Open", onClick: () => router.push("/script-improvements") },
        });
      } else if (t.status === "done") {
        qc.invalidateQueries({ queryKey: queryKeys.library.all });
        toast.success(`${subject(t)} is ready`, {
          ...STICKY,
          action: result && result.kind !== "story" && result.kind !== "playbook" ? { label: "Open", onClick: () => router.push(itemHref(result.kind, result.id)) } : undefined,
        });
      } else if (t.status === "failed") {
        if (!isDrawingTask(t)) qc.invalidateQueries({ queryKey: queryKeys.stories.all });
        if (t.action === "playbook_marks" || t.action === "playbook_trial") qc.invalidateQueries({ queryKey: queryKeys.playbook.all });
        toast.error(`${t.label} failed${t.error ? `: ${t.error}` : ""}`, STICKY);
      }
    }
  }, [data, qc, router]);
}
