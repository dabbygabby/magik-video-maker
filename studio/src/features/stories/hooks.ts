import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/router";
import { toast } from "sonner";
import { api } from "@/lib/api/client";
import type { CreateStoryRequest, MakeRequest, SetKindRequest, SetReelRequest, StorySourceRequest, DesignVoiceRequest, HookVariantEdit, KeepVoiceRequest, LineEdit, OutlineChoice, RatingRequest, RunStepRequest, TakeChoice, StepItem, StepName, Story, StoryLanguage } from "@/lib/api/types";
import { queryKeys } from "@/lib/query/keys";
import { isPassedOver, nextStep, stepConfig, storyHref } from "./steps";

export function useStories() {
  return useQuery({ queryKey: queryKeys.stories.list(), queryFn: api.stories });
}

const isRunning = (s: Story | undefined) => s?.steps.some((st) => st.status === "running") ?? false;

/** One story; polls every 2 s while any step is running. */
export function useStory(id: string) {
  return useQuery({
    queryKey: queryKeys.stories.detail(id),
    queryFn: () => api.story(id),
    refetchInterval: (q) => (isRunning(q.state.data) ? 2000 : false),
  });
}

export function useStoryBible(id: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.stories.bible(id), queryFn: () => api.storyBible(id), enabled, retry: false });
}

/** The cast and kit drawings; polls while a design step is running so pictures appear as they land. */
export function useStoryDesign(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.design(id),
    queryFn: () => api.storyDesign(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

/** Starts a character's animation test (a background task; the design refetches when it ends). */
export function useCharacterTest(storyId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (characterId: string) => api.testCharacter(storyId, characterId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
      toast.success("Making the animation test");
    },
    onError,
  });
}

export function useStoryOutline(id: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.stories.outline(id), queryFn: () => api.storyOutline(id), enabled, retry: false });
}

export function useChooseOutline(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: OutlineChoice) => api.chooseOutline(id, body),
    onSuccess: () => {
      invalidate();
      toast.success("Outline saved");
    },
    onError,
  });
}

export function useStoryRoom(id: string, enabled = true) {
  return useQuery({ queryKey: queryKeys.stories.room(id), queryFn: () => api.storyRoom(id), enabled, retry: false });
}

export function useChooseTake(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: TakeChoice) => api.chooseTake(id, body),
    onSuccess: () => {
      invalidate();
      toast.success("Take saved");
    },
    onError,
  });
}

export function useRateScript(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: RatingRequest) => api.rateScript(id, body),
    onSuccess: () => {
      invalidate();
      toast.success("Rating saved");
    },
    onError,
  });
}

export function useStoryHooks(id: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.stories.hooks(id), queryFn: () => api.storyHooks(id), enabled, retry: false });
}

export function useSetHookMain(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ part, index }: { part: number; index: number }) => api.setHookMain(id, part, index),
    onSuccess: () => {
      invalidate();
      toast.success("Main hook changed");
    },
    onError,
  });
}

export function useEditHook(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ part, index, body }: { part: number; index: number; body: HookVariantEdit }) => api.editHook(id, part, index, body),
    onSuccess: () => {
      invalidate();
      toast.success("Hook saved");
    },
    onError,
  });
}

export function useStoryScript(id: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.stories.script(id), queryFn: () => api.storyScript(id), enabled, retry: false });
}

/** Who speaks and the narrated parts; works before the voices step has run. Polls while the step runs. */
export function useStoryVoices(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.voices(id),
    queryFn: () => api.storyVoices(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

/** The retention checks and suggested rewrites; polls while the step runs. */
export function useStoryRetention(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.retention(id),
    queryFn: () => api.storyRetention(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

/** The sound picks and mixes; polls while the sound step runs. */
export function useStorySound(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.sound(id),
    queryFn: () => api.storySound(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

/** The shot list of every part; polls while the storyboard step runs. */
export function useStoryStoryboard(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.storyboard(id),
    queryFn: () => api.storyStoryboard(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

/** The animated parts (compositions to play); polls while the animation step runs. */
export function useStoryAnimation(id: string, enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: queryKeys.stories.animation(id),
    queryFn: () => api.storyAnimation(id),
    enabled,
    retry: false,
    refetchInterval: live ? 4000 : false,
  });
}

export function useSources() {
  return useQuery({ queryKey: queryKeys.sources.all, queryFn: api.sources });
}

/** Refresh everything about a story (and the list it appears in). */
function useInvalidateStory() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: queryKeys.stories.all });
    qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
  };
}

const onError = (err: Error) => toast.error(err.message);

export function useCreateStory() {
  const router = useRouter();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateStoryRequest) => api.createStory(body),
    onSuccess: (story) => {
      qc.invalidateQueries({ queryKey: queryKeys.stories.all });
      toast.success("Story created");
      router.push(storyHref(story.id, "bible"));
    },
    onError,
  });
}

export function useSetStoryLanguage(storyId: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (language: StoryLanguage) => api.setStoryLanguage(storyId, { language }),
    onSuccess: (story) => {
      qc.setQueryData(queryKeys.stories.detail(storyId), story);
      invalidate();
      toast.success("Language changed");
    },
  });
}

export function useUploadSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.uploadSource,
    onSuccess: (file) => {
      qc.invalidateQueries({ queryKey: queryKeys.sources.all });
      toast.success(`${file.name} uploaded`);
    },
    onError,
  });
}

interface RunVars extends RunStepRequest {
  step: StepName;
  item?: StepItem;
}

export function useRunStep(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ step, note, item }: RunVars) =>
      api.runStep(id, step, { ...(note ? { note } : {}), ...(item ? { item } : {}) }),
    onSuccess: (_task, { step, item }) => {
      invalidate();
      toast.success(item ? (item.kind === "scene" ? "Revoicing started" : item.kind === "mix" ? "Remix started" : item.kind === "fixes" ? "Applying rewrites" : item.kind === "shot" ? (step === "animate" ? "Reanimating the shot" : "Replanning the shot") : item.kind === "part" ? (step === "animate" ? "Reanimating the part" : "Replanning the part") : "Redraw started") : `${stepConfig(step).label} started`);
    },
    onError,
  });
}

export function useApprove(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (step: StepName) => api.approveStep(id, step),
    onSuccess: (_story, step) => {
      invalidate();
      toast.success(`${stepConfig(step).label} approved`);
    },
    onError,
  });
}

/** Mark an optional step done without running it. */
export function useSkipStep(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (step: StepName) => api.skipStep(id, step),
    onSuccess: (_story, step) => {
      invalidate();
      toast.success(`${stepConfig(step).label} skipped`);
    },
    onError,
  });
}

/** Approve a step, then start the next one (just approves the last step). */
export function useApproveAndContinue(id: string) {
  const router = useRouter();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: async (step: StepName) => {
      const approved = await api.approveStep(id, step);
      let next = nextStep(step, approved);
      // a step that was skipped or is not used (a transcript story has no outline) is passed over
      while (next && isPassedOver(approved.steps.find((s) => s.name === next?.name)?.note)) next = nextStep(next.name, approved);
      if (next && !next.setup) await api.runStep(id, next.name);
      return next;
    },
    onSuccess: (next, step) => {
      invalidate();
      if (next) {
        toast.success(
          next.setup ? `${stepConfig(step).label} approved. ${next.label}: ${next.setup}` : `${stepConfig(step).label} approved. ${next.label} started`,
        );
        router.push(storyHref(id, next.name), undefined, { shallow: true });
      } else {
        toast.success(`${stepConfig(step).label} approved`);
      }
    },
    onError: (err: Error) => {
      invalidate();
      toast.error(err.message);
    },
  });
}

export function useSwapCharacter(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ characterId, libraryId }: { characterId: string; libraryId: string }) =>
      api.swapCharacter(id, characterId, { library_id: libraryId }),
    onSuccess: () => {
      invalidate();
      toast.success("Character swapped");
    },
    onError,
  });
}

export function useEditLine(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: LineEdit) => api.editLine(id, body),
    onSuccess: () => {
      invalidate();
      toast.success("Line saved");
    },
    onError,
  });
}

export function useSetNarrator(id: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (libraryId: string) => api.setNarrator(id, { library_id: libraryId }),
    onSuccess: (voices) => {
      qc.setQueryData(queryKeys.stories.voices(id), voices);
      invalidate();
    },
    onError,
  });
}

/** libraryId null = the narrator reads that character's lines. */
export function useSetCharacterVoice(id: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ characterId, libraryId }: { characterId: string; libraryId: string | null }) =>
      api.setCharacterVoice(id, characterId, { library_id: libraryId }),
    onSuccess: (voices) => {
      qc.setQueryData(queryKeys.stories.voices(id), voices);
      invalidate();
    },
    onError,
  });
}

export function useDesignVoice(id: string) {
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ characterId, ...body }: DesignVoiceRequest & { characterId: string }) => api.designVoice(id, characterId, body),
    onSuccess: () => {
      invalidate(); // starts the task polling
      toast.success("Designing a voice…");
    },
    onError,
  });
}

export function useKeepVoice(id: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ characterId, ...body }: KeepVoiceRequest & { characterId: string }) => api.keepVoice(id, characterId, body),
    onSuccess: (voices) => {
      qc.setQueryData(queryKeys.stories.voices(id), voices);
      invalidate();
      toast.success("Voice kept and assigned");
    },
    onError,
  });
}

/** freesoundId null = no sound in that slot. */
export function useChooseSound(id: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: ({ slotId, freesoundId }: { slotId: string; freesoundId: number | null }) =>
      api.chooseSound(id, slotId, { freesound_id: freesoundId }),
    onSuccess: (sound) => {
      qc.setQueryData(queryKeys.stories.sound(id), sound);
      invalidate();
    },
    onError,
  });
}

export function useSetStoryKind(storyId: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: SetKindRequest) => api.setStoryKind(storyId, body),
    onSuccess: (story) => {
      qc.setQueryData(queryKeys.stories.detail(storyId), story);
      invalidate();
      toast.success("Kind of reel changed");
    },
  });
}

export function useSetStoryLength(storyId: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (length_s: number | null) => api.setStoryLength(storyId, { length_s }),
    onSuccess: (story) => {
      qc.setQueryData(queryKeys.stories.detail(storyId), story);
      invalidate();
      toast.success("Length changed");
    },
  });
}

export function useSetStoryReel(storyId: string) {
  const qc = useQueryClient();
  const invalidate = useInvalidateStory();
  return useMutation({
    mutationFn: (body: SetReelRequest) => api.setStoryReel(storyId, body),
    onSuccess: (story) => {
      qc.setQueryData(queryKeys.stories.detail(storyId), story);
      invalidate();
      toast.success("Goal, asks and pace saved");
    },
  });
}

/** Claude reads the chosen source and suggests a format; failure is silent (the form just keeps its choice). */
export function useSuggestKind() {
  return useMutation({ mutationFn: (source: StorySourceRequest) => api.suggestKind(source) });
}

/** The unattended run's record (null when the story never ran); polls every 2 s while it runs (or a "Make it" waits
 * for a quick story's preparation), and refreshes the story when it ends. `waitForPrep` (a quick story whose
 * preparation was queued) polls until the preparation's record appears. */
export function useMakeRun(id: string, waitForPrep = false) {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: queryKeys.stories.run(id),
    queryFn: () => api.makeRun(id),
    refetchInterval: (q) => {
      const run = q.state.data;
      if (run?.status === "running" || run?.queued) return 2000;
      return waitForPrep && run?.kind !== "prep" ? 2000 : false;
    },
  });
  const status = query.data?.status;
  const before = useRef(status);
  useEffect(() => {
    if (before.current === "running" && status && status !== "running") {
      qc.invalidateQueries({ queryKey: queryKeys.stories.all });
      qc.invalidateQueries({ queryKey: queryKeys.library.all });
    }
    before.current = status;
  }, [status, qc]);
  return query;
}

/** Starts the whole run ("Make it"); the task shows in the app's task list. */
export function useMakeStory(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: MakeRequest) => api.makeStory(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.stories.all });
      qc.invalidateQueries({ queryKey: queryKeys.tasks.all });
      toast.success("Making the reel");
    },
    onError,
  });
}
