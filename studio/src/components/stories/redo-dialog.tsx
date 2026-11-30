import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FieldGroup } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { LibraryDialog } from "@/components/library/library-dialog";
import { useRunStep } from "@/features/stories/hooks";
import { redoSchema, type RedoValues } from "@/features/stories/schemas";
import { useStory } from "@/features/stories/hooks";
import { inSentence, stepConfig } from "@/features/stories/steps";
import type { StepItem, StepName } from "@/lib/api/types";

/** One piece of a step to redo on its own: a drawing (`Drawing` fits) or a scene. */
export interface RedoItem {
  ref: StepItem;
  label: string;
}

function RedoForm({ storyId, step, item, onDone }: { storyId: string; step: StepName; item?: RedoItem | null; onDone: () => void }) {
  const kind = item?.ref.kind;
  const scene = kind === "scene";
  const shot = kind === "shot";
  const animate = step === "animate";
  const run = useRunStep(storyId);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<RedoValues>({ resolver: zodResolver(redoSchema), defaultValues: { note: "" } });

  return (
    <form onSubmit={handleSubmit(({ note }) => {
        if (shot && !note) return setError("note", { message: "Tell Claude what should change in this shot." });
        run.mutate({ step, note, item: item?.ref }, { onSuccess: onDone });
      })} className="grid gap-4">
      <FieldGroup>
        <FormField
          label="What should change?"
          htmlFor="redo-note"
          error={errors.note}
          description={
            scene
              ? "The voice reads this scene again. Your note becomes its delivery direction (ElevenLabs voices only: a Chatterbox voice just makes a fresh take); leave it empty for a fresh take. The step then waits for your approval again."
              : shot
                ? animate
                  ? "Say what should move, appear or change in this shot’s animation."
                  : "Say what the shot should show or do differently."
                : item
                ? "Leave it empty for a fresh drawing of the same brief."
                : "Claude sees the current version and changes only what your note asks. Leave it empty for a fresh version."
          }
        >
          <Textarea
            id="redo-note"
            rows={4}
            placeholder={
              scene
                ? "e.g. panicked and breathless, faster on the last line"
                : shot
                  ? animate
                    ? "e.g. make the phone shake harder and flash red when the voice says “police”"
                    : "e.g. a close-up on Rakesh’s face as he hears the voice"
                  : item
                  ? "e.g. Make the sofa green and move the window to the left."
                  : "e.g. Make the father less angry, and open on the shop instead of the house."
            }
            aria-invalid={!!errors.note}
            {...register("note")}
          />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Run again" pendingLabel="Starting…" pending={run.isPending} />
    </form>
  );
}

interface Props {
  storyId: string;
  step: StepName;
  item?: RedoItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** Run a step again, optionally with a note about what to change. */
export function RedoDialog({ storyId, step, item, open, onOpenChange }: Props) {
  const { label, redo } = stepConfig(step, useStory(storyId).data?.writer);
  const animate = step === "animate";
  const verb = { scene: "Revoice", shot: animate ? "Reanimate" : "Replan", part: animate ? "Reanimate" : "Replan" }[item?.ref.kind as string] ?? "Redraw";
  return (
    <LibraryDialog
      open={open}
      onOpenChange={onOpenChange}
      title={item ? `${verb} ${item.label}` : `Redo ${inSentence(label)}`}
      description={
        item?.ref.kind === "scene"
          ? "The voice reads this scene again. Your note becomes its delivery direction (ElevenLabs voices only: a Chatterbox voice just makes a fresh take); leave it empty for a fresh take. The step then waits for your approval again."
          : item?.ref.kind === "shot" && animate
            ? "Claude Opus rewrites this shot’s animation (movement, props, effects) from your note; the storyboard stays as it is. HyperFrames checks it again, and if it still fails the shot keeps its old animation."
            : item?.ref.kind === "part" && animate
              ? "The whole part is animated again from its storyboard; with a note, every shot follows it."
              : item?.ref.kind === "shot"
            ? "Claude plans this shot again from your note and keeps the rest of the part as it is. The step then waits for your approval again."
            : item?.ref.kind === "part"
              ? "Claude plans the whole part again; with a note, it keeps what your note doesn’t change."
              : item
            ? "Claude redraws only this picture; the step then waits for your approval again. Later steps will be marked out of date."
            : `${redo} Later steps will be marked out of date.`
      }
      className="sm:max-w-md"
    >
      <RedoForm storyId={storyId} step={step} item={item} onDone={() => onOpenChange(false)} />
    </LibraryDialog>
  );
}
