import { useCallback, useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { cn } from "cn";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAudioStore } from "@/stores/audio";
import { useStageScale } from "@/lib/use-stage-scale";
import type { AnimationPart, AnimationShot } from "@/lib/api/types";

const W = 1080;
const H = 1920;

interface Props {
  part: AnimationPart;
  onRedoShot?: (shot: AnimationShot) => void;
}

interface GsapTimeline {
  seek: (t: number, suppressEvents?: boolean) => unknown;
}

const words = (s: string) => s.replace(/_/g, " ");

/** Plays a composition in an iframe: the picture is the paused GSAP timeline, seeked to the audio's time. */
export function AnimationPlayer({ part, onRedoShot }: Props) {
  const total = part.duration ?? part.shots[part.shots.length - 1]?.end ?? 0;
  const [box, scale] = useStageScale<HTMLDivElement>(W);
  const frame = useRef<HTMLIFrameElement>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const tl = useRef<GsapTimeline | null>(null);
  const clips = useRef<HTMLElement[]>([]);
  const [ready, setReady] = useState(false);
  const [noTimeline, setNoTimeline] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);

  const show = useCallback((t: number) => {
    setTime(t);
    for (const c of clips.current) {
      const start = Number(c.dataset.start);
      c.style.visibility = t >= start && t < start + Number(c.dataset.duration) ? "visible" : "hidden";
    }
    tl.current?.seek(t, false);
  }, []);

  const onLoad = () => {
    const win = frame.current?.contentWindow as (Window & { __timelines?: { main?: GsapTimeline } }) | null | undefined;
    const doc = frame.current?.contentDocument;
    const main = win?.__timelines?.main;
    if (!doc || !main) return setNoTimeline(true);
    doc.querySelectorAll<HTMLMediaElement>("audio, video").forEach((m) => {
      m.pause();
      m.muted = true;
    });
    tl.current = main;
    clips.current = [...doc.querySelectorAll<HTMLElement>(".clip")];
    setReady(true);
    show(0);
  };

  // the sound lives in the parent; picture follows it while playing
  useEffect(() => {
    if (!part.audio) return;
    const a = new Audio(part.audio);
    audio.current = a;
    const onEnd = () => setPlaying(false);
    a.addEventListener("ended", onEnd);
    a.addEventListener("pause", onEnd);
    return () => {
      a.removeEventListener("ended", onEnd);
      a.removeEventListener("pause", onEnd);
      a.pause();
      audio.current = null;
    };
  }, [part.audio]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => {
      if (audio.current) show(audio.current.currentTime);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, show]);

  const canPlay = ready && !!part.audio;
  const seek = (t: number) => {
    if (audio.current) audio.current.currentTime = t;
    show(t);
  };
  const toggle = () => {
    const a = audio.current;
    if (!a || !canPlay) return;
    if (playing) return a.pause();
    useAudioStore.getState().stop();
    if (a.ended || a.currentTime >= total) seek(0);
    a.play().then(() => setPlaying(true), () => setPlaying(false));
  };

  if (!part.src) return <p className="text-sm text-muted-foreground">Run the step to animate this part.</p>;

  const current = part.shots.find((s) => time >= s.start && time < s.end) ?? part.shots[part.shots.length - 1];
  const pct = total ? Math.min(100, (time / total) * 100) : 0;

  return (
    <div
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === " " && e.target === e.currentTarget) {
          e.preventDefault();
          toggle();
        }
      }}
      className="grid gap-6 outline-none lg:grid-cols-[auto_minmax(0,1fr)]"
    >
      <div className="w-full max-w-[calc(max(18rem,100svh-22rem)*9/16)] space-y-3 lg:w-[calc(max(18rem,100svh-22rem)*9/16)]">
        <div ref={box} className="relative aspect-[9/16] w-full overflow-hidden rounded-lg bg-muted">
          <iframe
            ref={frame}
            key={part.src}
            src={part.src}
            title={`Part ${part.part} animation`}
            sandbox="allow-scripts allow-same-origin"
            onLoad={onLoad}
            className="pointer-events-none absolute left-0 top-0 origin-top-left border-0"
            style={{ width: W, height: H, transform: `scale(${scale})` }}
          />
        </div>
        {noTimeline ? (
          <p className="text-sm text-muted-foreground">This composition has no timeline to play.</p>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <Button size="icon" variant="outline" disabled={!canPlay} onClick={toggle} aria-label={playing ? "Pause" : "Play"}>
                {playing ? <Pause /> : <Play />}
              </Button>
              <Button size="icon" variant="outline" disabled={!ready} onClick={() => seek(0)} aria-label="Restart">
                <RotateCcw />
              </Button>
              <span className="text-sm tabular-nums text-muted-foreground">
                {time.toFixed(1)} / {total.toFixed(1)} s
              </span>
            </div>
            <div className="relative flex gap-0.5">
              {part.shots.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  disabled={!ready}
                  title={`${s.id} · ${words(s.framing)}`}
                  onClick={() => seek(s.start)}
                  style={{ flexGrow: s.end - s.start, flexBasis: 0 }}
                  className={cn(
                    "h-8 min-w-0 truncate rounded-sm px-1 text-[10px] transition-colors",
                    s.id === current?.id ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground hover:bg-muted/70",
                  )}
                >
                  {s.id}
                </button>
              ))}
              <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-foreground" style={{ left: `${pct}%` }} />
            </div>
          </>
        )}
      </div>
      {current && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{current.id}</span>
            <Badge variant="secondary">{words(current.framing)}</Badge>
            <span className="text-sm tabular-nums text-muted-foreground">
              {current.start.toFixed(1)}–{current.end.toFixed(1)} s
            </span>
          </div>
          <p className="text-sm">{current.beat}</p>
          {onRedoShot && (
            <Button size="sm" variant="outline" onClick={() => onRedoShot(current)}>
              Reanimate this shot
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
