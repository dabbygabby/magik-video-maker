import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { ExternalLink, LayoutTemplate, Loader2, RefreshCw, Trash2 } from "lucide-react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { XBadge } from "@/components/scoreboard/x-badge";
import { PageHeader } from "@/components/page-header";
import { useChannels } from "@/features/channels/hooks";
import { askLabel, compact, plainLabel, ROLE_COLORS, toldByLabel } from "@/features/templates/labels";
import { useDeleteTemplate, useRereadTemplate, useTaskById, useTemplate, useUpdateTemplate } from "@/features/templates/hooks";
import type { Template } from "@/features/templates/types";
import { humanize } from "@/lib/format";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  if (!children) return null;
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">{title}</CardTitle></CardHeader>
      <CardContent className="space-y-1.5 text-sm">{children}</CardContent>
    </Card>
  );
}

const Row = ({ label, children }: { label: string; children?: React.ReactNode }) =>
  children ? <p><span className="text-muted-foreground">{label}: </span>{children}</p> : null;

const List = ({ items }: { items?: string[] }) =>
  items?.length ? <ul className="list-disc space-y-0.5 pl-4">{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : null;

const time = (s: number) => `${s.toFixed(s % 1 ? 1 : 0)}s`;

function Timeline({ t }: { t: Template }) {
  const beats = t.beats ?? [];
  const total = Math.max(t.duration_s, ...beats.map((b) => b.t1), 1);
  const roles = [...new Set(beats.map((b) => b.role))];
  return (
    <div className="space-y-2">
      <div className="flex h-6 w-full overflow-hidden rounded-md border">
        {beats.map((b, i) => (
          <div key={i} title={`${humanize(b.role)} ${time(b.t0)}-${time(b.t1)}`}
            className={`${ROLE_COLORS[b.role] ?? "bg-slate-300"} border-r border-background/60`}
            style={{ width: `${((b.t1 - b.t0) / total) * 100}%` }} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {roles.map((r) => (
          <span key={r} className="inline-flex items-center gap-1"><span className={`size-2.5 rounded-sm ${ROLE_COLORS[r] ?? "bg-slate-300"}`} />{humanize(r)}</span>
        ))}
      </div>
    </div>
  );
}

function Editable({ t }: { t: Template }) {
  const channels = useChannels();
  const save = useUpdateTemplate(t.id);
  const [name, setName] = useState(t.name);
  const [chs, setChs] = useState(t.channels);
  const [notes, setNotes] = useState(t.notes ?? "");
  const dirty = name !== t.name || notes !== (t.notes ?? "") || chs.join() !== t.channels.join();
  return (
    <Card>
      <CardContent className="space-y-3">
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground" htmlFor="tpl-name">Name</label>
          <Input id="tpl-name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">Channels that write on it</p>
          <ToggleGroup multiple variant="outline" size="sm" className="flex-wrap" value={chs} onValueChange={setChs}>
            {(channels.data ?? []).map((c) => <ToggleGroupItem key={c.id} value={c.id}>{c.name}</ToggleGroupItem>)}
          </ToggleGroup>
        </div>
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground" htmlFor="tpl-notes">Notes</label>
          <Textarea id="tpl-notes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        <Button size="sm" disabled={!dirty || !name.trim() || !chs.length || save.isPending}
          onClick={() => save.mutate({ name: name.trim(), channels: chs, notes })}>Save</Button>
      </CardContent>
    </Card>
  );
}

function Actions({ t }: { t: Template }) {
  const reread = useRereadTemplate(t.id);
  const del = useDeleteTemplate(t.id);
  const [taskId, setTaskId] = useState<string | null>(null);
  const task = useTaskById(taskId);
  const running = !!task && (task.status === "queued" || task.status === "running");
  const [open, setOpen] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" disabled={reread.isPending || running} onClick={() => reread.mutate(undefined, { onSuccess: (x) => setTaskId(x.id) })}>
        {reread.isPending || running ? <Loader2 className="animate-spin" /> : <RefreshCw />} {running ? task?.step : "Read again"}
      </Button>
      <Button variant="outline" onClick={() => setOpen(true)}><Trash2 /> Delete</Button>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this template?</AlertDialogTitle>
            <AlertDialogDescription>“{t.name || t.id}” and its downloaded reel are removed. Stories already written keep their words.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction onClick={() => del.mutate()}>Delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

const day = (v: string | null | undefined) => (v ? v.slice(0, 10) : "");
const PULL: Record<string, string> = { everyone: "Everyone", most: "Most people", niche: "A niche" };

function Uses({ t }: { t: Template }) {
  const loop = t.loop;
  const from = t.from_post;
  if (!loop && !from) return null;
  const uses = loop?.uses ?? [];
  const showPull = uses.some((u) => u.pull);
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Uses</CardTitle></CardHeader>
      <CardContent className="space-y-3 text-sm">
        {t.own && from && (
          <p className="text-muted-foreground">
            From our post {from.post} on {from.channel}
            {from.x != null && `, ${from.x.toFixed(1)}x usual`}
            {from.posted_at && `, posted ${day(from.posted_at)}`}
          </p>
        )}
        {loop?.rest.resting && loop.rest.text && <Alert><AlertDescription>{loop.rest.text}</AlertDescription></Alert>}
        {loop?.remake.own && loop.remake.text && <Alert><AlertDescription>{loop.remake.text}</AlertDescription></Alert>}
        {uses.length === 0 ? (
          <p className="text-muted-foreground">No stories written on it yet.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead><TableHead>Story</TableHead><TableHead>Written</TableHead><TableHead>Posted</TableHead>
                <TableHead className="text-right">Sends /1k</TableHead><TableHead className="text-right">x usual</TableHead>
                {showPull && <TableHead>Pull</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {uses.map((u, i) => (
                <TableRow key={`${u.story}-${i}`}>
                  <TableCell>{i + 1}</TableCell>
                  <TableCell className="whitespace-normal">
                    {u.archived ? (
                      <>{u.title} <Badge variant="outline" className="text-muted-foreground">archived</Badge></>
                    ) : (
                      <Link href={`/stories/${encodeURIComponent(u.story)}`} className="underline underline-offset-4">{u.title}</Link>
                    )}
                  </TableCell>
                  <TableCell>{day(u.made_at)}</TableCell>
                  <TableCell>{u.posted ? day(u.posted_at) || "posted" : <span className="text-muted-foreground">not posted</span>}</TableCell>
                  <TableCell className="text-right tabular-nums">{u.per_1k != null ? u.per_1k.toFixed(1) : "–"}</TableCell>
                  <TableCell className="text-right"><XBadge state={u.state} x={u.x} /></TableCell>
                  {showPull && <TableCell title={u.pull?.why}>{u.pull ? (PULL[u.pull.level] ?? u.pull.level) : ""}</TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function Body({ t }: { t: Template }) {
  const pace = t.pace_wps != null;
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <div className="space-y-4">
        <Uses t={t} />
        <Editable key={`${t.id}-${t.made_at}`} t={t} />
        <Section title="Premise"><p>{t.premise}</p><Row label="Told by">{toldByLabel(t.told_by)}</Row></Section>
        <Section title="Hook">
          <Row label="Type">{plainLabel(t.hook?.type)}</Row>
          <Row label="Shape">{t.hook?.shape}</Row>
          <Row label="First picture">{t.hook?.first_picture}</Row>
          <Row label="Card">{t.hook?.card}</Row>
        </Section>
        <Section title="Want">{t.want}</Section>
        <Section title="Open loops"><List items={t.open_loops} /></Section>
        <Section title="Climax">{t.climax}</Section>
        <Section title="Ending"><Row label="Type">{plainLabel(t.ending?.type)}</Row><Row label="Shape">{t.ending?.shape}</Row></Section>
        <Section title="Ask">
          <Row label="Kind">{askLabel(t.ask?.kind)}</Row><Row label="Shape">{t.ask?.shape}</Row><Row label="Text">{t.ask?.text}</Row>
        </Section>
      </div>
      <div className="space-y-4">
        {!!t.beats?.length && (
          <Card>
            <CardHeader><CardTitle className="text-base">Beats</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <Timeline t={t} />
              <Table>
                <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Role</TableHead><TableHead>Shape</TableHead><TableHead>On screen</TableHead></TableRow></TableHeader>
                <TableBody>
                  {t.beats.map((b, i) => (
                    <TableRow key={i}>
                      <TableCell className="whitespace-nowrap">{time(b.t0)}–{time(b.t1)}</TableCell>
                      <TableCell><Badge variant="secondary">{humanize(b.role)}</Badge></TableCell>
                      <TableCell className="whitespace-normal">{b.shape}</TableCell>
                      <TableCell className="whitespace-normal text-muted-foreground">{b.on_screen}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        )}
        {!!t.on_screen?.length && (
          <Section title="On screen devices">
            <ul className="space-y-1">{t.on_screen.map((d, i) => <li key={i}><Badge variant="outline">{humanize(d.device)}</Badge> {d.use}</li>)}</ul>
          </Section>
        )}
        <Section title="Humour">{t.humour}</Section>
        <Section title="Why it works"><List items={t.why_it_works} /></Section>
        <Section title="Lessons"><List items={t.lessons} /></Section>
        {pace && (
          <Section title="Pace">
            <Row label="Words a second">{t.pace_wps?.toFixed(2)}</Row>
            <Row label="Words a sentence">{t.sentence_words?.toFixed(1)}</Row>
            <Row label="Fragment share">{t.fragment_share != null ? `${Math.round(t.fragment_share * 100)} %` : ""}</Row>
          </Section>
        )}
        {!!t.transcript?.length && (
          <details className="rounded-xl border p-4">
            <summary className="cursor-pointer text-sm font-semibold">Transcript</summary>
            <ul className="mt-2 space-y-1 text-sm">
              {t.transcript.map((l, i) => (
                <li key={i}><span className="text-xs text-muted-foreground">{time(l.t)} {l.speaker}</span> {l.text}</li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </div>
  );
}

export default function TemplatePage() {
  const id = String(useRouter().query.id ?? "");
  const q = useTemplate(id);
  const t = q.data;
  return (
    <>
      <Head><title>{t?.name ?? "Template"} · ReelGen</title></Head>
      <div className="space-y-5 p-4 md:p-6">
        <PageHeader icon={LayoutTemplate} title={t?.name || "Template"}
          description={t ? (
            <span className="flex flex-wrap items-center gap-x-3">
              <Link href="/templates" className="underline">All templates</Link>
              {t.account && <span>@{t.account}</span>}
              <span>{compact(t.stats?.likes)} likes · {compact(t.stats?.comments)} comments{t.stats?.views != null && ` · ${compact(t.stats.views)} views`}</span>
              <span>{Math.round(t.duration_s)} s</span>
              <a href={t.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline">Open the reel <ExternalLink className="size-3" /></a>
            </span>
          ) : undefined}
          actions={t && <Actions t={t} />} />
        {q.isPending ? <Skeleton className="h-64 w-full rounded-xl" /> : q.isError ? (
          <Empty className="border"><EmptyHeader><EmptyTitle>Couldn’t load this template</EmptyTitle><EmptyDescription>{q.error.message}</EmptyDescription></EmptyHeader></Empty>
        ) : <Body t={q.data} />}
      </div>
    </>
  );
}
