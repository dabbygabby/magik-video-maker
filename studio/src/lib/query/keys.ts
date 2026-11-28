import type { LibraryKind, StudyMetric } from "@/lib/api/types";

export const queryKeys = {
  library: {
    all: ["library"] as const,
    summary: () => [...queryKeys.library.all, "summary"] as const,
    items: (kind: LibraryKind, includeRetired = false) =>
      [...queryKeys.library.all, "items", kind, includeRetired] as const,
    recreation: (id: string) => [...queryKeys.library.all, "recreation", id] as const,
    source: (id: string) => [...queryKeys.library.all, "source", id] as const,
    trace: (id: string) => [...queryKeys.library.all, "trace", id] as const,
  },
  stories: {
    all: ["stories"] as const,
    list: () => [...queryKeys.stories.all, "list"] as const,
    detail: (id: string) => [...queryKeys.stories.all, "detail", id] as const,
    bible: (id: string) => [...queryKeys.stories.all, "bible", id] as const,
    design: (id: string) => [...queryKeys.stories.all, "design", id] as const,
    outline: (id: string) => [...queryKeys.stories.all, "outline", id] as const,
    room: (id: string) => [...queryKeys.stories.all, "room", id] as const,
    script: (id: string) => [...queryKeys.stories.all, "script", id] as const,
    hooks: (id: string) => [...queryKeys.stories.all, "hooks", id] as const,
    voices: (id: string) => [...queryKeys.stories.all, "voices", id] as const,
    retention: (id: string) => [...queryKeys.stories.all, "retention", id] as const,
    storyboard: (id: string) => [...queryKeys.stories.all, "storyboard", id] as const,
    animation: (id: string) => [...queryKeys.stories.all, "animation", id] as const,
    sound: (id: string) => [...queryKeys.stories.all, "sound", id] as const,
    run: (id: string) => [...queryKeys.stories.all, "run", id] as const,
    variants: (id: string) => [...queryKeys.stories.all, "variants", id] as const,
  },
  channels: {
    all: ["channels"] as const,
    list: () => [...queryKeys.channels.all, "list"] as const,
    options: () => [...queryKeys.channels.all, "options"] as const,
    detail: (id: string) => [...queryKeys.channels.all, "detail", id] as const,
  },
  sources: {
    all: ["sources"] as const,
  },
  tasks: {
    all: ["tasks"] as const,
  },
  rules: {
    all: ["rules"] as const,
    view: () => [...queryKeys.rules.all, "view"] as const,
    prompt: (step: string, kind: object = {}) => [...queryKeys.rules.all, "prompt", step, kind] as const,
    proposals: () => [...queryKeys.rules.all, "proposals"] as const,
    trial: (id: string) => [...queryKeys.rules.all, "trial", id] as const,
  },
  study: {
    all: ["study"] as const,
    overview: () => [...queryKeys.study.all, "overview"] as const,
    entries: () => [...queryKeys.study.all, "entries"] as const,
    entry: (id: string) => [...queryKeys.study.all, "entry", id] as const,
    reel: (id: string) => [...queryKeys.study.all, "reel", id] as const,
    anatomy: (id: string) => [...queryKeys.study.all, "anatomy", id] as const,
    advice: (id: string) => [...queryKeys.study.all, "advice", id] as const,
    performance: (metric: StudyMetric) => [...queryKeys.study.all, "performance", metric] as const,
    playbook: (format: string | null) => [...queryKeys.study.all, "playbook", format ?? "all"] as const,
    wanted: () => [...queryKeys.study.all, "wanted"] as const,
    jobs: () => [...queryKeys.study.all, "jobs"] as const,
    job: (id: string) => [...queryKeys.study.all, "job", id] as const,
    queue: () => [...queryKeys.study.all, "queue"] as const,
  },
  freesound: {
    all: ["freesound"] as const,
    search: (q: string, page: number) => [...queryKeys.freesound.all, "search", q, page] as const,
  },
};
