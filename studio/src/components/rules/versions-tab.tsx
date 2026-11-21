import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { relativeTime } from "@/lib/format";
import type { RuleVersion } from "@/lib/api/types";

export function VersionsTab({ versions, inUse }: { versions: RuleVersion[]; inUse: number | null }) {
  if (versions.length === 0) return <p className="text-sm text-muted-foreground">Nothing published yet.</p>;
  const sorted = [...versions].sort((a, b) => b.version - a.version);
  return (
    <div className="rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Version</TableHead>
            <TableHead>Published</TableHead>
            <TableHead>Rules</TableHead>
            <TableHead>Note</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {sorted.map((v) => (
            <TableRow key={v.version}>
              <TableCell className="font-medium">
                v{v.version} {v.version === inUse && <Badge variant="secondary" className="ml-1">In use</Badge>}
              </TableCell>
              <TableCell>{relativeTime(v.published_at)}</TableCell>
              <TableCell>{v.rules}</TableCell>
              <TableCell className="max-w-md whitespace-normal text-muted-foreground">{v.note}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
