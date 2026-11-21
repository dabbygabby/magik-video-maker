import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type {
  StudyJob,
  StudyJobAction,
  StudyJobDetailsRequest,
  StudyJobRow,
  StudyMetric,
  StudyScriptRequest,
  StudyTaskKind,
} from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";

const ACTIVE_STATUSES = ["queued", "waiting", "running"];

/** True while a job is moving on its own (queued, waiting for its turn, running, or refreshing stats). */
export function isJobActive(job: Pick<StudyJob, "status"> & { refreshing?: boolean } | null | undefined): boolean {
  return !!job && (ACTIVE_STATUSES.includes(job.status) || !!job.refreshing);
}

export function useStudyOverview() {
  return useQuery({ queryKey: queryKeys.study.overview(), queryFn: api.studyOverview });
}

export function useStudyEntries() {
  return useQuery({ queryKey: queryKeys.study.entries(), queryFn: api.studyEntries });
}

export function useStudyEntry(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.entry(id ?? ""),
    queryFn: () => api.studyEntry(id as string),
    enabled: id !== null,
  });
}

export function useStudyReel(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.reel(id ?? ""),
    queryFn: () => api.studyReel(id as string),
    enabled: id !== null,
  });
}

/** A 404 just means "no anatomy yet". */
export function useStudyAnatomy(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.anatomy(id ?? ""),
    queryFn: () => api.studyAnatomy(id as string),
    enabled: id !== null,
    retry: false,
  });
}

/** A 404 just means "no advice yet". */
export function useStudyAdvice(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.advice(id ?? ""),
    queryFn: () => api.studyAdvice(id as string),
    enabled: id !== null,
    retry: false,
  });
}

export function useStudyPerformance(metric: StudyMetric) {
  return useQuery({ queryKey: queryKeys.study.performance(metric), queryFn: () => api.studyPerformance(metric) });
}

/** Polls every 5 s while a research pass, anatomy run or advice run is going. */
export function useStudyPlaybook(format: string | null) {
  return useQuery({
    queryKey: queryKeys.study.playbook(format),
    queryFn: () => api.studyPlaybook(format ?? undefined),
    refetchInterval: (q) => {
      const d = q.state.data;
      return d && (d.research.running || d.anatomy.running || d.advice?.running) ? 5000 : false;
    },
  });
}

export function useStudyWanted() {
  return useQuery({ queryKey: queryKeys.study.wanted(), queryFn: api.studyWanted });
}

export function useStudyJobs() {
  return useQuery({
    queryKey: queryKeys.study.jobs(),
    queryFn: api.studyJobs,
    refetchInterval: (q) => (q.state.data?.some((j: StudyJobRow) => isJobActive(j)) ? 3000 : false),
  });
}

export function useStudyJob(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.job(id ?? ""),
    queryFn: () => api.studyJob(id as string),
    enabled: id !== null,
    refetchInterval: (q) => (isJobActive(q.state.data) ? 2000 : false),
  });
}

export function useStudyQueue() {
  return useQuery({
    queryKey: queryKeys.study.queue(),
    queryFn: api.studyQueue,
    refetchInterval: (q) => (q.state.data?.worker.running ? 3000 : 15000),
  });
}

export function useStudyScripts() {
  return useQuery({ queryKey: queryKeys.study.scripts(), queryFn: api.studyScripts });
}

export function useStudyScript(id: string | null) {
  return useQuery({
    queryKey: queryKeys.study.script(id ?? ""),
    queryFn: () => api.studyScript(id as string),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data?.versions.some((v) => v.status === "writing") ? 3000 : false),
  });
}

const onError = (err: Error) => toast.error(err.message);

export function useStudySync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.studySync(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.study.all });
      toast.success("Refreshed from the reel study");
    },
    onError,
  });
}

export function useStudyStartTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (kind: StudyTaskKind) => api.studyStartTask(kind),
    onSuccess: (_d, kind) => {
      qc.invalidateQueries({ queryKey: [...queryKeys.study.all, "playbook"] });
      toast.success(`Started: ${kind}`);
    },
    onError,
  });
}

export function useStudyJobAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: StudyJobAction }) => api.studyJobAction(id, action),
    onSuccess: (data, { id, action }) => {
      if (action !== "discard") qc.setQueryData(queryKeys.study.job(id), data as StudyJob);
      qc.invalidateQueries({ queryKey: queryKeys.study.jobs() });
      qc.invalidateQueries({ queryKey: queryKeys.study.queue() });
      qc.invalidateQueries({ queryKey: queryKeys.study.overview() });
    },
    onError,
  });
}

export function useStudyJobDetails() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: StudyJobDetailsRequest }) => api.studyJobDetails(id, body),
    onSuccess: (job, { id }) => {
      qc.setQueryData(queryKeys.study.job(id), job);
      qc.invalidateQueries({ queryKey: queryKeys.study.jobs() });
      qc.invalidateQueries({ queryKey: queryKeys.study.overview() });
      qc.invalidateQueries({ queryKey: [...queryKeys.study.all, "reel"] });
      toast.success("Details saved");
    },
    onError,
  });
}

export function useStudyAddLinks() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (links: string) => api.studyAddLinks(links),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: queryKeys.study.jobs() });
      qc.invalidateQueries({ queryKey: queryKeys.study.queue() });
      const skipped = res.skipped.length ? `, skipped ${res.skipped.length}` : "";
      toast.success(`Added ${res.added.length} reel${res.added.length === 1 ? "" : "s"}${skipped}`);
    },
    onError,
  });
}

export function useStudyUpload() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, meta }: { file: File; meta?: { creator?: string; views?: string; format?: string; url?: string } }) =>
      api.studyUpload(file, meta),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.study.jobs() });
      qc.invalidateQueries({ queryKey: queryKeys.study.queue() });
      toast.success("Reel uploaded");
    },
    onError,
  });
}

export function useStudyNewScript() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<StudyScriptRequest> & { material: string }) => api.studyNewScript(body),
    onSuccess: (script) => {
      qc.setQueryData(queryKeys.study.script(script.request.id), script);
      qc.invalidateQueries({ queryKey: queryKeys.study.scripts() });
    },
    onError,
  });
}

export function useStudyNewVersion() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body?: Partial<StudyScriptRequest> }) => api.studyNewVersion(id, body),
    onSuccess: (script, { id }) => {
      qc.setQueryData(queryKeys.study.script(id), script);
      qc.invalidateQueries({ queryKey: queryKeys.study.scripts() });
    },
    onError,
  });
}
