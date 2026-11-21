import { useEffect, useRef, useState } from "react";

/** Scale that fits a stage of `stageWidth` px into the measured width of the returned ref's element. */
export function useStageScale<T extends HTMLElement>(stageWidth: number, initial = 0.2) {
  const ref = useRef<T>(null);
  const [scale, setScale] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setScale(el.clientWidth / stageWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, [stageWidth]);
  return [ref, scale] as const;
}
