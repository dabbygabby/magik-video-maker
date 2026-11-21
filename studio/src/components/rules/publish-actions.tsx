import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useDiscardRules, usePublishRules } from "@/features/rules/hooks";

/** Discard the draft (with a confirm) or publish it as the next version (with an optional note). */
export function PublishActions({ next, changed }: { next: number; changed: boolean }) {
  const [open, setOpen] = useState<"discard" | "publish" | null>(null);
  const [note, setNote] = useState("");
  const discard = useDiscardRules();
  const publish = usePublishRules();
  const close = () => setOpen(null);
  return (
    <>
      <div className="flex gap-2">
        <Button variant="outline" disabled={!changed} onClick={() => setOpen("discard")}>Discard changes</Button>
        <Button disabled={!changed} onClick={() => setOpen("publish")}>Publish v{next}</Button>
      </div>
      <Dialog open={open === "discard"} onOpenChange={(o) => !o && close()}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Discard your changes?</DialogTitle>
            <DialogDescription>The draft goes back to the newest published version. This can’t be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={close}>Keep editing</Button>
            <Button variant="destructive" disabled={discard.isPending} onClick={() => discard.mutate(undefined, { onSuccess: close })}>
              {discard.isPending && <Spinner />} Discard changes
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={open === "publish"} onOpenChange={(o) => !o && close()}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Publish v{next}</DialogTitle>
            <DialogDescription>Every step will use this version from now on.</DialogDescription>
          </DialogHeader>
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed in this version? (optional)" rows={3} />
          <DialogFooter>
            <Button disabled={publish.isPending} onClick={() => publish.mutate(note, { onSuccess: () => { close(); setNote(""); } })}>
              {publish.isPending && <Spinner />} Publish
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
