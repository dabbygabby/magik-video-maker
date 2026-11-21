import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { relativeDate } from "@/lib/format";
import type { LibraryItem } from "@/lib/api/types";
import { PlayButton } from "./play-button";

interface Props {
  items: LibraryItem[];
  onOpen: (item: LibraryItem) => void;
}

export function ItemTable({ items, onOpen }: Props) {
  return (
    <div className="rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-12" />
            <TableHead>Name</TableHead>
            <TableHead className="hidden md:table-cell">Tags</TableHead>
            <TableHead className="text-right">Uses</TableHead>
            <TableHead className="text-right">Last used</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((item) => (
            <TableRow
              key={item.id}
              tabIndex={0}
              className="cursor-pointer"
              onClick={() => onOpen(item)}
              onKeyDown={(e) => e.key === "Enter" && onOpen(item)}
            >
              <TableCell>{item.audio && <PlayButton src={item.audio} />}</TableCell>
              <TableCell className="max-w-0 min-w-48">
                <div className="flex items-center gap-2">
                  <span className="truncate font-medium">{item.name}</span>
                  {item.status === "draft" && <Badge>Draft</Badge>}
                </div>
                <div className="line-clamp-1 text-xs whitespace-normal text-muted-foreground">{item.summary}</div>
              </TableCell>
              <TableCell className="hidden md:table-cell">
                <div className="flex flex-wrap gap-1">
                  {item.tags.slice(0, 3).map((t) => (
                    <Badge key={t} variant="outline">{t}</Badge>
                  ))}
                  {item.tags.length > 3 && <span className="text-xs text-muted-foreground">+{item.tags.length - 3}</span>}
                </div>
              </TableCell>
              <TableCell className="text-right tabular-nums">{item.uses}</TableCell>
              <TableCell className="text-right text-muted-foreground">
                {item.last_used ? relativeDate(item.last_used) : "—"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
