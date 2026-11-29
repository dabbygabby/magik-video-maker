import { useState } from "react";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { Waves } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/page-header";
import { useChannels } from "@/features/channels/hooks";
import { useFinderCandidates } from "@/features/reel-study/finder-hooks";
import { useNewWave, useWaves } from "@/features/waves/hooks";
import { WaveStatusBadge } from "@/features/waves/status-badge";
import type { WaveSummary } from "@/features/waves/types";
import { relativeTime } from "@/lib/format";

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

function FinderPicker({ channel, links, setLinks }: { channel: string; links: string; setLinks: (v: string) => void }) {
  const finder = useFinderCandidates(channel || null);
  const rows = (finder.data?.candidates ?? [])
    .filter((c) => c.status === "new" || c.status === "approved")
    .sort((a, b) => (b.posted ?? "").localeCompare(a.posted ?? ""));
  if (!channel || !rows.length) return null;
  const lines = links.split("\n").map((l) => l.trim());
  const toggle = (url: string, on: boolean) => {
    const rest = lines.filter((l) => l && l !== url);
    setLinks((on ? [...rest, url] : rest).join("\n"));
  };
  return (
    <div className="space-y-1">
      <p className="text-sm font-medium">Pick from the reel finder</p>
      <ul className="max-h-64 space-y-1 overflow-y-auto rounded-lg border p-2">
        {rows.map((c) => (
          <li key={c.id}>
            <label className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-0.5 text-sm">
              <input type="checkbox" checked={lines.includes(c.url)} onChange={(e) => toggle(c.url, e.target.checked)} />
              <span className="min-w-40 flex-1 truncate font-medium">{c.title}</span>
              {c.views != null && <span>{compact.format(c.views)} views</span>}
              {c.views_vs_usual != null && <span>{Math.round(c.views_vs_usual)}x usual</span>}
              {c.posted && <span className="text-xs text-muted-foreground">{c.posted}</span>}
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}

const selectCls = "h-8 w-full max-w-xs rounded-lg border border-input bg-transparent px-2 text-sm";

function NewWaveCard() {
  const router = useRouter();
  const channels = useChannels();
  const start = useNewWave();
  const [channel, setChannel] = useState("");
  const [topic, setTopic] = useState("");
  const [links, setLinks] = useState("");
  const proofs = links.split("\n").map((l) => l.trim()).filter(Boolean);
  const ok = !!channel && topic.trim().length > 0 && proofs.length > 0;

  return (
    <Card>
      <CardHeader><CardTitle>New wave</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          A wave is a topic breaking out on short video right now. Add a few proof reels. Claude plans 5 stand-alone
          story angles (the first retells the biggest proof reel in our own world, the other 4 are new), and the studio
          writes all 5 scripts on its own. You only read them and approve or reject each one.
        </p>
        <select className={selectCls} value={channel} onChange={(e) => setChannel(e.target.value)} aria-label="Channel">
          <option value="">Pick a channel</option>
          {channels.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. The bangle seller" aria-label="Topic" />
        <FinderPicker channel={channel} links={links} setLinks={setLinks} />
        <Textarea rows={5} value={links} onChange={(e) => setLinks(e.target.value)}
          placeholder="Proof reels, one link per line (YouTube Shorts or Instagram reels)" aria-label="Proof reels" />
        <Button disabled={!ok || start.isPending}
          onClick={() => start.mutate({ channel, topic: topic.trim(), proofs }, { onSuccess: (r) => router.push(`/waves/${encodeURIComponent(r.wave.id)}`) })}>
          Start the wave
        </Button>
      </CardContent>
    </Card>
  );
}

function WaveRow({ w }: { w: WaveSummary }) {
  const c = w.counts;
  const extra = [c.approved && `${c.approved} approved`, c.rejected && `${c.rejected} rejected`, c.made && `${c.made} made`, c.making && `${c.making} making`, c.failed && `${c.failed} failed`]
    .filter(Boolean).join(", ");
  return (
    <Card size="sm">
      <CardContent className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <Link href={`/waves/${encodeURIComponent(w.id)}`} className="min-w-40 flex-1 font-medium underline-offset-2 hover:underline">
          {w.topic}
        </Link>
        <span className="text-sm text-muted-foreground">{w.channel}</span>
        <WaveStatusBadge status={w.status} />
        <span className="text-sm">
          {c.ready} of {c.angles} scripts ready{extra ? ` (${extra})` : ""}
        </span>
        {w.made_at && <span className="text-xs text-muted-foreground">{relativeTime(w.made_at)}</span>}
      </CardContent>
    </Card>
  );
}

export default function WavesPage() {
  const waves = useWaves();
  return (
    <div className="space-y-6">
      <Head><title>Waves · ReelGen</title></Head>
      <PageHeader icon={Waves} title="Waves" description="Ride a topic that is breaking out right now: 5 scripts, ready to read." />
      <NewWaveCard />
      <div className="space-y-2">
        {waves.isPending ? (
          <Skeleton className="h-16 w-full" />
        ) : !waves.data?.length ? (
          <Empty className="border">
            <EmptyHeader>
              <EmptyTitle>No waves yet</EmptyTitle>
              <EmptyDescription>Start one above with a topic and a few proof reels.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          waves.data.map((w) => <WaveRow key={w.id} w={w} />)
        )}
      </div>
    </div>
  );
}
