import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { request } from "@/lib/api/client";
import type { Task } from "@/lib/api/types";
import { useTasks } from "@/features/tasks/hooks";
import type { IdeaEdits, PlanList, PlanIdea, ViewerStory } from "./types";

const base = (cid: string) => `/api/channels/${encodeURIComponent(cid)}`;
const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});
const keys = {
  all: ["plans"] as const,
  list: (cid: string) => ["plans", "list", cid] as const,
  viewers: (cid: string) => ["plans", "viewers", cid] as const,
};
const onError = (err: Error) => toast.error(err.message);

export const usePlans = (cid: string) =>
  useQuery({ queryKey: keys.list(cid), queryFn: () => request<PlanList>(`${base(cid)}/plans`), enabled: !!cid });

export const useViewerStories = (cid: string) =>
  useQuery({ queryKey: keys.viewers(cid), queryFn: () => request<ViewerStory[]>(`${base(cid)}/viewer-stories`), enabled: !!cid });

/** The running plan task of one channel (its label is "Weekly plan · <name>[ · idea n]"). */
export function usePlanTask(channelName: string): Task | undefined {
  const { data } = useTasks();
  return data?.find(
    (t) => String(t.action).startsWith("weekly_plan") && (t.status === "queued" || t.status === "running") && t.label.includes(channelName),
  );
}

export function useMakePlan(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<Task>(`${base(cid)}/plans`, post({})),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tasks"] }),
    onError,
  });
}

export function useApproveIdea(cid: string, week: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ n, edits }: { n: number; edits?: IdeaEdits }) =>
      request<{ story_id: string }>(`${base(cid)}/plans/${week}/ideas/${n}/approve`, post(edits ?? {})),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.all });
      qc.invalidateQueries({ queryKey: ["stories"] });
      toast.success("Story created, ready to make");
    },
    onError,
  });
}

export function useRejectIdea(cid: string, week: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (n: number) => request<PlanIdea>(`${base(cid)}/plans/${week}/ideas/${n}/reject`, post()),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all }),
    onError,
  });
}

export function useReplaceIdea(cid: string, week: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (n: number) => request<Task>(`${base(cid)}/plans/${week}/ideas/${n}/replace`, post()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tasks"] }),
    onError,
  });
}

export function useAddViewerStory(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => request<ViewerStory>(`${base(cid)}/viewer-stories`, post({ text })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.viewers(cid) });
      toast.success("Viewer story added");
    },
    onError,
  });
}
