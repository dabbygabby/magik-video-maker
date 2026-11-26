import { useState } from "react";
import Head from "next/head";
import { LayoutTemplate, Loader2, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { PageHeader } from "@/components/page-header";
import { TemplateCard } from "@/components/templates/template-card";
import { useChannels } from "@/features/channels/hooks";
import { useAddTemplates, useTaskById, useTemplates } from "@/features/templates/hooks";
import type { AddTemplatesResult } from "@/features/templates/types";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

const ALL = "all";

function AddReels({ filter }: { filter: string }) {
  const channels = useChannels();
  const add = useAddTemplates();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[] | null>(null);
  const [taskId, setTaskId] = useState<string | null>(null);
  const task = useTaskById(taskId);
  const selected = picked ?? (filter !== ALL ? [filter] : []);
  const links = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const running = !!task && (task.status === "queued" || task.status === "running");
  const status = task?.status;

  useEffect(() => {
    if (status === "done" || status === "failed") qc.invalidateQueries({ queryKey: ["templates"] });
  }, [status, qc]);

  const result = task?.status === "done" ? (task.result as unknown as AddTemplatesResult | null) : null;

  return (
    <Card>
      <CardHeader><CardTitle>Add reels</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <Textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder="One reel link per line (up to 10)" aria-label="Reel links" />
        <div className="space-y-1">
          <p className="text-sm text-muted-foreground">Channels that write on these reels</p>
          <ToggleGroup multiple variant="outline" size="sm" className="flex-wrap" value={selected} onValueChange={setPicked}>
            {(channels.data ?? []).map((c) => <ToggleGroupItem key={c.id} value={c.id}>{c.name}</ToggleGroupItem>)}
          </ToggleGroup>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!links.length || links.length > 10 || !selected.length || add.isPending || running}
            onClick={() => add.mutate({ links, channels: selected }, { onSuccess: (t) => setTaskId(t.id) })}>
            {(add.isPending || running) && <Loader2 className="animate-spin" />} Read them
          </Button>
          {running && <span className="text-sm text-muted-foreground">{task?.step}</span>}
          {task?.status === "failed" && <span className="flex items-center gap-1 text-sm text-destructive"><TriangleAlert className="size-4" /> {task.error ?? "Failed"}</span>}
        </div>
        {result && (
          <ul className="space-y-1 text-sm">
            {result.added.map((a) => (
              <li key={a.url} className={a.ok ? undefined : "text-destructive"}>
                {a.ok ? `Read: ${a.name ?? a.id}` : `Could not read ${a.url}: ${a.error}`}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export default function TemplatesPage() {
  const channels = useChannels();
  const [filter, setFilter] = useState(ALL);
  const list = useTemplates(filter === ALL ? null : filter);
  return (
    <>
      <Head><title>Templates · ReelGen</title></Head>
      <div className="space-y-5 p-4 md:p-6">
        <PageHeader icon={LayoutTemplate} title="Templates"
          description="Winning reels whose skeleton our stories follow. Add the reels you want to copy the shape of; stories of that channel are written on them." />
        <ToggleGroup variant="outline" size="sm" className="flex-wrap" value={[filter]} onValueChange={(v) => v[0] && setFilter(v[0])}>
          <ToggleGroupItem value={ALL}>All channels</ToggleGroupItem>
          {(channels.data ?? []).map((c) => <ToggleGroupItem key={c.id} value={c.id}>{c.name}</ToggleGroupItem>)}
        </ToggleGroup>
        <AddReels key={filter} filter={filter} />
        {list.isPending ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-40 w-full rounded-xl" />)}
          </div>
        ) : list.isError ? (
          <Empty className="border"><EmptyHeader><EmptyTitle>Couldn’t load the templates</EmptyTitle><EmptyDescription>{list.error.message}</EmptyDescription></EmptyHeader></Empty>
        ) : list.data.length === 0 ? (
          <Empty className="border"><EmptyHeader><EmptyTitle>No templates yet</EmptyTitle><EmptyDescription>Paste reel links above to make the first one.</EmptyDescription></EmptyHeader></Empty>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {list.data.map((t) => <TemplateCard key={t.id} t={t} />)}
          </div>
        )}
      </div>
    </>
  );
}
