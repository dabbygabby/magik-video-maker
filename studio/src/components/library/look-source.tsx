import { useState } from "react";
import { Check, ExternalLink } from "lucide-react";
import { cn } from "cn";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useLookSource, useSetLookFrames } from "@/features/library/mutations";
import { useLookTask } from "@/features/tasks/hooks";
import type { LibraryItem, LookMotion, LookSource as Source, LookSourceLink } from "@/lib/api/types";

const MAX_PICKED = 8;

const STATUS: Record<LookSourceLink["status"], { label: string; variant: "secondary" | "outline" | "destructive" }> = {
  pending: { label: "Downloading", variant: "outline" },
  fetched: { label: "Fetched", variant: "secondary" },
  failed: { label: "Failed", variant: "destructive" },
};

const pct = (share: number) => `${Math.round(share * 100)}%`;

function Heading({ children }: { children: React.ReactNode }) {
  return <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{children}</h4>;
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-sm font-medium">{value}</div>
    </div>
  );
}

function Motion({ motion }: { motion: LookMotion }) {
  return (
    <div className="space-y-2">
      <Heading>Motion</Heading>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Stat label="Average shot" value={`${motion.avg_shot_s} s`} />
        <Stat label="Cuts" value={`${motion.cuts_per_10s} per 10 s`} />
        <Stat label="Zooms" value={`${motion.zooms_per_10s} per 10 s`} />
        <Stat label="Pans" value={`${motion.pans_per_10s} per 10 s`} />
        <Stat label="Camera moving" value={pct(motion.camera_move_share)} />
        <Stat label="Holding still" value={pct(motion.still_share)} />
      </div>
      <p className="text-xs text-muted-foreground">
        Measured from {motion.reels} {motion.reels === 1 ? "reel" : "reels"}, {motion.seconds} s
      </p>
    </div>
  );
}

/** The frame grid and the redo button; remounted when the source's picked set changes, so the selection restarts from it. */
function Frames({ id, name, source }: { id: string; name: string; source: Source }) {
  const current = source.frames.filter((f) => f.picked).map((f) => f.file);
  const [picked, setPicked] = useState<string[]>(current);
  const setFrames = useSetLookFrames(id);
  const running = useLookTask(name);

  const toggle = (file: string) => setPicked((p) => (p.includes(file) ? p.filter((f) => f !== file) : [...p, file]));
  const changed = picked.length !== current.length || picked.some((f) => !current.includes(f));
  const canRedo = source.can_swap && picked.length >= 1 && picked.length <= MAX_PICKED && changed && !running && !setFrames.isPending;

  return (
    <div className="space-y-2">
      <Heading>Frames</Heading>
      <div className="grid grid-cols-3 gap-3">
        {source.frames.map((f) => {
          const on = picked.includes(f.file);
          return (
            <div key={f.file} className="space-y-1">
              <button
                type="button"
                aria-pressed={on}
                disabled={!source.can_swap}
                onClick={() => toggle(f.file)}
                className={cn(
                  "relative block aspect-[9/16] w-full overflow-hidden rounded-md bg-muted outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default",
                  on && "ring-2 ring-primary",
                )}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={f.src} alt={`${f.reel} at ${f.t} s`} className="size-full object-cover" />
                {on && (
                  <span className="absolute top-1 right-1 flex size-5 items-center justify-center rounded-full bg-primary text-primary-foreground">
                    <Check className="size-3" />
                  </span>
                )}
              </button>
              <div className="truncate text-xs text-muted-foreground">
                {f.reel} · {f.t}s
              </div>
            </div>
          );
        })}
      </div>
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm text-muted-foreground">{picked.length} picked</span>
        <Button size="sm" disabled={!canRedo} onClick={() => setFrames.mutate(picked)}>
          {running ? (
            <>
              <Spinner /> Working on the look…
            </>
          ) : (
            "Redo the look with these frames"
          )}
        </Button>
      </div>
      {!source.can_swap && <p className="text-xs text-muted-foreground">Frames can be swapped while the look is a draft.</p>}
    </div>
  );
}

/** Where a look came from: the reel links, what was measured from them, and the frames its style was learnt from. */
export function LookSource({ item }: { item: LibraryItem }) {
  const { data } = useLookSource(item.id, item.kind === "looks");
  if (!data || data.links.length === 0) return null;
  const framesKey = data.frames.filter((f) => f.picked).map((f) => f.file).join("|");

  return (
    <section className="space-y-4">
      <div className="space-y-2">
        <Heading>Reel links</Heading>
        <ul className="space-y-1.5">
          {data.links.map((l) => (
            <li key={l.url} className="space-y-0.5">
              <div className="flex items-center gap-2 text-sm">
                <a href={l.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:underline">
                  instagram.com/reel/{l.code}
                  <ExternalLink className="size-3" />
                </a>
                <Badge variant={STATUS[l.status].variant}>{STATUS[l.status].label}</Badge>
              </div>
              {l.status === "failed" && l.error && <p className="text-xs text-destructive/80">{l.error}</p>}
            </li>
          ))}
        </ul>
      </div>
      {data.motion && <Motion motion={data.motion} />}
      {data.applied.length > 0 && (
        <div className="space-y-2">
          <Heading>Reels in this look will use</Heading>
          <ul className="space-y-1 text-sm">
            {data.applied.map((a) => (
              <li key={a.label}>
                <span className="text-muted-foreground">{a.label}:</span> {a.value}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.frames.length > 0 && <Frames key={framesKey} id={item.id} name={item.name} source={data} />}
    </section>
  );
}
