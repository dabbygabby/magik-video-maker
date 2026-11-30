import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { request } from "@/lib/api/client";
import { queryKeys } from "@/lib/query/keys";
import { isActiveTask, useTasks } from "@/features/tasks/hooks";
import type { Task } from "@/lib/api/types";
import type {
  Board,
  GlobalSettings,
  IgRead,
  MarkPostedBody,
  PostInput,
  RecordingsView,
  ScoreChannel,
  ScoreSettings,
  ScoreSettingsPatch,
  SnippetView,
  StoryPostsView,
} from "@/features/scoreboard/types";

const BASE = "/api/scoreboard";
const enc = encodeURIComponent;
const send = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const scoreKeys = {
  all: ["scoreboard"] as const,
  channels: () => [...scoreKeys.all, "channels"] as const,
  board: (cid: string) => [...scoreKeys.all, "board", cid] as const,
  recordings: () => [...scoreKeys.all, "recordings"] as const,
  global: () => [...scoreKeys.all, "global"] as const,
  read: (cid: string, rid: string) => [...scoreKeys.all, "read", cid, rid] as const,
  storyPosts: (sid: string) => [...scoreKeys.all, "story", sid] as const,
  snippet: (origin: string) => [...scoreKeys.all, "snippet", origin] as const,
};

export const isScoreTask = (t: Task) => (t.action as string).startsWith("scoreboard_");

function useScoreTasks(): Task[] {
  const { data } = useTasks();
  return (data ?? []).filter(isScoreTask);
}

export function useScoreChannels() {
  return useQuery({ queryKey: scoreKeys.channels(), queryFn: () => request<ScoreChannel[]>(`${BASE}/channels`) });
}

export function useBoard(cid: string | null) {
  const busy = useScoreTasks().some(isActiveTask);
  const qc = useQueryClient();
  const was = useRef(false);
  useEffect(() => {
    // a scoreboard task just ended: the numbers may have changed
    if (was.current && !busy) {
      qc.invalidateQueries({ queryKey: scoreKeys.all });
    }
    was.current = busy;
  }, [busy, qc]);
  return useQuery({
    queryKey: scoreKeys.board(cid ?? ""),
    queryFn: () => request<Board>(`${BASE}/${enc(cid as string)}`),
    enabled: cid !== null,
    refetchInterval: busy ? 4000 : false,
  });
}

export function useRecordings() {
  return useQuery({
    queryKey: scoreKeys.recordings(),
    queryFn: () => request<RecordingsView>(`${BASE}/recordings`),
    refetchInterval: (q) => (q.state.data?.files.some((f) => f.status === "reading") ? 3000 : false),
  });
}

export function useGlobalSettings() {
  return useQuery({ queryKey: scoreKeys.global(), queryFn: () => request<GlobalSettings>(`${BASE}/settings`) });
}

const fail = (e: Error) => toast.error(e.message);

export function useSaveGlobalSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<Pick<GlobalSettings, "watch_folder" | "pattern">>) =>
      request<GlobalSettings>(`${BASE}/settings`, send("PUT", patch)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: scoreKeys.global() });
      qc.invalidateQueries({ queryKey: scoreKeys.recordings() });
    },
    onError: fail,
  });
}

export function useSaveScoreSettings(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: ScoreSettingsPatch) => request<ScoreSettings>(`${BASE}/${enc(cid)}/settings`, send("PUT", patch)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: scoreKeys.board(cid) });
      qc.invalidateQueries({ queryKey: scoreKeys.channels() });
    },
    onError: fail,
  });
}

export function useSetBar(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (testStarted: string | null) => request<Board>(`${BASE}/${enc(cid)}/bar`, send("POST", { test_started: testStarted })),
    onSuccess: (board) => {
      qc.setQueryData(scoreKeys.board(cid), board);
      toast.success("The bar is set");
    },
    onError: fail,
  });
}

function useBoardInvalidate(cid: string) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: scoreKeys.board(cid) });
    qc.invalidateQueries({ queryKey: scoreKeys.channels() });
  };
}

export function useCreatePost(cid: string) {
  const done = useBoardInvalidate(cid);
  return useMutation({
    mutationFn: (body: PostInput) => request<unknown>(`${BASE}/${enc(cid)}/posts`, send("POST", body)),
    onSuccess: () => {
      toast.success("Reel added");
      done();
    },
    onError: fail,
  });
}

export function useUpdatePost(cid: string) {
  const done = useBoardInvalidate(cid);
  return useMutation({
    mutationFn: ({ pid, body }: { pid: string; body: PostInput }) =>
      request<unknown>(`${BASE}/${enc(cid)}/posts/${enc(pid)}`, send("PUT", body)),
    onSuccess: done,
    onError: fail,
  });
}

export function useDeletePost(cid: string) {
  const done = useBoardInvalidate(cid);
  return useMutation({
    mutationFn: (pid: string) => request<{ ok: boolean }>(`${BASE}/${enc(cid)}/posts/${enc(pid)}`, send("DELETE")),
    onSuccess: () => {
      toast.success("Reel deleted");
      done();
    },
    onError: fail,
  });
}

export function useIgRead(cid: string, rid: string | null) {
  return useQuery({
    queryKey: scoreKeys.read(cid, rid ?? ""),
    queryFn: () => request<IgRead>(`${BASE}/${enc(cid)}/instagram/${enc(rid as string)}`),
    enabled: rid !== null,
  });
}

export function useAssignReel(cid: string, rid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, post }: { key: string; post: string | null }) =>
      request<IgRead>(`${BASE}/${enc(cid)}/instagram/${enc(rid)}/reels/${enc(key)}/post`, send("POST", { post })),
    onSuccess: (read) => {
      qc.setQueryData(scoreKeys.read(cid, rid), read);
      qc.invalidateQueries({ queryKey: scoreKeys.board(cid) });
    },
    onError: fail,
  });
}

export function useReadRecordings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ paths, channel }: { paths: string[]; channel?: string | null }) =>
      request<Task[]>(`${BASE}/recordings/read`, send("POST", { paths, channel: channel ?? null })),
    onSuccess: (tasks) => {
      toast.success(tasks.length === 1 ? "Reading the recording" : `Reading ${tasks.length} recordings, one at a time`);
      qc.invalidateQueries({ queryKey: scoreKeys.recordings() });
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: fail,
  });
}

export function useIgnoreRecordings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ paths, undo }: { paths: string[]; undo: boolean }) =>
      request<{ ok: boolean }>(`${BASE}/recordings/ignore`, send("POST", { paths, undo })),
    onSuccess: () => qc.invalidateQueries({ queryKey: scoreKeys.recordings() }),
    onError: fail,
  });
}

/** Sends the file as the raw body; XMLHttpRequest so the dialog can show progress. */
export function useUploadRecording() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, channel, onProgress }: { file: File; channel?: string | null; onProgress?: (pct: number) => void }) =>
      new Promise<Task>((resolve, reject) => {
        const q = `filename=${enc(file.name)}${channel ? `&channel=${enc(channel)}` : ""}`;
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${BASE}/recordings/upload?${q}`);
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) onProgress?.(Math.round((e.loaded / e.total) * 100));
        };
        xhr.onerror = () => reject(new Error("The upload failed. Is the studio running?"));
        xhr.onload = () => {
          let body: unknown = null;
          try {
            body = JSON.parse(xhr.responseText);
          } catch {
            /* not JSON */
          }
          if (xhr.status >= 200 && xhr.status < 300) return resolve(body as Task);
          const detail = (body as { detail?: unknown } | null)?.detail;
          reject(new Error(typeof detail === "string" ? detail : `The upload failed (${xhr.status})`));
        };
        xhr.send(file);
      }),
    onSuccess: (_t, v) => {
      toast.success(`Reading ${v.file.name}…`);
      qc.invalidateQueries({ queryKey: scoreKeys.recordings() });
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: fail,
  });
}

export function useRefreshYoutube(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<Task>(`${BASE}/${enc(cid)}/youtube/refresh`, send("POST")),
    onSuccess: () => {
      toast.success("Reading YouTube Studio");
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: fail,
  });
}

export function useSnippet(origin: string | null) {
  return useQuery({
    queryKey: scoreKeys.snippet(origin ?? ""),
    queryFn: () => request<SnippetView>(`${BASE}/youtube/snippet?origin=${enc(origin as string)}`),
    enabled: !!origin,
    staleTime: Infinity,
  });
}

/** The scoreboard tasks (newest first) for dialogs that show a live step. */
export { useScoreTasks };

export function useStoryPosts(sid: string) {
  return useQuery({ queryKey: scoreKeys.storyPosts(sid), queryFn: () => request<StoryPostsView>(`${BASE}/story/${enc(sid)}`) });
}

export function useMarkPosted(sid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: MarkPostedBody) => request<StoryPostsView>(`${BASE}/story/${enc(sid)}/posted`, send("POST", body)),
    onSuccess: (view) => {
      qc.setQueryData(scoreKeys.storyPosts(sid), view);
      qc.invalidateQueries({ queryKey: scoreKeys.all });
      toast.success("Marked posted");
    },
    onError: fail,
  });
}

export function useUnlinkPost(sid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ channel, pid }: { channel: string; pid: string }) =>
      request<unknown>(`${BASE}/${enc(channel)}/posts/${enc(pid)}`, send("PUT", { story: null })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: scoreKeys.storyPosts(sid) });
      qc.invalidateQueries({ queryKey: scoreKeys.all });
    },
    onError: fail,
  });
}

export function useMakeTemplate(cid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pid: string) => request<Task>(`${BASE}/${enc(cid)}/posts/${enc(pid)}/template`, send("POST")),
    onSuccess: () => {
      toast.success("Reading the reel into a template");
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
    },
    onError: fail,
  });
}
