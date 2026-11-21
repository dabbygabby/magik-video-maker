import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { PenLine } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { FORMAT_OPTIONS, text } from "@/components/reel-study/format";
import { ScriptRequestForm } from "@/components/reel-study/script-request-form";
import { useStudyNewScript, useStudyScripts } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyScriptRow } from "@/lib/api/types";

const FORMAT_LABEL = Object.fromEntries(FORMAT_OPTIONS);

function LatestBadge({ latest }: { latest: StudyScriptRow["latest"] }) {
  if (!latest) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="flex flex-wrap items-center gap-2">
      {latest.status === "writing" ? (
        <Badge variant="default"><Spinner /> Writing</Badge>
      ) : latest.status === "failed" ? (
        <Badge variant="outline" className="bg-destructive/10 text-destructive">Failed</Badge>
      ) : (
        <Badge variant="outline" className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">Done</Badge>
      )}
      <span className="text-xs text-muted-foreground">rulebook v{latest.rulebook_version}</span>
    </span>
  );
}

function ScriptsTable({ rows }: { rows: StudyScriptRow[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Title</TableHead>
          <TableHead>Language</TableHead>
          <TableHead className="text-right">Seconds</TableHead>
          <TableHead>Type</TableHead>
          <TableHead className="text-right">Versions</TableHead>
          <TableHead>Latest</TableHead>
          <TableHead>Created</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.id}>
            <TableCell className="max-w-96 whitespace-normal">
              <Link href={`/reel-study/write/${encodeURIComponent(r.id)}`} className="font-medium underline-offset-4 hover:underline">
                {r.title || "Untitled"}
              </Link>
            </TableCell>
            <TableCell className="capitalize">{text(r.language)}</TableCell>
            <TableCell className="text-right tabular-nums">{r.seconds}</TableCell>
            <TableCell>{FORMAT_LABEL[r.format] ?? text(r.format)}</TableCell>
            <TableCell className="text-right tabular-nums">{r.versions}</TableCell>
            <TableCell><LatestBadge latest={r.latest} /></TableCell>
            <TableCell className="text-muted-foreground">{relativeTime(r.created)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export default function WriteScriptPage() {
  const router = useRouter();
  const scripts = useStudyScripts();
  const create = useStudyNewScript();

  let list: React.ReactNode;
  if (scripts.isPending) {
    list = <Skeleton className="h-40 w-full rounded-xl" />;
  } else if (scripts.isError) {
    list = <LoadError what="your scripts" error={scripts.error} onRetry={() => scripts.refetch()} retrying={scripts.isFetching} />;
  } else if (scripts.data.length === 0) {
    list = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><PenLine /></EmptyMedia>
          <EmptyTitle>No scripts yet</EmptyTitle>
          <EmptyDescription>Write your first one above. It will show up here.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  } else {
    list = <ScriptsTable rows={[...scripts.data].sort((a, b) => b.created.localeCompare(a.created))} />;
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head><title>Write a script · ReelGen studio</title></Head>
      <PageHeader
        icon={PenLine}
        title="Write a script"
        description="Give it any material (a topic, notes, an article, a transcript) and Opus writes the reel twice: with the playbook and without it, so you can see what the lessons change. Every run is kept as a version."
      />
      <Card className="mx-auto max-w-3xl">
        <CardHeader>
          <CardTitle>New script</CardTitle>
        </CardHeader>
        <CardContent>
          <ScriptRequestForm
            submitLabel="Write it"
            pending={create.isPending}
            onSubmit={(v) =>
              create.mutate(v, { onSuccess: (s) => router.push(`/reel-study/write/${encodeURIComponent(s.request.id)}`) })
            }
          />
        </CardContent>
      </Card>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Your scripts</h2>
        {list}
      </section>
    </div>
  );
}
