import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { request } from "@/lib/api/client";
import { queryKeys } from "@/lib/query/keys";
import type {
  CommentsFile,
  FinderApproveResult,
  FinderCandidates,
  FinderChannel,
  FinderRunStatus,
} from "@/features/reel-study/finder-types";

const BASE = "/api/reel-study";
const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const finderKeys = {
  all: ["study", "finder"] as const,
  channels: () => [...finderKeys.all, "channels"] as const,
  candidates: (cid: string) => [...finderKeys.all, "candidates", cid] as const,
  comments: (cid: string, id: string) => [...finderKeys.all, "comments", cid, id] as const,
  reelComments: (reelId: string) => [...finderKeys.all, "reel-comments", reelId] as const,
};

const enc = encodeURIComponent;

export function useFinderChannels() {
  return useQuery({
    queryKey: finderKeys.channels(),
    queryFn: () => request<FinderChannel[]>(`${BASE}/finder/channels`),
    refetchInterval: (q) => (q.state.data?.some((c) => c.run?.state === "running") ? 4000 : false),
  });
}

/** Polls every 4 s while a run is going or any candidate's comments are being read. */
export function useFinderCandidates(cid: string | null) {
  return useQuery({
    queryKey: finderKeys.candidates(cid ?? ""),
    queryFn: () => request<FinderCandidates>(`${BASE}/finder/${enc(cid as string)}`),
    enabled: cid !== null,
    refetchInterval: (q) => {
      const d = q.state.data;
      if (!d) return false;
      return d.channel.run?.state === "running" || d.candidates.some((c) => c.comments_state === "fetching")
        ? 4000
        : false;
    },
  });
}

function useRefreshFinder() {
  const qc = useQueryClient();
  return (alsoStudy = false) => {
    qc.invalidateQueries({ queryKey: finderKeys.all });
    if (alsoStudy) qc.invalidateQueries({ queryKey: queryKeys.study.all });
  };
}

export function useFinderRun(cid: string) {
  const refresh = useRefreshFinder();
  return useMutation({
    mutationFn: () => request<FinderRunStatus>(`${BASE}/finder/${enc(cid)}/run`, post()),
    onSuccess: () => {
      toast.success("Looking for reels");
      refresh();
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useFinderApprove(cid: string) {
  const refresh = useRefreshFinder();
  return useMutation({
    mutationFn: (ids: string[]) => request<FinderApproveResult>(`${BASE}/finder/${enc(cid)}/approve`, post({ ids })),
    onSuccess: (r) => {
      toast.success(`Approved ${r.approved.length}; they join the study queue`);
      for (const s of r.skipped) toast.warning(`${s.id}: ${s.why}`);
      refresh(true);
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useFinderReject(cid: string) {
  const refresh = useRefreshFinder();
  return useMutation({
    mutationFn: (v: { ids: string[]; undo?: boolean }) =>
      request<{ changed: string[] }>(`${BASE}/finder/${enc(cid)}/reject`, post({ ids: v.ids, undo: !!v.undo })),
    onSuccess: () => refresh(),
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useFetchCandidateComments(cid: string) {
  const refresh = useRefreshFinder();
  return useMutation({
    mutationFn: (id: string) =>
      request<{ state: string }>(`${BASE}/finder/${enc(cid)}/comments/${enc(id)}`, post()),
    onSuccess: () => refresh(),
    onError: (e: Error) => toast.error(e.message),
  });
}

/** A 404 just means no comments yet. */
export function useCandidateComments(cid: string, id: string, enabled: boolean) {
  return useQuery({
    queryKey: finderKeys.comments(cid, id),
    queryFn: () => request<CommentsFile>(`${BASE}/finder/${enc(cid)}/comments/${enc(id)}`),
    enabled,
    retry: false,
  });
}

/** A 404 just means this reel has no comments file. */
export function useReelComments(reelId: string | null) {
  return useQuery({
    queryKey: finderKeys.reelComments(reelId ?? ""),
    queryFn: () => request<CommentsFile>(`${BASE}/reels/${enc(reelId as string)}/comments`),
    enabled: reelId !== null,
    retry: false,
  });
}
