import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { ArrowLeft, PenLine } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { ScriptRequestForm } from "@/components/reel-study/script-request-form";
import { ScriptVersion } from "@/components/reel-study/script-version";
import { text } from "@/components/reel-study/format";
import { useStudyNewVersion, useStudyScript } from "@/features/reel-study/hooks";
import type { StudyScript, StudyScriptRequest, StudyScriptVersion } from "@/lib/api/types";

const FIELDS: (keyof StudyScriptRequest)[] = ["material", "language", "seconds", "format", "production", "audience", "notes"];

function VersionSelect({
  versions,
  value,
  onChange,
  label,
}: {
  versions: StudyScriptVersion[];
  value: number;
  onChange: (v: number) => void;
  label: string;
}) {
  const items = versions.map((v) => ({ value: String(v.version), label: `Version ${v.version}` }));
  return (
    <Select items={items} value={String(value)} onValueChange={(v) => v && onChange(Number(v))}>
      <SelectTrigger className="w-40" aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent alignItemWithTrigger={false}>
        {items.map((i) => (
          <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function NewVersionDialog({ script, disabled }: { script: StudyScript; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const make = useStudyNewVersion();
  const { request } = script;
  const next = script.versions.length + 1;

  const submit = (v: StudyScriptRequest) => {
    const changed: Partial<StudyScriptRequest> = {};
    for (const f of FIELDS) if (v[f] !== request[f]) Object.assign(changed, { [f]: v[f] });
    make.mutate(
      { id: request.id, body: Object.keys(changed).length ? changed : undefined },
      { onSuccess: () => setOpen(false) },
    );
  };

  return (
    <>
      <Button disabled={disabled} onClick={() => setOpen(true)}>
        <PenLine /> Write another version
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Write another version</DialogTitle>
            <DialogDescription>Change anything you like, or leave it as it is to write it again with the current rulebook.</DialogDescription>
          </DialogHeader>
          <ScriptRequestForm initial={request} submitLabel={`Write version ${next}`} pending={make.isPending} onSubmit={submit} />
        </DialogContent>
      </Dialog>
    </>
  );
}

function Request({ r }: { r: StudyScript["request"] }) {
  return (
    <Accordion className="rounded-lg border px-4">
      <AccordionItem value="request" className="border-none">
        <AccordionTrigger>What you asked for</AccordionTrigger>
        <AccordionContent className="space-y-3">
          <p className="text-sm whitespace-pre-wrap">{r.material}</p>
          <p className="text-sm text-muted-foreground">
            Audience: {text(r.audience)} · Notes: {text(r.notes)}
          </p>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

function Versions({ script }: { script: StudyScript }) {
  const { versions, request } = script;
  const latest = versions[versions.length - 1]?.version ?? 1;
  const [picked, setPicked] = useState<number | null>(null);
  const [compare, setCompare] = useState(false);
  const [other, setOther] = useState<number | null>(null);

  const find = (n: number) => versions.find((v) => v.version === n) ?? versions[versions.length - 1];
  const a = find(picked ?? latest);
  const b = find(other ?? Math.max(1, (picked ?? latest) - 1));
  const canCompare = versions.length > 1;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <VersionSelect versions={versions} value={a.version} onChange={setPicked} label={compare ? "First version" : "Version"} />
        {compare && <VersionSelect versions={versions} value={b.version} onChange={setOther} label="Second version" />}
        {canCompare && (
          <ToggleGroup variant="outline" value={compare ? ["compare"] : []} onValueChange={(v) => setCompare(v.length > 0)}>
            <ToggleGroupItem value="compare">Compare two versions</ToggleGroupItem>
          </ToggleGroup>
        )}
      </div>
      {compare ? (
        <div className="grid gap-6 xl:grid-cols-2">
          {[a, b].map((v, i) => (
            <div key={`${i}-${v.version}`} className="min-w-0 space-y-3">
              <h2 className="text-lg font-semibold">Version {v.version}</h2>
              <ScriptVersion version={v} language={request.language} halves="with" />
            </div>
          ))}
        </div>
      ) : (
        <ScriptVersion version={a} language={request.language} />
      )}
    </div>
  );
}

export default function WriteScriptDetailPage() {
  const { query } = useRouter();
  const id = typeof query.id === "string" ? query.id : null;
  const q = useStudyScript(id);

  const back = (
    <Button variant="ghost" size="sm" render={<Link href="/reel-study/write" />}>
      <ArrowLeft /> Write a script
    </Button>
  );

  if (id === null || q.isPending) {
    return (
      <div className="mx-auto max-w-[1800px] space-y-6">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-16 w-96" />
        <Skeleton className="h-96 w-full rounded-xl" />
      </div>
    );
  }
  if (q.isError) {
    return (
      <div className="mx-auto max-w-[1800px] space-y-6">
        {back}
        <LoadError what="this script" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />
      </div>
    );
  }

  const script = q.data;
  const r = script.request;
  const latest = script.versions[script.versions.length - 1];
  const title = latest?.with_rules?.title || latest?.request.title || r.title || "Untitled script";
  const writing = script.versions.some((v) => v.status === "writing");

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head><title>{title} · ReelGen studio</title></Head>
      <div>{back}</div>
      <PageHeader
        icon={PenLine}
        title={title}
        description={`${r.language} · ${r.seconds} s · ${r.format} · ${r.production}`}
        actions={<NewVersionDialog script={script} disabled={writing} />}
      />
      <Request r={r} />
      <Versions key={script.versions.length} script={script} />
    </div>
  );
}
