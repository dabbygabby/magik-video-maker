import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { AddSoundRequest, AddVoiceRequest, DrawCharacterRequest, ItemPatch, LibraryKind, LookImage, NewLookRequest, RecreateLookRequest, RedoLookRequest, RedrawCharacterRequest, VoiceSampleRequest } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";
import { useAudioStore } from "@/stores/audio";
import { useItemRouter } from "./navigation";

type Key = readonly unknown[];

/** Mutation that refreshes the library (plus any `also` keys), toasts a confirmation, and toasts errors. */
function useLibraryMutation<V, R>(
  mutationFn: (vars: V) => Promise<R>,
  message: (result: R, vars: V) => string,
  { also = [], onDone }: { also?: Key[]; onDone?: (result: R) => void } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (result, vars) => {
      qc.invalidateQueries({ queryKey: queryKeys.library.all });
      also.forEach((queryKey) => qc.invalidateQueries({ queryKey }));
      toast.success(message(result, vars));
      onDone?.(result);
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

function patchMessage(patch: ItemPatch): string {
  if (patch.retired === true) return "Retired";
  if (patch.retired === false) return "Restored";
  return "Saved";
}

export function usePatchItem(kind: LibraryKind) {
  return useLibraryMutation(
    ({ id, patch }: { id: string; patch: ItemPatch }) => api.patchItem(kind, id, patch),
    (_item, { patch }) => patchMessage(patch),
  );
}

export function useDrawCharacter() {
  return useLibraryMutation((body: DrawCharacterRequest) => api.drawCharacter(body), (task) => `${task.label}…`, {
    also: [queryKeys.tasks.all],
  });
}

export function useRedrawCharacter() {
  return useLibraryMutation(
    ({ id, ...body }: RedrawCharacterRequest & { id: string }) => api.redrawCharacter(id, body),
    (task) => `${task.label}…`,
    { also: [queryKeys.tasks.all] },
  );
}

export function useCreateLook() {
  return useLibraryMutation((body: NewLookRequest) => api.createLook(body), (task) => `${task.label}…`, {
    also: [queryKeys.tasks.all],
  });
}

export function useRedoLook() {
  return useLibraryMutation(
    ({ id, ...body }: RedoLookRequest & { id: string }) => api.redoLook(id, body),
    (task) => `${task.label}…`,
    { also: [queryKeys.tasks.all] },
  );
}

export function useLookRecreation(id: string, enabled: boolean, running = false) {
  return useQuery({
    queryKey: queryKeys.library.recreation(id),
    queryFn: () => api.getLookRecreation(id),
    enabled,
    refetchInterval: running ? 4000 : false, // rounds appear one by one while the task runs
  });
}

export function useRecreateLook() {
  return useLibraryMutation(
    ({ id, ...body }: RecreateLookRequest & { id: string }) => api.recreateLook(id, body),
    (task) => `${task.label}…`,
    { also: [queryKeys.tasks.all] },
  );
}

export function useApproveRecreation() {
  return useLibraryMutation(
    ({ id, round }: { id: string; round: number }) => api.approveRecreation(id, { round }),
    (_r, { round }) => `Round ${round} approved`,
  );
}

export function useLookTrace(id: string, enabled: boolean, running = false) {
  return useQuery({
    queryKey: queryKeys.library.trace(id),
    queryFn: () => api.getLookTrace(id),
    enabled,
    refetchInterval: running ? 4000 : false, // drawings appear one by one while the task runs
  });
}

export function useLookSource(id: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.library.source(id), queryFn: () => api.lookSource(id), enabled });
}

export function useSetLookFrames(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (picked: string[]) => api.setLookFrames(id, picked),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
      qc.invalidateQueries({ queryKey: queryKeys.library.source(id) });
      toast.success("Redoing the look with these frames");
    },
    onError: (err: Error) => toast.error(err.message),
  });
}

export function useTraceLook() {
  return useLibraryMutation(
    ({ id, fresh }: { id: string; fresh: boolean }) => api.traceLook(id, { fresh }),
    (task) => `${task.label}…`,
    { also: [queryKeys.tasks.all] },
  );
}

export function useAddLookRefs() {
  return useLibraryMutation(
    ({ id, images }: { id: string; images: LookImage[] }) => api.addLookRefs(id, { images }),
    (task) => `${task.label}…`,
    { also: [queryKeys.tasks.all] },
  );
}

export function useSetLookTraceCast() {
  return useLibraryMutation(
    ({ id, enabled }: { id: string; enabled: boolean }) => api.setLookTraceCast(id, { enabled }),
    (_trace, { enabled }) => (enabled ? "Story characters will be built from these drawings" : "Story characters will be drawn as before"),
  );
}

export function useApproveLookTrace() {
  return useLibraryMutation((id: string) => api.approveLookTrace(id), () => "Traced parts approved");
}

export function useApproveLook() {
  return useLibraryMutation((id: string) => api.approveLook(id), (item) => `${item.name} is ready to use in stories`);
}

export function useDeleteLook({ onDone }: { onDone?: () => void } = {}) {
  return useLibraryMutation((id: string) => api.deleteLook(id), () => "Draft deleted", { onDone });
}

export function useAddVoice() {
  const { open } = useItemRouter("voices");
  return useLibraryMutation((body: AddVoiceRequest) => api.addVoice(body), (item) => `${item.name} added`, {
    onDone: (item) => open(item.id),
  });
}

export function useVoiceSample() {
  return useLibraryMutation(
    ({ id, ...body }: VoiceSampleRequest & { id: string }) => api.voiceSample(id, body),
    () => "New sample ready",
    {
      onDone: (item) => {
        if (!item.audio) return;
        const { stop, toggle } = useAudioStore.getState();
        stop();
        toggle(item.audio);
      },
    },
  );
}

export function useAddSound() {
  return useLibraryMutation((body: AddSoundRequest) => api.addSound(body), () => "Added to sounds", {
    also: [queryKeys.freesound.all],
  });
}

export function useFreesoundSearch(q: string, page: number) {
  const query = q.trim();
  return useQuery({
    queryKey: queryKeys.freesound.search(query, page),
    queryFn: () => api.freesoundSearch(query, page),
    enabled: query.length >= 2,
    placeholderData: keepPreviousData,
  });
}
