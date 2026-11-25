import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/router";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { ChannelCreate, ChannelInput, Story } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

const onError = (err: Error) => toast.error(err.message);

export const useChannels = () => useQuery({ queryKey: queryKeys.channels.list(), queryFn: api.channels });
export const useChannelOptions = () => useQuery({ queryKey: queryKeys.channels.options(), queryFn: api.channelOptions });
export const useChannel = (id: string) =>
  useQuery({ queryKey: queryKeys.channels.detail(id), queryFn: () => api.channel(id), enabled: !!id, retry: false });

export function useCreateChannel() {
  const router = useRouter();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ChannelCreate) => api.createChannel(body),
    onSuccess: (channel) => {
      qc.invalidateQueries({ queryKey: queryKeys.channels.all });
      toast.success("Channel created");
      router.push(`/channels/${channel.id}`);
    },
    onError,
  });
}

export function useUpdateChannel(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ChannelInput) => api.updateChannel(id, body),
    onSuccess: (channel) => {
      qc.setQueryData(queryKeys.channels.detail(id), channel);
      qc.invalidateQueries({ queryKey: queryKeys.channels.all });
      qc.invalidateQueries({ queryKey: queryKeys.stories.all });
      toast.success("Channel saved");
    },
    onError,
  });
}

/** Errors are left to the caller so the dialog can show the server's reason. */
export function useDeleteChannel() {
  const router = useRouter();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteChannel(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.channels.all });
      toast.success("Channel deleted");
      router.push("/channels");
    },
  });
}

export function useSetStoryChannel(storyId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (channel: string | null) => api.setStoryChannel(storyId, channel),
    onSuccess: (story: Story) => {
      qc.setQueryData(queryKeys.stories.detail(storyId), story);
      qc.invalidateQueries({ queryKey: queryKeys.stories.all });
      qc.invalidateQueries({ queryKey: queryKeys.channels.all });
      toast.success("Channel changed");
    },
    onError,
  });
}
