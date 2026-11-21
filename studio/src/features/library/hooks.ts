import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { LibraryKind } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

export function useLibrarySummary() {
  return useQuery({ queryKey: queryKeys.library.summary(), queryFn: api.librarySummary });
}

export function useLibraryItems(kind: LibraryKind | null, includeRetired = false) {
  return useQuery({
    queryKey: queryKeys.library.items(kind ?? "cast", includeRetired),
    queryFn: () => api.libraryItems(kind as LibraryKind, includeRetired),
    enabled: kind !== null,
  });
}

export function useHarvestLibrary() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.harvestLibrary,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.library.all });
      toast.success("Library refreshed");
    },
    onError: (err: Error) => toast.error(err.message),
  });
}
