import { useState } from "react";
import { Brush, Check, Trash2 } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useApproveLook, useDeleteLook, useLookRecreation } from "@/features/library/mutations";
import { useLookTask } from "@/features/tasks/hooks";
import type { LibraryItem } from "@/lib/api/types";
import { LookRecreation } from "./look-recreation";
import { LookTrace } from "./look-trace";
import { RedrawDialog } from "./redraw-dialog";

/** Top of the sheet for a draft look: approve, redo with a note, or delete; shows progress while it is being drafted. */
export function DraftReview({ item, onClose }: { item: LibraryItem; onClose: () => void }) {
  const [dialog, setDialog] = useState<"redo" | "delete" | null>(null);
  const approve = useApproveLook();
  const remove = useDeleteLook({ onDone: onClose });
  const running = useLookTask(item.name);
  const busy = !!running || approve.isPending || remove.isPending;

  const { data: rec } = useLookRecreation(item.id, true);
  const hasRounds = (rec?.rounds.length ?? 0) > 0 || running?.action === "recreate_look";
  const hasSample = item.gallery.some((g) => g.label === "Sample frame");
  const v1Running = running && running.action !== "recreate_look" && running.action !== "trace_look";

  return (
    <div className="space-y-4">
      <LookTrace item={item} running={running} />
      {hasRounds && (
        <Accordion>
          <AccordionItem value="recreation">
            <AccordionTrigger>Earlier method: redrawn by hand</AccordionTrigger>
            <AccordionContent>
              <LookRecreation item={item} running={running} />
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      )}
      {(hasSample || v1Running) && (
        <Alert>
          {v1Running ? <Spinner /> : <Check />}
          <AlertTitle>{v1Running ? `${running.label}…` : "Sample look ready"}</AlertTitle>
          <AlertDescription>
            {v1Running ? running.step || "Queued" : "Check the sample frame and sheet below, then approve it for use in stories."}
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" disabled={busy} onClick={() => approve.mutate(item.id)}>
                <Check /> Approve look
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setDialog("redo")}>
                <Brush /> Redo with a note
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      )}
      <Button size="sm" variant="outline" disabled={busy} onClick={() => setDialog("delete")}>
        <Trash2 /> Delete draft
      </Button>
      <RedrawDialog item={item} open={dialog === "redo"} onOpenChange={(o) => setDialog(o ? "redo" : null)} />
      <AlertDialog open={dialog === "delete"} onOpenChange={(o) => setDialog(o ? "delete" : null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {item.name}?</AlertDialogTitle>
            <AlertDialogDescription>This removes the draft and its sample images. It can’t be undone.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => remove.mutate(item.id)}>
              Delete draft
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
