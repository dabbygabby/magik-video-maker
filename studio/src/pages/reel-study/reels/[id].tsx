import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { ArrowLeft, Film } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { AdviceItem } from "@/components/reel-study/advice-item";
import { AnatomyView } from "@/components/reel-study/anatomy-view";
import { Lead, LAYER_LABEL, clock, dateOnly, fixed, handle, percent } from "@/components/reel-study/format";
import { ReelStats } from "@/components/reel-study/reel-stats";
import { ReelVideo } from "@/components/reel-study/reel-video";
import { RoundCard } from "@/components/reel-study/round-card";
import { JobLink } from "@/components/reel-study/format";
import { CommentsSummary } from "@/components/reel-study/comments-summary";
import { useReelComments } from "@/features/reel-study/finder-hooks";
import { useStudyAdvice, useStudyReel, useStudyStartTask } from "@/features/reel-study/hooks";
import type { StudyLayers, StudyReel } from "@/lib/api/types";

function Pair({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-sm font-medium tabular-nums">{children}</div>
    </div>
  );
}

function Score({ reel, layers }: { reel: StudyReel; layers: StudyLayers | null }) {
  return (
    <Card>
      <CardHeader><CardTitle>Score</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
          <Pair label="Book total">{fixed(reel.book_total)}</Pair>
          <Pair label="Plain Claude total">{fixed(reel.twin_total)}</Pair>
          <Pair label="Lead"><Lead value={reel.lead} /></Pair>
          <Pair label="Hook: book / plain Claude">{fixed(reel.hook_book)} / {fixed(reel.hook_twin)}</Pair>
          <Pair label="Hook lead"><Lead value={reel.hook_lead} /></Pair>
          <Pair label="Endings right: book / plain Claude">{percent(reel.book_ends)} / {percent(reel.twin_ends)}</Pair>
        </div>
        {layers && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Layer</TableHead>
                <TableHead className="text-right">Book</TableHead>
                <TableHead className="text-right">Plain Claude</TableHead>
                <TableHead className="text-right">Difference</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(Object.keys(LAYER_LABEL) as (keyof typeof LAYER_LABEL)[]).map((k) => (
                <TableRow key={k}>
                  <TableCell>{LAYER_LABEL[k]}</TableCell>
                  <TableCell className="text-right tabular-nums">{fixed(layers.book[k])}</TableCell>
                  <TableCell className="text-right tabular-nums">{fixed(layers.twin[k])}</TableCell>
                  <TableCell className="text-right"><Lead value={layers.book[k] - layers.twin[k]} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function CommentsSection({ id }: { id: string }) {
  const comments = useReelComments(id);
  if (!comments.data) return null;
  return (
    <Card>
      <CardHeader><CardTitle>Comments</CardTitle></CardHeader>
      <CardContent><CommentsSummary data={comments.data} /></CardContent>
    </Card>
  );
}

function AdviceTab({ id }: { id: string }) {
  const advice = useStudyAdvice(id);
  const start = useStudyStartTask();
  if (advice.isPending) return <Skeleton className="h-40 w-full rounded-xl" />;
  if (advice.isError)
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyTitle>Not checked yet</EmptyTitle>
          <EmptyDescription>We haven’t checked whether this reel teaches content creation.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button disabled={start.isPending} onClick={() => start.mutate("advice")}>
            {start.isPending && <Spinner />} Check creator advice
          </Button>
        </EmptyContent>
      </Empty>
    );
  const a = advice.data;
  return (
    <div className="space-y-4">
      <p className="text-sm">
        Teaches making content: <strong>{a.teaches ? "yes" : "no"}</strong>{" "}
        <span className="text-muted-foreground">(p = {a.teaches_p.toFixed(2)})</span>
      </p>
      {!a.teaches && <p className="text-sm text-muted-foreground">This reel doesn’t teach making content.</p>}
      {a.items.map((item) => <AdviceItem key={item.id} item={item} />)}
    </div>
  );
}

export default function ReelPage() {
  const { query, isReady } = useRouter();
  const id = isReady && typeof query.id === "string" ? query.id : null;
  const detail = useStudyReel(id);

  let body: React.ReactNode;
  let header: React.ReactNode = <PageHeader icon={Film} title={id ?? "Reel"} />;
  if (!id || detail.isPending) {
    body = <Skeleton className="h-96 w-full rounded-xl" />;
  } else if (detail.isError) {
    body = <LoadError what="this reel" error={detail.error} onRetry={() => detail.refetch()} retrying={detail.isFetching} />;
  } else {
    const { reel, layers, rounds } = detail.data;
    header = (
      <PageHeader
        icon={Film}
        title={`${reel.id} · ${handle(reel.creator)}`}
        description={`${reel.format ?? "Unknown type"} · ${clock(reel.duration)} · played ${dateOnly(reel.played)} · rulebook v${reel.rulebook_version ?? "—"}`}
      />
    );
    body =
      reel.status === "in_play" ? (
        <Alert>
          <AlertDescription>
            This reel is being played. Its rounds stay hidden until the game unlocks them.
            {reel.job_id && <> <JobLink id={reel.job_id}>See its job</JobLink>.</>}
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="grid items-start gap-6 lg:grid-cols-[auto_1fr]">
            {reel.job_id && (
              <ReelVideo jobId={reel.job_id} />
            )}
            <div className="min-w-0 space-y-6">
              <Score reel={reel} layers={layers} />
              {reel.job_id ? (
                <ReelStats jobId={reel.job_id} />
              ) : (
                <p className="text-sm text-muted-foreground">No Instagram stats: this reel was added before stats were kept.</p>
              )}
            </div>
          </div>
          <CommentsSection id={reel.id} />
          <Tabs defaultValue="rounds">
            <TabsList>
              <TabsTrigger value="rounds">Rounds</TabsTrigger>
              <TabsTrigger value="anatomy">Anatomy</TabsTrigger>
              <TabsTrigger value="advice">Creator advice</TabsTrigger>
            </TabsList>
            <TabsContent value="rounds" className="space-y-4 pt-4">
              {rounds.map((r) => <RoundCard key={r.round} round={r} />)}
            </TabsContent>
            <TabsContent value="anatomy" className="pt-4"><AnatomyView id={reel.id} /></TabsContent>
            <TabsContent value="advice" className="pt-4"><AdviceTab id={reel.id} /></TabsContent>
          </Tabs>
        </>
      );
  }

  return (
    <>
      <Head><title>{`${id ?? "Reel"} · ReelGen studio`}</title></Head>
      <div className="mx-auto max-w-[1800px] space-y-6">
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link href="/reel-study/reels" />}>
          <ArrowLeft /> All reels
        </Button>
        {header}
        {body}
      </div>
    </>
  );
}
