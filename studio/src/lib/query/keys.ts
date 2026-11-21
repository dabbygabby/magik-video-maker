import type { LibraryKind } from "@/lib/api/types";

export const queryKeys = {
  library: {
    all: ["library"] as const,
    summary: () => [...queryKeys.library.all, "summary"] as const,
    items: (kind: LibraryKind, includeRetired = false) =>
      [...queryKeys.library.all, "items", kind, includeRetired] as const,
    recreation: (id: string) => [...queryKeys.library.all, "recreation", id] as const,
    trace: (id: string) => [...queryKeys.library.all, "trace", id] as const,
  },
  stories: {
    all: ["stories"] as const,
    list: () => [...queryKeys.stories.all, "list"] as const,
    detail: (id: string) => [...queryKeys.stories.all, "detail", id] as const,
    bible: (id: string) => [...queryKeys.stories.all, "bible", id] as const,
    design: (id: string) => [...queryKeys.stories.all, "design", id] as const,
    script: (id: string) => [...queryKeys.stories.all, "script", id] as const,
    voices: (id: string) => [...queryKeys.stories.all, "voices", id] as const,
    retention: (id: string) => [...queryKeys.stories.all, "retention", id] as const,
    storyboard: (id: string) => [...queryKeys.stories.all, "storyboard", id] as const,
    animation: (id: string) => [...queryKeys.stories.all, "animation", id] as const,
    sound: (id: string) => [...queryKeys.stories.all, "sound", id] as const,
  },
  sources: {
    all: ["sources"] as const,
  },
  tasks: {
    all: ["tasks"] as const,
  },
  playbook: {
    all: ["playbook"] as const,
    improvements: () => [...queryKeys.playbook.all, "improvements"] as const,
    version: (n: number) => [...queryKeys.playbook.all, "version", n] as const,
    trial: (id: string) => [...queryKeys.playbook.all, "trial", id] as const,
  },
  freesound: {
    all: ["freesound"] as const,
    search: (q: string, page: number) => [...queryKeys.freesound.all, "search", q, page] as const,
  },
};
