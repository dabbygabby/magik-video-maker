import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { CalendarDays, ExternalLink, Loader2, Pencil, RefreshCw, Sparkles, X, Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { PullBadge, RemakeBadge } from "@/components/stories/pull-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/page-header";
import { useChannels } from "@/features/channels/hooks";
import {
  useAddViewerStory, useApproveIdea, useMakePlan, usePlanTask, usePlans, useRejectIdea, useReplaceIdea, useViewerStories,
} from "@/features/plans/hooks";
import { DAY_LABELS, FORMAT_OPTIONS, SOURCE_LABELS, type IdeaEdits, type PlanIdea, type WeekPlan } from "@/features/plans/types";
import { MECHANICS, mechanicLabel } from "@/features/stories/mechanics";
import { storyHref } from "@/features/stories/steps";
import type { Channel, StoryMechanic } from "@/lib/api/types";
import { humanize } from "@/lib/format";

const selectCls = "h-8 rounded-lg border border-input bg-transparent px-2 text-sm";

function sourceLink(i: PlanIdea) {
  if (i.source_kind === "web" && /^https?:\/\//.test(i.source_ref)) {
    return (
      <a href={i.source_ref} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline">
        {SOURCE_LABELS.web} <ExternalLink className="size-3" />
      </a>
    );
  }
  if (i.source_kind === "study") {
    return (
      <Link href="/reel-study/reels" className="underline">
        {SOURCE_LABELS.study} · {i.source_ref}
      </Link>
    );
  }
  return <span>{SOURCE_LABELS[i.source_kind]} · {i.source_ref}</span>;
}

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <p className="text-sm">
      <span className="text-muted-foreground">{label}: </span>
      {children}
    </p>
  );
}

function IdeaCard({ cid, plan, idea, busy }: { cid: string; plan: WeekPlan; idea: PlanIdea; busy: boolean }) {
  const approve = useApproveIdea(cid, plan.week);
  const reject = useRejectIdea(cid, plan.week);
  const replace = useReplaceIdea(cid, plan.week);
  const [editing, setEditing] = useState(false);
  const [edits, setEdits] = useState<Required<IdeaEdits>>({
    title: idea.title, brief: idea.brief, format: idea.format, mechanic: idea.mechanic,
  });
  const open = idea.status === "proposed";

  return (
    <Card className={idea.status === "rejected" ? "opacity-50" : undefined}>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">{DAY_LABELS[idea.day - 1] ?? `Day ${idea.day}`}</Badge>
          <CardTitle className="min-w-40 flex-1">{idea.title}</CardTitle>
          <Badge variant="secondary">{humanize(idea.format)}</Badge>
          <Badge variant="secondary">{mechanicLabel(idea.mechanic)}</Badge>
          {idea.remake && <RemakeBadge />}
          {idea.status !== "proposed" && <Badge>{idea.status === "approved" ? "Approved" : "Rejected"}</Badge>}
        </div>
        {idea.pull && <div><PullBadge pull={idea.pull} /></div>}
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-sm">{idea.premise}</p>
        {idea.first && (
          <div className="text-sm">
            <p>Broke {idea.first.broke} · {idea.first.covered_by === 0 ? "no rival video yet" : `${idea.first.covered_by} rival videos`} · {idea.first.rivals}</p>
            {idea.first.why && <p className="text-xs text-muted-foreground">{idea.first.why}</p>}
          </div>
        )}
        <Line label="Opens">{idea.hook_line}</Line>
        <Line label="Twist">{idea.twist}</Line>
        <Line label="Ends on">{idea.end_question}</Line>
        <Line label="Sent to">{idea.send_to}</Line>
        <Line label="Source">{sourceLink(idea)}</Line>
        <Line label="Why">{idea.why}</Line>

        {editing && open && (
          <div className="space-y-2 rounded-lg border p-3">
            <Input value={edits.title} onChange={(e) => setEdits({ ...edits, title: e.target.value })} aria-label="Title" />
            <div className="flex flex-wrap gap-2">
              <select className={selectCls} value={edits.format} onChange={(e) => setEdits({ ...edits, format: e.target.value })} aria-label="Format">
                {FORMAT_OPTIONS.map((f) => <option key={f} value={f}>{humanize(f)}</option>)}
              </select>
              <select className={selectCls} value={edits.mechanic} aria-label="Mechanic"
                onChange={(e) => setEdits({ ...edits, mechanic: e.target.value as StoryMechanic })}>
                {MECHANICS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>
            </div>
            <Textarea rows={10} value={edits.brief} onChange={(e) => setEdits({ ...edits, brief: e.target.value })} aria-label="Brief" />
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          {idea.status === "approved" && idea.story_id && (
            <Button size="sm" nativeButton={false} render={<Link href={storyHref(idea.story_id)} />}>Open the story</Button>
          )}
          {open && (
            <>
              <Button size="sm" disabled={approve.isPending || busy}
                onClick={() => approve.mutate({ n: idea.n, edits: editing ? edits : undefined })}>
                <Check /> Approve
              </Button>
              <Button size="sm" variant="outline" onClick={() => setEditing(!editing)}><Pencil /> {editing ? "Done editing" : "Edit"}</Button>
              <Button size="sm" variant="outline" disabled={reject.isPending} onClick={() => reject.mutate(idea.n)}><X /> Reject</Button>
            </>
          )}
          {idea.status !== "approved" && (
            <Button size="sm" variant="ghost" disabled={replace.isPending || busy} onClick={() => replace.mutate(idea.n)}>
              <RefreshCw /> Replace
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function ViewerPanel({ cid }: { cid: string }) {
  const list = useViewerStories(cid);
  const add = useAddViewerStory(cid);
  const [text, setText] = useState("");
  return (
    <Card>
      <CardHeader><CardTitle>Viewers’ stories</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">Paste a DM or comment. Unused ones feed the next plan.</p>
        <Textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder="A story a viewer sent in…" />
        <Button size="sm" disabled={text.trim().length < 20 || add.isPending}
          onClick={() => add.mutate(text.trim(), { onSuccess: () => setText("") })}>
          Add story
        </Button>
        <ul className="space-y-2">
          {list.data?.map((v) => (
            <li key={v.n} className="rounded-lg border p-2 text-sm">
              <div className="mb-1 flex gap-2 text-xs text-muted-foreground">
                <span>#{v.n}</span>
                <span>{v.used ? `Used${v.used_in ? ` in week of ${v.used_in}` : ""}` : "Not used yet"}</span>
              </div>
              <p className="line-clamp-4 whitespace-pre-wrap">{v.text}</p>
            </li>
          ))}
          {list.data?.length === 0 && <li className="text-sm text-muted-foreground">No stories yet.</li>}
        </ul>
      </CardContent>
    </Card>
  );
}

function ChannelPlan({ channel }: { channel: Channel }) {
  const plans = usePlans(channel.id);
  const make = useMakePlan(channel.id);
  const running = usePlanTask(channel.name);
  const [week, setWeek] = useState<string | null>(null);
  const all = plans.data?.plans ?? [];
  const plan = all.find((p) => p.week === (week ?? plans.data?.this_week)) ?? (week ? undefined : all[0]);
  const thisWeek = plans.data?.this_week;
  const hasThisWeek = all.some((p) => p.week === thisWeek);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={make.isPending || !!running} onClick={() => make.mutate()}>
            {running ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {running ? running.step : hasThisWeek ? "Make this week’s plan again" : "Make this week’s plan"}
          </Button>
          {all.length > 1 && (
            <select className={selectCls} value={plan?.week ?? ""} onChange={(e) => setWeek(e.target.value)} aria-label="Week">
              {all.map((p) => <option key={p.week} value={p.week}>Week of {p.week}</option>)}
            </select>
          )}
        </div>
        {plans.isPending ? (
          <Skeleton className="h-40 w-full rounded-lg" />
        ) : !plan ? (
          <Empty className="border">
            <EmptyHeader>
              <EmptyTitle>No plan yet</EmptyTitle>
              <EmptyDescription>Claude proposes 7 ideas, one a day, each with a format and a mechanic to test.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              <span className="font-medium text-foreground">This week’s mix:</span>{" "}
              {plan.mix.map((m) => `${m.label} ${m.count}`).join(" · ")}
              <span> (aim: every format at least once, none more than twice)</span>
            </p>
            {plan.ideas.map((i) => <IdeaCard key={`${plan.week}-${i.n}-${i.title}`} cid={channel.id} plan={plan} idea={i} busy={!!running} />)}
          </>
        )}
      </div>
      <ViewerPanel cid={channel.id} />
    </div>
  );
}

export default function PlanPage() {
  const channels = useChannels();
  return (
    <>
      <Head><title>Weekly plan · ReelGen</title></Head>
      <div className="space-y-5 p-4 md:p-6">
        <PageHeader icon={CalendarDays} title="Weekly plan" description="Seven story ideas a channel for the week. Approve one and it becomes a story ready to make." />
        {channels.isPending ? (
          <Skeleton className="h-10 w-full rounded-lg" />
        ) : !channels.data?.length ? (
          <Empty className="border"><EmptyHeader><EmptyTitle>No channels yet</EmptyTitle></EmptyHeader></Empty>
        ) : (
          <Tabs defaultValue={channels.data[0].id}>
            <TabsList>
              {channels.data.map((c) => <TabsTrigger key={c.id} value={c.id}>{c.name}</TabsTrigger>)}
            </TabsList>
            {channels.data.map((c) => (
              <TabsContent key={c.id} value={c.id}><ChannelPlan channel={c} /></TabsContent>
            ))}
          </Tabs>
        )}
      </div>
    </>
  );
}
