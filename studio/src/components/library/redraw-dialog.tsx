import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FieldGroup } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { useRecreateLook, useRedoLook, useRedrawCharacter } from "@/features/library/mutations";
import { recreateLookSchema, redoLookSchema, redrawSchema, type RedoLookValues, type RedrawValues } from "@/features/library/schemas";
import type { LibraryItem } from "@/lib/api/types";
import { LibraryDialog } from "./library-dialog";
import { LookSelect } from "./look-select";

function RedrawForm({ item, onDone }: { item: LibraryItem; onDone: () => void }) {
  const redraw = useRedrawCharacter();
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<RedrawValues>({
    resolver: zodResolver(redrawSchema),
    defaultValues: { note: "", look: item.look ?? "" },
  });

  const submit = (values: RedrawValues) => {
    if (!values.note && values.look === item.look) {
      setError("note", { message: "Say what should change, or pick another look" });
      return;
    }
    redraw.mutate({ id: item.id, ...values }, { onSuccess: onDone });
  };

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4">
      <FieldGroup>
        <FormField label="Note" htmlFor="redraw-note" error={errors.note}>
          <Textarea
            id="redraw-note"
            rows={3}
            placeholder="What should change? e.g. older, grey beard, glasses"
            aria-invalid={!!errors.note}
            {...register("note")}
          />
        </FormField>
        <FormField
          label="Look"
          htmlFor="redraw-look"
          error={errors.look}
          description="Pick another look to make a version of them in that style"
        >
          <Controller
            control={control}
            name="look"
            render={({ field }) => (
              <LookSelect id="redraw-look" className="w-full" value={field.value} onValueChange={field.onChange} invalid={!!errors.look} />
            )}
          />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Redraw" pendingLabel="Starting…" pending={redraw.isPending} />
    </form>
  );
}

/** The note-only form for a draft look: redoes the v1 sample (note required) or adds a recreation round (note optional). */
function RedoLookForm({ item, onDone, recreate }: { item: LibraryItem; onDone: () => void; recreate?: boolean }) {
  const redoLook = useRedoLook();
  const recreateLook = useRecreateLook();
  const pending = redoLook.isPending || recreateLook.isPending;
  const submit = ({ note }: RedoLookValues) => {
    const opts = { onSuccess: onDone };
    if (recreate) recreateLook.mutate({ id: item.id, note: note || null }, opts);
    else redoLook.mutate({ id: item.id, note }, opts);
  };
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<RedoLookValues>({ resolver: zodResolver(recreate ? recreateLookSchema : redoLookSchema), defaultValues: { note: "" } });

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4">
      <FieldGroup>
        <FormField label={recreate ? "Note (optional)" : "Note"} htmlFor="redo-note" error={errors.note}>
          <Textarea
            id="redo-note"
            rows={4}
            placeholder={recreate ? "What should change? e.g. make the face fill more of the frame, the eyes are too small" : "What should change? e.g. warmer colours, thicker outlines, less texture"}
            aria-invalid={!!errors.note}
            {...register("note")}
          />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel={recreate ? "Draw another round" : "Redo the look"} pendingLabel="Starting…" pending={pending} />
    </form>
  );
}

interface Props {
  item: LibraryItem;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** A look: add a recreation round instead of redoing the v1 sample. */
  recreate?: boolean;
}

/** A note dialog: redraws a character (with a look to switch to), or redoes a draft look. */
export function RedrawDialog({ item, open, onOpenChange, recreate }: Props) {
  const isLook = item.kind === "looks";
  const Form = isLook ? RedoLookForm : RedrawForm;
  const title = recreate ? "Another round for" : isLook ? "Redo" : "Redraw";
  return (
    <LibraryDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`${title} ${item.name}`}
      description={recreate ? "Refines every part in close-up again. Add a note to steer it (e.g. the smile should have round ends; the body is too heavy)." : isLook ? "Drafts the look again with your note, starting from this draft." : "Draws a new version; the original stays in your cast."}
      className="sm:max-w-md"
    >
      <Form item={item} onDone={() => onOpenChange(false)} recreate={recreate} />
    </LibraryDialog>
  );
}
