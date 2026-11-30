import type {
  SetReelRequest,
  Channel,
  ChannelCreate,
  ChannelInput,
  ChannelOptions,
  AddSoundRequest,
  AddVoiceRequest,
  ChooseSoundRequest,
  DesignVoiceRequest,
  KeepVoiceRequest,
  KindFilter,
  SetKindRequest,
  SetLanguageRequest,
  SetLengthRequest,
  StorySourceRequest,
  SuggestKindResponse,
  SetVoiceRequest,
  StorySound,
  StoryRetention,
  StoryVoices,
  StoryStoryboard,
  StoryAnimation,
  VariantsView,
  RenderVideoRequest,
  DrawCharacterRequest,
  FreesoundSearch,
  ItemPatch,
  LibraryItem,
  LibraryKind,
  NewLookRequest,
  ApproveRecreationRequest,
  LookRecreation,
  CastSwitchRequest,
  AddLookRefsRequest,
  LookTrace,
  LookSource,
  RecreateLookRequest,
  RedoLookRequest,
  LibrarySummary,
  RedrawCharacterRequest,
  CreateStoryRequest,
  MakeRequest,
  MakeRun,
  Rule,
  RulePrompts,
  RulesView,
  ApproveProposalRequest,
  ProposalsView,
  StartTrialRequest,
  Trial,
  TrialSummary,
  HookVariantEdit,
  LineEdit,
  RunStepRequest,
  SourceFile,
  StepName,
  Story,
  StoryBible,
  StoryDesign,
  StoryOutline,
  StoryRoom,
  TakeChoice,
  RatingRequest,
  OutlineChoice,
  StoryHooks,
  StoryScript,
  StorySummary,
  SwapCharacterRequest,
  Task,
  UploadTranscriptRequest,
  VoiceSampleRequest,
  StudyAdvice,
  StudyAnatomy,
  StudyEntry,
  StudyEntryDetail,
  StudyJob,
  StudyJobAction,
  StudyJobDetailsRequest,
  StudyJobRow,
  StudyLinksResult,
  StudyMetric,
  StudyOverview,
  StudyPerformance,
  StudyPlaybook,
  StudyQueue,
  StudyReelDetail,
  StudyTaskKind,
  StudyWanted,
} from "@/lib/api/types";

/** The backend sends `{"detail": "message"}`; 422s carry a list of `{msg}` objects. */
async function errorMessage(res: Response): Promise<string> {
  const fallback = `${res.status} ${res.statusText || "Request failed"}`.trim();
  try {
    const body = (await res.json()) as { detail?: unknown };
    const { detail } = body;
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const msgs = detail.map((d) => (typeof d === "string" ? d : (d as { msg?: string })?.msg)).filter(Boolean);
      if (msgs.length) return msgs.join("; ");
    }
  } catch {
    // not JSON: fall through
  }
  return fallback;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) throw new Error(await errorMessage(res));
  return (await res.json()) as T;
}

const send = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const api = {
  librarySummary: () => request<LibrarySummary>("/api/library"),
  libraryItems: (kind: LibraryKind, includeRetired = false) =>
    request<LibraryItem[]>(`/api/library/${kind}?include_retired=${includeRetired}`),
  harvestLibrary: () => request<LibrarySummary>("/api/library/harvest", { method: "POST" }),
  patchItem: (kind: LibraryKind, id: string, patch: ItemPatch) =>
    request<LibraryItem>(`/api/library/${kind}/${encodeURIComponent(id)}`, send("PATCH", patch)),

  drawCharacter: (body: DrawCharacterRequest) => request<Task>("/api/library/cast/draw", send("POST", body)),
  redrawCharacter: (id: string, body: RedrawCharacterRequest) =>
    request<Task>(`/api/library/cast/${encodeURIComponent(id)}/redraw`, send("POST", body)),
  createLook: (body: NewLookRequest) => request<Task>("/api/library/looks", send("POST", body)),
  redoLook: (id: string, body: RedoLookRequest) =>
    request<Task>(`/api/library/looks/${encodeURIComponent(id)}/redo`, send("POST", body)),
  getLookRecreation: (id: string) => request<LookRecreation>(`/api/library/looks/${encodeURIComponent(id)}/recreation`),
  recreateLook: (id: string, body: RecreateLookRequest) =>
    request<Task>(`/api/library/looks/${encodeURIComponent(id)}/recreate`, send("POST", body)),
  approveRecreation: (id: string, body: ApproveRecreationRequest) =>
    request<LookRecreation>(`/api/library/looks/${encodeURIComponent(id)}/recreation/approve`, send("POST", body)),
  lookSource: (id: string) => request<LookSource>(`/api/library/looks/${encodeURIComponent(id)}/source`),
  setLookFrames: (id: string, picked: string[]) =>
    request<Task>(`/api/library/looks/${encodeURIComponent(id)}/frames`, send("POST", { picked })),
  getLookTrace: (id: string) => request<LookTrace>(`/api/library/looks/${encodeURIComponent(id)}/trace`),
  traceLook: (id: string, body: { fresh: boolean }) =>
    request<Task>(`/api/library/looks/${encodeURIComponent(id)}/trace`, send("POST", body)),
  addLookRefs: (id: string, body: AddLookRefsRequest) =>
    request<Task>(`/api/library/looks/${encodeURIComponent(id)}/refs`, send("POST", body)),
  setLookTraceCast: (id: string, body: CastSwitchRequest) => request<LookTrace>(`/api/library/looks/${encodeURIComponent(id)}/trace/cast`, send("POST", body)),
  approveLookTrace: (id: string) => request<LookTrace>(`/api/library/looks/${encodeURIComponent(id)}/trace/approve`, send("POST")),
  approveLook: (id: string) => request<LibraryItem>(`/api/library/looks/${encodeURIComponent(id)}/approve`, send("POST")),
  deleteLook: (id: string) => request<{ ok: boolean }>(`/api/library/looks/${encodeURIComponent(id)}`, send("DELETE")),
  tasks: () => request<Task[]>("/api/tasks"),
  task: (id: string) => request<Task>(`/api/tasks/${encodeURIComponent(id)}`),

  addVoice: (body: AddVoiceRequest) => request<LibraryItem>("/api/library/voices", send("POST", body)),
  voiceSample: (id: string, body: VoiceSampleRequest) =>
    request<LibraryItem>(`/api/library/voices/${encodeURIComponent(id)}/sample`, send("POST", body)),

  freesoundSearch: (q: string, page: number) =>
    request<FreesoundSearch>(`/api/freesound/search?q=${encodeURIComponent(q)}&page=${page}`),
  addSound: (body: AddSoundRequest) => request<LibraryItem>("/api/library/sounds", send("POST", body)),

  sources: () => request<SourceFile[]>("/api/sources"),
  uploadSource: (body: UploadTranscriptRequest) => request<SourceFile>("/api/sources", send("POST", body)),

  stories: () => request<StorySummary[]>("/api/stories"),
  story: (id: string) => request<Story>(`/api/stories/${encodeURIComponent(id)}`),
  createStory: (body: CreateStoryRequest) => request<Story>("/api/stories", send("POST", body)),
  setStoryLanguage: (id: string, body: SetLanguageRequest) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/language`, send("PUT", body)),
  setStoryLength: (id: string, body: SetLengthRequest) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/length`, send("PUT", body)),
  setStoryKind: (id: string, body: SetKindRequest) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/kind`, send("PUT", body)),
  setStoryReel: (id: string, body: SetReelRequest) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/reel`, send("PUT", body)),
  setStoryChannel: (id: string, channel: string | null) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/channel`, send("PUT", { channel })),
  channels: () => request<Channel[]>("/api/channels"),
  channelOptions: () => request<ChannelOptions>("/api/channels/options"),
  channel: (id: string) => request<Channel>(`/api/channels/${encodeURIComponent(id)}`),
  createChannel: (body: ChannelCreate) => request<Channel>("/api/channels", send("POST", body)),
  updateChannel: (id: string, body: ChannelInput) =>
    request<Channel>(`/api/channels/${encodeURIComponent(id)}`, send("PUT", body)),
  deleteChannel: (id: string) => request<{ ok: boolean }>(`/api/channels/${encodeURIComponent(id)}`, send("DELETE")),
  suggestKind: (source: StorySourceRequest) => request<SuggestKindResponse>("/api/stories/suggest-kind", send("POST", { source })),
  runStep: (id: string, step: StepName, body: RunStepRequest = {}) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/steps/${step}/run`, send("POST", body)),
  approveStep: (id: string, step: StepName) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/steps/${step}/approve`, send("POST")),
  makeStory: (id: string, body: MakeRequest = {}) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/make`, send("POST", body)),
  /** The unattended run's record; null when the story never ran (404). */
  makeRun: async (id: string): Promise<MakeRun | null> => {
    const res = await fetch(`/api/stories/${encodeURIComponent(id)}/run`);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(await errorMessage(res));
    return (await res.json()) as MakeRun;
  },
  storyBible: (id: string) => request<StoryBible>(`/api/stories/${encodeURIComponent(id)}/bible`),
  swapCharacter: (id: string, characterId: string, body: SwapCharacterRequest) =>
    request<StoryBible>(
      `/api/stories/${encodeURIComponent(id)}/bible/characters/${encodeURIComponent(characterId)}/swap`,
      send("POST", body),
    ),
  storyDesign: (id: string) => request<StoryDesign>(`/api/stories/${encodeURIComponent(id)}/design`),
  storyOutline: (id: string) => request<StoryOutline>(`/api/stories/${encodeURIComponent(id)}/outline`),
  chooseOutline: (id: string, body: OutlineChoice) =>
    request<StoryOutline>(`/api/stories/${encodeURIComponent(id)}/outline`, send("PUT", body)),
  storyRoom: (id: string) => request<StoryRoom>(`/api/stories/${encodeURIComponent(id)}/room`),
  chooseTake: (id: string, body: TakeChoice) =>
    request<StoryRoom>(`/api/stories/${encodeURIComponent(id)}/room/take`, send("PUT", body)),
  rateScript: (id: string, body: RatingRequest) =>
    request<StoryRoom>(`/api/stories/${encodeURIComponent(id)}/room/rating`, send("POST", body)),
  storyScript: (id: string) => request<StoryScript>(`/api/stories/${encodeURIComponent(id)}/script`),
  editLine: (id: string, body: LineEdit) =>
    request<StoryScript>(`/api/stories/${encodeURIComponent(id)}/script/lines`, send("PATCH", body)),
  storyHooks: (id: string) => request<StoryHooks>(`/api/stories/${encodeURIComponent(id)}/hooks`),
  setHookMain: (id: string, part: number, index: number) =>
    request<StoryHooks>(`/api/stories/${encodeURIComponent(id)}/hooks/${part}/main`, send("PUT", { index })),
  editHook: (id: string, part: number, index: number, body: HookVariantEdit) =>
    request<StoryHooks>(`/api/stories/${encodeURIComponent(id)}/hooks/${part}/variants/${index}`, send("PUT", body)),
  storyStoryboard: (id: string) => request<StoryStoryboard>(`/api/stories/${encodeURIComponent(id)}/storyboard`),
  variants: (id: string) => request<VariantsView>(`/api/stories/${encodeURIComponent(id)}/variants`),
  makeVariant: (id: string, part: number, index: number) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/variants/${part}/${index}`, send("POST")),
  renderVideo: (id: string, body: RenderVideoRequest) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/render`, send("POST", body)),
  storyAnimation: (id: string) => request<StoryAnimation>(`/api/stories/${encodeURIComponent(id)}/animation`),
  storyVoices: (id: string) => request<StoryVoices>(`/api/stories/${encodeURIComponent(id)}/voices`),
  setNarrator: (id: string, body: SetVoiceRequest) =>
    request<StoryVoices>(`/api/stories/${encodeURIComponent(id)}/voices/narrator`, send("PUT", body)),
  setCharacterVoice: (id: string, characterId: string, body: SetVoiceRequest) =>
    request<StoryVoices>(`/api/stories/${encodeURIComponent(id)}/voices/characters/${encodeURIComponent(characterId)}`, send("PUT", body)),
  testCharacter: (id: string, characterId: string) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/design/characters/${encodeURIComponent(characterId)}/test`, send("POST")),
  designVoice: (id: string, characterId: string, body: DesignVoiceRequest) =>
    request<Task>(`/api/stories/${encodeURIComponent(id)}/voices/characters/${encodeURIComponent(characterId)}/design`, send("POST", body)),
  keepVoice: (id: string, characterId: string, body: KeepVoiceRequest) =>
    request<StoryVoices>(`/api/stories/${encodeURIComponent(id)}/voices/characters/${encodeURIComponent(characterId)}/keep`, send("POST", body)),
  storyRetention: (id: string) => request<StoryRetention>(`/api/stories/${encodeURIComponent(id)}/retention`),
  skipStep: (id: string, step: StepName) =>
    request<Story>(`/api/stories/${encodeURIComponent(id)}/steps/${step}/skip`, send("POST")),
  storySound: (id: string) => request<StorySound>(`/api/stories/${encodeURIComponent(id)}/sound`),
  chooseSound: (id: string, slotId: string, body: ChooseSoundRequest) =>
    request<StorySound>(`/api/stories/${encodeURIComponent(id)}/sound/slots/${encodeURIComponent(slotId)}`, send("PUT", body)),

  rules: () => request<RulesView>("/api/rules"),
  saveRule: (rule: Rule) => request<RulesView>(`/api/rules/${encodeURIComponent(rule.id)}`, send("PUT", rule)),
  addRule: (rule: Rule) => request<RulesView>("/api/rules", send("POST", rule)),
  retireRule: (id: string) => request<RulesView>(`/api/rules/${encodeURIComponent(id)}`, send("DELETE")),
  restoreRule: (id: string) => request<RulesView>(`/api/rules/${encodeURIComponent(id)}/restore`, send("POST")),
  discardRules: () => request<RulesView>("/api/rules/discard", send("POST")),
  publishRules: (note: string) => request<RulesView>("/api/rules/publish", send("POST", { note })),
  proposals: () => request<ProposalsView>("/api/rules/proposals"),
  refreshProposals: () => request<ProposalsView>("/api/rules/proposals/refresh", send("POST")),
  approveProposal: ({ id, ...body }: ApproveProposalRequest & { id: string }) =>
    request<ProposalsView>(`/api/rules/proposals/${encodeURIComponent(id)}/approve`, send("POST", body)),
  rejectProposal: (id: string) => request<ProposalsView>(`/api/rules/proposals/${encodeURIComponent(id)}/reject`, send("POST")),
  reopenProposal: (id: string) => request<ProposalsView>(`/api/rules/proposals/${encodeURIComponent(id)}/reopen`, send("POST")),
  startRuleTrial: (req: StartTrialRequest) => request<TrialSummary>("/api/rules/trials", send("POST", req)),
  ruleTrial: (id: string) => request<Trial>(`/api/rules/trials/${encodeURIComponent(id)}`),
  rulePrompt: (step: string, kind: KindFilter = {}) => {
    const qs = new URLSearchParams(Object.entries(kind).filter((e): e is [string, string] => !!e[1])).toString();
    return request<RulePrompts>(`/api/rules/prompt/${encodeURIComponent(step)}${qs ? `?${qs}` : ""}`);
  },


  studyOverview: () => request<StudyOverview>("/api/reel-study/overview"),
  studyEntries: () => request<StudyEntry[]>("/api/reel-study/entries"),
  studyEntry: (id: string) => request<StudyEntryDetail>(`/api/reel-study/entries/${encodeURIComponent(id)}`),
  studyReel: (id: string) => request<StudyReelDetail>(`/api/reel-study/reels/${encodeURIComponent(id)}`),
  studyAnatomy: (id: string) => request<StudyAnatomy>(`/api/reel-study/reels/${encodeURIComponent(id)}/anatomy`),
  studyAdvice: (id: string) => request<StudyAdvice>(`/api/reel-study/reels/${encodeURIComponent(id)}/advice`),
  studyPerformance: (metric: StudyMetric) =>
    request<StudyPerformance>(`/api/reel-study/performance?metric=${encodeURIComponent(metric)}`),
  studyPlaybook: (format?: string) =>
    request<StudyPlaybook>(`/api/reel-study/playbook${format ? `?format=${encodeURIComponent(format)}` : ""}`),
  studyWanted: () => request<StudyWanted[]>("/api/reel-study/wanted"),
  studySync: () => request<{ ok: boolean; built_at: string }>("/api/reel-study/sync", send("POST")),
  studyStartTask: (kind: StudyTaskKind) =>
    request<{ ok: boolean; kind: StudyTaskKind; pid: number }>(`/api/reel-study/${kind}`, send("POST")),
  studyJobs: () => request<StudyJobRow[]>("/api/reel-study/jobs"),
  studyJob: (id: string) => request<StudyJob>(`/api/reel-study/jobs/${encodeURIComponent(id)}`),
  studyJobAction: (id: string, action: StudyJobAction) =>
    request<StudyJob | { ok: boolean }>(`/api/reel-study/jobs/${encodeURIComponent(id)}/${action}`, send("POST")),
  studyJobDetails: (id: string, body: StudyJobDetailsRequest) =>
    request<StudyJob>(`/api/reel-study/jobs/${encodeURIComponent(id)}/details`, send("POST", body)),
  studyAddLinks: (links: string) => request<StudyLinksResult>("/api/reel-study/links", send("POST", { links })),
  studyUpload: (file: File, meta: { creator?: string; views?: string; format?: string; url?: string } = {}) => {
    const qs = new URLSearchParams({ filename: file.name });
    for (const [k, v] of Object.entries(meta)) if (v) qs.set(k, v);
    return request<StudyJob>(`/api/reel-study/upload?${qs.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });
  },
  studyQueue: () => request<StudyQueue>("/api/reel-study/queue"),
};
