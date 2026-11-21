import { create } from "zustand";
import { persist } from "zustand/middleware";

interface DismissedTasksState {
  dismissed: string[];
  dismiss: (id: string) => void;
}

/** Failed tasks the person has hidden (kept in localStorage). */
export const useDismissedTasks = create<DismissedTasksState>()(
  persist(
    (set) => ({
      dismissed: [],
      dismiss: (id) => set((s) => (s.dismissed.includes(id) ? s : { dismissed: [...s.dismissed, id] })),
    }),
    { name: "reelgen-dismissed-tasks" },
  ),
);
