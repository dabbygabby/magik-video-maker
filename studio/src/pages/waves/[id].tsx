import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { Check, ChevronDown, ChevronRight, ExternalLink, Loader2, Waves, X } from "lucide-react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { PullBadge, RemakeBadge } from "@/components/stories/pull-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/page-header";
import { useDecideAngle, useWave } from "@/features/waves/hooks";
import { WaveStatusBadge } from "@/features/waves/status-badge";
import {
  angleStatusLabel, isMaking, type AngleScores, type ReadbackScores, type WaveAngle, type WaveProof, type WaveTemplate,
} from "@/features/waves/types";
import { humanize } from "@/lib/format";

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

function ProofRow({ p }: { p: WaveProof }) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <a href={p.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium underline">
        {p.title || p.url} <ExternalLink className="size-3" />
      </a>
      <Badge variant="outline">{humanize(p.platform)}</Badge>
      {p.views != null && <span>{compact.format(p.views)} views</span>}
      {p.x_usual != null && <span>×{Math.round(p.x_usual * 10) / 10} its channel’s usual</span>}
      {p.shares != null && <span>{compact.format(p.shares)} sends</span>}
    </li>
  );
}

const SCORE_LABELS: Record<string, string> = { hook: "Hook", script: "Script", cta: "Ending", picture: "Picture", composition: "Picture" };
const scoreCls = (v: number) =>
  v >= 7 ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300"
    : v >= 5 ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
      : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300";

function ScoreBadges({ title, scores }: { title: string; scores: AngleScores | ReadbackScores | null | undefined }) {
  const rows = Object.entries((scores ?? {}) as Record<string, number | null>).filter(([, v]) => v != null) as [string, number][];
  if (!rows.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="text-muted-foreground">{title}</span>
      {rows.map(([k, v]) => (
        <span key={k} className={`rounded-md px-1.5 py-0.5 font-medium ${scoreCls(v)}`}>{SCORE_LABELS[k] ?? humanize(k)} {Math.round(v * 10) / 10}</span>
      ))}
    </div>
  );
}

function LearntFrom({ items }: { items: WaveTemplate[] }) {
  return (
    <Card>
      <CardHeader><CardTitle>Learnt from</CardTitle></CardHeader>
      <CardContent>
        <ul className="space-y-2">
          {items.map((t) => (
            <li key={`${t.id}-${t.url}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <span className="font-medium">{t.name || t.id || t.url}</span>
              {t.x_usual != null && <span>×{Math.round(t.x_usual * 10) / 10} usual</span>}
              <Badge variant={t.status === "failed" ? "destructive" : t.status === "added" ? "default" : "secondary"}
                title={t.error ?? undefined}>
                {t.status === "added" ? "Learnt" : t.status === "existed" ? "Already known" : "Failed"}
              </Badge>
              {t.status === "failed" && t.error && <span className="text-xs text-muted-foreground" title={t.error}>{t.error.slice(0, 80)}</span>}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function ScriptView({ angle }: { angle: WaveAngle }) {
  const s = angle.script;
  const [open, setOpen] = useState(angle.status === "script_ready");
  if (!s) return null;
  return (
    <div className="rounded-lg border p-3">
      <button type="button" className="flex w-full items-center gap-1 text-left text-sm font-medium" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        Read the script{s.seconds != null ? ` · ${Math.round(s.seconds)} s` : ""}
      </button>
      {open && (
        <div className="mt-3 space-y-3">
          {s.caption && <p className="text-xs whitespace-pre-wrap text-muted-foreground">{s.caption}</p>}
          <ol className="space-y-2">
            {s.lines.map((l, i) => (
              <li key={i} className="text-sm">
                <span className="mr-2 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{l.speaker}</span>
                {l.beat && <Badge variant="outline" className="mr-2">{l.beat}</Badge>}
                {l.text}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

function AngleCard({ wid, a }: { wid: string; a: WaveAngle }) {
  const decide = useDecideAngle(wid);
  const [confirm, setConfirm] = useState(false);
  const working = ["created", "story", "bible", "script", "making"].includes(a.status);
  const make = a.make;
  const storyLink = a.story_id ? `/stories/${encodeURIComponent(a.story_id)}` : null;
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">Story {a.n}</Badge>
          <CardTitle className="min-w-40 flex-1">{a.title}</CardTitle>
          <Badge variant={a.kind === "retell" ? "default" : "secondary"}>{a.kind === "retell" ? "Retold" : "New"}</Badge>
          {a.template_name && <Badge variant="secondary">{a.template_name}</Badge>}
          <Badge variant="secondary">{a.opening === "dialogue" ? "Opens on dialogue" : "Opens on the narrator"}</Badge>
          {a.role && <Badge variant="outline">{a.role}</Badge>}
          {a.remake && <RemakeBadge />}
        </div>
        {a.pull && <div><PullBadge pull={a.pull} /></div>}
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm">{a.premise}</p>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {working && <Loader2 className="size-4 animate-spin" />}
          <Badge variant={a.status === "failed" || a.status === "make_failed" ? "destructive" : ["script_ready", "approved", "making", "made"].includes(a.status) ? "default" : "secondary"}>
            {angleStatusLabel(a)}
          </Badge>
          {working && a.step && <span className="text-muted-foreground">{a.step.name}</span>}
          {storyLink && a.status !== "made" && <Link href={storyLink} className="underline">Open story</Link>}
        </div>
        {a.status === "failed" && a.error && <p className="text-sm text-destructive">{a.error}</p>}
        <ScoreBadges title="Analysts" scores={a.scores} />
        <ScoreBadges title="Read back" scores={a.readback} />
        <ScriptView angle={a} />
        {a.status === "approved" && make?.status === "waiting" && (
          <p className="text-sm text-muted-foreground">Waiting to be made: videos are made one after another.</p>
        )}
        {a.status === "making" && (
          <p className="text-sm text-muted-foreground">Making the video{make?.node ? `: ${make.node}` : ""}</p>
        )}
        {a.status === "make_failed" && (
          <div className="space-y-1 text-sm">
            {make?.error && <p className="text-destructive">{make.error}</p>}
            {storyLink && <p>Press Make it on the <Link href={storyLink} className="underline">story</Link> to try again.</p>}
          </div>
        )}
        {a.status === "made" && make?.video && (
          <div className="space-y-2">
            <video controls preload="metadata" src={make.video}
              className="aspect-[9/16] max-h-[360px] rounded-lg border bg-black object-contain" />
            <p className="text-sm text-muted-foreground">
              {make.seconds != null && <>Made in {Math.floor(make.seconds / 60)} min {Math.round(make.seconds % 60)} s. </>}
              {storyLink && <Link href={storyLink} className="underline">Open story</Link>}
            </p>
          </div>
        )}
        {a.status === "script_ready" && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate({ n: a.n, decision: "approve" })}>
              <Check /> Approve script
            </Button>
            <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => setConfirm(true)}>
              <X /> Reject
            </Button>
          </div>
        )}
      </CardContent>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Reject this script?</AlertDialogTitle>
            <AlertDialogDescription>The story stays as it is, but this angle is marked rejected.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction onClick={() => decide.mutate({ n: a.n, decision: "reject" })}>Reject</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

export default function WavePage() {
  const { query } = useRouter();
  const id = typeof query.id === "string" ? query.id : "";
  const wave = useWave(id);
  const w = wave.data;
  return (
    <div className="space-y-6">
      <Head><title>{w ? `${w.topic} · Waves` : "Wave"} · ReelGen</title></Head>
      {wave.isError ? (
        <p className="text-sm text-destructive">{wave.error.message}</p>
      ) : !w ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <>
          <PageHeader icon={Waves} title={w.topic}
            description={<span className="inline-flex flex-wrap items-center gap-2">{w.channel} <WaveStatusBadge status={w.status} /></span>} />
          {w.status === "failed" && w.error && <p className="text-sm text-destructive">{w.error}</p>}
          {(w.status === "reading" || w.status === "planning") && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" />
              {w.status === "reading" ? "Reading the proof reels. This takes a few minutes." : "Planning the 5 story angles."}
            </p>
          )}
          {isMaking(w.angles) && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> Making videos one at a time
            </p>
          )}
          {w.proofs.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Proof reels</CardTitle></CardHeader>
              <CardContent><ul className="space-y-2">{w.proofs.map((p) => <ProofRow key={p.url} p={p} />)}</ul></CardContent>
            </Card>
          )}
          {!!w.templates?.length && <LearntFrom items={w.templates} />}
          <div className="space-y-4">{w.angles.map((a) => <AngleCard key={a.n} wid={w.id} a={a} />)}</div>
        </>
      )}
    </div>
  );
}
