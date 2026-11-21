import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FieldGroup } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { useVoiceSample } from "@/features/library/mutations";
import { voiceSampleSchema, type VoiceSampleValues } from "@/features/library/schemas";
import type { LibraryItem } from "@/lib/api/types";
import { LibraryDialog } from "./library-dialog";

function VoiceSampleForm({ item, onDone }: { item: LibraryItem; onDone: () => void }) {
  const sample = useVoiceSample();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<VoiceSampleValues>({ resolver: zodResolver(voiceSampleSchema), defaultValues: { text: "" } });

  return (
    <form onSubmit={handleSubmit((v) => sample.mutate({ id: item.id, ...v }, { onSuccess: onDone }))} className="grid gap-4">
      <FieldGroup>
        <FormField label="Line" htmlFor="sample-text" error={errors.text}>
          <Textarea id="sample-text" rows={3} placeholder="Type a line in Hindi or Hinglish" aria-invalid={!!errors.text} {...register("text")} />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Generate" pendingLabel="Generating…" pending={sample.isPending} />
    </form>
  );
}

interface Props {
  item: LibraryItem;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function VoiceSampleDialog({ item, open, onOpenChange }: Props) {
  return (
    <LibraryDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Try a line with ${item.name}`}
      description="Replaces the sample and plays it."
      className="sm:max-w-md"
    >
      <VoiceSampleForm item={item} onDone={() => onOpenChange(false)} />
    </LibraryDialog>
  );
}
