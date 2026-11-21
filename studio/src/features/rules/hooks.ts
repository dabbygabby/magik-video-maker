import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { KindFilter, ProposalsView, RulesView } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

export function useRules() {
  return useQuery({ queryKey: queryKeys.rules.view(), queryFn: api.rules });
}

/** A step's prompts as the draft would fill them; only fetched while the dialog is open. */
export function useRulePrompt(step: string, enabled: boolean, kind: KindFilter = {}) {
  return useQuery({
    queryKey: queryKeys.rules.prompt(step, kind),
    queryFn: () => api.rulePrompt(step, kind),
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

const POLL_MS = 3000;

/** The reel study's proposals; polls every 3 s while a check or a trial is running. */
export function useProposals() {
  return useQuery({
    queryKey: queryKeys.rules.proposals(),
    queryFn: api.proposals,
    refetchInterval: (q) => (q.state.data?.running || q.state.data?.trials.some((t) => t.status === "running") ? POLL_MS : false),
  });
}

function useProposalsMutation<V>(mutationFn: (vars: V) => Promise<ProposalsView>, message: string, alsoRules = false) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.rules.proposals(), data);
      if (alsoRules) qc.invalidateQueries({ queryKey: queryKeys.rules.view() });
      toast.success(message);
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export const useRefreshProposals = () => useProposalsMutation(() => api.refreshProposals(), "Checking for new proposals");
export const useApproveProposal = () => useProposalsMutation(api.approveProposal, "Added to the draft rules", true);
export const useRejectProposal = () => useProposalsMutation(api.rejectProposal, "Proposal rejected");
export const useReopenProposal = () => useProposalsMutation(api.reopenProposal, "Proposal brought back");

export function useStartTrial() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.startRuleTrial,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.rules.proposals() });
      toast.success("Trial started");
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export function useTrial(id: string | null) {
  return useQuery({
    queryKey: queryKeys.rules.trial(id ?? ""),
    queryFn: () => api.ruleTrial(id as string),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.status === "running" ? POLL_MS : false),
  });
}
