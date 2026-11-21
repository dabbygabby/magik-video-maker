import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { usePlaybookVersion } from "@/features/playbook/hooks";
import { relativeTime } from "@/lib/format";
import type { PlaybookVersionSummary } from "@/lib/api/types";
import { LoadError } from "@/components/stories/load-error";

function VersionDialog({ version, onClose }: { version: number | null; onClose: () => void }) {
  const q = usePlaybookVersion(version);
  return (
    <Dialog open={version !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Playbook v{version}</DialogTitle>
          <DialogDescription>{q.data?.note || "The items that were switched on when this version was published."}</DialogDescription>
        </DialogHeader>
        {q.isPending && <Skeleton className="h-40 w-full" />}
        {q.isError && <LoadError what="this version" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />}
        {q.data && (
          <ScrollArea className="max-h-[60vh]">
            <ul className="divide-y rounded-xl border">
              {q.data.items.map((i) => (
                <li key={i.id} className="space-y-0.5 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold">{i.id}</span>
                    <Badge variant="outline">{i.kind}</Badge>
                  </div>
                  <p className="text-sm">{i.text}</p>
                </li>
              ))}
            </ul>
          </ScrollArea>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function VersionsTab({ versions }: { versions: PlaybookVersionSummary[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (versions.length === 0) return <p className="text-sm text-muted-foreground">Nothing published yet.</p>;
  const newest = Math.max(...versions.map((v) => v.version));
  return (
    <>
      <div className="rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Version</TableHead>
              <TableHead>Published</TableHead>
              <TableHead>Items on</TableHead>
              <TableHead>Source reels</TableHead>
              <TableHead>Note</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {versions.map((v) => (
              <TableRow key={v.version} className="cursor-pointer" onClick={() => setOpen(v.version)}>
                <TableCell className="font-medium">
                  v{v.version} {v.version === newest && <Badge variant="secondary" className="ml-1">In use</Badge>}
                </TableCell>
                <TableCell>{relativeTime(v.published_at)}</TableCell>
                <TableCell>{v.items_on}</TableCell>
                <TableCell>{v.source.reels ?? 0}</TableCell>
                <TableCell className="max-w-md whitespace-normal text-muted-foreground">{v.note}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <VersionDialog version={open} onClose={() => setOpen(null)} />
    </>
  );
}
