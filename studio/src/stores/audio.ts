import { create } from "zustand";

interface AudioState {
  src: string | null;
  playing: boolean;
  toggle: (src: string) => void;
  stop: () => void;
}

let el: HTMLAudioElement | null = null;

export const useAudioStore = create<AudioState>((set, get) => {
  const audio = () => {
    if (typeof window === "undefined") return null;
    if (!el) {
      el = new Audio();
      el.addEventListener("ended", () => set({ playing: false }));
      el.addEventListener("pause", () => set({ playing: false }));
    }
    return el;
  };
  return {
    src: null,
    playing: false,
    toggle: (src) => {
      const a = audio();
      if (!a) return;
      if (get().src === src && get().playing) {
        a.pause();
        return;
      }
      if (get().src !== src) {
        a.src = src;
        set({ src });
      }
      a.play().then(() => set({ playing: true }), () => set({ playing: false }));
    },
    stop: () => {
      el?.pause();
      set({ src: null, playing: false });
    },
  };
});
