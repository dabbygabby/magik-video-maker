import { Button } from "@/components/ui/button";
import { DialogClose, DialogFooter } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";

interface Props {
  submitLabel: string;
  pendingLabel?: string;
  pending: boolean;
}

/** Cancel + submit row for a dialog form. */
export function FormFooter({ submitLabel, pendingLabel, pending }: Props) {
  return (
    <DialogFooter>
      <DialogClose render={<Button type="button" variant="outline" />}>Cancel</DialogClose>
      <Button type="submit" disabled={pending}>
        {pending && <Spinner />}
        {pending && pendingLabel ? pendingLabel : submitLabel}
      </Button>
    </DialogFooter>
  );
}
