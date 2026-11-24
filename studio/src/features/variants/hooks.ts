import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { RenderVideoRequest, VariantsView } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

const busy = (v: VariantsView | undefined) =>
  !!v?.parts.some(
    (p) =>
      p.main.render?.status === "rendering" ||
      p.variants.some((x) => x.status === "making" || x.render?.status === "rendering"),
  );

/** The hook versions of each part and their renders; polls every 3 s while one is being made or rendered. */
export function useVariants(storyId: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.stories.variants(storyId),
    queryFn: () => api.variants(storyId),
    enabled,
    retry: false,
    refetchInterval: (q) => (busy(q.state.data) ? 3000 : false),
  });
}

function useRefresh(storyId: string) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: queryKeys.stories.variants(storyId) });
    qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
  };
}

const onError = (err: Error) => toast.error(err.message);

export function useMakeVariant(storyId: string) {
  const refresh = useRefresh(storyId);
  return useMutation({
    mutationFn: (v: { part: number; index: number }) => api.makeVariant(storyId, v.part, v.index),
    onSuccess: () => {
      refresh();
      toast.success("Making this version");
    },
    onError,
  });
}

export function useRenderVideo(storyId: string) {
  const refresh = useRefresh(storyId);
  return useMutation({
    mutationFn: (body: RenderVideoRequest) => api.renderVideo(storyId, body),
    onSuccess: () => {
      refresh();
      toast.success("Rendering the video");
    },
    onError,
  });
}
