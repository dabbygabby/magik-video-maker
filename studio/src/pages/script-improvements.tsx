import { useState } from "react";
import Head from "next/head";
import { Sparkles, WandSparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { ReviewTab } from "@/components/playbook/review-tab";
import { TrialTab } from "@/components/playbook/trial-tab";
import { VersionsTab } from "@/components/playbook/versions-tab";
import { usePublishPlaybook, useRefreshImprovements, useScriptImprovements, useSuggestMarks } from "@/features/playbook/hooks";
import { relativeTime } from "@/lib/format";
import type { ScriptImprovements } from "@/lib/api/types";

function PublishDialog({ next, disabled }: { next: number; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const publish = usePublishPlaybook();
  return (
    <>
      <Button disabled={disabled} onClick={() => setOpen(true)}>Publish v{next}</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Publish v{next}</DialogTitle>
            <DialogDescription>The script step will use this version from now on.</DialogDescription>
          </DialogHeader>
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed in this version?" rows={3} />
          <DialogFooter>
            <Button
              disabled={publish.isPending}
              onClick={() =>
                publish.mutate({ note }, { onSuccess: () => { setOpen(false); setNote(""); } })
              }
            >
              {publish.isPending && <Spinner />} Publish
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function Counts({ data }: { data: ScriptImprovements }) {
  const c = data.counts;
  return (
    <div className="flex flex-wrap gap-2">
      <Badge variant="secondary">{c.fits} fits</Badge>
      <Badge variant="secondary">{c.covered} already covered</Badge>
      <Badge variant="secondary">{c.not_applicable} doesn’t apply</Badge>
      <Badge variant="secondary">{c.clashes} clashes</Badge>
      <Badge variant="outline">{c.unmarked} unmarked</Badge>
      <Badge>{c.on} switched on</Badge>
    </div>
  );
}

function SourceLine({ data }: { data: ScriptImprovements }) {
  const { source } = data;
  if (!source) return null;
  return (
    <p className="text-sm text-muted-foreground">
      From {source.reels ?? 0} reels taken apart · playbook v{source.playbook_version ?? "?"} · rulebook v{source.rulebook_version ?? "?"}
      {data.fetched_at && <> · fetched {relativeTime(data.fetched_at)}</>}
      {data.marked_at && <> · marked {relativeTime(data.marked_at)}</>}
    </p>
  );
}

export default function ScriptImprovementsPage() {
  const q = useScriptImprovements();
  const refresh = useRefreshImprovements();
  const marks = useSuggestMarks();

  const data = q.data;
  const marking = data?.running?.action === "playbook_marks";

  const actions = data && (
    <div className="flex flex-wrap justify-end gap-2">
      <Button variant="outline" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
        {refresh.isPending && <Spinner />} Refresh from reel study
      </Button>
      <Button variant="outline" disabled={marking || marks.isPending || data.items.length === 0} onClick={() => marks.mutate()}>
        {marking || marks.isPending ? <Spinner /> : <WandSparkles />}
        {marking ? "Suggesting marks…" : "Suggest marks"}
      </Button>
      <PublishDialog next={(data.current ?? 0) + 1} disabled={data.counts.on === 0} />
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
    body = <LoadError what="the script improvements" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  } else {
    const d = q.data;
    body = (
      <div className="space-y-4">
        <SourceLine data={d} />
        {d.running && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Spinner /> {d.running.label}: {d.running.step}
          </p>
        )}
        {d.items.length === 0 ? (
          <Empty className="border">
            <EmptyHeader>
              <EmptyMedia variant="icon"><Sparkles /></EmptyMedia>
              <EmptyTitle>No playbook yet</EmptyTitle>
              <EmptyDescription>Press “Refresh from reel study” to bring in the lessons from the reels taken apart.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <Counts data={d} />
        )}
        <Tabs defaultValue="review" className="gap-4">
          <TabsList>
            <TabsTrigger value="review">Review</TabsTrigger>
            <TabsTrigger value="versions">Published versions</TabsTrigger>
            <TabsTrigger value="trial">Try it on a story</TabsTrigger>
          </TabsList>
          <TabsContent value="review">
            <ReviewTab items={d.items} />
          </TabsContent>
          <TabsContent value="versions">
            <VersionsTab versions={d.versions} />
          </TabsContent>
          <TabsContent value="trial">
            <TrialTab trials={d.trials} running={d.running} />
          </TabsContent>
        </Tabs>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>Script improvements · ReelGen studio</title>
      </Head>
      <PageHeader
        icon={Sparkles}
        title="Script improvements"
        description="Lessons from winning reels (the reel-study playbook): review them, switch on what fits our story reels, publish a version the script step uses."
        actions={actions}
      />
      {body}
    </div>
  );
}
