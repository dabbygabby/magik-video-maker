import { useMemo, useState } from "react";
import Head from "next/head";
import { useRouter } from "next/router";
import { ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { OptionSelect } from "@/components/library/option-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { FinderChannelBar } from "@/components/reel-study/finder-channel-bar";
import { ScreenedOutTable, ShortlistTable } from "@/components/reel-study/shortlist-table";
import {
  useFinderApprove,
  useFinderCandidates,
  useFinderChannels,
  useFinderReject,
} from "@/features/reel-study/finder-hooks";

type View = "new" | "approved" | "rejected" | "screened";

function ChannelShortlist({ cid }: { cid: string }) {
  const q = useFinderCandidates(cid);
  const approve = useFinderApprove(cid);
  const reject = useFinderReject(cid);
  const [view, setView] = useState<View>("new");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);

  const data = q.data;
  const rows = useMemo(
    () => (data ? data.candidates.filter((c) => c.status === (view === "screened" ? "" : view)) : []),
    [data, view],
  );
  if (q.isError) return <LoadError what="the shortlist" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  if (!data) return <Skeleton className="h-64 w-full" />;

  const { channel: ch } = data;
  const selected = new Set([...picked].filter((id) => data.candidates.some((c) => c.id === id && c.status === "new")));
  const n = selected.size;
  const tooMany = n > ch.week.left;
  const counts = ch.counts;

  return (
    <div className="space-y-4">
      <FinderChannelBar ch={ch} />
      <Tabs value={view} onValueChange={(v) => { setView(v as View); setPicked(new Set()); }}>
        <TabsList>
          <TabsTrigger value="new">New ({counts.new})</TabsTrigger>
          <TabsTrigger value="approved">Approved ({counts.approved})</TabsTrigger>
          <TabsTrigger value="rejected">Not for us ({counts.rejected})</TabsTrigger>
          <TabsTrigger value="screened">Screened out ({counts.screened_out})</TabsTrigger>
        </TabsList>
      </Tabs>
      {view === "screened" ? (
        <ScreenedOutTable rows={data.screened_out} />
      ) : (
        <ShortlistTable cid={cid} view={view} rows={rows} selected={selected} onSelected={setPicked} />
      )}

      {n > 0 && (
        <div className="sticky bottom-4 z-10 flex items-center justify-between gap-3 rounded-lg border bg-background px-4 py-3 shadow-lg">
          <span className="text-sm tabular-nums">{n} selected</span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              disabled={reject.isPending}
              onClick={() => reject.mutate({ ids: [...selected] }, { onSuccess: () => setPicked(new Set()) })}
            >
              Not for us
            </Button>
            {tooMany ? (
              <Tooltip>
                <TooltipTrigger render={<span tabIndex={0} />}>
                  <Button disabled>Approve {n}</Button>
                </TooltipTrigger>
                <TooltipContent>Only {ch.week.left} left this week (cap {ch.week.cap})</TooltipContent>
              </Tooltip>
            ) : (
              <Button disabled={approve.isPending} onClick={() => setConfirm(true)}>Approve {n}</Button>
            )}
          </div>
        </div>
      )}
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Approve {n} reels for the full study?</AlertDialogTitle>
            <AlertDialogDescription>
              Each one is downloaded and played through the prediction game, which costs many Opus calls. They play one at a time, in order.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Not yet</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                approve.mutate([...selected], { onSuccess: () => setPicked(new Set()) });
                setConfirm(false);
              }}
            >
              Approve {n}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

export default function ShortlistPage() {
  const router = useRouter();
  const channels = useFinderChannels();
  const list = channels.data;
  const asked = typeof router.query.channel === "string" ? router.query.channel : null;
  const cid = list ? (list.find((c) => c.id === asked)?.id ?? list[0]?.id ?? null) : null;

  const choose = (id: string) =>
    router.replace({ pathname: router.pathname, query: { ...router.query, channel: id } }, undefined, { shallow: true });

  return (
    <>
      <Head><title>Shortlist · ReelGen studio</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <PageHeader
          icon={ListChecks}
          title="Shortlist"
          description="Winning reels in each channel's genre, found on YouTube Shorts (and Instagram seed creators through the research account) and screened cheaply. Tick the ones worth studying: approved reels join the study queue, up to the channel's weekly cap."
        />
        {channels.isError ? (
          <LoadError what="the channels" error={channels.error} onRetry={() => channels.refetch()} retrying={channels.isFetching} />
        ) : !list ? (
          <Skeleton className="h-64 w-full" />
        ) : list.length === 0 ? (
          <Empty className="border">
            <EmptyHeader>
              <EmptyTitle>No channels yet</EmptyTitle>
              <EmptyDescription>
                Make a channel on the Channels page and give it search words and seed creators; its finder settings live in library/channels/&lt;id&gt;.json.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <>
            {list.length > 4 ? (
              <OptionSelect className="w-64" value={cid} onValueChange={choose} items={list.map((c) => ({ value: c.id, label: c.name }))} />
            ) : (
              <Tabs value={cid} onValueChange={(v) => choose(v as string)}>
                <TabsList>
                  {list.map((c) => <TabsTrigger key={c.id} value={c.id}>{c.name}</TabsTrigger>)}
                </TabsList>
              </Tabs>
            )}
            {cid && <ChannelShortlist key={cid} cid={cid} />}
          </>
        )}
      </div>
    </>
  );
}
