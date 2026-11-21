import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { clock, count, fixed, isNum, percent, text } from "@/components/reel-study/format";
import { useStudyAnatomy, useStudyStartTask } from "@/features/reel-study/hooks";
import type { StudyAnatomy } from "@/lib/api/types";

const ROLE_COLOR: Record<string, string> = {
  hook: "bg-amber-500",
  promise: "bg-orange-400",
  proof: "bg-emerald-500",
  list_item: "bg-sky-500",
  turn: "bg-violet-500",
  explain: "bg-blue-400",
  story: "bg-indigo-400",
  payoff: "bg-rose-500",
  ask: "bg-pink-400",
  other: "bg-muted-foreground/50",
};

function Tip({ label, children, className, style }: { label: string; children: React.ReactNode; className?: string; style?: React.CSSProperties }) {
  return (
    <Tooltip>
      <TooltipTrigger className={className} style={style} render={<div />}>{children}</TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function Timeline({ a }: { a: StudyAnatomy }) {
  const dur = a.measured.duration_s ?? Math.max(0, ...(a.read.beats ?? []).map((b) => b.t1));
  if (!dur) return null;
  const pct = (t: number) => `${Math.min(100, Math.max(0, (100 * t) / dur))}%`;
  const marks: { t: number; label: string; cls: string }[] = [
    ...(a.read.turns ?? []).map((t) => ({ t: t.t, label: `Turn at ${clock(t.t)}: ${t.what ?? t.kind ?? ""}`, cls: "bg-violet-600" })),
    ...(a.read.retention_devices ?? []).map((d) => ({ t: d.t, label: `${d.device ?? "Device"} at ${clock(d.t)}: ${d.what ?? ""}`, cls: "bg-sky-600" })),
    ...(isNum(a.read.first_proof?.t) ? [{ t: a.read.first_proof!.t as number, label: `First proof at ${clock(a.read.first_proof!.t)}: ${a.read.first_proof!.what ?? ""}`, cls: "bg-emerald-600" }] : []),
    ...(isNum(a.read.payoff?.t) ? [{ t: a.read.payoff!.t as number, label: `Payoff at ${clock(a.read.payoff!.t)}: ${a.read.payoff!.what ?? ""}`, cls: "bg-rose-600" }] : []),
  ];
  const roles = [...new Set((a.read.beats ?? []).map((b) => b.role))];
  return (
    <div className="space-y-2">
      <div className="relative h-8 w-full overflow-hidden rounded-md bg-muted">
        {(a.read.beats ?? []).map((b, i) => (
          <Tip
            key={i}
            label={`${b.role} · ${clock(b.t0)}–${clock(b.t1)}: ${b.what ?? ""}`}
            className={`absolute top-0 h-full border-r border-background ${ROLE_COLOR[b.role] ?? ROLE_COLOR.other}`}
            style={{ left: pct(b.t0), width: `calc(${pct(b.t1)} - ${pct(b.t0)})` }}
          >
            <span className="sr-only">{b.role}</span>
          </Tip>
        ))}
      </div>
      <div className="relative h-4 w-full">
        {marks.map((m, i) => (
          <Tip key={i} label={m.label} className={`absolute top-0 h-4 w-1.5 -translate-x-1/2 rounded-full ${m.cls}`} style={{ left: pct(m.t) }}>
            <span className="sr-only">{m.label}</span>
          </Tip>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {roles.map((r) => (
          <span key={r} className="flex items-center gap-1">
            <span className={`size-2 rounded-sm ${ROLE_COLOR[r] ?? ROLE_COLOR.other}`} /> {r}
          </span>
        ))}
        <span>Dots: <span className="text-violet-600">turns</span>, <span className="text-sky-600">retention devices</span>, <span className="text-emerald-600">first proof</span>, <span className="text-rose-600">payoff</span></span>
        <span className="ml-auto">0:00 – {clock(dur)}</span>
      </div>
    </div>
  );
}

function Pairs({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-4">
      {rows.map(([k, v]) => (
        <div key={k}>
          <div className="text-xs text-muted-foreground">{k}</div>
          <div className="text-sm font-medium tabular-nums">{v}</div>
        </div>
      ))}
    </div>
  );
}

function List({ items }: { items: string[] | null | undefined }) {
  if (!items?.length) return <p className="text-sm text-muted-foreground">—</p>;
  return (
    <ul className="list-disc pl-5 text-sm">
      {items.map((s, i) => <li key={i}>{s}</li>)}
    </ul>
  );
}

function Body({ a }: { a: StudyAnatomy }) {
  const { measured: m, derived: d, read: r } = a;
  const pic = m.picture;
  const hook = r.hook;
  const end = r.ending;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {[r.format ?? a.format, r.production ?? a.production, r.topic, r.audience && `for ${r.audience}`].filter(Boolean).join(" · ")}
      </p>
      <Card>
        <CardHeader><CardTitle>Key numbers</CardTitle></CardHeader>
        <CardContent>
          <Pairs
            rows={[
              ["Words a second", fixed(m.words_per_second, 1)],
              ["First word at", isNum(m.first_word_s) ? `${m.first_word_s.toFixed(1)} s` : "—"],
              ["Words in first 3 s", count(m.words_in_first_3s)],
              ["Silences", count(m.silences)],
              ["Longest still picture", isNum(pic?.longest_still_s) ? `${pic.longest_still_s.toFixed(1)} s` : "—"],
              ["Picture changes per 10 s", fixed(pic?.changes_per_10s, 1)],
              ["Face on screen", percent(d.face_share)],
              ["Text on screen", percent(d.text_share)],
              ["Turns a minute", fixed(d.turns_per_min, 1)],
              ["First proof at", isNum(d.first_proof_s) ? `${d.first_proof_s.toFixed(1)} s` : "—"],
              ["Payoff position", percent(d.payoff_position)],
            ]}
          />
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Shape of the reel</CardTitle></CardHeader>
        <CardContent><Timeline a={a} /></CardContent>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Hook</CardTitle></CardHeader>
          <CardContent>
            <Pairs
              rows={[
                ["Said", text(hook?.said)],
                ["On screen", text(hook?.on_screen)],
                ["Picture", text(hook?.picture)],
                ["Type", text(hook?.type)],
                ["Promise", text(hook?.promise)],
                ["Promise clear at", isNum(hook?.promise_clear_at) ? `${hook.promise_clear_at.toFixed(1)} s` : "—"],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Ending</CardTitle></CardHeader>
          <CardContent>
            <Pairs
              rows={[
                ["Type", text(end?.type)],
                ["Last line", text(end?.last_line)],
                ["Ask", text(end?.ask_text ?? end?.ask)],
                ["Loops back", end?.loops == null ? "—" : end.loops ? "Yes" : "No"],
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Emotions</CardTitle></CardHeader>
          <CardContent><List items={r.emotions} /></CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Worth noticing</CardTitle></CardHeader>
          <CardContent><List items={r.notable} /></CardContent>
        </Card>
      </div>
      <p className="text-xs text-muted-foreground">
        Read by {text(a.model)} in {isNum(a.seconds) ? Math.round(a.seconds) : "—"} s · {count(a.screenshots_sent)} screenshots
      </p>
    </div>
  );
}

/** The whole-reel breakdown, or an offer to make it. */
export function AnatomyView({ id }: { id: string }) {
  const anatomy = useStudyAnatomy(id);
  const start = useStudyStartTask();
  if (anatomy.isPending) return <Skeleton className="h-64 w-full rounded-xl" />;
  if (anatomy.isError)
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyTitle>Not taken apart yet</EmptyTitle>
          <EmptyDescription>This reel hasn’t been broken down into beats, turns and numbers.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button disabled={start.isPending} onClick={() => start.mutate("anatomy")}>
            {start.isPending && <Spinner />} Make missing anatomies
          </Button>
        </EmptyContent>
      </Empty>
    );
  return <Body a={anatomy.data} />;
}
