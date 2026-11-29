import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { request } from "@/lib/api/client";
import type { Task } from "@/lib/api/types";
import { isMaking, type NewWaveBody, type WaveDetail, type WaveSummary } from "./types";

const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});
const onError = (err: Error) => toast.error(err.message);
const BUSY = ["reading", "planning", "writing"];

export const useWaves = (channel?: string) =>
  useQuery({
    queryKey: ["waves", "list", channel ?? ""],
    queryFn: () => request<WaveSummary[]>(`/api/waves${channel ? `?channel=${encodeURIComponent(channel)}` : ""}`),
  });

export const useWave = (id: string) =>
  useQuery({
    queryKey: ["waves", "one", id],
    queryFn: () => request<WaveDetail>(`/api/waves/${encodeURIComponent(id)}`),
    enabled: !!id,
    refetchInterval: (q) => {
      const d = q.state.data;
      return d && (BUSY.includes(d.status) || isMaking(d.angles ?? [])) ? 5000 : false;
    },
  });

export function useNewWave() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NewWaveBody) => request<{ wave: WaveDetail; task: Task }>("/api/waves", post(body)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["waves"] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
    onError,
  });
}

export function useDecideAngle(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ n, decision }: { n: number; decision: "approve" | "reject" }) =>
      request<WaveDetail>(`/api/waves/${encodeURIComponent(id)}/angles/${n}/${decision}`, post({})),
    onSuccess: (wave, { decision }) => {
      qc.setQueryData(["waves", "one", id], wave);
      qc.invalidateQueries({ queryKey: ["waves", "list"] });
      qc.invalidateQueries({ queryKey: ["stories"] });
      toast.success(decision === "approve" ? "Script approved: it will be made after the ones before it" : "Script rejected");
    },
    onError,
  });
}
