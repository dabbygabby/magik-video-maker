import { useState } from "react";
import { ExternalLink, Pencil, RefreshCw } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EditDetailsDialog } from "@/components/reel-study/edit-details-dialog";
import { count, dateOnly, fixed, handle, text } from "@/components/reel-study/format";
import { useStudyJob, useStudyJobAction } from "@/features/reel-study/hooks";
import { relativeTime } from "@/lib/format";
import type { StudyJobMeta } from "@/lib/api/types";

const yesNo = (v: boolean | null | undefined) => (v == null ? "—" : v ? "Yes" : "No");

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-sm font-medium tabular-nums">{value}</div>
    </div>
  );
}

function figures(m: StudyJobMeta): [string, React.ReactNode][] {
  const audio = m.audio?.kind ? `${m.audio.kind === "original" ? "Original" : "Music"}${m.audio.title ? ` · ${m.audio.title}` : ""}` : "—";
  const posted = m.posted ? `${dateOnly(m.posted)}${m.age_days != null ? ` · ${Math.round(m.age_days)} days ago` : ""}` : "—";
  return [
    ["Views", count(m.views)],
    ["Likes", count(m.likes)],
    ["Comments", count(m.comments)],
    ["Shares", count(m.shares)],
    ["Reposts", count(m.reposts)],
    ["Shares per 1,000 views", fixed(m.share_rate, 1)],
    ["Likes per 1,000 views", fixed(m.like_rate, 1)],
    ["Comments per 1,000 views", fixed(m.comment_rate, 1)],
    ["Views a day", count(m.views_per_day)],
    ["Followers", count(m.followers)],
    ["Views per follower", fixed(m.views_per_follower, 2)],
    ["Posted", posted],
    ["Language", text(m.language)],
    ["Verified", yesNo(m.verified)],
    ["Account type", text(m.account_type)],
    ["Audio", audio],
    ["Collab", m.collab_with?.length ? m.collab_with.map(handle).join(", ") : "—"],
    ["Paid partnership", yesNo(m.paid_partnership)],
  ];
}

/** The Instagram numbers kept on a job, with Edit details, Refresh and the caption. */
export function ReelStats({ jobId }: { jobId: string }) {
  const { data: job } = useStudyJob(jobId);
  const action = useStudyJobAction();
  const [editing, setEditing] = useState(false);
  if (!job) return <Skeleton className="h-48 w-full rounded-xl" />;

  const m = job.meta;
  const url = [job.source?.url, m.url].find((u) => u?.includes("instagram.com")) ?? null;
  const history = job.stats_history ?? [];
  const refreshing = !!job.refreshing || (action.isPending && action.variables?.action === "refresh");

  return (
    <Card>
      <CardHeader>
        <CardTitle>Instagram numbers</CardTitle>
        <CardAction className="flex flex-wrap gap-2">
          {url && (
            <Button size="sm" variant="outline" disabled={refreshing} onClick={() => action.mutate({ id: job.id, action: "refresh" })}>
              {refreshing ? <Spinner /> : <RefreshCw />} {refreshing ? "Reading Instagram…" : "Refresh stats"}
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
            <Pencil /> Edit details
          </Button>
          {url && (
            <Button size="sm" variant="outline" render={<a href={url} target="_blank" rel="noreferrer" />}>
              <ExternalLink /> Open on Instagram
            </Button>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4">
        {job.refresh_error && (
          <Alert variant="destructive">
            <AlertDescription>{job.refresh_error}</AlertDescription>
          </Alert>
        )}
        <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 xl:grid-cols-4">
          {figures(m).map(([label, value]) => (
            <Stat key={label} label={label} value={value} />
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          {m.stats_fetched_at ? `Stats read ${relativeTime(m.stats_fetched_at)}` : "Stats not read yet"}
        </p>
        {history.length > 1 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Read</TableHead>
                <TableHead className="text-right">Views</TableHead>
                <TableHead className="text-right">Likes</TableHead>
                <TableHead className="text-right">Comments</TableHead>
                <TableHead className="text-right">Shares</TableHead>
                <TableHead className="text-right">Reposts</TableHead>
                <TableHead className="text-right">Followers</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {history.map((s) => (
                <TableRow key={s.fetched_at}>
                  <TableCell>{relativeTime(s.fetched_at)}</TableCell>
                  {[s.views, s.likes, s.comments, s.shares, s.reposts, s.followers].map((n, i) => (
                    <TableCell key={i} className="text-right tabular-nums">{count(n)}</TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {m.caption && (
          <Accordion>
            <AccordionItem value="caption">
              <AccordionTrigger>Caption (the game never sees it)</AccordionTrigger>
              <AccordionContent>
                <p className="text-sm whitespace-pre-wrap">{m.caption}</p>
              </AccordionContent>
            </AccordionItem>
          </Accordion>
        )}
      </CardContent>
      <EditDetailsDialog job={job} open={editing} onOpenChange={setEditing} />
    </Card>
  );
}
