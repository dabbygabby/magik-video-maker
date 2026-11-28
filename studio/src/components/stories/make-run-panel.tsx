import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { useElapsedMs } from "@/components/stories/make-it-button";
import { useMakeRun } from "@/features/stories/hooks";
import { formatElapsed } from "@/lib/format";
import type { MakeNodeStatus, MakeRun, MakeRunNode } from "@/lib/api/types";
import { cn } from "cn";

const NODE_STATUS: Record<MakeNodeStatus, { label: string; variant: "default" | "secondary" | "destructive" | "outline"; bar: string }> = {
  waiting: { label: "Waiting", variant: "outline", bar: "bg-muted-foreground/30" },
  running: { label: "Running", variant: "secondary", bar: "bg-primary" },
  done: { label: "Done", variant: "secondary", bar: "bg-primary/70" },
  kept: { label: "Kept", variant: "outline", bar: "bg-muted-foreground/40" },
  failed: { label: "Failed", variant: "destructive", bar: "bg-destructive" },
  blocked: { label: "Blocked", variant: "outline", bar: "bg-muted-foreground/30" },
  missing: { label: "Missing", variant: "outline", bar: "bg-muted-foreground/30" },
  stopped: { label: "Stopped", variant: "outline", bar: "bg-amber-500/70" },
};

const RUN_LABEL: Record<MakeRun["status"], string> = { running: "Running", done: "Done", failed: "Failed", stopped: "Stopped" };

/** "12 s" under a minute, m:ss from there. */
const span = (s: number) => (s < 60 ? `${Math.round(s)} s` : formatElapsed(s * 1000));

function orderNodes(nodes: MakeRunNode[]): MakeRunNode[] {
  const started = nodes.filter((n) => n.t0 != null).sort((a, b) => (a.t0 as number) - (b.t0 as number));
  return [...started, ...nodes.filter((n) => n.t0 == null)];
}

function NodeRow({ node, total, now, chain }: { node: MakeRunNode; total: number; now: number; chain: boolean }) {
  const [showWarnings, setShowWarnings] = useState(false);
  const status = NODE_STATUS[node.status];
  const t0 = node.t0;
  const t1 = node.status === "running" ? now : (node.t1 ?? t0);
  const seconds = node.seconds ?? (node.status === "running" && t0 != null ? Math.max(0, now - t0) : null);
  const left = t0 != null && total > 0 ? Math.min(100, (t0 / total) * 100) : 0;
  const width = t0 != null && t1 != null && total > 0 ? Math.max(0.5, Math.min(100 - left, ((t1 - t0) / total) * 100)) : 0;
  const note =
    node.status === "failed" || node.status === "blocked"
      ? (node.error ?? node.reason)
      : node.status === "kept"
        ? node.reason
        : node.status === "running"
          ? node.progress
          : null;

  return (
    <div className={cn("grid gap-x-3 gap-y-1 py-1.5 grid-cols-[minmax(0,1fr)_auto_3rem] items-center pl-2 sm:grid-cols-[15rem_5.5rem_3.5rem_minmax(0,1fr)]", chain && "shadow-[inset_2px_0_0_var(--primary)]")}>
      <span className={cn("truncate text-sm", chain && "font-medium")} title={chain ? "Helped set the total time" : undefined}>{node.label}</span>
      <Badge variant={status.variant} className="w-fit">
        {node.status === "running" && <Spinner />}
        {status.label}
      </Badge>
      <span className="text-xs text-muted-foreground tabular-nums sm:text-right">{seconds != null ? span(seconds) : ""}</span>
      <div className="relative col-span-3 h-2 w-full rounded-full bg-muted sm:col-span-1">
        {width > 0 && <div className={cn("absolute inset-y-0 rounded-full", status.bar)} style={{ left: `${left}%`, width: `${width}%` }} />}
      </div>
      {(note || node.warnings.length > 0) && (
        <div className="text-xs text-muted-foreground col-span-3 sm:col-span-4">
          {note && <span className={node.status === "failed" ? "text-destructive" : undefined}>{note}</span>}
          {node.warnings.length > 0 && (
            <>
              {note && " · "}
              <button type="button" className="underline-offset-2 hover:underline" onClick={() => setShowWarnings((v) => !v)}>
                {node.warnings.length === 1 ? "1 warning" : `${node.warnings.length} warnings`}
              </button>
              {showWarnings && (
                <ul className="mt-1 list-disc space-y-0.5 pl-5">
                  {node.warnings.map((w, i) => <li key={i}>{w}</li>)}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** The unattended run as a timeline: one row per piece with a bar for when it ran. Hidden when the story never ran. */
export function MakeRunPanel({ storyId }: { storyId: string }) {
  const { data: run } = useMakeRun(storyId);
  const [collapsed, setCollapsed] = useState<boolean | null>(null); // null = follow the run (open while running)
  const running = run?.status === "running";
  const elapsedMs = useElapsedMs(run?.started_at, running);
  if (!run) return null;

  const open = collapsed ?? (running || !!run.queued);
  const elapsed = elapsedMs / 1000;
  const total = running ? elapsed : (run.seconds ?? Math.max(0, ...run.nodes.map((n) => n.t1 ?? 0)));
  const failedLabels = run.failed.map((name) => run.nodes.find((n) => n.name === name)?.label ?? name);
  const Chevron = open ? ChevronDown : ChevronRight;
  // a quick story: run.json is first its preparation (kind "prep"); a make run then carries it as `prep`, shown
  // first, and lists only its own pieces after it (not the ones it kept from the preparation)
  const isPrep = run.kind === "prep";
  const prep = run.kind === "make" ? run.prep : null;
  const fromPrep = new Set(prep?.nodes.map((n) => n.name) ?? []);
  const own = prep ? run.nodes.filter((n) => !(fromPrep.has(n.name) && n.status === "kept")) : run.nodes;
  const prepTotal = prep ? (prep.seconds ?? Math.max(0, ...prep.nodes.map((n) => n.t1 ?? 0))) : 0;
  const statusLabel = isPrep && run.status === "done" ? "Ready" : RUN_LABEL[run.status];

  return (
    <section className="rounded-xl border">
      <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left" aria-expanded={open} onClick={() => setCollapsed(!open)}>
        <Chevron className="size-4 text-muted-foreground" />
        <span className="text-sm font-medium">{isPrep ? "Getting ready" : "Run"}</span>
        <Badge variant={run.status === "failed" ? "destructive" : run.status === "done" ? "secondary" : "outline"}>
          {running && <Spinner />}
          {statusLabel}
        </Badge>
        <span className="text-sm text-muted-foreground tabular-nums">{formatElapsed(total * 1000)}</span>
        {run.warnings.length > 0 && <span className="text-xs text-muted-foreground">{run.warnings.length === 1 ? "1 warning" : `${run.warnings.length} warnings`}</span>}
      </button>
      {open && (
        <div className="space-y-2 border-t px-4 py-3">
          {run.status === "failed" && (run.error || failedLabels.length > 0) && (
            <p className="text-sm text-destructive">
              {run.error}
              {failedLabels.length > 0 && <span className="block text-xs">Failed: {failedLabels.join(", ")}</span>}
            </p>
          )}
          {run.warnings.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
              {run.warnings.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          )}
          {isPrep && run.queued && <p className="text-sm text-muted-foreground">Make it starts as soon as the story is ready.</p>}
          {prep && (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">
                Getting ready · {formatElapsed(prepTotal * 1000)}
                {prep.status !== "done" && ` · ${RUN_LABEL[prep.status].toLowerCase()}${prep.error ? `: ${prep.error}` : ""}`}
              </p>
              <div className="divide-y">
                {orderNodes(prep.nodes).map((n) => (
                  <NodeRow key={`prep-${n.name}`} node={n} total={prepTotal} now={0} chain={false} />
                ))}
              </div>
              <p className="pt-2 text-xs font-medium text-muted-foreground">Make it</p>
            </div>
          )}
          <div className="divide-y">
            {orderNodes(own).map((n) => (
              <NodeRow key={n.name} node={n} total={total} now={elapsed} chain={run.chain.includes(n.name)} />
            ))}
          </div>
          {run.chain.length > 0 && <p className="text-xs text-muted-foreground">Steps with a bar on the left set the total time.</p>}
        </div>
      )}
    </section>
  );
}
