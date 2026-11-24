import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { LibraryDialog } from "@/components/library/library-dialog";
import { lineLabels } from "@/features/stories/languages";
import { useEditHook, useStory } from "@/features/stories/hooks";
import { editHookSchema, type EditHookValues } from "@/features/stories/schemas";
import type { HookVariant } from "@/lib/api/types";

export interface HookTarget {
  part: number;
  variant: HookVariant;
  isMain: boolean;
}

function EditHookForm({ storyId, target, onDone }: { storyId: string; target: HookTarget; onDone: () => void }) {
  const edit = useEditHook(storyId);
  const labels = lineLabels(useStory(storyId).data?.language ?? "hinglish");
  const { variant } = target;
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<EditHookValues>({
    resolver: zodResolver(editHookSchema),
    // the voice (Devanagari) text of the old lines stays unless the creator writes a new one
    defaultValues: { opening: variant.opening.map((l) => ({ hinglish: l.hinglish, devanagari: "" })), hook_text: variant.hook_text },
  });
  const { fields } = useFieldArray({ control, name: "opening" });

  const submit = (v: EditHookValues) =>
    edit.mutate(
      { part: target.part, index: variant.index, body: { opening: v.opening, hook_text: v.hook_text } },
      { onSuccess: onDone },
    );

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4">
      <FieldGroup>
        {fields.map((f, i) => (
          <div key={f.id} className="grid gap-3">
            <FormField label={`${labels.captions} · opening line ${i + 1}`} htmlFor={`hook-line-${i}`} error={errors.opening?.[i]?.hinglish}>
              <Textarea id={`hook-line-${i}`} rows={2} aria-invalid={!!errors.opening?.[i]?.hinglish} {...register(`opening.${i}.hinglish`)} />
            </FormField>
            <FormField
              label={`${labels.voice} · opening line ${i + 1}`}
              htmlFor={`hook-voice-${i}`}
              description="Leave empty to keep the current voice wording. Write it again if you changed the line."
            >
              <Textarea id={`hook-voice-${i}`} rows={2} lang="hi" {...register(`opening.${i}.devanagari`)} />
            </FormField>
          </div>
        ))}
        <FormField label="Hook card" htmlFor="hook-card" error={errors.hook_text} description="3-7 words, shown on screen at the start.">
          <Input id="hook-card" autoComplete="off" {...register("hook_text")} />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Save hook" pendingLabel="Saving…" pending={edit.isPending} />
    </form>
  );
}

interface Props {
  storyId: string;
  target: HookTarget | null;
  onClose: () => void;
}

export function EditHookDialog({ storyId, target, onClose }: Props) {
  return (
    <LibraryDialog
      open={target !== null}
      onOpenChange={(open) => !open && onClose()}
      title="Edit hook"
      description={
        target?.isMain
          ? "This is the main hook, so the script changes and the steps after Hooks are marked out of date. The hook must still follow the rules."
          : "Saved for later. This hook must still follow the rules."
      }
      className="sm:max-w-lg"
    >
      {target && <EditHookForm key={`${target.part}-${target.variant.index}`} storyId={storyId} target={target} onDone={onClose} />}
    </LibraryDialog>
  );
}
