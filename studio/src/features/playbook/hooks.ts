import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { PlaybookTrialRequest, PublishPlaybookRequest, ScriptImprovements, SetPlaybookItemRequest } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

/** The reviewed playbook draft; polls every 3 s while a playbook task runs. */
export function useScriptImprovements() {
  return useQuery({
    queryKey: queryKeys.playbook.improvements(),
    queryFn: api.scriptImprovements,
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
}

export function useTrial(id: string | null) {
  return useQuery({
    queryKey: queryKeys.playbook.trial(id ?? ""),
    queryFn: () => api.playbookTrial(id as string),
    enabled: id !== null,
    retry: false,
  });
}

export function usePlaybookVersion(n: number | null) {
  return useQuery({
    queryKey: queryKeys.playbook.version(n ?? 0),
    queryFn: () => api.playbookVersion(n as number),
    enabled: n !== null,
    retry: false,
  });
}

/** Mutations that return the new draft write it straight into the query cache. */
function useDraftMutation<V>(mutationFn: (vars: V) => Promise<ScriptImprovements>, message?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.playbook.improvements(), data);
      if (message) toast.success(message);
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export function useRefreshImprovements() {
  return useDraftMutation(() => api.refreshImprovements(), "Refreshed from the reel study");
}

export function useSetPlaybookItem() {
  return useDraftMutation(({ id, ...body }: SetPlaybookItemRequest & { id: string }) => api.setPlaybookItem(id, body));
}

export function usePublishPlaybook() {
  return useDraftMutation((body: PublishPlaybookRequest) => api.publishPlaybook(body), "Version published");
}

export function useSuggestMarks() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.suggestMarks(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.playbook.improvements() });
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export function useStartTrial() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PlaybookTrialRequest) => api.startTrial(body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.playbook.improvements() });
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: (err: Error) => toast.error(err.message),
  });
}
