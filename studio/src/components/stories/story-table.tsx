import { useRouter } from "next/router";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useChannels } from "@/features/channels/hooks";
import { stepConfig, storyHref } from "@/features/stories/steps";
import { languageLabel } from "@/features/stories/languages";
import { formatLabel, lengthLabel } from "@/lib/kinds";
import { humanize, relativeTime } from "@/lib/format";
import type { StorySummary } from "@/lib/api/types";
import { StatusBadge } from "./status-badge";

export function StoryTable({ stories }: { stories: StorySummary[] }) {
  const router = useRouter();
  const channels = useChannels();
  const channelName = (id: string | null) => (id ? (channels.data?.find((c) => c.id === id)?.name ?? id) : "—");
  const open = (s: StorySummary) => router.push(storyHref(s.id, s.current));
  return (
    <div className="rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Story</TableHead>
            <TableHead className="hidden sm:table-cell">Look</TableHead>
            <TableHead className="hidden lg:table-cell">Channel</TableHead>
            <TableHead className="hidden md:table-cell">Parts</TableHead>
            <TableHead className="hidden md:table-cell">Kind</TableHead>
            <TableHead className="hidden md:table-cell">Language</TableHead>
            <TableHead>Step</TableHead>
            <TableHead className="hidden lg:table-cell">Origin</TableHead>
            <TableHead className="text-right">Updated</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {stories.map((s) => (
            <TableRow
              key={s.id}
              tabIndex={0}
              className="cursor-pointer"
              onClick={() => open(s)}
              onKeyDown={(e) => e.key === "Enter" && open(s)}
            >
              <TableCell className="max-w-0 min-w-40">
                <div className="truncate font-medium">{s.title || humanize(s.id)}</div>
                <div className="truncate text-xs text-muted-foreground">{s.id}</div>
              </TableCell>
              <TableCell className="hidden sm:table-cell">
                <Badge variant="outline">{humanize(s.look)}</Badge>
              </TableCell>
              <TableCell className="hidden lg:table-cell">{channelName(s.channel)}</TableCell>
              <TableCell className="hidden tabular-nums md:table-cell">{s.parts}</TableCell>
              <TableCell className="hidden md:table-cell">{formatLabel(s.format)} · {lengthLabel(s.length_s, s.length_chosen)}</TableCell>
              <TableCell className="hidden md:table-cell">{languageLabel(s.language)}</TableCell>
              <TableCell>
                <div className="flex flex-wrap items-center gap-2">
                  <span>{stepConfig(s.current, s.writer).label}</span>
                  <StatusBadge status={s.current_status} />
                </div>
              </TableCell>
              <TableCell className="hidden lg:table-cell">
                {s.origin === "terminal" && <Badge variant="outline">terminal</Badge>}
              </TableCell>
              <TableCell className="text-right whitespace-nowrap text-muted-foreground">{relativeTime(s.updated_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
