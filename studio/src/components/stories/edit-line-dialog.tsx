import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { LibraryDialog } from "@/components/library/library-dialog";
import { OptionSelect } from "@/components/library/option-select";
import { lineLabels } from "@/features/stories/languages";
import { useEditLine, useStory } from "@/features/stories/hooks";
import { BEATS, editLineSchema, type EditLineValues } from "@/features/stories/schemas";
import type { ScriptLine } from "@/lib/api/types";

const NO_BEAT = "none";
const BEAT_OPTIONS = [{ value: NO_BEAT, label: "No beat" }, ...BEATS.map((b) => ({ value: b, label: b }))];

export interface LineTarget {
  part: number;
  scene: string;
  line: ScriptLine;
  /** The part's first line at the script step: the hooks step will rewrite it into the hook. */
  opening?: boolean;
}

function EditLineForm({ storyId, target, onDone }: { storyId: string; target: LineTarget; onDone: () => void }) {
  const edit = useEditLine(storyId);
  const { line } = target;
  const labels = lineLabels(useStory(storyId).data?.language ?? "hinglish");
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<EditLineValues>({
    resolver: zodResolver(editLineSchema),
    defaultValues: {
      hinglish: line.hinglish,
      devanagari: line.devanagari,
      delivery: line.delivery,
      beat: line.beat || NO_BEAT,
    },
  });

  const submit = (v: EditLineValues) =>
    edit.mutate(
      {
        part: target.part,
        scene: target.scene,
        line: line.index,
        hinglish: v.hinglish,
        devanagari: v.devanagari,
        delivery: v.delivery,
        beat: v.beat === NO_BEAT ? "" : v.beat,
      },
      { onSuccess: onDone },
    );

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4">
      <FieldGroup>
        <FormField label={labels.captions} htmlFor="line-hinglish" error={errors.hinglish}>
          <Textarea id="line-hinglish" rows={3} aria-invalid={!!errors.hinglish} {...register("hinglish")} />
        </FormField>
        <FormField label={labels.voice} htmlFor="line-devanagari" error={errors.devanagari} description="What the voice reads. Keep it in step with the caption line.">
          <Textarea id="line-devanagari" rows={3} lang="hi" {...register("devanagari")} />
        </FormField>
        <FormField label="Delivery" htmlFor="line-delivery" error={errors.delivery}>
          <Input id="line-delivery" autoComplete="off" {...register("delivery")} />
        </FormField>
        <FormField label="Beat" htmlFor="line-beat" error={errors.beat}>
          <Controller
            control={control}
            name="beat"
            render={({ field }) => <OptionSelect id="line-beat" className="w-full" items={BEAT_OPTIONS} value={field.value} onValueChange={field.onChange} />}
          />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Save line" pendingLabel="Saving…" pending={edit.isPending} />
    </form>
  );
}

interface Props {
  storyId: string;
  target: LineTarget | null;
  onClose: () => void;
}

export function EditLineDialog({ storyId, target, onClose }: Props) {
  return (
    <LibraryDialog
      open={target !== null}
      onOpenChange={(open) => !open && onClose()}
      title="Edit line"
      description={
        target?.opening
          ? "Your change is saved to the script. This is the part’s opening line: the hooks step rewrites it into the hook."
          : "Your change is saved to the script. Later steps follow it."
      }
      className="sm:max-w-lg"
    >
      {target && <EditLineForm key={`${target.part}-${target.scene}-${target.line.index}`} storyId={storyId} target={target} onDone={onClose} />}
    </LibraryDialog>
  );
}
