import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/router";
import { toast } from "sonner";
import { request } from "@/lib/api/client";
import type { Task } from "@/lib/api/types";
import { useTasks } from "@/features/tasks/hooks";
import type { Template, TemplatePatch } from "./types";

const keys = {
  all: ["templates"] as const,
  list: (channel?: string | null) => ["templates", "list", channel ?? "all"] as const,
  detail: (id: string) => ["templates", "detail", id] as const,
};
const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});
const onError = (err: Error) => toast.error(err.message);

export const useTemplates = (channel?: string | null) =>
  useQuery({
    queryKey: keys.list(channel),
    queryFn: () => request<Template[]>(`/api/templates${channel ? `?channel=${encodeURIComponent(channel)}` : ""}`),
  });

export const useTemplate = (id: string) =>
  useQuery({ queryKey: keys.detail(id), queryFn: () => request<Template>(`/api/templates/${encodeURIComponent(id)}`), enabled: !!id, retry: false });

/** The task with this id, kept fresh by the tasks poll. */
export function useTaskById(id: string | null): Task | undefined {
  const { data } = useTasks();
  return id ? data?.find((t) => t.id === id) : undefined;
}

export function useAddTemplates() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { links: string[]; channels: string[] }) => request<Task>("/api/templates", json("POST", body)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tasks"] }),
    onError,
  });
}

export function useUpdateTemplate(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: TemplatePatch) => request<Template>(`/api/templates/${encodeURIComponent(id)}`, json("PATCH", patch)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.all });
      toast.success("Saved");
    },
    onError,
  });
}

export function useDeleteTemplate(id: string) {
  const qc = useQueryClient();
  const router = useRouter();
  return useMutation({
    mutationFn: () => request<{ ok: boolean }>(`/api/templates/${encodeURIComponent(id)}`, json("DELETE")),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.all });
      router.push("/templates");
    },
    onError,
  });
}

export function useRereadTemplate(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<Task>(`/api/templates/${encodeURIComponent(id)}/reread`, json("POST")),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tasks"] }),
    onError,
  });
}
