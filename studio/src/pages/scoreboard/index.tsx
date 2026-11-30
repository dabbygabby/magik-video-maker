import { useState } from "react";
import Head from "next/head";
import { useRouter } from "next/router";
import { Plus, RefreshCw, Trophy, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { AddRecordingDialog } from "@/components/scoreboard/add-recording-dialog";
import { BarCard } from "@/components/scoreboard/bar-card";
import { FormatsTable } from "@/components/scoreboard/formats-table";
import { PullCard } from "@/components/scoreboard/pull-card";
import { PostDialog } from "@/components/scoreboard/post-dialog";
import { ReadsList } from "@/components/scoreboard/reads-list";
import { ReelsTable } from "@/components/scoreboard/reels-table";
import { YoutubeDialog } from "@/components/scoreboard/youtube-dialog";
import { useBoard, useScoreChannels } from "@/features/scoreboard/hooks";
import type { BoardPost } from "@/features/scoreboard/types";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export default function ScoreboardPage() {
  const router = useRouter();
  const channels = useScoreChannels();
  const list = channels.data;
  const asked = typeof router.query.channel === "string" ? router.query.channel : null;
  const cid = list ? (list.find((c) => c.id === asked)?.id ?? list[0]?.id ?? null) : null;
  const board = useBoard(cid);
  const [addOpen, setAddOpen] = useState(false);
  const [ytOpen, setYtOpen] = useState(false);
  const [editing, setEditing] = useState<{ post: BoardPost | null } | null>(null);

  const choose = (id: string) =>
    router.replace({ pathname: router.pathname, query: { ...router.query, channel: id } }, undefined, { shallow: true });
  const b = board.data;

  return (
    <>
      <Head><title>Scoreboard · ReelGen studio</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <PageHeader
          icon={Trophy}
          title="Scoreboard"
          description="Every posted reel's numbers on Instagram and YouTube, and how each format does against the bar set before the test."
          actions={
            <div className="flex gap-2">
              <Button disabled={!list?.length} onClick={() => setAddOpen(true)}><Upload /> Add a recording</Button>
              <Button variant="outline" disabled={!list?.length} onClick={() => setYtOpen(true)}><RefreshCw /> Refresh YouTube</Button>
            </div>
          }
        />
        {channels.isError ? (
          <LoadError what="the channels" error={channels.error} onRetry={() => channels.refetch()} retrying={channels.isFetching} />
        ) : !list ? (
          <Skeleton className="h-64 w-full" />
        ) : list.length === 0 ? (
          <Empty className="border">
            <EmptyHeader>
              <EmptyTitle>Add a channel first</EmptyTitle>
              <EmptyDescription>The scoreboard follows each channel&apos;s reels. Make one on the Channels page.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <>
            <Tabs value={cid} onValueChange={(v) => choose(v as string)}>
              <TabsList>{list.map((c) => <TabsTrigger key={c.id} value={c.id}>{c.name}</TabsTrigger>)}</TabsList>
            </Tabs>
            {board.isError ? (
              <LoadError what="the scoreboard" error={board.error} onRetry={() => board.refetch()} retrying={board.isFetching} />
            ) : (
              <>
                <BarCard key={cid} board={b} />
                {!b ? (
                  <Skeleton className="h-64 w-full" />
                ) : (
                  <>
                    <Section title="Formats">
                      {b.formats.length ? <FormatsTable rows={b.formats} /> : <p className="text-sm text-muted-foreground">No formats to compare yet.</p>}
                    </Section>
                    {b.pull && <PullCard pull={b.pull} />}
                    <Section title="Reels">
                      <div className="flex justify-end">
                        <Button variant="outline" size="sm" onClick={() => setEditing({ post: null })}><Plus /> New post</Button>
                      </div>
                      {b.posts.length ? (
                        <ReelsTable cid={b.channel.id} posts={b.posts} onEdit={(p) => setEditing({ post: p })} />
                      ) : (
                        <Empty className="border">
                          <EmptyHeader>
                            <EmptyTitle>No reels yet</EmptyTitle>
                            <EmptyDescription>
                              No reels yet. Add a recording, or run <code>python -m reelgen.scoreboard backfill</code>.
                            </EmptyDescription>
                          </EmptyHeader>
                        </Empty>
                      )}
                    </Section>
                    <Section title="Reads"><ReadsList board={b} /></Section>
                    {editing && (
                      <PostDialog board={b} post={editing.post} open onOpenChange={(o) => !o && setEditing(null)} />
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
      </div>
      <AddRecordingDialog open={addOpen} onOpenChange={setAddOpen} channels={list ?? []} channelId={cid} />
      <YoutubeDialog open={ytOpen} onOpenChange={setYtOpen} board={b} />
    </>
  );
}
