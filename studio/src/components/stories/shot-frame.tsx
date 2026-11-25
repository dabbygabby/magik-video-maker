import { Fragment } from "react";
import { cn } from "cn";
import { useStageScale } from "@/lib/use-stage-scale";
import type { FrameBox, StoryboardShot } from "@/lib/api/types";

const W = 1080;
const H = 1920;

const boxStyle = ({ left, top, width, height }: FrameBox) => ({ left, top, width, height });

/** One shot's opening frame, drawn with plain HTML: a 1080x1920 stage scaled to the box's width. */
export function ShotFrame({ shot }: { shot: StoryboardShot }) {
  const [box, scale] = useStageScale<HTMLDivElement>(W);

  const { camera, set, props, actors } = shot;
  return (
    <div ref={box} className="relative aspect-[9/16] w-full overflow-hidden rounded-lg bg-muted">
      <div className="absolute left-0 top-0 origin-top-left" style={{ width: W, height: H, transform: `scale(${scale})` }}>
        <div
          className="absolute inset-0"
          style={{ transform: `scale(${camera.from})`, transformOrigin: `${camera.focus_x * W}px ${camera.focus_y * H}px` }}
        >
          {set ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={set} alt="" draggable={false} loading="lazy" className="absolute max-w-none" style={{ left: -108, top: -192, width: 1296, height: 2304 }} />
          ) : (
            <div className="absolute inset-0 flex items-center justify-center text-[56px] text-muted-foreground">No set drawn</div>
          )}
          {props.map((p) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img key={p.id} src={p.src} alt={p.id} draggable={false} loading="lazy" className="absolute max-w-none" style={{ ...boxStyle(p), transform: p.flip ? "scaleX(-1)" : undefined }} />
          ))}
          {actors.map((a) => (
            <Fragment key={a.id}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={a.src}
              alt={a.name}
              draggable={false}
              loading="lazy"
              className={cn("absolute max-w-none", a.speaking && "rounded-3xl ring-8 ring-white/40")}
              style={{ ...boxStyle(a), transform: a.flip ? "scaleX(-1)" : undefined }}
            />
            {a.subject && (
              <div
                title="Main subject"
                aria-label="Main subject"
                role="img"
                className="pointer-events-none absolute rounded-3xl border-4 border-amber-400"
                style={boxStyle(a)}
              >
                <div
                  className="absolute -translate-x-1/2 rounded-full bg-amber-400 px-6 py-2 text-[40px] font-bold leading-none text-black"
                  style={{ left: Math.min(Math.max(a.width / 2, -a.left + 120), W - a.left - 120), top: Math.max(-48, 8 - a.top) }}
                >
                  ▼
                </div>
              </div>
            )}
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}
