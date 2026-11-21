import Head from "next/head";
import { useRouter } from "next/router";
import { Copy, Lightbulb, Microscope } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { OptionSelect } from "@/components/library/option-select";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { PlaybookAdvice } from "@/components/reel-study/playbook-advice";
import {
  ConfirmedByGame,
  DroppedPatterns,
  NumbersTab,
  Patterns,
  ProvenRules,
  TechniquesTab,
  TestingTab,
} from "@/components/reel-study/playbook-sections";
import { ResearchPasses } from "@/components/reel-study/research-passes";
import { useStudyPlaybook, useStudyStartTask, useStudyWanted } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyPlaybook, StudyRunning, StudyTaskKind } from "@/lib/api/types";

function TaskButton({ kind, label, count, disabled, tip, running }: {
  kind: StudyTaskKind; label: string; count?: number; disabled?: boolean; tip?: string; running: boolean;
}) {
  const start = useStudyStartTask();
  const busy = running || start.isPending;
  const button = (
    <Button variant="outline" disabled={disabled || busy} onClick={() => start.mutate(kind)}>
      {busy ? <Spinner /> : kind === "research" ? <Microscope /> : null}
      {label}{count ? ` (${count})` : ""}
    </Button>
  );
  if (!tip) return button;
  return (
    <Tooltip>
      <TooltipTrigger render={<span />}>{button}</TooltipTrigger>
      <TooltipContent>{tip}</TooltipContent>
    </Tooltip>
  );
}

function StatusLine({ p }: { p: StudyPlaybook }) {
  const runs: [StudyRunning | null | undefined, string][] = [
    [p.research.running, "Research pass running"],
    [p.anatomy.running, "Taking reels apart…"],
    [p.advice.running, "Checking creator advice…"],
  ];
  return (
    <div className="space-y-1 text-sm text-muted-foreground">
      <p>
        Playbook v{p.version}
        {p.updated && <> · updated {relativeTime(p.updated)}</>} · built from {p.reels} reels taken apart · {p.research.passes} research passes
      </p>
      {runs.map(([r, label]) =>
        r ? (
          <p key={label} className="flex items-center gap-2">
            <Spinner /> {label}{label.startsWith("Research") && ` since ${relativeTime(r.started)}`}
          </p>
        ) : null,
      )}
    </div>
  );
}

function WriterView({ text }: { text: string }) {
  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => toast.success("Copied"),
      () => toast.error("Couldn’t copy"),
    );
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">This is the text the writer reads from the playbook.</p>
        <Button variant="outline" size="sm" onClick={copy}><Copy /> Copy</Button>
      </div>
      <ScrollArea className="max-h-[70vh] rounded-lg border">
        <pre className="max-h-[70vh] p-4 text-sm whitespace-pre-wrap">{text}</pre>
      </ScrollArea>
    </div>
  );
}

function Wanted({ items }: { items: StudyPlaybook["wanted"] }) {
  if (items.length === 0) return null;
  return (
    <Alert>
      <AlertTitle>Reels wanted</AlertTitle>
      <AlertDescription>
        <ul className="list-disc space-y-0.5 pl-4">
          {items.map((w) => (
            <li key={w.format}><strong>{w.format}</strong>: {w.why}</li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

export default function PlaybookPage() {
  const router = useRouter();
  const format = typeof router.query.format === "string" && router.query.format !== "all" ? router.query.format : null;
  const q = useStudyPlaybook(format);
  const wantedQ = useStudyWanted();
  const p = q.data;

  const setFormat = (v: string) =>
    router.replace({ pathname: router.pathname, query: v === "all" ? {} : { format: v } }, undefined, { shallow: true });

  const actions = p && (
    <div className="flex flex-wrap justify-end gap-2">
      <TaskButton
        kind="research"
        label="Run a research pass"
        running={!!p.research.running}
        tip={`Research runs by itself every ${p.research.every} new reels; next one after ${p.research.wait_for} more`}
      />
      {p.anatomy.missing.length > 0 && (
        <TaskButton kind="anatomy" label="Make missing anatomies" count={p.anatomy.missing.length} running={!!p.anatomy.running} />
      )}
      {p.advice.missing.length > 0 && (
        <TaskButton kind="advice" label="Check creator advice" count={p.advice.missing.length} running={!!p.advice.running} />
      )}
    </div>
  );

  let body: React.ReactNode;
  if (q.isPending) {
    body = (
      <div className="space-y-3">
        <Skeleton className="h-5 w-96" />
        <Skeleton className="h-8 w-full max-w-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  } else if (q.isError) {
    body = <LoadError what="the playbook" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  } else {
    const d = q.data;
    const wanted = wantedQ.data ?? d.wanted;
    const options = [
      { value: "all", label: "All reels" },
      ...d.formats.map((f) => ({
        value: f.format,
        label: `${f.format.charAt(0).toUpperCase()}${f.format.slice(1)} (${f.reels} reels${f.reels < d.min_format_reels ? ", too few for numbers" : ""})`,
      })),
    ];
    body = (
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <StatusLine p={d} />
          <OptionSelect items={options} value={format ?? "all"} onValueChange={setFormat} className="w-72" />
        </div>
        <Wanted items={wanted} />
        <Tabs defaultValue="rules" className="gap-4">
          <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
            <TabsTrigger value="rules">Rules and patterns ({d.proven.length + d.patterns.length})</TabsTrigger>
            <TabsTrigger value="numbers">Numbers ({d.numbers.rows.length})</TabsTrigger>
            <TabsTrigger value="techniques">Techniques ({d.techniques.length})</TabsTrigger>
            <TabsTrigger value="testing">Being tested ({d.testing.length})</TabsTrigger>
            <TabsTrigger value="passes">Research passes ({d.passes.length})</TabsTrigger>
            <TabsTrigger value="advice">Creator advice ({d.advice.items.length})</TabsTrigger>
            <TabsTrigger value="writer">What the writer reads</TabsTrigger>
          </TabsList>
          <TabsContent value="rules" className="space-y-8">
            <ProvenRules entries={d.proven} />
            <Patterns patterns={d.patterns} backing={d.advice.backing} />
            <ConfirmedByGame entries={d.confirmed} />
            <DroppedPatterns patterns={d.dropped} />
          </TabsContent>
          <TabsContent value="numbers"><NumbersTab playbook={d} /></TabsContent>
          <TabsContent value="techniques"><TechniquesTab playbook={d} /></TabsContent>
          <TabsContent value="testing"><TestingTab entries={d.testing} /></TabsContent>
          <TabsContent value="passes"><ResearchPasses playbook={d} /></TabsContent>
          <TabsContent value="advice"><PlaybookAdvice advice={d.advice} /></TabsContent>
          <TabsContent value="writer"><WriterView text={d.writer_view} /></TabsContent>
        </Tabs>
      </div>
    );
  }

  return (
    <>
      <Head><title>Playbook · ReelGen studio</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <PageHeader
          icon={Lightbulb}
          title="Playbook"
          description="What winning reels do, measured across every reel taken apart: proven rules, patterns, numbers, techniques, and what the game is still testing. Script improvements turns it into what ReelGen’s script step uses."
          actions={actions}
        />
        {body}
      </div>
    </>
  );
}
