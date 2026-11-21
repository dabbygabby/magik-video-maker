import { useState } from "react";
import { Archive, ArchiveRestore, Brush, MessageSquareText, Pencil } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { usePatchItem } from "@/features/library/mutations";
import { humanize } from "@/lib/format";
import type { LibraryItem } from "@/lib/api/types";
import { ItemEditForm } from "./item-edit-form";
import { RedrawDialog } from "./redraw-dialog";
import { VoiceSampleDialog } from "./voice-sample-dialog";

/** Title, summary, tags and the action row of the detail sheet. */
export function ItemHeader({ item }: { item: LibraryItem }) {
  const [editing, setEditing] = useState(false);
  const [dialog, setDialog] = useState<"redraw" | "sample" | null>(null);
  const patch = usePatchItem(item.kind);

  return (
    <SheetHeader className="pr-12">
      {editing ? (
        <ItemEditForm item={item} onDone={() => setEditing(false)} />
      ) : (
        <>
          <div className="flex items-center gap-2">
            <SheetTitle className="text-lg">{item.name}</SheetTitle>
            {item.status === "draft" && <Badge>Draft</Badge>}
            {item.retired && <Badge variant="outline">Retired</Badge>}
          </div>
          <SheetDescription>{item.summary}</SheetDescription>
          {(item.look || item.tags.length > 0) && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {item.look && <Badge variant="outline">{humanize(item.look)}</Badge>}
              {item.tags.map((t) => (
                <Badge key={t} variant="secondary">{t}</Badge>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2 pt-2">
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
              <Pencil /> Edit
            </Button>
            {item.kind === "cast" && (
              <Button size="sm" variant="outline" onClick={() => setDialog("redraw")}>
                <Brush /> Redraw
              </Button>
            )}
            {item.kind === "voices" && (
              <Button size="sm" variant="outline" onClick={() => setDialog("sample")}>
                <MessageSquareText /> Try a line
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              disabled={patch.isPending}
              onClick={() => patch.mutate({ id: item.id, patch: { retired: !item.retired } })}
            >
              {item.retired ? <ArchiveRestore /> : <Archive />} {item.retired ? "Restore" : "Retire"}
            </Button>
          </div>
        </>
      )}
      {item.kind === "cast" && (
        <RedrawDialog item={item} open={dialog === "redraw"} onOpenChange={(o) => setDialog(o ? "redraw" : null)} />
      )}
      {item.kind === "voices" && (
        <VoiceSampleDialog item={item} open={dialog === "sample"} onOpenChange={(o) => setDialog(o ? "sample" : null)} />
      )}
    </SheetHeader>
  );
}
