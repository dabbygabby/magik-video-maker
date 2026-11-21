import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { RulesView } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

export function useRules() {
  return useQuery({ queryKey: queryKeys.rules.view(), queryFn: api.rules });
}

/** A step's prompts as the draft would fill them; only fetched while the dialog is open. */
export function useRulePrompt(step: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.rules.prompt(step),
    queryFn: () => api.rulePrompt(step),
    enabled,
    retry: false,
  });
}

/** Every change returns the whole view, which goes straight into the cache. */
function useRulesMutation<V>(mutationFn: (vars: V) => Promise<RulesView>, message: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.rules.view(), data);
      qc.invalidateQueries({ queryKey: [...queryKeys.rules.all, "prompt"] });
      toast.success(message);
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export const useSaveRule = () => useRulesMutation(api.saveRule, "Saved to the draft");
export const useAddRule = () => useRulesMutation(api.addRule, "Rule added to the draft");
export const useRetireRule = () => useRulesMutation(api.retireRule, "Rule retired in the draft");
export const useRestoreRule = () => useRulesMutation(api.restoreRule, "Rule restored in the draft");
export const useDiscardRules = () => useRulesMutation(() => api.discardRules(), "Draft changes discarded");
export const usePublishRules = () => useRulesMutation(api.publishRules, "Version published");
